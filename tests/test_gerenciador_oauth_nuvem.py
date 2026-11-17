
import os
import unittest
from unittest.mock import Mock, patch

from src.autenticacao import gerenciador_oauth_nuvem as nuvem


class TestGerenciadorOAuthNuvem(unittest.TestCase):

    def setUp(self):
        # Utilizo referências e credenciais fictícias para não acessar serviços externos.
        self.referencia = {
            "revisao": 2,
            "manifesto": (
                "manifesto_20261117T110000000000Z_"
                "aaaaaaaaaaaaaaaa.json"
            ),
            "arquivo_token": (
                "oauth_20261117T110000000000Z_"
                "aaaaaaaaaaaaaaaa.enc"
            )
        }

        self.dados_token = {
            "access_token": "acesso_ficticio",
            "refresh_token": "renovacao_ficticia",
            "expires_in": 21600,
            "obtido_em": "2026-11-17T10:00:00+00:00"
        }

        ambiente = patch.dict(
            os.environ,
            {"CHAVE_CRIPTOGRAFIA_OAUTH": "chave_ficticia"}
        )

        ambiente.start()
        self.addCleanup(ambiente.stop)

        # Simulo todas as integrações externas para testar somente a lógica do gerenciador.
        self.mocks = {}

        for nome in (
            "validar_executor_oauth",
            "obter_referencia_oauth_ativa",
            "carregar_arquivo_criptografado",
            "descriptografar_tokens",
            "precisa_renovar",
            "validar_estado_antes_da_renovacao",
            "criar_persistencia_remota",
            "renovar_token"
        ):
            substituicao = patch.object(nuvem, nome)
            self.mocks[nome] = substituicao.start()
            self.addCleanup(substituicao.stop)

        self.mocks[
            "obter_referencia_oauth_ativa"
        ].return_value = self.referencia

        self.mocks[
            "carregar_arquivo_criptografado"
        ].return_value = b"arquivo_criptografado_ficticio"

        self.mocks[
            "descriptografar_tokens"
        ].return_value = self.dados_token

        self.mocks[
            "precisa_renovar"
        ].return_value = False

    def test_utilizar_token_ainda_valido(self):
        # Não renovo o token quando ele ainda possui validade suficiente.
        resultado = nuvem.obter_token_acesso_nuvem()

        self.assertEqual(resultado, "acesso_ficticio")

        self.mocks[
            "renovar_token"
        ].assert_not_called()

        self.mocks[
            "criar_persistencia_remota"
        ].assert_not_called()

    def test_renovar_token_expirado(self):
        # Confirmo que uma renovação necessária utiliza a persistência remota.
        self.mocks[
            "precisa_renovar"
        ].return_value = True

        persistir = Mock()

        self.mocks[
            "criar_persistencia_remota"
        ].return_value = persistir

        self.mocks[
            "renovar_token"
        ].return_value = "acesso_renovado_ficticio"

        resultado = nuvem.obter_token_acesso_nuvem()

        self.assertEqual(
            resultado,
            "acesso_renovado_ficticio"
        )

        self.mocks[
            "validar_estado_antes_da_renovacao"
        ].assert_called_once_with(self.referencia)

        self.mocks[
            "criar_persistencia_remota"
        ].assert_called_once_with(
            self.referencia,
            "chave_ficticia"
        )

        self.mocks[
            "renovar_token"
        ].assert_called_once_with(
            self.dados_token,
            persistir_tokens=persistir
        )

    def test_bloquear_executor_nao_autorizado(self):
        # Não consulto credenciais quando o executor não passa na validação.
        self.mocks[
            "validar_executor_oauth"
        ].side_effect = RuntimeError(
            "Executor não autorizado."
        )

        with self.assertRaises(RuntimeError):
            nuvem.obter_token_acesso_nuvem()

        self.mocks[
            "obter_referencia_oauth_ativa"
        ].assert_not_called()

    def test_interromper_estado_desatualizado(self):
        # Não renovo quando a referência mudou antes da chamada ao Mercado Livre.
        self.mocks[
            "precisa_renovar"
        ].return_value = True

        self.mocks[
            "validar_estado_antes_da_renovacao"
        ].side_effect = RuntimeError(
            "Estado OAuth desatualizado."
        )

        with self.assertRaises(RuntimeError):
            nuvem.obter_token_acesso_nuvem()

        self.mocks[
            "renovar_token"
        ].assert_not_called()

        self.mocks[
            "criar_persistencia_remota"
        ].assert_not_called()

    def test_rejeitar_arquivo_criptografado_invalido(self):
        # Interrompo a autenticação quando não consigo recuperar as credenciais.
        self.mocks[
            "descriptografar_tokens"
        ].side_effect = ValueError(
            "Arquivo inválido."
        )

        with self.assertRaises(RuntimeError):
            nuvem.obter_token_acesso_nuvem()

        self.mocks[
            "renovar_token"
        ].assert_not_called()


if __name__ == "__main__":
    unittest.main()
