"""Eu preparo uma amostra de anúncio e de estoque sem registrar os dados das respostas."""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json

from src.ingestao.consultar_anuncios import Anuncio, PaginaAnuncios
from src.ingestao.consultar_estoque import EstoqueUserProduct
from src.ingestao.executar_validacao_anuncios import (
    _execucao_autorizada,
    _preparar_validacao,
    _situacao_expiracao,
)
from src.ingestao.validar_permissoes_mercado_livre import (
    RecursoValidacao,
    ResultadoValidacao,
    _RetornoSonda,
    _executar_sonda,
)


REFERENCIA_BRANCH = "refs/heads/etapa-5-validacao-estoque"
CONFIRMACAO_MANUAL = "AUTORIZO_SONDA_ESTOQUE_ETAPA_5"
_SITUACOES_ANUNCIO = {"active", "paused", "closed", "inactive", "under_review", "not_yet_active", "payment_required"}


@dataclass(frozen=True)
class ResumoAnuncio:
    situacao: str
    modelo_estoque: str
    disponibilidade: str
    variacoes: int
    disponibilidade_variacoes: tuple[str, ...]


@dataclass(frozen=True)
class ResultadoValidacaoEstoque:
    situacao: str
    sondas: tuple[ResultadoValidacao, ...] = ()
    anuncio: ResumoAnuncio | None = None
    user_product: str = "indisponivel"
    disponibilidade_localizacoes: tuple[str, ...] = ("indisponivel",)


def _disponibilidade(quantidade):
    if quantidade is None:
        return "ausente"
    return "zero" if quantidade == 0 else "positiva"


def _estados_disponibilidade(quantidades):
    # Eu preservo os estados observados sem somar quantidades de origens ou modelos distintos.
    return tuple(sorted({_disponibilidade(valor) for valor in quantidades})) or ("ausente",)


def _resumir_anuncio(anuncio, usa_user_product):
    # Eu limito o relatório a situações conhecidas para evitar reproduzir texto livre da API.
    situacao = anuncio.status
    if situacao is None:
        situacao = "indisponivel"
    elif situacao not in _SITUACOES_ANUNCIO:
        situacao = "desconhecida"

    modelo = "variacoes" if anuncio.variacoes else "tradicional"
    if usa_user_product:
        modelo = "user_product"

    return ResumoAnuncio(
        situacao,
        modelo,
        _disponibilidade(anuncio.quantidade_disponivel),
        len(anuncio.variacoes),
        _estados_disponibilidade(variacao.quantidade_disponivel for variacao in anuncio.variacoes),
    )


def _sondar(credencial, recurso, identificador, agora):
    # Eu reavalio a validade antes de cada GET e uso a mesma credencial durante toda a execução.
    instante = datetime.now(timezone.utc) if agora is None else agora
    situacao = _situacao_expiracao(credencial.expira_em, instante)
    if situacao is not None:
        return _RetornoSonda(ResultadoValidacao(recurso, situacao))

    return _executar_sonda(
        recurso,
        identificador,
        token_acesso=credencial.token,
        vendedor_id=credencial.vendedor_id,
        autorizacao_explicita=True,
    )


def _executar(agora=None):
    if not _execucao_autorizada(REFERENCIA_BRANCH, CONFIRMACAO_MANUAL, "AUTORIZACAO_SONDA_ESTOQUE"):
        return ResultadoValidacaoEstoque("aguardando_autorizacao")

    situacao, credencial = _preparar_validacao(agora)
    if situacao is not None:
        return ResultadoValidacaoEstoque(situacao)

    lista = _sondar(credencial, RecursoValidacao.ANUNCIOS, credencial.vendedor_id, agora)
    sondas = (lista.resultado,)
    if not isinstance(lista.dados, PaginaAnuncios):
        return ResultadoValidacaoEstoque("validacao_interrompida", sondas)
    if not lista.dados.ids:
        return ResultadoValidacaoEstoque("sem_anuncio", sondas)

    detalhe = _sondar(credencial, RecursoValidacao.ANUNCIO, lista.dados.ids[0], agora)
    sondas += (detalhe.resultado,)
    anuncio = detalhe.dados
    if not isinstance(anuncio, Anuncio):
        return ResultadoValidacaoEstoque("validacao_interrompida", sondas)

    # Eu priorizo o User Product do anúncio e, na ausência dele, uso somente o primeiro ID válido das variações.
    user_product_id = anuncio.user_product_id or next(
        (v.user_product_id for v in anuncio.variacoes if v.user_product_id is not None), None
    )
    resumo = _resumir_anuncio(anuncio, user_product_id is not None)
    if user_product_id is None:
        return ResultadoValidacaoEstoque("validacao_concluida", sondas, resumo, "ausente", ("ausente",))

    estoque = _sondar(credencial, RecursoValidacao.ESTOQUE, user_product_id, agora)
    sondas += (estoque.resultado,)
    if not isinstance(estoque.dados, EstoqueUserProduct):
        return ResultadoValidacaoEstoque("validacao_parcial", sondas, resumo)

    localizacoes = _estados_disponibilidade(local.quantidade for local in estoque.dados.locais)
    return ResultadoValidacaoEstoque("validacao_concluida", sondas, resumo, "validado", localizacoes)


def main():
    """Eu registro apenas o resumo sanitizado da execução e das sondas."""
    try:
        resultado = _executar()
    except Exception:
        # Eu descarto detalhes de erros que possam incluir identificadores ou credenciais.
        resultado = ResultadoValidacaoEstoque("falha_validacao")
    print(json.dumps(asdict(resultado), ensure_ascii=False))
    return 0 if resultado.situacao in ("validacao_concluida", "sem_anuncio") else 1


if __name__ == "__main__":
    raise SystemExit(main())
