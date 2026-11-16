
import json
import os
import smtplib
import ssl
from dotenv import load_dotenv
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

pasta_projeto = Path(__file__).resolve().parents[2]
pasta_logs = pasta_projeto / "logs"


def consultar_ultimo_resultado():
    # Consulto o histórico para recuperar a última execução concluída ou falha registrada.
    arquivos = sorted(
        pasta_logs.glob("pipeline_*.jsonl"),
        reverse=True
    )

    for arquivo in arquivos:
        linhas = arquivo.read_text(
            encoding="utf-8"
        ).splitlines()

        for linha in reversed(linhas):
            evento = json.loads(linha)

            if (
                evento.get("status") == "FALHA"
                or evento.get("etapa") == "resultado_job"
            ):
                return evento

    raise FileNotFoundError(
        "Nenhum resultado de execução encontrado nos logs."
    )


def preparar_email(evento):
    # Organizo as informações da execução em uma mensagem que futuramente será enviada por e-mail.
    status = evento["status"]
    etapa = evento["etapa"]

    horario = datetime.fromisoformat(
        evento["registrado_em_utc"]
    ).astimezone(
        ZoneInfo("America/Sao_Paulo")
    )

    # Recupero o Run ID para montar o link da execução quando o processamento chegou ao Databricks.
    id_execucao = evento.get("run_id")

    load_dotenv(pasta_projeto / ".env")

    url_base_job = os.getenv("DATABRICKS_URL_JOB", "").rstrip("/")

    link_execucao = (
        f"{url_base_job}/{id_execucao}"
        if id_execucao and url_base_job
        else "Não disponível"
    )


    mensagem = EmailMessage()

    mensagem["Subject"] = (
        f"[Marketplace Data Engineering] {status} - {etapa}"
    )

    corpo = (
        "Relatório de execução do pipeline\n\n"
        f"Status: {status}\n"
        f"Etapa: {etapa}\n"
        f"Horário: {horario:%d/%m/%Y %H:%M:%S}\n"
        f"Run ID: {id_execucao or 'Não disponível'}\n"
        f"Link do Databricks: {link_execucao}\n\n"
        "Detalhes:\n"
        f"{evento['mensagem']}\n"
    )

    mensagem.set_content(corpo)

    return mensagem


def enviar_email(mensagem):
    # Carrego as configurações privadas do Gmail
    # sem armazenar credenciais no código.
    load_dotenv(pasta_projeto / ".env")

    remetente = os.getenv("GMAIL_REMETENTE")
    destinatario = os.getenv("GMAIL_DESTINATARIO")
    senha_app = os.getenv("GMAIL_SENHA_APP")

    if not all([remetente, destinatario, senha_app]):
        raise ValueError(
            "Configurações do Gmail incompletas no .env."
        )

    mensagem["From"] = remetente
    mensagem["To"] = destinatario

    # Envio o relatório utilizando uma conexão criptografada com o servidor SMTP do Gmail.
    contexto_ssl = ssl.create_default_context()

    with smtplib.SMTP_SSL(
        "smtp.gmail.com",
        465,
        context=contexto_ssl,
        timeout=30
    ) as servidor:
        servidor.login(remetente, senha_app)
        servidor.send_message(mensagem)

    print("Relatório enviado ao servidor Gmail com sucesso.")


def resumir_job(dados):
    # Organizo os resultados reais do Databricks para
    # apresentar as informações no relatório por e-mail.
    estado = dados.get("state") or {}
    tarefas = dados.get("tasks") or []

    resultado = (
        estado.get("result_state")
        or estado.get("life_cycle_state")
        or "DESCONHECIDO"
    )

    inicio = dados.get("start_time")
    fim = dados.get("end_time")

    if inicio is not None and fim is not None and fim >= inicio:
        duracao = f"{(fim - inicio) / 1000:.1f} segundos"
    else:
        duracao = "Não disponível"

    tarefas_sucesso = sum(
        1
        for tarefa in tarefas
        if (tarefa.get("state") or {}).get("result_state") == "SUCCESS"
    )

    linhas = [
        f"Resultado do Job: {resultado}",
        f"Duração: {duracao}",
        f"Tarefas concluídas: {tarefas_sucesso} de {len(tarefas)}",
        "",
        "Resultado por tarefa:"
    ]

    for tarefa in tarefas:
        estado_tarefa = tarefa.get("state") or {}

        resultado_tarefa = (
            estado_tarefa.get("result_state")
            or estado_tarefa.get("life_cycle_state")
            or "DESCONHECIDO"
        )

        linhas.append(
            f"- {tarefa.get('task_key', 'desconhecida')}: "
            f"{resultado_tarefa}"
        )

    return "\n".join(linhas)

def resumir_falhas_job(dados):
    # Identifico quais tarefas não terminaram com sucesso para facilitar a investigação de problemas no pipeline.
    tarefas = dados.get("tasks") or []
    tarefas_com_problema = []

    for tarefa in tarefas:
        nome = tarefa.get("task_key", "desconhecida")
        estado = tarefa.get("state") or {}

        resultado = (
            estado.get("result_state")
            or estado.get("life_cycle_state")
            or "DESCONHECIDO"
        )

        if resultado != "SUCCESS":
            tarefas_com_problema.append(
                f"- {nome}: {resultado}"
            )

    if not tarefas_com_problema:
        return "Nenhuma tarefa com problema identificada."

    return (
        "Tarefas que não concluíram com sucesso:\n"
        + "\n".join(tarefas_com_problema)
    )



if __name__ == "__main__":
    evento = consultar_ultimo_resultado()
    email = preparar_email(evento)

    print(f"Assunto: {email['Subject']}")
    print()
    print(email.get_content())
    print("Prévia gerada. Nenhum e-mail foi enviado.")
