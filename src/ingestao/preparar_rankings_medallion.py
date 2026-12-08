"""Eu valido snapshots reais de rankings e preparo arquivos locais para Bronze e Silver."""

import argparse
import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

PADRAO_CATEGORIA = re.compile(r"MLB[0-9]+\Z")
PADRAO_MLB = re.compile(r"MLB[0-9]+\Z")
PADRAO_MLBU = re.compile(r"MLBU[0-9]+\Z")
PADRAO_ARQUIVO = re.compile(r"ranking_(MLB[0-9]+)_(\d{8}_\d{6}_\d{6})\.json\Z")
TIPOS = ("ITEM", "PRODUCT", "USER_PRODUCT")
TAMANHO_MAXIMO = 65536


class SnapshotRankingInvalido(ValueError):
    """Eu sinalizo violações do contrato sem reproduzir dados do arquivo."""


def _objeto_sem_duplicatas(pares):
    objeto = {}
    for chave, valor in pares:
        if chave in objeto:
            raise SnapshotRankingInvalido("JSON com chaves repetidas.")
        objeto[chave] = valor
    return objeto


def validar_snapshot(conteudo, nome_arquivo):
    """Eu valido o contrato original e devolvo metadados e posições normalizadas."""
    if not isinstance(conteudo, bytes) or not 0 < len(conteudo) <= TAMANHO_MAXIMO:
        raise SnapshotRankingInvalido("Tamanho do snapshot inválido.")
    correspondencia = PADRAO_ARQUIVO.fullmatch(nome_arquivo) if isinstance(nome_arquivo, str) else None
    if correspondencia is None:
        raise SnapshotRankingInvalido("Nome do snapshot inválido.")
    try:
        dados = json.loads(conteudo.decode("utf-8"), object_pairs_hook=_objeto_sem_duplicatas)
    except (UnicodeDecodeError, ValueError, TypeError):
        raise SnapshotRankingInvalido("JSON do snapshot inválido.") from None
    if not isinstance(dados, dict):
        raise SnapshotRankingInvalido("Estrutura do snapshot inválida.")
    if (
        dados.get("fonte") != "mercado_livre"
        or dados.get("recurso") != "mais_vendidos_por_categoria"
        or dados.get("site") != "MLB"
        or dados.get("cobertura") != "ate_20_posicoes_na_categoria"
        or dados.get("categoria_id") != correspondencia.group(1)
        or not PADRAO_CATEGORIA.fullmatch(dados.get("categoria_id", "") if isinstance(dados.get("categoria_id"), str) else "")
    ):
        raise SnapshotRankingInvalido("Origem ou categoria incompatível.")
    try:
        instante = datetime.fromisoformat(dados["coletado_em_utc"])
        if instante.utcoffset() != timedelta(0):
            raise ValueError("Data não UTC.")
        if instante.strftime("%Y%m%d_%H%M%S_%f") != correspondencia.group(2):
            raise ValueError("Data divergente do arquivo.")
    except (KeyError, TypeError, ValueError, OverflowError):
        raise SnapshotRankingInvalido("Data da coleta incompatível.") from None
    posicoes = dados.get("dados")
    if (
        not isinstance(posicoes, list)
        or len(posicoes) > 20
        or type(dados.get("quantidade_registros")) is not int
        or dados["quantidade_registros"] != len(posicoes)
    ):
        raise SnapshotRankingInvalido("Contagem de posições incompatível.")
    posicoes_vistas = set()
    ids_vistos = set()
    linhas = []
    digest = hashlib.sha256(conteudo).hexdigest()
    for registro in posicoes:
        if not isinstance(registro, dict) or set(registro) != {"id", "tipo", "posicao"}:
            raise SnapshotRankingInvalido("Registro de ranking incompatível.")
        identificador, tipo, posicao = registro["id"], registro["tipo"], registro["posicao"]
        padroes = (PADRAO_MLB, PADRAO_MLBU) if tipo == "ITEM" else (PADRAO_MLB,) if tipo == "PRODUCT" else (PADRAO_MLBU,)
        if (
            not isinstance(tipo, str)
            or tipo not in TIPOS
            or not isinstance(identificador, str)
            or not any(padrao.fullmatch(identificador) for padrao in padroes)
            or type(posicao) is not int
            or not 1 <= posicao <= 20
            or posicao in posicoes_vistas
            or (tipo, identificador) in ids_vistos
        ):
            raise SnapshotRankingInvalido("Tipo, identificador ou posição inválido.")
        posicoes_vistas.add(posicao)
        ids_vistos.add((tipo, identificador))
        linhas.append({
            "categoria_id": dados["categoria_id"],
            "coletado_em_utc": instante.isoformat(),
            "entidade_id": identificador,
            "tipo_entidade": tipo,
            "posicao_ranking": posicao,
            "snapshot_sha256": digest,
        })
    linhas.sort(key=lambda registro: registro["posicao_ranking"])
    return {
        "categoria_id": dados["categoria_id"],
        "coletado_em_utc": instante.isoformat(),
        "quantidade_registros": len(linhas),
        "snapshot_sha256": digest,
        "linhas_silver": tuple(linhas),
    }


def _gravar_sem_sobrescrever(destino, conteudo):
    # Eu garanto idempotência comparando bytes e nunca sobrescrevo uma observação existente.
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        if destino.read_bytes() != conteudo:
            raise SnapshotRankingInvalido("Colisão de snapshot com conteúdo divergente.")
        return False
    try:
        with destino.open("xb") as arquivo:
            arquivo.write(conteudo)
    except FileExistsError:
        if destino.read_bytes() != conteudo:
            raise SnapshotRankingInvalido("Colisão de snapshot com conteúdo divergente.") from None
        return False
    return True


def preparar_arquivos(conteudo, nome_arquivo, diretorio):
    """Eu preservo o JSON Bronze e preparo linhas Silver locais sem acessar Databricks."""
    validado = validar_snapshot(conteudo, nome_arquivo)
    pasta = Path(diretorio)
    bronze = pasta / "bronze" / nome_arquivo
    silver = pasta / "silver_preparado" / (Path(nome_arquivo).stem + ".jsonl")
    serializado = "".join(
        json.dumps(linha, ensure_ascii=False, sort_keys=True) + "\n"
        for linha in validado["linhas_silver"]
    ).encode("utf-8")
    _gravar_sem_sobrescrever(bronze, conteudo)
    _gravar_sem_sobrescrever(silver, serializado)
    return {
        "situacao": "arquivos_locais_preparados",
        "categoria_id": validado["categoria_id"],
        "coletado_em_utc": validado["coletado_em_utc"],
        "quantidade_registros": validado["quantidade_registros"],
        "snapshot_sha256": validado["snapshot_sha256"],
    }


def main(argv=None):
    """Eu preparo os arquivos somente quando recebo caminhos locais explícitos."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--entrada", required=True, type=Path)
    parser.add_argument("--saida", required=True, type=Path)
    opcoes = parser.parse_args(argv)
    try:
        conteudo = opcoes.entrada.read_bytes()
        resultado = preparar_arquivos(conteudo, opcoes.entrada.name, opcoes.saida)
    except SnapshotRankingInvalido:
        resultado = {"situacao": "snapshot_invalido"}
    except OSError:
        resultado = {"situacao": "arquivo_indisponivel"}
    print(json.dumps(resultado, ensure_ascii=False))
    return 0 if resultado["situacao"] == "arquivos_locais_preparados" else 1


if __name__ == "__main__":
    raise SystemExit(main())
