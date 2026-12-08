"""Eu verifico os contratos de pedidos, envios e visitas com dados fictícios."""

import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock

from src.ingestao._cliente_mercado_livre import ErroConsultaMercadoLivre, RespostaInvalidaMercadoLivre
from src.ingestao._periodo_mercado_livre import PeriodoConsulta
from src.ingestao.consultar_envios import ConsultaEnvios, consultar_envios_pedidos, listar_envios_pedido
from src.ingestao.consultar_pedidos import consultar_pedido, listar_pedidos
from src.ingestao.consultar_visitas import VisitasAnuncio, consultar_visitas
from src.ingestao.metricas_negocio import calcular_conversao, calcular_metricas


API = "https://api.mercadolibre.com"
TOKEN = "token_ficticio"
VENDEDOR = 123
ANUNCIO = "MLB101"
REFERENCIA = datetime.fromisoformat("2026-12-08T12:00:00Z")
PERIODO = PeriodoConsulta(
    datetime.fromisoformat("2026-11-30T21:00:00-03:00"),
    datetime.fromisoformat("2026-12-02T21:00:00-03:00"),
)


def resposta(dados=None, *, codigo=200):
    retorno = Mock(spec_set=["status_code", "headers", "json"])
    retorno.status_code = codigo
    retorno.headers = {}
    retorno.json.return_value = dados
    return retorno


def item(*, anuncio=ANUNCIO, variacao=None, quantidade=2, valor=15.1, bruto=35, moeda="BRL"):
    return {
        "item": {"id": anuncio, "variation_id": variacao},
        "quantity": quantidade,
        "unit_price": valor,
        "gross_price": bruto,
        "currency_id": moeda,
    }


def pedido(identificador, *, status="paid", total=30.2, moeda="BRL", **campos):
    return {
        "id": identificador,
        "seller": {"id": VENDEDOR},
        "date_created": "2026-12-01T08:30:00.000-04:00",
        "status": status,
        "total_amount": total,
        "currency_id": moeda,
        "order_items": [item(moeda=moeda)],
        **campos,
    }


def pagina(pedidos, *, offset=0, total=None, limite=50):
    return resposta({
        "results": pedidos,
        "paging": {"offset": offset, "total": len(pedidos) if total is None else total, "limit": limite},
    })


def pedidos_no_periodo(cliente_http, *, periodo=PERIODO, referencia=REFERENCIA, **opcoes):
    return listar_pedidos(VENDEDOR, periodo, TOKEN, cliente_http=cliente_http, referencia=referencia, **opcoes)


class TestPedidos(unittest.TestCase):
    def setUp(self):
        self.cliente = Mock(spec_set=["get"])

    def listar(self, **kwargs):
        return pedidos_no_periodo(self.cliente, **kwargs)

    def test_pagina_por_vendedor_e_data_e_aplica_fim_exclusivo(self):
        inicio = pedido(101, date_created="2026-12-01T00:00:00Z")
        fim = pedido(103, date_created="2026-12-03T00:00:00Z")
        self.cliente.get.side_effect = [
            pagina([inicio, pedido(102, status="cancelled")], total=4, limite=2),
            pagina([pedido(104), fim], offset=2, total=4, limite=2),
        ]

        consulta = self.listar(limite=2)

        self.assertEqual([p.id for p in consulta.pedidos], [101, 102, 104])
        self.assertEqual(consulta.total_informado, 4)
        self.assertTrue(consulta.completa)
        chamadas = self.cliente.get.call_args_list
        self.assertEqual([c.args[0] for c in chamadas], [f"{API}/orders/search"] * 2)
        self.assertEqual([c.kwargs["params"]["offset"] for c in chamadas], [0, 2])
        parametros = chamadas[0].kwargs["params"]
        self.assertEqual(parametros["seller"], VENDEDOR)
        self.assertIn("cancelled", parametros["order.status"].split(","))
        self.assertEqual(parametros["order.date_created.from"], "2026-12-01T00:00:00.000+00:00")
        self.assertEqual(parametros["order.date_created.to"], "2026-12-03T00:00:00.000+00:00")

    def test_respeita_limite_de_paginas_e_sinaliza_coleta_parcial(self):
        self.cliente.get.return_value = pagina([pedido(101)], total=4, limite=1)

        consulta = self.listar(limite=1, max_paginas=1)

        self.assertFalse(consulta.completa)
        self.assertEqual(consulta.total_informado, 4)
        self.cliente.get.assert_called_once()

    def test_paginas_com_pedido_repetido_impedem_completude_e_conversao(self):
        repetido = pedido(101)
        self.cliente.get.side_effect = [
            pagina([repetido], total=2, limite=1),
            pagina([repetido], offset=1, total=2, limite=1),
        ]

        consulta = self.listar(limite=1)
        conversao = calcular_conversao(consulta, ANUNCIO, VisitasAnuncio(ANUNCIO, PERIODO, 20))

        self.assertEqual(consulta.total_informado, 2)
        self.assertEqual([p.id for p in consulta.pedidos], [101])
        self.assertFalse(consulta.completa)
        self.assertFalse(calcular_metricas(consulta).consulta_completa)
        self.assertEqual(conversao.pedidos_pagos, 1)
        self.assertIsNone(conversao.taxa_percentual)

    def test_rejeita_quando_o_total_aumenta_ou_diminui_entre_paginas(self):
        for segunda_pagina in (
            pagina([pedido(102)], offset=1, total=3, limite=1),
            pagina([], offset=1, total=1, limite=1),
        ):
            with self.subTest(segunda_pagina=segunda_pagina):
                self.cliente.get.side_effect = [pagina([pedido(101)], total=2, limite=1), segunda_pagina]
                with self.assertRaisesRegex(RespostaInvalidaMercadoLivre, "total informado.*mudou"):
                    self.listar(limite=1)

    def test_periodo_fora_da_retencao_retorna_indisponibilidade_sem_get(self):
        for instante in ("2027-12-03T00:00:00Z", "2027-12-04T00:00:00Z"):
            with self.subTest(instante=instante):
                consulta = self.listar(referencia=datetime.fromisoformat(instante))
                conversao = calcular_conversao(consulta, ANUNCIO, VisitasAnuncio(ANUNCIO, PERIODO, 20))

                self.assertEqual(consulta.periodo, PERIODO)
                self.assertEqual(consulta.cobertura_historica, "indisponivel")
                self.assertEqual(consulta.pedidos, ())
                self.assertIsNone(consulta.total_informado)
                self.assertFalse(consulta.completa)
                self.assertIsNone(conversao.taxa_percentual)
        self.cliente.get.assert_not_called()

    def test_periodo_parcial_consulta_e_conta_somente_pedidos_a_partir_do_corte(self):
        antes_do_corte = pedido(101, date_created="2026-12-02T00:29:59Z")
        no_corte = pedido(102, date_created="2026-12-02T00:30:00Z")
        self.cliente.get.return_value = pagina([antes_do_corte, no_corte])

        consulta = self.listar(referencia=datetime.fromisoformat("2027-12-01T21:30:00-03:00"))
        conversao = calcular_conversao(consulta, ANUNCIO, VisitasAnuncio(ANUNCIO, PERIODO, 20))

        self.assertEqual(consulta.periodo, PERIODO)
        self.assertEqual(consulta.cobertura_historica, "parcial")
        self.assertEqual(consulta.total_informado, 2)
        self.assertEqual([p.id for p in consulta.pedidos], [102])
        self.assertFalse(consulta.completa)
        self.assertIsNone(conversao.taxa_percentual)
        self.cliente.get.assert_called_once()
        parametros = self.cliente.get.call_args.kwargs["params"]
        self.assertEqual(parametros["order.date_created.from"], "2026-12-02T00:30:00.000+00:00")
        self.assertEqual(parametros["order.date_created.to"], "2026-12-03T00:00:00.000+00:00")

    def test_periodo_inteiro_dentro_da_retencao_com_busca_vazia_permite_conversao_zero(self):
        self.cliente.get.return_value = pagina([])

        consulta = self.listar(referencia=datetime.fromisoformat("2027-12-01T00:00:00Z"))
        conversao = calcular_conversao(consulta, ANUNCIO, VisitasAnuncio(ANUNCIO, PERIODO, 20))

        self.assertEqual(consulta.cobertura_historica, "integral")
        self.assertEqual(consulta.total_informado, 0)
        self.assertTrue(consulta.completa)
        self.assertEqual(conversao.taxa_percentual, Decimal(0))
        self.cliente.get.assert_called_once()

    def test_retencao_usa_meses_de_calendario_em_ano_bissexto(self):
        periodo = PeriodoConsulta(
            datetime.fromisoformat("2027-02-28T09:00:00Z"), datetime.fromisoformat("2027-03-01T00:00:00Z")
        )
        self.cliente.get.return_value = pagina([])

        consulta = self.listar(periodo=periodo, referencia=datetime.fromisoformat("2028-02-29T09:15:00Z"))

        self.assertEqual(consulta.cobertura_historica, "parcial")
        self.assertEqual(consulta.total_informado, 0)
        self.assertFalse(consulta.completa)
        self.assertIsNone(calcular_conversao(consulta, ANUNCIO, VisitasAnuncio(ANUNCIO, periodo, 20)).taxa_percentual)
        parametros = self.cliente.get.call_args.kwargs["params"]
        self.assertEqual(parametros["order.date_created.from"], "2027-02-28T09:15:00.000+00:00")

    def test_rejeita_referencia_sem_fuso_antes_do_get(self):
        with self.assertRaisesRegex(ValueError, "referência.*fuso horário"):
            self.listar(referencia=REFERENCIA.replace(tzinfo=None))
        self.cliente.get.assert_not_called()

    def test_rejeita_periodos_e_limites_invalidos_antes_do_get(self):
        inicio = PERIODO.inicio
        with self.assertRaises(ValueError):
            PeriodoConsulta(inicio.replace(tzinfo=None), PERIODO.fim)
        with self.assertRaises(ValueError):
            PeriodoConsulta(PERIODO.fim, inicio)
        with self.assertRaises(ValueError):
            self.listar(periodo=PeriodoConsulta(inicio + timedelta(minutes=1), PERIODO.fim))
        for opcoes in ({"limite": 0}, {"limite": 51}, {"max_paginas": True}):
            with self.subTest(opcoes=opcoes), self.assertRaises(ValueError):
                self.listar(**opcoes)
        self.cliente.get.assert_not_called()

    def test_rejeita_respostas_com_paginacao_inconsistente(self):
        for retorno in (pagina([], total=1), pagina([pedido(101)], offset=2), pagina([pedido(101)], total=0)):
            with self.subTest(retorno=retorno), self.assertRaises(RespostaInvalidaMercadoLivre):
                self.cliente.get.return_value = retorno
                self.listar()

    def test_rejeita_duplicata_com_estado_conflitante(self):
        self.cliente.get.side_effect = [
            pagina([pedido(101)], total=2, limite=1),
            pagina([pedido(101, status="cancelled")], offset=1, total=2, limite=1),
        ]

        with self.assertRaises(RespostaInvalidaMercadoLivre):
            self.listar(limite=1)

    def test_rejeita_vendedor_divergente_e_campos_invalidos(self):
        for dados in (
            pedido(101, seller={"id": 999}),
            pedido(101, date_created="2026-12-01"),
            pedido(101, total="30.20"),
            pedido(101, total=float("inf")),
            pedido(101, order_items=[item(quantidade=True)]),
            pedido(101, order_items=[item(moeda="USD")]),
            pedido(101, order_items=[]),
        ):
            with self.subTest(dados=dados), self.assertRaises(RespostaInvalidaMercadoLivre):
                self.cliente.get.return_value = pagina([dados])
                self.listar()

    def test_consulta_detalhe_moderno_e_descarta_dados_do_comprador(self):
        linha = item(variacao=99)
        self.cliente.get.return_value = resposta(pedido(
            101,
            order_items=[linha, linha, item(variacao=98), item(variacao=99, valor=16)],
            buyer={"email": "comprador-ficticio@example.invalid"},
        ))

        detalhe = consultar_pedido(101, VENDEDOR, TOKEN, cliente_http=self.cliente)

        self.assertEqual(len(detalhe.itens), 4)
        self.assertEqual(detalhe.valor_total, Decimal("30.2"))
        self.assertNotIn("comprador-ficticio", repr(detalhe))
        self.cliente.get.assert_called_once_with(
            f"{API}/orders/101",
            headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/json", "x-format-new": "true"},
            params=None,
            timeout=(5, 30),
            allow_redirects=False,
        )

    def test_rejeita_detalhe_que_corresponde_a_outro_pedido(self):
        self.cliente.get.return_value = resposta(pedido(102))

        with self.assertRaises(RespostaInvalidaMercadoLivre):
            consultar_pedido(101, VENDEDOR, TOKEN, cliente_http=self.cliente)


class TestEnvios(unittest.TestCase):
    def setUp(self):
        self.cliente = Mock(spec_set=["get"])

    def test_consulta_hosted_view_e_deduplica_envio_compartilhado(self):
        sem_vinculo = resposta(codigo=204)
        self.cliente.get.side_effect = [
            pagina([pedido(101), pedido(102), pedido(103, shipping={"id": 999})]),
            resposta([
                {"id": 702, "type": "return"},
                {"id": 701, "type": "forward"},
                {"id": 701, "type": "forward"},
            ]),
            resposta([{"id": 701, "type": "forward"}, {"id": 703, "type": "forward"}]),
            sem_vinculo,
            resposta({"id": 702, "status": "delivered"}),
            resposta({"id": 701, "status": "delivered", "destination": {"street_name": "Rua Fictícia"}}),
            resposta({"id": 703, "status": "shipped"}),
        ]

        pedidos = pedidos_no_periodo(self.cliente)
        envios = consultar_envios_pedidos(pedidos, TOKEN, cliente_http=self.cliente)
        metricas = calcular_metricas(pedidos, envios=envios)

        sem_vinculo.json.assert_not_called()
        self.assertEqual(len(envios.vinculos), 4)
        self.assertEqual(metricas.entregas.envios_de_compra, 2)
        self.assertEqual(metricas.entregas.envios_entregues, 1)
        self.assertEqual(metricas.entregas.pedidos_sem_vinculo_de_compra, 1)
        self.assertNotIn("Rua Fictícia", repr(envios))
        chamadas = self.cliente.get.call_args_list
        self.assertEqual([c.args[0] for c in chamadas[1:4]], [
            f"{API}/orders/101/shipments", f"{API}/orders/102/shipments", f"{API}/orders/103/shipments",
        ])
        self.assertEqual([c.args[0] for c in chamadas[4:]], [
            f"{API}/shipments/702", f"{API}/shipments/701", f"{API}/shipments/703",
        ])
        for chamada in chamadas[1:4]:
            self.assertEqual(chamada.kwargs["params"], {"hosted": "true"})
            self.assertEqual(chamada.kwargs["headers"]["X-New-Domain"], "true")
        for chamada in chamadas[4:]:
            self.assertEqual(chamada.kwargs["headers"]["x-format-new"], "true")

    def test_lista_vazia_e_204_representam_ausencia_de_vinculo_retornado(self):
        self.cliente.get.side_effect = [resposta([]), resposta(codigo=204)]

        for id_pedido in (101, 102):
            self.assertEqual(listar_envios_pedido(id_pedido, TOKEN, cliente_http=self.cliente), ())

    def test_rejeita_objeto_legado_e_tipo_conflitante_na_hosted_view(self):
        for dados in (
            {"id": 700, "type": "forward"},
            [{"id": 700, "type": "forward"}, {"id": 700, "type": "return"}],
            [{"id": True, "type": "forward"}],
        ):
            with self.subTest(dados=dados), self.assertRaises(RespostaInvalidaMercadoLivre):
                self.cliente.get.return_value = resposta(dados)
                listar_envios_pedido(101, TOKEN, cliente_http=self.cliente)

    def test_nao_confunde_falta_de_permissao_com_pedido_sem_envio(self):
        self.cliente.get.return_value = resposta(codigo=403)

        with self.assertRaises(ErroConsultaMercadoLivre) as erro:
            listar_envios_pedido(101, TOKEN, cliente_http=self.cliente)
        self.assertEqual(erro.exception.codigo_http, 403)
        self.cliente.get.assert_called_once()

    def test_metricas_rejeitam_envios_de_outro_conjunto_de_pedidos(self):
        self.cliente.get.return_value = pagina([pedido(101)])
        consulta = pedidos_no_periodo(self.cliente)

        with self.assertRaises(ValueError):
            calcular_metricas(consulta, envios=ConsultaEnvios((102,), (), ()))


class TestVisitasEMetricas(unittest.TestCase):
    def setUp(self):
        self.cliente = Mock(spec_set=["get"])

    def visitas(self, **campos):
        return resposta({
            "item_id": ANUNCIO,
            "date_from": "2026-12-01T00:00:00Z",
            "date_to": "2026-12-03T00:00:00Z",
            "total_visits": 20,
            **campos,
        })

    def test_visitas_usam_fim_explicito_e_dias_utc(self):
        self.cliente.get.return_value = self.visitas()

        visitas = consultar_visitas(ANUNCIO, PERIODO, TOKEN, cliente_http=self.cliente)

        self.assertEqual(visitas, VisitasAnuncio(ANUNCIO, PERIODO, 20))
        self.cliente.get.assert_called_once_with(
            f"{API}/items/{ANUNCIO}/visits/time_window",
            headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/json"},
            params={"last": 2, "unit": "day", "ending": "2026-12-03"},
            timeout=(5, 30),
            allow_redirects=False,
        )

    def test_rejeita_janela_incompativel_com_visitas_antes_do_get(self):
        for fim in (PERIODO.inicio + timedelta(days=151), PERIODO.fim + timedelta(hours=1)):
            with self.subTest(fim=fim), self.assertRaises(ValueError):
                consultar_visitas(
                    ANUNCIO, PeriodoConsulta(PERIODO.inicio, fim), TOKEN, cliente_http=self.cliente
                )
        self.cliente.get.assert_not_called()

    def test_rejeita_visitas_de_outro_anuncio_ou_periodo(self):
        for campos in ({"date_to": "2026-12-02T00:00:00Z"}, {"item_id": "MLB102"}, {"total_visits": True}):
            with self.subTest(campos=campos), self.assertRaises(RespostaInvalidaMercadoLivre):
                self.cliente.get.return_value = self.visitas(**campos)
                consultar_visitas(ANUNCIO, PERIODO, TOKEN, cliente_http=self.cliente)

    def test_distingue_visitas_ausentes_zero_e_erro_de_permissao(self):
        self.cliente.get.side_effect = [
            resposta(codigo=404), self.visitas(total_visits=0), resposta(codigo=403)
        ]

        self.assertIsNone(consultar_visitas(ANUNCIO, PERIODO, TOKEN, cliente_http=self.cliente))
        self.assertEqual(consultar_visitas(ANUNCIO, PERIODO, TOKEN, cliente_http=self.cliente).total, 0)
        with self.assertRaises(ErroConsultaMercadoLivre) as erro:
            consultar_visitas(ANUNCIO, PERIODO, TOKEN, cliente_http=self.cliente)
        self.assertEqual(erro.exception.codigo_http, 403)

    def test_totaliza_pedidos_pagos_por_moeda_e_diferencia_status(self):
        self.cliente.get.return_value = pagina([
            pedido(101),
            pedido(102, total=20.05, order_items=[item(quantidade=1, bruto=23)]),
            pedido(103, moeda="USD", total=6.1, order_items=[item(moeda="USD", bruto=None)]),
            pedido(104, status="cancelled"),
            pedido(105, status="pending_cancel"),
            pedido(106, status="partially_refunded"),
            pedido(107, status="payment_in_process"),
        ])

        consulta = pedidos_no_periodo(self.cliente)
        metricas = calcular_metricas(consulta)

        self.assertEqual(metricas.pedidos_total, 7)
        self.assertEqual(metricas.pedidos_pagos, 3)
        self.assertEqual(metricas.pedidos_cancelados, 1)
        self.assertEqual(metricas.pedidos_em_cancelamento, 1)
        self.assertEqual(metricas.pedidos_em_outros_status, 2)
        self.assertEqual(metricas.unidades_vendidas, 5)
        brl, usd = metricas.faturamento
        self.assertEqual((brl.moeda, brl.faturamento_bruto, brl.valor_bruto_sem_descontos), (
            "BRL", Decimal("50.25"), Decimal("58"),
        ))
        self.assertEqual((usd.moeda, usd.faturamento_bruto, usd.valor_bruto_sem_descontos), (
            "USD", Decimal("6.1"), None,
        ))
        self.assertIsNone(metricas.entregas)

    def test_preserva_linhas_identicas_sem_duplicar_o_total_do_pedido(self):
        linha = item(quantidade=2, valor=15.1, bruto=35)
        self.cliente.get.return_value = pagina([pedido(101, total=60.4, order_items=[linha, linha])])

        consulta = pedidos_no_periodo(self.cliente)
        metricas = calcular_metricas(consulta)
        conversao = calcular_conversao(consulta, ANUNCIO, VisitasAnuncio(ANUNCIO, PERIODO, 20))

        itens = consulta.pedidos[0].itens
        self.assertEqual(len(itens), 2)
        self.assertEqual(itens[0], itens[1])
        self.assertEqual(metricas.pedidos_pagos, 1)
        self.assertEqual(metricas.unidades_vendidas, 4)
        self.assertEqual(metricas.faturamento[0].faturamento_bruto, Decimal("60.4"))
        self.assertEqual(metricas.faturamento[0].valor_bruto_sem_descontos, Decimal(70))
        self.assertEqual(conversao.taxa_percentual, Decimal(5))

    def test_conversao_conta_pedidos_distintos_do_mesmo_anuncio(self):
        self.cliente.get.side_effect = [
            pagina([
                pedido(101, order_items=[item(variacao=1), item(variacao=2)]),
                pedido(102),
                pedido(103, order_items=[item(anuncio="MLB102")]),
                pedido(104, status="cancelled"),
            ]),
            self.visitas(),
        ]

        pedidos = pedidos_no_periodo(self.cliente)
        visitas = consultar_visitas(ANUNCIO, PERIODO, TOKEN, cliente_http=self.cliente)
        conversao = calcular_conversao(pedidos, ANUNCIO, visitas)

        self.assertEqual(conversao.pedidos_pagos, 2)
        self.assertEqual(conversao.visitas, 20)
        self.assertEqual(conversao.taxa_percentual, Decimal("10"))

    def test_conversao_omite_taxa_em_coleta_parcial_ou_sem_visitas(self):
        self.cliente.get.side_effect = [pagina([pedido(101)], total=3), pagina([pedido(101)])]
        parcial = pedidos_no_periodo(self.cliente, max_paginas=1)
        completa = pedidos_no_periodo(self.cliente)

        self.assertFalse(calcular_metricas(parcial).consulta_completa)
        visitas_parciais = VisitasAnuncio(ANUNCIO, PERIODO, 20)
        self.assertIsNone(calcular_conversao(parcial, ANUNCIO, visitas_parciais).taxa_percentual)
        for visitas in (None, VisitasAnuncio(ANUNCIO, PERIODO, 0)):
            self.assertIsNone(calcular_conversao(completa, ANUNCIO, visitas).taxa_percentual)

    def test_conversao_rejeita_anuncio_ou_periodo_diferente(self):
        self.cliente.get.return_value = pagina([])
        consulta = pedidos_no_periodo(self.cliente)
        outra_janela = PeriodoConsulta(PERIODO.inicio, PERIODO.fim + timedelta(days=1))

        for visitas in (VisitasAnuncio("MLB102", PERIODO, 1), VisitasAnuncio(ANUNCIO, outra_janela, 1)):
            with self.subTest(visitas=visitas), self.assertRaises(ValueError):
                calcular_conversao(consulta, ANUNCIO, visitas)

    def test_conversao_com_visitas_e_sem_pedidos_pagos_e_zero(self):
        self.cliente.get.return_value = pagina([pedido(101, status="cancelled")])
        consulta = pedidos_no_periodo(self.cliente)

        conversao = calcular_conversao(consulta, ANUNCIO, VisitasAnuncio(ANUNCIO, PERIODO, 20))

        self.assertEqual(conversao.taxa_percentual, Decimal(0))
