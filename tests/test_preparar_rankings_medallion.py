"""Eu testo a validação e a preparação local dos snapshots de rankings sem rede."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.ingestao.preparar_rankings_medallion import (
    SnapshotRankingInvalido,
    main,
    preparar_arquivos,
    validar_snapshot,
)

ARQUIVO = "ranking_MLB432825_20261208_170426_294609.json"
DATA = "2026-12-08T17:04:26.294609+00:00"


def dados_teste():
    return {
        "fonte": "mercado_livre",
        "recurso": "mais_vendidos_por_categoria",
        "site": "MLB",
        "categoria_id": "MLB432825",
        "coletado_em_utc": DATA,
        "cobertura": "ate_20_posicoes_na_categoria",
        "quantidade_registros": 3,
        "dados": [
            {"id": "MLBU302", "tipo": "USER_PRODUCT", "posicao": 3},
            {"id": "MLB100", "tipo": "PRODUCT", "posicao": 1},
            {"id": "MLB200", "tipo": "ITEM", "posicao": 2},
        ],
    }


def bytes_teste(dados=None):
    return json.dumps(dados if dados is not None else dados_teste()).encode("utf-8")


class TestPrepararRankingsMedallion(unittest.TestCase):
    def test_valida_posicoes_tipos_e_sha256(self):
        conteudo = bytes_teste()
        resultado = validar_snapshot(conteudo, ARQUIVO)
        self.assertEqual(resultado["quantidade_registros"], 3)
        self.assertEqual(resultado["snapshot_sha256"], hashlib.sha256(conteudo).hexdigest())
        self.assertEqual([r["posicao_ranking"] for r in resultado["linhas_silver"]], [1, 2, 3])
        self.assertEqual([r["tipo_entidade"] for r in resultado["linhas_silver"]], ["PRODUCT", "ITEM", "USER_PRODUCT"])
        self.assertTrue(all(r["coletado_em_utc"] == DATA for r in resultado["linhas_silver"]))

    def test_permite_lista_vazia_com_contagem_zero(self):
        dados = dados_teste()
        dados["quantidade_registros"] = 0
        dados["dados"] = []
        self.assertEqual(validar_snapshot(bytes_teste(dados), ARQUIVO)["linhas_silver"], ())

    def test_rejeita_categoria_cobertura_data_e_nome_inconsistentes(self):
        cenarios = [
            ("categoria_id", "MLB1"),
            ("cobertura", "todo_mercado"),
            ("site", "MLA"),
            ("coletado_em_utc", "2026-12-08T15:04:26.294609+00:00"),
            ("coletado_em_utc", "2026-12-08T17:04:26.294609-03:00"),
            ("quantidade_registros", 20),
        ]
        for chave, valor in cenarios:
            with self.subTest(chave=chave, valor=valor):
                dados = dados_teste()
                dados[chave] = valor
                with self.assertRaises(SnapshotRankingInvalido):
                    validar_snapshot(bytes_teste(dados), ARQUIVO)
        with self.assertRaises(SnapshotRankingInvalido):
            validar_snapshot(bytes_teste(), "snapshot_generico.json")

    def test_rejeita_duplicidades_e_tipos_invalidos(self):
        cenarios = [
            [{"id": "MLB1", "tipo": "PRODUCT", "posicao": 1}, {"id": "MLB2", "tipo": "ITEM", "posicao": 1}],
            [{"id": "MLB1", "tipo": "PRODUCT", "posicao": 1}, {"id": "MLB1", "tipo": "PRODUCT", "posicao": 2}],
            [{"id": "MLB1", "tipo": "INDEFINIDO", "posicao": 1}],
            [{"id": "MLBU1", "tipo": "PRODUCT", "posicao": 1}],
            [{"id": "MLB1", "tipo": "ITEM", "posicao": True}],
            [{"id": "MLB1", "tipo": "ITEM", "posicao": 21}],
            [{"id": "MLB1", "tipo": "ITEM", "posicao": 1, "dados_extras": "nao"}],
        ]
        for registros in cenarios:
            with self.subTest(registros=registros):
                dados = dados_teste()
                dados["dados"] = registros
                dados["quantidade_registros"] = len(registros)
                with self.assertRaises(SnapshotRankingInvalido):
                    validar_snapshot(bytes_teste(dados), ARQUIVO)

    def test_rejeita_duplicatas_de_chave_json_limite_e_utf8(self):
        for conteudo in (b'{"x":1,"x":2}', b'\xff', b' ' * 65537, b''):
            with self.subTest(conteudo=conteudo[:20]), self.assertRaises(SnapshotRankingInvalido):
                validar_snapshot(conteudo, ARQUIVO)

    def test_preserva_bronze_e_gera_silver_idempotente(self):
        conteudo = bytes_teste()
        with tempfile.TemporaryDirectory() as pasta:
            primeira = preparar_arquivos(conteudo, ARQUIVO, pasta)
            segunda = preparar_arquivos(conteudo, ARQUIVO, pasta)
            self.assertEqual(primeira, segunda)
            self.assertEqual(primeira["situacao"], "arquivos_locais_preparados")
            original = Path(pasta) / "bronze" / ARQUIVO
            linhas = Path(pasta) / "silver_preparado" / ARQUIVO.replace(".json", ".jsonl")
            self.assertEqual(original.read_bytes(), conteudo)
            self.assertEqual(len(linhas.read_text().splitlines()), 3)
            self.assertEqual(json.loads(linhas.read_text().splitlines()[0])["posicao_ranking"], 1)

    def test_colisao_nao_sobrescreve_arquivos_existentes(self):
        with tempfile.TemporaryDirectory() as pasta:
            preparar_arquivos(bytes_teste(), ARQUIVO, pasta)
            alterado = dados_teste()
            alterado["dados"][0]["id"] = "MLBU999"
            with self.assertRaises(SnapshotRankingInvalido):
                preparar_arquivos(bytes_teste(alterado), ARQUIVO, pasta)
            self.assertEqual(json.loads((Path(pasta) / "bronze" / ARQUIVO).read_bytes())["dados"][0]["id"], "MLBU302")

    def test_cli_nao_utiliza_rede_e_rejeita_json_invalido(self):
        with tempfile.TemporaryDirectory() as pasta:
            origem = Path(pasta) / ARQUIVO
            origem.write_bytes(bytes_teste())
            with patch("builtins.print") as imprimir:
                self.assertEqual(main(["--entrada", str(origem), "--saida", str(Path(pasta) / "destino")]), 0)
                self.assertEqual(json.loads(imprimir.call_args.args[0])["situacao"], "arquivos_locais_preparados")
            origem.write_bytes(b'{}')
            with patch("builtins.print") as imprimir:
                self.assertEqual(main(["--entrada", str(origem), "--saida", str(Path(pasta) / "destino2")]), 1)
                self.assertEqual(json.loads(imprimir.call_args.args[0]), {"situacao": "snapshot_invalido"})


if __name__ == "__main__":
    unittest.main()
