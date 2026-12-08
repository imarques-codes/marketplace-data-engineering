"""Eu testo o ranking de mercado usando respostas fictícias e sem requisições reais."""

import json
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock

import requests

from src.ingestao.consultar_rankings_mercado import (
    ErroRankingMercadoLivre,
    consultar_ranking_categoria,
    salvar_snapshot_ranking,
)

CATEGORIA = "MLB432825"
AGORA = datetime(2026, 12, 8, 15, 30, tzinfo=timezone.utc)
TOKEN = "token_ficticio"


def resposta(entradas=None):
    return {
        "query_data": {"highlight_type": "BEST_SELLER", "criteria": "CATEGORY", "id": CATEGORIA},
        "content": entradas if entradas is not None else [
            {"id": "MLBU3013800008", "type": "ITEM", "position": 1},
            {"id": "MLB61695785", "type": "PRODUCT", "position": 2},
            {"id": "MLBU777", "type": "USER_PRODUCT", "position": 3},
        ],
    }


class TestRankingsMercado(unittest.TestCase):
    def setUp(self):
        self.http = Mock()
        self.http.get.return_value.status_code = 200
        self.http.get.return_value.json.return_value = resposta()

    def consultar(self):
        return consultar_ranking_categoria(CATEGORIA, TOKEN, cliente_http=self.http, agora=AGORA)

    def test_preserva_ids_tipos_e_posicoes_reais_do_contrato(self):
        ranking = self.consultar()
        self.assertEqual([(p.id, p.tipo, p.posicao) for p in ranking.posicoes], [
            ("MLBU3013800008", "ITEM", 1),
            ("MLB61695785", "PRODUCT", 2),
            ("MLBU777", "USER_PRODUCT", 3),
        ])
        self.assertEqual(self.http.get.call_count, 1)
        args, kwargs = self.http.get.call_args
        self.assertEqual(args, (f"https://api.mercadolibre.com/highlights/MLB/category/{CATEGORIA}",))
        self.assertEqual(kwargs["headers"]["Authorization"], f"Bearer {TOKEN}")
        self.assertEqual(kwargs["timeout"], (5, 30))
        self.assertIs(kwargs["allow_redirects"], False)

    def test_rejeita_categoria_ou_token_invalido_antes_da_rede(self):
        for categoria, token in (("MLA123", TOKEN), ("MLB1/../oauth/token", TOKEN), (CATEGORIA, "")):
            with self.subTest(categoria=categoria), self.assertRaises(ValueError):
                consultar_ranking_categoria(categoria, token, cliente_http=self.http)
        self.http.get.assert_not_called()

    def test_aceita_lista_vazia_sem_inventar_registros(self):
        self.http.get.return_value.json.return_value = resposta([])
        self.assertEqual(self.consultar().posicoes, ())

    def test_preserva_posicoes_nao_contiguas(self):
        self.http.get.return_value.json.return_value = resposta([
            {"id": "MLB7", "type": "ITEM", "position": 17},
            {"id": "MLB8", "type": "PRODUCT", "position": 2},
        ])
        self.assertEqual([p.posicao for p in self.consultar().posicoes], [2, 17])

    def test_rejeita_json_ou_estrutura_invalida(self):
        invalidos = [
            None,
            {"content": []},
            resposta([{"id": "MLB1", "type": "ITEM", "position": 1}] * 2),
            resposta([{"id": "MLB1", "type": "ITEM", "position": 1},
                      {"id": "MLB2", "type": "ITEM", "position": 1}]),
            resposta([{"id": "MLBU1", "type": "PRODUCT", "position": 1}]),
            resposta([{"id": "MLB1", "type": [], "position": 1}]),
            resposta([{"id": "MLB1", "type": "ITEM", "position": True}]),
            resposta([{"id": "MLB1", "type": "ITEM", "position": 21}]),
            resposta([{"id": "MLB1", "type": "ITEM", "position": 1}] * 21),
            {**resposta([]), "query_data": {"highlight_type": "BEST_SELLER", "criteria": "CATEGORY", "id": "MLB1"}},
        ]
        for dado in invalidos:
            with self.subTest(dado=dado):
                self.http.get.return_value.json.return_value = dado
                with self.assertRaises(ErroRankingMercadoLivre):
                    self.consultar()

    def test_trata_respostas_http_sem_vazar_credencial(self):
        for codigo in (302, 401, 403, 404, 429, 500):
            with self.subTest(codigo=codigo):
                self.http.get.return_value.status_code = codigo
                with self.assertRaises(ErroRankingMercadoLivre) as erro:
                    self.consultar()
                self.assertEqual(erro.exception.codigo_http, codigo)
                self.assertNotIn(TOKEN, str(erro.exception))
                self.http.get.return_value.json.assert_not_called()

    def test_trata_timeout_sem_imprimir_token(self):
        self.http.get.side_effect = requests.Timeout(f"Bearer {TOKEN}")
        with self.assertRaises(ErroRankingMercadoLivre) as erro:
            self.consultar()
        self.assertNotIn(TOKEN, str(erro.exception))

    def test_rejeita_data_sem_fuso_antes_da_rede(self):
        with self.assertRaises(ValueError):
            consultar_ranking_categoria(CATEGORIA, TOKEN, cliente_http=self.http, agora=AGORA.replace(tzinfo=None))
        self.http.get.assert_not_called()

    def test_snapshot_historico_persiste_sem_vendas_ficticias(self):
        ranking = self.consultar()
        with tempfile.TemporaryDirectory() as pasta:
            caminho = salvar_snapshot_ranking(ranking, diretorio=pasta)
            registro = json.loads(caminho.read_text(encoding="utf-8"))
            self.assertEqual(registro["quantidade_registros"], 3)
            self.assertEqual(registro["cobertura"], "ate_20_posicoes_na_categoria")
            self.assertEqual(registro["dados"][0], {"id": "MLBU3013800008", "tipo": "ITEM", "posicao": 1})
            self.assertNotIn("unidades_vendidas", registro)
            self.assertNotIn(TOKEN, caminho.read_text(encoding="utf-8"))
            with self.assertRaises(FileExistsError):
                salvar_snapshot_ranking(ranking, diretorio=pasta)


if __name__ == "__main__":
    unittest.main()
