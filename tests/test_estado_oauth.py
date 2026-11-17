
import unittest
from unittest.mock import patch
from src.autenticacao import estado_oauth
from cryptography.fernet import Fernet
from src.autenticacao.criptografia_tokens import criptografar_tokens

class TestEstadoOAuth(unittest.TestCase):

    def setUp(self):
        # Preparo referências fictícias para testar o fluxo completo sem acessar serviços externos.
        self.nome_token = (
            "oauth_20261118T110000000000Z_"
            "bbbbbbbbbbbbbbbb.enc"
        )
        self.nome_manifesto = (
            "manifesto_20261118T110000000000Z_"
            "bbbbbbbbbbbbbbbb.json"
        )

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

        # Utilizo uma chave temporária criada somente para os testes automatizados.
        self.chave_teste = Fernet.generate_key()

        self.ambiente = patch.dict(
            "os.environ",
            {
                "CHAVE_CRIPTOGRAFIA_OAUTH": (
                    self.chave_teste.decode("utf-8")
                )
            }
        ).start()

        # Crio um arquivo criptografado fictício para verificar a descriptografia real.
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

        self.addCleanup(patch.stopall)

    def test_rejeitar_chave_ausente(self):
        # Interrompo o fluxo quando a chave necessária não está disponível.
        with patch.dict(
            "os.environ",
            {"CHAVE_CRIPTOGRAFIA_OAUTH": ""}
        ):
            with self.assertRaises(RuntimeError):
                estado_oauth.obter_referencia_oauth_ativa()

    def test_rejeitar_conteudo_criptografado_invalido(self):
        # Confirmo que bytes inválidos não são aceitos como credenciais OAuth.
        self.arquivo.return_value = b"conteudo_invalido"

        with self.assertRaises(RuntimeError):
            estado_oauth.obter_referencia_oauth_ativa()

    def test_rejeitar_refresh_token_ausente(self):
        # Rejeito um arquivo descriptografável que não possui refresh token.
        self.arquivo.return_value = criptografar_tokens(
            {"access_token": "acesso_ficticio"},
            self.chave_teste
        )

        with self.assertRaises(RuntimeError):
            estado_oauth.obter_referencia_oauth_ativa()

    def test_identificar_referencia_ativa(self):
        # Confirmo que o fluxo utiliza a maior revisão e retorna somente as referências necessárias.
        resultado = estado_oauth.obter_referencia_oauth_ativa()

        self.assertEqual(resultado, {
            "revisao": 2,
            "manifesto": self.nome_manifesto,
            "arquivo_token": self.nome_token
        })

        self.confirmacao.assert_called_once_with(2)
        self.manifesto.assert_called_once_with(
            self.nome_manifesto
        )
        self.arquivo.assert_called_once_with(
            self.nome_token
        )

    def test_rejeitar_ausencia_de_confirmacoes(self):
        # Interrompo a execução quando não existe nenhuma revisão OAuth confirmada.
        self.revisoes.return_value = []

        with self.assertRaises(FileNotFoundError):
            estado_oauth.obter_referencia_oauth_ativa()

        self.confirmacao.assert_not_called()
        self.arquivo.assert_not_called()

    def test_rejeitar_arquivo_criptografado_vazio(self):
        # Não libero uma referência quando o arquivo criptografado está vazio.
        self.arquivo.return_value = b""

        with self.assertRaises(RuntimeError):
            estado_oauth.obter_referencia_oauth_ativa()

    def test_interromper_quando_manifesto_falhar(self):
        # Não retorno para uma revisão antiga se o manifesto da maior revisão estiver inválido.
        self.manifesto.side_effect = RuntimeError(
            "Manifesto inválido."
        )

        with self.assertRaises(RuntimeError):
            estado_oauth.obter_referencia_oauth_ativa()

        self.confirmacao.assert_called_once_with(2)
        self.arquivo.assert_not_called()

    def test_validar_estado_atualizado(self):
        # Confirmo que posso avançar quando a referência
        # local corresponde ao estado remoto.
        referencia = {
            "revisao": 2,
            "manifesto": self.nome_manifesto,
            "arquivo_token": self.nome_token
        }

        with patch.object(
            estado_oauth,
            "obter_referencia_oauth_ativa",
            return_value=referencia
        ):
            proxima_revisao = (
                estado_oauth.validar_estado_antes_da_renovacao(
                    referencia
                )
            )

        self.assertEqual(proxima_revisao, 3)

    def test_rejeitar_estado_desatualizado(self):
        # Interrompo a renovação quando outra execução
        # já publicou uma revisão mais recente.
        referencia_antiga = {
            "revisao": 2,
            "manifesto": self.nome_manifesto,
            "arquivo_token": self.nome_token
        }

        referencia_remota = {
            **referencia_antiga,
            "revisao": 3
        }

        with patch.object(
            estado_oauth,
            "obter_referencia_oauth_ativa",
            return_value=referencia_remota
        ):
            with self.assertRaises(RuntimeError):
                estado_oauth.validar_estado_antes_da_renovacao(
                    referencia_antiga
                )

    def test_rejeitar_referencia_incompleta(self):
        # Não consulto o Databricks quando a referência recebida não possui todos os campos.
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
        # Impedo que uma revisão ultrapasse o limite permitido para os nomes dos arquivos.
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

if __name__ == "__main__":
    unittest.main()
