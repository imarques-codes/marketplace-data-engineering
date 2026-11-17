import os
import json
from datetime import datetime, timezone
from pathlib import Path

import requests
from src.autenticacao.gerenciador_tokens import obter_token_acesso
from src.autenticacao.gerenciador_oauth_nuvem import obter_token_acesso_nuvem


DIRETORIO_RAIZ = Path(__file__).resolve().parents[2]

DIRETORIO_BRONZE = DIRETORIO_RAIZ / "dados" / "brutos" / "mercado_livre" / "categorias"

URL_CATEGORIAS = "https://api.mercadolibre.com/sites/MLB/categories"


def consultar_categorias(token_acesso):
    # Consulto as categorias brasileiras utilizando a autenticação OAuth.
    cabecalhos = {
        "Authorization": f"Bearer {token_acesso}",
        "Accept": "application/json",
    }

    resposta = requests.get(
        URL_CATEGORIAS,
        headers=cabecalhos,
        timeout=(5, 30)
    )

    resposta.raise_for_status()

    categorias = resposta.json()

    # Verifico a estrutura dos dados antes de realizar a persistência.
    if not isinstance(categorias, list) or not categorias:
        raise ValueError("A API não retornou uma lista válida de categorias.")

    if any(
        not isinstance(categoria, dict)
        or not categoria.get("id")
        or not categoria.get("name")
        for categoria in categorias
    ):
        raise ValueError("Foram encontradas categorias com estrutura inválida.")

    return categorias


def salvar_dados_brutos(categorias):
    # Preservo a resposta original e adiciono metadados para rastrear a carga.
    data_coleta = datetime.now(timezone.utc)

    dados_ingestao = {
        "fonte": "mercado_livre",
        "recurso": "categorias",
        "site": "MLB",
        "coletado_em_utc": data_coleta.isoformat(),
        "quantidade_registros": len(categorias),
        "dados": categorias,
    }

    DIRETORIO_BRONZE.mkdir(parents=True, exist_ok=True)

    nome_arquivo = f"categorias_{data_coleta:%Y%m%d_%H%M%S_%f}.json"
    caminho_arquivo = DIRETORIO_BRONZE / nome_arquivo

    # Crio um arquivo por execução para preservar o histórico das coletas.
    with caminho_arquivo.open("x", encoding="utf-8") as arquivo:
        json.dump(dados_ingestao, arquivo, ensure_ascii=False, indent=2)

    return caminho_arquivo


def executar():
    try:

        # Utilizo a autenticação remota quando a execução acontece no GitHub Actions.
        if os.getenv("GITHUB_ACTIONS") == "true":
            token_acesso = obter_token_acesso_nuvem()
        else:
            token_acesso = obter_token_acesso()
        categorias = consultar_categorias(token_acesso)
        caminho_arquivo = salvar_dados_brutos(categorias)

        print("Ingestão concluída com sucesso.")
        print(f"Categorias recebidas: {len(categorias)}")
        print(f"Arquivo salvo: {caminho_arquivo}")

        print("Amostra de categorias:")
        for categoria in categorias[:5]:
            print(f"{categoria['id']} - {categoria['name']}")


    except requests.HTTPError as erro:
        codigo_http = (
            erro.response.status_code
            if erro.response is not None else "desconhecido"
        )
        print(f"Falha na consulta à API. HTTP {codigo_http}")
        raise

    except requests.RequestException:
        print("Falha de comunicação com a API.")
        raise

    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as erro:
        print(f"Falha na ingestão: {erro}")
        raise


if __name__ == "__main__":
    executar()
