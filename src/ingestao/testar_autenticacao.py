
import json
from pathlib import Path

import requests


DIRETORIO_RAIZ = Path(__file__).resolve().parents[2]
ARQUIVO_TOKEN = DIRETORIO_RAIZ / "dados" / "privado" / "token_oauth.json"

URL_USUARIO = "https://api.mercadolibre.com/users/me"


def testar_autenticacao():
    # Verifico se os tokens foram armazenados antes de consultar a API.
    if not ARQUIVO_TOKEN.is_file():
        raise FileNotFoundError("Arquivo de autenticação não encontrado.")

    dados_token = json.loads(
        ARQUIVO_TOKEN.read_text(encoding="utf-8")
    )

    token_acesso = dados_token.get("access_token")

    if not token_acesso:
        raise ValueError("Access Token não encontrado.")

    # Envio o token no cabeçalho, sem expor a credencial na URL.
    cabecalhos = {
        "Authorization": f"Bearer {token_acesso}",
        "Accept": "application/json",
    }

    resposta = requests.get(
        URL_USUARIO,
        headers=cabecalhos,
        timeout=(5, 20)
    )

    if resposta.status_code != 200:
        print(f"Requisição recusada. HTTP {resposta.status_code}")
        return

    dados_usuario = resposta.json()

    # Valido apenas a estrutura necessária para confirmar a autenticação.
    if not isinstance(dados_usuario, dict) or not dados_usuario.get("id"):
        raise ValueError("Resposta da API em formato inesperado.")

    print("Conexão autenticada realizada com sucesso.")
    print("Status HTTP: 200")
    print("Estrutura JSON validada.")
    print("Access Token aceito pela API.")


if __name__ == "__main__":
    try:
        testar_autenticacao()

    except (OSError, ValueError, json.JSONDecodeError):
        print("Falha ao carregar ou validar os dados de autenticação.")

    except requests.RequestException:
        print("Falha de comunicação com a API do Mercado Livre.")
