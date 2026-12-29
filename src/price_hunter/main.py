
import logging
import os

from price_hunter.collector import (
    CollectorError,
    fetch_dummyjson_product,
)
from price_hunter.storage import save_product


def run() -> int:
    logging.basicConfig(
        level=os.getenv("PRICE_HUNTER_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    logger = logging.getLogger(__name__)

    api_url = os.getenv(
        "PRICE_HUNTER_API_URL",
        "https://dummyjson.com/products/1",
    )

    try:
        product = fetch_dummyjson_product(api_url)
        save_product(product)

    except CollectorError as exc:
        logger.error("Falha na coleta: %s", exc)
        return 1

    except Exception:
        logger.exception("Erro inesperado durante a execução.")
        return 1

    print("\n=== PRICE HUNTER ===")
    print("Fonte: DummyJSON (dados fictícios)")
    print(f"Produto: {product.title}")
    print(f"Preço: US$ {product.price}")
    print(f"Categoria: {product.category}")
    print("Registro salvo no banco de dados.")

    return 0


if __name__ == "__main__":
    raise SystemExit(run())
