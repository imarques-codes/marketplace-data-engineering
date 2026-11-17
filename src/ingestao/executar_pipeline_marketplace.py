
import argparse
import json
import subprocess
import os
import sys
from pathlib import Path
from registrar_execucao import registrar_evento
from datetime import datetime, timezone
from notificar_pipeline import preparar_email, enviar_email, resumir_job, resumir_falhas_job

pasta_projeto = Path(__file__).resolve().parents[2]
pasta_ingestao = pasta_projeto / "src" / "ingestao"

perfil_databricks = "dbc-17616f0d-1422"
id_job = "393987288178277"

scripts = [
    "consultar_categorias.py",
    "consultar_tendencias.py",
    "enviar_arquivos_databricks.py"
]

def argumentos_autenticacao_databricks():
    # Na nuvem, utilizo as credenciais configuradas no ambiente do GitHub Actions.
    if os.getenv("GITHUB_ACTIONS") == "true":
        if not os.getenv("DATABRICKS_HOST") or not os.getenv("DATABRICKS_TOKEN"):
            raise RuntimeError(
                "Credenciais do Databricks não configuradas na nuvem."
            )

        return []

    # No meu computador, mantenho o perfil utilizado durante o desenvolvimento.
    return ["--profile", perfil_databricks]

def executar_comando(comando, etapa="comando_python"):
    # Registro o início da operação para acompanhar o pipeline.
    registrar_evento(
        etapa,
        "INICIADO",
        "Iniciei a execução da etapa."
    )

    linhas_recentes = []

    try:
        # Mantenho a saída visível no terminal e guardo as últimas linhas para investigar possíveis falhas.
        with subprocess.Popen(
            comando,
            cwd=pasta_projeto,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1
        ) as processo:

            for linha in processo.stdout:
                print(linha, end="", flush=True)

                linhas_recentes.append(linha.strip())

                if len(linhas_recentes) > 15:
                    linhas_recentes.pop(0)

            codigo_saida = processo.wait()

        if codigo_saida != 0:
            # Seleciono mensagens técnicas e descarto linhas que possam conter informações de autenticação.
            palavras_erro = (
                "Error:",
                "Exception:",
                "Traceback",
                "HTTP "
            )

            termos_sensiveis = (
                "access_token",
                "refresh_token",
                "client_secret",
                "authorization",
                "bearer ",
                "password",
                "senha",
                "token_oauth"
            )

            detalhes = [
                linha
                for linha in linhas_recentes
                if any(palavra in linha for palavra in palavras_erro)
                and not any(
                    segredo in linha.lower()
                    for segredo in termos_sensiveis
                )
            ]

            diagnostico = (
                " | ".join(detalhes[-3:])[:500]
                if detalhes
                else "Consulte a saída do terminal."
            )

            registrar_evento(
                etapa,
                "FALHA",
                (
                    f"Código de saída: {codigo_saida}. "
                    f"Diagnóstico: {diagnostico}"
                )
            )

            # Preservo o nome da etapa que apresentou falha para identificá-la posteriormente na notificação.
            falha = subprocess.CalledProcessError(
                codigo_saida,
                comando
            )

            falha.etapa = etapa
            raise falha

    except OSError as erro:
        # Identifico a etapa mesmo quando o processo não consegue ser iniciado pelo sistema.
        registrar_evento(
            etapa,
            "FALHA",
            f"Falha ao iniciar o processo: {type(erro).__name__}"
        )

        erro.etapa = etapa
        raise


    else:
        registrar_evento(
            etapa,
            "SUCESSO",
            "Etapa concluída com sucesso."
        )


def executar_pipeline():
    # Primeiro realizo as coletas e armazeno os arquivos JSON no meu ambiente local.
    for nome_script in scripts[:2]:
        print(f"Executando: {nome_script}")

        # Registro cada coleta separadamente para identificar possíveis falhas.
        executar_comando([
            sys.executable,
            "-m",
            f"src.ingestao.{Path(nome_script).stem}"
        ], etapa=Path(nome_script).stem)

    # Depois envio ao Volume somente os arquivos que ainda não estão armazenados no Databricks.
    print("Sincronizando arquivos com o Databricks")

    executar_comando([
        sys.executable,
        str(pasta_ingestao / scripts[2]),
        "--enviar"
    ], etapa="sincronizacao_databricks")


    # Aciono o Job apenas após a conclusão das coletas e da sincronização.
    print("Solicitando execução do Job Medallion")

    resultado = subprocess.run(
        [
            "databricks",
            "jobs",
            "run-now",
            id_job,
            "--no-wait",
            *argumentos_autenticacao_databricks()
        ],
        cwd=pasta_projeto,
        capture_output=True,
        text=True,
        check=True
    )

    dados_execucao = json.loads(resultado.stdout)

    id_execucao = dados_execucao["run_id"]
    print(f"Job iniciado. Run ID: {id_execucao}")

    # Registro o identificador da execução para conseguir consultar posteriormente seus resultados no Databricks.
    registrar_evento(
        etapa="acionamento_job",
        status="SUCESSO",
        mensagem="Job Medallion iniciado. Aguardando resultado final.",
        id_execucao=id_execucao
    )
    try:
        # Acompanho o Job e preservo seu identificador caso alguma tarefa apresente falha.
        executar_comando([
            sys.executable,
            str(pasta_ingestao / "monitorar_job_databricks.py"),
            str(id_execucao)
        ], etapa="monitoramento_job")

    except Exception as erro:
        # Associo o Run ID ao erro para utilizá-lo posteriormente no alerta enviado pelo Gmail.
        erro.run_id = id_execucao
        raise

    # Consulto o resultado final do Databricks para montar o relatório com a duração e o status real das tarefas.
    try:
        consulta_job = subprocess.run(
            [
                "databricks",
                "jobs",
                "get-run",
                str(id_execucao),
                *argumentos_autenticacao_databricks()
            ],
            cwd=pasta_projeto,
            capture_output=True,
            text=True,
            check=True,
            timeout=60
        )

        dados_job = json.loads(consulta_job.stdout)
        resumo_execucao = resumir_job(dados_job)

    except (
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
        json.JSONDecodeError,
        OSError
    ) as erro:
        # Preservo o sucesso do processamento mesmo se não conseguir recuperar os detalhes complementares.
        resumo_execucao = (
            "Não foi possível recuperar o resumo detalhado do Job."
        )

        registrar_evento(
            etapa="consulta_resumo_job",
            status="FALHA",
            mensagem=f"Falha na consulta: {type(erro).__name__}",
            id_execucao=id_execucao
        )

    # Preparo o e-mail com as informações reais da execução.
    evento_sucesso = {
        "registrado_em_utc": datetime.now(timezone.utc).isoformat(),
        "etapa": "pipeline_completo",
        "status": "SUCESSO",
        "mensagem": (
            "Coleta e sincronização concluídas.\n\n"
            f"{resumo_execucao}"
        ),
        "run_id": id_execucao
    }


    try:
        enviar_email(preparar_email(evento_sucesso))

    except Exception as erro:
        # Uma falha no Gmail não altera o resultado do processamento já concluído no Databricks.
        registrar_evento(
            etapa="notificacao_gmail",
            status="FALHA",
            mensagem=f"Erro ao enviar notificação: {type(erro).__name__}",
            id_execucao=id_execucao
        )

        print("Pipeline concluído, mas houve falha no envio do e-mail.")

    else:
        registrar_evento(
            etapa="notificacao_gmail",
            status="SUCESSO",
            mensagem="Relatório aceito pelo servidor SMTP.",
            id_execucao=id_execucao
        )

if __name__ == "__main__":
    argumentos = argparse.ArgumentParser()

    argumentos.add_argument(
        "--executar",
        action="store_true",
        help="Executa a coleta, sincronização e o Job"
    )

    argumentos.add_argument(
        "--testar-alerta",
        action="store_true",
        help="Simula uma falha para testar a notificação por Gmail"
    )

    opcoes = argumentos.parse_args()

    # Mantenho uma simulação como comportamento padrão para evitar executar o pipeline por acidente.
    for nome_script in scripts:
        caminho = pasta_ingestao / nome_script

        if not caminho.is_file():
            raise FileNotFoundError(
                f"Script não encontrado: {caminho}"
            )

    if not opcoes.executar and not opcoes.testar_alerta:
        print("Simulação do pipeline")
        print("1. Consultar categorias")
        print("2. Consultar tendências")
        print("3. Sincronizar arquivos JSON")
        print("4. Acionar Job Medallion")
        print("Nenhuma operação foi executada.")
    else:
        try:
            # Simulo uma falha controlada para verificar o envio do alerta sem executar o pipeline real.
            if opcoes.testar_alerta:
                erro_teste = RuntimeError(
                    "Falha simulada para validar o alerta por Gmail."
                )
                erro_teste.etapa = "teste_alerta_gmail"
                raise erro_teste

            executar_pipeline()


        except Exception as erro:
            # Identifico a etapa e o tipo da falha para notificar o problema sem expor credenciais.
            etapa_falha = getattr(
                erro, "etapa", "orquestrador_pipeline"
            )

            codigo_saida = getattr(
                erro, "returncode", None
            )

            # Recupero o identificador da execução quando a falha ocorre durante o monitoramento do Databricks.
            id_execucao_falha = getattr(
                erro, "run_id", None
            )


            detalhes = (
                f"Tipo de erro: {type(erro).__name__}\n"
                f"Etapa afetada: {etapa_falha}\n"
                f"Código de saída: "
                f"{codigo_saida if codigo_saida is not None else 'Não disponível'}\n"
                "Consulte o log local para o diagnóstico técnico."
            )

            # Quando a falha ocorre no Databricks, consulto as tarefas para identificar onde houve o problema.
            if id_execucao_falha:
                try:
                    consulta_falha = subprocess.run(
                        [
                            "databricks",
                            "jobs",
                            "get-run",
                            str(id_execucao_falha),
                            *argumentos_autenticacao_databricks()
                        ],
                        cwd=pasta_projeto,
                        capture_output=True,
                        text=True,
                        check=True,
                        timeout=60
                    )

                    dados_falha = json.loads(consulta_falha.stdout)

                    detalhes += (
                        "\n\n"
                        + resumir_falhas_job(dados_falha)
                    )

                except (
                    subprocess.CalledProcessError,
                    subprocess.TimeoutExpired,
                    json.JSONDecodeError,
                    OSError
                ) as erro_consulta:
                    # Preservo o alerta mesmo quando não consigo consultar os detalhes complementares do Job.
                    detalhes += (
                        "\n\nNão foi possível consultar "
                        "o estado das tarefas no Databricks."
                    )

                    registrar_evento(
                        etapa="consulta_falhas_job",
                        status="FALHA",
                        mensagem=(
                            "Falha na consulta: "
                            f"{type(erro_consulta).__name__}"
                        ),
                        id_execucao=id_execucao_falha
                    )


            evento_falha = {
                "registrado_em_utc": datetime.now(
                    timezone.utc
                ).isoformat(),
                "etapa": etapa_falha,
                "status": "FALHA",
                "mensagem": detalhes,
                "run_id": id_execucao_falha
            }

            # Associo o alerta ao Run ID para facilitar a investigação posterior no Databricks.
            registrar_evento(
                etapa="alerta_pipeline",
                status="FALHA",
                mensagem=detalhes,
                id_execucao=id_execucao_falha
            )


            try:
                enviar_email(
                    preparar_email(evento_falha)
                )

            except Exception as erro_email:
                registrar_evento(
                    etapa="notificacao_gmail",
                    status="FALHA",
                    mensagem=(
                        "Não foi possível enviar o alerta. "
                        f"Erro: {type(erro_email).__name__}"
                    )
                )

                print(
                    "Falha no pipeline e no envio do alerta."
                )

            else:
                print(
                    "Alerta de falha enviado ao Gmail."
                )

            # Mantenho o erro original para que a futura automação identifique a execução como falha.
            raise