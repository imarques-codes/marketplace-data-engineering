"""Eu consulto pedidos e retenho somente os campos necessários às métricas."""

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Literal

from src.ingestao._cliente_mercado_livre import RespostaInvalidaMercadoLivre, obter_json
from src.ingestao._periodo_mercado_livre import PeriodoConsulta, ler_data_api
from src.ingestao.consultar_anuncios import PADRAO_ANUNCIO


LIMITE_PAGINA_PEDIDOS = 50
STATUS_PEDIDOS = (
    "confirmed",
    "payment_required",
    "payment_in_process",
    "partially_paid",
    "paid",
    "partially_refunded",
    "pending_cancel",
    "cancelled",
    "invalid",
)


@dataclass(frozen=True)
class ItemPedido:
    anuncio_id: str
    variacao_id: int | None
    quantidade: int
    valor_unitario: Decimal
    valor_bruto_sem_descontos: Decimal | None


@dataclass(frozen=True)
class Pedido:
    id: int
    vendedor_id: int
    criado_em: datetime
    status: str
    moeda: str
    valor_total: Decimal
    itens: tuple[ItemPedido, ...]


@dataclass(frozen=True)
class ConsultaPedidos:
    """Eu informo a cobertura histórica da janela e o total da parte efetivamente consultada."""

    vendedor_id: int
    periodo: PeriodoConsulta
    pedidos: tuple[Pedido, ...]
    total_informado: int | None
    completa: bool
    cobertura_historica: Literal["integral", "parcial", "indisponivel"] = "integral"


def _inteiro_positivo(valor):
    return type(valor) is int and valor > 0


def _valor_monetario(valor):
    if type(valor) in (int, float, Decimal):
        try:
            quantia = Decimal(str(valor))
        except InvalidOperation:
            pass
        else:
            if quantia.is_finite() and quantia >= 0:
                return quantia
    raise RespostaInvalidaMercadoLivre("Valor monetário inválido no pedido.")


def _ler_item(dados, moeda):
    if not isinstance(dados, dict) or not isinstance(dados.get("item"), dict):
        raise RespostaInvalidaMercadoLivre("Estrutura de item inválida no pedido.")

    anuncio_id = dados["item"].get("id")
    variacao_id = dados["item"].get("variation_id")
    quantidade = dados.get("quantity")
    if (
        not isinstance(anuncio_id, str) or not PADRAO_ANUNCIO.fullmatch(anuncio_id)
        or (variacao_id is not None and not _inteiro_positivo(variacao_id))
        or not _inteiro_positivo(quantidade)
        or dados.get("currency_id") != moeda
    ):
        raise RespostaInvalidaMercadoLivre("Identificação, quantidade ou moeda inválida no item do pedido.")

    valor_bruto = dados.get("gross_price")
    return ItemPedido(
        anuncio_id,
        variacao_id,
        quantidade,
        _valor_monetario(dados.get("unit_price")),
        _valor_monetario(valor_bruto) if valor_bruto is not None else None,
    )


def _ler_pedido(dados, vendedor_id):
    if not isinstance(dados, dict):
        raise RespostaInvalidaMercadoLivre("Estrutura de pedido inválida na resposta.")

    identificador = dados.get("id")
    vendedor = dados.get("seller")
    status = dados.get("status")
    moeda = dados.get("currency_id")
    dados_itens = dados.get("order_items")
    if (
        not _inteiro_positivo(identificador)
        or not isinstance(vendedor, dict) or not _inteiro_positivo(vendedor.get("id"))
        or vendedor["id"] != vendedor_id
        or not isinstance(status, str) or not status.strip()
        or not isinstance(moeda, str) or not re.fullmatch(r"[A-Z]{3}", moeda)
        or not isinstance(dados_itens, list) or (status == "paid" and not dados_itens)
    ):
        raise RespostaInvalidaMercadoLivre("Dados de pedido inválidos para o vendedor consultado.")

    # Eu preservo cada linha porque o contrato de order_items não identifica linhas pelos campos normalizados.
    itens = tuple(_ler_item(item, moeda) for item in dados_itens)
    return Pedido(
        identificador,
        vendedor_id,
        ler_data_api(dados.get("date_created")),
        status,
        moeda,
        _valor_monetario(dados.get("total_amount")),
        itens,
    )


def consultar_pedido(pedido_id, vendedor_id, token_acesso, *, cliente_http) -> Pedido:
    """Eu leio o detalhe de um pedido e confirmo o vínculo com o vendedor informado."""
    if not _inteiro_positivo(pedido_id) or not _inteiro_positivo(vendedor_id):
        raise ValueError("Identificador de pedido ou vendedor inválido.")

    dados = obter_json(
        f"/orders/{pedido_id}", token_acesso, cliente_http=cliente_http, formato_novo=True
    )
    pedido = _ler_pedido(dados, vendedor_id)
    if pedido.id != pedido_id:
        raise RespostaInvalidaMercadoLivre("O detalhe retornado corresponde a outro pedido.")
    return pedido


def _limite_retencao(referencia):
    if referencia is None:
        referencia = datetime.now(timezone.utc)
    elif not isinstance(referencia, datetime) or referencia.utcoffset() is None:
        raise ValueError("A referência da retenção deve incluir o fuso horário.")

    # Eu recuo doze meses de calendário em UTC e ajusto o dia quando fevereiro tem menos dias.
    referencia = referencia.astimezone(timezone.utc)
    ano = referencia.year - 1
    dia = min(referencia.day, monthrange(ano, referencia.month)[1])
    return referencia.replace(year=ano, day=dia)


def listar_pedidos(
    vendedor_id,
    periodo,
    token_acesso,
    *,
    cliente_http,
    limite=LIMITE_PAGINA_PEDIDOS,
    max_paginas=10,
    referencia=None,
) -> ConsultaPedidos:
    """Eu consulto a parte disponível da janela e sinalizo se o histórico ou a paginação está incompleto."""
    if not _inteiro_positivo(vendedor_id):
        raise ValueError("Identificador de vendedor inválido.")
    if not isinstance(periodo, PeriodoConsulta) or any(
        data.minute or data.second or data.microsecond for data in (periodo.inicio, periodo.fim)
    ):
        raise ValueError("A busca de pedidos exige limites de período em horas inteiras.")
    if not _inteiro_positivo(limite) or limite > LIMITE_PAGINA_PEDIDOS or not _inteiro_positivo(max_paginas):
        raise ValueError("Limites de paginação inválidos para a consulta de pedidos.")

    limite_retencao = _limite_retencao(referencia)
    if periodo.fim <= limite_retencao:
        return ConsultaPedidos(
            vendedor_id, periodo, (), None, completa=False, cobertura_historica="indisponivel"
        )

    # Eu restrinjo a busca à parte retida e mantenho a janela solicitada para avaliar a conversão.
    inicio_consulta = max(periodo.inicio, limite_retencao)
    cobertura_historica = "parcial" if inicio_consulta > periodo.inicio else "integral"

    # Eu peço explicitamente os status documentados para incluir cancelados na busca por vendedor.
    filtros = {
        "seller": vendedor_id,
        "order.status": ",".join(STATUS_PEDIDOS),
        "order.date_created.from": inicio_consulta.isoformat(timespec="milliseconds"),
        "order.date_created.to": periodo.fim.isoformat(timespec="milliseconds"),
        "sort": "date_asc",
        "limit": limite,
    }

    pedidos = {}
    offset = 0
    total_informado = None
    for _ in range(max_paginas):
        dados = obter_json(
            "/orders/search",
            token_acesso,
            cliente_http=cliente_http,
            parametros={**filtros, "offset": offset},
        )
        resultados = dados.get("results")
        paginacao = dados.get("paging")
        if not isinstance(resultados, list) or not isinstance(paginacao, dict):
            raise RespostaInvalidaMercadoLivre("Estrutura inválida na listagem de pedidos.")

        total = paginacao.get("total")
        limite_retornado = paginacao.get("limit")
        offset_retornado = paginacao.get("offset")
        if (
            type(total) is not int or total < 0
            or type(offset_retornado) is not int or offset_retornado != offset
            or not _inteiro_positivo(limite_retornado) or limite_retornado > limite
            or len(resultados) > limite_retornado
        ):
            raise RespostaInvalidaMercadoLivre("Paginação inconsistente na listagem de pedidos.")
        if total_informado is not None and total != total_informado:
            raise RespostaInvalidaMercadoLivre("O total informado de pedidos mudou entre as páginas.")
        if (resultados and offset + len(resultados) > total) or (not resultados and offset < total):
            raise RespostaInvalidaMercadoLivre("Paginação inconsistente na listagem de pedidos.")
        total_informado = total

        for registro in resultados:
            pedido = _ler_pedido(registro, vendedor_id)
            if pedido.id in pedidos and pedidos[pedido.id] != pedido:
                raise RespostaInvalidaMercadoLivre("O mesmo pedido retornou dados conflitantes na paginação.")
            pedidos[pedido.id] = pedido

        offset += len(resultados)
        if offset == total:
            break

    # Eu comparo a quantidade de IDs distintos com o total da API antes de aplicar o recorte exato das datas.
    paginacao_completa = offset == total_informado == len(pedidos)
    # Eu aplico o início retido e o fim exclusivo localmente porque a API filtra com precisão de horas.
    pedidos_no_periodo = tuple(
        pedido for pedido in pedidos.values() if inicio_consulta <= pedido.criado_em < periodo.fim
    )
    return ConsultaPedidos(
        vendedor_id,
        periodo,
        pedidos_no_periodo,
        total_informado,
        completa=paginacao_completa and cobertura_historica == "integral",
        cobertura_historica=cobertura_historica,
    )
