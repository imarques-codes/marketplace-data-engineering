
import json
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

    mensagem = EmailMessage()

    mensagem["Subject"] = (
        f"[Marketplace Data Engineering] {status} - {etapa}"
    )

    corpo = (
        "Relatório de execução do pipeline\n\n"
        f"Status: {status}\n"
        f"Etapa: {etapa}\n"
        f"Horário: {horario:%d/%m/%Y %H:%M:%S}\n"
        f"Run ID: {evento.get('run_id') or 'Não disponível'}\n\n"
        "Detalhes:\n"
        f"{evento['mensagem']}\n"
    )

    mensagem.set_content(corpo)

    return mensagem


if __name__ == "__main__":
    evento = consultar_ultimo_resultado()
    email = preparar_email(evento)

    print(f"Assunto: {email['Subject']}")
    print()
    print(email.get_content())
    print("Prévia gerada. Nenhum e-mail foi enviado.")
