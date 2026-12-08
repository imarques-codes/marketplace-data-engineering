"""Eu provo a segurança e a idempotência da carga Bronze com respostas simuladas."""

import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from src.ingestao import enviar_ranking_bronze_databricks as modulo


AMBIENTE = {
    "GITHUB_ACTIONS": "true",
    "GITHUB_EVENT_NAME": "workflow_dispatch",
    "GITHUB_REPOSITORY": modulo.REPOSITORIO,
    "GITHUB_REF": modulo.BRANCH,
    "GITHUB_WORKFLOW_REF": modulo.WORKFLOW,
    "GITHUB_RUN_ATTEMPT": "1",
    "AUTORIZACAO_ENVIO_RANKING": modulo.AUTORIZACAO,
    "DATABRICKS_HOST": modulo.HOST,
    "DATABRICKS_TOKEN": "databricks_token_inteiramente_ficticio",
}
TOKEN = AMBIENTE["DATABRICKS_TOKEN"]
CONTEUDO = b'{"snapshot": "inteiramente ficticio"}'
DIGEST = hashlib.sha256(CONTEUDO).hexdigest()


class RespostaFake:
    def __init__(self, codigo, conteudo=b""):
        self.status = codigo
        self.conteudo = conteudo

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, n=-1):
        return self.conteudo[:n] if n >= 0 else self.conteudo


class ClienteFake:
    def __init__(self, respostas):
        self.respostas = iter(respostas)
        self.requisicoes = []

    def open(self, requisicao, timeout):
        self.requisicoes.append(requisicao)
        resposta = next(self.respostas)
        if isinstance(resposta, int):
            raise HTTPError(requisicao.full_url, resposta, "erro simulado", None, None)
        return resposta


class TestEnviarRankingBronzeDatabricks(unittest.TestCase):
    def setUp(self):
        ambiente = patch.dict(os.environ, AMBIENTE, clear=True)
        ambiente.start()
        self.addCleanup(ambiente.stop)
        digest = patch.object(modulo, "SHA256_ESPERADO", DIGEST)
        digest.start()
        self.addCleanup(digest.stop)

    def test_upload_apenas_de_um_arquivo_sem_sobrescrita(self):
        cliente = ClienteFake([404, RespostaFake(204), RespostaFake(204), RespostaFake(200, CONTEUDO)])
        resultado = modulo.enviar_snapshot(CONTEUDO, TOKEN, cliente=cliente)
        self.assertEqual(resultado["situacao"], "enviado_verificado")
        self.assertEqual([x.get_method() for x in cliente.requisicoes], ["GET", "PUT", "PUT", "GET"])
        self.assertEqual([x.full_url for x in cliente.requisicoes], [
            modulo.URL_ARQUIVO, modulo.URL_DIRETORIO, modulo.URL_ESCRITA, modulo.URL_ARQUIVO
        ])
        self.assertEqual(cliente.requisicoes[2].data, CONTEUDO)
        self.assertEqual(cliente.requisicoes[2].headers["Content-type"], "application/octet-stream")
        self.assertEqual(cliente.requisicoes[2].headers["Authorization"], f"Bearer {TOKEN}")
        self.assertTrue(modulo.URL_ESCRITA.endswith("?overwrite=false"))

    def test_existente_identico_e_idempotente_sem_put(self):
        cliente = ClienteFake([RespostaFake(200, CONTEUDO)])
        resultado = modulo.enviar_snapshot(CONTEUDO, TOKEN, cliente=cliente)
        self.assertEqual(resultado["situacao"], "ja_existia_identico")
        self.assertEqual(len(cliente.requisicoes), 1)
        self.assertEqual(cliente.requisicoes[0].get_method(), "GET")

    def test_existente_divergente_bloqueia_escrita(self):
        cliente = ClienteFake([RespostaFake(200, b"dados_diferentes")])
        self.assertEqual(modulo.enviar_snapshot(CONTEUDO, TOKEN, cliente=cliente)["situacao"], "arquivo_existente_divergente")
        self.assertEqual(len(cliente.requisicoes), 1)

    def test_http_401_403_429_500_nao_escreve(self):
        for codigo in (401, 403, 429, 500):
            with self.subTest(codigo=codigo):
                cliente = ClienteFake([codigo])
                resultado = modulo.enviar_snapshot(CONTEUDO, TOKEN, cliente=cliente)
                self.assertEqual(resultado["situacao"], "consulta_remota_indisponivel")
                self.assertEqual(resultado["codigo_http"], codigo)
                self.assertEqual(len(cliente.requisicoes), 1)

    def test_falha_ao_criar_pasta_bloqueia_upload(self):
        cliente = ClienteFake([404, 403])
        self.assertEqual(modulo.enviar_snapshot(CONTEUDO, TOKEN, cliente=cliente)["situacao"], "diretorio_indisponivel")
        self.assertEqual(len(cliente.requisicoes), 2)

    def test_conflito_no_put_nao_sobrescreve(self):
        cliente = ClienteFake([404, RespostaFake(204), 409])
        self.assertEqual(modulo.enviar_snapshot(CONTEUDO, TOKEN, cliente=cliente)["situacao"], "envio_nao_confirmado")
        self.assertEqual(len(cliente.requisicoes), 3)
        self.assertTrue(cliente.requisicoes[2].full_url.endswith("overwrite=false"))

    def test_leitura_final_divergente_nao_declara_sucesso(self):
        for resposta in (RespostaFake(200, b"diferente"), RespostaFake(500)):
            with self.subTest(resposta=resposta.status):
                cliente = ClienteFake([404, RespostaFake(204), RespostaFake(204), resposta])
                self.assertEqual(modulo.enviar_snapshot(CONTEUDO, TOKEN, cliente=cliente)["situacao"], "verificacao_remota_incompativel")

    def test_snapshot_falso_bloqueia_rede(self):
        cliente = ClienteFake([])
        with patch.object(modulo, "SHA256_ESPERADO", "0" * 64):
            self.assertEqual(modulo.enviar_snapshot(CONTEUDO, TOKEN, cliente=cliente)["situacao"], "snapshot_invalido")
        self.assertEqual(cliente.requisicoes, [])

    def test_bloqueia_cada_desvio_da_autorizacao_manual(self):
        casos = {
            "GITHUB_ACTIONS": "false",
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_REPOSITORY": "outro/repo",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_WORKFLOW_REF": "outro",
            "GITHUB_RUN_ATTEMPT": "2",
            "AUTORIZACAO_ENVIO_RANKING": "NAO_AUTORIZADO",
        }
        with patch.object(modulo, "_ler_snapshot") as leitor:
            for chave, valor in casos.items():
                with self.subTest(chave=chave), patch.dict(os.environ, {chave: valor}):
                    self.assertEqual(modulo._executar()["situacao"], "aguardando_autorizacao")
            leitor.assert_not_called()

    def test_host_token_e_depuracao_invalidos_bloqueiam_leitura(self):
        casos = [("DATABRICKS_HOST", "http://outro.cloud.databricks.com"),
                 ("DATABRICKS_HOST", "https://dbc-exemplo.cloud.databricks.com"),
                 ("DATABRICKS_TOKEN", ""), ("RUNNER_DEBUG", "1"), ("SSLKEYLOGFILE", "arquivo.log")]
        with patch.object(modulo, "_ler_snapshot") as leitor:
            for chave, valor in casos:
                with self.subTest(chave=chave), patch.dict(os.environ, {chave: valor}):
                    self.assertEqual(modulo._executar()["situacao"], "configuracao_invalida")
            leitor.assert_not_called()

    def test_valida_arquivo_por_sha256_nome_contrato_e_quantidade(self):
        dados = {
            "fonte": "mercado_livre",
            "recurso": "mais_vendidos_por_categoria",
            "site": "MLB",
            "categoria_id": "MLB432825",
            "coletado_em_utc": "2026-12-08T17:04:26.294609+00:00",
            "cobertura": "ate_20_posicoes_na_categoria",
            "quantidade_registros": 20,
            "dados": [{"id": f"MLB{i+1}", "tipo": "PRODUCT", "posicao": i+1} for i in range(20)],
        }
        conteudo = json.dumps(dados).encode()
        with tempfile.TemporaryDirectory() as pasta, patch.object(modulo, "SHA256_ESPERADO", hashlib.sha256(conteudo).hexdigest()):
            origem = Path(pasta) / "snapshot_entrada"
            origem.mkdir()
            (origem / modulo.NOME).write_bytes(conteudo)
            with patch.dict(os.environ, {"GITHUB_WORKSPACE": pasta}):
                self.assertEqual(modulo._ler_snapshot(), conteudo)
                (origem / modulo.NOME).write_bytes(conteudo + b"\n")
                with self.assertRaises(ValueError):
                    modulo._ler_snapshot()

    def test_main_nao_exibe_segredos_quando_ha_excecao(self):
        saida = io.StringIO()
        with patch.object(modulo, "_executar", side_effect=RuntimeError(f"Bearer {TOKEN}")):
            with contextlib.redirect_stdout(saida):
                self.assertEqual(modulo.main(), 1)
        self.assertNotIn(TOKEN, saida.getvalue())
        self.assertEqual(json.loads(saida.getvalue())["situacao"], "falha_controlada")


if __name__ == "__main__":
    unittest.main()
