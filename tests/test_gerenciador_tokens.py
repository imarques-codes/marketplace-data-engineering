
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from src.autenticacao import gerenciador_tokens


class TesteGerenciadorTokens(unittest.TestCase):

    def test_renovacao_token_expirado(self):
        # Simulo um ambiente isolado para não alterar minhas credenciais reais.
        with tempfile.TemporaryDirectory() as diretorio:
            pasta_teste = Path(diretorio)
            arquivo_token = pasta_teste / "token_oauth.json"
            arquivo_configuracao = pasta_teste / ".env"

            data_antiga = datetime.now(timezone.utc) - timedelta(hours=7)

            tokens_antigos = {
                "access_token": "acesso_antigo",
                "refresh_token": "renovacao_antiga",
                "expires_in": 21600,
                "obtido_em": data_antiga.isoformat()
            }

            arquivo_token.write_text(
                json.dumps(tokens_antigos),
                encoding="utf-8"
            )

            arquivo_configuracao.write_text(
                "MERCADO_LIVRE_ID_APLICACAO=id_teste\n"
                "MERCADO_LIVRE_SEGREDO_APLICACAO=segredo_teste\n",
                encoding="utf-8"
            )

            # Simulo a resposta da API com um novo par de tokens.
            resposta_simulada = Mock()
            resposta_simulada.json.return_value = {
                "access_token": "acesso_novo",
                "refresh_token": "renovacao_nova",
                "expires_in": 21600
            }

            with (
                patch.object(gerenciador_tokens, "ARQUIVO_TOKEN", arquivo_token),
                patch.object(
                    gerenciador_tokens,
                    "ARQUIVO_CONFIGURACAO",
                    arquivo_configuracao
                ),
                patch.object(
                    gerenciador_tokens.requests,
                    "post",
                    return_value=resposta_simulada
                ) as requisicao
            ):
                token_recebido = gerenciador_tokens.obter_token_acesso()

                self.assertEqual(token_recebido, "acesso_novo")

                tokens_salvos = json.loads(
                    arquivo_token.read_text(encoding="utf-8")
                )

                self.assertEqual(
                    tokens_salvos["refresh_token"],
                    "renovacao_nova"
                )

                # Confirmo que a próxima consulta reutiliza o token renovado.
                token_reutilizado = gerenciador_tokens.obter_token_acesso()

                self.assertEqual(token_reutilizado, "acesso_novo")
                requisicao.assert_called_once()

                parametros_enviados = requisicao.call_args.kwargs["data"]

                self.assertEqual(
                    parametros_enviados["refresh_token"],
                    "renovacao_antiga"
                )


if __name__ == "__main__":
    unittest.main()
