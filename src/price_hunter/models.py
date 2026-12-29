
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Product:
    id: int
    title: str
    price: Decimal
    category: str
    source: str
