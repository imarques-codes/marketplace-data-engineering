"""Eu preparo uma sonda única de anúncios com a credencial confirmada do Databricks."""

from datetime import datetime, timedelta, timezone
import json
import os
import re
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener, install_opener

from src.autenticacao.armazenamento_tokens_databricks import (
    carregar_arquivo_criptografado,
    carregar_manifesto_versionado,
    carregar_registro_confirmacao,
    listar_revisoes_confirmadas,
)
from src.autenticacao.criptografia_tokens import descriptografar_tokens
from src.autenticacao.manifesto_oauth import identificar_versao_ativa
from src.ingestao.validar_permissoes_mercado_livre import (
    RecursoValidacao,
    ResultadoValidacao,
    _depuracao_http_ativa,
    validar_permissao,
)


REPOSITORIO = "imarques-codes/marketplace-data-engineering"
REFERENCIA_BRANCH = "refs/heads/etapa-4-validacao-anuncios"
REFERENCIA_WORKFLOW = f"{REPOSITORIO}/.github/workflows/testar_api_precos_leitura.yml@{REFERENCIA_BRANCH}"
CONFIRMACAO_MANUAL = "AUTORIZO_SONDA_ANUNCIOS_ETAPA_4"
MARGEM_EXPIRACAO = timedelta(minutes=10)
RECURSO = RecursoValidacao.ANUNCIOS


class _LeituraDatabricks(HTTPRedirectHandler):
    """Eu permito somente GET direto ao workspace configurado, sem redirecionamentos."""

    def __init__(self, host):
        self._host = host.rstrip("/").removeprefix("https://")

    def default_open(self, requisicao):
        if requisicao.type != "https" or requisicao.host != self._host or requisicao.get_method() != "GET":
            raise OSError("Leitura do Databricks fora do escopo.")
        return None

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _execucao_autorizada():
    return (
        os.getenv("GITHUB_ACTIONS") == "true"
        and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and os.getenv("GITHUB_REPOSITORY") == REPOSITORIO
        and os.getenv("GITHUB_REF") == REFERENCIA_BRANCH
        and os.getenv("GITHUB_WORKFLOW_REF") == REFERENCIA_WORKFLOW
        and os.getenv("GITHUB_RUN_ATTEMPT") == "1"
        and os.getenv("AUTORIZACAO_SONDA_ANUNCIOS") == CONFIRMACAO_MANUAL
    )


def _ler_credencial_confirmada(chave):
    # Eu abro uma única vez o arquivo indicado pelo manifesto da última revisão confirmada.
    revisoes = listar_revisoes_confirmadas()
    if not revisoes:
        raise RuntimeError("Revisão confirmada indisponível.")

    confirmacao = carregar_registro_confirmacao(max(revisoes))
    manifesto = carregar_manifesto_versionado(confirmacao["manifesto"])
    arquivo = carregar_arquivo_criptografado(identificar_versao_ativa(manifesto))
    dados = descriptografar_tokens(arquivo, chave)
    return dados["access_token"], dados["obtido_em"], dados["expires_in"]


def _expiracao(emitido_em, duracao, agora):
    if isinstance(duracao, str) and duracao.isascii() and duracao.isdecimal():
        duracao = int(duracao)
    obtido_em = datetime.fromisoformat(emitido_em)
    if obtido_em.utcoffset() is None or obtido_em > agora or type(duracao) is not int or duracao <= 0:
        raise ValueError("Metadados de validade inválidos.")
    return obtido_em.astimezone(timezone.utc) + timedelta(seconds=duracao)


def _executar(agora=None):
    if not _execucao_autorizada():
        return ResultadoValidacao(RECURSO, "aguardando_autorizacao")

    if os.getenv("RUNNER_DEBUG") == "1" or os.getenv("SSLKEYLOGFILE") or _depuracao_http_ativa():
        return ResultadoValidacao(RECURSO, "depuracao_http_ativa")

    vendedor = os.getenv("MERCADO_LIVRE_SELLER_ID", "")
    host = os.getenv("DATABRICKS_HOST", "")
    chave = os.getenv("CHAVE_CRIPTOGRAFIA_OAUTH")
    if (
        not re.fullmatch(r"[1-9][0-9]{0,18}", vendedor)
        or not re.fullmatch(r"https://[a-z0-9-]+\.cloud\.databricks\.com/?", host)
        or not os.getenv("DATABRICKS_TOKEN")
        or not chave
    ):
        return ResultadoValidacao(RECURSO, "configuracao_invalida")

    # Eu uso um opener direto neste processo para proteger o cabeçalho de autorização do Databricks.
    install_opener(build_opener(ProxyHandler({}), _LeituraDatabricks(host)))
    try:
        token, emitido_em, duracao = _ler_credencial_confirmada(chave)
    except (OSError, RuntimeError):
        return ResultadoValidacao(RECURSO, "armazenamento_indisponivel")
    except (KeyError, TypeError, ValueError):
        return ResultadoValidacao(RECURSO, "credencial_invalida")

    agora = datetime.now(timezone.utc) if agora is None else agora
    try:
        if not isinstance(token, str) or not token.strip():
            raise ValueError("Token de acesso inválido.")
        expira_em = _expiracao(emitido_em, duracao, agora)
    except (TypeError, ValueError, OverflowError):
        return ResultadoValidacao(RECURSO, "credencial_invalida")

    # Eu exijo mais de dez minutos restantes para evitar iniciar a consulta no limite da validade.
    if expira_em <= agora:
        return ResultadoValidacao(RECURSO, "token_expirado")
    if expira_em <= agora + MARGEM_EXPIRACAO:
        return ResultadoValidacao(RECURSO, "token_proximo_do_vencimento")

    return validar_permissao(RECURSO, int(vendedor), token_acesso=token, autorizacao_explicita=True)


def main():
    """Eu registro somente os quatro campos sanitizados da sonda."""
    try:
        resultado = _executar()
    except Exception:
        # Eu descarto detalhes de exceções para proteger credenciais e dados recebidos.
        resultado = ResultadoValidacao(RECURSO, "falha_validacao")
    print(json.dumps({
        "recurso": resultado.recurso,
        "situacao": resultado.situacao,
        "codigo_http": resultado.codigo_http,
        "resposta_compativel": resultado.resposta_compativel,
    }, ensure_ascii=False))
    return 0 if resultado.situacao == "resposta_validada" else 1


if __name__ == "__main__":
    raise SystemExit(main())
