"""Modelos de dados compartilhados entre coleta, persistência e CLI."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Product:
    """Representa os dados coletados de um produto em uma consulta."""

    id: int
    title: str
    price: Decimal
    category: str
    source: str


@dataclass(frozen=True, slots=True)
class TrackedProduct:
    """Representa um produto cadastrado para monitoramento contínuo."""

    id: int
    source: str
    external_id: str
    url: str
    title: str
    category: str
    active: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class PriceRecord:
    """Representa uma leitura histórica de preço vinculada a um produto."""

    id: int
    product_id: int
    price: Decimal
    currency: str
    available: bool
    collected_at: str
