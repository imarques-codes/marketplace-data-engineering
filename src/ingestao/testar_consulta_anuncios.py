
import requests

from src.autenticacao.gerenciador_tokens import obter_token_acesso


URL_USUARIO = "https://api.mercadolibre.com/users/me"


def executar():
    try:
        # Recupero um token válido utilizando o gerenciador de autenticação que já desenvolvi.
        token_acesso = obter_token_acesso()

        cabecalhos = {
            "Authorization": f"Bearer {token_acesso}",
            "Accept": "application/json",
        }

        # Consulto a conta autenticada para obter o identificador necessário na pesquisa de anúncios.
        resposta_usuario = requests.get(
            URL_USUARIO,
            headers=cabecalhos,
            timeout=(5, 30)
        )

        resposta_usuario.raise_for_status()

        dados_usuario = resposta_usuario.json()
        identificador_usuario = dados_usuario.get("id")

        if not identificador_usuario:
            raise ValueError("Identificador do usuário não encontrado.")

        print("Conta autenticada consultada com sucesso.")

        # Verifico se a conta possui anúncios publicados, limitando a consulta inicial a cinco resultados.
        url_anuncios = (
            f"https://api.mercadolibre.com/users/"
            f"{identificador_usuario}/items/search"
        )

        resposta_anuncios = requests.get(
            url_anuncios,
            headers=cabecalhos,
            params={"limit": 5},
            timeout=(5, 30)
        )

        resposta_anuncios.raise_for_status()

        dados_anuncios = resposta_anuncios.json()

        anuncios = dados_anuncios.get("results")
        paginacao = dados_anuncios.get("paging", {})

        if not isinstance(anuncios, list):
            raise ValueError("Estrutura da resposta de anúncios inválida.")

        print("Consulta de anúncios executada com sucesso.")
        print(f"Total de anúncios: {paginacao.get('total')}")
        print(f"Anúncios recebidos nesta consulta: {len(anuncios)}")

        if not anuncios:
            print("Nenhum anúncio encontrado nesta conta.")
        else:
            print("Identificadores dos anúncios:")
            for anuncio in anuncios:
                print(anuncio)

    except requests.HTTPError as erro:
        codigo = erro.response.status_code
        print(f"Consulta recusada pela API. HTTP {codigo}")

    except requests.RequestException:
        print("Falha de comunicação com a API do Mercado Livre.")

    except (ValueError, RuntimeError, OSError) as erro:
        print(f"Falha no teste de consulta: {erro}")


if __name__ == "__main__":
    executar()
