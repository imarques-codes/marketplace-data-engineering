"""Eu executo uma sonda controlada do ranking de uma categoria do Mercado Livre Brasil."""

from collections import Counter
from datetime import datetime, timedelta, timezone
import http.client
import json
import logging
import os
import re
from pathlib import Path
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener, install_opener

import requests
from requests.adapters import HTTPAdapter
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

from src.autenticacao.armazenamento_tokens_databricks import (
    carregar_arquivo_criptografado,
    carregar_manifesto_versionado,
    carregar_registro_confirmacao,
    listar_revisoes_confirmadas,
)
from src.autenticacao.criptografia_tokens import descriptografar_tokens
from src.autenticacao.manifesto_oauth import identificar_versao_ativa
from src.ingestao.consultar_rankings_mercado import (
    ErroRankingMercadoLivre,
    consultar_ranking_categoria,
    salvar_snapshot_ranking,
)

REPOSITORIO = "imarques-codes/marketplace-data-engineering"
BRANCH = "refs/heads/feature/historico-rankings-mlb"
WORKFLOW = f"{REPOSITORIO}/.github/workflows/testar_api_precos_leitura.yml@{BRANCH}"
AUTORIZACAO = "AUTORIZO_SNAPSHOT_RANKINGS_MLB_V1"
CATEGORIA = "MLB432825"
URL_PERMITIDA = f"https://api.mercadolibre.com/highlights/MLB/category/{CATEGORIA}"
MARGEM = timedelta(minutes=10)
TIPOS = ("ITEM", "PRODUCT", "USER_PRODUCT")


class _LeituraDatabricks(HTTPRedirectHandler):
    """Eu restrinjo o urllib a GETs HTTPS para o workspace configurado."""

    def __init__(self, host):
        self._host = host.removeprefix("https://").rstrip("/")

    def default_open(self, requisicao):
        if requisicao.type != "https" or requisicao.host != self._host or requisicao.get_method() != "GET":
            raise OSError("Operação fora do escopo de leitura.")
        return None

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _ClienteRankingUnico:
    """Eu permito um GET ao endpoint exato e proíbo redirecionamentos e retentativas."""

    def __init__(self):
        self._sessao = requests.Session()
        self._sessao.trust_env = False
        self._sessao.mount("https://", HTTPAdapter(max_retries=0))
        self._executado = False
        self.codigo_http = None

    def get(self, url, *, headers, timeout, allow_redirects):
        if self._executado or url != URL_PERMITIDA or allow_redirects is not False:
            raise ErroRankingMercadoLivre("Requisição fora do escopo autorizado.")
        if _depuracao_ativa():
            raise ErroRankingMercadoLivre("Depuração HTTP não permitida.")
        self._executado = True
        resposta = self._sessao.get(
            url, headers=headers, timeout=timeout, allow_redirects=False
        )
        codigo = getattr(resposta, "status_code", None)
        self.codigo_http = codigo if type(codigo) is int and 100 <= codigo <= 599 else None
        return resposta

    def close(self):
        self._sessao.close()


def _depuracao_ativa():
    # Eu rejeito depuração que possa revelar cabeçalhos com credenciais.
    if os.getenv("RUNNER_DEBUG") == "1" or os.getenv("SSLKEYLOGFILE"):
        return True
    conexoes = (
        http.client.HTTPConnection,
        http.client.HTTPSConnection,
        HTTPConnectionPool.ConnectionCls,
        HTTPSConnectionPool.ConnectionCls,
    )
    if any(conexao.debuglevel > 0 for conexao in conexoes):
        return True
    nomes = logging.getLogger("urllib3").manager.loggerDict
    return any(
        logger.isEnabledFor(logging.DEBUG)
        for nome, logger in tuple(nomes.items())
        if isinstance(logger, logging.Logger) and (nome == "urllib3" or nome.startswith("urllib3."))
    )


def _autorizado():
    return (
        os.getenv("GITHUB_ACTIONS") == "true"
        and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and os.getenv("GITHUB_REPOSITORY") == REPOSITORIO
        and os.getenv("GITHUB_REF") == BRANCH
        and os.getenv("GITHUB_WORKFLOW_REF") == WORKFLOW
        and os.getenv("GITHUB_RUN_ATTEMPT") == "1"
        and os.getenv("AUTORIZACAO_RANKING_MERCADO") == AUTORIZACAO
    )


def _ler_token():
    # Eu uso somente a maior revisão OAuth confirmada, sem invocar renovação ou escrita.
    revisoes = listar_revisoes_confirmadas()
    if not revisoes:
        raise RuntimeError("Nenhuma revisão confirmada.")
    confirmacao = carregar_registro_confirmacao(max(revisoes))
    manifesto = carregar_manifesto_versionado(confirmacao["manifesto"])
    arquivo = carregar_arquivo_criptografado(identificar_versao_ativa(manifesto))
    return descriptografar_tokens(arquivo, os.environ["CHAVE_CRIPTOGRAFIA_OAUTH"])


def _credencial_valida(dados, agora):
    if not isinstance(dados, dict):
        return None, "credencial_invalida"
    try:
        token = dados["access_token"]
        obtido_em = datetime.fromisoformat(dados["obtido_em"])
        duracao = dados["expires_in"]
        if isinstance(duracao, str) and duracao.isascii() and duracao.isdecimal():
            duracao = int(duracao)
        if not isinstance(token, str) or not token.strip():
            raise ValueError("Credencial inválida.")
        if obtido_em.utcoffset() is None or obtido_em > agora or type(duracao) is not int or duracao <= 0:
            raise ValueError("Validade inválida.")
        expira_em = obtido_em.astimezone(timezone.utc) + timedelta(seconds=duracao)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None, "credencial_invalida"
    if expira_em <= agora:
        return None, "token_expirado"
    if expira_em <= agora + MARGEM:
        return None, "token_proximo_do_vencimento"
    return token, None


def _resultado(situacao, codigo_http=None, resposta_compativel=None, quantidade=None, tipos=None):
    # Eu registro metadados agregados sem identificadores de produtos ou corpo da resposta.
    return {
        "recurso": "ranking_categoria",
        "categoria": CATEGORIA,
        "situacao": situacao,
        "codigo_http": codigo_http,
        "resposta_compativel": resposta_compativel,
        "quantidade_posicoes": quantidade,
        "tipos": tipos,
    }


def _executar(agora=None):
    if not _autorizado():
        return _resultado("aguardando_autorizacao")
    if _depuracao_ativa():
        return _resultado("depuracao_http_ativa")
    host = os.getenv("DATABRICKS_HOST", "")
    if (
        re.fullmatch(r"https://[a-z0-9-]+\.cloud\.databricks\.com/?", host) is None
        or not os.getenv("DATABRICKS_TOKEN")
        or not os.getenv("CHAVE_CRIPTOGRAFIA_OAUTH")
    ):
        return _resultado("configuracao_invalida")

    # Eu bloqueio redirecionamentos e proxies antes de consultar os artefatos criptografados.
    install_opener(build_opener(ProxyHandler({}), _LeituraDatabricks(host)))
    try:
        dados = _ler_token()
    except (OSError, RuntimeError):
        return _resultado("armazenamento_indisponivel")
    except (KeyError, ValueError, TypeError):
        return _resultado("credencial_invalida")

    horario = datetime.now(timezone.utc) if agora is None else agora
    token, situacao = _credencial_valida(dados, horario)
    if situacao is not None:
        return _resultado(situacao)

    cliente = _ClienteRankingUnico()
    try:
        ranking = consultar_ranking_categoria(CATEGORIA, token, cliente_http=cliente, agora=horario)
    except ErroRankingMercadoLivre as erro:
        codigo = erro.codigo_http if erro.codigo_http is not None else cliente.codigo_http
        situacao = {
            401: "autenticacao_recusada",
            403: "acesso_negado",
            404: "ranking_indisponivel",
            429: "limite_atingido",
            200: "resposta_incompativel",
        }.get(codigo, "consulta_indisponivel")
        return _resultado(situacao, codigo, False if codigo == 200 else None)
    finally:
        cliente.close()

    tipos = Counter(posicao.tipo for posicao in ranking.posicoes)
    contagens = {tipo: tipos[tipo] for tipo in TIPOS}
    workspace = os.getenv("GITHUB_WORKSPACE", "")
    if not workspace or not Path(workspace).is_absolute():
        return _resultado("configuracao_invalida", 200, True, len(ranking.posicoes), contagens)

    try:
        # Eu salvo apenas o ranking normalizado no diretório temporário de artefatos do runner.
        salvar_snapshot_ranking(ranking, diretorio=Path(workspace) / "artefatos_rankings")
    except (OSError, ValueError, TypeError):
        # Eu retenho o diagnóstico da API sem declarar persistência concluída quando o arquivo falha.
        return _resultado("persistencia_indisponivel", 200, True, len(ranking.posicoes), contagens)

    return _resultado(
        "resposta_validada", 200, True, len(ranking.posicoes), contagens
    )


def main():
    """Eu apresento somente um relatório sanitizado e retorno erro em consultas inconclusivas."""
    try:
        resultado = _executar()
    except Exception:
        resultado = _resultado("falha_validacao")
    print(json.dumps(resultado, ensure_ascii=False))
    return 0 if resultado["situacao"] == "resposta_validada" else 1


if __name__ == "__main__":
    raise SystemExit(main())
