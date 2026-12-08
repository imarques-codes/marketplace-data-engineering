"""Eu valido as proteções da sonda de rankings com dados inteiramente simulados."""

import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
import os
import unittest
from unittest.mock import Mock, patch

import requests

from src.ingestao import executar_validacao_rankings_mercado as sonda
from src.ingestao.consultar_rankings_mercado import (
    ErroRankingMercadoLivre,
    PosicaoRanking,
    RankingCategoria,
)


AGORA = datetime(2026, 12, 8, 16, 30, tzinfo=timezone.utc)
TOKEN_FICTICIO = "token_inteiramente_ficticio"
AMBIENTE = {
    "GITHUB_ACTIONS": "true",
    "GITHUB_EVENT_NAME": "workflow_dispatch",
    "GITHUB_REPOSITORY": sonda.REPOSITORIO,
    "GITHUB_REF": sonda.BRANCH,
    "GITHUB_WORKFLOW_REF": sonda.WORKFLOW,
    "GITHUB_RUN_ATTEMPT": "1",
    "GITHUB_WORKSPACE": "/tmp/teste-historico-rankings",
    "AUTORIZACAO_RANKING_MERCADO": sonda.AUTORIZACAO,
    "DATABRICKS_HOST": "https://dbc-exemplo.cloud.databricks.com",
    "DATABRICKS_TOKEN": "token_databricks_ficticio",
    "CHAVE_CRIPTOGRAFIA_OAUTH": "chave_ficticia",
}


class TestSondaRankingsMercado(unittest.TestCase):
    def setUp(self):
        ambiente = patch.dict(os.environ, AMBIENTE, clear=True)
        ambiente.start()
        self.addCleanup(ambiente.stop)

        depuracao = patch.object(sonda, "_depuracao_ativa", return_value=False)
        depuracao.start()
        self.addCleanup(depuracao.stop)

        opener = patch.object(sonda, "install_opener")
        self.opener = opener.start()
        self.addCleanup(opener.stop)

        leitor = patch.object(sonda, "_ler_token", return_value={
            "access_token": TOKEN_FICTICIO,
            "obtido_em": (AGORA - timedelta(minutes=5)).isoformat(),
            "expires_in": 3600,
        })
        self.leitor = leitor.start()
        self.addCleanup(leitor.stop)

        # Eu preservo o cliente real para testar os bloqueios sem usar o mock do orquestrador.
        self.classe_cliente_real = sonda._ClienteRankingUnico
        cliente = patch.object(sonda, "_ClienteRankingUnico")
        self.cliente = cliente.start()
        self.addCleanup(cliente.stop)
        self.cliente.return_value.codigo_http = 200

        consulta = patch.object(sonda, "consultar_ranking_categoria", return_value=RankingCategoria(
            sonda.CATEGORIA, AGORA.isoformat(), (
                PosicaoRanking("MLB6868664726", "ITEM", 1),
                PosicaoRanking("MLB24162817", "PRODUCT", 2),
                PosicaoRanking("MLBU3013800008", "USER_PRODUCT", 3),
            ),
        ))
        self.consulta = consulta.start()
        self.addCleanup(consulta.stop)

        snapshot = patch.object(sonda, "salvar_snapshot_ranking")
        self.snapshot = snapshot.start()
        self.addCleanup(snapshot.stop)

    def test_usa_dados_reais_somente_depois_da_confirmacao_manual(self):
        resultado = sonda._executar(AGORA)
        self.assertEqual(resultado["situacao"], "resposta_validada")
        self.assertEqual(resultado["codigo_http"], 200)
        self.assertEqual(resultado["quantidade_posicoes"], 3)
        self.assertEqual(resultado["tipos"], {"ITEM": 1, "PRODUCT": 1, "USER_PRODUCT": 1})
        self.consulta.assert_called_once()
        self.assertEqual(self.consulta.call_args.args[:2], (sonda.CATEGORIA, TOKEN_FICTICIO))
        self.cliente.return_value.close.assert_called_once()
        self.snapshot.assert_called_once()
        args, kwargs = self.snapshot.call_args
        self.assertIsInstance(args[0], RankingCategoria)
        self.assertEqual(str(kwargs["diretorio"]), "/tmp/teste-historico-rankings/artefatos_rankings")


    def test_nao_persiste_sem_autorizacao_de_execucao(self):
        with patch.dict(os.environ, {"GITHUB_RUN_ATTEMPT": "2"}):
            self.assertEqual(sonda._executar(AGORA)["situacao"], "aguardando_autorizacao")
        self.snapshot.assert_not_called()
        self.consulta.assert_not_called()

    def test_workspace_invalido_nao_declara_sucesso_da_persistencia(self):
        for workspace in ("", "pasta/relativa"):
            with self.subTest(workspace=workspace), patch.dict(os.environ, {"GITHUB_WORKSPACE": workspace}):
                resultado = sonda._executar(AGORA)
                self.assertEqual(resultado["situacao"], "configuracao_invalida")
                self.assertEqual(resultado["codigo_http"], 200)
                self.snapshot.assert_not_called()
                self.cliente.return_value.close.assert_called()

    def test_falha_ao_salvar_snapshot_protege_identificadores_e_token(self):
        self.snapshot.side_effect = OSError(f"erro ficticio: {TOKEN_FICTICIO}")
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            self.assertEqual(sonda.main(), 1)
        resultado = json.loads(saida.getvalue())
        self.assertEqual(resultado["situacao"], "persistencia_indisponivel")
        self.assertEqual(resultado["codigo_http"], 200)
        self.assertIs(resultado["resposta_compativel"], True)
        self.assertNotIn(TOKEN_FICTICIO, saida.getvalue())
        self.assertNotIn("MLB6868664726", saida.getvalue())

    def test_bloqueia_cada_desvio_do_acionamento(self):
        casos = {
            "GITHUB_ACTIONS": "false",
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_REPOSITORY": "outra/conta",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_WORKFLOW_REF": "outro_workflow",
            "GITHUB_RUN_ATTEMPT": "2",
            "AUTORIZACAO_RANKING_MERCADO": "NAO_AUTORIZO",
        }
        for chave, valor in casos.items():
            with self.subTest(chave=chave), patch.dict(os.environ, {chave: valor}):
                self.assertEqual(sonda._executar(AGORA)["situacao"], "aguardando_autorizacao")
        self.leitor.assert_not_called()
        self.consulta.assert_not_called()

    def test_bloqueia_segredos_ou_host_invalidos(self):
        for chave, valor in (
            ("DATABRICKS_HOST", "http://dbc-exemplo.cloud.databricks.com"),
            ("DATABRICKS_HOST", "https://exemplo.cloud.databricks.com.evil"),
            ("DATABRICKS_TOKEN", ""),
            ("CHAVE_CRIPTOGRAFIA_OAUTH", ""),
        ):
            with self.subTest(chave=chave), patch.dict(os.environ, {chave: valor}):
                self.assertEqual(sonda._executar(AGORA)["situacao"], "configuracao_invalida")
        self.leitor.assert_not_called()

    def test_bloqueia_depuracao_antes_de_abrir_credenciais(self):
        with patch.object(sonda, "_depuracao_ativa", return_value=True):
            self.assertEqual(sonda._executar(AGORA)["situacao"], "depuracao_http_ativa")
        self.leitor.assert_not_called()

    def test_token_expirado_ou_proximo_nao_consulta_o_mercado(self):
        for intervalo, situacao in (
            (timedelta(seconds=-1), "token_expirado"),
            (timedelta(minutes=9), "token_proximo_do_vencimento"),
        ):
            with self.subTest(situacao=situacao):
                self.leitor.return_value = {
                    "access_token": TOKEN_FICTICIO,
                    "obtido_em": AGORA.isoformat(),
                    "expires_in": int(intervalo.total_seconds()) if intervalo.total_seconds() > 0 else 1,
                }
                if intervalo.total_seconds() < 0:
                    self.leitor.return_value["obtido_em"] = (AGORA - timedelta(hours=1)).isoformat()
                self.assertEqual(sonda._executar(AGORA)["situacao"], situacao)
        self.consulta.assert_not_called()

    def test_credencial_invalida_bloqueia_qualquer_get(self):
        for campos in ({"access_token": ""}, {"obtido_em": "sem_data"}, {"expires_in": -1}):
            with self.subTest(campos=campos):
                base = {
                    "access_token": TOKEN_FICTICIO,
                    "obtido_em": (AGORA - timedelta(minutes=5)).isoformat(),
                    "expires_in": 3600,
                }
                base.update(campos)
                self.leitor.return_value = base
                self.assertEqual(sonda._executar(AGORA)["situacao"], "credencial_invalida")
        self.consulta.assert_not_called()

    def test_resposta_http_recusada_nao_revela_informacoes(self):
        for codigo, situacao in (
            (401, "autenticacao_recusada"),
            (403, "acesso_negado"),
            (404, "ranking_indisponivel"),
            (429, "limite_atingido"),
        ):
            with self.subTest(codigo=codigo):
                self.consulta.side_effect = ErroRankingMercadoLivre("Falha simulada.", codigo_http=codigo)
                resultado = sonda._executar(AGORA)
                self.assertEqual(resultado["codigo_http"], codigo)
                self.assertEqual(resultado["situacao"], situacao)
                self.assertIsNone(resultado["tipos"])
                self.cliente.return_value.close.assert_called()

    def test_incompatibilidade_de_json_nao_e_sucesso(self):
        self.consulta.side_effect = ErroRankingMercadoLivre("Formato simulado.")
        resultado = sonda._executar(AGORA)
        self.assertEqual(resultado["situacao"], "resposta_incompativel")
        self.assertEqual(resultado["codigo_http"], 200)
        self.assertIs(resultado["resposta_compativel"], False)

    def test_falha_inesperada_produz_saida_sanitizada(self):
        self.leitor.side_effect = RuntimeError(f"nao_imprimir {TOKEN_FICTICIO}")
        saida = io.StringIO()
        erros = io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erros):
            self.assertEqual(sonda.main(), 1)
        registro = json.loads(saida.getvalue())
        self.assertEqual(registro["situacao"], "armazenamento_indisponivel")
        self.assertNotIn(TOKEN_FICTICIO, saida.getvalue() + erros.getvalue())

    def test_cliente_limita_a_uma_requisicao_sem_redirecionamento(self):
        cliente = self.classe_cliente_real()
        resposta = Mock(status_code=200)
        with patch.object(cliente._sessao, "get", return_value=resposta) as rede:
            cliente.get(
                sonda.URL_PERMITIDA,
                headers={"Authorization": f"Bearer {TOKEN_FICTICIO}"},
                timeout=(5, 30),
                allow_redirects=False,
            )
            with self.assertRaises(ErroRankingMercadoLivre):
                cliente.get(
                    sonda.URL_PERMITIDA,
                    headers={"Authorization": f"Bearer {TOKEN_FICTICIO}"},
                    timeout=(5, 30),
                    allow_redirects=False,
                )
            self.assertEqual(rede.call_count, 1)
            self.assertFalse(rede.call_args.kwargs["allow_redirects"])
        self.assertEqual(cliente.codigo_http, 200)
        self.assertFalse(cliente._sessao.trust_env)
        cliente.close()

    def test_cliente_bloqueia_endpoint_alternativo_antes_da_rede(self):
        cliente = self.classe_cliente_real()
        with patch.object(cliente._sessao, "get") as rede:
            with self.assertRaises(ErroRankingMercadoLivre):
                cliente.get(
                    "https://api.mercadolibre.com/oauth/token",
                    headers={},
                    timeout=(5, 30),
                    allow_redirects=False,
                )
            rede.assert_not_called()
        cliente.close()


if __name__ == "__main__":
    unittest.main()
