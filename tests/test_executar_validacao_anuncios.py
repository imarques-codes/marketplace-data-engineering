"""Eu testo o acionamento, a leitura criptografada e a sonda com respostas fictícias."""

import contextlib
from datetime import datetime, timedelta
import http.client
import io
import json
import os
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

from cryptography.fernet import Fernet

from src.autenticacao.criptografia_tokens import criptografar_tokens
from src.ingestao import executar_validacao_anuncios as validacao
from src.ingestao.validar_permissoes_mercado_livre import RecursoValidacao, ResultadoValidacao


AGORA = datetime.fromisoformat("2026-12-08T12:00:00Z")
TOKEN_FICTICIO = "access_token_ficticio"
REFRESH_FICTICIO = "refresh_token_ficticio"
DATABRICKS_FICTICIO = "databricks_token_ficticio"
VENDEDOR_FICTICIO = "123"
CHAVE_FICTICIA = Fernet.generate_key().decode("ascii")
IDENTIFICADOR = "20261208T110000000000Z_0123456789abcdef"
MANIFESTO = f"manifesto_{IDENTIFICADOR}.json"
ARQUIVO = f"oauth_{IDENTIFICADOR}.enc"
AMBIENTE = {
    "GITHUB_ACTIONS": "true",
    "GITHUB_EVENT_NAME": "workflow_dispatch",
    "GITHUB_REPOSITORY": "imarques-codes/marketplace-data-engineering",
    "GITHUB_REF": "refs/heads/etapa-4-validacao-anuncios",
    "GITHUB_WORKFLOW_REF": (
        "imarques-codes/marketplace-data-engineering/.github/workflows/"
        "testar_api_precos_leitura.yml@refs/heads/etapa-4-validacao-anuncios"
    ),
    "GITHUB_RUN_ATTEMPT": "1",
    "AUTORIZACAO_SONDA_ANUNCIOS": "AUTORIZO_SONDA_ANUNCIOS_ETAPA_4",
    "MERCADO_LIVRE_SELLER_ID": VENDEDOR_FICTICIO,
    "DATABRICKS_HOST": "https://dbc-ficticio.cloud.databricks.com",
    "DATABRICKS_TOKEN": DATABRICKS_FICTICIO,
    "CHAVE_CRIPTOGRAFIA_OAUTH": CHAVE_FICTICIA,
}


def json_em_memoria(dados):
    return io.BytesIO(json.dumps(dados).encode("utf-8"))


class TestExecutarValidacaoAnuncios(unittest.TestCase):
    def setUp(self):
        ambiente = patch.dict(os.environ, AMBIENTE, clear=True)
        ambiente.start()
        self.addCleanup(ambiente.stop)

        instalar = patch.object(validacao, "install_opener")
        self.instalar_opener = instalar.start()
        self.addCleanup(instalar.stop)

        databricks = patch("src.autenticacao.armazenamento_tokens_databricks.urlopen")
        self.databricks = databricks.start()
        self.addCleanup(databricks.stop)

        self.adaptador = Mock(spec_set=["send", "close"])
        fabrica = patch("src.ingestao.validar_permissoes_mercado_livre.HTTPAdapter", return_value=self.adaptador)
        self.fabrica = fabrica.start()
        self.addCleanup(fabrica.stop)

    def credencial(self, expira_em):
        emitido_em = AGORA - timedelta(hours=1)
        return TOKEN_FICTICIO, emitido_em.isoformat(), int((expira_em - emitido_em).total_seconds())

    def resposta_anuncios(self, codigo=200):
        retorno = Mock(spec_set=["status_code", "headers", "json", "close"])
        retorno.status_code = codigo
        retorno.headers = {"Retry-After": "0"}
        retorno.json.return_value = {"results": ["MLB101"], "paging": {"offset": 0, "limit": 1, "total": 8}}
        self.adaptador.send.return_value = retorno
        return retorno

    def test_le_a_ultima_revisao_confirmada_e_faz_apenas_um_get_de_anuncios(self):
        token, emitido_em, duracao = self.credencial(AGORA + timedelta(minutes=11))
        conteudo = criptografar_tokens({
            "access_token": token,
            "refresh_token": REFRESH_FICTICIO,
            "obtido_em": emitido_em,
            "expires_in": duracao,
        }, CHAVE_FICTICIA)
        self.databricks.side_effect = [
            json_em_memoria({"contents": [
                {"name": "confirmacao_000000000002.json"},
                {"name": "confirmacao_000000000003.json"},
                {"name": "manifesto_pendente.json"},
            ]}),
            json_em_memoria({"revisao": 3, "manifesto": MANIFESTO}),
            json_em_memoria({
                "versao_ativa": ARQUIVO,
                "versao_anterior": None,
                "confirmado_em_utc": AGORA.isoformat(),
            }),
            io.BytesIO(conteudo),
        ]
        retorno = self.resposta_anuncios()

        resultado = validacao._executar(AGORA)

        self.assertEqual(resultado, ResultadoValidacao(RecursoValidacao.ANUNCIOS, "resposta_validada", 200, True))
        self.assertNotIn(TOKEN_FICTICIO, repr(resultado))
        self.assertNotIn(REFRESH_FICTICIO, repr(resultado))
        requisicoes_db = [chamada.args[0] for chamada in self.databricks.call_args_list]
        self.assertEqual([r.get_method() for r in requisicoes_db], ["GET"] * 4)
        caminhos = [urlsplit(r.full_url).path for r in requisicoes_db]
        self.assertTrue(caminhos[0].startswith("/api/2.0/fs/directories/"))
        self.assertEqual([p.rsplit("/", 1)[-1] for p in caminhos[1:]], [
            "confirmacao_000000000003.json", MANIFESTO, ARQUIVO,
        ])
        opener = self.instalar_opener.call_args.args[0]
        handler = next(h for h in opener.handlers if isinstance(h, validacao._LeituraDatabricks))
        self.assertTrue(all(handler.default_open(req) is None for req in requisicoes_db))
        self.assertIsNone(handler.redirect_request(None, None, 302, None, None, "https://example.invalid"))
        self.fabrica.assert_called_once_with(max_retries=0)
        self.adaptador.send.assert_called_once()
        envio = self.adaptador.send.call_args.args[0]
        destino = urlsplit(envio.url)
        self.assertEqual(envio.method, "GET")
        self.assertEqual(destino.netloc, "api.mercadolibre.com")
        self.assertEqual(destino.path, f"/users/{VENDEDOR_FICTICIO}/items/search")
        self.assertEqual(parse_qs(destino.query), {"limit": ["1"], "offset": ["0"]})
        self.assertEqual(envio.headers["Authorization"], f"Bearer {TOKEN_FICTICIO}")
        self.assertNotIn(REFRESH_FICTICIO, str(envio.headers))
        retorno.close.assert_called_once_with()

    def test_transporte_do_databricks_rejeita_escrita_ou_saida_do_workspace(self):
        handler = validacao._LeituraDatabricks(AMBIENTE["DATABRICKS_HOST"])
        for metodo, url in (
            ("PUT", f"{AMBIENTE['DATABRICKS_HOST']}/api/2.0/fs/files/controle"),
            ("GET", "https://example.invalid/controle"),
            ("GET", "http://dbc-ficticio.cloud.databricks.com/controle"),
        ):
            with self.subTest(metodo=metodo), self.assertRaisesRegex(OSError, "fora do escopo"):
                handler.default_open(Request(url, method=metodo))

    def test_bloqueia_evento_branch_workflow_reexecucao_ou_confirmacao_invalidos(self):
        casos = {
            "GITHUB_ACTIONS": "false",
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_REPOSITORY": "exemplo/fork",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_WORKFLOW_REF": "exemplo/outro-workflow.yml@refs/heads/etapa-4-validacao-anuncios",
            "GITHUB_RUN_ATTEMPT": "2",
            "AUTORIZACAO_SONDA_ANUNCIOS": "autorizo",
        }
        for nome, valor in casos.items():
            with self.subTest(nome=nome), patch.dict(os.environ, {nome: valor}):
                self.assertEqual(validacao._executar(AGORA).situacao, "aguardando_autorizacao")
        self.instalar_opener.assert_not_called()
        self.databricks.assert_not_called()
        self.adaptador.send.assert_not_called()

    def test_bloqueia_depuracao_antes_de_ler_credenciais(self):
        for nome, valor in (("RUNNER_DEBUG", "1"), ("SSLKEYLOGFILE", "tls-ficticio.log")):
            with self.subTest(nome=nome), patch.dict(os.environ, {nome: valor}):
                self.assertEqual(validacao._executar(AGORA).situacao, "depuracao_http_ativa")
        with patch.object(http.client.HTTPConnection, "debuglevel", 1):
            self.assertEqual(validacao._executar(AGORA).situacao, "depuracao_http_ativa")
        self.instalar_opener.assert_not_called()
        self.databricks.assert_not_called()
        self.adaptador.send.assert_not_called()

    def test_rejeita_vendedor_host_e_segredos_invalidos_antes_do_get(self):
        casos = (
            ("MERCADO_LIVRE_SELLER_ID", "MLB101"),
            ("DATABRICKS_HOST", "https://example.invalid"),
            ("DATABRICKS_HOST", "https://dbc-ficticio.cloud.databricks.com@exemplo.invalid"),
            ("DATABRICKS_TOKEN", ""),
            ("CHAVE_CRIPTOGRAFIA_OAUTH", ""),
        )
        for nome, valor in casos:
            with self.subTest(nome=nome), patch.dict(os.environ, {nome: valor}):
                self.assertEqual(validacao._executar(AGORA).situacao, "configuracao_invalida")
        self.instalar_opener.assert_not_called()
        self.databricks.assert_not_called()
        self.adaptador.send.assert_not_called()

    def test_token_expirado_ou_com_ate_dez_minutos_bloqueia_a_sonda(self):
        for diferenca, situacao in (
            (timedelta(seconds=-1), "token_expirado"),
            (timedelta(0), "token_expirado"),
            (timedelta(minutes=9), "token_proximo_do_vencimento"),
            (timedelta(minutes=10), "token_proximo_do_vencimento"),
        ):
            with (
                self.subTest(diferenca=diferenca),
                patch.object(validacao, "_ler_credencial_confirmada", return_value=self.credencial(AGORA + diferenca)),
            ):
                resultado = validacao._executar(AGORA)
                self.assertEqual(resultado, ResultadoValidacao(RecursoValidacao.ANUNCIOS, situacao))
        self.fabrica.assert_not_called()
        self.adaptador.send.assert_not_called()

    def test_metadados_da_credencial_invalidos_bloqueiam_a_sonda(self):
        emitido_em = (AGORA - timedelta(minutes=5)).isoformat()
        casos = (
            ("", emitido_em, 3600),
            (TOKEN_FICTICIO, "2026-12-08T11:55:00", 3600),
            (TOKEN_FICTICIO, (AGORA + timedelta(minutes=1)).isoformat(), 3600),
            (TOKEN_FICTICIO, emitido_em, True),
            (TOKEN_FICTICIO, emitido_em, 3600.5),
            (TOKEN_FICTICIO, emitido_em, 0),
        )
        for dados in casos:
            with self.subTest(), patch.object(validacao, "_ler_credencial_confirmada", return_value=dados):
                self.assertEqual(validacao._executar(AGORA).situacao, "credencial_invalida")
        self.fabrica.assert_not_called()
        self.adaptador.send.assert_not_called()

    def test_falha_de_acesso_ao_databricks_devolve_apenas_os_campos_sanitizados(self):
        self.databricks.side_effect = RuntimeError(f"{DATABRICKS_FICTICIO} {REFRESH_FICTICIO} {TOKEN_FICTICIO}")
        saida = io.StringIO()
        erros = io.StringIO()

        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erros):
            codigo = validacao.main()

        self.assertEqual(codigo, 1)
        self.assertEqual(erros.getvalue(), "")
        self.assertEqual(len(saida.getvalue().splitlines()), 1)
        self.assertEqual(json.loads(saida.getvalue()), {
            "recurso": "anuncios",
            "situacao": "armazenamento_indisponivel",
            "codigo_http": None,
            "resposta_compativel": None,
        })
        self.adaptador.send.assert_not_called()

    def test_sem_revisao_confirmada_interrompe_a_leitura(self):
        self.databricks.return_value = json_em_memoria({"contents": [{"name": "manifesto_pendente.json"}]})

        self.assertEqual(validacao._executar(AGORA).situacao, "armazenamento_indisponivel")
        self.databricks.assert_called_once()
        self.adaptador.send.assert_not_called()

    def test_recusas_e_rate_limit_encerram_sem_repetir_a_consulta(self):
        credencial = self.credencial(AGORA + timedelta(minutes=11))
        with patch.object(validacao, "_ler_credencial_confirmada", return_value=credencial):
            for codigo, situacao in ((401, "autenticacao_recusada"), (403, "acesso_negado"), (429, "limite_atingido")):
                with self.subTest(codigo=codigo):
                    self.adaptador.send.reset_mock()
                    resposta = self.resposta_anuncios(codigo)
                    self.assertEqual(validacao._executar(AGORA), ResultadoValidacao(
                        RecursoValidacao.ANUNCIOS, situacao, codigo,
                    ))
                    self.adaptador.send.assert_called_once()
                    resposta.json.assert_not_called()

    def test_excecao_inesperada_nao_exibe_detalhes_do_transporte(self):
        saida = io.StringIO()
        erros = io.StringIO()
        with (
            patch.object(validacao, "_executar", side_effect=Exception(f"{TOKEN_FICTICIO} corpo_ficticio")),
            contextlib.redirect_stdout(saida),
            contextlib.redirect_stderr(erros),
        ):
            codigo = validacao.main()

        self.assertEqual(codigo, 1)
        self.assertEqual(erros.getvalue(), "")
        self.assertEqual(json.loads(saida.getvalue()), {
            "recurso": "anuncios", "situacao": "falha_validacao", "codigo_http": None,
            "resposta_compativel": None,
        })
