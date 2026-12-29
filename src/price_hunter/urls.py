"""Validação de segurança, higienização e resolução de URLs de produtos."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

MAX_URL_LENGTH = 2048
_DUMMYJSON_PRODUCT_PATH_RE = re.compile(r"/products/([1-9][0-9]*)", re.ASCII)


class URLValidationError(ValueError):
    """Erro base para URLs inválidas ou inseguras."""


class UnsupportedStoreError(URLValidationError):
    """Erro lançado quando o domínio não pertence a uma fonte oficial suportada."""


@dataclass(frozen=True, slots=True)
class ParsedProductURL:
    """Representa uma URL validada e resolvida para uma fonte oficial."""

    source: str
    external_id: str
    canonical_url: str


def _contains_control_chars(value: str) -> bool:
    """Indica se a string possui caracteres ASCII de controle (0-31 ou 127)."""
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _parse_dummyjson_path(path: str) -> ParsedProductURL:
    """Extrai o identificador numérico positivo de um produto na DummyJSON."""
    normalized_path = path.rstrip("/")
    match = _DUMMYJSON_PRODUCT_PATH_RE.fullmatch(normalized_path)
    if match is None:
        raise URLValidationError(
            "URL da DummyJSON inválida. "
            "Formato esperado: https://dummyjson.com/products/<id_numerico>."
        )

    external_id = match.group(1)
    return ParsedProductURL(
        source="DummyJSON",
        external_id=external_id,
        canonical_url=f"https://dummyjson.com/products/{external_id}",
    )


_DOMAIN_PARSERS: dict[str, Callable[[str], ParsedProductURL]] = {
    "dummyjson.com": _parse_dummyjson_path,
}


def supported_domains() -> tuple[str, ...]:
    """Retorna os domínios oficiais atualmente suportados em ordem alfabética."""
    return tuple(sorted(_DOMAIN_PARSERS))


def parse_product_url(raw_url: str) -> ParsedProductURL:
    """Valida, higieniza e identifica a fonte e o ID de uma URL de produto."""
    if not isinstance(raw_url, str):
        raise URLValidationError("A URL informada deve ser uma string.")

    cleaned = raw_url.strip(" ")
    if not cleaned:
        raise URLValidationError("A URL não pode estar vazia.")

    if len(cleaned) > MAX_URL_LENGTH:
        raise URLValidationError(
            f"A URL excede o limite máximo permitido de {MAX_URL_LENGTH} caracteres."
        )

    if _contains_control_chars(cleaned) or any(ch.isspace() for ch in cleaned):
        raise URLValidationError(
            "A URL não pode conter espaços internos ou caracteres de controle."
        )

    try:
        parsed = urlsplit(cleaned)
    except ValueError as exc:
        raise URLValidationError("Formato de URL inválido.") from exc

    if parsed.scheme.lower() != "https":
        raise URLValidationError("Apenas URLs com esquema HTTPS são permitidas.")

    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise URLValidationError("URLs com credenciais embutidas não são permitidas.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise URLValidationError("A URL contém uma porta inválida.") from exc

    if port is not None or ":" in parsed.netloc:
        raise URLValidationError("URLs com porta explícita não são permitidas.")

    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise URLValidationError("A URL deve informar um domínio válido.")

    decoded_path = unquote(parsed.path)
    if (
        "\\" in parsed.path
        or "\\" in decoded_path
        or _contains_control_chars(decoded_path)
        or ".." in parsed.path.split("/")
        or ".." in decoded_path.split("/")
    ):
        raise URLValidationError("O caminho da URL contém segmentos inválidos.")

    parser = _DOMAIN_PARSERS.get(hostname)
    if parser is None:
        raise UnsupportedStoreError(
            f"Domínio não suportado: '{hostname}'. "
            "Apenas fontes oficiais cadastradas são permitidas."
        )

    return parser(parsed.path)
