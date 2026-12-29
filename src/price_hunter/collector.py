"""Coleta, validação monetária e despacho por fonte oficial."""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

import requests

from price_hunter.models import Product

logger = logging.getLogger(__name__)

DEFAULT_API_URL = "https://dummyjson.com/products/1"
DEFAULT_TIMEOUT = 10.0
REQUIRED_FIELDS = ("id", "title", "price", "category")
_POSITIVE_INT_ID_RE = re.compile(r"[1-9][0-9]*", re.ASCII)


class CollectorError(Exception):
    """Erro base da camada de coleta."""


class CollectorNetworkError(CollectorError):
    """Falha de rede, timeout ou resposta HTTP de erro."""


class CollectorValidationError(CollectorError):
    """Payload inválido, campos obrigatórios ausentes ou preço incorreto."""


class UnsupportedSourceError(CollectorError):
    """Fonte de coleta não registrada no despachante oficial."""


@dataclass(frozen=True, slots=True)
class CollectedQuote:
    """Cotação normalizada retornada por um conector de fonte oficial."""

    source: str
    external_id: str
    title: str
    price: Decimal
    currency: str
    category: str
    available: bool = True


def _parse_decimal_price(raw_price: Any) -> Decimal:
    """Converte o preço para Decimal rejeitando float, bool e negativos."""
    if raw_price is None or isinstance(raw_price, bool):
        raise CollectorValidationError("Campo 'price' ausente ou booleano.")

    if isinstance(raw_price, float):
        raise CollectorValidationError(
            "Campo 'price' recebido como float; use parse_float=Decimal."
        )

    if isinstance(raw_price, Decimal):
        price = raw_price
    elif isinstance(raw_price, int) or isinstance(raw_price, str):
        text_value = str(raw_price).strip()
        if not text_value:
            raise CollectorValidationError("Campo 'price' está vazio.")
        try:
            price = Decimal(text_value)
        except InvalidOperation as exc:
            raise CollectorValidationError(
                f"Campo 'price' inválido para Decimal: {raw_price!r}"
            ) from exc
    else:
        raise CollectorValidationError(
            f"Tipo não suportado para 'price': {type(raw_price).__name__}"
        )

    if not price.is_finite() or price < Decimal("0"):
        raise CollectorValidationError(
            f"Campo 'price' deve ser finito e não negativo: {price!r}"
        )

    return price


def _parse_dummyjson_availability(payload: dict[str, Any]) -> bool:
    """Extrai disponibilidade a partir do campo opcional 'stock'."""
    raw_stock = payload.get("stock")
    if raw_stock is None:
        return True
    if (
        isinstance(raw_stock, bool)
        or not isinstance(raw_stock, int)
        or raw_stock < 0
    ):
        raise CollectorValidationError(f"Campo 'stock' inválido: {raw_stock!r}")
    return raw_stock > 0


def parse_product(data: Any) -> Product:
    """Valida o payload da DummyJSON e retorna uma instância de Product."""
    if not isinstance(data, dict):
        raise CollectorValidationError(
            "O payload JSON esperado deve ser um objeto (dict)."
        )

    missing = [field for field in REQUIRED_FIELDS if field not in data]
    if missing:
        missing_names = ", ".join(missing)
        raise CollectorValidationError(
            f"Campos obrigatórios ausentes: {missing_names}"
        )

    raw_id = data["id"]
    if isinstance(raw_id, bool) or not isinstance(raw_id, int) or raw_id <= 0:
        raise CollectorValidationError(f"Campo 'id' inválido: {raw_id!r}")

    raw_title = data["title"]
    if not isinstance(raw_title, str) or not raw_title.strip():
        raise CollectorValidationError(
            "Campo 'title' deve ser uma string não vazia."
        )

    raw_category = data["category"]
    if not isinstance(raw_category, str) or not raw_category.strip():
        raise CollectorValidationError(
            "Campo 'category' deve ser uma string não vazia."
        )

    price = _parse_decimal_price(data["price"])

    return Product(
        id=raw_id,
        title=raw_title.strip(),
        price=price,
        category=raw_category.strip(),
        source="DummyJSON",
    )


def _request_json(url: str, *, timeout: float = DEFAULT_TIMEOUT) -> Any:
    """Executa GET HTTP com timeout e decodifica JSON preservando Decimal."""
    headers = {
        "Accept": "application/json",
        "User-Agent": "price-hunter/0.2.0",
    }

    try:
        response = requests.get(url, headers=headers, timeout=timeout)
        response.raise_for_status()
    except requests.exceptions.Timeout as exc:
        raise CollectorNetworkError(
            f"Tempo limite excedido ({timeout}s) ao consultar a API."
        ) from exc
    except requests.exceptions.HTTPError as exc:
        status = (
            exc.response.status_code
            if exc.response is not None
            else "desconhecido"
        )
        raise CollectorNetworkError(
            f"A API retornou um erro HTTP (status {status})."
        ) from exc
    except requests.exceptions.ConnectionError as exc:
        raise CollectorNetworkError(
            "Falha de conexão ao consultar a API."
        ) from exc
    except requests.exceptions.RequestException as exc:
        raise CollectorNetworkError(
            f"Erro na requisição HTTP: {exc}"
        ) from exc

    try:
        return response.json(parse_float=Decimal)
    except ValueError as exc:
        raise CollectorValidationError(
            "A resposta da API não contém um JSON válido."
        ) from exc


def fetch_product(
    url: str = DEFAULT_API_URL,
    timeout: float = DEFAULT_TIMEOUT,
) -> Product:
    """Consulta um endpoint compatível com DummyJSON e retorna Product."""
    logger.debug("Consultando endpoint: %s", url)
    payload = _request_json(url, timeout=timeout)
    return parse_product(payload)


def _collect_dummyjson(external_id: str, timeout: float) -> CollectedQuote:
    """Coleta cotação na API DummyJSON construindo o endpoint oficial."""
    if _POSITIVE_INT_ID_RE.fullmatch(external_id) is None:
        raise CollectorValidationError(
            f"Identificador externo inválido para DummyJSON: {external_id!r}"
        )

    endpoint = f"https://dummyjson.com/products/{external_id}"
    payload = _request_json(endpoint, timeout=timeout)
    product = parse_product(payload)

    if str(product.id) != external_id:
        raise CollectorValidationError(
            f"ID retornado pela API ({product.id}) difere do solicitado "
            f"({external_id})."
        )

    available = _parse_dummyjson_availability(payload)
    return CollectedQuote(
        source="DummyJSON",
        external_id=external_id,
        title=product.title,
        price=product.price,
        currency="USD",
        category=product.category,
        available=available,
    )


_SOURCE_COLLECTORS: dict[str, Callable[[str, float], CollectedQuote]] = {
    "DummyJSON": _collect_dummyjson,
}


def supported_sources() -> tuple[str, ...]:
    """Retorna as fontes de coleta atualmente suportadas."""
    return tuple(sorted(_SOURCE_COLLECTORS))


def collect_product_quote(
    source: str,
    external_id: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
) -> CollectedQuote:
    """Despacha a coleta de preço para o conector oficial da fonte."""
    if not isinstance(source, str) or not source.strip():
        raise CollectorValidationError(
            "O campo 'source' deve ser uma string não vazia."
        )

    clean_source = source.strip()
    collector_fn = _SOURCE_COLLECTORS.get(clean_source)
    if collector_fn is None:
        raise UnsupportedSourceError(
            f"Fonte de coleta não suportada: {clean_source!r}."
        )

    if not isinstance(external_id, str) or not external_id.strip():
        raise CollectorValidationError(
            "O campo 'external_id' deve ser uma string não vazia."
        )

    return collector_fn(external_id.strip(), timeout)
