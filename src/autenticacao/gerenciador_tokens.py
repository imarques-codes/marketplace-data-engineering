
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from dotenv import dotenv_values
from filelock import FileLock, Timeout


DIRETORIO_RAIZ = Path(__file__).resolve().parents[2]

ARQUIVO_CONFIGURACAO = DIRETORIO_RAIZ / ".env"
ARQUIVO_TOKEN = DIRETORIO_RAIZ / "dados" / "privado" / "token_oauth.json"

URL_TOKEN = "https://api.mercadolibre.com/oauth/token"
MARGEM_RENOVACAO = timedelta(minutes=5)


def carregar_tokens():
    # Recupero os tokens já armazenados, sem expor seus valores.
    if not ARQUIVO_TOKEN.is_file():
        raise FileNotFoundError("Arquivo de tokens não encontrado.")

    with ARQUIVO_TOKEN.open("r", encoding="utf-8") as arquivo:
        dados_token = json.load(arquivo)

    if not isinstance(dados_token, dict):
        raise ValueError("Estrutura do arquivo de tokens inválida.")

    for campo in ("access_token", "refresh_token"):
        if not isinstance(dados_token.get(campo), str) or not dados_token[campo]:
            raise ValueError(f"Campo obrigatório ausente: {campo}")

    return dados_token


def precisa_renovar(dados_token):
    # Calculo a validade a partir do momento em que o token foi obtido.
    try:
        data_obtencao = datetime.fromisoformat(dados_token["obtido_em"])
        validade_segundos = int(dados_token["expires_in"])

    except (KeyError, TypeError, ValueError):
        raise ValueError("Metadados de validade do token inválidos.") from None

    if data_obtencao.tzinfo is None or validade_segundos <= 0:
        raise ValueError("Data ou duração do token inválida.")

    data_expiracao = (
        data_obtencao.astimezone(timezone.utc)
        + timedelta(seconds=validade_segundos)
    )

    return datetime.now(timezone.utc) >= data_expiracao - MARGEM_RENOVACAO


def salvar_tokens(dados_token):
    # Gravo os novos tokens em um arquivo temporário antes da substituição.
    caminho_temporario = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=ARQUIVO_TOKEN.parent,
            prefix="token_",
            suffix=".tmp",
            delete=False
        ) as arquivo:
            caminho_temporario = Path(arquivo.name)

            json.dump(dados_token, arquivo, ensure_ascii=False, indent=2)
            arquivo.flush()
            os.fsync(arquivo.fileno())

        # Substituo o arquivo anterior somente após concluir a escrita.
        os.replace(caminho_temporario, ARQUIVO_TOKEN)

    finally:
        if caminho_temporario is not None:
            caminho_temporario.unlink(missing_ok=True)

def renovar_token(dados_token, persistir_tokens=None):
    # Mantenho a gravação local como padrão e permito utilizar outro armazenamento na execução em nuvem.
    if persistir_tokens is None:
        persistir_tokens = salvar_tokens

    if not callable(persistir_tokens):
        raise ValueError("Função de persistência OAuth inválida.")

    # Priorizo as variáveis de ambiente e mantenho o arquivo .env como alternativa no ambiente local.
    configuracoes = dotenv_values(ARQUIVO_CONFIGURACAO)

    id_aplicacao = (
        os.getenv("MERCADO_LIVRE_ID_APLICACAO")
        or configuracoes.get("MERCADO_LIVRE_ID_APLICACAO")
    )

    segredo_aplicacao = (
        os.getenv("MERCADO_LIVRE_SEGREDO_APLICACAO")
        or configuracoes.get("MERCADO_LIVRE_SEGREDO_APLICACAO")
    )


    if not id_aplicacao or not segredo_aplicacao:
        raise ValueError("Credenciais da aplicação não configuradas.")

    parametros = {
        "grant_type": "refresh_token",
        "client_id": id_aplicacao,
        "client_secret": segredo_aplicacao,
        "refresh_token": dados_token["refresh_token"],
    }

    # Realizo uma única tentativa, pois o Refresh Token só pode ser utilizado uma vez.
    try:
        resposta = requests.post(
            URL_TOKEN,
            data=parametros,
            headers={"Accept": "application/json"},
            timeout=(5, 20)
        )

        resposta.raise_for_status()

    except requests.HTTPError as erro:
        codigo = (
            erro.response.status_code
            if erro.response is not None else "desconhecido"
        )

        raise RuntimeError(
            f"Renovação recusada pela API. HTTP {codigo}."
        ) from None

    except requests.RequestException:
        raise RuntimeError(
            "Falha de comunicação na renovação. "
            "Não repita imediatamente a operação."
        ) from None

    try:
        novos_tokens = resposta.json()

    except ValueError:
        raise RuntimeError(
            "A API retornou uma resposta de token inválida."
        ) from None

    # Confirmo que recebi as duas credenciais antes de substituir o arquivo.
    if not isinstance(novos_tokens, dict):
        raise ValueError("Resposta OAuth em formato inesperado.")

    for campo in ("access_token", "refresh_token"):
        if not isinstance(novos_tokens.get(campo), str) or not novos_tokens[campo]:
            raise ValueError(f"Resposta OAuth sem o campo {campo}.")

    try:
        if int(novos_tokens["expires_in"]) <= 0:
            raise ValueError

    except (KeyError, TypeError, ValueError):
        raise ValueError("Validade do novo token inválida.") from None

    novos_tokens["obtido_em"] = datetime.now(timezone.utc).isoformat()

    # Persisto as duas credenciais antes de considerar a renovação concluída.
    persistir_tokens(novos_tokens)

    print("Access Token renovado com sucesso.")
    print("Novo Refresh Token armazenado.")

    return novos_tokens["access_token"]


def obter_token_acesso():
    # Bloqueio o arquivo para evitar renovações simultâneas.
    bloqueio = FileLock(f"{ARQUIVO_TOKEN}.lock", timeout=15)

    try:
        with bloqueio:
            dados_token = carregar_tokens()

            if precisa_renovar(dados_token):
                return renovar_token(dados_token)

            print("Access Token ainda válido. Renovação não necessária.")

            return dados_token["access_token"]

    except Timeout:
        raise RuntimeError(
            "Outro processo está utilizando o gerenciador de tokens."
        ) from None


def executar():
    try:
        obter_token_acesso()
        print("Gerenciamento de tokens validado com sucesso.")

    except (OSError, ValueError, RuntimeError) as erro:
        print(f"Falha no gerenciamento de tokens: {erro}")


if __name__ == "__main__":
    executar()
