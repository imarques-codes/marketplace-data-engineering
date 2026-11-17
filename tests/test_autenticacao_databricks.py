
import os
import subprocess
import unittest
from unittest.mock import patch

from src.ingestao import enviar_arquivos_databricks as modulo


class TestAutenticacaoDatabricks(unittest.TestCase):

    def test_utilizar_perfil_local(self):
        # Confirmo que a execução local continua utilizando meu perfil do Databricks.
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(
                modulo.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(
                    args=[],
                    returncode=0,
                    stdout="arquivo.json"
                )
            ) as executar
        ):
            resultado = modulo.executar_cli(
                ["fs", "ls", "dbfs:/Volumes/teste"]
            )

        self.assertEqual(resultado, "arquivo.json")

        executar.assert_called_once_with(
            [
                "databricks",
                "fs",
                "ls",
                "dbfs:/Volumes/teste",
                "--profile",
                modulo.perfil_databricks
            ],
            capture_output=True,
            text=True,
            check=True
        )

    def test_utilizar_credenciais_na_nuvem(self):
        # Verifico que o GitHub Actions utiliza as variáveis de ambiente, sem perfil local.
        ambiente = {
            "GITHUB_ACTIONS": "true",
            "DATABRICKS_HOST": "https://exemplo.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with (
            patch.dict(os.environ, ambiente, clear=True),
            patch.object(
                modulo.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(
                    args=[],
                    returncode=0,
                    stdout="arquivo.json"
                )
            ) as executar
        ):
            modulo.executar_cli(
                ["fs", "ls", "dbfs:/Volumes/teste"]
            )

        executar.assert_called_once_with(
            [
                "databricks",
                "fs",
                "ls",
                "dbfs:/Volumes/teste"
            ],
            capture_output=True,
            text=True,
            check=True
        )

    def test_bloquear_nuvem_sem_credenciais(self):
        # Não permito executar a CLI quando faltam credenciais no ambiente da nuvem.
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
                        modulo.subprocess,
                        "run"
                    ) as executar
                ):
                    with self.assertRaises(RuntimeError):
                        modulo.executar_cli(["fs", "ls", "teste"])

                    executar.assert_not_called()

    def test_propagacao_falha_cli(self):
        # Mantenho a falha visível para que o orquestrador interrompa o pipeline.
        falha = subprocess.CalledProcessError(
            returncode=1,
            cmd=["databricks", "fs", "ls"]
        )

        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(
                modulo.subprocess,
                "run",
                side_effect=falha
            )
        ):
            with self.assertRaises(
                subprocess.CalledProcessError
            ):
                modulo.executar_cli(
                    ["fs", "ls", "dbfs:/Volumes/teste"]
                )


if __name__ == "__main__":
    unittest.main()
