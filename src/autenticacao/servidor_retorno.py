
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


ENDERECO_LOCAL = "127.0.0.1"
PORTA_SERVIDOR = 8765


class ManipuladorRequisicoes(BaseHTTPRequestHandler):

    def do_GET(self):
        caminho = urlsplit(self.path).path

        # Disponibilizo uma rota para verificar se o servidor está respondendo.
        if caminho != "/saude":
            self.send_error(404, "Rota nao encontrada")
            return

        conteudo = "Servidor local funcionando.".encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(conteudo)))
        self.end_headers()

        self.wfile.write(conteudo)

    def log_message(self, formato, *argumentos):
        # Evito registrar URLs que futuramente poderão conter códigos OAuth.
        pass


def executar():
    # Mantenho o servidor acessível apenas pela interface local.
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
