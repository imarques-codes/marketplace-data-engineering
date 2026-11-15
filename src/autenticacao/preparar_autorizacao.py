
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from dotenv import dotenv_values

from src.autenticacao.seguranca_oauth import (
    gerar_estado,
    gerar_verificador,
    gerar_desafio,
)


DIRETORIO_RAIZ = Path(__file__).resolve().parents[2]
ARQUIVO_CONFIGURACAO = DIRETORIO_RAIZ / ".env"
ARQUIVO_SESSAO = DIRETORIO_RAIZ / "dados" / "privado" / "oauth_pendente.json"

URL_AUTORIZACAO = "https://auth.mercadolivre.com.br/authorization"


def preparar_autorizacao():
    # Carrego apenas as configurações necessárias para iniciar a autorização.
    configuracoes = dotenv_values(ARQUIVO_CONFIGURACAO)

    id_aplicacao = configuracoes.get("MERCADO_LIVRE_ID_APLICACAO")
    uri_retorno = configuracoes.get("MERCADO_LIVRE_URI_RETORNO")

    if not id_aplicacao or not uri_retorno:
        raise ValueError("Configurações OAuth obrigatórias não encontradas.")

    endereco = urlsplit(uri_retorno)

    if (
        endereco.scheme != "https"
        or not endereco.netloc
        or endereco.path != "/oauth/retorno"
        or endereco.query
        or endereco.fragment
    ):
        raise ValueError("URI de retorno inválida.")

    # Gero novos parâmetros de segurança para cada tentativa de autenticação.
    estado = gerar_estado()
    verificador = gerar_verificador()
    desafio = gerar_desafio(verificador)

    # Preservo os valores necessários para validar o retorno do Mercado Livre.
    dados_sessao = {
        "estado": estado,
        "verificador": verificador,
        "uri_retorno": uri_retorno,
        "criado_em": datetime.now(timezone.utc).isoformat(),
    }

    ARQUIVO_SESSAO.parent.mkdir(parents=True, exist_ok=True)

    ARQUIVO_SESSAO.write_text(
        json.dumps(dados_sessao, indent=4),
        encoding="utf-8"
    )

    # Construo a URL utilizando a codificação adequada dos parâmetros.
    parametros = {
        "response_type": "code",
        "client_id": id_aplicacao,
        "redirect_uri": uri_retorno,
        "state": estado,
        "code_challenge": desafio,
        "code_challenge_method": "S256",
    }

    url = f"{URL_AUTORIZACAO}?{urlencode(parametros)}"

    print("Parâmetros OAuth gerados com sucesso.")
    print("Sessão temporária armazenada.")
    print("URL de autorização preparada.")
    print()
    print("URL de autorização:")
    print(url)


if __name__ == "__main__":
    try:
        preparar_autorizacao()

    except (OSError, ValueError) as erro:
        print(f"Falha na preparação OAuth: {erro}")
