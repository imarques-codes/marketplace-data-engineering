
import os

from src.autenticacao.controle_execucao_oauth import (
    validar_executor_oauth
)
from src.autenticacao.estado_oauth import (
    obter_referencia_oauth_ativa,
    validar_estado_antes_da_renovacao
)
from src.autenticacao.armazenamento_tokens_databricks import (
    carregar_arquivo_criptografado
)
from src.autenticacao.criptografia_tokens import (
    descriptografar_tokens
)
from src.autenticacao.persistencia_remota_oauth import (
    criar_persistencia_remota
)
from src.autenticacao.gerenciador_tokens import (
    precisa_renovar,
    renovar_token
)


def obter_token_acesso_nuvem():
    # Verifico o ambiente antes de acessar as credenciais armazenadas no Databricks.
    validar_executor_oauth()

    chave = os.getenv("CHAVE_CRIPTOGRAFIA_OAUTH")

    if not chave:
        raise RuntimeError(
            "Chave de criptografia OAuth não configurada."
        )

    # Recupero a referência confirmada e consulto o arquivo criptografado correspondente.
    referencia = obter_referencia_oauth_ativa()

    conteudo = carregar_arquivo_criptografado(
        referencia["arquivo_token"]
    )

    try:
        dados_token = descriptografar_tokens(
            conteudo,
            chave
        )
    except (ValueError, TypeError):
        raise RuntimeError(
            "Não foi possível recuperar os tokens OAuth."
        ) from None

    for campo in ("access_token", "refresh_token"):
        valor = dados_token.get(campo)

        if not isinstance(valor, str) or not valor.strip():
            raise RuntimeError(
                "Credenciais OAuth remotas inválidas."
            )

    # Evito renovar desnecessariamente um token que ainda possui tempo de validade suficiente.
    if not precisa_renovar(dados_token):
        return dados_token["access_token"]

    # Consulto novamente a referência antes da renovação para detectar alterações no estado.
    validar_estado_antes_da_renovacao(referencia)

    # Preparo a persistência criptografada que será utilizada após receber os novos tokens.
    persistir = criar_persistencia_remota(
        referencia,
        chave
    )

    # Reutilizo a renovação já implementada, sem gravar os novos tokens em arquivo local.
    return renovar_token(
        dados_token,
        persistir_tokens=persistir
    )
