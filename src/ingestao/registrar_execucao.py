
import json
from datetime import datetime, timezone
from pathlib import Path

pasta_projeto = Path(__file__).resolve().parents[2]
pasta_logs = pasta_projeto / "logs"


def registrar_evento(etapa, status, mensagem, id_execucao=None):
    # Mantenho um histórico dos eventos do pipeline para consultar execuções e investigar possíveis falhas.
    pasta_logs.mkdir(parents=True, exist_ok=True)

    momento = datetime.now(timezone.utc)

    registro = {
        "registrado_em_utc": momento.isoformat(timespec="seconds"),
        "etapa": etapa,
        "status": status,
        "mensagem": mensagem,
        "run_id": id_execucao
    }

    nome_arquivo = f"pipeline_{momento:%Y-%m-%d}.jsonl"
    caminho_arquivo = pasta_logs / nome_arquivo

    # Registro cada evento em uma linha JSON, preservando os registros anteriores do mesmo dia.
    with caminho_arquivo.open("a", encoding="utf-8") as arquivo:
        arquivo.write(
            json.dumps(registro, ensure_ascii=False) + "\n"
        )

    return caminho_arquivo
