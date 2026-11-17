
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


# Incluo o diretório de ingestão porque o monitoramento ainda utiliza o import local de registrar_execucao.
PASTA_INGESTAO = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "ingestao"
)

sys.path.insert(0, str(PASTA_INGESTAO))

import monitorar_job_databricks as monitoramento


class TestAutenticacaoMonitoramentoDatabricks(unittest.TestCase):

    def setUp(self):
        # Utilizo uma resposta fictícia para não consultar nenhuma execução real.
        self.dados_job = {
            "run_id": 123456,
            "state": {
                "life_cycle_state": "TERMINATED",
                "result_state": "SUCCESS"
            }
        }

    def test_utilizar_perfil_local(self):
        # Confirmo que o monitoramento local continua utilizando meu perfil.
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(
                monitoramento.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(
                    args=[],
                    returncode=0,
                    stdout=json.dumps(self.dados_job)
                )
            ) as executar
        ):
            resultado = monitoramento.consultar_execucao(123456)

        self.assertEqual(resultado, self.dados_job)

        executar.assert_called_once_with(
            [
                "databricks",
                "jobs",
                "get-run",
                "123456",
                "--profile",
                monitoramento.perfil_databricks
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=60
        )

    def test_utilizar_credenciais_na_nuvem(self):
        # Na nuvem, verifico que o comando não depende do perfil local.
        ambiente = {
            "GITHUB_ACTIONS": "true",
            "DATABRICKS_HOST": "https://exemplo.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with (
            patch.dict(os.environ, ambiente, clear=True),
            patch.object(
                monitoramento.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(
                    args=[],
                    returncode=0,
                    stdout=json.dumps(self.dados_job)
                )
            ) as executar
        ):
            resultado = monitoramento.consultar_execucao(123456)

        self.assertEqual(resultado, self.dados_job)

        executar.assert_called_once_with(
            ["databricks", "jobs", "get-run", "123456"],
            capture_output=True,
            text=True,
            check=True,
            timeout=60
        )

    def test_bloquear_nuvem_sem_credenciais(self):
        # Interrompo a consulta quando falta uma das credenciais necessárias.
        for variavel_ausente in (
            "DATABRICKS_HOST",
            "DATABRICKS_TOKEN"
        ):
            with self.subTest(variavel=variavel_ausente):
                ambiente = {
                    "GITHUB_ACTIONS": "true",
                    "DATABRICKS_HOST": "https://exemplo.databricks.com",
                    "DATABRICKS_TOKEN": "token_ficticio"
                }

                ambiente.pop(variavel_ausente)

                with (
                    patch.dict(os.environ, ambiente, clear=True),
                    patch.object(
                        monitoramento.subprocess,
                        "run"
                    ) as executar
                ):
                    with self.assertRaises(RuntimeError):
                        monitoramento.consultar_execucao(123456)

                    executar.assert_not_called()

    def test_propagar_falha_da_cli(self):
        # Preservo a falha da CLI para que o orquestrador interrompa o pipeline.
        falha = subprocess.CalledProcessError(
            returncode=1,
            cmd=["databricks", "jobs", "get-run"]
        )

        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(
                monitoramento.subprocess,
                "run",
                side_effect=falha
            )
        ):
            with self.assertRaises(
                subprocess.CalledProcessError
            ):
                monitoramento.consultar_execucao(123456)


if __name__ == "__main__":
    unittest.main()
