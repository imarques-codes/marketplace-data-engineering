
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from src.autenticacao import persistencia_remota_oauth as persistencia
from src.autenticacao.criptografia_tokens import descriptografar_tokens


class TestPersistenciaRemotaOAuth(unittest.TestCase):

    def setUp(self):
        # Utilizo referências e credenciais fictícias para validar a integração sem acessar serviços externos.
        self.chave = Fernet.generate_key()

        self.nome_token = (
            "oauth_20261117T110000000000Z_"
            "aaaaaaaaaaaaaaaa.enc"
        )

        self.nome_manifesto = (
            "manifesto_20261117T110000000000Z_"
            "aaaaaaaaaaaaaaaa.json"
        )

        self.referencia = {
            "revisao": 2,
            "manifesto": self.nome_manifesto,
            "arquivo_token": self.nome_token
        }

        self.dados_novos = {
            "access_token": "acesso_novo_ficticio",
            "refresh_token": "renovacao_nova_ficticia",
            "expires_in": 21600
        }

    def test_preparar_persistencia_remota(self):
        # Confirmo que a persistência prepara uma nova revisão e preserva a referência anterior.
        persistir = persistencia.criar_persistencia_remota(
            self.referencia,
            self.chave
        )

        resultado_esperado = {"revisao": 3}

        with patch.object(
            persistencia,
            "publicar_atualizacao_oauth",
            return_value=resultado_esperado
        ) as publicar:
            resultado = persistir(self.dados_novos)

        self.assertEqual(resultado, resultado_esperado)
        publicar.assert_called_once()

        atualizacao = publicar.call_args.args[0]

        self.assertEqual(
            atualizacao["confirmacao"]["revisao"],
            3
        )

        self.assertEqual(
            atualizacao["manifesto"]["versao_anterior"],
            self.nome_token
        )

        # Verifico se os tokens foram criptografados antes de serem encaminhados ao armazenamento.
        dados_recuperados = descriptografar_tokens(
            atualizacao["conteudo_criptografado"],
            self.chave
        )

        self.assertEqual(dados_recuperados, self.dados_novos)

    def test_rejeitar_referencia_invalida(self):
        # Impedo a criação da persistência quando a referência OAuth está incompleta.
        referencia_invalida = {
            "revisao": 2,
            "arquivo_token": self.nome_token
        }

        with self.assertRaises(ValueError):
            persistencia.criar_persistencia_remota(
                referencia_invalida,
                self.chave
            )

    def test_propagacao_de_falha_remota(self):
        # Não considero a persistência concluída quando a publicação apresenta uma falha.
        persistir = persistencia.criar_persistencia_remota(
            self.referencia,
            self.chave
        )

        with patch.object(
            persistencia,
            "publicar_atualizacao_oauth",
            side_effect=RuntimeError(
                "Falha simulada no Databricks."
            )
        ):
            with self.assertRaises(RuntimeError):
                persistir(self.dados_novos)


if __name__ == "__main__":
    unittest.main()
