"""Eu preparo sondas independentes de leitura para os recursos do Mercado Livre."""

from contextlib import closing
from dataclasses import dataclass, field
from enum import StrEnum
import http.client
import logging
from urllib.parse import urlsplit

from requests import Request
from requests.adapters import HTTPAdapter
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import HTTPError

from src.ingestao._cliente_mercado_livre import (
    URL_API,
    ErroConsultaMercadoLivre,
    RespostaInvalidaMercadoLivre,
)
from src.ingestao.consultar_anuncios import consultar_anuncio, listar_anuncios
from src.ingestao.consultar_envios import consultar_envio, listar_envios_pedido
from src.ingestao.consultar_estoque import consultar_estoque_user_product
from src.ingestao.consultar_pedidos import consultar_pedido, listar_pedidos
from src.ingestao.consultar_visitas import consultar_visitas


class RecursoValidacao(StrEnum):
    ANUNCIOS = "anuncios"
    ANUNCIO = "anuncio"
    ESTOQUE = "estoque"
    PEDIDOS = "pedidos"
    PEDIDO = "pedido"
    ENVIOS_PEDIDO = "envios_pedido"
    ENVIO = "envio"
    VISITAS = "visitas"


_ROTAS = {
    RecursoValidacao.ANUNCIOS: "/users/{id}/items/search",
    RecursoValidacao.ANUNCIO: "/items/{id}",
    RecursoValidacao.ESTOQUE: "/user-products/{id}/stock",
    RecursoValidacao.PEDIDOS: "/orders/search",
    RecursoValidacao.PEDIDO: "/orders/{id}",
    RecursoValidacao.ENVIOS_PEDIDO: "/orders/{id}/shipments",
    RecursoValidacao.ENVIO: "/shipments/{id}",
    RecursoValidacao.VISITAS: "/items/{id}/visits/time_window",
}
_SITUACOES_HTTP = {
    200: "resposta_validada",
    204: "sem_conteudo",
    401: "autenticacao_recusada",
    403: "acesso_negado",
    404: "recurso_indisponivel",
    429: "limite_atingido",
}


@dataclass(frozen=True)
class ResultadoValidacao:
    recurso: RecursoValidacao
    situacao: str
    codigo_http: int | None = None
    resposta_compativel: bool | None = None


@dataclass(frozen=True)
class _RetornoSonda:
    resultado: ResultadoValidacao
    dados: object | None = field(default=None, repr=False)


class _ForaDoEscopo(RuntimeError):
    """Eu bloqueio requisições que excedem a rota ou o limite da sonda."""


class _DepuracaoHTTPAtiva(RuntimeError):
    """Eu interrompo a sonda quando a depuração é ativada depois da verificação inicial."""


def _depuracao_http_ativa():
    conexoes = (
        http.client.HTTPConnection,
        http.client.HTTPSConnection,
        HTTPConnectionPool.ConnectionCls,
        HTTPSConnectionPool.ConnectionCls,
    )
    if any(conexao.debuglevel > 0 for conexao in conexoes):
        return True

    # Eu confiro os níveis efetivos por nome para incluir descendentes cujos loggers intermediários ainda não existem.
    loggers = logging.getLogger("urllib3").manager.loggerDict.copy()
    return any(
        logger.isEnabledFor(logging.DEBUG)
        for nome, logger in loggers.items()
        if isinstance(logger, logging.Logger) and (nome == "urllib3" or nome.startswith("urllib3."))
    )


class _ClienteSonda:
    def __init__(self, adaptador, url_permitida):
        self._adaptador = adaptador
        self._url_permitida = url_permitida
        self._enviou = False
        self._resposta = None
        self.codigo_http = None

    def get(self, url, *, headers, params, timeout, allow_redirects):
        if self._enviou or url != self._url_permitida or allow_redirects is not False:
            raise _ForaDoEscopo()

        # Eu confirmo a rota após a normalização feita pelo cliente HTTP.
        requisicao = Request("GET", url, headers=headers, params=params).prepare()
        destino = urlsplit(requisicao.url)
        if destino.fragment or destino._replace(query="").geturl() != self._url_permitida:
            raise _ForaDoEscopo()

        # Eu repito a verificação imediatamente antes do envio para detectar mudanças durante a preparação.
        if _depuracao_http_ativa():
            raise _DepuracaoHTTPAtiva()

        # Eu uso o adaptador direto para impedir redirecionamentos, autenticação implícita e cookies de sessão.
        self._enviou = True
        resposta = self._adaptador.send(requisicao, timeout=timeout, verify=True, stream=True)
        self._resposta = resposta
        codigo = resposta.status_code
        if type(codigo) is int and 100 <= codigo <= 599:
            self.codigo_http = codigo

        # Eu encerro a sonda no primeiro 429, mesmo quando o transporte compartilhado permitiria tentar novamente.
        if self.codigo_http == 429:
            raise ErroConsultaMercadoLivre("Limite de requisições atingido na sonda.", codigo_http=429)
        return resposta

    def close(self):
        if self._resposta is not None:
            self._resposta.close()
            self._resposta = None


def _sondar(recurso, identificador, token_acesso, sonda, *, vendedor_id, periodo):
    match recurso:
        case RecursoValidacao.ANUNCIOS:
            return listar_anuncios(identificador, token_acesso, cliente_http=sonda, limite=1, max_paginas=1)
        case RecursoValidacao.ANUNCIO:
            if type(vendedor_id) is not int or vendedor_id <= 0:
                raise ValueError("Informe o vendedor proprietário do anúncio.")
            anuncio = consultar_anuncio(identificador, token_acesso, cliente_http=sonda)
            if anuncio.vendedor_id != vendedor_id:
                raise RespostaInvalidaMercadoLivre("O anúncio retornado pertence a outro vendedor.")
            return anuncio
        case RecursoValidacao.ESTOQUE:
            return consultar_estoque_user_product(identificador, token_acesso, cliente_http=sonda)
        case RecursoValidacao.PEDIDOS:
            return listar_pedidos(identificador, periodo, token_acesso, cliente_http=sonda, limite=1, max_paginas=1)
        case RecursoValidacao.PEDIDO:
            return consultar_pedido(identificador, vendedor_id, token_acesso, cliente_http=sonda)
        case RecursoValidacao.ENVIOS_PEDIDO:
            return listar_envios_pedido(identificador, token_acesso, cliente_http=sonda)
        case RecursoValidacao.ENVIO:
            return consultar_envio(identificador, token_acesso, cliente_http=sonda)
        case RecursoValidacao.VISITAS:
            return consultar_visitas(identificador, periodo, token_acesso, cliente_http=sonda)


def _resultado_http(recurso, codigo, *, resposta_validada):
    situacao = _SITUACOES_HTTP.get(codigo, "falha_transporte" if codigo is None else "http_inesperado")
    if codigo == 200 and not resposta_validada:
        situacao = "resposta_incompativel"
    compatibilidade = resposta_validada if codigo in (200, 204) else None
    # Eu guardo o status observado no transporte para preservar o 404 de visitas e o 204 de vínculos.
    return ResultadoValidacao(recurso, situacao, codigo, compatibilidade)


def _executar_sonda(
    recurso,
    identificador=None,
    *,
    token_acesso=None,
    autorizacao_explicita=False,
    vendedor_id=None,
    periodo=None,
) -> _RetornoSonda:
    """Eu mantenho os dados normalizados em memória para encadear sondas autorizadas."""
    try:
        recurso = RecursoValidacao(recurso)
    except (TypeError, ValueError):
        raise ValueError("Recurso de validação desconhecido.") from None

    if autorizacao_explicita is not True:
        return _RetornoSonda(ResultadoValidacao(recurso, "aguardando_autorizacao"))

    if _depuracao_http_ativa():
        return _RetornoSonda(ResultadoValidacao(recurso, "depuracao_http_ativa"))

    if type(identificador) not in (int, str) or not isinstance(token_acesso, str) or not token_acesso:
        return _RetornoSonda(ResultadoValidacao(recurso, "entrada_invalida"))

    url_permitida = URL_API + _ROTAS[recurso].format(id=identificador)
    sonda = None
    try:
        with closing(HTTPAdapter(max_retries=0)) as adaptador:
            with closing(_ClienteSonda(adaptador, url_permitida)) as sonda:
                dados = _sondar(recurso, identificador, token_acesso, sonda, vendedor_id=vendedor_id, periodo=periodo)
    except _DepuracaoHTTPAtiva:
        return _RetornoSonda(ResultadoValidacao(recurso, "depuracao_http_ativa"))
    except _ForaDoEscopo:
        return _RetornoSonda(ResultadoValidacao(recurso, "fora_do_escopo", sonda.codigo_http))
    except RespostaInvalidaMercadoLivre:
        return _RetornoSonda(ResultadoValidacao(recurso, "resposta_incompativel", sonda.codigo_http, False))
    except ErroConsultaMercadoLivre:
        return _RetornoSonda(_resultado_http(recurso, sonda.codigo_http, resposta_validada=False))
    except (OSError, HTTPError):
        # Eu devolvo apenas o código observado se a abertura, a leitura ou o fechamento do transporte falhar.
        codigo_http = sonda.codigo_http if sonda is not None else None
        return _RetornoSonda(ResultadoValidacao(recurso, "falha_transporte", codigo_http))
    except ValueError:
        codigo_http = sonda.codigo_http if sonda is not None else None
        return _RetornoSonda(ResultadoValidacao(recurso, "entrada_invalida", codigo_http))

    if sonda.codigo_http is None:
        return _RetornoSonda(ResultadoValidacao(recurso, "consulta_indisponivel"))
    resultado = _resultado_http(recurso, sonda.codigo_http, resposta_validada=True)
    return _RetornoSonda(resultado, dados if sonda.codigo_http == 200 else None)


def validar_permissao(
    recurso,
    identificador=None,
    *,
    token_acesso=None,
    autorizacao_explicita=False,
    vendedor_id=None,
    periodo=None,
) -> ResultadoValidacao:
    """Eu devolvo somente os metadados de uma sonda explicitamente autorizada."""
    return _executar_sonda(
        recurso,
        identificador,
        token_acesso=token_acesso,
        autorizacao_explicita=autorizacao_explicita,
        vendedor_id=vendedor_id,
        periodo=periodo,
    ).resultado
