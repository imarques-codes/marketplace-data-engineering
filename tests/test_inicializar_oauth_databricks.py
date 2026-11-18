
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

from cryptography.fernet import Fernet

from src.autenticacao.inicializar_oauth_databricks import (
    publicar_revisao_inicial,
    diagnosticar_inicializacao
)
from src.autenticacao.preparar_atualizacao_oauth import (
    preparar_atualizacao_oauth
)


class TestInicializarOAuthDatabricks(unittest.TestCase):

    def test_diagnosticar_inicializacao_nao_iniciada(self):
        # Simulo o diretório OAuth vazio.
        self.cliente.files.list_directory_contents.return_value = []

        resultado = diagnosticar_inicializacao(self.cliente)

        self.assertEqual(resultado, "NAO_INICIADA")
        self.cliente.files.upload.assert_not_called()
        self.cliente.files.download.assert_not_called()

    def test_diagnosticar_estrutura_completa(self):
        # Simulo os quatro arquivos da revisão inicial.
        identificador = (
            "20261117T110000000000Z_"
            "aaaaaaaaaaaaaaaa"
        )

        nomes = [
            "reserva_inicializacao.lock",
            f"oauth_{identificador}.enc",
            f"manifesto_{identificador}.json",
            "confirmacao_000000000001.json"
        ]

        self.cliente.files.list_directory_contents.return_value = [
            SimpleNamespace(name=nome)
            for nome in nomes
        ]

        resultado = diagnosticar_inicializacao(self.cliente)

        self.assertEqual(
            resultado,
            "ESTRUTURA_PRESENTE_VALIDACAO_PENDENTE"
        )

        self.cliente.files.upload.assert_not_called()
        self.cliente.files.download.assert_not_called()

    def test_diagnosticar_publicacao_parcial(self):
        # Simulo uma interrupção após a reserva e o arquivo criptografado serem criados.
        nomes = [
            "reserva_inicializacao.lock",
            (
                "oauth_20261117T110000000000Z_"
                "aaaaaaaaaaaaaaaa.enc"
            )
        ]

        self.cliente.files.list_directory_contents.return_value = [
            SimpleNamespace(name=nome)
            for nome in nomes
        ]

        resultado = diagnosticar_inicializacao(self.cliente)

        self.assertEqual(
            resultado,
            "INVESTIGACAO_MANUAL"
        )

        # O diagnóstico nunca deve alterar arquivos.
        self.cliente.files.upload.assert_not_called()
        self.cliente.files.download.assert_not_called()
        self.cliente.files.delete.assert_not_called()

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
        self.assertEqual(len(self.arquivos), 4)

        nomes = [
            chamada.args[0].split("/")[-1]
            for chamada in self.cliente.files.upload.call_args_list
        ]

        self.assertEqual(nomes[0], "reserva_inicializacao.lock")
        self.assertTrue(nomes[1].startswith("oauth_"))
        self.assertTrue(nomes[2].startswith("manifesto_"))
        self.assertEqual(
            nomes[3],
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
        self.assertEqual(len(self.arquivos), 4)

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
            4
        )

    def test_detectar_confirmacao_concorrente(self):
        # Simulo outra execução confirmando a revisão antes da gravação da nossa confirmação.
        upload_original = self.cliente.files.upload.side_effect

        def upload_com_concorrencia(caminho, conteudo, **opcoes):
            if caminho.endswith(
                "/confirmacao_000000000001.json"
            ):
                self.arquivos[caminho] = (
                    b'{"revisao":1,"manifesto":"outro_manifesto.json"}'
                )

                raise RuntimeError(
                    "Revisão confirmada por outra execução."
                )

            return upload_original(
                caminho,
                conteudo,
                **opcoes
            )

        self.cliente.files.upload.side_effect = (
            upload_com_concorrencia
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "divergente"
        ):
            publicar_revisao_inicial(
                self.cliente,
                self.atualizacao,
                confirmar=True
            )

        # A confirmação concorrente deve permanecer intacta.
        caminho_confirmacao = (
            "/Volumes/marketplace/bronze/"
            "arquivos_brutos/_controle_oauth/"
            "confirmacao_000000000001.json"
        )

        self.assertEqual(
            self.arquivos[caminho_confirmacao],
            b'{"revisao":1,"manifesto":"outro_manifesto.json"}'
        )

    def test_bloquear_reserva_de_outra_execucao(self):
        # Simulo uma reserva já criada por outra execução.
        caminho_reserva = (
            "/Volumes/marketplace/bronze/"
            "arquivos_brutos/_controle_oauth/"
            "reserva_inicializacao.lock"
        )

        reserva_existente = b"outro_executor"
        self.arquivos[caminho_reserva] = reserva_existente

        # Simulo uma listagem desatualizada, que ainda informa que o diretório está vazio.
        self.cliente.files.list_directory_contents.return_value = []

        # O mock de upload impede sobrescrever um arquivo que já existe.
        with self.assertRaisesRegex(
            RuntimeError,
            "Não foi possível confirmar a reserva OAuth"
        ):
            publicar_revisao_inicial(
                self.cliente,
                self.atualizacao,
                confirmar=True
            )

        # A função deve tentar apenas criar a reserva.
        self.assertEqual(
            self.cliente.files.upload.call_count,
            1
        )

        # Nenhum token, manifesto ou confirmação deve ser publicado.
        self.assertEqual(
            self.arquivos,
            {caminho_reserva: reserva_existente}
        )

    def test_preservar_reserva_apos_falha_no_token(self):
        # Simulo uma falha após a reserva ter sido criada, mas antes de armazenar o token criptografado.
        upload_original = (
            self.cliente.files.upload.side_effect
        )

        def upload_com_falha(caminho, conteudo, **opcoes):
            if caminho.split("/")[-1].startswith("oauth_"):
                raise RuntimeError(
                    "Falha simulada no upload do token."
                )

            return upload_original(
                caminho,
                conteudo,
                **opcoes
            )

        self.cliente.files.upload.side_effect = (
            upload_com_falha
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "Não foi possível confirmar a publicação OAuth"
        ):
            publicar_revisao_inicial(
                self.cliente,
                self.atualizacao,
                confirmar=True
            )

        # Somente a reserva deve permanecer armazenada.
        self.assertEqual(len(self.arquivos), 1)

        caminho_existente = next(iter(self.arquivos))

        self.assertTrue(
            caminho_existente.endswith(
                "/reserva_inicializacao.lock"
            )
        )

        # Nenhuma exclusão automática deve acontecer.
        self.cliente.files.delete.assert_not_called()

        # Houve tentativa de gravar a reserva e o token.
        self.assertEqual(
            self.cliente.files.upload.call_count,
            2
        )

if __name__ == "__main__":
    unittest.main()
