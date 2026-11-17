
import json
import subprocess
import sys
import time
import os
from registrar_execucao import registrar_evento

perfil_databricks = "dbc-17616f0d-1422"


def consultar_execucao(id_execucao):
    # Consulto o estado do Job sem iniciar outra execução.
    comando = [
        "databricks",
        "jobs",
        "get-run",
        str(id_execucao)
    ]

    if os.getenv("GITHUB_ACTIONS") == "true":
        # Na nuvem, utilizo as credenciais configuradas no GitHub Actions, sem depender do perfil local.
        if not os.getenv("DATABRICKS_HOST") or not os.getenv("DATABRICKS_TOKEN"):
            raise RuntimeError(
                "Credenciais do Databricks não configuradas na nuvem."
            )
    else:
        # No meu computador, mantenho o perfil utilizado durante o desenvolvimento.
        comando.extend([
            "--profile",
            perfil_databricks
        ])

    resultado = subprocess.run(
        comando,
        capture_output=True,
        text=True,
        check=True,
        timeout=60
    )

    return json.loads(resultado.stdout)


def verificar_resultado(dados):
    estado = dados.get("state", {})
    situacao = estado.get("life_cycle_state", "DESCONHECIDO")
    resultado = estado.get("result_state", "DESCONHECIDO")

    print(f"\nRun ID: {dados.get('run_id')}")
    print(f"Situação: {situacao}")
    print(f"Resultado: {resultado}")

    print("\nTarefas do pipeline:")

    for tarefa in dados.get("tasks", []):
        nome = tarefa.get("task_key", "Não identificado")
        estado_tarefa = tarefa.get("state", {})

        resultado_tarefa = (
            estado_tarefa.get("result_state")
            or estado_tarefa.get("life_cycle_state")
            or "DESCONHECIDO"
        )

        print(f"{nome}: {resultado_tarefa}")

        if resultado_tarefa != "SUCCESS":
            mensagem = estado_tarefa.get("state_message")

            if mensagem:
                print(f"Detalhes: {mensagem}")

    if dados.get("run_page_url"):
        print(f"\nDetalhes no Databricks: {dados['run_page_url']}")

    # Calculo a duração real do Job usando os horários de início e término informados pelo Databricks.
    inicio_job = dados.get("start_time")
    fim_job = dados.get("end_time")

    duracao_segundos = None

    if inicio_job is not None and fim_job is not None:
        if fim_job >= inicio_job:
            duracao_segundos = round(
                (fim_job - inicio_job) / 1000, 1
            )

    # Identifico as tarefas que não terminaram com sucesso.
    tarefas_com_problema = [
        tarefa.get("task_key", "desconhecida")
        for tarefa in dados.get("tasks", [])
        if tarefa.get("state", {}).get("result_state") != "SUCCESS"
    ]

    sucesso = situacao == "TERMINATED" and resultado == "SUCCESS"

    mensagem = (
        f"Situação: {situacao}; "
        f"Resultado: {resultado}; "
        f"Duração: {duracao_segundos} segundos; "
        f"Tarefas sem sucesso: {', '.join(tarefas_com_problema) or 'nenhuma'}"
    )

    # Registro o resultado final para consultar o histórico e preparar as notificações de sucesso ou falha.
    registrar_evento(
        etapa="resultado_job",
        status="SUCESSO" if sucesso else "FALHA",
        mensagem=mensagem,
        id_execucao=dados.get("run_id")
    )

    if sucesso:
        print("\nPipeline concluído com sucesso.")
        print(f"Duração do Job: {duracao_segundos} segundos")
    else:
        raise SystemExit("Pipeline encerrado sem sucesso.")



def acompanhar_execucao(id_execucao):
    # Acompanho a execução até o Databricks informar o resultado final, sem criar novas execuções.
    inicio = time.monotonic()
    limite_segundos = 45 * 60
    intervalo_consulta = 15
    ultima_situacao = None

    print(f"Monitorando o Job. Run ID: {id_execucao}")

    while True:
        dados = consultar_execucao(id_execucao)

        estado = dados.get("state", {})
        situacao = estado.get("life_cycle_state", "DESCONHECIDO")

        if situacao != ultima_situacao:
            print(f"Situação atual: {situacao}")
            ultima_situacao = situacao

        if situacao in ("TERMINATED", "SKIPPED", "INTERNAL_ERROR"):
            verificar_resultado(dados)
            return

        if time.monotonic() - inicio >= limite_segundos:
            raise SystemExit(
                "Tempo limite de monitoramento atingido. "
                "Verifique se o Job continua em execução no Databricks."
            )

        time.sleep(intervalo_consulta)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(
            "Informe o Run ID da execução que deseja monitorar."
        )

    acompanhar_execucao(sys.argv[1])
