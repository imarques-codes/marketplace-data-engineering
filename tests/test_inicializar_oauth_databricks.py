
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

from cryptography.fernet import Fernet

from src.autenticacao.inicializar_oauth_databricks import (
    publicar_revisao_inicial
)
from src.autenticacao.preparar_atualizacao_oauth import (
    preparar_atualizacao_oauth
)


class TestInicializarOAuthDatabricks(unittest.TestCase):

    def setUp(self):
        # Utilizo somente dados fictícios.
        self.atualizacao = preparar_atualizacao_oauth(
            dados_token={
                "access_token": "acesso_ficticio",
                "refresh_token": "renovacao_ficticia"
            },
            chave=Fernet.generate_key(),
            revisao=1,
            versao_anterior=None
        )

        self.cliente = Mock()
        self.arquivos = {}

        self.cliente.files.list_directory_contents.return_value = []

        def upload(caminho, conteudo, **opcoes):
            if opcoes.get("overwrite") is not False:
                raise AssertionError(
                    "A sobrescrita deve estar desativada."
                )

            if caminho in self.arquivos:
                raise RuntimeError("Arquivo já existe.")

            self.arquivos[caminho] = conteudo.read()

        def download(caminho):
            if caminho not in self.arquivos:
                raise FileNotFoundError(caminho)

            return SimpleNamespace(
                contents=BytesIO(self.arquivos[caminho])
            )

        self.cliente.files.upload.side_effect = upload
        self.cliente.files.download.side_effect = download

    def test_bloquear_sem_confirmacao(self):
        with self.assertRaises(RuntimeError):
            publicar_revisao_inicial(
                self.cliente,
                self.atualizacao
            )

        self.cliente.files.upload.assert_not_called()

    def test_bloquear_diretorio_nao_vazio(self):
        self.cliente.files.list_directory_contents.return_value = [
            {"name": "arquivo_existente"}
        ]

        with self.assertRaises(RuntimeError):
            publicar_revisao_inicial(
                self.cliente,
                self.atualizacao,
                confirmar=True
            )

        self.cliente.files.upload.assert_not_called()

    def test_publicacao_completa(self):
        resultado = publicar_revisao_inicial(
            self.cliente,
            self.atualizacao,
            confirmar=True
        )

        self.assertEqual(resultado["revisao"], 1)
        self.assertEqual(len(self.arquivos), 3)

        nomes = [
            chamada.args[0].split("/")[-1]
            for chamada in self.cliente.files.upload.call_args_list
        ]

        self.assertTrue(nomes[0].startswith("oauth_"))
        self.assertTrue(nomes[1].startswith("manifesto_"))
        self.assertEqual(
            nomes[2],
            "confirmacao_000000000001.json"
        )

    def test_interromper_se_manifesto_nao_for_confirmado(self):
        download_original = self.cliente.files.download.side_effect

        def download_com_falha(caminho):
            if "/manifesto_" in caminho:
                raise RuntimeError("Falha simulada de leitura.")

            return download_original(caminho)

        self.cliente.files.download.side_effect = download_com_falha

        with self.assertRaises(RuntimeError):
            publicar_revisao_inicial(
                self.cliente,
                self.atualizacao,
                confirmar=True
            )

        self.assertFalse(
            any(
                "/confirmacao_" in caminho
                for caminho in self.arquivos
            )
        )

    def test_bloquear_nova_tentativa_apos_falha_parcial(self):
        # Simulo a gravação da confirmação seguida de uma falha na leitura remota.
        download_original = (
            self.cliente.files.download.side_effect
        )

        def download_com_falha(caminho):
            if caminho.endswith(
                "/confirmacao_000000000001.json"
            ):
                raise RuntimeError(
                    "Falha simulada na confirmação."
                )

            return download_original(caminho)

        self.cliente.files.download.side_effect = (
            download_com_falha
        )

        with self.assertRaises(RuntimeError):
            publicar_revisao_inicial(
                self.cliente,
                self.atualizacao,
                confirmar=True
            )

        # Os três arquivos podem ter sido gravados, mesmo sem a confirmação da leitura.
        self.assertEqual(len(self.arquivos), 3)

        # Simulo o diretório contendo arquivos da tentativa anterior.
        self.cliente.files.list_directory_contents.return_value = [
            {"name": "confirmacao_000000000001.json"}
        ]

        with self.assertRaises(RuntimeError):
            publicar_revisao_inicial(
                self.cliente,
                self.atualizacao,
                confirmar=True
            )

        # Nenhum upload adicional deve ocorrer.
        self.assertEqual(
            self.cliente.files.upload.call_count,
            3
        )

if __name__ == "__main__":
    unittest.main()
