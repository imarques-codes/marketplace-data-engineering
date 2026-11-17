
import argparse
import subprocess
import os
from pathlib import Path

pasta_projeto = Path(__file__).resolve().parents[2]
perfil_databricks = "dbc-17616f0d-1422"

pasta_volume = (
    "dbfs:/Volumes/marketplace/bronze/"
    "arquivos_brutos/mercado_livre"
)

recursos = ["categorias", "tendencias"]


def executar_cli(argumentos):
    comando = ["databricks", *argumentos]

    if os.getenv("GITHUB_ACTIONS") == "true":
        # Na nuvem, utilizo as credenciais fornecidas pelo GitHub Actions, sem depender do perfil local.
        if not os.getenv("DATABRICKS_HOST") or not os.getenv("DATABRICKS_TOKEN"):
            raise RuntimeError(
                "Credenciais do Databricks não configuradas na nuvem."
            )
    else:
        # No meu computador, mantenho o perfil que já utilizo durante o desenvolvimento.
        comando.extend(["--profile", perfil_databricks])

    resultado = subprocess.run(
        comando,
        capture_output=True,
        text=True,
        check=True
    )

    return resultado.stdout


def consultar_arquivos_remotos(caminho):
    # Consulto o Volume para identificar os arquivos que já foram enviados em execuções anteriores.
    resultado = executar_cli(["fs", "ls", caminho])

    return {
        linha.strip().rstrip("/").split("/")[-1]
        for linha in resultado.splitlines()
        if linha.strip()
    }


def sincronizar_arquivos(enviar=False):
    # Comparo os arquivos locais com o Volume e só realizo transferências quando o envio estiver autorizado.
    for recurso in recursos:
        pasta_local = (
            pasta_projeto
            / "dados"
            / "brutos"
            / "mercado_livre"
            / recurso
        )

        caminho_remoto = f"{pasta_volume}/{recurso}"

        if not pasta_local.is_dir():
            raise FileNotFoundError(
                f"Pasta local não encontrada: {pasta_local}"
            )

        arquivos_remotos = consultar_arquivos_remotos(
            caminho_remoto
        )

        arquivos_locais = sorted(pasta_local.glob("*.json"))

        print(f"\nRecurso: {recurso}")

        for arquivo in arquivos_locais:
            if arquivo.name in arquivos_remotos:
                print(f"Já existe no Volume: {arquivo.name}")
                continue

            if not enviar:
                print(f"Pendente de envio: {arquivo.name}")
                continue

            destino = f"{caminho_remoto}/{arquivo.name}"

            # Envio apenas o arquivo que ainda não existe no Volume, preservando seu nome e sua rastreabilidade.
            executar_cli([
                "fs",
                "cp",
                str(arquivo),
                destino
            ])

            print(f"Arquivo enviado: {arquivo.name}")


if __name__ == "__main__":
    argumentos = argparse.ArgumentParser()

    argumentos.add_argument(
        "--enviar",
        action="store_true",
        help="Envia os arquivos pendentes ao Databricks"
    )

    opcoes = argumentos.parse_args()

    sincronizar_arquivos(enviar=opcoes.enviar)
