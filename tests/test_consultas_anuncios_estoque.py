import io
import traceback
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from requests.exceptions import ConnectionError, Timeout

from src.ingestao._cliente_mercado_livre import (
    ErroConsultaMercadoLivre,
    RespostaInvalidaMercadoLivre,
)
from src.ingestao.consultar_anuncios import consultar_anuncio, consultar_vendedor, listar_anuncios
from src.ingestao.consultar_estoque import consultar_estoque, consultar_estoque_user_product


# Eu utilizo apenas dados fictícios para testar as consultas sem credenciais reais.
TOKEN = "token_ficticio"
VENDEDOR_ID = 123
ANUNCIO_ID = "MLB101"
API = "https://api.mercadolibre.com"


# Eu simulo respostas HTTP sem estabelecer conexões de rede.
def resposta(dados=None, *, codigo=200, cabecalhos=None):
    resultado = Mock(spec_set=["status_code", "headers", "json"])
    resultado.status_code = codigo
    resultado.headers = cabecalhos or {}
    resultado.json.return_value = dados
    return resultado


def pagina(ids, *, offset=0, limite=2, total=3):
    return resposta({"results": ids, "paging": {"offset": offset, "limit": limite, "total": total}})


def anuncio(**campos):
    return resposta({"id": ANUNCIO_ID, "seller_id": VENDEDOR_ID, **campos})


# Eu verifico identidade, paginação e validações dos dados de anúncios.
class TestConsultasAnuncios(unittest.TestCase):
    def setUp(self):
        self.cliente = Mock(spec_set=["get"])

    def test_identifica_vendedor_e_envia_token_apenas_no_cabecalho(self):
        self.cliente.get.return_value = resposta({"id": VENDEDOR_ID, "email": "ficticio@example.invalid"})

        self.assertEqual(consultar_vendedor(TOKEN, cliente_http=self.cliente), VENDEDOR_ID)
        self.cliente.get.assert_called_once_with(
            f"{API}/users/me",
            headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/json"},
            params=None,
            timeout=(5, 30),
            allow_redirects=False,
        )

    def test_rejeita_identidade_invalida(self):
        self.cliente.get.return_value = resposta({"id": True})

        with self.assertRaises(RespostaInvalidaMercadoLivre):
            consultar_vendedor(TOKEN, cliente_http=self.cliente)

    def test_lista_paginas_ate_o_fim(self):
        self.cliente.get.side_effect = [pagina(["MLB101", "MLB102"]), pagina(["MLB103"], offset=2)]

        resultado = listar_anuncios(VENDEDOR_ID, TOKEN, cliente_http=self.cliente, limite=2)

        self.assertEqual(resultado.ids, ("MLB101", "MLB102", "MLB103"))
        self.assertEqual(resultado.total, 3)
        self.assertTrue(resultado.completa)
        self.assertIsNone(resultado.proximo_offset)
        chamadas = self.cliente.get.call_args_list
        self.assertEqual([c.args[0] for c in chamadas], [f"{API}/users/{VENDEDOR_ID}/items/search"] * 2)
        self.assertEqual(
            [c.kwargs["params"] for c in chamadas], [{"limit": 2, "offset": 0}, {"limit": 2, "offset": 2}]
        )

    def test_retorna_offset_para_continuar_apos_limite_de_paginas(self):
        self.cliente.get.return_value = pagina(["MLB103", "MLB104"], offset=2, total=6)

        resultado = listar_anuncios(
            VENDEDOR_ID, TOKEN, cliente_http=self.cliente, limite=2, max_paginas=1, offset=2
        )

        self.assertEqual(resultado.ids, ("MLB103", "MLB104"))
        self.assertFalse(resultado.completa)
        self.assertEqual(resultado.proximo_offset, 4)
        self.cliente.get.assert_called_once()

    def test_restringe_janela_de_offset_e_sinaliza_cobertura_parcial(self):
        self.cliente.get.return_value = pagina(["MLB1099"], offset=999, limite=1, total=1100)

        resultado = listar_anuncios(VENDEDOR_ID, TOKEN, cliente_http=self.cliente, offset=999)

        self.assertEqual(resultado.ids, ("MLB1099",))
        self.assertFalse(resultado.completa)
        self.assertIsNone(resultado.proximo_offset)
        self.cliente.get.assert_called_once()
        self.assertEqual(self.cliente.get.call_args.kwargs["params"], {"limit": 1, "offset": 999})

    def test_aceita_vendedor_sem_anuncios(self):
        self.cliente.get.return_value = pagina([], total=0)

        resultado = listar_anuncios(VENDEDOR_ID, TOKEN, cliente_http=self.cliente, limite=2)

        self.assertEqual(resultado.ids, ())
        self.assertEqual(resultado.total, 0)
        self.assertTrue(resultado.completa)

    def test_rejeita_paginacao_inconsistente(self):
        for retorno in (pagina([], total=3), pagina(["MLB101"], offset=1), pagina(["MLB101"], total=0)):
            with self.subTest(retorno=retorno):
                self.cliente.get.return_value = retorno
                with self.assertRaises(RespostaInvalidaMercadoLivre):
                    listar_anuncios(VENDEDOR_ID, TOKEN, cliente_http=self.cliente, limite=2)

    def test_rejeita_id_repetido_entre_paginas(self):
        self.cliente.get.side_effect = [pagina(["MLB101", "MLB102"]), pagina(["MLB101"], offset=2)]

        with self.assertRaises(RespostaInvalidaMercadoLivre):
            listar_anuncios(VENDEDOR_ID, TOKEN, cliente_http=self.cliente, limite=2)

    def test_valida_parametros_de_paginacao_antes_da_consulta(self):
        for opcoes in ({"limite": 0}, {"limite": 51}, {"max_paginas": 0}, {"offset": 1000}, {"offset": True}):
            with self.subTest(opcoes=opcoes), self.assertRaises(ValueError):
                listar_anuncios(VENDEDOR_ID, TOKEN, cliente_http=self.cliente, **opcoes)
        self.cliente.get.assert_not_called()

    def test_detalhe_expoe_apenas_campos_selecionados(self):
        self.cliente.get.return_value = anuncio(
            title="Título fictício",
            status="active",
            available_quantity=0,
            seller_contact={"email": "privado"},
        )

        detalhe = consultar_anuncio(ANUNCIO_ID, TOKEN, cliente_http=self.cliente)

        self.assertEqual(detalhe.vendedor_id, VENDEDOR_ID)
        self.assertEqual(detalhe.titulo, "Título fictício")
        self.assertEqual(detalhe.status, "active")
        self.assertEqual(detalhe.quantidade_disponivel, 0)
        self.assertFalse(hasattr(detalhe, "seller_contact"))
        self.assertNotIn("Título fictício", repr(detalhe))

    def test_rejeita_detalhe_que_corresponde_a_outro_anuncio(self):
        self.cliente.get.return_value = resposta({"id": "MLB102", "seller_id": VENDEDOR_ID})

        with self.assertRaises(RespostaInvalidaMercadoLivre):
            consultar_anuncio(ANUNCIO_ID, TOKEN, cliente_http=self.cliente)

    def test_rejeita_anuncio_com_variacao_ou_quantidade_invalidas(self):
        for campos in (
            {"available_quantity": True},
            {"variations": [{}]},
            {"variations": [{"id": 1, "available_quantity": -1}]},
            {"variations": [{"id": 1}, {"id": 1}]},
            {"user_product_id": "MLB101"},
        ):
            with self.subTest(campos=campos), self.assertRaises(RespostaInvalidaMercadoLivre):
                self.cliente.get.return_value = anuncio(**campos)
                consultar_anuncio(ANUNCIO_ID, TOKEN, cliente_http=self.cliente)

    def test_rejeita_id_ou_token_inseguros_antes_da_consulta(self):
        with self.assertRaises(ValueError):
            consultar_anuncio("MLB101/../../../users/me", TOKEN, cliente_http=self.cliente)
        for token in ("", "token\r\nAuthorization: exemplo", None):
            with self.subTest(token=token), self.assertRaises(ValueError):
                consultar_anuncio(ANUNCIO_ID, token, cliente_http=self.cliente)
        self.cliente.get.assert_not_called()


# Eu cubro os modelos de estoque e preservo a diferença entre zero e ausência.
class TestConsultasEstoque(unittest.TestCase):
    def setUp(self):
        self.cliente = Mock(spec_set=["get"])

    def consultar(self):
        return consultar_estoque(ANUNCIO_ID, VENDEDOR_ID, TOKEN, cliente_http=self.cliente)

    def test_estoque_tradicional_preserva_zero_e_quantidade_ausente(self):
        for campos, quantidade in (({"available_quantity": 0}, 0), ({}, None)):
            with self.subTest(campos=campos):
                self.cliente.reset_mock()
                self.cliente.get.return_value = anuncio(**campos)

                estoque = self.consultar()

                self.assertEqual(estoque.modelo, "tradicional")
                self.assertEqual(estoque.quantidade_disponivel, quantidade)
                self.assertEqual(estoque.user_products, ())
                self.cliente.get.assert_called_once()

    def test_retorna_estoque_de_cada_variacao(self):
        self.cliente.get.return_value = anuncio(
            available_quantity=9,
            variations=[{"id": 1, "available_quantity": 0}, {"id": 2, "available_quantity": 8}, {"id": 3}],
        )

        estoque = self.consultar()

        self.assertEqual(estoque.modelo, "variacoes")
        self.assertEqual(estoque.quantidade_disponivel, 9)
        self.assertEqual(
            [(v.id, v.quantidade_disponivel) for v in estoque.variacoes], [(1, 0), (2, 8), (3, None)]
        )
        self.cliente.get.assert_called_once()

    def test_user_product_preserva_endereco_de_venda_e_full_como_locais(self):
        self.cliente.get.side_effect = [
            anuncio(user_product_id="MLBU11", available_quantity=3),
            resposta({"locations": [
                {"type": "selling_address", "quantity": 3},
                {"type": "meli_facility", "quantity": 2},
            ]}),
        ]

        estoque = self.consultar()

        self.assertEqual(estoque.modelo, "user_product")
        self.assertEqual(estoque.quantidade_disponivel, 3)
        self.assertEqual(estoque.user_product_id, "MLBU11")
        (produto,) = estoque.user_products
        self.assertEqual(
            [(local.tipo, local.quantidade) for local in produto.locais], [("selling_address", 3), ("meli_facility", 2)]
        )
        self.assertEqual(self.cliente.get.call_args.args[0], f"{API}/user-products/MLBU11/stock")

    def test_multiorigem_preserva_depositos_e_consulta_cada_produto_uma_vez(self):
        self.cliente.get.side_effect = [
            anuncio(
                user_product_id="MLBU11",
                variations=[
                    {"id": 1, "user_product_id": "MLBU11"},
                    {"id": 2, "user_product_id": "MLBU12"},
                    {"id": 3},
                ],
            ),
            resposta({
                "user_product_id": "MLBU11",
                "locations": [
                    {"type": "seller_warehouse", "store_id": "123", "network_node_id": "BR01", "quantity": 0},
                    {"type": "seller_warehouse", "store_id": "456", "network_node_id": "BR02", "quantity": 4},
                ],
            }),
            resposta({"locations": []}),
        ]

        estoque = self.consultar()

        self.assertEqual(estoque.modelo, "multiorigem")
        self.assertEqual(
            [(v.id, v.user_product_id) for v in estoque.variacoes], [(1, "MLBU11"), (2, "MLBU12"), (3, None)]
        )
        produto, produto_sem_locais = estoque.user_products
        self.assertEqual(
            [(local.store_id, local.network_node_id, local.quantidade) for local in produto.locais],
            [("123", "BR01", 0), ("456", "BR02", 4)],
        )
        self.assertEqual(produto_sem_locais.locais, ())
        self.assertEqual(
            [c.args[0] for c in self.cliente.get.call_args_list],
            [
                f"{API}/items/{ANUNCIO_ID}",
                f"{API}/user-products/MLBU11/stock",
                f"{API}/user-products/MLBU12/stock",
            ],
        )

    def test_rejeita_estoque_para_anuncio_de_outro_vendedor(self):
        self.cliente.get.return_value = anuncio(seller_id=456, user_product_id="MLBU11")

        with self.assertRaisesRegex(ValueError, "não pertence"):
            self.consultar()
        self.cliente.get.assert_called_once()

    def test_propaga_recurso_de_estoque_indisponivel_sem_simular_saldo(self):
        self.cliente.get.side_effect = [
            anuncio(user_product_id="MLBU11", available_quantity=3), resposta(codigo=404)
        ]

        with self.assertRaises(ErroConsultaMercadoLivre) as erro:
            self.consultar()
        self.assertEqual(erro.exception.codigo_http, 404)

    def test_rejeita_estoque_com_localizacoes_invalidas(self):
        for dados in (
            {},
            {"user_product_id": "MLBU12", "locations": []},
            {"locations": [{"type": "seller_warehouse", "quantity": False}]},
            {"locations": [{"type": "seller_warehouse", "quantity": -1}]},
            {"locations": [{"type": "seller_warehouse"}]},
        ):
            with self.subTest(dados=dados), self.assertRaises(RespostaInvalidaMercadoLivre):
                self.cliente.get.return_value = resposta(dados)
                consultar_estoque_user_product("MLBU11", TOKEN, cliente_http=self.cliente)


# Eu verifico limites HTTP, novas tentativas e proteção das credenciais.
class TestTransporteMercadoLivre(unittest.TestCase):
    def setUp(self):
        self.cliente = Mock(spec_set=["get"])

    def consultar(self):
        return consultar_vendedor(TOKEN, cliente_http=self.cliente)

    def test_trata_erros_http_e_redirecionamento_sem_ler_o_corpo(self):
        for codigo in (302, 400, 401, 403, 404, 429, 500, 503):
            with self.subTest(codigo=codigo):
                self.cliente.reset_mock()
                retorno = resposta(codigo=codigo)
                self.cliente.get.return_value = retorno

                with self.assertRaises(ErroConsultaMercadoLivre) as erro:
                    self.consultar()

                self.assertEqual(erro.exception.codigo_http, codigo)
                self.cliente.get.assert_called_once()
                retorno.json.assert_not_called()

    @patch("src.ingestao._cliente_mercado_livre.sleep")
    def test_tenta_novamente_uma_vez_quando_retry_after_e_curto(self, esperar):
        limite = resposta(codigo=429, cabecalhos={"Retry-After": "2"})
        self.cliente.get.side_effect = [limite, resposta({"id": VENDEDOR_ID})]

        self.assertEqual(self.consultar(), VENDEDOR_ID)
        esperar.assert_called_once_with(2)
        self.assertEqual(self.cliente.get.call_count, 2)
        limite.json.assert_not_called()

    @patch("src.ingestao._cliente_mercado_livre.sleep")
    def test_encerra_no_segundo_429_mesmo_com_retry_after(self, esperar):
        self.cliente.get.return_value = resposta(codigo=429, cabecalhos={"Retry-After": "1"})

        with self.assertRaises(ErroConsultaMercadoLivre) as erro:
            self.consultar()

        self.assertEqual(erro.exception.codigo_http, 429)
        esperar.assert_called_once_with(1)
        self.assertEqual(self.cliente.get.call_count, 2)

    @patch("src.ingestao._cliente_mercado_livre.datetime")
    @patch("src.ingestao._cliente_mercado_livre.sleep")
    def test_aceita_retry_after_com_data_http(self, esperar, relogio):
        relogio.now.return_value = datetime(2026, 12, 8, 13, 0, tzinfo=timezone.utc)
        self.cliente.get.side_effect = [
            resposta(codigo=429, cabecalhos={"Retry-After": "Tue, 08 Dec 2026 13:00:03 GMT"}),
            resposta({"id": VENDEDOR_ID}),
        ]

        self.assertEqual(self.consultar(), VENDEDOR_ID)
        esperar.assert_called_once_with(3)

    @patch("src.ingestao._cliente_mercado_livre.sleep")
    def test_respeita_limite_de_espera_e_trata_retry_after_malformado(self, esperar):
        for valor in ("120", "-1", "", "texto fictício"):
            with self.subTest(valor=valor), self.assertRaises(ErroConsultaMercadoLivre):
                self.cliente.get.return_value = resposta(codigo=429, cabecalhos={"Retry-After": valor})
                self.consultar()
        self.assertEqual(self.cliente.get.call_count, 4)
        esperar.assert_not_called()

    def test_erros_de_rede_e_json_ocultam_conteudo_e_credenciais(self):
        conteudo_privado = "endereco-ficticio@example.invalid"
        detalhe_erro = f"Bearer {TOKEN} {conteudo_privado}"
        casos = ((Timeout, "Tempo limite"), (ConnectionError, "Falha de comunicação"), (ValueError, "JSON inválido"))
        for falha, mensagem in casos:
            with self.subTest(falha=falha):
                self.cliente.get.side_effect = None
                self.cliente.get.return_value = resposta()
                if falha is ValueError:
                    self.cliente.get.return_value.json.side_effect = falha(detalhe_erro)
                else:
                    self.cliente.get.side_effect = falha(detalhe_erro)

                with (
                    patch("sys.stdout", new_callable=io.StringIO) as stdout,
                    patch("sys.stderr", new_callable=io.StringIO) as stderr,
                    self.assertRaisesRegex(ErroConsultaMercadoLivre, mensagem) as erro,
                ):
                    self.consultar()

                saida = "".join(traceback.format_exception(erro.exception))
                self.assertNotIn(TOKEN, saida)
                self.assertNotIn(conteudo_privado, saida)
                self.assertIsNone(erro.exception.__context__)
                self.assertEqual(stdout.getvalue() + stderr.getvalue(), "")

    def test_rejeita_json_que_nao_e_objeto(self):
        self.cliente.get.return_value = resposta([])

        with self.assertRaises(RespostaInvalidaMercadoLivre):
            self.consultar()
