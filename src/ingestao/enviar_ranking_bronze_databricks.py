"""Eu envio um snapshot comprovado à Bronze do Databricks sem sobrescrita."""

import hashlib
import http.client
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from src.ingestao.preparar_rankings_medallion import validar_snapshot

REPOSITORIO = "imarques-codes/marketplace-data-engineering"
BRANCH = "refs/heads/feature/rankings-bronze-databricks"
WORKFLOW = f"{REPOSITORIO}/.github/workflows/testar_api_precos_leitura.yml@{BRANCH}"
AUTORIZACAO = "AUTORIZO_ENVIO_BRONZE_RANKINGS_V1"
HOST = "https://dbc-17616f0d-1422.cloud.databricks.com"
NOME = "ranking_MLB432825_20261208_170426_294609.json"
SHA256_ESPERADO = "12b5595feaa8a2842c2c389eb08f3f58b37786f5f20a7deb3672c2ce01874959"
VOLUME = "/Volumes/marketplace/bronze/arquivos_brutos/mercado_livre/rankings"
URL_DIRETORIO = f"{HOST}/api/2.0/fs/directories{VOLUME}/"
URL_ARQUIVO = f"{HOST}/api/2.0/fs/files{VOLUME}/{NOME}"
URL_ESCRITA = f"{URL_ARQUIVO}?overwrite=false"
LIMITE_BYTES = 65536


class _SemRedirecionamento(HTTPRedirectHandler):
    """Eu rejeito redirecionamentos para impedir o encaminhamento de credenciais."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _execucao_autorizada():
    # Eu exijo a branch, a primeira tentativa e a autorização manual específica.
    return (
        os.getenv("GITHUB_ACTIONS") == "true"
        and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and os.getenv("GITHUB_REPOSITORY") == REPOSITORIO
        and os.getenv("GITHUB_REF") == BRANCH
        and os.getenv("GITHUB_WORKFLOW_REF") == WORKFLOW
        and os.getenv("GITHUB_RUN_ATTEMPT") == "1"
        and os.getenv("AUTORIZACAO_ENVIO_RANKING") == AUTORIZACAO
    )


def _seguro_para_rede():
    # Eu bloqueio depuração HTTP e uso somente o workspace previamente aprovado.
    return (
        os.getenv("DATABRICKS_HOST", "").rstrip("/") == HOST
        and bool(os.getenv("DATABRICKS_TOKEN"))
        and os.getenv("RUNNER_DEBUG") != "1"
        and not os.getenv("SSLKEYLOGFILE")
        and http.client.HTTPConnection.debuglevel == 0
    )


def _ler_snapshot():
    # Eu recupero exclusivamente o arquivo original da execução previamente validada.
    workspace = os.getenv("GITHUB_WORKSPACE", "")
    if not workspace or not Path(workspace).is_absolute():
        raise ValueError("Workspace de execução inválido.")
    raiz = Path(workspace).resolve()
    arquivo = raiz / "snapshot_entrada" / NOME
    if arquivo.is_symlink() or not arquivo.is_file():
        raise ValueError("Snapshot de origem ausente ou inválido.")
    with arquivo.open("rb") as origem:
        conteudo = origem.read(LIMITE_BYTES + 1)
    if hashlib.sha256(conteudo).hexdigest() != SHA256_ESPERADO:
        raise ValueError("Assinatura do snapshot diferente da amostra validada.")
    validado = validar_snapshot(conteudo, NOME)
    if validado["quantidade_registros"] != 20 or validado["snapshot_sha256"] != SHA256_ESPERADO:
        raise ValueError("Snapshot fora do contrato aprovado.")
    return conteudo


def _enviar_requisicao(cliente, metodo, url, token, conteudo=None):
    # Eu não retorno conteúdo de erros HTTP nem exibo credenciais no diagnóstico.
    cabecalhos = {"Authorization": f"Bearer {token}", "Accept": "application/octet-stream"}
    if metodo == "PUT":
        cabecalhos["Content-Type"] = "application/octet-stream"
    requisicao = Request(url, data=conteudo, headers=cabecalhos, method=metodo)
    try:
        with cliente.open(requisicao, timeout=30) as resposta:
            codigo = resposta.status
            dados = resposta.read(LIMITE_BYTES + 1) if metodo == "GET" else b""
            return codigo, dados
    except HTTPError as erro:
        return erro.code, None
    except (URLError, OSError, TimeoutError):
        return None, None


def _resultado(situacao, codigo_http=None):
    return {
        "recurso": "ranking_bronze_databricks",
        "situacao": situacao,
        "categoria": "MLB432825",
        "quantidade_posicoes": 20 if situacao in ("enviado_verificado", "ja_existia_identico") else None,
        "codigo_http": codigo_http,
        "snapshot_sha256": SHA256_ESPERADO if situacao in ("enviado_verificado", "ja_existia_identico") else None,
    }


def enviar_snapshot(conteudo, token, *, cliente):
    """Eu verifico o arquivo remoto e escrevo somente quando não existe."""
    if not isinstance(conteudo, bytes) or hashlib.sha256(conteudo).hexdigest() != SHA256_ESPERADO:
        return _resultado("snapshot_invalido")
    if not isinstance(token, str) or not token.strip():
        return _resultado("configuracao_invalida")
    codigo, remoto = _enviar_requisicao(cliente, "GET", URL_ARQUIVO, token)
    if codigo == 200:
        return _resultado("ja_existia_identico", 200) if remoto == conteudo else _resultado("arquivo_existente_divergente", 200)
    if codigo != 404:
        return _resultado("consulta_remota_indisponivel", codigo)

    codigo, _ = _enviar_requisicao(cliente, "PUT", URL_DIRETORIO, token, b"")
    if codigo != 204:
        return _resultado("diretorio_indisponivel", codigo)
    codigo, _ = _enviar_requisicao(cliente, "PUT", URL_ESCRITA, token, conteudo)
    if codigo != 204:
        return _resultado("envio_nao_confirmado", codigo)
    codigo, confirmado = _enviar_requisicao(cliente, "GET", URL_ARQUIVO, token)
    if codigo != 200 or confirmado != conteudo:
        return _resultado("verificacao_remota_incompativel", codigo)
    return _resultado("enviado_verificado", 204)


def _executar():
    if not _execucao_autorizada():
        return _resultado("aguardando_autorizacao")
    if not _seguro_para_rede():
        return _resultado("configuracao_invalida")
    try:
        conteudo = _ler_snapshot()
    except (ValueError, OSError):
        return _resultado("snapshot_invalido")
    cliente = build_opener(ProxyHandler({}), _SemRedirecionamento())
    return enviar_snapshot(conteudo, os.environ["DATABRICKS_TOKEN"], cliente=cliente)


def main():
    """Eu registro apenas metadados sanitizados e falho em resultados inconclusivos."""
    try:
        resultado = _executar()
    except Exception:
        resultado = _resultado("falha_controlada")
    print(json.dumps(resultado, ensure_ascii=False))
    return 0 if resultado["situacao"] in ("enviado_verificado", "ja_existia_identico") else 1


if __name__ == "__main__":
    raise SystemExit(main())
