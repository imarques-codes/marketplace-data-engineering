"""Transporte compartilhado pelas consultas de leitura do Mercado Livre."""

import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from time import sleep

from requests.exceptions import RequestException, Timeout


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
    """A resposta do Mercado Livre não corresponde ao contrato da consulta."""


def _espera_retry_after(valor):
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

    if segundos <= MAX_ESPERA_RETRY_AFTER:
        return segundos
    return None


def _requisitar(cliente_http, caminho, cabecalhos, parametros):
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

    # A exceção original pode guardar URL, cabeçalhos e corpo HTTP.
    raise ErroConsultaMercadoLivre(mensagem)


def obter_json(caminho, token_acesso, *, cliente_http, parametros=None):
    """Usa um cliente compatível com Session.get que preserve o cabeçalho Authorization."""
    if not isinstance(token_acesso, str) or not re.fullmatch(
        r"[A-Za-z0-9._~+/\-]+=*", token_acesso
    ):
        raise ValueError("Access Token ausente ou inválido.")

    cabecalhos = {"Authorization": f"Bearer {token_acesso}", "Accept": "application/json"}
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

    if codigo != 200:
        mensagem = MENSAGENS_HTTP.get(codigo, "Resposta HTTP inesperada do Mercado Livre.")
        raise ErroConsultaMercadoLivre(mensagem, codigo_http=codigo)

    try:
        conteudo = resposta.json()
    except ValueError:
        conteudo = None

    if not isinstance(conteudo, dict):
        raise RespostaInvalidaMercadoLivre("JSON inválido ou em formato inesperado na resposta.")
    return conteudo
