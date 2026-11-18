
import json
from pathlib import Path

from databricks.sdk import WorkspaceClient
from dotenv import dotenv_values
from io import BytesIO
from hmac import compare_digest
from src.autenticacao.versoes_tokens import PADRAO_VERSAO
from src.autenticacao.manifesto_oauth import serializar_manifesto
from src.autenticacao.confirmacao_oauth import preparar_confirmacao
from src.autenticacao.preparar_atualizacao_oauth import (
    preparar_atualizacao_oauth
)


RAIZ = Path(__file__).resolve().parents[2]

PASTA_CONTROLE = (
    "/Volumes/marketplace/bronze/arquivos_brutos/"
    "_controle_oauth"
)

PERFIL_DATABRICKS = "dbc-17616f0d-1422"


def simular_inicializacao():
    # Utilizo a autenticação local já validada.
    cliente = WorkspaceClient(
        profile=PERFIL_DATABRICKS
    )

    # Não preparo uma nova revisão se já existir qualquer arquivo no diretório de controle.
    arquivos = list(
        cliente.files.list_directory_contents(
            PASTA_CONTROLE
        )
    )

    if arquivos:
        raise RuntimeError(
            "Diretório OAuth não está vazio. "
            "Inicialização interrompida."
        )

    # Recupero a chave sem exibir seu conteúdo.
    chave = dotenv_values(
        RAIZ / ".env"
    ).get("CHAVE_CRIPTOGRAFIA_OAUTH")

    if not chave:
        raise RuntimeError(
            "Chave OAuth local não configurada."
        )

    # Carrego os tokens locais, sem consultar a API do Mercado Livre.
    caminho_tokens = (
        RAIZ / "dados" / "privado" / "token_oauth.json"
    )

    dados = json.loads(
        caminho_tokens.read_text(encoding="utf-8")
    )

    # Reutilizo a preparação existente no projeto.
    atualizacao = preparar_atualizacao_oauth(
        dados_token=dados,
        chave=chave,
        revisao=1,
        versao_anterior=None
    )

    assert atualizacao["confirmacao"]["revisao"] == 1
    assert atualizacao["manifesto"]["versao_anterior"] is None

    print("Diretório OAuth vazio: OK")
    print("Tokens locais carregados: OK")
    print("Revisão inicial 1 preparada: OK")
    print("Criptografia preparada: OK")
    print("Nenhum arquivo foi publicado no Databricks.")


if __name__ == "__main__":
    simular_inicializacao()

def publicar_revisao_inicial(cliente, atualizacao, *, confirmar=False):
    # Exijo autorização explícita para evitar publicações acidentais.
    if confirmar is not True:
        raise RuntimeError(
            "Publicação OAuth não autorizada."
        )

    # A primeira revisão só pode ser publicada quando o diretório de controle estiver vazio.
    arquivos = list(
        cliente.files.list_directory_contents(PASTA_CONTROLE)
    )

    if arquivos:
        raise RuntimeError(
            "Diretório OAuth não está vazio. "
            "Inicialização interrompida."
        )

    campos = {
        "arquivo_token",
        "conteudo_criptografado",
        "manifesto",
        "confirmacao"
    }

    if not isinstance(atualizacao, dict) or set(atualizacao) != campos:
        raise ValueError("Atualização OAuth inválida.")

    nome_token = atualizacao["arquivo_token"]
    conteudo_token = atualizacao["conteudo_criptografado"]
    manifesto = atualizacao["manifesto"]
    confirmacao = atualizacao["confirmacao"]

    if (
        not isinstance(nome_token, str)
        or not PADRAO_VERSAO.fullmatch(nome_token)
        or not isinstance(conteudo_token, bytes)
        or not conteudo_token
    ):
        raise ValueError("Arquivo OAuth inválido.")

    conteudo_manifesto = serializar_manifesto(manifesto)

    if (
        manifesto["versao_ativa"] != nome_token
        or manifesto["versao_anterior"] is not None
    ):
        raise ValueError("Manifesto inicial inválido.")

    identificador = (
        nome_token.removeprefix("oauth_").removesuffix(".enc")
    )

    nome_manifesto = f"manifesto_{identificador}.json"

    if not isinstance(confirmacao, dict):
        raise ValueError("Confirmação OAuth inválida.")

    registro = preparar_confirmacao(
        confirmacao.get("manifesto"),
        confirmacao.get("revisao")
    )

    if (
        registro != confirmacao
        or registro["revisao"] != 1
        or registro["manifesto"] != nome_manifesto
    ):
        raise ValueError("Confirmação inicial inválida.")

    nome_confirmacao = "confirmacao_000000000001.json"

    conteudo_confirmacao = json.dumps(
        registro,
        ensure_ascii=False,
        sort_keys=True
    ).encode("utf-8")

    def gravar_e_verificar(nome, conteudo):
        caminho = f"{PASTA_CONTROLE}/{nome}"

        try:
            cliente.files.upload(
                caminho,
                BytesIO(conteudo),
                overwrite=False,
                use_parallel=False
            )
        except Exception:
            # A resposta pode ter sido perdida após a gravação.
            # Não repito o upload: verifico o conteúdo remoto.
            pass

        try:
            resposta = cliente.files.download(caminho)

            if resposta.contents is None:
                raise RuntimeError("Resposta sem conteúdo.")

            with resposta.contents as arquivo:
                recuperado = arquivo.read()

        except Exception:
            raise RuntimeError(
                "Não foi possível confirmar a publicação OAuth. "
                "Inicialização interrompida."
            ) from None

        if not compare_digest(recuperado, conteudo):
            raise RuntimeError(
                "Conteúdo OAuth remoto divergente. "
                "Inicialização interrompida."
            )

    # A confirmação é publicada somente após verificar o arquivo criptografado e o manifesto.
    gravar_e_verificar(nome_token, conteudo_token)
    gravar_e_verificar(nome_manifesto, conteudo_manifesto)
    gravar_e_verificar(nome_confirmacao, conteudo_confirmacao)

    return {
        "revisao": 1,
        "arquivo_token": nome_token,
        "manifesto": nome_manifesto,
        "confirmacao": nome_confirmacao
    }
