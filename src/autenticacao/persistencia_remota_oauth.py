
from src.autenticacao.versoes_tokens import PADRAO_VERSAO
from src.autenticacao.confirmacao_oauth import PADRAO_MANIFESTO
from src.autenticacao.preparar_atualizacao_oauth import (
    preparar_atualizacao_oauth
)
from src.autenticacao.publicar_atualizacao_oauth import (
    publicar_atualizacao_oauth
)


def criar_persistencia_remota(referencia_esperada, chave):
    # Valido a referência utilizada para preparar a próxima versão dos tokens OAuth.
    campos_esperados = {
        "revisao",
        "manifesto",
        "arquivo_token"
    }

    if (
        not isinstance(referencia_esperada, dict)
        or set(referencia_esperada) != campos_esperados
    ):
        raise ValueError("Referência OAuth inválida.")

    revisao_atual = referencia_esperada["revisao"]
    nome_manifesto = referencia_esperada["manifesto"]
    nome_token = referencia_esperada["arquivo_token"]

    if (
        type(revisao_atual) is not int
        or not 1 <= revisao_atual < 999999999999
    ):
        raise ValueError("Revisão OAuth inválida.")

    if (
        not isinstance(nome_manifesto, str)
        or not PADRAO_MANIFESTO.fullmatch(nome_manifesto)
        or not isinstance(nome_token, str)
        or not PADRAO_VERSAO.fullmatch(nome_token)
    ):
        raise ValueError("Arquivos OAuth inválidos.")

    if not chave:
        raise ValueError("Chave de criptografia não configurada.")

    def persistir_tokens(dados_token):
        # Preparo os novos arquivos com a revisão seguinte e a referência da versão anterior.
        atualizacao = preparar_atualizacao_oauth(
            dados_token=dados_token,
            chave=chave,
            revisao=revisao_atual + 1,
            versao_anterior=nome_token
        )

        # Publico a atualização e retorno somente os metadados confirmados.
        return publicar_atualizacao_oauth(atualizacao)

    return persistir_tokens
