
import re

from datetime import datetime, timezone
from secrets import token_hex


PADRAO_VERSAO = re.compile(
    r"^oauth_\d{8}T\d{12}Z_[0-9a-f]{16}\.enc$"
)


def gerar_nome_versao():
    # Identifico cada atualização com a data em UTC e um identificador aleatório para evitar colisões.
    momento = datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%S%fZ"
    )

    identificador = token_hex(8)

    return f"oauth_{momento}_{identificador}.enc"


def identificar_ultima_versao(nomes_arquivos):
    # Considero somente arquivos que seguem o padrão de versionamento definido para os tokens OAuth.
    versoes_validas = [
        nome
        for nome in nomes_arquivos
        if PADRAO_VERSAO.fullmatch(nome)
    ]

    if not versoes_validas:
        raise FileNotFoundError(
            "Nenhuma versão válida dos tokens foi encontrada."
        )

    # Como utilizo o formato UTC no nome, consigo identificar a versão mais recente pela ordenação.
    return max(versoes_validas)
