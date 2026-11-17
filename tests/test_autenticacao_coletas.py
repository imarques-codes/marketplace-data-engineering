
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from src.ingestao import consultar_categorias
from src.ingestao import consultar_tendencias


class TestAutenticacaoColetas(unittest.TestCase):

    def verificar_roteamento(
        self, modulo, nome_consulta, dados, usar_nuvem
    ):
        # Simulo os dois ambientes sem utilizar credenciais reais ou consultar APIs.
        ambiente = (
            {"GITHUB_ACTIONS": "true"}
            if usar_nuvem else {}
        )

        with (
            patch.dict(os.environ, ambiente, clear=True),
            patch.object(
                modulo,
                "obter_token_acesso",
                return_value="token_local"
            ) as token_local,
            patch.object(
                modulo,
                "obter_token_acesso_nuvem",
                return_value="token_nuvem"
            ) as token_nuvem,
            patch.object(
                modulo,
                nome_consulta,
                return_value=dados
            ) as consulta,
            patch.object(
                modulo,
                "salvar_dados_brutos",
                return_value=Path("arquivo_simulado.json")
            ) as salvar
        ):
            modulo.executar()

        token_esperado = (
            "token_nuvem" if usar_nuvem else "token_local"
        )

        consulta.assert_called_once_with(token_esperado)
        salvar.assert_called_once_with(dados)

        if usar_nuvem:
            token_nuvem.assert_called_once()
            token_local.assert_not_called()
        else:
            token_local.assert_called_once()
            token_nuvem.assert_not_called()

    def verificar_propagacao_erro(self, modulo, nome_consulta):
        # Confirmo que uma falha da coleta não será interpretada como sucesso.
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(
                modulo,
                "obter_token_acesso",
                return_value="token_ficticio"
            ),
            patch.object(
                modulo,
                nome_consulta,
                side_effect=RuntimeError("Falha simulada.")
            ),
            patch.object(
                modulo,
                "salvar_dados_brutos"
            ) as salvar
        ):
            with self.assertRaises(RuntimeError):
                modulo.executar()

            salvar.assert_not_called()

    def test_categorias_ambiente_local(self):
        self.verificar_roteamento(
            consultar_categorias,
            "consultar_categorias",
            [{"id": "MLB1", "name": "Teste"}],
            False
        )

    def test_categorias_ambiente_nuvem(self):
        self.verificar_roteamento(
            consultar_categorias,
            "consultar_categorias",
            [{"id": "MLB1", "name": "Teste"}],
            True
        )

    def test_tendencias_ambiente_local(self):
        self.verificar_roteamento(
            consultar_tendencias,
            "consultar_tendencias",
            [{"keyword": "teste"}],
            False
        )

    def test_tendencias_ambiente_nuvem(self):
        self.verificar_roteamento(
            consultar_tendencias,
            "consultar_tendencias",
            [{"keyword": "teste"}],
            True
        )

    def test_categorias_propagam_falhas(self):
        self.verificar_propagacao_erro(
            consultar_categorias,
            "consultar_categorias"
        )

    def test_tendencias_propagam_falhas(self):
        self.verificar_propagacao_erro(
            consultar_tendencias,
            "consultar_tendencias"
        )


if __name__ == "__main__":
    unittest.main()
