
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from src.autenticacao import publicar_atualizacao_oauth as publicador
from src.autenticacao.preparar_atualizacao_oauth import (
    preparar_atualizacao_oauth
)


class TestPublicarAtualizacaoOAuth(unittest.TestCase):

    def setUp(self):
        # Preparo uma atualização fictícia para verificar a publicação sem acessar serviços externos.
        self.atualizacao = preparar_atualizacao_oauth(
            {
                "access_token": "acesso_ficticio",
                "refresh_token": "renovacao_ficticia"
            },
            Fernet.generate_key(),
            revisao=2
        )

        self.mocks = {}

        nomes_funcoes = [
            "salvar_arquivo_criptografado",
            "carregar_arquivo_criptografado",
            "salvar_manifesto_versionado",
            "carregar_manifesto_versionado",
            "salvar_registro_confirmacao",
            "carregar_registro_confirmacao"
        ]

        for nome in nomes_funcoes:
            substituicao = patch.object(publicador, nome)
            self.mocks[nome] = substituicao.start()
            self.addCleanup(substituicao.stop)

        # Simulo respostas coerentes com os dados preparados para a atualização.
        self.mocks[
            "carregar_arquivo_criptografado"
        ].return_value = self.atualizacao[
            "conteudo_criptografado"
        ]

        self.mocks[
            "salvar_manifesto_versionado"
        ].return_value = self.atualizacao[
            "confirmacao"
        ]["manifesto"]

        self.mocks[
            "carregar_manifesto_versionado"
        ].return_value = self.atualizacao["manifesto"]

        self.mocks[
            "salvar_registro_confirmacao"
        ].return_value = "confirmacao_000000000002.json"

        self.mocks[
            "carregar_registro_confirmacao"
        ].return_value = self.atualizacao["confirmacao"]

    def test_publicacao_completa(self):
        # Confirmo que a publicação termina somente quando os três elementos são verificados.
        resultado = publicador.publicar_atualizacao_oauth(
            self.atualizacao
        )

        self.assertEqual(resultado["revisao"], 2)

        self.assertEqual(
            resultado["arquivo_token"],
            self.atualizacao["arquivo_token"]
        )

        self.assertEqual(
            resultado["manifesto"],
            self.atualizacao["confirmacao"]["manifesto"]
        )

        for nome in self.mocks:
            self.mocks[nome].assert_called_once()

    def test_interromper_se_token_remoto_divergir(self):
        # Não publico o manifesto quando o arquivo recuperado não corresponde ao original.
        self.mocks[
            "carregar_arquivo_criptografado"
        ].return_value = b"conteudo_diferente"

        with self.assertRaises(RuntimeError):
            publicador.publicar_atualizacao_oauth(
                self.atualizacao
            )

        self.mocks[
            "salvar_manifesto_versionado"
        ].assert_not_called()

        self.mocks[
            "salvar_registro_confirmacao"
        ].assert_not_called()

    def test_interromper_se_manifesto_falhar(self):
        # Interrompo a publicação quando não consigo confirmar o manifesto após uma falha de gravação.
        self.mocks[
            "salvar_manifesto_versionado"
        ].side_effect = RuntimeError(
            "Resposta da gravação perdida."
        )

        self.mocks[
            "carregar_manifesto_versionado"
        ].side_effect = RuntimeError(
            "Falha na consulta remota."
        )

        with self.assertRaises(RuntimeError):
            publicador.publicar_atualizacao_oauth(
                self.atualizacao
            )

        self.mocks[
            "salvar_registro_confirmacao"
        ].assert_not_called()

    def test_detectar_confirmacao_divergente(self):
        # Não considero a operação concluída quando a confirmação recuperada está inconsistente.
        self.mocks[
            "carregar_registro_confirmacao"
        ].return_value = {
            "revisao": 3,
            "manifesto": self.atualizacao[
                "confirmacao"
            ]["manifesto"]
        }

        with self.assertRaises(RuntimeError):
            publicador.publicar_atualizacao_oauth(
                self.atualizacao
            )

    def test_recuperar_upload_com_resposta_perdida(self):
        # Simulo uma falha na resposta do upload, mas confirmo que o arquivo foi armazenado.
        self.mocks[
            "salvar_arquivo_criptografado"
        ].side_effect = RuntimeError(
            "Resposta do upload perdida."
        )

        resultado = publicador.publicar_atualizacao_oauth(
            self.atualizacao
        )

        self.assertEqual(resultado["revisao"], 2)

        self.mocks[
            "carregar_arquivo_criptografado"
        ].assert_called_once()

        self.mocks[
            "salvar_registro_confirmacao"
        ].assert_called_once()

    def test_interromper_upload_sem_confirmacao_remota(self):
        # Não continuo a publicação quando falham tanto o upload quanto a verificação remota.
        self.mocks[
            "salvar_arquivo_criptografado"
        ].side_effect = RuntimeError(
            "Falha de comunicação."
        )

        self.mocks[
            "carregar_arquivo_criptografado"
        ].side_effect = RuntimeError(
            "Leitura remota indisponível."
        )

        with self.assertRaises(RuntimeError):
            publicador.publicar_atualizacao_oauth(
                self.atualizacao
            )

        self.mocks[
            "salvar_manifesto_versionado"
        ].assert_not_called()

        self.mocks[
            "salvar_registro_confirmacao"
        ].assert_not_called()

    def test_recuperar_manifesto_com_resposta_perdida(self):
        # Simulo a perda da resposta de gravação, mas confirmo que o manifesto foi armazenado.
        self.mocks[
            "salvar_manifesto_versionado"
        ].side_effect = RuntimeError(
            "Resposta do manifesto perdida."
        )

        resultado = publicador.publicar_atualizacao_oauth(
            self.atualizacao
        )

        self.assertEqual(resultado["revisao"], 2)

        self.mocks[
            "carregar_manifesto_versionado"
        ].assert_called_once()

        self.mocks[
            "salvar_registro_confirmacao"
        ].assert_called_once()

    def test_recuperar_confirmacao_com_resposta_perdida(self):
        # Confirmo que uma revisão já gravada pode ser verificada após a perda da resposta.
        self.mocks[
            "salvar_registro_confirmacao"
        ].side_effect = RuntimeError(
            "Resposta da confirmação perdida."
        )

        resultado = publicador.publicar_atualizacao_oauth(
            self.atualizacao
        )

        self.assertEqual(
            resultado["confirmacao"],
            "confirmacao_000000000002.json"
        )

        self.mocks[
            "carregar_registro_confirmacao"
        ].assert_called_once_with(2)

if __name__ == "__main__":
    unittest.main()
