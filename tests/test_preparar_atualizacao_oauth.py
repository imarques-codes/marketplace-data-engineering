
import unittest

from cryptography.fernet import Fernet

from src.autenticacao.preparar_atualizacao_oauth import (
    preparar_atualizacao_oauth
)
from src.autenticacao.criptografia_tokens import (
    descriptografar_tokens
)
from src.autenticacao.versoes_tokens import PADRAO_VERSAO


class TestPrepararAtualizacaoOAuth(unittest.TestCase):

    def setUp(self):
        # Utilizo uma chave temporária e credenciais fictícias para não depender de serviços externos.
        self.chave = Fernet.generate_key()

        self.dados_token = {
            "access_token": "acesso_ficticio",
            "refresh_token": "renovacao_ficticia"
        }

    def test_preparar_atualizacao_valida(self):
        # Confirmo que os três elementos possuem referências consistentes entre si.
        resultado = preparar_atualizacao_oauth(
            self.dados_token,
            self.chave,
            revisao=2
        )

        nome_token = resultado["arquivo_token"]
        manifesto = resultado["manifesto"]
        confirmacao = resultado["confirmacao"]

        self.assertIsNotNone(
            PADRAO_VERSAO.fullmatch(nome_token)
        )

        self.assertEqual(
            manifesto["versao_ativa"],
            nome_token
        )

        identificador = (
            nome_token
            .removeprefix("oauth_")
            .removesuffix(".enc")
        )

        self.assertEqual(
            confirmacao["manifesto"],
            f"manifesto_{identificador}.json"
        )

        self.assertEqual(confirmacao["revisao"], 2)

        # Verifico se consigo recuperar exatamente os dados fictícios que foram criptografados.
        dados_recuperados = descriptografar_tokens(
            resultado["conteudo_criptografado"],
            self.chave
        )

        self.assertEqual(
            dados_recuperados,
            self.dados_token
        )

        # Garanto que nenhum token aparece nos metadados.
        metadados = str(manifesto) + str(confirmacao)

        for valor in self.dados_token.values():
            self.assertNotIn(valor, metadados)

    def test_rejeitar_credenciais_incompletas(self):
        # Não preparo atualizações sem as duas credenciais obrigatórias.
        for campo in ("access_token", "refresh_token"):
            with self.subTest(campo=campo):
                dados = self.dados_token.copy()
                del dados[campo]

                with self.assertRaises(ValueError):
                    preparar_atualizacao_oauth(
                        dados,
                        self.chave,
                        revisao=2
                    )

    def test_rejeitar_revisao_invalida(self):
        # Aceito somente revisões inteiras dentro do intervalo definido.
        for revisao in (0, -1, True, "2", None, 1000000000000):
            with self.subTest(revisao=revisao):
                with self.assertRaises(ValueError):
                    preparar_atualizacao_oauth(
                        self.dados_token,
                        self.chave,
                        revisao=revisao
                    )

    def test_rejeitar_versao_anterior_invalida(self):
        # Impedo que uma referência inválida seja associada ao novo manifesto.
        with self.assertRaises(ValueError):
            preparar_atualizacao_oauth(
                self.dados_token,
                self.chave,
                revisao=2,
                versao_anterior="../token_oauth.json"
            )


if __name__ == "__main__":
    unittest.main()
