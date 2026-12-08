"""Eu consulto disponibilidade de anúncios e estoque por localização."""

from dataclasses import dataclass

from src.ingestao._cliente_mercado_livre import RespostaInvalidaMercadoLivre, obter_json
from src.ingestao.consultar_anuncios import PADRAO_USER_PRODUCT, VariacaoAnuncio, consultar_anuncio


@dataclass(frozen=True)
class LocalEstoque:
    tipo: str
    quantidade: int
    store_id: str | int | None
    network_node_id: str | None


@dataclass(frozen=True)
class EstoqueUserProduct:
    user_product_id: str
    locais: tuple[LocalEstoque, ...]

    @property
    def multiorigem(self) -> bool:
        """Eu identifico se há estoque em depósitos do vendedor."""
        return any(local.tipo == "seller_warehouse" for local in self.locais)


@dataclass(frozen=True)
class EstoqueAnuncio:
    anuncio_id: str
    quantidade_disponivel: int | None
    variacoes: tuple[VariacaoAnuncio, ...]
    user_product_id: str | None
    user_products: tuple[EstoqueUserProduct, ...]

    @property
    def modelo(self) -> str:
        """Eu identifico o modelo de estoque observado no anúncio."""
        # Eu priorizo o modelo multiorigem quando encontro depósitos do vendedor.
        if any(estoque.multiorigem for estoque in self.user_products):
            return "multiorigem"
        if self.user_products:
            return "user_product"
        if self.variacoes:
            return "variacoes"
        return "tradicional"


def consultar_estoque_user_product(user_product_id, token_acesso, *, cliente_http) -> EstoqueUserProduct:
    """Eu retorno as quantidades e os identificadores de cada localização informada."""
    if not isinstance(user_product_id, str) or not PADRAO_USER_PRODUCT.fullmatch(user_product_id):
        raise ValueError("Identificador de User Product inválido para o site MLB.")

    dados = obter_json(
        f"/user-products/{user_product_id}/stock", token_acesso, cliente_http=cliente_http
    )
    locais = dados.get("locations")
    if dados.get("user_product_id", user_product_id) != user_product_id or not isinstance(locais, list):
        raise RespostaInvalidaMercadoLivre("Estrutura de estoque inválida no User Product.")

    estoque = []
    # Eu mantenho cada localização separada para não somar estoques incompatíveis.
    for local in locais:
        if not isinstance(local, dict):
            raise RespostaInvalidaMercadoLivre("Estrutura de localização de estoque inválida.")

        tipo = local.get("type")
        quantidade = local.get("quantity")
        loja = local.get("store_id")
        nodo = local.get("network_node_id")
        if (
            not isinstance(tipo, str) or not tipo.strip()
            or type(quantidade) is not int or quantidade < 0
            or (loja is not None and type(loja) not in (int, str))
            or (nodo is not None and not isinstance(nodo, str))
        ):
            raise RespostaInvalidaMercadoLivre("Dados inválidos na localização de estoque.")

        estoque.append(LocalEstoque(tipo, quantidade, loja, nodo))

    return EstoqueUserProduct(user_product_id, tuple(estoque))


def consultar_estoque(anuncio_id, vendedor_id, token_acesso, *, cliente_http) -> EstoqueAnuncio:
    """Eu leio a disponibilidade do anúncio e os estoques vinculados aos User Products."""
    if type(vendedor_id) is not int or vendedor_id <= 0:
        raise ValueError("Identificador de vendedor inválido.")

    anuncio = consultar_anuncio(anuncio_id, token_acesso, cliente_http=cliente_http)
    # Eu verifico a titularidade do anúncio antes de consultar seus User Products.
    if anuncio.vendedor_id != vendedor_id:
        raise ValueError("O anúncio não pertence ao vendedor informado.")

    # Eu evito consultar mais de uma vez o mesmo User Product.
    identificadores = dict.fromkeys(
        variacao.user_product_id for variacao in anuncio.variacoes if variacao.user_product_id
    )
    if anuncio.user_product_id:
        identificadores[anuncio.user_product_id] = None

    estoques = tuple(
        consultar_estoque_user_product(identificador, token_acesso, cliente_http=cliente_http)
        for identificador in identificadores
    )
    return EstoqueAnuncio(
        anuncio_id=anuncio.id,
        quantidade_disponivel=anuncio.quantidade_disponivel,
        variacoes=anuncio.variacoes,
        user_product_id=anuncio.user_product_id,
        user_products=estoques,
    )
