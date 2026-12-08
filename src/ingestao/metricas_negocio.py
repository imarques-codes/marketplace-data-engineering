"""Eu calculo métricas de pedidos e conversão a partir dos dados normalizados."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from src.ingestao._periodo_mercado_livre import PeriodoConsulta
from src.ingestao.consultar_anuncios import PADRAO_ANUNCIO
from src.ingestao.consultar_envios import ConsultaEnvios
from src.ingestao.consultar_pedidos import ConsultaPedidos
from src.ingestao.consultar_visitas import VisitasAnuncio


@dataclass(frozen=True)
class FaturamentoPorMoeda:
    moeda: str
    faturamento_bruto: Decimal
    valor_bruto_sem_descontos: Decimal | None


@dataclass(frozen=True)
class MetricasEntregas:
    envios_de_compra: int
    envios_entregues: int
    pedidos_sem_vinculo_de_compra: int


@dataclass(frozen=True)
class MetricasNegocio:
    periodo: PeriodoConsulta
    consulta_completa: bool
    pedidos_total: int
    pedidos_pagos: int
    pedidos_cancelados: int
    pedidos_em_cancelamento: int
    pedidos_em_outros_status: int
    unidades_vendidas: int
    faturamento: tuple[FaturamentoPorMoeda, ...]
    entregas: MetricasEntregas | None


@dataclass(frozen=True)
class ConversaoAnuncio:
    anuncio_id: str
    periodo: PeriodoConsulta
    pedidos_pagos: int
    visitas: int | None
    taxa_percentual: Decimal | None


def _calcular_entregas(pedidos, consulta_envios):
    if consulta_envios is None:
        return None

    pedidos_ids = {pedido.id for pedido in pedidos}
    if (
        not isinstance(consulta_envios, ConsultaEnvios)
        or set(consulta_envios.pedidos_consultados) != pedidos_ids
    ):
        raise ValueError("Os envios devem corresponder ao conjunto de pedidos consultado.")

    # Eu conto cada envio de compra uma vez em seu status atual, mesmo quando ele atende a vários pedidos.
    envios_compra = {v.envio_id for v in consulta_envios.vinculos if v.tipo == "forward"}
    pedidos_com_envio = {v.pedido_id for v in consulta_envios.vinculos if v.tipo == "forward"}
    status_por_envio = {envio.id: envio.status for envio in consulta_envios.envios}
    if not envios_compra.issubset(status_por_envio) or not pedidos_com_envio.issubset(pedidos_ids):
        raise ValueError("Há vínculos de envio incompatíveis com a consulta de pedidos.")

    return MetricasEntregas(
        len(envios_compra),
        sum(status_por_envio[envio_id] == "delivered" for envio_id in envios_compra),
        len(pedidos_ids - pedidos_com_envio),
    )


def calcular_metricas(consulta, *, envios=None) -> MetricasNegocio:
    """Eu totalizo o valor dos pedidos pagos antes de taxas da operação e mantenho cada moeda separada."""
    if not isinstance(consulta, ConsultaPedidos):
        raise ValueError("Informe o resultado de uma consulta de pedidos.")

    pedidos = consulta.pedidos
    pagos_por_moeda = defaultdict(list)
    cancelados = 0
    em_cancelamento = 0
    for pedido in pedidos:
        if pedido.status == "paid":
            pagos_por_moeda[pedido.moeda].append(pedido)
        elif pedido.status == "cancelled":
            cancelados += 1
        elif pedido.status == "pending_cancel":
            em_cancelamento += 1

    faturamento = []
    unidades = 0
    pagos = 0
    for moeda, pedidos_pagos in sorted(pagos_por_moeda.items()):
        itens = [item for pedido in pedidos_pagos for item in pedido.itens]
        valores_sem_descontos = [item.valor_bruto_sem_descontos for item in itens]
        pagos += len(pedidos_pagos)
        unidades += sum(item.quantidade for item in itens)
        # Eu só totalizo os preços sem desconto quando todos os itens pagos da moeda informam gross_price.
        sem_descontos = (
            sum(valores_sem_descontos, Decimal(0)) if None not in valores_sem_descontos else None
        )
        faturamento.append(FaturamentoPorMoeda(
            moeda,
            sum((pedido.valor_total for pedido in pedidos_pagos), Decimal(0)),
            sem_descontos,
        ))

    return MetricasNegocio(
        periodo=consulta.periodo,
        consulta_completa=consulta.completa,
        pedidos_total=len(pedidos),
        pedidos_pagos=pagos,
        pedidos_cancelados=cancelados,
        pedidos_em_cancelamento=em_cancelamento,
        pedidos_em_outros_status=len(pedidos) - pagos - cancelados - em_cancelamento,
        unidades_vendidas=unidades,
        faturamento=tuple(faturamento),
        entregas=_calcular_entregas(pedidos, envios),
    )


def calcular_conversao(consulta, anuncio_id, visitas=None) -> ConversaoAnuncio:
    """Eu divido pedidos pagos distintos que incluem o anúncio pelas visitas à mesma janela."""
    if not isinstance(consulta, ConsultaPedidos):
        raise ValueError("Informe o resultado de uma consulta de pedidos.")
    if not isinstance(anuncio_id, str) or not PADRAO_ANUNCIO.fullmatch(anuncio_id):
        raise ValueError("Identificador de anúncio inválido para o site MLB.")
    if visitas is not None and (
        not isinstance(visitas, VisitasAnuncio)
        or visitas.anuncio_id != anuncio_id
        or visitas.periodo != consulta.periodo
        or type(visitas.total) is not int or visitas.total < 0
    ):
        raise ValueError("As visitas devem corresponder ao anúncio e ao período dos pedidos.")

    pagos = len({
        pedido.id
        for pedido in consulta.pedidos
        if pedido.status == "paid" and any(item.anuncio_id == anuncio_id for item in pedido.itens)
    })
    total_visitas = visitas.total if visitas is not None else None
    # Eu omito a taxa quando a busca está parcial ou não há um denominador positivo confirmado.
    taxa = Decimal(pagos) * 100 / total_visitas if consulta.completa and total_visitas else None
    return ConversaoAnuncio(anuncio_id, consulta.periodo, pagos, total_visitas, taxa)
