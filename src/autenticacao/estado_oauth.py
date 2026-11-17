import os

from src.autenticacao.criptografia_tokens import descriptografar_tokens
from src.autenticacao.armazenamento_tokens_databricks import (
    listar_revisoes_confirmadas,
    carregar_registro_confirmacao,
    carregar_manifesto_versionado,
    carregar_arquivo_criptografado
)

from src.autenticacao.manifesto_oauth import (
    identificar_versao_ativa
)


def obter_referencia_oauth_ativa():
    # Consulto as revisões armazenadas para descobrir qual confirmação precisa ser verificada.
    revisoes = listar_revisoes_confirmadas()

    if not revisoes:
        raise FileNotFoundError(
            "Nenhuma confirmação OAuth foi encontrada."
        )

    revisao_ativa = max(revisoes)

    # Verifico se a confirmação aponta para um manifesto válido e correspondente.
    confirmacao = carregar_registro_confirmacao(
        revisao_ativa
    )

    manifesto = carregar_manifesto_versionado(
        confirmacao["manifesto"]
    )

    nome_token = identificar_versao_ativa(manifesto)

    # Confirmo que o arquivo criptografado existe e possui conteúdo antes de liberar a referência.
    conteudo = carregar_arquivo_criptografado(
        nome_token
    )

    if not isinstance(conteudo, bytes) or not conteudo:
        raise RuntimeError(
            "Arquivo OAuth criptografado vazio ou inválido."
        )

    # Verifico se consigo abrir o arquivo utilizando a chave configurada para a automação.
    chave = os.getenv("CHAVE_CRIPTOGRAFIA_OAUTH")

    if not chave:
        raise RuntimeError(
            "Chave de criptografia OAuth não configurada."
        )

    try:
        dados_token = descriptografar_tokens(conteudo, chave)
    except (ValueError, TypeError):
        raise RuntimeError(
            "Falha na validação criptográfica dos tokens OAuth."
        ) from None

    # Confirmo que o conteúdo possui as credenciais essenciais, sem expor seus valores nos registros.
    for campo in ("access_token", "refresh_token"):
        valor = dados_token.get(campo)

        if not isinstance(valor, str) or not valor.strip():
            raise RuntimeError(
                "Arquivo OAuth sem credenciais obrigatórias."
            )

    # Retorno somente os metadados necessários.
    # Não exponho o conteúdo dos tokens nos registros.
    return {
        "revisao": revisao_ativa,
        "manifesto": confirmacao["manifesto"],
        "arquivo_token": nome_token
    }

def validar_estado_antes_da_renovacao(referencia_esperada):
    # Verifico se a referência recebida possui os campos necessários para comparar o estado.
    campos_esperados = {
        "revisao",
        "manifesto",
        "arquivo_token"
    }

    if (
        not isinstance(referencia_esperada, dict)
        or set(referencia_esperada) != campos_esperados
    ):
        raise ValueError("Referência OAuth esperada inválida.")

    # Consulto novamente o estado remoto para evitar renovar tokens a partir de uma revisão desatualizada.
    referencia_atual = obter_referencia_oauth_ativa()

    if referencia_atual != referencia_esperada:
        raise RuntimeError(
            "O estado OAuth foi alterado por outra execução. "
            "A renovação deve ser interrompida."
        )

    revisao = referencia_atual["revisao"]

    if type(revisao) is not int or not 1 <= revisao < 999999999999:
        raise RuntimeError("Revisão OAuth inválida.")

    # Retorno o número da próxima revisão somente quando o estado remoto permanece consistente.
    return revisao + 1