
from datetime import datetime, timezone

from src.autenticacao.versoes_tokens import PADRAO_VERSAO


def preparar_manifesto(nome_versao, nome_anterior=None):
    # Confirmo que o manifesto aponta somente para arquivos que seguem nosso padrão de versionamento.
    if not isinstance(nome_versao, str) or not PADRAO_VERSAO.fullmatch(nome_versao):
        raise ValueError("Nome da versão ativa inválido.")

    if nome_anterior is not None:
        if (
            not isinstance(nome_anterior, str)
            or not PADRAO_VERSAO.fullmatch(nome_anterior)
            or nome_anterior == nome_versao
        ):
            raise ValueError("Versão anterior inválida.")

    # Registro a versão que poderá ser considerada ativa depois da confirmação do armazenamento remoto.
    return {
        "versao_ativa": nome_versao,
        "versao_anterior": nome_anterior,
        "confirmado_em_utc": datetime.now(
            timezone.utc
        ).isoformat(timespec="seconds")
    }


def identificar_versao_ativa(manifesto):
    # Consulto a versão explicitamente confirmada sem escolher automaticamente o arquivo mais recente.
    if not isinstance(manifesto, dict):
        raise ValueError("Manifesto OAuth inválido.")

    nome_versao = manifesto.get("versao_ativa")

    if (
        not isinstance(nome_versao, str)
        or not PADRAO_VERSAO.fullmatch(nome_versao)
    ):
        raise ValueError("Versão ativa não identificada.")

    return nome_versao
