"""Eu centralizo o transporte das consultas de leitura do Mercado Livre."""

import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from time import sleep

from requests.exceptions import RequestException, Timeout


# Eu concentro aqui os limites de conexão e de novas tentativas.
URL_API = "https://api.mercadolibre.com"
TIMEOUT = (5, 30)
MAX_ESPERA_RETRY_AFTER = 5
MENSAGENS_HTTP = {
    401: "Autenticação recusada pelo Mercado Livre.",
    403: "Acesso ao recurso recusado pelo Mercado Livre.",
    404: "Recurso não encontrado ou indisponível para a conta.",
    429: "Limite de requisições do Mercado Livre atingido.",
}


class ErroConsultaMercadoLivre(RuntimeError):
    def __init__(self, mensagem, codigo_http=None):
        super().__init__(mensagem)
        self.codigo_http = codigo_http


class RespostaInvalidaMercadoLivre(ErroConsultaMercadoLivre):
    """Eu sinalizo respostas que não correspondem ao contrato da consulta."""


def _espera_retry_after(valor):
    # Eu descarto valores que não representam um prazo de espera válido.
    if not isinstance(valor, str):
        return None

    valor = valor.strip()
    try:
        if valor.isascii() and valor.isdecimal():
            segundos = int(valor)
        else:
            data = parsedate_to_datetime(valor)
            if data.tzinfo is None:
                return None
            segundos = max(0, (data - datetime.now(timezone.utc)).total_seconds())
    except (ValueError, OverflowError):
        return None

    # Eu só permito a repetição quando a espera permanece dentro do limite definido.
    if segundos <= MAX_ESPERA_RETRY_AFTER:
        return segundos
    return None


def _requisitar(cliente_http, caminho, cabecalhos, parametros):
    # Eu utilizo somente GET e desativo redirecionamentos para preservar a autorização.
    try:
        return cliente_http.get(
            URL_API + caminho,
            headers=cabecalhos,
            params=parametros,
            timeout=TIMEOUT,
            allow_redirects=False,
        )
    except Timeout:
        mensagem = "Tempo limite da consulta excedido."
    except RequestException:
        mensagem = "Falha de comunicação com o Mercado Livre."

    # Eu descarto detalhes da falha de rede que poderiam revelar cabeçalhos ou credenciais.
    raise ErroConsultaMercadoLivre(mensagem)


def obter_json(
    caminho,
    token_acesso,
    *,
    cliente_http,
    parametros=None,
    formato_novo=False,
    novo_dominio=False,
    tipo_resposta=dict,
    aceitar_sem_conteudo=False,
):
    """Eu consulto a API com um cliente compatível com Session.get e token no cabeçalho."""
    # Eu rejeito tokens ausentes ou com caracteres incompatíveis com o cabeçalho HTTP.
    if not isinstance(token_acesso, str) or not re.fullmatch(
        r"[A-Za-z0-9._~+/\-]+=*", token_acesso
    ):
        raise ValueError("Access Token ausente ou inválido.")

    cabecalhos = {"Authorization": f"Bearer {token_acesso}", "Accept": "application/json"}
    if formato_novo:
        cabecalhos["x-format-new"] = "true"
    if novo_dominio:
        cabecalhos["X-New-Domain"] = "true"

    # Eu permito no máximo uma repetição controlada após um HTTP 429.
    for tentativa in range(2):
        resposta = _requisitar(cliente_http, caminho, cabecalhos, parametros)
        codigo = resposta.status_code
        if type(codigo) is not int or not 100 <= codigo <= 599:
            raise RespostaInvalidaMercadoLivre("Código HTTP inválido na resposta.")
        if codigo != 429 or tentativa == 1:
            break

        espera = _espera_retry_after(resposta.headers.get("Retry-After"))
        if espera is None:
            break
        sleep(espera)

    # Eu aceito HTTP 204 apenas quando o contrato do recurso prevê ausência de conteúdo.
    if codigo == 204 and aceitar_sem_conteudo:
        return None
    if codigo != 200:
        mensagem = MENSAGENS_HTTP.get(codigo, "Resposta HTTP inesperada do Mercado Livre.")
        raise ErroConsultaMercadoLivre(mensagem, codigo_http=codigo)

    # Eu valido o JSON sem registrar o corpo da resposta.
    try:
        conteudo = resposta.json()
    except ValueError:
        conteudo = None

    if not isinstance(conteudo, tipo_resposta):
        raise RespostaInvalidaMercadoLivre("JSON inválido ou em formato inesperado na resposta.")
    return conteudo
