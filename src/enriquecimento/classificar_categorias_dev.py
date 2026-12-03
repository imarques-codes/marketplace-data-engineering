
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from databricks.sdk import WorkspaceClient


import requests

from src.autenticacao.gerenciador_tokens import obter_token_acesso


RAIZ_PROJETO = Path(__file__).resolve().parents[2]

DIRETORIO_SAIDA = (
    RAIZ_PROJETO
    / "dados"
    / "experimentos"
    / "candidatos_categoria_dev"
)

URL_PREDITOR = (
    "https://api.mercadolibre.com"
    "/sites/MLB/domain_discovery/search"
)

URL_CATEGORIA = "https://api.mercadolibre.com/categories"

# Amostra controlada para validar a nova ingestao.
PERFIL_DATABRICKS = "dbc-17616f0d-1422"
WAREHOUSE_ID = "7fc42efc38283848"


def consultar_termos_aprovados():
    cliente = WorkspaceClient(
        profile=PERFIL_DATABRICKS
    )

    sql = """
    SELECT
        termo_busca,
        decisao_triagem
    FROM marketplace.experimentos.vw_termos_aptos_enriquecimento_dev
    WHERE site = 'MLB'
      AND decisao_triagem = 'APTO_CONSULTA'
    ORDER BY
        prioridade_triagem,
        posicao_atual ASC NULLS LAST,
        termo_busca
    LIMIT 3
    """

    resultado = cliente.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID,
        statement=sql,
        wait_timeout="50s"
    )

    if (
        resultado.status is None
        or resultado.status.state is None
        or resultado.status.state.value != "SUCCEEDED"
    ):
        raise RuntimeError(
            "Nao foi possivel consultar a fila do Databricks."
        )

    linhas = (
        resultado.result.data_array
        if resultado.result is not None
        else None
    ) or []

    if not linhas:
        print("Fila de enriquecimento vazia.")
        return []

    termos = []

    for linha in linhas:
        if (
            len(linha) != 2
            or not isinstance(linha[0], str)
            or not linha[0].strip()
            or linha[1] != "APTO_CONSULTA"
        ):
            raise ValueError(
                "Registro invalido na fila de enriquecimento."
            )

        termos.append(linha[0])

    if len(termos) != len(set(termos)):
        raise ValueError(
            "Termos duplicados na fila de enriquecimento."
        )

    print("Termos aprovados pelo Databricks:", len(termos))

    return termos


def normalizar_termo(termo):
    return re.sub(r"\s+", " ", termo.strip().casefold())


def consultar_json(sessao, url, parametros=None):
    resposta = sessao.get(
        url,
        params=parametros,
        timeout=(5, 30),
    )

    resposta.raise_for_status()
    return resposta.json()

def executar():
    termos = consultar_termos_aprovados()

    # Encerro a execucao sem consultar a API quando nao ha termos autorizados.
    if not termos:
        print("Nenhum enriquecimento necessario nesta execucao.")
        return None

    token = obter_token_acesso()
    momento = datetime.now(timezone.utc)
    registros = []

    with requests.Session() as sessao:
        sessao.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        })

        for termo in termos:
            sugestoes = consultar_json(
                sessao,
                URL_PREDITOR,
                {
                    "q": termo,
                    "limit": 3,
                },
            )

            if not isinstance(sugestoes, list):
                raise ValueError(
                    f"Resposta invalida para: {termo}"
                )

            print(f"\nTermo: {termo}")

            for ordem, sugestao in enumerate(
                sugestoes, start=1
            ):
                categoria_id = sugestao.get("category_id")

                if not categoria_id:
                    raise ValueError(
                        f"Sugestao sem categoria: {termo}"
                    )

                detalhe = consultar_json(
                    sessao,
                    f"{URL_CATEGORIA}/{categoria_id}",
                )

                hierarquia = detalhe.get(
                    "path_from_root", []
                )

                if not hierarquia:
                    raise ValueError(
                        f"Hierarquia ausente: {categoria_id}"
                    )

                principal = hierarquia[0]

                registro = {
                    "site": "MLB",
                    "termo_busca": termo,
                    "termo_busca_normalizado": (
                        normalizar_termo(termo)
                    ),
                    "consultado_em_utc": (
                        momento.isoformat()
                    ),
                    "ordem_sugestao": ordem,
                    "categoria_sugerida_id": categoria_id,
                    "categoria_sugerida_nome": (
                        sugestao.get("category_name")
                    ),
                    "dominio_sugerido": (
                        sugestao.get("domain_name")
                    ),
                    "categoria_principal_id": (
                        principal.get("id")
                    ),
                    "categoria_principal_nome": (
                        principal.get("name")
                    ),
                    "origem_classificacao": (
                        "MERCADO_LIVRE_DOMAIN_DISCOVERY"
                    ),
                    "status_validacao": "PENDENTE_REVISAO",
                    "motivo_validacao": (
                        "Sugestao automatica da API; "
                        "categoria ainda nao validada."
                    ),
                }

                registros.append(registro)

                print(
                    f"  {ordem}. "
                    f"{registro['categoria_sugerida_nome']}"
                    f" -> {registro['categoria_principal_nome']}"
                )

    if not registros:
        raise ValueError(
            "Nenhuma sugestao recebida. "
            "Arquivo nao sera criado."
        )

    DIRETORIO_SAIDA.mkdir(
        parents=True,
        exist_ok=True,
    )

    nome_arquivo = (
        f"candidatos_categoria_"
        f"{momento:%Y%m%d_%H%M%S_%f}.json"
    )

    caminho = DIRETORIO_SAIDA / nome_arquivo

    documento = {
        "fonte": "mercado_livre",
        "recurso": "candidatos_categoria_dev",
        "site": "MLB",
        "consultado_em_utc": momento.isoformat(),
        "quantidade_registros": len(registros),
        "dados": registros,
    }

    with caminho.open("x", encoding="utf-8") as arquivo:
        json.dump(
            documento,
            arquivo,
            ensure_ascii=False,
            indent=2,
        )

    print("\nIngestao experimental concluida.")
    print(f"Registros: {len(registros)}")
    print(f"Arquivo: {caminho}")

    return caminho


if __name__ == "__main__":
    executar()
