import json

from datetime import datetime, timezone, timedelta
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

def serializar_manifesto(manifesto):
    # Permito somente os metadados necessários para controlar a versão ativa do OAuth.
    campos_permitidos = {
        "versao_ativa",
        "versao_anterior",
        "confirmado_em_utc"
    }

    if not isinstance(manifesto, dict):
        raise ValueError("Manifesto OAuth inválido.")

    if set(manifesto) != campos_permitidos:
        raise ValueError(
            "O manifesto possui campos ausentes ou não permitidos."
        )

    nome_ativo = identificar_versao_ativa(manifesto)
    nome_anterior = manifesto["versao_anterior"]

    if nome_anterior is not None:
        if (
            not isinstance(nome_anterior, str)
            or not PADRAO_VERSAO.fullmatch(nome_anterior)
            or nome_anterior == nome_ativo
        ):
            raise ValueError("Versão anterior inválida.")

    # Verifico se a confirmação possui uma data UTC válida.
    data_texto = manifesto["confirmado_em_utc"]

    if not isinstance(data_texto, str):
        raise ValueError("Data de confirmação inválida.")

    try:
        data_confirmacao = datetime.fromisoformat(data_texto)
    except ValueError:
        raise ValueError("Data de confirmação inválida.") from None

    if data_confirmacao.utcoffset() != timedelta(0):
        raise ValueError("A confirmação deve utilizar UTC.")

    # Converto apenas os metadados validados para JSON.
    return json.dumps(
        manifesto,
        ensure_ascii=False,
        sort_keys=True
    ).encode("utf-8")

