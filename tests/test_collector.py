"""Testes unitários de coleta HTTP, validação Decimal e despacho por fonte."""

import json
from decimal import Decimal
from typing import Any
from unittest.mock import Mock, patch

import pytest
import requests

from price_hunter.collector import (
    CollectedQuote,
    CollectorNetworkError,
    CollectorValidationError,
    UnsupportedSourceError,
    collect_product_quote,
    fetch_product,
    parse_product,
    supported_sources,
)


def _build_mock_response(body: str, status_code: int = 200) -> Mock:
    response = Mock(spec=requests.Response)
    response.status_code = status_code
    response.text = body

    def _json(**kwargs: Any) -> Any:
        return json.loads(body, **kwargs)

    response.json.side_effect = _json

    if status_code >= 400:
        http_error = requests.exceptions.HTTPError(response=response)
        response.raise_for_status.side_effect = http_error
    else:
        response.raise_for_status.return_value = None

    return response


def test_parse_valid_product() -> None:
    product = parse_product(
        {
            "id": 1,
            "title": "  Essence Mascara Lash Princess  ",
            "price": Decimal("9.99"),
            "category": "  beauty  ",
        }
    )

    assert product.id == 1
    assert product.title == "Essence Mascara Lash Princess"
    assert product.price == Decimal("9.99")
    assert isinstance(product.price, Decimal)
    assert product.category == "beauty"
    assert product.source == "DummyJSON"


def test_parse_integer_price() -> None:
    product = parse_product(
        {
            "id": 2,
            "title": "Smartphone Teste",
            "price": 549,
            "category": "smartphones",
        }
    )
    assert product.price == Decimal("549")


@pytest.mark.parametrize(
    "invalid_price",
    [True, 99.99, "-10", "abc", "NaN", "Infinity"],
)
def test_reject_invalid_prices(invalid_price: Any) -> None:
    payload = {
        "id": 1,
        "title": "Produto Teste",
        "price": invalid_price,
        "category": "beauty",
    }
    with pytest.raises(CollectorValidationError):
        parse_product(payload)


@pytest.mark.parametrize(
    "missing_field",
    ["id", "title", "price", "category"],
)
def test_reject_missing_fields(missing_field: str) -> None:
    payload: dict[str, Any] = {
        "id": 1,
        "title": "Produto Teste",
        "price": Decimal("19.90"),
        "category": "beauty",
    }
    payload.pop(missing_field)

    with pytest.raises(CollectorValidationError, match=missing_field):
        parse_product(payload)


@pytest.mark.parametrize(
    "invalid_data",
    [
        None,
        [{"id": 1}],
        "produto",
        {
            "id": True,
            "title": "ID Booleano",
            "price": Decimal("10.00"),
            "category": "beauty",
        },
        {
            "id": 0,
            "title": "ID Zero",
            "price": Decimal("10.00"),
            "category": "beauty",
        },
        {
            "id": 1,
            "title": "   ",
            "price": Decimal("10.00"),
            "category": "beauty",
        },
    ],
)
def test_reject_invalid_product_data(invalid_data: Any) -> None:
    with pytest.raises(CollectorValidationError):
        parse_product(invalid_data)


def test_fetch_product_success() -> None:
    raw_json = json.dumps(
        {
            "id": 1,
            "title": "Essence Mascara Lash Princess",
            "price": 9.99,
            "category": "beauty",
        }
    )
    mock_response = _build_mock_response(raw_json)

    with patch(
        "price_hunter.collector.requests.get",
        return_value=mock_response,
    ) as mock_get:
        product = fetch_product("https://dummyjson.com/products/1")

    mock_get.assert_called_once()
    assert product.id == 1
    assert product.price == Decimal("9.99")
    assert product.source == "DummyJSON"


def test_fetch_http_error() -> None:
    mock_response = _build_mock_response("Not Found", status_code=404)

    with (
        patch(
            "price_hunter.collector.requests.get",
            return_value=mock_response,
        ),
        pytest.raises(CollectorNetworkError, match="404"),
    ):
        fetch_product("https://dummyjson.com/products/999999")


def test_fetch_timeout() -> None:
    with (
        patch(
            "price_hunter.collector.requests.get",
            side_effect=requests.exceptions.Timeout("timeout"),
        ),
        pytest.raises(CollectorNetworkError, match="Tempo limite"),
    ):
        fetch_product("https://dummyjson.com/products/1")


def test_fetch_connection_error() -> None:
    with (
        patch(
            "price_hunter.collector.requests.get",
            side_effect=requests.exceptions.ConnectionError("offline"),
        ),
        pytest.raises(CollectorNetworkError, match="Falha de conexão"),
    ):
        fetch_product("https://dummyjson.com/products/1")


def test_fetch_invalid_json() -> None:
    mock_response = _build_mock_response("<html>erro</html>", status_code=200)

    with (
        patch(
            "price_hunter.collector.requests.get",
            return_value=mock_response,
        ),
        pytest.raises(CollectorValidationError, match="JSON válido"),
    ):
        fetch_product("https://dummyjson.com/products/1")


def test_supported_sources_lists_dummyjson() -> None:
    assert supported_sources() == ("DummyJSON",)


def test_collect_product_quote_dummyjson_builds_official_url() -> None:
    raw_json = json.dumps(
        {
            "id": 42,
            "title": "Produto 42",
            "price": 129.90,
            "category": "electronics",
            "stock": 0,
        }
    )
    mock_response = _build_mock_response(raw_json)

    with patch(
        "price_hunter.collector.requests.get",
        return_value=mock_response,
    ) as mock_get:
        quote = collect_product_quote("DummyJSON", "42")

    called_url = mock_get.call_args.args[0]
    assert called_url == "https://dummyjson.com/products/42"
    assert quote == CollectedQuote(
        source="DummyJSON",
        external_id="42",
        title="Produto 42",
        price=Decimal("129.9"),
        currency="USD",
        category="electronics",
        available=False,
    )


def test_collect_product_quote_rejects_unsupported_source() -> None:
    with pytest.raises(UnsupportedSourceError):
        collect_product_quote("LojaInexistente", "1")


@pytest.mark.parametrize("bad_id", ["", "   ", "0", "-3", "01", "abc"])
def test_collect_product_quote_rejects_invalid_dummyjson_id(
    bad_id: str,
) -> None:
    with pytest.raises(CollectorValidationError):
        collect_product_quote("DummyJSON", bad_id)


def test_collect_product_quote_rejects_mismatched_payload_id() -> None:
    raw_json = json.dumps(
        {
            "id": 99,
            "title": "ID Trocado",
            "price": 10.00,
            "category": "beauty",
        }
    )
    mock_response = _build_mock_response(raw_json)

    with (
        patch(
            "price_hunter.collector.requests.get",
            return_value=mock_response,
        ),
        pytest.raises(CollectorValidationError, match="difere"),
    ):
        collect_product_quote("DummyJSON", "1")
