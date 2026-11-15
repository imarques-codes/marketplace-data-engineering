
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import dotenv_values


DIRETORIO_RAIZ = Path(__file__).resolve().parents[2]

ARQUIVO_CONFIGURACAO = DIRETORIO_RAIZ / ".env"
DIRETORIO_PRIVADO = DIRETORIO_RAIZ / "dados" / "privado"

ARQUIVO_RETORNO = DIRETORIO_PRIVADO / "oauth_retorno.json"
ARQUIVO_TOKEN = DIRETORIO_PRIVADO / "token_oauth.json"

URL_TOKEN = "https://api.mercadolibre.com/oauth/token"


def trocar_codigo_por_token():
    # Verifico se existe uma autorização recebida e ainda não processada.
    if not ARQUIVO_RETORNO.is_file():
        raise FileNotFoundError("Nenhuma autorização OAuth foi recebida.")

    if ARQUIVO_TOKEN.exists():
        raise FileExistsError("Já existe um token salvo. Operação interrompida.")

    configuracoes = dotenv_values(ARQUIVO_CONFIGURACAO)

    id_aplicacao = configuracoes.get("MERCADO_LIVRE_ID_APLICACAO")
    segredo_aplicacao = configuracoes.get("MERCADO_LIVRE_SEGREDO_APLICACAO")
    uri_configurada = configuracoes.get("MERCADO_LIVRE_URI_RETORNO")

    if not all((id_aplicacao, segredo_aplicacao, uri_configurada)):
        raise ValueError("Credenciais OAuth incompletas.")

    dados_retorno = json.loads(
        ARQUIVO_RETORNO.read_text(encoding="utf-8")
    )

    if dados_retorno.get("uri_retorno") != uri_configurada:
        raise ValueError("A URI de retorno não corresponde à configuração.")

    # Envio o código autorizado e o verificador PKCE para obter os tokens.
    parametros = {
        "grant_type": "authorization_code",
        "client_id": id_aplicacao,
        "client_secret": segredo_aplicacao,
        "code": dados_retorno["codigo"],
        "redirect_uri": uri_configurada,
        "code_verifier": dados_retorno["verificador"],
    }

    resposta = requests.post(
        URL_TOKEN,
        data=parametros,
        headers={"Accept": "application/json"},
        timeout=(5, 20)
    )

    resposta.raise_for_status()
    dados_token = resposta.json()

    if not isinstance(dados_token, dict):
        raise ValueError("Resposta OAuth em formato inesperado.")

    if not dados_token.get("access_token"):
        raise ValueError("Access Token não encontrado na resposta.")

    if not dados_token.get("refresh_token"):
        raise ValueError("Refresh Token não encontrado na resposta.")

    # Preservo os tokens em um diretório privado, fora do versionamento Git.
    dados_token["obtido_em"] = datetime.now(timezone.utc).isoformat()

    arquivo_temporario = DIRETORIO_PRIVADO / "token_oauth.tmp"

    try:
        with open(arquivo_temporario, "x", encoding="utf-8") as arquivo:
            json.dump(dados_token, arquivo, indent=4)

        os.replace(arquivo_temporario, ARQUIVO_TOKEN)

    finally:
        arquivo_temporario.unlink(missing_ok=True)

    # Removo o código de autorização após armazenar os tokens com sucesso.
    ARQUIVO_RETORNO.unlink()

    print("Autenticação OAuth concluída com sucesso.")
    print("Access Token recebido.")
    print("Refresh Token recebido.")
    print("Tokens armazenados no diretório privado.")


if __name__ == "__main__":
    try:
        trocar_codigo_por_token()

    except requests.HTTPError as erro:
        print(f"Falha HTTP na autenticação: {erro.response.status_code}")

    except requests.RequestException:
        print("Falha de comunicação durante a autenticação.")

    except (OSError, ValueError, KeyError, TypeError) as erro:
        print(f"Falha no processamento OAuth: {erro}")
