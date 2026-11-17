
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import requests

from src.autenticacao.gerenciador_tokens import obter_token_acesso
from src.autenticacao.gerenciador_oauth_nuvem import obter_token_acesso_nuvem


DIRETORIO_RAIZ = Path(__file__).resolve().parents[2]

DIRETORIO_BRUTOS = (
    DIRETORIO_RAIZ / "dados" / "brutos"
    / "mercado_livre" / "tendencias"
)

URL_TENDENCIAS = "https://api.mercadolibre.com/trends/MLB"


def consultar_tendencias(token_acesso):
    # Consulto as tendências brasileiras utilizando a autenticação OAuth já implementada no projeto.
    cabecalhos = {
        "Authorization": f"Bearer {token_acesso}",
        "Accept": "application/json",
    }

    resposta = requests.get(
        URL_TENDENCIAS,
        headers=cabecalhos,
        timeout=(5, 30)
    )

    resposta.raise_for_status()
    tendencias = resposta.json()

    # Verifico se a API retornou uma lista válida antes de salvar os dados recebidos.
    if not isinstance(tendencias, list):
        raise ValueError("Resposta de tendências inválida.")

    if any(
        not isinstance(tendencia, dict)
        or not isinstance(tendencia.get("keyword"), str)
        or not tendencia["keyword"].strip()
        for tendencia in tendencias
    ):
        raise ValueError("Foram encontradas tendências inválidas.")

    return tendencias


def salvar_dados_brutos(tendencias):
    # Preservo a resposta original e acrescento metadados para identificar a origem e o momento da coleta.
    data_coleta = datetime.now(timezone.utc)

    dados_ingestao = {
        "fonte": "mercado_livre",
        "recurso": "tendencias",
        "site": "MLB",
        "coletado_em_utc": data_coleta.isoformat(),
        "quantidade_registros": len(tendencias),
        "dados": tendencias,
    }

    DIRETORIO_BRUTOS.mkdir(parents=True, exist_ok=True)

    nome_arquivo = f"tendencias_{data_coleta:%Y%m%d_%H%M%S_%f}.json"
    caminho_arquivo = DIRETORIO_BRUTOS / nome_arquivo

    # Crio um novo arquivo para preservar o histórico das coletas sem sobrescrever arquivos anteriores.
    with caminho_arquivo.open("x", encoding="utf-8") as arquivo:
        json.dump(
            dados_ingestao,
            arquivo,
            ensure_ascii=False,
            indent=2
        )

    return caminho_arquivo


def executar():

    # Utilizo o gerenciador remoto nas execuções do GitHub Actions e mantenho a autenticação local durante o desenvolvimento.
    if os.getenv("GITHUB_ACTIONS") == "true":
        token_acesso = obter_token_acesso_nuvem()
    else:
        token_acesso = obter_token_acesso()
    tendencias = consultar_tendencias(token_acesso)
    caminho_arquivo = salvar_dados_brutos(tendencias)

    print("Ingestão de tendências concluída com sucesso.")
    print(f"Tendências recebidas: {len(tendencias)}")
    print(f"Arquivo salvo: {caminho_arquivo}")


if __name__ == "__main__":
    executar()
