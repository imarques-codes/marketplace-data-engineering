import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from src.autenticacao import estado_oauth
from src.autenticacao.criptografia_tokens import criptografar_tokens


class TestEstadoOAuth(unittest.TestCase):

    def setUp(self):
        # Preparo referências e credenciais fictícias sem acessar serviços externos.
        self.nome_token = (
            "oauth_20261118T110000000000Z_"
            "bbbbbbbbbbbbbbbb.enc"
        )
        self.nome_manifesto = (
            "manifesto_20261118T110000000000Z_"
            "bbbbbbbbbbbbbbbb.json"
        )

        self.addCleanup(patch.stopall)

        self.revisoes = patch.object(
            estado_oauth,
            "listar_revisoes_confirmadas",
            return_value=[1, 2]
        ).start()

        self.confirmacao = patch.object(
            estado_oauth,
            "carregar_registro_confirmacao",
            return_value={
                "revisao": 2,
                "manifesto": self.nome_manifesto
            }
        ).start()

        self.manifesto = patch.object(
            estado_oauth,
            "carregar_manifesto_versionado",
            return_value={"versao_ativa": self.nome_token}
        ).start()

        self.chave_teste = Fernet.generate_key()
        self.ambiente = patch.dict(
            "os.environ",
            {
                "CHAVE_CRIPTOGRAFIA_OAUTH": (
                    self.chave_teste.decode("utf-8")
                )
            }
        ).start()

        # Crio um arquivo criptografado para testar a descriptografia real.
        conteudo_teste = criptografar_tokens(
            {
                "access_token": "acesso_ficticio",
                "refresh_token": "renovacao_ficticia"
            },
            self.chave_teste
        )

        self.arquivo = patch.object(
            estado_oauth,
            "carregar_arquivo_criptografado",
            return_value=conteudo_teste
        ).start()

    def test_rejeitar_chave_ausente(self):
        with patch.dict(
            "os.environ",
            {"CHAVE_CRIPTOGRAFIA_OAUTH": ""}
        ):
            with self.assertRaises(RuntimeError):
                estado_oauth.obter_referencia_oauth_ativa()

    def test_rejeitar_conteudo_criptografado_invalido(self):
        self.arquivo.return_value = b"conteudo_invalido"

        with self.assertRaises(RuntimeError):
            estado_oauth.obter_referencia_oauth_ativa()

    def test_rejeitar_refresh_token_ausente(self):
        self.arquivo.return_value = criptografar_tokens(
            {"access_token": "acesso_ficticio"},
            self.chave_teste
        )

        with self.assertRaises(RuntimeError):
            estado_oauth.obter_referencia_oauth_ativa()

    def test_identificar_referencia_ativa(self):
        # Confirmo que a maior revisão é selecionada sem expor tokens.
        resultado = estado_oauth.obter_referencia_oauth_ativa()

        self.assertEqual(
            resultado,
            {
                "revisao": 2,
                "manifesto": self.nome_manifesto,
                "arquivo_token": self.nome_token
            }
        )
        self.confirmacao.assert_called_once_with(2)
        self.manifesto.assert_called_once_with(self.nome_manifesto)
        self.arquivo.assert_called_once_with(self.nome_token)

    def test_rejeitar_ausencia_de_confirmacoes(self):
        self.revisoes.return_value = []

        with self.assertRaises(FileNotFoundError):
            estado_oauth.obter_referencia_oauth_ativa()

        self.confirmacao.assert_not_called()
        self.arquivo.assert_not_called()

    def test_rejeitar_arquivo_criptografado_vazio(self):
        self.arquivo.return_value = b""

        with self.assertRaises(RuntimeError):
            estado_oauth.obter_referencia_oauth_ativa()

    def test_interromper_quando_manifesto_falhar(self):
        # Não retorno à revisão anterior quando a revisão mais recente falha.
        self.manifesto.side_effect = RuntimeError("Manifesto inválido.")

        with self.assertRaises(RuntimeError):
            estado_oauth.obter_referencia_oauth_ativa()

        self.confirmacao.assert_called_once_with(2)
        self.arquivo.assert_not_called()

    def test_validar_estado_atualizado(self):
        referencia = {
            "revisao": 2,
            "manifesto": self.nome_manifesto,
            "arquivo_token": self.nome_token
        }

        # Permito a próxima revisão somente após verificar pendências.
        with (
            patch.object(
                estado_oauth,
                "obter_referencia_oauth_ativa",
                return_value=referencia
            ),
            patch.object(
                estado_oauth,
                "verificar_publicacoes_oauth_pendentes",
                return_value=True
            ) as verificar
        ):
            proxima_revisao = (
                estado_oauth.validar_estado_antes_da_renovacao(
                    referencia
                )
            )

            verificar.assert_called_once_with()

        self.assertEqual(proxima_revisao, 3)

    def test_rejeitar_estado_desatualizado(self):
        # Bloqueio a renovação se outra execução alterou a referência ativa.
        referencia_antiga = {
            "revisao": 2,
            "manifesto": self.nome_manifesto,
            "arquivo_token": self.nome_token
        }
        referencia_remota = {
            **referencia_antiga,
            "revisao": 3
        }

        with (
            patch.object(
                estado_oauth,
                "obter_referencia_oauth_ativa",
                return_value=referencia_remota
            ),
            patch.object(
                estado_oauth,
                "verificar_publicacoes_oauth_pendentes"
            ) as verificar
        ):
            with self.assertRaises(RuntimeError):
                estado_oauth.validar_estado_antes_da_renovacao(
                    referencia_antiga
                )

            verificar.assert_not_called()

    def test_rejeitar_referencia_incompleta(self):
        referencia = {
            "revisao": 2,
            "manifesto": self.nome_manifesto
        }

        with patch.object(
            estado_oauth,
            "obter_referencia_oauth_ativa"
        ) as consulta:
            with self.assertRaises(ValueError):
                estado_oauth.validar_estado_antes_da_renovacao(
                    referencia
                )

        consulta.assert_not_called()

    def test_rejeitar_revisao_no_limite(self):
        referencia = {
            "revisao": 999999999999,
            "manifesto": self.nome_manifesto,
            "arquivo_token": self.nome_token
        }

        with patch.object(
            estado_oauth,
            "obter_referencia_oauth_ativa",
            return_value=referencia
        ):
            with self.assertRaises(RuntimeError):
                estado_oauth.validar_estado_antes_da_renovacao(
                    referencia
                )

    def test_verificar_publicacoes_sem_pendencias(self):
        # Simulo uma revisão confirmada com todos os arquivos esperados.
        nomes = [
            "reserva_inicializacao.lock",
            self.nome_token,
            self.nome_manifesto,
            "confirmacao_000000000001.json"
        ]

        with (
            patch.object(
                estado_oauth,
                "listar_nomes_controle_oauth",
                return_value=nomes
            ),
            patch.object(
                estado_oauth,
                "listar_revisoes_confirmadas",
                return_value=[1]
            ),
            patch.object(
                estado_oauth,
                "carregar_registro_confirmacao",
                return_value={
                    "revisao": 1,
                    "manifesto": self.nome_manifesto
                }
            ),
            patch.object(
                estado_oauth,
                "carregar_manifesto_versionado",
                return_value={"versao_ativa": self.nome_token}
            )
        ):
            resultado = (
                estado_oauth.verificar_publicacoes_oauth_pendentes()
            )

        self.assertTrue(resultado)

    def test_bloquear_publicacao_oauth_pendente(self):
        # Simulo um token criptografado novo, ainda sem confirmação.
        token_pendente = (
            "oauth_20261119T120000000000Z_"
            "cccccccccccccccc.enc"
        )
        nomes = [
            "reserva_inicializacao.lock",
            self.nome_token,
            self.nome_manifesto,
            "confirmacao_000000000001.json",
            token_pendente
        ]

        with (
            patch.object(
                estado_oauth,
                "listar_nomes_controle_oauth",
                return_value=nomes
            ),
            patch.object(
                estado_oauth,
                "listar_revisoes_confirmadas",
                return_value=[1]
            ),
            patch.object(
                estado_oauth,
                "carregar_registro_confirmacao",
                return_value={
                    "revisao": 1,
                    "manifesto": self.nome_manifesto
                }
            ),
            patch.object(
                estado_oauth,
                "carregar_manifesto_versionado",
                return_value={"versao_ativa": self.nome_token}
            )
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Arquivos OAuth pendentes ou inconsistentes"
            ):
                estado_oauth.verificar_publicacoes_oauth_pendentes()

    def test_bloquear_renovacao_com_publicacao_pendente(self):
        # Interrompo a renovação se existirem arquivos OAuth pendentes.
        referencia = {
            "revisao": 2,
            "manifesto": self.nome_manifesto,
            "arquivo_token": self.nome_token
        }

        with (
            patch.object(
                estado_oauth,
                "obter_referencia_oauth_ativa",
                return_value=referencia
            ),
            patch.object(
                estado_oauth,
                "verificar_publicacoes_oauth_pendentes",
                side_effect=RuntimeError(
                    "Arquivos OAuth pendentes ou inconsistentes."
                )
            ) as verificar
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Arquivos OAuth pendentes ou inconsistentes"
            ):
                estado_oauth.validar_estado_antes_da_renovacao(
                    referencia
                )

            verificar.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
