
import os


REPOSITORIO_AUTORIZADO = (
    "imarques-codes/marketplace-data-engineering"
)

WORKFLOW_AUTORIZADO = (
    f"{REPOSITORIO_AUTORIZADO}/"
    ".github/workflows/pipeline_marketplace_diario.yml"
    "@refs/heads/main"
)


def validar_executor_oauth():
    # Permito a renovação automática somente no workflow de produção autorizado do GitHub Actions.
    ambiente_esperado = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_REPOSITORY": REPOSITORIO_AUTORIZADO,
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_WORKFLOW_REF": WORKFLOW_AUTORIZADO
    }

    for variavel, valor_esperado in ambiente_esperado.items():
        if os.getenv(variavel) != valor_esperado:
            raise RuntimeError(
                "Renovação OAuth bloqueada: "
                "executor de produção não autorizado."
            )

    # Confirmo que a execução possui um identificador fornecido pelo GitHub Actions.
    if not os.getenv("GITHUB_RUN_ID"):
        raise RuntimeError(
            "Identificador da execução OAuth não encontrado."
        )

    return True
