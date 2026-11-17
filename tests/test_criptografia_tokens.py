
import unittest

from cryptography.fernet import Fernet

from src.autenticacao.criptografia_tokens import (
    criptografar_tokens,
    descriptografar_tokens
)


class TestCriptografiaTokens(unittest.TestCase):

    def setUp(self):
        # Utilizo somente credenciais fictícias nos testes.
        self.chave = Fernet.generate_key()

        self.dados = {
            "access_token": "access_teste",
            "refresh_token": "refresh_teste",
            "expires_in": 21600,
            "obtido_em": "2026-11-17T12:00:00+00:00"
        }

    def test_criptografar_e_recuperar(self):
        # Confirmo que consigo recuperar os dados originais.
        conteudo = criptografar_tokens(
            self.dados,
            self.chave
        )

        recuperado = descriptografar_tokens(
            conteudo,
            self.chave
        )

        self.assertEqual(recuperado, self.dados)
        self.assertNotIn(b"refresh_teste", conteudo)

    def test_rejeitar_chave_incorreta(self):
        # Verifico se outra chave é incapaz de acessar os dados.
        conteudo = criptografar_tokens(
            self.dados,
            self.chave
        )

        outra_chave = Fernet.generate_key()

        with self.assertRaises(ValueError):
            descriptografar_tokens(
                conteudo,
                outra_chave
            )

    def test_rejeitar_dados_invalidos(self):
        # Impedo a criptografia de um conteúdo com tipo inesperado.
        with self.assertRaises(ValueError):
            criptografar_tokens(
                ["access_teste", "refresh_teste"],
                self.chave
            )

    def test_rejeitar_conteudo_corrompido(self):
        # Confirmo que a descriptografia rejeita um conteúdo adulterado.
        conteudo = criptografar_tokens(
            self.dados,
            self.chave
        )

        conteudo_adulterado = conteudo[:-1] + (
            b"A" if conteudo[-1:] != b"A" else b"B"
        )

        with self.assertRaises(ValueError):
            descriptografar_tokens(
                conteudo_adulterado,
                self.chave
            )


if __name__ == "__main__":
    unittest.main()
