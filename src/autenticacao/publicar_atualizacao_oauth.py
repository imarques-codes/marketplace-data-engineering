
from hmac import compare_digest

from src.autenticacao.armazenamento_tokens_databricks import (
    salvar_arquivo_criptografado,
    carregar_arquivo_criptografado,
    salvar_manifesto_versionado,
    carregar_manifesto_versionado,
    salvar_registro_confirmacao,
    carregar_registro_confirmacao
)

from src.autenticacao.versoes_tokens import PADRAO_VERSAO
from src.autenticacao.manifesto_oauth import serializar_manifesto
from src.autenticacao.confirmacao_oauth import preparar_confirmacao


def publicar_atualizacao_oauth(atualizacao):
    # Valido todas as referências antes de realizar qualquer operação no armazenamento remoto.
    campos_esperados = {
        "arquivo_token",
        "conteudo_criptografado",
        "manifesto",
        "confirmacao"
    }

    if (
        not isinstance(atualizacao, dict)
        or set(atualizacao) != campos_esperados
    ):
        raise ValueError("Atualização OAuth inválida.")

    nome_token = atualizacao["arquivo_token"]
    conteudo = atualizacao["conteudo_criptografado"]
    manifesto = atualizacao["manifesto"]
    confirmacao = atualizacao["confirmacao"]

    if (
        not isinstance(nome_token, str)
        or not PADRAO_VERSAO.fullmatch(nome_token)
        or not isinstance(conteudo, bytes)
        or not conteudo
    ):
        raise ValueError("Arquivo OAuth inválido.")

    serializar_manifesto(manifesto)

    if manifesto["versao_ativa"] != nome_token:
        raise ValueError("Manifesto não corresponde ao token.")

    if (
        not isinstance(confirmacao, dict)
        or set(confirmacao) != {"revisao", "manifesto"}
    ):
        raise ValueError("Confirmação OAuth inválida.")

    registro = preparar_confirmacao(
        confirmacao["manifesto"],
        confirmacao["revisao"]
    )

    identificador = (
        nome_token
        .removeprefix("oauth_")
        .removesuffix(".enc")
    )

    nome_manifesto_esperado = (
        f"manifesto_{identificador}.json"
    )

    if registro["manifesto"] != nome_manifesto_esperado:
        raise ValueError("Confirmação não corresponde ao manifesto.")

    # Tento armazenar a nova versão criptografada.
    # Se perder a resposta, verifico o arquivo remoto antes de decidir se a gravação foi concluída.
    try:
        salvar_arquivo_criptografado(nome_token, conteudo)
    except RuntimeError:
        # Não repito o upload automaticamente.
        # A gravação pode ter sido concluída no servidor.
        pass

    try:
        conteudo_remoto = carregar_arquivo_criptografado(
            nome_token
        )
    except (RuntimeError, FileNotFoundError):
        raise RuntimeError(
            "Não foi possível confirmar o armazenamento OAuth. "
            "A publicação foi interrompida."
        ) from None

    if (
        not isinstance(conteudo_remoto, bytes)
        or not compare_digest(conteudo_remoto, conteudo)
    ):
        raise RuntimeError(
            "O arquivo OAuth remoto não corresponde "
            "ao conteúdo criptografado esperado."
        )

    # Publico o manifesto e verifico sua existência mesmo quando a resposta da gravação é perdida.
    try:
        nome_manifesto = salvar_manifesto_versionado(manifesto)
    except RuntimeError:
        nome_manifesto = nome_manifesto_esperado

    if nome_manifesto != nome_manifesto_esperado:
        raise RuntimeError("Nome do manifesto divergente.")

    try:
        manifesto_remoto = carregar_manifesto_versionado(
            nome_manifesto
        )
    except (RuntimeError, FileNotFoundError):
        raise RuntimeError(
            "Não foi possível confirmar o manifesto remoto. "
            "A publicação foi interrompida."
        ) from None

    if manifesto_remoto != manifesto:
        raise RuntimeError(
            "O manifesto remoto não corresponde ao esperado."
        )

    # Registro a confirmação somente depois de validar o token criptografado e seu manifesto.
    nome_confirmacao_esperado = (
        f"confirmacao_{registro['revisao']:012d}.json"
    )

    try:
        nome_confirmacao = salvar_registro_confirmacao(registro)
    except RuntimeError:
        nome_confirmacao = nome_confirmacao_esperado

    if nome_confirmacao != nome_confirmacao_esperado:
        raise RuntimeError(
            "Nome do registro de confirmação divergente."
        )

    try:
        confirmacao_remota = carregar_registro_confirmacao(
            registro["revisao"]
        )
    except (RuntimeError, FileNotFoundError):
        raise RuntimeError(
            "Não foi possível confirmar a revisão OAuth remota. "
            "A publicação foi interrompida."
        ) from None

    if confirmacao_remota != registro:
        raise RuntimeError(
            "A confirmação remota não corresponde ao esperado."
        )

    # Retorno somente metadados, sem expor credenciais.
    return {
        "revisao": registro["revisao"],
        "arquivo_token": nome_token,
        "manifesto": nome_manifesto,
        "confirmacao": nome_confirmacao
    }
