
import unittest
import json
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch, call

from cryptography.fernet import Fernet

from src.autenticacao.inicializar_oauth_databricks import (
    publicar_revisao_inicial,
    diagnosticar_inicializacao,
    validar_conteudo_inicializacao,
    publicar_e_validar_revisao_inicial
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
    def test_validar_conteudo_bloqueia_publicacao_incompleta(self):
        # Simulo uma inicialização interrompida após criar a reserva.
        cliente = Mock()

        cliente.files.list_directory_contents.return_value = [
            SimpleNamespace(name="reserva_inicializacao.lock")
        ]

        # Confirmo que a validação interrompe a operação com segurança.
        with self.assertRaisesRegex(
            RuntimeError,
            "Estrutura OAuth incompleta ou inesperada"
        ):
            validar_conteudo_inicializacao(
                cliente,
                chave="CHAVE_FICTICIA_NAO_UTILIZADA"
            )

        # Verifico que nenhum token foi lido ou arquivo modificado.
        cliente.files.download.assert_not_called()
        cliente.files.upload.assert_not_called()

    def test_validar_conteudo_inicializacao_valida(self):
        # Preparo uma revisão inicial com tokens totalmente fictícios.
        chave = Fernet.generate_key().decode("ascii")

        dados_token = {
            "access_token": "ACCESS_TOKEN_FICTICIO",
            "refresh_token": "REFRESH_TOKEN_FICTICIO",
            "expires_in": 21600,
            "obtido_em": "2026-11-18T12:00:00+00:00"
        }

        atualizacao = preparar_atualizacao_oauth(
            dados_token=dados_token,
            chave=chave,
            revisao=1
        )

        nome_token = atualizacao["arquivo_token"]

        identificador = (
            nome_token.removeprefix("oauth_").removesuffix(".enc")
        )

        nome_manifesto = f"manifesto_{identificador}.json"
        nome_confirmacao = "confirmacao_000000000001.json"

        # Simulo os quatro arquivos publicados no Databricks.
        conteudos = {
            "reserva_inicializacao.lock": b"RESERVA_FICTICIA",
            nome_token: atualizacao["conteudo_criptografado"],
            nome_manifesto: json.dumps(
                atualizacao["manifesto"]
            ).encode("utf-8"),
            nome_confirmacao: json.dumps(
                atualizacao["confirmacao"]
            ).encode("utf-8")
        }

        cliente = Mock()

        cliente.files.list_directory_contents.return_value = [
            SimpleNamespace(name=nome)
            for nome in conteudos
        ]

        # Simulo a leitura dos arquivos sem acessar o Databricks real.
        def simular_download(caminho):
            nome = caminho.rsplit("/", 1)[-1]

            return SimpleNamespace(
                contents=BytesIO(conteudos[nome])
            )

        cliente.files.download.side_effect = simular_download

        resultado = validar_conteudo_inicializacao(
            cliente,
            chave
        )

        # Confirmo a integridade sem permitir alterações remotas.
        self.assertEqual(
            resultado,
            "REVISAO_INICIAL_VALIDADA"
        )

        self.assertEqual(
            cliente.files.download.call_count,
            4
        )

        cliente.files.upload.assert_not_called()
        cliente.files.delete.assert_not_called()

    def test_validar_conteudo_bloqueia_token_corrompido(self):
        # Preparo uma revisão OAuth com credenciais fictícias.
        chave = Fernet.generate_key().decode("ascii")

        dados_token = {
            "access_token": "ACCESS_TOKEN_FICTICIO",
            "refresh_token": "REFRESH_TOKEN_FICTICIO",
            "expires_in": 21600,
            "obtido_em": "2026-11-18T12:00:00+00:00"
        }

        atualizacao = preparar_atualizacao_oauth(
            dados_token=dados_token,
            chave=chave,
            revisao=1
        )

        nome_token = atualizacao["arquivo_token"]

        identificador = (
            nome_token.removeprefix("oauth_").removesuffix(".enc")
        )

        nome_manifesto = f"manifesto_{identificador}.json"
        nome_confirmacao = "confirmacao_000000000001.json"

        # Substituo o token criptografado por conteúdo adulterado.
        conteudos = {
            "reserva_inicializacao.lock": b"RESERVA_FICTICIA",
            nome_token: b"TOKEN_CRIPTOGRAFADO_CORROMPIDO",
            nome_manifesto: json.dumps(
                atualizacao["manifesto"]
            ).encode("utf-8"),
            nome_confirmacao: json.dumps(
                atualizacao["confirmacao"]
            ).encode("utf-8")
        }

        cliente = Mock()

        cliente.files.list_directory_contents.return_value = [
            SimpleNamespace(name=nome)
            for nome in conteudos
        ]

        def simular_download(caminho):
            nome = caminho.rsplit("/", 1)[-1]

            return SimpleNamespace(
                contents=BytesIO(conteudos[nome])
            )

        cliente.files.download.side_effect = simular_download

        # Confirmo que a falha criptográfica bloqueia a validação.
        with self.assertRaisesRegex(
            RuntimeError,
            "Integridade da revisao OAuth nao confirmada"
        ):
            validar_conteudo_inicializacao(
                cliente,
                chave
            )

        # Garanto que a validação não altera nem exclui arquivos.
        cliente.files.upload.assert_not_called()
        cliente.files.delete.assert_not_called()

    def test_validar_conteudo_bloqueia_manifesto_inconsistente(self):
        # Preparo uma revisão inicial com tokens fictícios.
        chave = Fernet.generate_key().decode("ascii")

        dados_token = {
            "access_token": "ACCESS_TOKEN_FICTICIO",
            "refresh_token": "REFRESH_TOKEN_FICTICIO",
            "expires_in": 21600,
            "obtido_em": "2026-11-18T12:00:00+00:00"
        }

        atualizacao = preparar_atualizacao_oauth(
            dados_token=dados_token,
            chave=chave,
            revisao=1
        )

        nome_token = atualizacao["arquivo_token"]

        identificador = (
            nome_token.removeprefix("oauth_").removesuffix(".enc")
        )

        nome_manifesto = f"manifesto_{identificador}.json"
        nome_confirmacao = "confirmacao_000000000001.json"

        # Simulo um manifesto que referencia outro arquivo OAuth.
        manifesto_invalido = {
            **atualizacao["manifesto"],
            "versao_ativa": "oauth_arquivo_inexistente.enc"
        }

        conteudos = {
            "reserva_inicializacao.lock": b"RESERVA_FICTICIA",
            nome_token: atualizacao["conteudo_criptografado"],
            nome_manifesto: json.dumps(
                manifesto_invalido
            ).encode("utf-8"),
            nome_confirmacao: json.dumps(
                atualizacao["confirmacao"]
            ).encode("utf-8")
        }

        cliente = Mock()

        cliente.files.list_directory_contents.return_value = [
            SimpleNamespace(name=nome)
            for nome in conteudos
        ]

        def simular_download(caminho):
            nome = caminho.rsplit("/", 1)[-1]

            return SimpleNamespace(
                contents=BytesIO(conteudos[nome])
            )

        cliente.files.download.side_effect = simular_download

        # Confirmo que um manifesto inconsistente bloqueia a validação.
        with self.assertRaisesRegex(
            RuntimeError,
            "Integridade da revisao OAuth nao confirmada"
        ):
            validar_conteudo_inicializacao(
                cliente,
                chave
            )

        # Garanto que nenhum arquivo remoto seja modificado.
        cliente.files.upload.assert_not_called()
        cliente.files.delete.assert_not_called()

    def test_validar_conteudo_bloqueia_confirmacao_inconsistente(self):
        # Preparo uma revisão inicial com tokens fictícios.
        chave = Fernet.generate_key().decode("ascii")

        dados_token = {
            "access_token": "ACCESS_TOKEN_FICTICIO",
            "refresh_token": "REFRESH_TOKEN_FICTICIO",
            "expires_in": 21600,
            "obtido_em": "2026-11-18T12:00:00+00:00"
        }

        atualizacao = preparar_atualizacao_oauth(
            dados_token=dados_token,
            chave=chave,
            revisao=1
        )

        nome_token = atualizacao["arquivo_token"]

        identificador = (
            nome_token.removeprefix("oauth_").removesuffix(".enc")
        )

        nome_manifesto = f"manifesto_{identificador}.json"
        nome_confirmacao = "confirmacao_000000000001.json"

        # Simulo uma confirmação que aponta para um manifesto incorreto.
        confirmacao_invalida = {
            **atualizacao["confirmacao"],
            "manifesto": "manifesto_inexistente.json"
        }

        conteudos = {
            "reserva_inicializacao.lock": b"RESERVA_FICTICIA",
            nome_token: atualizacao["conteudo_criptografado"],
            nome_manifesto: json.dumps(
                atualizacao["manifesto"]
            ).encode("utf-8"),
            nome_confirmacao: json.dumps(
                confirmacao_invalida
            ).encode("utf-8")
        }

        cliente = Mock()

        cliente.files.list_directory_contents.return_value = [
            SimpleNamespace(name=nome)
            for nome in conteudos
        ]

        def simular_download(caminho):
            nome = caminho.rsplit("/", 1)[-1]

            return SimpleNamespace(
                contents=BytesIO(conteudos[nome])
            )

        cliente.files.download.side_effect = simular_download

        # Confirmo que uma confirmação inconsistente bloqueia a validação.
        with self.assertRaisesRegex(
            RuntimeError,
            "Integridade da revisao OAuth nao confirmada"
        ):
            validar_conteudo_inicializacao(
                cliente,
                chave
            )

        # Garanto que nenhum arquivo remoto seja modificado.
        cliente.files.upload.assert_not_called()
        cliente.files.delete.assert_not_called()

    def test_publicar_e_validar_revisao_inicial_ordem_correta(self):
        # Simulo a publicação e a validação sem acessar o Databricks real.
        atualizacao = {"teste": "DADOS_FICTICIOS"}
        chave = "CHAVE_FICTICIA"

        caminho = "src.autenticacao.inicializar_oauth_databricks"

        with (
            patch(f"{caminho}.publicar_revisao_inicial") as publicar,
            patch(f"{caminho}.validar_conteudo_inicializacao") as validar
        ):
            publicar.return_value = {
                "revisao": 1,
                "arquivo_token": "oauth_ficticio.enc"
            }

            validar.return_value = "REVISAO_INICIAL_VALIDADA"

            # Registro a ordem das chamadas das duas funções.
            rastreador = Mock()
            rastreador.attach_mock(publicar, "publicar")
            rastreador.attach_mock(validar, "validar")

            resultado = publicar_e_validar_revisao_inicial(
                self.cliente,
                atualizacao,
                chave,
                confirmar=True
            )

            # Confirmo que a validação ocorre somente após a publicação.
            self.assertEqual(
                rastreador.mock_calls,
                [
                    call.publicar(
                        self.cliente,
                        atualizacao,
                        confirmar=True
                    ),
                    call.validar(
                        self.cliente,
                        chave
                    )
                ]
            )

            self.assertEqual(resultado["revisao"], 1)
            self.assertEqual(
                resultado["validacao"],
                "REVISAO_INICIAL_VALIDADA"
            )

    def test_publicar_e_validar_bloqueia_sem_autorizacao(self):
        # Simulo as operações para garantir que nenhuma publicação real ocorra.
        caminho = "src.autenticacao.inicializar_oauth_databricks"

        with (
            patch(f"{caminho}.publicar_revisao_inicial") as publicar,
            patch(f"{caminho}.validar_conteudo_inicializacao") as validar
        ):
            # Confirmo que a execução sem autorização é bloqueada.
            with self.assertRaisesRegex(
                RuntimeError,
                "Publicação OAuth não autorizada"
            ):
                publicar_e_validar_revisao_inicial(
                    self.cliente,
                    {"teste": "DADOS_FICTICIOS"},
                    "CHAVE_FICTICIA"
                )

            # Garanto que nenhuma operação seja iniciada.
            publicar.assert_not_called()
            validar.assert_not_called()
            self.cliente.files.upload.assert_not_called()

    def test_publicar_e_validar_interrompe_se_publicacao_falhar(self):
        # Simulo uma falha durante a publicação da revisão OAuth.
        caminho = "src.autenticacao.inicializar_oauth_databricks"

        with (
            patch(f"{caminho}.publicar_revisao_inicial") as publicar,
            patch(f"{caminho}.validar_conteudo_inicializacao") as validar
        ):
            publicar.side_effect = RuntimeError(
                "Falha simulada na publicacao OAuth."
            )

            # Confirmo que o erro interrompe a operação.
            with self.assertRaisesRegex(
                RuntimeError,
                "Falha simulada na publicacao OAuth"
            ):
                publicar_e_validar_revisao_inicial(
                    self.cliente,
                    {"teste": "DADOS_FICTICIOS"},
                    "CHAVE_FICTICIA",
                    confirmar=True
                )

            # Garanto que a validação não aconteça após a falha.
            publicar.assert_called_once_with(
                self.cliente,
                {"teste": "DADOS_FICTICIOS"},
                confirmar=True
            )

            validar.assert_not_called()

    def test_publicar_e_validar_interrompe_se_validacao_falhar(self):
        # Simulo uma publicação concluída seguida de uma falha de integridade.
        caminho = "src.autenticacao.inicializar_oauth_databricks"

        with (
            patch(f"{caminho}.publicar_revisao_inicial") as publicar,
            patch(f"{caminho}.validar_conteudo_inicializacao") as validar
        ):
            publicar.return_value = {
                "revisao": 1,
                "arquivo_token": "oauth_ficticio.enc"
            }

            validar.side_effect = RuntimeError(
                "Integridade da revisao OAuth nao confirmada."
            )

            # Confirmo que a falha de integridade interrompe a execução.
            with self.assertRaisesRegex(
                RuntimeError,
                "Integridade da revisao OAuth nao confirmada"
            ):
                publicar_e_validar_revisao_inicial(
                    self.cliente,
                    {"teste": "DADOS_FICTICIOS"},
                    "CHAVE_FICTICIA",
                    confirmar=True
                )

            # Verifico que a publicação ocorreu antes da falha.
            publicar.assert_called_once_with(
                self.cliente,
                {"teste": "DADOS_FICTICIOS"},
                confirmar=True
            )

            validar.assert_called_once_with(
                self.cliente,
                "CHAVE_FICTICIA"
            )

            # Não executo operações adicionais após a falha simulada.
            self.cliente.files.delete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
