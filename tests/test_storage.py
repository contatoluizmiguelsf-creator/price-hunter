"""Testes automatizados da camada de persistência SQLite (storage.py)."""

import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pytest

from price_hunter.models import Product
from price_hunter.storage import save_product


@pytest.fixture
def sample_product() -> Product:
    """Fornece uma instância válida de Product alinhada ao modelo v0.1.0."""
    return Product(
        id=1,
        title="Essence Mascara Lash Princess",
        price=Decimal("9.99"),
        category="beauty",
        source="DummyJSON",
    )


def _fetch_all_rows(db_path: Path, query: str) -> list[tuple[object, ...]]:
    """Executa consulta SQL de leitura fechando explicitamente a conexão."""
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(query)
        return cursor.fetchall()


def test_creates_database_and_price_history_table(
    tmp_path: Path,
    sample_product: Product,
) -> None:
    db_path = tmp_path / "nested" / "prices.db"

    save_product(sample_product, db_path)

    assert db_path.is_file()

    tables = _fetch_all_rows(
        db_path,
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'price_history'",
    )
    assert tables == [("price_history",)]

    columns = _fetch_all_rows(db_path, "PRAGMA table_info(price_history)")
    column_names_and_types = [(str(col[1]), str(col[2]).upper()) for col in columns]
    assert column_names_and_types == [
        ("id", "INTEGER"),
        ("product_id", "INTEGER"),
        ("title", "TEXT"),
        ("price", "TEXT"),
        ("category", "TEXT"),
        ("source", "TEXT"),
        ("collected_at", "TEXT"),
    ]


def test_saves_product_record_correctly(
    tmp_path: Path,
    sample_product: Product,
) -> None:
    db_path = tmp_path / "prices.db"

    save_product(sample_product, db_path)

    rows = _fetch_all_rows(
        db_path,
        """
        SELECT id, product_id, title, price, category, source, collected_at
        FROM price_history
        """,
    )
    assert len(rows) == 1

    row_id, product_id, title, price, category, source, collected_at = rows[0]
    assert row_id == 1
    assert product_id == sample_product.id
    assert isinstance(product_id, int)
    assert title == sample_product.title
    assert price == "9.99"
    assert category == sample_product.category
    assert source == sample_product.source
    assert isinstance(collected_at, str)
    assert collected_at.strip() != ""


def test_preserves_multiple_records_in_history(tmp_path: Path) -> None:
    db_path = tmp_path / "prices.db"
    first_reading = Product(
        id=1,
        title="Essence Mascara Lash Princess",
        price=Decimal("9.99"),
        category="beauty",
        source="DummyJSON",
    )
    second_reading = Product(
        id=1,
        title="Essence Mascara Lash Princess",
        price=Decimal("8.49"),
        category="beauty",
        source="DummyJSON",
    )

    save_product(first_reading, db_path)
    save_product(second_reading, db_path)

    rows = _fetch_all_rows(
        db_path,
        "SELECT id, product_id, price FROM price_history ORDER BY id ASC",
    )
    assert rows == [
        (1, 1, "9.99"),
        (2, 1, "8.49"),
    ]


@pytest.mark.parametrize(
    "raw_price",
    ["19.90", "1299.00", "0.05", "109.995"],
)
def test_preserves_decimal_representation_as_text(
    tmp_path: Path,
    raw_price: str,
) -> None:
    db_path = tmp_path / "prices.db"
    product = Product(
        id=7,
        title="Produto Precisão Decimal",
        price=Decimal(raw_price),
        category="smartphones",
        source="DummyJSON",
    )

    save_product(product, db_path)

    rows = _fetch_all_rows(
        db_path,
        "SELECT price, typeof(price) FROM price_history",
    )
    assert rows == [(raw_price, "text")]
    assert Decimal(str(rows[0][0])) == product.price


def test_does_not_create_or_modify_default_database(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    sample_product: Product,
) -> None:
    monkeypatch.chdir(tmp_path)
    isolated_db_path = tmp_path / "isolated" / "prices.db"
    default_relative_db = tmp_path / "data" / "prices.db"

    save_product(sample_product, isolated_db_path)

    assert isolated_db_path.is_file()
    assert not default_relative_db.exists()

    reference_product = Product(
        id=99,
        title="Produto de Referência",
        price=Decimal("149.90"),
        category="electronics",
        source="DummyJSON",
    )
    save_product(reference_product, default_relative_db)

    select_all_query = """
        SELECT id, product_id, title, price, category, source, collected_at
        FROM price_history
        ORDER BY id ASC
    """
    expected_default_rows = _fetch_all_rows(default_relative_db, select_all_query)
    assert len(expected_default_rows) == 1

    another_isolated_db_path = tmp_path / "another" / "prices.db"
    save_product(sample_product, another_isolated_db_path)

    assert another_isolated_db_path.is_file()
    assert _fetch_all_rows(default_relative_db, select_all_query) == expected_default_rows
