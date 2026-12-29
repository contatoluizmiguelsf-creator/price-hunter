
from decimal import Decimal
from unittest.mock import Mock, patch

import pytest
import requests

from price_hunter.collector import (
    CollectorNetworkError,
    CollectorValidationError,
    fetch_dummyjson_product,
    parse_dummyjson_product,
)


def valid_product_data():
    return {
        "id": 1,
        "title": "Produto de teste",
        "price": "99.99",
        "category": "electronics",
    }


def test_parse_valid_product():
    product = parse_dummyjson_product(valid_product_data())

    assert product.id == 1
    assert product.title == "Produto de teste"
    assert product.price == Decimal("99.99")
    assert product.category == "electronics"
    assert product.source == "DummyJSON"


def test_parse_integer_price():
    data = valid_product_data()
    data["price"] = 100

    product = parse_dummyjson_product(data)

    assert product.price == Decimal("100")


@pytest.mark.parametrize("invalid_price", [True, 99.99, -10, "abc", "NaN", "Infinity"])
def test_reject_invalid_prices(invalid_price):
    data = valid_product_data()
    data["price"] = invalid_price

    with pytest.raises(CollectorValidationError):
        parse_dummyjson_product(data)


@pytest.mark.parametrize(
    "field",
    ["id", "title", "price", "category"],
)
def test_reject_missing_fields(field):
    data = valid_product_data()
    del data[field]

    with pytest.raises(CollectorValidationError):
        parse_dummyjson_product(data)


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        "produto",
        {"id": True, "title": "Teste", "price": 10, "category": "tech"},
        {"id": 1, "title": "", "price": 10, "category": "tech"},
    ],
)
def test_reject_invalid_product_data(data):
    with pytest.raises(CollectorValidationError):
        parse_dummyjson_product(data)


def test_fetch_product_success():
    response = Mock()
    response.json.return_value = valid_product_data()

    with patch("price_hunter.collector.requests.get", return_value=response):
        product = fetch_dummyjson_product()

    response.raise_for_status.assert_called_once()
    assert product.title == "Produto de teste"


def test_fetch_http_error():
    response = Mock()
    response.raise_for_status.side_effect = requests.HTTPError("404")

    with patch("price_hunter.collector.requests.get", return_value=response):
        with pytest.raises(CollectorNetworkError):
            fetch_dummyjson_product()


def test_fetch_timeout():
    with patch(
        "price_hunter.collector.requests.get",
        side_effect=requests.Timeout,
    ):
        with pytest.raises(CollectorNetworkError):
            fetch_dummyjson_product()


def test_fetch_connection_error():
    with patch(
        "price_hunter.collector.requests.get",
        side_effect=requests.ConnectionError,
    ):
        with pytest.raises(CollectorNetworkError):
            fetch_dummyjson_product()


def test_fetch_invalid_json():
    response = Mock()
    response.json.side_effect = ValueError("JSON inválido")

    with patch("price_hunter.collector.requests.get", return_value=response):
        with pytest.raises(CollectorValidationError):
            fetch_dummyjson_product()
