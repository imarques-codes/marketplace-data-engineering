
import json

from cryptography.fernet import Fernet, InvalidToken


def criptografar_tokens(dados_token, chave):
    # Protejo os dados OAuth antes de armazená-los em um ambiente persistente na nuvem.
    if not isinstance(dados_token, dict):
        raise ValueError("Os dados dos tokens devem ser um dicionário.")

    conteudo = json.dumps(
        dados_token,
        ensure_ascii=False
    ).encode("utf-8")

    return Fernet(chave).encrypt(conteudo)


def descriptografar_tokens(dados_criptografados, chave):
    # Recupero os dados protegidos somente quando preciso utilizá-los na autenticação OAuth.
    try:
        conteudo = Fernet(chave).decrypt(
            dados_criptografados
        )

    except InvalidToken:
        raise ValueError(
            "Não foi possível descriptografar os tokens."
        ) from None

    try:
        dados_token = json.loads(
            conteudo.decode("utf-8")
        )

    except (ValueError, UnicodeDecodeError):
        raise ValueError(
            "O conteúdo descriptografado é inválido."
        ) from None

    if not isinstance(dados_token, dict):
        raise ValueError(
            "A estrutura dos tokens é inválida."
        )

    return dados_token
