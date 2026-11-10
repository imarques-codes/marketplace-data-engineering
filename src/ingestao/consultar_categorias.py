import requests

URL_CATEGORIAS = "https://api.mercadolibre.com/sites/MLB/categories"
TEMPO_LIMITE = 20

def consultar_categorias():
    # Consulto API e verifico se a resposta foi recebida corretamente.
    resposta = requests.get(
        URL_CATEGORIAS,
        headers={"Accept": "application/json"},
        timeout=TEMPO_LIMITE
    )

    resposta.raise_for_status()
    categorias = resposta.json()

    # Valido a estrutura antes de utilizar os dados retornados.
    if not isinstance(categorias, list):
        raise ValueError("A API retornou um formato inesperado.")

    return categorias

def executar():
    try:
        categorias = consultar_categorias()

        print(f"Categorias recebidas: {len(categorias)}")
        print("Amostra dos dados:")

        for categoria in categorias[:5]:
            print(f"{categoria.get('id')} - {categoria.get('name')}")


    except requests.RequestException as erro:
        print(f"Falha na comunicação com a API: {erro}")

    except ValueError as erro:
        print(f"Falha na validação dos dados: {erro}")

if __name__ == "__main__":
    executar()