
import unittest
from unittest.mock import Mock, patch

from src.autenticacao import gerenciador_tokens as gerenciador


class TestPersistenciaRenovacaoOAuth(unittest.TestCase):

    def setUp(self):
        # Utilizo credenciais fictícias para não realizar nenhuma renovação real.
        self.dados_antigos = {
            "refresh_token": "renovacao_antiga_ficticia"
        }

        self.dados_novos = {
            "access_token": "acesso_novo_ficticio",
            "refresh_token": "renovacao_nova_ficticia",
            "expires_in": 21600
        }

        self.resposta = Mock()
        self.resposta.json.return_value = self.dados_novos.copy()

        self.ambiente = {
            "MERCADO_LIVRE_ID_APLICACAO": "aplicacao_ficticia",
            "MERCADO_LIVRE_SEGREDO_APLICACAO": "segredo_ficticio"
        }

    def test_utilizar_persistencia_personalizada(self):
        # Confirmo que os tokens são enviados à função personalizada, sem gravação no arquivo local.
        persistir = Mock()

        with patch.dict("os.environ", self.ambiente):
            with patch.object(
                gerenciador,
                "dotenv_values",
                return_value={}
            ):
                with patch.object(
                    gerenciador.requests,
                    "post",
                    return_value=self.resposta
                ) as requisicao:
                    with patch.object(
                        gerenciador,
                        "salvar_tokens"
                    ) as salvar_local:
                        acesso = gerenciador.renovar_token(
                            self.dados_antigos,
                            persistir_tokens=persistir
                        )

        self.assertEqual(acesso, "acesso_novo_ficticio")
        requisicao.assert_called_once()
        persistir.assert_called_once()
        salvar_local.assert_not_called()

        dados_persistidos = persistir.call_args.args[0]

        self.assertEqual(
            dados_persistidos["refresh_token"],
            "renovacao_nova_ficticia"
        )

        self.assertIn("obtido_em", dados_persistidos)

    def test_interromper_se_persistencia_falhar(self):
        # Não considero a renovação concluída quando o armazenamento das credenciais apresenta falha.
        persistir = Mock(
            side_effect=RuntimeError(
                "Falha simulada no armazenamento."
            )
        )

        with patch.dict("os.environ", self.ambiente):
            with patch.object(
                gerenciador,
                "dotenv_values",
                return_value={}
            ):
                with patch.object(
                    gerenciador.requests,
                    "post",
                    return_value=self.resposta
                ):
                    with patch.object(
                        gerenciador,
                        "salvar_tokens"
                    ) as salvar_local:
                        with self.assertRaises(RuntimeError):
                            gerenciador.renovar_token(
                                self.dados_antigos,
                                persistir_tokens=persistir
                            )

        persistir.assert_called_once()
        salvar_local.assert_not_called()


if __name__ == "__main__":
    unittest.main()
