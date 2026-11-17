
import unittest

from src.autenticacao.versoes_tokens import (
    gerar_nome_versao,
    identificar_ultima_versao,
    PADRAO_VERSAO
)


class TestVersoesTokens(unittest.TestCase):

    def test_gerar_nomes_unicos(self):
        # Confirmo que cada versão recebe um identificador diferente.
        nomes = [gerar_nome_versao() for _ in range(10)]

        self.assertEqual(len(nomes), len(set(nomes)))

    def test_validar_formato_versao(self):
        # Verifico se os nomes seguem o padrão definido.
        nome = gerar_nome_versao()

        self.assertIsNotNone(PADRAO_VERSAO.fullmatch(nome))

    def test_identificar_versao_mais_recente(self):
        # Confirmo que a ordenação considera a data em UTC.
        versoes = [
            "oauth_20261117T110000000000Z_aaaaaaaaaaaaaaaa.enc",
            "oauth_20261119T080000000000Z_bbbbbbbbbbbbbbbb.enc",
            "oauth_20261118T090000000000Z_cccccccccccccccc.enc"
        ]

        resultado = identificar_ultima_versao(versoes)

        self.assertEqual(resultado, versoes[1])

    def test_ignorar_arquivos_invalidos(self):
        # Desconsidero arquivos que não pertencem ao padrão de versionamento OAuth.
        versoes = [
            "arquivo_teste.txt",
            "../token_oauth.json",
            "oauth_invalido.enc"
        ]

        with self.assertRaises(FileNotFoundError):
            identificar_ultima_versao(versoes)


if __name__ == "__main__":
    unittest.main()
