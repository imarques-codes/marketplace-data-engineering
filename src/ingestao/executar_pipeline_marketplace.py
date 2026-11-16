
import argparse
import json
import subprocess
import sys
from pathlib import Path
from registrar_execucao import registrar_evento

pasta_projeto = Path(__file__).resolve().parents[2]
pasta_ingestao = pasta_projeto / "src" / "ingestao"

perfil_databricks = "dbc-17616f0d-1422"
id_job = "393987288178277"

scripts = [
    "consultar_categorias.py",
    "consultar_tendencias.py",
    "enviar_arquivos_databricks.py"
]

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

            raise subprocess.CalledProcessError(
                codigo_saida,
                comando
            )

    except OSError as erro:
        registrar_evento(
            etapa,
            "FALHA",
            f"Falha ao iniciar o processo: {type(erro).__name__}"
        )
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
            "--profile",
            perfil_databricks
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
    # Registro o monitoramento para identificar se o processamento Bronze, Silver e Gold terminou corretamente.
    executar_comando([
        sys.executable,
        str(pasta_ingestao / "monitorar_job_databricks.py"),
        str(id_execucao)
    ], etapa="monitoramento_job")

if __name__ == "__main__":
    argumentos = argparse.ArgumentParser()

    argumentos.add_argument(
        "--executar",
        action="store_true",
        help="Executa a coleta, sincronização e o Job"
    )
    opcoes = argumentos.parse_args()

    # Mantenho uma simulação como comportamento padrão para evitar executar o pipeline por acidente.
    for nome_script in scripts:
        caminho = pasta_ingestao / nome_script

        if not caminho.is_file():
            raise FileNotFoundError(
                f"Script não encontrado: {caminho}"
            )

    if not opcoes.executar:
        print("Simulação do pipeline")
        print("1. Consultar categorias")
        print("2. Consultar tendências")
        print("3. Sincronizar arquivos JSON")
        print("4. Acionar Job Medallion")
        print("Nenhuma operação foi executada.")
    else:
        executar_pipeline()
