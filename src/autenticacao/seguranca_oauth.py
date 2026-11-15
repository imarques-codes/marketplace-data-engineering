
import base64
import hashlib
import secrets


def gerar_estado():
    # Gero um identificador exclusivo para cada tentativa de autorização.
    return secrets.token_urlsafe(32)


def gerar_verificador():
    # Utilizo uma fonte criptograficamente segura para gerar o verificador PKCE.
    return secrets.token_urlsafe(64)


def gerar_desafio(verificador):
    # Aplico SHA-256 ao verificador e converto o resultado para Base64 URL-safe.
    resumo = hashlib.sha256(
        verificador.encode("ascii")
    ).digest()

    desafio = base64.urlsafe_b64encode(
        resumo
    ).rstrip(b"=").decode("ascii")

    return desafio


def validar_estado(estado_recebido, estado_esperado):
    # Comparo os identificadores sem utilizar uma comparação comum de strings.
    if not estado_recebido or not estado_esperado:
        return False

    return secrets.compare_digest(
        estado_recebido,
        estado_esperado
    )


def executar():
    estado = gerar_estado()
    verificador = gerar_verificador()
    desafio = gerar_desafio(verificador)

    # Valido os parâmetros antes de integrá-los ao fluxo OAuth.
    if not 43 <= len(verificador) <= 128:
        raise ValueError("O verificador PKCE possui tamanho inválido.")

    if len(desafio) != 43:
        raise ValueError("O desafio PKCE possui tamanho inválido.")

    if not validar_estado(estado, estado):
        raise ValueError("Falha na validação do estado OAuth.")

    if validar_estado("estado_invalido", estado):
        raise ValueError("O estado inválido foi aceito.")

    print("Estado OAuth gerado com sucesso.")
    print("Verificador PKCE gerado com sucesso.")
    print("Desafio SHA-256 gerado com sucesso.")
    print("Validação de estado concluída.")


if __name__ == "__main__":
    executar()
