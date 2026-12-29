
import sqlite3
from pathlib import Path

from price_hunter.models import Product


def initialize_database(database_path: str = "data/prices.db") -> None:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(path) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                price TEXT NOT NULL,
                category TEXT NOT NULL,
                source TEXT NOT NULL,
                collected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)


def save_product(
    product: Product,
    database_path: str = "data/prices.db",
) -> None:
    initialize_database(database_path)

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO price_history (
                product_id,
                title,
                price,
                category,
                source
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                product.id,
                product.title,
                str(product.price),
                product.category,
                product.source,
            ),
        )
