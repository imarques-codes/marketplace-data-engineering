"""Eu simulo cada sonda de permissão com um adaptador HTTP fictício."""

import contextlib
from datetime import datetime
import http.client
import io
import logging
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from requests import Request
from requests.exceptions import ConnectionError, Timeout
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import ProtocolError

from src.ingestao._periodo_mercado_livre import PeriodoConsulta
from src.ingestao.validar_permissoes_mercado_livre import ResultadoValidacao, RecursoValidacao, validar_permissao


MODULO = "src.ingestao.validar_permissoes_mercado_livre"
TOKEN_FICTICIO = "token_ficticio"
VENDEDOR = 123
ANUNCIO = "MLB101"
PEDIDO = 201
ENVIO = 301
PERIODO = PeriodoConsulta(
    datetime.fromisoformat("2026-12-01T00:00:00Z"), datetime.fromisoformat("2026-12-02T00:00:00Z")
)
SONDAS_FICTICIAS = (
    ("anuncios", VENDEDOR, {}),
    ("anuncio", ANUNCIO, {"vendedor_id": VENDEDOR}),
    ("estoque", "MLBU11", {}),
    ("pedidos", VENDEDOR, {"periodo": PERIODO}),
    ("pedido", PEDIDO, {"vendedor_id": VENDEDOR}),
    ("envios_pedido", PEDIDO, {}),
    ("envio", ENVIO, {}),
    ("visitas", ANUNCIO, {"periodo": PERIODO}),
)


def resposta(codigo=200, dados=None):
    retorno = Mock(spec_set=["status_code", "headers", "json", "close"])
    retorno.status_code = codigo
    retorno.headers = {"Retry-After": "0"}
    retorno.json.return_value = dados
    return retorno


@contextlib.contextmanager
def nivel_logger(nome, nivel):
    logger = logging.getLogger(nome)
    anterior = logger.level
    logger.setLevel(nivel)
    try:
        yield logger
    finally:
        logger.setLevel(anterior)


class TestValidarPermissoesMercadoLivre(unittest.TestCase):
    def setUp(self):
        self.adaptador = Mock(spec_set=["send", "close"])
        fabrica = patch(f"{MODULO}.HTTPAdapter", return_value=self.adaptador)
        self.fabrica = fabrica.start()
        self.addCleanup(fabrica.stop)

    def sondar(self, recurso, identificador, **opcoes):
        return validar_permissao(
            recurso, identificador, token_acesso=TOKEN_FICTICIO, autorizacao_explicita=True, **opcoes
        )

    def verificar_compatibilidade(self, recurso, identificador, dados, caminho, **opcoes):
        retorno = resposta(dados=dados)
        self.adaptador.send.return_value = retorno

        resultado = self.sondar(recurso, identificador, **opcoes)

        self.assertEqual(resultado, ResultadoValidacao(RecursoValidacao(recurso), "resposta_validada", 200, True))
        self.fabrica.assert_called_once_with(max_retries=0)
        requisicao = self.adaptador.send.call_args.args[0]
        self.adaptador.send.assert_called_once_with(requisicao, timeout=(5, 30), verify=True, stream=True)
        self.assertEqual(requisicao.method, "GET")
        destino = urlsplit(requisicao.url)
        self.assertEqual(
            (destino.scheme, destino.netloc, destino.path), ("https", "api.mercadolibre.com", caminho)
        )
        self.assertEqual(requisicao.headers["Authorization"], f"Bearer {TOKEN_FICTICIO}")
        self.assertNotIn(TOKEN_FICTICIO, requisicao.url)
        self.assertNotIn("Cookie", requisicao.headers)
        retorno.close.assert_called_once_with()
        self.adaptador.close.assert_called_once_with()
        return requisicao

    def test_bloqueia_sem_confirmacao_booleana_explicita(self):
        esperado = ResultadoValidacao(RecursoValidacao.ANUNCIOS, "aguardando_autorizacao")

        self.assertEqual(validar_permissao("anuncios"), esperado)
        for falso in (False, None, 1, "sim"):
            with self.subTest(falso=falso):
                self.assertEqual(validar_permissao("anuncios", VENDEDOR, autorizacao_explicita=falso), esperado)
        self.fabrica.assert_not_called()
        self.adaptador.send.assert_not_called()

    def test_bloqueia_depuracao_de_baixo_nivel_antes_de_criar_o_transporte(self):
        conexoes = (
            http.client.HTTPConnection,
            http.client.HTTPSConnection,
            HTTPConnectionPool.ConnectionCls,
            HTTPSConnectionPool.ConnectionCls,
        )
        esperado = ResultadoValidacao(RecursoValidacao.ENVIO, "depuracao_http_ativa")
        for conexao in conexoes:
            with self.subTest(modulo=conexao.__module__, conexao=conexao.__name__):
                saida = io.StringIO()
                with (
                    patch.object(conexao, "debuglevel", 1),
                    contextlib.redirect_stdout(saida),
                    contextlib.redirect_stderr(saida),
                ):
                    resultado = self.sondar("envio", ENVIO)

                self.assertEqual(resultado, esperado)
                self.assertEqual(saida.getvalue(), "")
        self.fabrica.assert_not_called()
        self.adaptador.send.assert_not_called()

    def test_bloqueia_debug_herdado_do_logger_raiz_para_todas_as_sondas(self):
        saida = io.StringIO()
        with (
            nivel_logger("urllib3", logging.NOTSET),
            nivel_logger("urllib3.connectionpool", logging.NOTSET),
            self.assertNoLogs(level=logging.DEBUG),
            contextlib.redirect_stdout(saida),
            contextlib.redirect_stderr(saida),
        ):
            for recurso, identificador, opcoes in SONDAS_FICTICIAS:
                with self.subTest(recurso=recurso):
                    resultado = self.sondar(recurso, identificador, **opcoes)
                    esperado = ResultadoValidacao(RecursoValidacao(recurso), "depuracao_http_ativa")
                    self.assertEqual(resultado, esperado)

        self.assertEqual(saida.getvalue(), "")
        self.fabrica.assert_not_called()
        self.adaptador.send.assert_not_called()

    def test_bloqueia_debug_explicito_em_descendentes_do_urllib3(self):
        for nome in ("urllib3.connectionpool", "urllib3.util.retry"):
            with (
                self.subTest(logger=nome),
                nivel_logger(None, logging.WARNING),
                nivel_logger("urllib3", logging.WARNING),
                self.assertNoLogs(nome, level=logging.DEBUG),
            ):
                resultado = self.sondar("envio", ENVIO)
                self.assertEqual(resultado, ResultadoValidacao(RecursoValidacao.ENVIO, "depuracao_http_ativa"))
        self.fabrica.assert_not_called()
        self.adaptador.send.assert_not_called()

    def test_considera_inativo_o_debug_suprimido_pelo_logging(self):
        self.addCleanup(logging.disable, logging.getLogger().manager.disable)
        logging.disable(logging.DEBUG)

        with nivel_logger("urllib3.connectionpool", logging.DEBUG):
            self.verificar_compatibilidade(
                "envio", ENVIO, {"id": ENVIO, "status": "delivered"}, f"/shipments/{ENVIO}"
            )

    def test_reconfere_depuracao_ativada_durante_a_preparacao_da_requisicao(self):
        preparar = Request.prepare

        with nivel_logger("urllib3.connectionpool", logging.WARNING) as logger:
            def preparar_com_debug(requisicao):
                preparada = preparar(requisicao)
                logger.setLevel(logging.DEBUG)
                return preparada

            with patch.object(Request, "prepare", preparar_com_debug):
                resultado = self.sondar("envio", ENVIO)

        self.assertEqual(resultado, ResultadoValidacao(RecursoValidacao.ENVIO, "depuracao_http_ativa"))
        self.fabrica.assert_called_once_with(max_retries=0)
        self.adaptador.close.assert_called_once_with()
        self.adaptador.send.assert_not_called()

    def test_rejeita_entradas_invalidas_sem_enviar_get(self):
        sem_token = validar_permissao("anuncios", VENDEDOR, autorizacao_explicita=True)
        id_invalido = self.sondar("anuncio", "MLB1/../oauth/token", vendedor_id=VENDEDOR)
        self.assertEqual(sem_token.situacao, "entrada_invalida")
        self.assertEqual(id_invalido.situacao, "entrada_invalida")
        self.adaptador.send.assert_not_called()

    def test_valida_lista_de_anuncios_com_uma_pagina_e_um_resultado_no_maximo(self):
        requisicao = self.verificar_compatibilidade(
            "anuncios", VENDEDOR, {"results": [ANUNCIO], "paging": {"offset": 0, "limit": 1, "total": 2}},
            f"/users/{VENDEDOR}/items/search",
        )

        self.assertEqual(parse_qs(urlsplit(requisicao.url).query), {"limit": ["1"], "offset": ["0"]})

    def test_valida_detalhe_do_anuncio_e_estoque_do_item(self):
        self.verificar_compatibilidade(
            "anuncio", ANUNCIO, {"id": ANUNCIO, "seller_id": VENDEDOR, "available_quantity": 0},
            f"/items/{ANUNCIO}", vendedor_id=VENDEDOR,
        )

    def test_valida_estoque_do_user_product(self):
        self.verificar_compatibilidade(
            "estoque", "MLBU11", {"locations": [{"type": "seller_warehouse", "quantity": 0}]},
            "/user-products/MLBU11/stock",
        )

    def test_valida_lista_de_pedidos_com_limite_de_um(self):
        with patch("src.ingestao.consultar_pedidos._limite_retencao", return_value=PERIODO.inicio):
            requisicao = self.verificar_compatibilidade(
                "pedidos", VENDEDOR, {"results": [], "paging": {"offset": 0, "limit": 1, "total": 0}},
                "/orders/search", periodo=PERIODO,
            )

        parametros = parse_qs(urlsplit(requisicao.url).query)
        self.assertEqual(parametros["seller"], [str(VENDEDOR)])
        self.assertEqual(parametros["limit"], ["1"])
        self.assertEqual(parametros["offset"], ["0"])

    def test_valida_detalhe_de_pedido_no_formato_novo_sem_expor_dados_do_comprador(self):
        requisicao = self.verificar_compatibilidade(
            "pedido", PEDIDO, {
                "id": PEDIDO,
                "seller": {"id": VENDEDOR},
                "date_created": "2026-12-01T08:00:00Z",
                "status": "paid",
                "currency_id": "BRL",
                "total_amount": 15,
                "order_items": [{"item": {"id": ANUNCIO}, "quantity": 1, "unit_price": 15, "currency_id": "BRL"}],
                "buyer": {"email": "comprador-ficticio@example.invalid"},
            },
            f"/orders/{PEDIDO}", vendedor_id=VENDEDOR,
        )

        self.assertEqual(requisicao.headers["x-format-new"], "true")

    def test_valida_vinculos_de_envio_na_hosted_view(self):
        requisicao = self.verificar_compatibilidade(
            "envios_pedido", PEDIDO, [{"id": ENVIO, "type": "forward"}], f"/orders/{PEDIDO}/shipments"
        )

        self.assertEqual(requisicao.headers["X-New-Domain"], "true")
        self.assertEqual(parse_qs(urlsplit(requisicao.url).query), {"hosted": ["true"]})

    def test_valida_detalhe_de_envio_no_formato_novo(self):
        requisicao = self.verificar_compatibilidade(
            "envio", ENVIO, {"id": ENVIO, "status": "delivered"}, f"/shipments/{ENVIO}"
        )

        self.assertEqual(requisicao.headers["x-format-new"], "true")

    def test_valida_visitas_com_janela_explicita(self):
        requisicao = self.verificar_compatibilidade(
            "visitas", ANUNCIO, {
                "item_id": ANUNCIO, "total_visits": 0,
                "date_from": "2026-12-01T00:00:00Z", "date_to": "2026-12-02T00:00:00Z",
            },
            f"/items/{ANUNCIO}/visits/time_window", periodo=PERIODO,
        )

        self.assertEqual(
            parse_qs(urlsplit(requisicao.url).query), {"last": ["1"], "unit": ["day"], "ending": ["2026-12-02"]}
        )

    def test_rejeita_respostas_200_incompativeis_por_recurso(self):
        with patch("src.ingestao.consultar_pedidos._limite_retencao", return_value=PERIODO.inicio):
            for recurso, identificador, opcoes in SONDAS_FICTICIAS:
                with self.subTest(recurso=recurso):
                    self.adaptador.send.reset_mock()
                    retorno = resposta(dados={"dado_excedente": "privado-ficticio@example.invalid"})
                    self.adaptador.send.return_value = retorno

                    resultado = self.sondar(recurso, identificador, **opcoes)

                    self.assertEqual(resultado, ResultadoValidacao(
                        RecursoValidacao(recurso), "resposta_incompativel", 200, False
                    ))
                    self.assertNotIn("privado-ficticio", repr(resultado))
                    self.adaptador.send.assert_called_once()
                    retorno.close.assert_called_once_with()

    def test_distingue_204_esperado_de_204_fora_do_contrato(self):
        for recurso, identificador, compativel in (("envios_pedido", PEDIDO, True), ("envio", ENVIO, False)):
            with self.subTest(recurso=recurso):
                retorno = resposta(204)
                self.adaptador.send.return_value = retorno

                resultado = self.sondar(recurso, identificador)

                esperado = ResultadoValidacao(RecursoValidacao(recurso), "sem_conteudo", 204, compativel)
                self.assertEqual(resultado, esperado)
                retorno.json.assert_not_called()
                retorno.close.assert_called_once_with()

    def test_distingue_401_403_404_429_e_redirecionamentos_sem_ler_corpos_nem_repetir(self):
        casos = {
            302: "http_inesperado", 401: "autenticacao_recusada", 403: "acesso_negado",
            404: "recurso_indisponivel", 429: "limite_atingido",
        }
        for codigo, situacao in casos.items():
            with self.subTest(codigo=codigo):
                self.adaptador.send.reset_mock()
                retorno = resposta(codigo)
                self.adaptador.send.return_value = retorno

                resultado = self.sondar("visitas", ANUNCIO, periodo=PERIODO)

                self.assertEqual(resultado, ResultadoValidacao(RecursoValidacao.VISITAS, situacao, codigo))
                self.adaptador.send.assert_called_once()
                retorno.json.assert_not_called()
                retorno.close.assert_called_once_with()

    def test_cada_sonda_preserva_recusas_de_autenticacao_e_de_acesso(self):
        with patch("src.ingestao.consultar_pedidos._limite_retencao", return_value=PERIODO.inicio):
            for recurso, identificador, opcoes in SONDAS_FICTICIAS:
                for codigo, situacao in ((401, "autenticacao_recusada"), (403, "acesso_negado")):
                    with self.subTest(recurso=recurso, codigo=codigo):
                        self.adaptador.send.reset_mock()
                        retorno = resposta(codigo)
                        self.adaptador.send.return_value = retorno

                        resultado = self.sondar(recurso, identificador, **opcoes)

                        self.assertEqual(resultado, ResultadoValidacao(RecursoValidacao(recurso), situacao, codigo))
                        self.adaptador.send.assert_called_once()
                        retorno.json.assert_not_called()
                        retorno.close.assert_called_once_with()

    def test_detalhe_publico_de_outro_vendedor_nao_confirma_a_sonda_da_conta(self):
        self.adaptador.send.return_value = resposta(dados={"id": ANUNCIO, "seller_id": VENDEDOR + 1})

        resultado = self.sondar("anuncio", ANUNCIO, vendedor_id=VENDEDOR)

        self.assertEqual(resultado, ResultadoValidacao(RecursoValidacao.ANUNCIO, "resposta_incompativel", 200, False))

    def test_omissao_de_consulta_por_retencao_nao_simula_sucesso_http(self):
        with patch("src.ingestao.consultar_pedidos._limite_retencao", return_value=PERIODO.fim):
            resultado = self.sondar("pedidos", VENDEDOR, periodo=PERIODO)

        self.assertEqual(resultado, ResultadoValidacao(RecursoValidacao.PEDIDOS, "consulta_indisponivel"))
        self.adaptador.send.assert_not_called()

    def test_sanitiza_falhas_de_rede_e_de_leitura_do_corpo(self):
        retorno = resposta()
        detalhe_privado = (
            f"{TOKEN_FICTICIO} https://api.mercadolibre.com/shipments/{ENVIO} "
            '{"comprador": "comprador-ficticio@example.invalid"}'
        )
        retorno.json.side_effect = ConnectionError(detalhe_privado)
        self.adaptador.send.side_effect = [Timeout(detalhe_privado), retorno]
        saida = io.StringIO()

        with (
            contextlib.redirect_stdout(saida),
            contextlib.redirect_stderr(saida),
            self.assertNoLogs(level=logging.INFO),
        ):
            timeout = self.sondar("envio", ENVIO)
            falha_leitura = self.sondar("envio", ENVIO)

        self.assertEqual(timeout, ResultadoValidacao(RecursoValidacao.ENVIO, "falha_transporte"))
        self.assertEqual(falha_leitura, ResultadoValidacao(RecursoValidacao.ENVIO, "falha_transporte", 200))
        self.assertEqual(saida.getvalue(), "")
        retorno.close.assert_called_once_with()

    def test_sanitiza_falha_ao_fechar_resposta(self):
        retorno = resposta(dados={"id": ENVIO, "status": "delivered"})
        retorno.close.side_effect = ProtocolError(f"{TOKEN_FICTICIO} /shipments/{ENVIO} corpo_ficticio")
        self.adaptador.send.return_value = retorno
        saida = io.StringIO()

        with (
            contextlib.redirect_stdout(saida),
            contextlib.redirect_stderr(saida),
            self.assertNoLogs(level=logging.INFO),
        ):
            resultado = self.sondar("envio", ENVIO)

        self.assertEqual(resultado, ResultadoValidacao(RecursoValidacao.ENVIO, "falha_transporte", 200))
        self.assertEqual(saida.getvalue(), "")
        self.adaptador.close.assert_called_once_with()

    def test_bloqueia_saida_da_rota_ou_requisicao_adicional(self):
        def tentar_fora_da_rota(identificador, token_acesso, *, cliente_http):
            cliente_http.get(
                "https://api.mercadolibre.com/oauth/token", headers={}, params=None,
                timeout=(5, 30), allow_redirects=False,
            )

        with patch(f"{MODULO}.consultar_anuncio", side_effect=tentar_fora_da_rota):
            resultado = self.sondar("anuncio", ANUNCIO, vendedor_id=VENDEDOR)
        self.assertEqual(resultado, ResultadoValidacao(RecursoValidacao.ANUNCIO, "fora_do_escopo"))
        self.adaptador.send.assert_not_called()

        def tentar_segundo_get(identificador, token_acesso, *, cliente_http):
            for _ in range(2):
                cliente_http.get(
                    f"https://api.mercadolibre.com/items/{identificador}", headers={}, params=None,
                    timeout=(5, 30), allow_redirects=False,
                )

        retorno = resposta()
        self.adaptador.send.return_value = retorno
        with patch(f"{MODULO}.consultar_anuncio", side_effect=tentar_segundo_get):
            resultado = self.sondar("anuncio", ANUNCIO, vendedor_id=VENDEDOR)
        self.assertEqual(resultado, ResultadoValidacao(RecursoValidacao.ANUNCIO, "fora_do_escopo", 200))
        self.adaptador.send.assert_called_once()
        retorno.close.assert_called_once_with()
