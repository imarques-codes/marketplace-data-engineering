
from src.autenticacao.criptografia_tokens import criptografar_tokens
from src.autenticacao.versoes_tokens import gerar_nome_versao
from src.autenticacao.manifesto_oauth import preparar_manifesto
from src.autenticacao.confirmacao_oauth import preparar_confirmacao


def preparar_atualizacao_oauth(
    dados_token,
    chave,
    revisao,
    versao_anterior=None
):
    # Valido as credenciais recebidas antes de preparar qualquer arquivo para o armazenamento remoto.
    if not isinstance(dados_token, dict):
        raise ValueError("Dados OAuth inválidos.")

    for campo in ("access_token", "refresh_token"):
        valor = dados_token.get(campo)

        if not isinstance(valor, str) or not valor.strip():
            raise ValueError(
                f"Campo obrigatório ausente: {campo}."
            )

    if type(revisao) is not int or not 1 <= revisao <= 999999999999:
        raise ValueError("Revisão OAuth inválida.")

    # Criptografo os tokens antes de preparar os metadados que serão publicados separadamente.
    conteudo_criptografado = criptografar_tokens(
        dados_token,
        chave
    )

    nome_token = gerar_nome_versao()

    manifesto = preparar_manifesto(
        nome_token,
        versao_anterior
    )

    identificador = (
        nome_token
        .removeprefix("oauth_")
        .removesuffix(".enc")
    )

    nome_manifesto = f"manifesto_{identificador}.json"

    confirmacao = preparar_confirmacao(
        nome_manifesto,
        revisao
    )

    # Retorno os elementos preparados em memória.
    # A publicação no Databricks será feita depois.
    return {
        "arquivo_token": nome_token,
        "conteudo_criptografado": conteudo_criptografado,
        "manifesto": manifesto,
        "confirmacao": confirmacao
    }
