from pathlib import Path
from urllib.parse import urlsplit
from dotenv import dotenv_values

DIRETORIO_RAIZ = Path(__file__).resolve().parents[1]
ARQUIVO_CONFIGURACAO = DIRETORIO_RAIZ / ".env"

VARIAVEIS_OBRIGATORIAS = (
    "MERCADO_LIVRE_ID_APLICACAO",
    "MERCADO_LIVRE_SEGREDO_APLICACAO",
    "MERCADO_LIVRE_URI_RETORNO",
)
def validar_configuracao():
    # Verifico a existência do arquivo antes de carregar as credenciais.
    if not ARQUIVO_CONFIGURACAO.is_file():
        raise FileNotFoundError("Arquivo .env não encontrado.")

    configuracoes = dotenv_values(ARQUIVO_CONFIGURACAO)

    # Confiro os campos obrigatórios sem exibir informações sensíveis.
    campos_pendentes = [
        nome
        for nome in VARIAVEIS_OBRIGATORIAS
        if not configuracoes.get(nome)
    ]

    if campos_pendentes:
        raise ValueError(
            f"Configurações pendentes: {', '.join(campos_pendentes)}"
        )

    # Valido o formato da URL utilizada no retorno da autenticação.
    uri_retorno = configuracoes["MERCADO_LIVRE_URI_RETORNO"]
    endereco = urlsplit(uri_retorno)

    if (
        endereco.scheme != "https"
        or not endereco.netloc
        or endereco.path != "/oauth/retorno"
        or endereco.query
        or endereco.fragment
    ):
        raise ValueError("URI de retorno inválida.")

    print("Arquivo de configuração localizado.")
    print("Variáveis obrigatórias preenchidas.")
    print("Formato da URI de retorno validado.")
    print("Configuração validada com sucesso.")

if __name__ == "__main__":
    try:
        validar_configuracao()

    except (FileNotFoundError, ValueError) as erro:
        print(f"Falha na configuração: {erro}")