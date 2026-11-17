
import unittest

from datetime import datetime

from src.autenticacao.manifesto_oauth import (
    preparar_manifesto,
    identificar_versao_ativa
)


class TestManifestoOAuth(unittest.TestCase):

    def setUp(self):
        # Utilizo nomes fictícios para validar as regras sem acessar os tokens reais do Mercado Livre.
        self.versao_atual = (
            "oauth_20261118T110000000000Z_bbbbbbbbbbbbbbbb.enc"
        )

        self.versao_anterior = (
            "oauth_20261117T110000000000Z_aaaaaaaaaaaaaaaa.enc"
        )

    def test_criar_manifesto_valido(self):
        # Confirmo que consigo registrar as versões e identificar qual delas está ativa.
        manifesto = preparar_manifesto(
            self.versao_atual,
            self.versao_anterior
        )

        self.assertEqual(
            manifesto["versao_ativa"],
            self.versao_atual
        )

        self.assertEqual(
            manifesto["versao_anterior"],
            self.versao_anterior
        )

        self.assertEqual(
            identificar_versao_ativa(manifesto),
            self.versao_atual
        )

    def test_rejeitar_versao_ativa_invalida(self):
        # Impedo que o manifesto aponte para arquivos fora do padrão OAuth.
        with self.assertRaises(ValueError):
            preparar_manifesto("../token_oauth.json")

    def test_rejeitar_versoes_iguais(self):
        # Não permito registrar o mesmo arquivo como versão atual e anterior.
        with self.assertRaises(ValueError):
            preparar_manifesto(
                self.versao_atual,
                self.versao_atual
            )

    def test_rejeitar_manifesto_sem_versao_ativa(self):
        # Evito utilizar um estado que não identifica explicitamente a versão ativa.
        with self.assertRaises(ValueError):
            identificar_versao_ativa({
                "versao_anterior": self.versao_anterior
            })

    def test_validar_data_confirmacao(self):
        # Confirmo que a data de confirmação foi registrada com informação de fuso.
        manifesto = preparar_manifesto(self.versao_atual)

        data = datetime.fromisoformat(
            manifesto["confirmado_em_utc"]
        )

        self.assertIsNotNone(data.tzinfo)


if __name__ == "__main__":
    unittest.main()
