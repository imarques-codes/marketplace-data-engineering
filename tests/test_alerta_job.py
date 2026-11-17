
import json
import runpy
import subprocess
import sys

from pathlib import Path
from unittest.mock import patch


pasta_projeto = Path(__file__).resolve().parents[1]
pasta_ingestao = pasta_projeto / "src" / "ingestao"

sys.path.insert(0, str(pasta_ingestao))

import notificar_pipeline


# Simulo uma falha que já possui um Run ID associado.
class FalhaSimuladaDatabricks(RuntimeError):
    def __init__(self, mensagem):
        super().__init__(mensagem)
        self.run_id = 123456789


# Represento uma execução em que a Silver falhou e a Gold não chegou a ser processada.
dados_simulados = {
    "run_id": 123456789,
    "tasks": [
        {
            "task_key": "bronze_categorias",
            "state": {"result_state": "SUCCESS"}
        },
        {
            "task_key": "silver_categorias",
            "state": {"result_state": "FAILED"}
        },
        {
            "task_key": "gold_categorias",
            "state": {"result_state": "SKIPPED"}
        }
    ]
}

emails_preparados = []


def simular_consulta_databricks(comando, **opcoes):
    # Substituo a consulta externa pelos dados fictícios.
    if comando[:3] != ["databricks", "jobs", "get-run"]:
        raise AssertionError("Comando externo inesperado.")

    return subprocess.CompletedProcess(
        args=comando,
        returncode=0,
        stdout=json.dumps(dados_simulados),
        stderr=""
    )


arquivo_orquestrador = (
    pasta_ingestao / "executar_pipeline_marketplace.py"
)

# Executo o tratamento de falhas sem acessar o Databricks ou enviar mensagens reais pelo Gmail.
with (
    patch.object(
        sys,
        "argv",
        [str(arquivo_orquestrador), "--testar-alerta"]
    ),
    patch(
        "subprocess.run",
        side_effect=simular_consulta_databricks
    ),
    patch.object(
        notificar_pipeline,
        "enviar_email",
        side_effect=emails_preparados.append
    )
):
    try:
        runpy.run_path(
            str(arquivo_orquestrador),
            run_name="__main__",
            init_globals={
                "RuntimeError": FalhaSimuladaDatabricks
            }
        )

    except FalhaSimuladaDatabricks:
        print("Falha simulada identificada corretamente.")


# Verifico se o orquestrador preparou o alerta esperado.
assert len(emails_preparados) == 1

conteudo = emails_preparados[0].get_content()

assert "Status: FALHA" in conteudo
assert "Run ID: 123456789" in conteudo
assert "silver_categorias: FAILED" in conteudo
assert "gold_categorias: SKIPPED" in conteudo

print("Diagnóstico das tarefas validado.")
print("Alerta de falha preparado corretamente.")
print("Nenhum e-mail real foi enviado.")
