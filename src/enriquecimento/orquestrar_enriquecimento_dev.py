import argparse
import json
import re
import subprocess
import time
from pathlib import Path

from databricks.sdk import WorkspaceClient

from src.enriquecimento.classificar_categorias_dev import executar


RAIZ_PROJETO = Path(__file__).resolve().parents[2]

DIRETORIO_LOCAL = (
    RAIZ_PROJETO
    / "dados"
    / "experimentos"
    / "candidatos_categoria_dev"
)

DIRETORIO_REMOTO = (
    "dbfs:/Volumes/marketplace/bronze/"
    "arquivos_brutos/experimentos_categorias_dev"
)

PERFIL_DATABRICKS = "dbc-17616f0d-1422"
WAREHOUSE_ID = "7fc42efc38283848"

TABELA_DESTINO = (
    "marketplace.experimentos.candidatos_categoria_dev"
)


def validar_arquivo(caminho):
    caminho = Path(caminho).resolve()

    # Restrinjo a carga aos arquivos gerados no ambiente experimental.
    if caminho.parent != DIRETORIO_LOCAL.resolve():
        raise ValueError("Arquivo fora do diretorio experimental.")

    if not re.fullmatch(
        r"candidatos_categoria_\d{8}_\d{6}_\d{6}\.json",
        caminho.name,
    ):
        raise ValueError("Nome de arquivo experimental invalido.")

    with caminho.open(encoding="utf-8") as arquivo:
        documento = json.load(arquivo)

    registros = documento.get("dados")

    if not isinstance(registros, list) or not registros:
        raise ValueError("JSON sem candidatos validos.")

    if documento.get("quantidade_registros") != len(registros):
        raise ValueError("Quantidade de registros inconsistente.")

    chaves = []

    for registro in registros:
        if not isinstance(registro, dict):
            raise ValueError("Registro de candidato invalido.")

        campos_obrigatorios = (
            "site",
            "termo_busca",
            "termo_busca_normalizado",
            "consultado_em_utc",
            "categoria_sugerida_id",
            "categoria_sugerida_nome",
            "categoria_principal_id",
            "categoria_principal_nome",
            "origem_classificacao",
        )

        if any(
            not isinstance(registro.get(campo), str)
            or not registro[campo].strip()
            for campo in campos_obrigatorios
        ):
            raise ValueError("Campos obrigatorios incompletos.")

        ordem = registro.get("ordem_sugestao")

        if (
            registro["site"] != "MLB"
            or registro.get("status_validacao") != "PENDENTE_REVISAO"
            or registro["origem_classificacao"]
            != "MERCADO_LIVRE_DOMAIN_DISCOVERY"
            or type(ordem) is not int
            or ordem not in (1, 2, 3)
        ):
            raise ValueError("Candidato com estrutura invalida.")

        chave = (
            registro["site"],
            registro["termo_busca_normalizado"],
            registro["consultado_em_utc"],
            ordem,
        )

        chaves.append(chave)

    # Impedo que o mesmo candidato apareca duplicado na carga.
    if len(chaves) != len(set(chaves)):
        raise ValueError("Candidatos duplicados no JSON.")

    print("JSON validado:", caminho.name)
    print("Registros validos:", len(registros))

    return caminho


def executar_databricks_cli(argumentos):
    comando = [
        "databricks",
        *argumentos,
        "--profile",
        PERFIL_DATABRICKS,
    ]

    resultado = subprocess.run(
        comando,
        capture_output=True,
        text=True,
        check=True,
    )

    return resultado.stdout


def enviar_arquivo(caminho):
    destino = f"{DIRETORIO_REMOTO}/{caminho.name}"

    # Consulto o Volume antes de transferir para preservar arquivos existentes.
    arquivos_remotos = executar_databricks_cli([
        "fs",
        "ls",
        DIRETORIO_REMOTO,
    ])

    nomes_existentes = {
        linha.strip().rstrip("/").split("/")[-1]
        for linha in arquivos_remotos.splitlines()
        if linha.strip()
    }

    if caminho.name in nomes_existentes:
        print("Arquivo ja presente no Volume:", caminho.name)
        return destino

    executar_databricks_cli([
        "fs",
        "cp",
        str(caminho),
        destino,
    ])

    print("Arquivo enviado ao Volume:", caminho.name)

    return destino


def construir_merge(caminho):
    nome_arquivo = caminho.name

    # Utilizo somente o nome previamente validado, sem aceitar SQL externo.
    origem_json = (
        "/Volumes/marketplace/bronze/"
        "arquivos_brutos/experimentos_categorias_dev/"
        f"{nome_arquivo}"
    )

    return f"""
MERGE INTO {TABELA_DESTINO} AS destino

USING (
    SELECT
        candidato.site AS site,
        candidato.termo_busca AS termo_busca,
        candidato.termo_busca_normalizado AS termo_busca_normalizado,
        CAST(candidato.consultado_em_utc AS TIMESTAMP) AS consultado_em_utc,
        CAST(candidato.ordem_sugestao AS INT) AS ordem_sugestao,
        candidato.categoria_sugerida_id AS categoria_sugerida_id,
        candidato.categoria_sugerida_nome AS categoria_sugerida_nome,
        candidato.dominio_sugerido AS dominio_sugerido,
        candidato.categoria_principal_id AS categoria_principal_id,
        candidato.categoria_principal_nome AS categoria_principal_nome,
        candidato.origem_classificacao AS origem_classificacao,
        candidato.status_validacao AS status_validacao,
        candidato.motivo_validacao AS motivo_validacao

    FROM (
        SELECT EXPLODE(dados) AS candidato
        FROM read_files(
            '{origem_json}',
            format => 'json',
            multiLine => true
        )
    ) AS registros
) AS origem

ON destino.site = origem.site
AND destino.termo_busca_normalizado = origem.termo_busca_normalizado
AND destino.consultado_em_utc = origem.consultado_em_utc
AND destino.ordem_sugestao = origem.ordem_sugestao

WHEN NOT MATCHED THEN INSERT *
"""


def executar_merge(caminho):
    cliente = WorkspaceClient(
        profile=PERFIL_DATABRICKS
    )

    resultado = cliente.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID,
        statement=construir_merge(caminho),
        wait_timeout="50s",
    )

    if resultado.statement_id is None:
        raise RuntimeError("Consulta sem identificador no Databricks.")

    # Acompanho a execucao ate obter um estado final confirmado.
    for tentativa in range(60):
        estado = (
            resultado.status.state.value
            if resultado.status and resultado.status.state
            else "DESCONHECIDO"
        )

        if estado == "SUCCEEDED":
            print("MERGE concluido com sucesso.")

            linhas = (
                resultado.result.data_array
                if resultado.result is not None
                else None
            ) or []

            if linhas:
                print("Metricas do MERGE:", linhas[0])

            return

        if estado in ("FAILED", "CANCELED", "CLOSED"):
            raise RuntimeError(
                f"MERGE encerrado com estado: {estado}"
            )

        if estado not in ("PENDING", "RUNNING"):
            raise RuntimeError(
                f"Estado inesperado do MERGE: {estado}"
            )

        time.sleep(3)

        resultado = cliente.statement_execution.get_statement(
            statement_id=resultado.statement_id
        )

    raise RuntimeError(
        "Tempo de acompanhamento esgotado. "
        f"Consulte o statement {resultado.statement_id} "
        "antes de iniciar outra carga."
    )


def main():
    argumentos = argparse.ArgumentParser()

    grupo = argumentos.add_mutually_exclusive_group(
        required=True
    )

    grupo.add_argument(
        "--executar",
        action="store_true",
        help="Consulta a fila e processa um novo lote experimental.",
    )

    grupo.add_argument(
        "--arquivo",
        type=Path,
        help="Recupera a carga de um JSON experimental existente.",
    )

    opcoes = argumentos.parse_args()

    # Reutilizo o JSON existente quando preciso recuperar uma carga interrompida.
    if opcoes.arquivo is not None:
        caminho = opcoes.arquivo
    else:
        caminho = executar()

    if caminho is None:
        print("Nenhum lote para carregar.")
        return

    caminho = validar_arquivo(caminho)

    enviar_arquivo(caminho)

    executar_merge(caminho)

    print("Orquestracao experimental concluida.")


if __name__ == "__main__":
    main()
