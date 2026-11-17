
import json
import os
import runpy
import subprocess
import sys
import unittest

from pathlib import Path
from unittest.mock import patch


pasta_projeto = Path(__file__).resolve().parents[1]
pasta_ingestao = pasta_projeto / "src" / "ingestao"

sys.path.insert(0, str(pasta_ingestao))

import notificar_pipeline


class FalhaSimuladaDatabricks(RuntimeError):

    def __init__(self, mensagem):
        super().__init__(mensagem)
        self.run_id = 123456789


class TestAlertaJob(unittest.TestCase):

    def test_preparar_alerta_com_diagnostico(self):
        # Simulo uma execução em que a Silver falhou e a Gold não chegou a ser processada.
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
            # Retorno dados fictícios e rejeito qualquer comando externo que não esteja previsto.
            self.assertEqual(
                comando[:3],
                ["databricks", "jobs", "get-run"]
            )

            return subprocess.CompletedProcess(
                args=comando,
                returncode=0,
                stdout=json.dumps(dados_simulados),
                stderr=""
            )

        arquivo_orquestrador = (
            pasta_ingestao / "executar_pipeline_marketplace.py"
        )

        # Isolo o teste do GitHub Actions e simulo a consulta ao Databricks e o envio do Gmail.
        with (
            patch.dict(
                os.environ,
                {"GITHUB_ACTIONS": "false"}
            ),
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
            # Espero que o orquestrador preserve a falha original após preparar a notificação.
            with self.assertRaises(FalhaSimuladaDatabricks):
                runpy.run_path(
                    str(arquivo_orquestrador),
                    run_name="__main__",
                    init_globals={
                        "RuntimeError": FalhaSimuladaDatabricks
                    }
                )

        # Confirmo que apenas um alerta foi preparado.
        self.assertEqual(len(emails_preparados), 1)

        conteudo = emails_preparados[0].get_content()

        # Verifico se o e-mail apresenta o diagnóstico
        # correto sem realizar nenhum envio real.
        self.assertIn("Status: FALHA", conteudo)
        self.assertIn("Run ID: 123456789", conteudo)
        self.assertIn("silver_categorias: FAILED", conteudo)
        self.assertIn("gold_categorias: SKIPPED", conteudo)


if __name__ == "__main__":
    unittest.main()
