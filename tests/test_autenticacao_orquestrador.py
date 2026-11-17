
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


# Incluo a pasta de ingestão para acessar o orquestrador e os módulos locais que ele já utiliza.
pasta_ingestao = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "ingestao"
)

sys.path.insert(0, str(pasta_ingestao))

import executar_pipeline_marketplace as orquestrador


class TestAutenticacaoOrquestrador(unittest.TestCase):

    def test_utilizar_perfil_local(self):
        # Confirmo que meu ambiente local continua utilizando o perfil configurado no Databricks.
        with patch.dict(os.environ, {}, clear=True):
            argumentos = (
                orquestrador.argumentos_autenticacao_databricks()
            )

        self.assertEqual(
            argumentos,
            ["--profile", orquestrador.perfil_databricks]
        )

    def test_utilizar_credenciais_na_nuvem(self):
        # Na nuvem, utilizo as variáveis de ambiente sem acrescentar o perfil local ao comando.
        ambiente = {
            "GITHUB_ACTIONS": "true",
            "DATABRICKS_HOST": "https://exemplo.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict(os.environ, ambiente, clear=True):
            argumentos = (
                orquestrador.argumentos_autenticacao_databricks()
            )

        self.assertEqual(argumentos, [])

    def test_bloquear_nuvem_sem_credenciais(self):
        # Interrompo a execução quando uma das credenciais necessárias não estiver disponível.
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

                with patch.dict(
                    os.environ,
                    ambiente,
                    clear=True
                ):
                    with self.assertRaises(RuntimeError):
                        orquestrador.argumentos_autenticacao_databricks()


if __name__ == "__main__":
    unittest.main()
