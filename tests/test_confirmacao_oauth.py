
import unittest

from src.autenticacao.confirmacao_oauth import (
    preparar_confirmacao,
    identificar_manifesto_ativo
)


class TestConfirmacaoOAuth(unittest.TestCase):

    def setUp(self):
        # Utilizo nomes fictícios para validar o controle sem acessar os tokens reais do Mercado Livre.
        self.primeiro_manifesto = (
            "manifesto_20261117T110000000000Z_"
            "aaaaaaaaaaaaaaaa.json"
        )

        self.segundo_manifesto = (
            "manifesto_20261118T110000000000Z_"
            "bbbbbbbbbbbbbbbb.json"
        )

    def test_preparar_confirmacao_valida(self):
        # Confirmo que o registro contém somente o manifesto e seu número de revisão.
        resultado = preparar_confirmacao(
            self.primeiro_manifesto, 1
        )

        self.assertEqual(resultado, {
            "revisao": 1,
            "manifesto": self.primeiro_manifesto
        })

    def test_identificar_maior_revisao(self):
        # Verifico se a seleção utiliza a maior revisão, independentemente da ordem dos registros.
        primeira = preparar_confirmacao(
            self.primeiro_manifesto, 1
        )

        segunda = preparar_confirmacao(
            self.segundo_manifesto, 2
        )

        resultado = identificar_manifesto_ativo(
            [segunda, primeira]
        )

        self.assertEqual(
            resultado,
            self.segundo_manifesto
        )

    def test_rejeitar_revisoes_duplicadas(self):
        # Impedo que dois manifestos diferentes sejam registrados com a mesma revisão.
        primeira = preparar_confirmacao(
            self.primeiro_manifesto, 1
        )

        segunda = preparar_confirmacao(
            self.segundo_manifesto, 1
        )

        with self.assertRaises(ValueError):
            identificar_manifesto_ativo(
                [primeira, segunda]
            )

    def test_rejeitar_lista_vazia(self):
        # Não considero nenhuma versão ativa quando não existem confirmações.
        with self.assertRaises(ValueError):
            identificar_manifesto_ativo([])

    def test_rejeitar_revisao_invalida(self):
        # Aceito somente números inteiros positivos, impedindo valores booleanos ou textos.
        valores_invalidos = [0, -1, True, "2", None]

        for revisao in valores_invalidos:
            with self.subTest(revisao=revisao):
                with self.assertRaises(ValueError):
                    preparar_confirmacao(
                        self.primeiro_manifesto,
                        revisao
                    )

    def test_rejeitar_registros_invalidos(self):
        # Bloqueio nomes fora do padrão e campos adicionais que não pertencem ao registro.
        with self.assertRaises(ValueError):
            preparar_confirmacao(
                "../manifesto_oauth.json", 1
            )

        registro = {
            "revisao": 1,
            "manifesto": self.primeiro_manifesto,
            "refresh_token": "token_ficticio"
        }

        with self.assertRaises(ValueError):
            identificar_manifesto_ativo([registro])


if __name__ == "__main__":
    unittest.main()
