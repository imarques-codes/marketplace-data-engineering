
import os
import re

from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


PASTA_CONTROLE = (
    "/Volumes/marketplace/bronze/arquivos_brutos/"
    "_controle_oauth"
)


def preparar_acesso(nome_arquivo):
    # Restrinjo as operações à pasta de controle OAuth e recupero a autenticação do ambiente de execução.
    if not re.fullmatch(r"[a-zA-Z0-9_-]+\.enc", nome_arquivo):
        raise ValueError("Nome do arquivo criptografado inválido.")

    host = os.getenv("DATABRICKS_HOST", "").rstrip("/")
    token = os.getenv("DATABRICKS_TOKEN", "")

    if not host.startswith("https://") or not token:
        raise RuntimeError(
            "Credenciais de acesso ao Databricks não configuradas."
        )

    url = (
        f"{host}/api/2.0/fs/files"
        f"{PASTA_CONTROLE}/{nome_arquivo}"
    )

    cabecalhos = {
        "Authorization": f"Bearer {token}"
    }

    return url, cabecalhos


def salvar_arquivo_criptografado(nome_arquivo, conteudo):
    # Envio somente bytes já criptografados.
    # Não sobrescrevo arquivos existentes para evitar substituir o estado OAuth por acidente.
    if not isinstance(conteudo, bytes) or not conteudo:
        raise ValueError("Conteúdo criptografado inválido.")

    url, cabecalhos = preparar_acesso(nome_arquivo)

    requisicao = Request(
        f"{url}?overwrite=false",
        data=conteudo,
        headers={
            **cabecalhos,
            "Content-Type": "application/octet-stream"
        },
        method="PUT"
    )

    try:
        with urlopen(requisicao, timeout=30) as resposta:
            if resposta.status != 204:
                raise RuntimeError("Upload não confirmado.")

    except HTTPError as erro:
        raise RuntimeError(
            f"Falha ao salvar arquivo. HTTP {erro.code}."
        ) from None

    except (URLError, TimeoutError):
        raise RuntimeError(
            "Falha de comunicação ao salvar arquivo."
        ) from None


def carregar_arquivo_criptografado(nome_arquivo):
    # Recupero o arquivo protegido sem exibir seu conteúdo ou qualquer credencial.
    url, cabecalhos = preparar_acesso(nome_arquivo)

    requisicao = Request(
        url,
        headers=cabecalhos,
        method="GET"
    )

    try:
        with urlopen(requisicao, timeout=30) as resposta:
            return resposta.read()

    except HTTPError as erro:
        if erro.code == 404:
            raise FileNotFoundError(
                "Arquivo criptografado não encontrado."
            ) from None

        raise RuntimeError(
            f"Falha ao recuperar arquivo. HTTP {erro.code}."
        ) from None

    except (URLError, TimeoutError):
        raise RuntimeError(
            "Falha de comunicação ao recuperar arquivo."
        ) from None
