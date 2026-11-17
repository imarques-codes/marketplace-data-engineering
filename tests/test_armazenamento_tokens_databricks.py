
import os
import unittest

from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from src.autenticacao import armazenamento_tokens_databricks as armazenamento


class TestArmazenamentoTokensDatabricks(unittest.TestCase):

    def setUp(self):
        # Simulo as credenciais de acesso para testar o módulo sem me conectar ao Databricks real.
        ambiente = patch.dict(
            os.environ,
            {
                "DATABRICKS_HOST": "https://dbc-teste.invalid",
                "DATABRICKS_TOKEN": "token_ficticio"
            }
        )

        ambiente.start()
        self.addCleanup(ambiente.stop)

    def test_salvar_arquivo(self):
        # Confirmo que o upload utiliza PUT e impede a sobrescrita de arquivos existentes.
        resposta = MagicMock()
        resposta.__enter__.return_value.status = 204

        with patch.object(
            armazenamento,
            "urlopen",
            return_value=resposta
        ) as requisicao:
            armazenamento.salvar_arquivo_criptografado(
                "teste.enc",
                b"conteudo_ficticio"
            )

            chamada = requisicao.call_args.args[0]

            self.assertEqual(chamada.get_method(), "PUT")
            self.assertIn("overwrite=false", chamada.full_url)
            self.assertEqual(chamada.data, b"conteudo_ficticio")

    def test_carregar_arquivo(self):
        # Simulo o download e verifico se o conteúdo recebido é devolvido sem alterações.
        resposta = MagicMock()
        resposta.__enter__.return_value.read.return_value = (
            b"conteudo_ficticio"
        )

        with patch.object(
            armazenamento,
            "urlopen",
            return_value=resposta
        ) as requisicao:
            conteudo = armazenamento.carregar_arquivo_criptografado(
                "teste.enc"
            )

            chamada = requisicao.call_args.args[0]

            self.assertEqual(chamada.get_method(), "GET")
            self.assertEqual(conteudo, b"conteudo_ficticio")

    def test_rejeitar_nome_invalido(self):
        # Impedo que o nome do arquivo permita acessar caminhos fora da pasta de controle.
        with self.assertRaises(ValueError):
            armazenamento.preparar_acesso("../tokens.enc")

    def test_arquivo_nao_encontrado(self):
        # Verifico se uma resposta HTTP 404 é identificada sem expor dados de autenticação.
        erro = HTTPError(
            url="https://dbc-teste.invalid",
            code=404,
            msg="Not Found",
            hdrs=None,
            fp=None
        )

        with patch.object(
            armazenamento,
            "urlopen",
            side_effect=erro
        ):
            with self.assertRaises(FileNotFoundError):
                armazenamento.carregar_arquivo_criptografado(
                    "inexistente.enc"
                )


if __name__ == "__main__":
    unittest.main()
