
import os
import unittest
from unittest.mock import patch

from src.autenticacao.controle_execucao_oauth import (
    validar_executor_oauth
)


class TestControleExecucaoOAuth(unittest.TestCase):

    def setUp(self):
        # Simulo as variáveis de uma execução autorizada, sem acessar o GitHub.
        self.ambiente = {
            "GITHUB_ACTIONS": "true",
            "GITHUB_REPOSITORY": (
                "imarques-codes/marketplace-data-engineering"
            ),
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_WORKFLOW_REF": (
                "imarques-codes/marketplace-data-engineering/"
                ".github/workflows/pipeline_marketplace_diario.yml"
                "@refs/heads/main"
            ),
            "GITHUB_RUN_ID": "123456789"
        }

    def test_aceitar_executor_autorizado(self):
        # Confirmo que o ambiente esperado permite avançar na validação.
        with patch.dict(os.environ, self.ambiente, clear=True):
            resultado = validar_executor_oauth()

        self.assertTrue(resultado)

    def test_bloquear_execucao_local(self):
        # Rejeito a execução quando não existem
        # as variáveis fornecidas pelo GitHub.
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                validar_executor_oauth()

    def test_bloquear_ambiente_nao_autorizado(self):
        # Verifico se alterações no repositório, branch ou workflow bloqueiam a execução.
        alteracoes = {
            "GITHUB_REPOSITORY": "outro/repositorio",
            "GITHUB_REF": "refs/heads/develop",
            "GITHUB_WORKFLOW_REF": "workflow_incorreto"
        }

        for variavel, valor in alteracoes.items():
            with self.subTest(variavel=variavel):
                ambiente = self.ambiente.copy()
                ambiente[variavel] = valor

                with patch.dict(
                    os.environ,
                    ambiente,
                    clear=True
                ):
                    with self.assertRaises(RuntimeError):
                        validar_executor_oauth()

    def test_bloquear_execucao_sem_identificador(self):
        # Não aceito um ambiente sem o identificador da execução.
        ambiente = self.ambiente.copy()
        ambiente.pop("GITHUB_RUN_ID")

        with patch.dict(os.environ, ambiente, clear=True):
            with self.assertRaises(RuntimeError):
                validar_executor_oauth()


if __name__ == "__main__":
    unittest.main()
