"""Eu simulo a amostragem de estoque e confiro que o relatório preserva a privacidade."""

import contextlib
from datetime import datetime, timedelta
import io
import json
import os
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from src.ingestao import executar_validacao_anuncios as anuncios
from src.ingestao import executar_validacao_estoque as estoque
from src.ingestao.validar_permissoes_mercado_livre import RecursoValidacao
from test_executar_validacao_anuncios import AGORA, AMBIENTE, TOKEN_FICTICIO, VENDEDOR_FICTICIO


ANUNCIO_FICTICIO = "MLB123456789"
USER_PRODUCT_FICTICIO = "MLBU987654321"
USER_PRODUCT_VARIACAO = "MLBU987654322"
LOJA_FICTICIA = "loja_ficticia_987"
NO_FICTICIO = "no_ficticio_987"


def resposta(codigo=200, dados=None):
    retorno = Mock(spec_set=["status_code", "headers", "json", "close"])
    retorno.status_code = codigo
    retorno.headers = {"Retry-After": "0"}
    retorno.json.return_value = dados
    return retorno


def lista(com_anuncio=True):
    return resposta(dados={
        "results": [ANUNCIO_FICTICIO] if com_anuncio else [],
        "paging": {"offset": 0, "limit": 1, "total": 8 if com_anuncio else 0},
    })


def detalhe(**campos):
    return resposta(dados={"id": ANUNCIO_FICTICIO, "seller_id": int(VENDEDOR_FICTICIO), "status": "active", **campos})


class TestExecutarValidacaoEstoque(unittest.TestCase):
    def setUp(self):
        referencia_branch = "refs/heads/etapa-5-validacao-estoque"
        ambiente = patch.dict(os.environ, {
            **AMBIENTE,
            "GITHUB_REF": referencia_branch,
            "GITHUB_WORKFLOW_REF": AMBIENTE["GITHUB_WORKFLOW_REF"].replace(AMBIENTE["GITHUB_REF"], referencia_branch),
            "AUTORIZACAO_SONDA_ESTOQUE": "AUTORIZO_SONDA_ESTOQUE_ETAPA_5",
        }, clear=True)
        ambiente.start()
        self.addCleanup(ambiente.stop)

        instante_emissao = (AGORA - timedelta(minutes=40)).isoformat()
        credencial = patch.object(anuncios, "_ler_credencial_confirmada", return_value=(TOKEN_FICTICIO, instante_emissao, 3600))
        self.ler_credencial = credencial.start()
        self.addCleanup(credencial.stop)
        opener = patch.object(anuncios, "install_opener")
        self.instalar_opener = opener.start()
        self.addCleanup(opener.stop)

        self.adaptador = Mock(spec_set=["send", "close"])
        fabrica = patch("src.ingestao.validar_permissoes_mercado_livre.HTTPAdapter", return_value=self.adaptador)
        self.fabrica = fabrica.start()
        self.addCleanup(fabrica.stop)

    def conferir_rotas(self, caminhos):
        requisicoes = [chamada.args[0] for chamada in self.adaptador.send.call_args_list]
        self.assertEqual([urlsplit(r.url).path for r in requisicoes], caminhos)
        self.assertEqual(self.fabrica.call_count, len(caminhos))
        for chamada, requisicao in zip(self.adaptador.send.call_args_list, requisicoes):
            self.assertEqual(requisicao.method, "GET")
            self.assertEqual(urlsplit(requisicao.url).netloc, "api.mercadolibre.com")
            self.assertEqual(requisicao.headers["Authorization"], f"Bearer {TOKEN_FICTICIO}")
            self.assertEqual(chamada.kwargs, {"timeout": (5, 30), "verify": True, "stream": True})
        self.assertTrue(all(chamada.kwargs == {"max_retries": 0} for chamada in self.fabrica.call_args_list))
        if requisicoes:
            self.assertEqual(parse_qs(urlsplit(requisicoes[0].url).query), {"limit": ["1"], "offset": ["0"]})

    def test_bloqueia_acionamento_sem_confirmacao_propria_da_etapa(self):
        casos = {
            "AUTORIZACAO_SONDA_ESTOQUE": "AUTORIZO_SONDA_ANUNCIOS_ETAPA_4",
            "GITHUB_REF": "refs/heads/etapa-4-validacao-anuncios",
            "GITHUB_WORKFLOW_REF": AMBIENTE["GITHUB_WORKFLOW_REF"],
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_RUN_ATTEMPT": "2",
        }
        for nome, valor in casos.items():
            with self.subTest(nome=nome), patch.dict(os.environ, {nome: valor}):
                self.assertEqual(estoque._executar(AGORA).situacao, "aguardando_autorizacao")
        self.instalar_opener.assert_not_called()
        self.ler_credencial.assert_not_called()
        self.fabrica.assert_not_called()

    def test_bloqueia_depuracao_antes_de_ler_credenciais(self):
        with patch.dict(os.environ, {"RUNNER_DEBUG": "1"}):
            resultado = estoque._executar(AGORA)

        self.assertEqual(resultado.situacao, "depuracao_http_ativa")
        self.ler_credencial.assert_not_called()
        self.adaptador.send.assert_not_called()

    def test_token_expirado_ou_proximo_do_vencimento_bloqueia_a_listagem(self):
        emitido = (AGORA - timedelta(hours=1)).isoformat()
        for validade, situacao in ((3600, "token_expirado"), (4200, "token_proximo_do_vencimento")):
            with self.subTest(validade=validade):
                self.ler_credencial.return_value = (TOKEN_FICTICIO, emitido, validade)
                self.assertEqual(estoque._executar(AGORA).situacao, situacao)
        self.fabrica.assert_not_called()

    def test_lista_vazia_termina_com_uma_sonda_e_estoque_indisponivel(self):
        self.adaptador.send.return_value = lista(com_anuncio=False)

        resultado = estoque._executar(AGORA)

        self.assertEqual(resultado.situacao, "sem_anuncio")
        self.assertIsNone(resultado.anuncio)
        self.assertEqual(resultado.user_product, "indisponivel")
        self.assertEqual(resultado.disponibilidade_localizacoes, ("indisponivel",))
        self.conferir_rotas([f"/users/{VENDEDOR_FICTICIO}/items/search"])

    def test_recusa_na_listagem_interrompe_sem_segunda_sonda(self):
        retorno = resposta(401)
        self.adaptador.send.return_value = retorno

        resultado = estoque._executar(AGORA)

        self.assertEqual(resultado.situacao, "validacao_interrompida")
        self.assertEqual(resultado.sondas[0].situacao, "autenticacao_recusada")
        self.adaptador.send.assert_called_once()
        retorno.json.assert_not_called()

    def test_tradicional_distingue_zero_e_ausencia_sem_falha_de_permissao(self):
        for campos, disponibilidade in (({"available_quantity": 0}, "zero"), ({}, "ausente")):
            with self.subTest(disponibilidade=disponibilidade):
                self.fabrica.reset_mock()
                self.adaptador.send.reset_mock()
                self.adaptador.send.side_effect = [lista(), detalhe(**campos)]

                resultado = estoque._executar(AGORA)

                self.assertEqual(resultado.situacao, "validacao_concluida")
                self.assertEqual(resultado.anuncio.modelo_estoque, "tradicional")
                self.assertEqual(resultado.anuncio.disponibilidade, disponibilidade)
                self.assertEqual(resultado.user_product, "ausente")
                self.assertEqual(resultado.disponibilidade_localizacoes, ("ausente",))
                self.conferir_rotas([f"/users/{VENDEDOR_FICTICIO}/items/search", f"/items/{ANUNCIO_FICTICIO}"])

    def test_variacoes_sem_user_product_preservam_os_estados_distintos(self):
        self.adaptador.send.side_effect = [lista(), detalhe(variations=[
            {"id": 7001, "available_quantity": 0},
            {"id": 7002, "available_quantity": 2},
            {"id": 7003},
        ])]

        resultado = estoque._executar(AGORA)

        self.assertEqual(resultado.situacao, "validacao_concluida")
        self.assertEqual(resultado.anuncio.modelo_estoque, "variacoes")
        self.assertEqual(resultado.anuncio.variacoes, 3)
        self.assertEqual(resultado.anuncio.disponibilidade_variacoes, ("ausente", "positiva", "zero"))
        self.assertEqual(resultado.user_product, "ausente")
        self.assertEqual(self.adaptador.send.call_count, 2)

    def test_detalhe_incompativel_ou_de_outro_vendedor_bloqueia_o_estoque(self):
        for campos in ({"seller_id": 357}, {"user_product_id": "MLB321"}):
            with self.subTest(campos=campos):
                self.adaptador.send.reset_mock()
                self.adaptador.send.side_effect = [lista(), detalhe(**campos)]

                resultado = estoque._executar(AGORA)

                self.assertEqual(resultado.situacao, "validacao_interrompida")
                self.assertIsNone(resultado.anuncio)
                self.assertEqual(resultado.sondas[-1].situacao, "resposta_incompativel")
                self.assertEqual(self.adaptador.send.call_count, 2)

    def test_prioriza_user_product_do_anuncio_e_mantem_modelos_separados(self):
        self.adaptador.send.side_effect = [
            lista(),
            detalhe(available_quantity=0, user_product_id=USER_PRODUCT_FICTICIO, variations=[
                {"id": 7001, "user_product_id": USER_PRODUCT_VARIACAO, "available_quantity": 8},
            ]),
            resposta(dados={"locations": [
                {"type": "seller_warehouse", "quantity": 0},
                {"type": "meli_facility", "quantity": 14},
            ]}),
        ]

        resultado = estoque._executar(AGORA)

        self.assertEqual(resultado.situacao, "validacao_concluida")
        self.assertEqual(resultado.anuncio.modelo_estoque, "user_product")
        self.assertEqual(resultado.anuncio.disponibilidade, "zero")
        self.assertEqual(resultado.anuncio.disponibilidade_variacoes, ("positiva",))
        self.assertEqual(resultado.disponibilidade_localizacoes, ("positiva", "zero"))
        self.assertEqual(resultado.user_product, "validado")
        self.ler_credencial.assert_called_once()
        self.conferir_rotas([
            f"/users/{VENDEDOR_FICTICIO}/items/search", f"/items/{ANUNCIO_FICTICIO}",
            f"/user-products/{USER_PRODUCT_FICTICIO}/stock",
        ])

    def test_consulta_apenas_o_primeiro_user_product_das_variacoes_e_aceita_locais_vazios(self):
        self.adaptador.send.side_effect = [
            lista(),
            detalhe(variations=[
                {"id": 7001}, {"id": 7002, "user_product_id": USER_PRODUCT_VARIACAO},
                {"id": 7003, "user_product_id": USER_PRODUCT_FICTICIO},
            ]),
            resposta(dados={"locations": []}),
        ]

        resultado = estoque._executar(AGORA)

        self.assertEqual(resultado.user_product, "validado")
        self.assertEqual(resultado.disponibilidade_localizacoes, ("ausente",))
        self.conferir_rotas([
            f"/users/{VENDEDOR_FICTICIO}/items/search", f"/items/{ANUNCIO_FICTICIO}",
            f"/user-products/{USER_PRODUCT_VARIACAO}/stock",
        ])

    def test_estoque_404_403_429_permanece_indisponivel_sem_retentativa(self):
        for codigo, situacao in ((404, "recurso_indisponivel"), (403, "acesso_negado"), (429, "limite_atingido")):
            with self.subTest(codigo=codigo):
                retorno = resposta(codigo)
                self.adaptador.send.reset_mock()
                self.adaptador.send.side_effect = [lista(), detalhe(user_product_id=USER_PRODUCT_FICTICIO), retorno]

                resultado = estoque._executar(AGORA)

                self.assertEqual(resultado.situacao, "validacao_parcial")
                self.assertEqual(resultado.user_product, "indisponivel")
                self.assertEqual(resultado.disponibilidade_localizacoes, ("indisponivel",))
                self.assertEqual(resultado.sondas[-1].situacao, situacao)
                self.assertEqual(self.adaptador.send.call_count, 3)
                retorno.json.assert_not_called()

    def test_validade_verificada_novamente_antes_do_estoque(self):
        credencial = anuncios._CredencialSonda(int(VENDEDOR_FICTICIO), TOKEN_FICTICIO, AGORA + timedelta(minutes=11))
        self.adaptador.send.side_effect = [lista(), detalhe(user_product_id=USER_PRODUCT_FICTICIO)]
        with (
            patch.object(estoque, "_preparar_validacao", return_value=(None, credencial)),
            patch.object(estoque, "datetime", wraps=datetime) as relogio,
        ):
            relogio.now.side_effect = [AGORA, AGORA, AGORA + timedelta(minutes=1)]
            resultado = estoque._executar()

        self.assertEqual(resultado.situacao, "validacao_parcial")
        self.assertEqual(resultado.sondas[-1].recurso, RecursoValidacao.ESTOQUE)
        self.assertEqual(resultado.sondas[-1].situacao, "token_proximo_do_vencimento")
        self.assertIsNone(resultado.sondas[-1].codigo_http)
        self.assertEqual(self.adaptador.send.call_count, 2)

    def test_relatorio_sanitiza_identificadores_texto_livre_e_quantidades_brutas(self):
        self.adaptador.send.side_effect = [
            lista(),
            detalhe(status="status_ficticio_privado", title="titulo_ficticio_privado", user_product_id=USER_PRODUCT_FICTICIO),
            resposta(dados={"locations": [{
                "type": "seller_warehouse", "quantity": 76543, "store_id": LOJA_FICTICIA, "network_node_id": NO_FICTICIO,
            }]}),
        ]
        saida = io.StringIO()
        erros = io.StringIO()
        executar = estoque._executar
        with (
            patch.object(estoque, "_executar", side_effect=lambda: executar(AGORA)),
            contextlib.redirect_stdout(saida),
            contextlib.redirect_stderr(erros),
        ):
            self.assertEqual(estoque.main(), 0)

        relatorio = json.loads(saida.getvalue())
        self.assertEqual(erros.getvalue(), "")
        self.assertEqual(relatorio["anuncio"]["situacao"], "desconhecida")
        self.assertEqual(relatorio["disponibilidade_localizacoes"], ["positiva"])
        self.assertTrue(all(set(sonda) == {
            "recurso", "situacao", "codigo_http", "resposta_compativel",
        } for sonda in relatorio["sondas"]))
        for dado in (
            TOKEN_FICTICIO, ANUNCIO_FICTICIO, USER_PRODUCT_FICTICIO, LOJA_FICTICIA, NO_FICTICIO,
            "status_ficticio_privado", "titulo_ficticio_privado", "76543", "Authorization",
        ):
            self.assertNotIn(dado, saida.getvalue())

    def test_erro_inesperado_tem_saida_sanitizada(self):
        saida = io.StringIO()
        erros = io.StringIO()
        with (
            patch.object(estoque, "_executar", side_effect=RuntimeError(f"{TOKEN_FICTICIO} {USER_PRODUCT_FICTICIO}")),
            contextlib.redirect_stdout(saida),
            contextlib.redirect_stderr(erros),
        ):
            self.assertEqual(estoque.main(), 1)

        self.assertEqual(erros.getvalue(), "")
        self.assertEqual(json.loads(saida.getvalue())["situacao"], "falha_validacao")
        self.assertNotIn(TOKEN_FICTICIO, saida.getvalue())
        self.assertNotIn(USER_PRODUCT_FICTICIO, saida.getvalue())
