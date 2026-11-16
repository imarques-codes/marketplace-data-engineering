
import requests

from src.autenticacao.gerenciador_tokens import obter_token_acesso


URL_TENDENCIAS = "https://api.mercadolibre.com/trends/MLB"


def executar():
    try:
        # Recupero um token válido para consultar as tendências de busca do Mercado Livre.
        token_acesso = obter_token_acesso()

        cabecalhos = {
            "Authorization": f"Bearer {token_acesso}",
            "Accept": "application/json",
        }

        resposta = requests.get(
            URL_TENDENCIAS,
            headers=cabecalhos,
            timeout=(5, 30)
        )

        resposta.raise_for_status()

        tendencias = resposta.json()

        # Verifico a estrutura antes de utilizar os dados.
        if not isinstance(tendencias, list):
            raise ValueError("Resposta de tendências inválida.")

        print("Consulta de tendências realizada com sucesso.")
        print(f"Tendências recebidas: {len(tendencias)}")

        print("Amostra de tendências:")

        for tendencia in tendencias[:5]:
            print(tendencia.get("keyword"))

    except requests.HTTPError as erro:
        print(f"Consulta recusada. HTTP {erro.response.status_code}")

    except requests.RequestException:
        print("Falha de comunicação com a API.")

    except (ValueError, RuntimeError, OSError) as erro:
        print(f"Falha no teste: {erro}")


if __name__ == "__main__":
    executar()
