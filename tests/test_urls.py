"""Testes automatizados de segurança, sanitização e resolução de URLs."""

import pytest

from price_hunter.urls import (
    MAX_URL_LENGTH,
    ParsedProductURL,
    UnsupportedStoreError,
    URLValidationError,
    parse_product_url,
    supported_domains,
)


def test_supported_domains_lists_only_allowlisted_sources() -> None:
    assert supported_domains() == ("dummyjson.com",)


def test_parse_valid_dummyjson_url() -> None:
    result = parse_product_url("https://dummyjson.com/products/1")

    assert result == ParsedProductURL(
        source="DummyJSON",
        external_id="1",
        canonical_url="https://dummyjson.com/products/1",
    )


def test_parse_sanitizes_spaces_case_trailing_slash_query_and_fragment() -> None:
    raw_url = "  HTTPS://DummyJSON.com/products/42/?utm_source=promo&ref=123#reviews  "

    result = parse_product_url(raw_url)

    assert result == ParsedProductURL(
        source="DummyJSON",
        external_id="42",
        canonical_url="https://dummyjson.com/products/42",
    )


@pytest.mark.parametrize("non_string_input", [None, 123, ["https://dummyjson.com/products/1"]])
def test_rejects_non_string_inputs(non_string_input: object) -> None:
    with pytest.raises(URLValidationError, match="string"):
        parse_product_url(non_string_input)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "unsafe_url",
    [
        "http://dummyjson.com/products/1",
        "ftp://dummyjson.com/products/1",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "dummyjson.com/products/1",
    ],
)
def test_rejects_non_https_schemes(unsafe_url: str) -> None:
    with pytest.raises(URLValidationError, match="HTTPS"):
        parse_product_url(unsafe_url)


@pytest.mark.parametrize(
    "url_with_credentials",
    [
        "https://user:secret@dummyjson.com/products/1",
        "https://user@dummyjson.com/products/1",
        "https://@dummyjson.com/products/1",
        "https://dummyjson.com@/products/1",
    ],
)
def test_rejects_embedded_credentials(url_with_credentials: str) -> None:
    with pytest.raises(URLValidationError, match="credenciais"):
        parse_product_url(url_with_credentials)


@pytest.mark.parametrize(
    "url_with_port",
    [
        "https://dummyjson.com:443/products/1",
        "https://dummyjson.com:8080/products/1",
        "https://dummyjson.com:/products/1",
        "https://dummyjson.com:abc/products/1",
    ],
)
def test_rejects_explicit_or_invalid_ports(url_with_port: str) -> None:
    with pytest.raises(URLValidationError, match="porta"):
        parse_product_url(url_with_port)


@pytest.mark.parametrize(
    "unsupported_url",
    [
        "https://localhost/products/1",
        "https://127.0.0.1/products/1",
        "https://169.254.169.254/latest/meta-data/",
        "https://sub.dummyjson.com/products/1",
        "https://dummyjson.com./products/1",
        "https://www.mercadolivre.com.br/p/MLB123456",
    ],
)
def test_rejects_unsupported_domains_and_ssrf_targets(unsupported_url: str) -> None:
    with pytest.raises(UnsupportedStoreError):
        parse_product_url(unsupported_url)


@pytest.mark.parametrize(
    "invalid_path_url",
    [
        "https://dummyjson.com/",
        "https://dummyjson.com/products",
        "https://dummyjson.com/products/0",
        "https://dummyjson.com/products/-1",
        "https://dummyjson.com/products/01",
        "https://dummyjson.com/products/abc",
        "https://dummyjson.com/products/1/extra",
        "https://dummyjson.com/users/1",
        "https://dummyjson.com/products/../products/1",
        "https://dummyjson.com/products/%2e%2e/products/1",
        "https://dummyjson.com/products\\1",
        "https://dummyjson.com/products%5c1",
        "https://dummyjson.com/products/1%00",
    ],
)
def test_rejects_invalid_or_traversal_paths(invalid_path_url: str) -> None:
    with pytest.raises(URLValidationError):
        parse_product_url(invalid_path_url)


@pytest.mark.parametrize(
    "malformed_input",
    [
        "",
        "   ",
        "https://",
        "https://dummyjson.com/products/1\n",
        "https://dummyjson.com/products/1\r\nX-Injected: 1",
        "https://dummyjson.com/products/1\x00",
        "https://dummyjson.com/products/ 1",
        f"https://dummyjson.com/products/{'1' * MAX_URL_LENGTH}",
    ],
)
def test_rejects_empty_control_chars_and_oversized_urls(malformed_input: str) -> None:
    with pytest.raises(URLValidationError):
        parse_product_url(malformed_input)
