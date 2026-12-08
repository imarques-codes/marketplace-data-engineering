"""Eu relaciono pedidos aos envios sem depender dos campos removidos de Orders e Shipments."""

from dataclasses import dataclass

from src.ingestao._cliente_mercado_livre import RespostaInvalidaMercadoLivre, obter_json
from src.ingestao.consultar_pedidos import ConsultaPedidos


@dataclass(frozen=True)
class VinculoEnvio:
    pedido_id: int
    envio_id: int
    tipo: str


@dataclass(frozen=True)
class Envio:
    id: int
    status: str


@dataclass(frozen=True)
class ConsultaEnvios:
    pedidos_consultados: tuple[int, ...]
    vinculos: tuple[VinculoEnvio, ...]
    envios: tuple[Envio, ...]


def listar_envios_pedido(pedido_id, token_acesso, *, cliente_http) -> tuple[VinculoEnvio, ...]:
    """Eu uso a Hosted View para obter todos os vínculos de compra e devolução do pedido."""
    if type(pedido_id) is not int or pedido_id <= 0:
        raise ValueError("Identificador de pedido inválido.")

    dados = obter_json(
        f"/orders/{pedido_id}/shipments",
        token_acesso,
        cliente_http=cliente_http,
        parametros={"hosted": "true"},
        novo_dominio=True,
        tipo_resposta=list,
        aceitar_sem_conteudo=True,
    )
    if dados is None:
        return ()

    vinculos = {}
    for registro in dados:
        if not isinstance(registro, dict):
            raise RespostaInvalidaMercadoLivre("Estrutura de vínculo de envio inválida.")

        envio_id = registro.get("id")
        tipo = registro.get("type")
        if type(envio_id) is not int or envio_id <= 0 or not isinstance(tipo, str) or not tipo.strip():
            raise RespostaInvalidaMercadoLivre("Identificador ou tipo inválido no vínculo de envio.")

        if envio_id in vinculos and vinculos[envio_id].tipo != tipo:
            raise RespostaInvalidaMercadoLivre("O envio retornou tipos conflitantes para o pedido.")
        vinculos[envio_id] = VinculoEnvio(pedido_id, envio_id, tipo)

    return tuple(vinculos.values())


def consultar_envio(envio_id, token_acesso, *, cliente_http) -> Envio:
    """Eu leio somente o identificador e o status do envio no formato atualizado."""
    if type(envio_id) is not int or envio_id <= 0:
        raise ValueError("Identificador de envio inválido.")

    dados = obter_json(
        f"/shipments/{envio_id}", token_acesso, cliente_http=cliente_http, formato_novo=True
    )
    identificador = dados.get("id")
    status = dados.get("status")
    if type(identificador) is not int or identificador != envio_id or not isinstance(status, str) or not status.strip():
        raise RespostaInvalidaMercadoLivre("Identificador ou status inválido no detalhe de envio.")
    return Envio(envio_id, status)


def consultar_envios_pedidos(consulta, token_acesso, *, cliente_http) -> ConsultaEnvios:
    """Eu consulto cada pedido e cada envio distinto uma vez, preservando os vínculos compartilhados."""
    if not isinstance(consulta, ConsultaPedidos):
        raise ValueError("Informe o resultado de uma consulta de pedidos.")

    pedidos_ids = tuple(dict.fromkeys(pedido.id for pedido in consulta.pedidos))
    vinculos = tuple(
        vinculo
        for pedido_id in pedidos_ids
        for vinculo in listar_envios_pedido(pedido_id, token_acesso, cliente_http=cliente_http)
    )
    envios_ids = dict.fromkeys(vinculo.envio_id for vinculo in vinculos)
    envios = tuple(
        consultar_envio(envio_id, token_acesso, cliente_http=cliente_http) for envio_id in envios_ids
    )
    return ConsultaEnvios(pedidos_ids, vinculos, envios)
