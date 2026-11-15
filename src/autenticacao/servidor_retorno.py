
import json
import os
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from src.autenticacao.seguranca_oauth import validar_estado


DIRETORIO_RAIZ = Path(__file__).resolve().parents[2]

ARQUIVO_SESSAO = DIRETORIO_RAIZ / "dados" / "privado" / "oauth_pendente.json"
ARQUIVO_RETORNO = DIRETORIO_RAIZ / "dados" / "privado" / "oauth_retorno.json"

ENDERECO_LOCAL = "127.0.0.1"
PORTA_SERVIDOR = 8765
VALIDADE_SESSAO_MINUTOS = 10


def validar_sessao(parametros):
    # Recupero a tentativa de autorização iniciada anteriormente.
    if not ARQUIVO_SESSAO.is_file():
        raise ValueError("Nenhuma autorização pendente foi encontrada.")

    sessao = json.loads(ARQUIVO_SESSAO.read_text(encoding="utf-8"))

    estado_recebido = parametros.get("state", [])

    if len(estado_recebido) != 1:
        raise ValueError("O estado OAuth está ausente ou duplicado.")

    # Verifico se o retorno pertence à mesma tentativa de autorização.
    if not validar_estado(estado_recebido[0], sessao["estado"]):
        raise ValueError("O estado OAuth não corresponde ao esperado.")

    data_criacao = datetime.fromisoformat(sessao["criado_em"])
    agora = datetime.now(timezone.utc)

    if data_criacao.tzinfo is None:
        raise ValueError("Data da sessão inválida.")

    if not (
        data_criacao <= agora <=
        data_criacao + timedelta(minutes=VALIDADE_SESSAO_MINUTOS)
    ):
        raise ValueError("A sessão OAuth expirou.")

    return sessao


class ManipuladorRequisicoes(BaseHTTPRequestHandler):

    def responder(self, codigo_http, mensagem):
        conteudo = mensagem.encode("utf-8")

        self.send_response(codigo_http)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(conteudo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

        self.wfile.write(conteudo)

    def do_GET(self):
        endereco = urlsplit(self.path)

        if endereco.path == "/saude":
            self.responder(200, "Servidor local funcionando.")
            return

        if endereco.path == "/oauth/retorno":
            self.receber_autorizacao(endereco.query)
            return

        self.responder(404, "Rota não encontrada.")

    def receber_autorizacao(self, consulta):
        try:
            # Valido os parâmetros recebidos antes de aceitar qualquer código.
            parametros = parse_qs(
                consulta,
                keep_blank_values=True,
                max_num_fields=10
            )

            sessao = validar_sessao(parametros)

            if "error" in parametros:
                self.responder(400, "A autorização não foi concedida.")
                return

            codigos = parametros.get("code", [])

            if len(codigos) != 1 or not 1 <= len(codigos[0]) <= 512:
                raise ValueError("Código de autorização ausente ou inválido.")

            # Preservo o código e o verificador apenas para a próxima troca por token.
            dados_retorno = {
                "codigo": codigos[0],
                "verificador": sessao["verificador"],
                "uri_retorno": sessao["uri_retorno"],
                "recebido_em": datetime.now(timezone.utc).isoformat(),
            }

            # Impedo que um retorno posterior sobrescreva uma autorização recebida.
            descritor = os.open(
                ARQUIVO_RETORNO,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o600
            )

            with os.fdopen(descritor, "w", encoding="utf-8") as arquivo:
                json.dump(dados_retorno, arquivo, indent=4)

            ARQUIVO_SESSAO.unlink()

            print("Retorno OAuth recebido e validado.")

            self.responder(
                200,
                "Autorização recebida. A troca por token ainda está pendente."
            )

        except FileExistsError:
            self.responder(409, "Já existe uma autorização recebida.")

        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            self.responder(400, "Retorno OAuth inválido ou expirado.")

        except OSError:
            self.responder(500, "Falha interna ao processar a autorização.")

    def log_message(self, formato, *argumentos):
        # Evito registrar URLs que possam conter códigos de autorização.
        pass


def executar():
    servidor = ThreadingHTTPServer(
        (ENDERECO_LOCAL, PORTA_SERVIDOR),
        ManipuladorRequisicoes
    )

    print(f"Servidor iniciado em http://{ENDERECO_LOCAL}:{PORTA_SERVIDOR}")

    try:
        servidor.serve_forever()

    except KeyboardInterrupt:
        print("Servidor interrompido.")

    finally:
        servidor.server_close()


if __name__ == "__main__":
    executar()
