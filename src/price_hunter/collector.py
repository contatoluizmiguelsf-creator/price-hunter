
from decimal import Decimal, InvalidOperation

import requests

from price_hunter.models import Product

DUMMYJSON_PRODUCT_URL = "https://dummyjson.com/products/1"
REQUEST_TIMEOUT = 10


class CollectorError(Exception):
    """Erro geral durante a coleta de dados."""


class CollectorNetworkError(CollectorError):
    """Erro de comunicação com a API."""


class CollectorValidationError(CollectorError):
    """Erro na validação dos dados recebidos."""


def _parse_decimal_price(value: object) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise CollectorValidationError("Preço em formato inválido.")

    try:
        price = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise CollectorValidationError("Preço inválido.") from None

    if not price.is_finite() or price < 0:
        raise CollectorValidationError("Preço deve ser finito e não negativo.")

    return price


def parse_dummyjson_product(data: dict) -> Product:
    if not isinstance(data, dict):
        raise CollectorValidationError("Resposta da API inválida.")

    try:
        product_id = data["id"]
        title = data["title"]
        price = data["price"]
        category = data["category"]
    except KeyError as exc:
        raise CollectorValidationError(
            f"Campo obrigatório ausente: {exc.args[0]}"
        ) from None

    if isinstance(product_id, bool) or not isinstance(product_id, int):
        raise CollectorValidationError("ID do produto inválido.")

    if not isinstance(title, str) or not title.strip():
        raise CollectorValidationError("Título do produto inválido.")

    if not isinstance(category, str) or not category.strip():
        raise CollectorValidationError("Categoria do produto inválida.")

    return Product(
        id=product_id,
        title=title.strip(),
        price=_parse_decimal_price(price),
        category=category.strip(),
        source="DummyJSON",
    )


def fetch_dummyjson_product(url: str = DUMMYJSON_PRODUCT_URL) -> Product:
    try:
        response = requests.get(
            url,
            headers={"Accept": "application/json"},
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()

    except requests.Timeout as exc:
        raise CollectorNetworkError("Tempo limite da API excedido.") from exc

    except requests.HTTPError as exc:
        raise CollectorNetworkError("A API retornou um erro HTTP.") from exc

    except requests.ConnectionError as exc:
        raise CollectorNetworkError("Não foi possível conectar à API.") from exc

    except requests.RequestException as exc:
        raise CollectorNetworkError("Falha na comunicação com a API.") from exc

    try:
        data = response.json(parse_float=Decimal)
    except ValueError as exc:
        raise CollectorValidationError("A API retornou JSON inválido.") from exc

    return parse_dummyjson_product(data)
