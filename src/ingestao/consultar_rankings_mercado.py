"""Eu consulto rankings por categoria para analisar o Mercado Livre Brasil."""

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import requests


URL_API = "https://api.mercadolibre.com"
PADRAO_CATEGORIA = re.compile(r"MLB[0-9]+")
PADRAO_ITEM_PRODUTO = re.compile(r"MLB[0-9]+")
PADRAO_USER_PRODUCT = re.compile(r"MLBU[0-9]+")
TIPOS_PERMITIDOS = {"ITEM", "PRODUCT", "USER_PRODUCT"}
LIMITE_RANKING = 20
DIRETORIO_BRONZE = (
    Path(__file__).resolve().parents[2]
    / "dados" / "brutos" / "mercado_livre" / "rankings"
)


class ErroRankingMercadoLivre(RuntimeError):
    """Eu identifico falhas sem incorporar detalhes sensíveis da resposta HTTP."""

    def __init__(self, mensagem, *, codigo_http=None):
        super().__init__(mensagem)
        self.codigo_http = codigo_http


@dataclass(frozen=True)
class PosicaoRanking:
    id: str
    tipo: str
    posicao: int


@dataclass(frozen=True)
class RankingCategoria:
    categoria_id: str
    coletado_em_utc: str
    posicoes: tuple[PosicaoRanking, ...]


def _validar_horario(agora):
    if agora is None:
        agora = datetime.now(timezone.utc)
    if not isinstance(agora, datetime) or agora.utcoffset() is None:
        raise ValueError("A data de coleta deve conter um fuso horário.")
    return agora.astimezone(timezone.utc)


def _normalizar_resposta(categoria_id, dados, agora):
    if not isinstance(dados, dict):
        raise ErroRankingMercadoLivre("Formato de ranking inválido.")
    filtro = dados.get("query_data")
    conteudo = dados.get("content")
    if (
        not isinstance(filtro, dict)
        or filtro.get("id") != categoria_id
        or filtro.get("criteria") != "CATEGORY"
        or filtro.get("highlight_type") != "BEST_SELLER"
        or not isinstance(conteudo, list)
        or len(conteudo) > LIMITE_RANKING
    ):
        raise ErroRankingMercadoLivre("Metadados de ranking incompatíveis.")

    posicoes = []
    posicoes_vistas = set()
    itens_vistos = set()
    for elemento in conteudo:
        if not isinstance(elemento, dict):
            raise ErroRankingMercadoLivre("Entrada de ranking inválida.")
        identificador = elemento.get("id")
        tipo = elemento.get("type")
        posicao = elemento.get("position")
        padroes = (PADRAO_USER_PRODUCT,) if tipo == "USER_PRODUCT" else (PADRAO_ITEM_PRODUTO, PADRAO_USER_PRODUCT) if tipo == "ITEM" else (PADRAO_ITEM_PRODUTO,)
        if (
            not isinstance(tipo, str)
            or tipo not in TIPOS_PERMITIDOS
            or not isinstance(identificador, str)
            or not any(padrao.fullmatch(identificador) for padrao in padroes)
            or type(posicao) is not int
            or not 1 <= posicao <= LIMITE_RANKING
            or posicao in posicoes_vistas
            or (tipo, identificador) in itens_vistos
        ):
            raise ErroRankingMercadoLivre("Identificador, tipo ou posição incompatível no ranking.")
        posicoes_vistas.add(posicao)
        itens_vistos.add((tipo, identificador))
        posicoes.append(PosicaoRanking(identificador, tipo, posicao))

    # Eu preservo as posições oficiais sem converter o ranking em volume de vendas.
    posicoes.sort(key=lambda entrada: entrada.posicao)
    return RankingCategoria(categoria_id, _validar_horario(agora).isoformat(), tuple(posicoes))


def consultar_ranking_categoria(categoria_id, token_acesso, *, cliente_http, agora=None):
    """Eu consulto uma categoria com um GET e devolvo somente os campos documentados."""
    if not isinstance(categoria_id, str) or not PADRAO_CATEGORIA.fullmatch(categoria_id):
        raise ValueError("Identificador de categoria MLB inválido.")
    if not isinstance(token_acesso, str) or not token_acesso.strip():
        raise ValueError("O Access Token deve ser fornecido pelo chamador.")
    horario = _validar_horario(agora)

    try:
        resposta = cliente_http.get(
            f"{URL_API}/highlights/MLB/category/{categoria_id}",
            headers={"Authorization": f"Bearer {token_acesso}", "Accept": "application/json"},
            timeout=(5, 30),
            allow_redirects=False,
        )
    except requests.RequestException:
        # Eu não reproduzo exceções de transporte que possam conter o cabeçalho de autorização.
        raise ErroRankingMercadoLivre("Falha de comunicação com a API de rankings.") from None

    codigo = getattr(resposta, "status_code", None)
    if codigo != 200:
        if codigo == 404:
            mensagem = "Categoria sem ranking disponível ou inexistente."
        elif codigo in (401, 403):
            mensagem = "Autenticação ou autorização recusada para o ranking."
        elif codigo == 429:
            mensagem = "Limite de requisições da API atingido."
        else:
            mensagem = "Consulta de ranking não concluída."
        raise ErroRankingMercadoLivre(mensagem, codigo_http=codigo if type(codigo) is int else None)

    try:
        dados = resposta.json()
    except ValueError:
        raise ErroRankingMercadoLivre("A API retornou JSON inválido.") from None

    return _normalizar_resposta(categoria_id, dados, horario)


def salvar_snapshot_ranking(ranking, *, diretorio=None):
    """Eu preservo uma observação temporal do ranking para futuras análises históricas."""
    if not isinstance(ranking, RankingCategoria):
        raise TypeError("O resultado do ranking é inválido.")
    if not isinstance(ranking.categoria_id, str) or not PADRAO_CATEGORIA.fullmatch(ranking.categoria_id):
        raise ValueError("O identificador da categoria do snapshot é inválido.")
    horario = datetime.fromisoformat(ranking.coletado_em_utc)
    if horario.utcoffset() != timezone.utc.utcoffset(horario):
        raise ValueError("O snapshot exige horário UTC.")

    destino = DIRETORIO_BRONZE if diretorio is None else Path(diretorio)
    categoria = ranking.categoria_id
    nome = f"ranking_{categoria}_{horario:%Y%m%d_%H%M%S_%f}.json"
    registro = {
        "fonte": "mercado_livre",
        "recurso": "mais_vendidos_por_categoria",
        "site": "MLB",
        "categoria_id": categoria,
        "coletado_em_utc": ranking.coletado_em_utc,
        "cobertura": "ate_20_posicoes_na_categoria",
        "quantidade_registros": len(ranking.posicoes),
        "dados": [asdict(posicao) for posicao in ranking.posicoes],
    }
    # Eu crio um arquivo por observação para não sobrescrever o histórico coletado.
    destino.mkdir(parents=True, exist_ok=True)
    caminho = destino / nome
    with caminho.open("x", encoding="utf-8") as arquivo:
        json.dump(registro, arquivo, ensure_ascii=False, indent=2)
    return caminho
