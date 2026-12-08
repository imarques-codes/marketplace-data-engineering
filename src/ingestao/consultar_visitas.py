"""Eu consulto totais de visitas por anúncio com janelas explícitas de dias inteiros em UTC."""

from dataclasses import dataclass
from datetime import time

from src.ingestao._cliente_mercado_livre import (
    ErroConsultaMercadoLivre,
    RespostaInvalidaMercadoLivre,
    obter_json,
)
from src.ingestao._periodo_mercado_livre import PeriodoConsulta, ler_data_api
from src.ingestao.consultar_anuncios import PADRAO_ANUNCIO


@dataclass(frozen=True)
class VisitasAnuncio:
    anuncio_id: str
    periodo: PeriodoConsulta
    total: int


def consultar_visitas(anuncio_id, periodo, token_acesso, *, cliente_http) -> VisitasAnuncio | None:
    """Eu retorno o total da janela ou sinalizo a ausência do anúncio."""
    if not isinstance(anuncio_id, str) or not PADRAO_ANUNCIO.fullmatch(anuncio_id):
        raise ValueError("Identificador de anúncio inválido para o site MLB.")
    if not isinstance(periodo, PeriodoConsulta) or any(
        data.time() != time.min for data in (periodo.inicio, periodo.fim)
    ):
        raise ValueError("A consulta de visitas exige dias inteiros em UTC.")

    dias = (periodo.fim - periodo.inicio).days
    if dias > 150:
        raise ValueError("A janela de visitas deve ter até 150 dias.")

    try:
        dados = obter_json(
            f"/items/{anuncio_id}/visits/time_window",
            token_acesso,
            cliente_http=cliente_http,
            parametros={"last": dias, "unit": "day", "ending": periodo.fim.date().isoformat()},
        )
    except ErroConsultaMercadoLivre as erro:
        # Eu preservo falhas de permissão e limites porque elas não representam falta de visitas.
        if erro.codigo_http == 404:
            return None
        raise

    total = dados.get("total_visits")
    if dados.get("item_id") != anuncio_id or type(total) is not int or total < 0:
        raise RespostaInvalidaMercadoLivre("Identificador ou total inválido na resposta de visitas.")
    inicio_retornado = ler_data_api(dados.get("date_from"))
    fim_retornado = ler_data_api(dados.get("date_to"))
    if (inicio_retornado, fim_retornado) != (periodo.inicio, periodo.fim):
        raise RespostaInvalidaMercadoLivre("O período retornado difere da janela de visitas solicitada.")
    return VisitasAnuncio(anuncio_id, periodo, total)
