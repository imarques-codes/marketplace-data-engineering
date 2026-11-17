
import re


PADRAO_MANIFESTO = re.compile(
    r"^manifesto_\d{8}T\d{12}Z_[0-9a-f]{16}\.json$"
)


def preparar_confirmacao(nome_manifesto, revisao):
    # Valido a referência antes de confirmar qual manifesto poderá ser utilizado.
    if (
        not isinstance(nome_manifesto, str)
        or not PADRAO_MANIFESTO.fullmatch(nome_manifesto)
    ):
        raise ValueError("Nome do manifesto inválido.")

    if type(revisao) is not int or revisao < 1:
        raise ValueError("Número de revisão inválido.")

    return {
        "revisao": revisao,
        "manifesto": nome_manifesto
    }


def identificar_manifesto_ativo(confirmacoes):
    # Utilizo somente registros válidos e rejeito revisões duplicadas para evitar ambiguidades.
    if not isinstance(confirmacoes, list) or not confirmacoes:
        raise ValueError("Nenhuma confirmação OAuth encontrada.")

    revisoes = set()

    for confirmacao in confirmacoes:
        if (
            not isinstance(confirmacao, dict)
            or set(confirmacao) != {"revisao", "manifesto"}
        ):
            raise ValueError("Registro de confirmação inválido.")

        registro = preparar_confirmacao(
            confirmacao["manifesto"],
            confirmacao["revisao"]
        )

        revisao = registro["revisao"]

        if revisao in revisoes:
            raise ValueError("Revisão OAuth duplicada.")

        revisoes.add(revisao)

    # Considero ativa a maior revisão confirmada, independentemente da data do arquivo.
    registro_ativo = max(
        confirmacoes,
        key=lambda registro: registro["revisao"]
    )

    return registro_ativo["manifesto"]
