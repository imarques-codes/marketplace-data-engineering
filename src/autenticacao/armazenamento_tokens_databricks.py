
import os
import re
import json

from src.autenticacao.confirmacao_oauth import preparar_confirmacao
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from src.autenticacao.manifesto_oauth import (
    identificar_versao_ativa,
    serializar_manifesto
)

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

def listar_arquivos_criptografados():
    # Consulto os arquivos protegidos armazenados no Volume, sem acessar o conteúdo dos tokens.
    host = os.getenv("DATABRICKS_HOST", "").rstrip("/")
    token = os.getenv("DATABRICKS_TOKEN", "")

    if not host.startswith("https://") or not token:
        raise RuntimeError(
            "Credenciais de acesso ao Databricks não configuradas."
        )

    url_base = (
        f"{host}/api/2.0/fs/directories"
        f"{PASTA_CONTROLE}/"
    )

    nomes_arquivos = []
    proxima_pagina = None

    while True:
        url = url_base

        if proxima_pagina:
            url += "?" + urlencode({
                "page_token": proxima_pagina
            })

        requisicao = Request(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json"
            },
            method="GET"
        )

        try:
            with urlopen(requisicao, timeout=30) as resposta:
                dados = json.load(resposta)

        except HTTPError as erro:
            raise RuntimeError(
                f"Falha ao listar arquivos. HTTP {erro.code}."
            ) from None

        except (URLError, TimeoutError, ValueError):
            raise RuntimeError(
                "Falha ao consultar os arquivos do Databricks."
            ) from None

        if not isinstance(dados, dict):
            raise RuntimeError("Resposta inválida do Databricks.")

        for arquivo in dados.get("contents", []):
            if (
                not arquivo.get("is_directory", False)
                and arquivo.get("name", "").endswith(".enc")
            ):
                nomes_arquivos.append(arquivo["name"])

        proxima_pagina = dados.get("next_page_token")

        if not proxima_pagina:
            break

    return nomes_arquivos

def carregar_manifesto_remoto():
    # Consulto o manifesto que identifica a versão ativa dos tokens OAuth no Databricks.
    host = os.getenv("DATABRICKS_HOST", "").rstrip("/")
    token = os.getenv("DATABRICKS_TOKEN", "")

    if not host.startswith("https://") or not token:
        raise RuntimeError(
            "Credenciais de acesso ao Databricks não configuradas."
        )

    url = (
        f"{host}/api/2.0/fs/files"
        f"{PASTA_CONTROLE}/manifesto_oauth.json"
    )

    requisicao = Request(
        url,
        headers={
            "Authorization": f"Bearer {token}"
        },
        method="GET"
    )

    try:
        with urlopen(requisicao, timeout=30) as resposta:
            conteudo = resposta.read()

    except HTTPError as erro:
        if erro.code == 404:
            raise FileNotFoundError(
                "Manifesto OAuth ainda não encontrado no Databricks."
            ) from None

        raise RuntimeError(
            f"Falha ao consultar manifesto OAuth. HTTP {erro.code}."
        ) from None

    except (URLError, TimeoutError):
        raise RuntimeError(
            "Falha de conexão ao consultar manifesto OAuth."
        ) from None

    # Valido a estrutura recebida antes de permitir que outra etapa utilize a versão indicada.
    try:
        manifesto = json.loads(conteudo.decode("utf-8"))
        identificar_versao_ativa(manifesto)

    except (ValueError, UnicodeDecodeError, TypeError):
        raise RuntimeError(
            "Manifesto OAuth remoto inválido."
        ) from None

    return manifesto

def salvar_manifesto_versionado(manifesto):
    # Valido os metadados antes de prepara a publicação de uma nova versão.
    conteudo = serializar_manifesto(manifesto)
    nome_versao = identificar_versao_ativa(manifesto)

    identificador = (
        nome_versao
        .removeprefix("oauth_")
        .removesuffix(".enc")
    )

    nome_manifesto = f"manifesto_{identificador}.json"

    host = os.getenv("DATABRICKS_HOST", "").rstrip("/")
    token = os.getenv("DATABRICKS_TOKEN", "")

    if not host.startswith("https://") or not token:
        raise RuntimeError(
            "Credenciais de acesso ao Databricks não configuradas."
        )

    url = (
        f"{host}/api/2.0/fs/files"
        f"{PASTA_CONTROLE}/{nome_manifesto}"
        "?overwrite=false"
    )

    requisicao = Request(
        url,
        data=conteudo,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        },
        method="PUT"
    )

    try:
        with urlopen(requisicao, timeout=30) as resposta:
            if resposta.status != 204:
                raise RuntimeError(
                    "Publicação do manifesto não confirmada."
                )

    except HTTPError as erro:
        raise RuntimeError(
            f"Falha ao publicar manifesto. HTTP {erro.code}."
        ) from None

    except (URLError, TimeoutError):
        raise RuntimeError(
            "Falha de conexão ao publicar manifesto OAuth."
        ) from None

    return nome_manifesto

def carregar_manifesto_versionado(nome_manifesto):
    # Valido o nome antes de consultar o Databricks para impedir o acesso a caminhos não autorizados.
    padrao = (
        r"manifesto_(\d{8}T\d{12}Z_[0-9a-f]{16})\.json"
    )

    if not isinstance(nome_manifesto, str):
        raise ValueError("Nome do manifesto inválido.")

    correspondencia = re.fullmatch(padrao, nome_manifesto)

    if not correspondencia:
        raise ValueError("Nome do manifesto inválido.")

    # Identifico o arquivo OAuth que deve estar associado ao manifesto solicitado.
    identificador = correspondencia.group(1)
    nome_token_esperado = f"oauth_{identificador}.enc"

    host = os.getenv("DATABRICKS_HOST", "").rstrip("/")
    token = os.getenv("DATABRICKS_TOKEN", "")

    if not host.startswith("https://") or not token:
        raise RuntimeError(
            "Credenciais de acesso ao Databricks não configuradas."
        )

    url = (
        f"{host}/api/2.0/fs/files"
        f"{PASTA_CONTROLE}/{nome_manifesto}"
    )

    requisicao = Request(
        url,
        headers={
            "Authorization": f"Bearer {token}"
        },
        method="GET"
    )

    try:
        with urlopen(requisicao, timeout=30) as resposta:
            conteudo = resposta.read()

    except HTTPError as erro:
        if erro.code == 404:
            raise FileNotFoundError(
                "Manifesto versionado não encontrado."
            ) from None

        raise RuntimeError(
            f"Falha ao consultar manifesto. HTTP {erro.code}."
        ) from None

    except (URLError, TimeoutError):
        raise RuntimeError(
            "Falha de conexão ao consultar manifesto."
        ) from None

    # Verifico os metadados e confirmo que o manifesto referencia a versão correspondente ao seu nome.
    try:
        manifesto = json.loads(conteudo.decode("utf-8"))

        serializar_manifesto(manifesto)

        if identificar_versao_ativa(manifesto) != nome_token_esperado:
            raise ValueError(
                "O manifesto referencia outra versão OAuth."
            )

    except (ValueError, UnicodeDecodeError, TypeError):
        raise RuntimeError(
            "Manifesto versionado inválido."
        ) from None

    return manifesto

def salvar_registro_confirmacao(confirmacao):
    # Valido os campos antes de preparar o registro que será armazenado no Databricks.
    if (
        not isinstance(confirmacao, dict)
        or set(confirmacao) != {"revisao", "manifesto"}
    ):
        raise ValueError("Registro de confirmação inválido.")

    registro = preparar_confirmacao(
        confirmacao["manifesto"],
        confirmacao["revisao"]
    )

    # Utilizo o número da revisão para criar um arquivo independente das confirmações anteriores.
    nome_arquivo = (
        f"confirmacao_{registro['revisao']:012d}.json"
    )

    conteudo = json.dumps(
        registro,
        ensure_ascii=False,
        sort_keys=True
    ).encode("utf-8")

    host = os.getenv("DATABRICKS_HOST", "").rstrip("/")
    token = os.getenv("DATABRICKS_TOKEN", "")

    if not host.startswith("https://") or not token:
        raise RuntimeError(
            "Credenciais de acesso ao Databricks não configuradas."
        )

    url = (
        f"{host}/api/2.0/fs/files"
        f"{PASTA_CONTROLE}/{nome_arquivo}"
        "?overwrite=false"
    )

    requisicao = Request(
        url,
        data=conteudo,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        },
        method="PUT"
    )

    try:
        with urlopen(requisicao, timeout=30) as resposta:
            if resposta.status != 204:
                raise RuntimeError(
                    "Gravação da confirmação não confirmada."
                )

    except HTTPError as erro:
        raise RuntimeError(
            f"Falha ao salvar confirmação OAuth. HTTP {erro.code}."
        ) from None

    except (URLError, TimeoutError):
        raise RuntimeError(
            "Falha de conexão ao salvar confirmação OAuth."
        ) from None

    return nome_arquivo

def carregar_registro_confirmacao(revisao):
    # Aceito somente revisões compatíveis com o padrão de nomes definido para as confirmações.
    if (
        type(revisao) is not int
        or not 1 <= revisao <= 999999999999
    ):
        raise ValueError("Número de revisão inválido.")

    nome_arquivo = f"confirmacao_{revisao:012d}.json"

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

    requisicao = Request(
        url,
        headers={"Authorization": f"Bearer {token}"},
        method="GET"
    )

    try:
        with urlopen(requisicao, timeout=30) as resposta:
            conteudo = resposta.read()

    except HTTPError as erro:
        if erro.code == 404:
            raise FileNotFoundError(
                "Registro de confirmação OAuth não encontrado."
            ) from None

        raise RuntimeError(
            f"Falha ao consultar confirmação OAuth. HTTP {erro.code}."
        ) from None

    except (URLError, TimeoutError):
        raise RuntimeError(
            "Falha de conexão ao consultar confirmação OAuth."
        ) from None

    # Valido o conteúdo recebido e confirmo que a revisão corresponde ao arquivo solicitado.
    try:
        dados = json.loads(conteudo.decode("utf-8"))

        if (
            not isinstance(dados, dict)
            or set(dados) != {"revisao", "manifesto"}
        ):
            raise ValueError("Estrutura da confirmação inválida.")

        registro = preparar_confirmacao(
            dados["manifesto"],
            dados["revisao"]
        )

        if registro["revisao"] != revisao:
            raise ValueError("Revisão da confirmação divergente.")

    except (ValueError, UnicodeDecodeError, TypeError):
        raise RuntimeError(
            "Registro de confirmação OAuth inválido."
        ) from None

    return registro

def listar_revisoes_confirmadas():
    # Consulto o diretório de controle para descobrir quais revisões OAuth estão armazenadas.
    host = os.getenv("DATABRICKS_HOST", "").rstrip("/")
    token = os.getenv("DATABRICKS_TOKEN", "")

    if not host.startswith("https://") or not token:
        raise RuntimeError(
            "Credenciais do Databricks não configuradas."
        )

    url_base = (
        f"{host}/api/2.0/fs/directories"
        f"{PASTA_CONTROLE}/"
    )

    revisoes = set()
    proxima_pagina = None

    while True:
        url = url_base

        if proxima_pagina:
            url += "?" + urlencode({
                "page_token": proxima_pagina
            })

        requisicao = Request(
            url,
            headers={"Authorization": f"Bearer {token}"},
            method="GET"
        )

        try:
            with urlopen(requisicao, timeout=30) as resposta:
                dados = json.load(resposta)

        except HTTPError as erro:
            raise RuntimeError(
                f"Falha ao listar confirmações. HTTP {erro.code}."
            ) from None

        except (URLError, TimeoutError, ValueError):
            raise RuntimeError(
                "Falha ao consultar confirmações OAuth."
            ) from None

        if (
            not isinstance(dados, dict)
            or not isinstance(dados.get("contents", []), list)
        ):
            raise RuntimeError(
                "Resposta inválida do Databricks."
            )

        for arquivo in dados.get("contents", []):
            if not isinstance(arquivo, dict):
                raise RuntimeError("Entrada inválida no diretório.")

            if arquivo.get("is_directory", False):
                continue

            nome = arquivo.get("name", "")

            if not isinstance(nome, str):
                raise RuntimeError("Nome de arquivo inválido.")

            correspondencia = re.fullmatch(
                r"confirmacao_(\d{12})\.json",
                nome
            )

            if correspondencia:
                revisao = int(correspondencia.group(1))

                if revisao < 1 or revisao in revisoes:
                    raise RuntimeError(
                        "Revisão OAuth inválida ou duplicada."
                    )

                revisoes.add(revisao)

        proxima_pagina = dados.get("next_page_token")

        if not proxima_pagina:
            break

        if not isinstance(proxima_pagina, str):
            raise RuntimeError(
                "Paginação inválida do Databricks."
            )
    # Retorno as revisões confirmadas em ordem crescente.
    return sorted(revisoes)

def listar_nomes_controle_oauth():
    # Consulto todos os arquivos de controle sem acessar seus conteúdos.
    host = os.getenv("DATABRICKS_HOST", "").rstrip("/")
    token = os.getenv("DATABRICKS_TOKEN", "")

    if not host.startswith("https://") or not token:
        raise RuntimeError(
            "Credenciais do Databricks não configuradas."
        )

    url_base = (
        f"{host}/api/2.0/fs/directories"
        f"{PASTA_CONTROLE}/"
    )

    nomes = set()
    proxima_pagina = None
    paginas_visitadas = set()

    while True:
        url = url_base

        if proxima_pagina:
            if proxima_pagina in paginas_visitadas:
                raise RuntimeError("Paginação OAuth repetida.")

            paginas_visitadas.add(proxima_pagina)

            url += "?" + urlencode({
                "page_token": proxima_pagina
            })

        requisicao = Request(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json"
            },
            method="GET"
        )

        try:
            with urlopen(requisicao, timeout=30) as resposta:
                dados = json.load(resposta)

        except HTTPError as erro:
            raise RuntimeError(
                f"Falha ao listar controle OAuth. HTTP {erro.code}."
            ) from None

        except (URLError, TimeoutError, ValueError):
            raise RuntimeError(
                "Falha ao consultar controle OAuth."
            ) from None

        if (
            not isinstance(dados, dict)
            or not isinstance(dados.get("contents"), list)
        ):
            raise RuntimeError(
                "Resposta inválida do diretório OAuth."
            )

        for entrada in dados["contents"]:
            if not isinstance(entrada, dict):
                raise RuntimeError("Entrada OAuth inválida.")

            # Rejeito subdiretórios e nomes inesperados no controle OAuth.
            nome = entrada.get("name")

            if (
                entrada.get("is_directory", False)
                or not isinstance(nome, str)
                or not nome
                or "/" in nome
                or nome in nomes
            ):
                raise RuntimeError(
                    "Estrutura do diretório OAuth inesperada."
                )

            nomes.add(nome)

        proxima_pagina = dados.get("next_page_token")

        if proxima_pagina is None:
            break

        if (
            not isinstance(proxima_pagina, str)
            or not proxima_pagina
        ):
            raise RuntimeError("Paginação OAuth inválida.")

    return sorted(nomes)

    # Retorno as revisões em ordem crescente. A validação do conteúdo será realizada depois.
    return sorted(revisoes)
