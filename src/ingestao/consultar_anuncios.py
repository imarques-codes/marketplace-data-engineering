"""Eu consulto anúncios do vendedor no Mercado Livre Brasil."""

import re
from dataclasses import dataclass, field

from src.ingestao._cliente_mercado_livre import RespostaInvalidaMercadoLivre, obter_json


LIMITE_BUSCA = 50
JANELA_BUSCA = 1000
PADRAO_ANUNCIO = re.compile(r"MLB[0-9]+")
PADRAO_USER_PRODUCT = re.compile(r"MLBU[0-9]+")


@dataclass(frozen=True)
class PaginaAnuncios:
    """Eu retorno os IDs encontrados e informo se a busca foi completa."""

    ids: tuple[str, ...]
    total: int
    completa: bool
    proximo_offset: int | None


@dataclass(frozen=True)
class VariacaoAnuncio:
    id: int
    quantidade_disponivel: int | None
    user_product_id: str | None


@dataclass(frozen=True)
class Anuncio:
    id: str
    vendedor_id: int = field(repr=False)
    titulo: str | None = field(repr=False)
    status: str | None
    quantidade_disponivel: int | None
    user_product_id: str | None
    variacoes: tuple[VariacaoAnuncio, ...]


def _id_compativel(valor, padrao):
    return isinstance(valor, str) and padrao.fullmatch(valor) is not None


def _id_positivo(valor):
    return type(valor) is int and valor > 0


def _quantidade_disponivel(dados):
    # Eu diferencio saldo zero de quantidade não informada.
    quantidade = dados.get("available_quantity")
    if quantidade is not None and (type(quantidade) is not int or quantidade < 0):
        raise RespostaInvalidaMercadoLivre("Quantidade disponível inválida no anúncio.")
    return quantidade


def _user_product_id(dados):
    identificador = dados.get("user_product_id")
    if identificador is not None and not _id_compativel(identificador, PADRAO_USER_PRODUCT):
        raise RespostaInvalidaMercadoLivre("Identificador de User Product inválido no anúncio.")
    return identificador


def consultar_vendedor(token_acesso, *, cliente_http) -> int:
    """Eu retorno apenas o identificador da conta autenticada."""
    dados = obter_json("/users/me", token_acesso, cliente_http=cliente_http)
    vendedor_id = dados.get("id")
    if not _id_positivo(vendedor_id):
        raise RespostaInvalidaMercadoLivre("Identificador de vendedor inválido na resposta.")
    return vendedor_id


def listar_anuncios(
    vendedor_id, token_acesso, *, cliente_http, limite=50, max_paginas=10, offset=0
) -> PaginaAnuncios:
    """Eu listo IDs até o limite permitido e informo o próximo offset quando possível."""
    # Eu valido os limites antes de iniciar a paginação para evitar consultas excessivas.
    if not _id_positivo(vendedor_id):
        raise ValueError("Identificador de vendedor inválido.")
    if type(limite) is not int or not 1 <= limite <= LIMITE_BUSCA:
        raise ValueError("O limite por página deve estar entre 1 e 50.")
    if not _id_positivo(max_paginas):
        raise ValueError("O número máximo de páginas deve ser positivo.")
    if type(offset) is not int or not 0 <= offset < JANELA_BUSCA:
        raise ValueError("O offset deve estar dentro da janela dos primeiros 1000 anúncios.")

    ids = []
    vistos = set()
    caminho = f"/users/{vendedor_id}/items/search"
    # Eu percorro somente a janela de offset aceita nesta primeira etapa.
    for _ in range(max_paginas):
        limite_pagina = min(limite, JANELA_BUSCA - offset)
        dados = obter_json(
            caminho,
            token_acesso,
            cliente_http=cliente_http,
            parametros={"limit": limite_pagina, "offset": offset},
        )
        resultados = dados.get("results")
        paginacao = dados.get("paging")
        if not isinstance(resultados, list) or not isinstance(paginacao, dict):
            raise RespostaInvalidaMercadoLivre("Estrutura inválida na listagem de anúncios.")

        total = paginacao.get("total")
        offset_retornado = paginacao.get("offset")
        limite_retornado = paginacao.get("limit")
        if (
            type(total) is not int or total < 0
            or type(offset_retornado) is not int or offset_retornado != offset
            or not _id_positivo(limite_retornado) or limite_retornado > limite_pagina
            or len(resultados) > limite_retornado
        ):
            raise RespostaInvalidaMercadoLivre("Paginação inválida na listagem de anúncios.")

        if not resultados and offset >= total:
            return PaginaAnuncios(tuple(ids), total, completa=True, proximo_offset=None)

        proximo_offset = offset + len(resultados)
        if not resultados or proximo_offset > total:
            raise RespostaInvalidaMercadoLivre("A listagem de anúncios retornou uma página inconsistente.")

        # Eu rejeito IDs malformados ou repetidos para evitar dados inconsistentes.
        for identificador in resultados:
            if not _id_compativel(identificador, PADRAO_ANUNCIO) or identificador in vistos:
                raise RespostaInvalidaMercadoLivre("A listagem contém um ID inválido ou repetido.")
            vistos.add(identificador)
        ids.extend(resultados)

        offset = proximo_offset
        if offset == total:
            return PaginaAnuncios(tuple(ids), total, completa=True, proximo_offset=None)
        if offset == JANELA_BUSCA:
            return PaginaAnuncios(tuple(ids), total, completa=False, proximo_offset=None)

    return PaginaAnuncios(tuple(ids), total, completa=False, proximo_offset=offset)


def consultar_anuncio(anuncio_id, token_acesso, *, cliente_http) -> Anuncio:
    """Eu retorno somente os campos do anúncio necessários nesta etapa."""
    if not _id_compativel(anuncio_id, PADRAO_ANUNCIO):
        raise ValueError("Identificador de anúncio inválido para o site MLB.")

    dados = obter_json(f"/items/{anuncio_id}", token_acesso, cliente_http=cliente_http)
    vendedor_id = dados.get("seller_id")
    if dados.get("id") != anuncio_id or not _id_positivo(vendedor_id):
        raise RespostaInvalidaMercadoLivre("Identificação inválida no detalhe do anúncio.")

    titulo = dados.get("title")
    status = dados.get("status")
    if any(valor is not None and not isinstance(valor, str) for valor in (titulo, status)):
        raise RespostaInvalidaMercadoLivre("Campos de texto inválidos no detalhe do anúncio.")

    # Eu valido cada variação antes de construir a representação reduzida do anúncio.
    dados_variacoes = dados.get("variations", [])
    if not isinstance(dados_variacoes, list):
        raise RespostaInvalidaMercadoLivre("Estrutura de variações inválida no anúncio.")

    variacoes = {}
    for dados_variacao in dados_variacoes:
        if not isinstance(dados_variacao, dict):
            raise RespostaInvalidaMercadoLivre("Estrutura de variação inválida no anúncio.")
        variacao_id = dados_variacao.get("id")
        if not _id_positivo(variacao_id) or variacao_id in variacoes:
            raise RespostaInvalidaMercadoLivre("Identificador de variação inválido ou repetido.")
        variacoes[variacao_id] = VariacaoAnuncio(
            variacao_id, _quantidade_disponivel(dados_variacao), _user_product_id(dados_variacao)
        )

    return Anuncio(
        id=anuncio_id,
        vendedor_id=vendedor_id,
        titulo=titulo,
        status=status,
        quantidade_disponivel=_quantidade_disponivel(dados),
        user_product_id=_user_product_id(dados),
        variacoes=tuple(variacoes.values()),
    )
