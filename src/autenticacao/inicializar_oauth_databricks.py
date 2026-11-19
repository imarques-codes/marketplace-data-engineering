
import json
from uuid import uuid4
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

    # Reservo exclusivamente a inicialização antes de gravar qualquer arquivo OAuth. Não sobrescrevo reservas existentes.
    caminho_reserva = (
        f"{PASTA_CONTROLE}/reserva_inicializacao.lock"
    )

    identificador_reserva = uuid4().hex.encode("ascii")

    try:
        cliente.files.upload(
            caminho_reserva,
            BytesIO(identificador_reserva),
            overwrite=False,
            use_parallel=False
        )
    except Exception:
        # Não repito a operação: a resposta pode ter sido perdida.
        raise RuntimeError(
            "Não foi possível confirmar a reserva OAuth. "
            "Verifique o estado remoto antes de nova tentativa."
        ) from None

    # Confiro se a reserva realmente pertence a esta execução.
    try:
        resposta = cliente.files.download(caminho_reserva)

        if resposta.contents is None:
            raise RuntimeError("Reserva sem conteúdo.")

        with resposta.contents as arquivo:
            conteudo_reserva = arquivo.read()

    except Exception:
        raise RuntimeError(
            "Não foi possível verificar a reserva OAuth."
        ) from None

    if not compare_digest(
        conteudo_reserva,
        identificador_reserva
    ):
        raise RuntimeError(
            "Reserva OAuth pertence a outra execução."
        )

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

def diagnosticar_inicializacao(cliente):
    # Examino somente os nomes dos arquivos remotos.
    # Não leio tokens nem modifico o armazenamento.
    entradas = list(
        cliente.files.list_directory_contents(PASTA_CONTROLE)
    )

    nomes = []

    for entrada in entradas:
        nome = (
            getattr(entrada, "name", None)
            or (
                getattr(entrada, "path", "") or ""
            ).rstrip("/").split("/")[-1]
        )

        nomes.append(nome)

    if not nomes:
        return "NAO_INICIADA"

    reserva = "reserva_inicializacao.lock" in nomes

    tokens = [
        nome for nome in nomes
        if PADRAO_VERSAO.fullmatch(nome)
    ]

    manifestos = [
        nome for nome in nomes
        if nome.startswith("manifesto_")
        and nome.endswith(".json")
    ]

    confirmacao = (
        "confirmacao_000000000001.json" in nomes
    )

    if (
        reserva
        and len(tokens) == 1
        and len(manifestos) == 1
        and confirmacao
        and len(nomes) == 4
    ):
        identificador = (
            tokens[0]
            .removeprefix("oauth_")
            .removesuffix(".enc")
        )

        manifesto_esperado = (
            f"manifesto_{identificador}.json"
        )

        if manifestos[0] == manifesto_esperado:
            return "ESTRUTURA_PRESENTE_VALIDACAO_PENDENTE"

    return "INVESTIGACAO_MANUAL"


def validar_conteudo_inicializacao(cliente, chave):
    from cryptography.fernet import Fernet

    # Bloqueio a validação quando a estrutura OAuth está incompleta ou inesperada.
    estado = diagnosticar_inicializacao(cliente)

    if estado != "ESTRUTURA_PRESENTE_VALIDACAO_PENDENTE":
        raise RuntimeError(
            "Estrutura OAuth incompleta ou inesperada. "
            "Investigacao manual necessaria."
        )

    entradas = list(
        cliente.files.list_directory_contents(PASTA_CONTROLE)
    )

    nomes = [
        (
            getattr(entrada, "name", None)
            or (getattr(entrada, "path", "") or "")
            .rstrip("/")
            .split("/")[-1]
        )
        for entrada in entradas
    ]

    nome_token = next(
        nome for nome in nomes
        if PADRAO_VERSAO.fullmatch(nome)
    )

    identificador = (
        nome_token.removeprefix("oauth_").removesuffix(".enc")
    )

    nome_manifesto = f"manifesto_{identificador}.json"
    nome_confirmacao = "confirmacao_000000000001.json"

    def ler_arquivo(nome):
        caminho = f"{PASTA_CONTROLE}/{nome}"
        resposta = cliente.files.download(caminho)

        if resposta.contents is None:
            raise RuntimeError("Arquivo remoto sem conteudo.")

        with resposta.contents as arquivo:
            return arquivo.read()

    try:
        reserva = ler_arquivo("reserva_inicializacao.lock")
        token_criptografado = ler_arquivo(nome_token)
        manifesto_bytes = ler_arquivo(nome_manifesto)
        confirmacao_bytes = ler_arquivo(nome_confirmacao)

        if not reserva or not token_criptografado:
            raise ValueError("Arquivo obrigatorio vazio.")

        manifesto = json.loads(manifesto_bytes.decode("utf-8"))
        confirmacao = json.loads(confirmacao_bytes.decode("utf-8"))

        # Verifico se o manifesto aponta para o token correto e não possui versão anterior.
        if (
            not isinstance(manifesto, dict)
            or manifesto.get("versao_ativa") != nome_token
            or manifesto.get("versao_anterior") is not None
        ):
            raise ValueError("Manifesto inconsistente.")

        # Confirmo que o registro pertence à revisão inicial e referencia o manifesto esperado.
        if (
            not isinstance(confirmacao, dict)
            or confirmacao.get("revisao") != 1
            or confirmacao.get("manifesto") != nome_manifesto
        ):
            raise ValueError("Confirmacao inconsistente.")

        chave_bytes = (
            chave.encode("ascii")
            if isinstance(chave, str)
            else chave
        )

        # Valido a autenticidade do token criptografado antes de verificar seus campos.
        dados_bytes = Fernet(chave_bytes).decrypt(
            token_criptografado
        )

        dados = json.loads(dados_bytes.decode("utf-8"))

        if not isinstance(dados, dict):
            raise ValueError("Dados OAuth invalidos.")

        for campo in ("access_token", "refresh_token", "obtido_em"):
            if not isinstance(dados.get(campo), str) or not dados[campo]:
                raise ValueError("Estrutura OAuth invalida.")

        if (
            not isinstance(dados.get("expires_in"), int)
            or isinstance(dados["expires_in"], bool)
            or dados["expires_in"] <= 0
        ):
            raise ValueError("Expiracao OAuth invalida.")

    except Exception:
        # Preservo os arquivos e bloqueio a operação sem expor dados sensíveis.
        raise RuntimeError(
            "Integridade da revisao OAuth nao confirmada. "
            "Arquivos preservados para investigacao manual."
        ) from None

    return "REVISAO_INICIAL_VALIDADA"

def publicar_e_validar_revisao_inicial(
    cliente,
    atualizacao,
    chave,
    *,
    confirmar=False
):
    # Exijo autorização explícita antes de iniciar qualquer publicação.
    if confirmar is not True:
        raise RuntimeError(
            "Publicação OAuth não autorizada."
        )

    # Publico a revisão inicial e verifico os arquivos gravados.
    resultado = publicar_revisao_inicial(
        cliente,
        atualizacao,
        confirmar=True
    )

    # Releio a revisão publicada e valido sua integridade criptográfica.
    validacao = validar_conteudo_inicializacao(
        cliente,
        chave
    )

    if validacao != "REVISAO_INICIAL_VALIDADA":
        raise RuntimeError(
            "Integridade OAuth não confirmada. "
            "Arquivos preservados para investigação manual."
        )

    return {
        **resultado,
        "validacao": validacao
    }


if __name__ == "__main__":
    simular_inicializacao()