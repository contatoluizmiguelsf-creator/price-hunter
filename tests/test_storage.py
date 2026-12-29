"""Testes automatizados da camada de persistência SQLite (esquema v2)."""

import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pytest

from price_hunter.models import Product
from price_hunter.storage import (
    SCHEMA_VERSION,
    DuplicateProductError,
    ProductNotFoundError,
    StorageError,
    add_price_record,
    add_product,
    get_price_history,
    get_product,
    get_product_by_external_id,
    init_db,
    list_products,
    save_product,
    set_product_active,
    update_product_metadata,
)


@pytest.fixture
def sample_product() -> Product:
    """Fornece uma instância válida de Product compatível com v0.1.0."""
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


def test_creates_database_schema_v2_and_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "prices.db"

    init_db(db_path)

    assert db_path.is_file()

    version = _fetch_all_rows(db_path, "PRAGMA user_version")
    assert version == [(SCHEMA_VERSION,)]

    tables = _fetch_all_rows(
        db_path,
        """
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name IN ('products', 'price_history')
        ORDER BY name ASC
        """,
    )
    assert tables == [("price_history",), ("products",)]

    product_cols = _fetch_all_rows(db_path, "PRAGMA table_info(products)")
    assert [(str(col[1]), str(col[2]).upper()) for col in product_cols] == [
        ("id", "INTEGER"),
        ("source", "TEXT"),
        ("external_id", "TEXT"),
        ("url", "TEXT"),
        ("title", "TEXT"),
        ("category", "TEXT"),
        ("active", "INTEGER"),
        ("created_at", "TEXT"),
        ("updated_at", "TEXT"),
    ]

    history_cols = _fetch_all_rows(db_path, "PRAGMA table_info(price_history)")
    assert [(str(col[1]), str(col[2]).upper()) for col in history_cols] == [
        ("id", "INTEGER"),
        ("product_id", "INTEGER"),
        ("price", "TEXT"),
        ("currency", "TEXT"),
        ("available", "INTEGER"),
        ("collected_at", "TEXT"),
    ]


def test_add_and_get_product_supports_alphanumeric_external_id(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "prices.db"

    created = add_product(
        "ShopeeBR",
        "shop123.item987654",
        "https://shopee.com.br/product/123/987654",
        db_path=db_path,
    )

    assert created.id == 1
    assert created.source == "ShopeeBR"
    assert created.external_id == "shop123.item987654"
    assert created.url == "https://shopee.com.br/product/123/987654"
    assert created.title == "ShopeeBR #shop123.item987654"
    assert created.category == ""
    assert created.active is True
    assert created.created_at.strip() != ""

    loaded = get_product(created.id, db_path=db_path)
    assert loaded == created
    assert (
        get_product_by_external_id(
            "ShopeeBR",
            "shop123.item987654",
            db_path=db_path,
        )
        == created
    )
    assert (
        get_product_by_external_id("ShopeeBR", "inexistente", db_path=db_path)
        is None
    )


def test_add_product_rejects_duplicate_source_and_external_id(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "prices.db"

    add_product(
        "DummyJSON",
        "1",
        "https://dummyjson.com/products/1",
        title="Produto 1",
        db_path=db_path,
    )

    with pytest.raises(DuplicateProductError):
        add_product(
            "DummyJSON",
            "1",
            "https://dummyjson.com/products/1",
            title="Produto Duplicado",
            db_path=db_path,
        )

    other_source = add_product(
        "OutraFonte",
        "1",
        "https://outrafonte.example/products/1",
        db_path=db_path,
    )
    assert other_source.id == 2


def test_list_products_filters_active_and_updates_metadata(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "prices.db"

    first = add_product(
        "DummyJSON",
        "1",
        "https://dummyjson.com/products/1",
        db_path=db_path,
    )
    second = add_product(
        "DummyJSON",
        "2",
        "https://dummyjson.com/products/2",
        db_path=db_path,
    )

    paused = set_product_active(second.id, active=False, db_path=db_path)
    assert paused.active is False

    updated_first = update_product_metadata(
        first.id,
        title="Essence Mascara Lash Princess",
        category="beauty",
        db_path=db_path,
    )
    assert updated_first.title == "Essence Mascara Lash Princess"
    assert updated_first.category == "beauty"

    all_products = list_products(db_path=db_path)
    active_products = list_products(active_only=True, db_path=db_path)

    assert [item.id for item in all_products] == [1, 2]
    assert [item.id for item in active_products] == [1]


def test_preserves_multiple_price_records_and_supports_limit(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "prices.db"
    tracked = add_product(
        "DummyJSON",
        "1",
        "https://dummyjson.com/products/1",
        title="Essence Mascara Lash Princess",
        category="beauty",
        db_path=db_path,
    )

    first = add_price_record(
        tracked.id,
        Decimal("9.99"),
        currency="usd",
        db_path=db_path,
    )
    second = add_price_record(
        tracked.id,
        Decimal("8.49"),
        currency="USD",
        available=False,
        db_path=db_path,
    )

    assert first.currency == "USD"
    assert second.available is False

    full_history = get_price_history(tracked.id, db_path=db_path)
    assert [(item.id, item.price, item.available) for item in full_history] == [
        (1, Decimal("9.99"), True),
        (2, Decimal("8.49"), False),
    ]

    latest_only = get_price_history(tracked.id, limit=1, db_path=db_path)
    assert [item.price for item in latest_only] == [Decimal("8.49")]


@pytest.mark.parametrize(
    "raw_price",
    ["19.90", "1299.00", "0.05", "109.995"],
)
def test_preserves_decimal_representation_as_text(
    tmp_path: Path,
    raw_price: str,
) -> None:
    db_path = tmp_path / "prices.db"
    tracked = add_product(
        "DummyJSON",
        "7",
        "https://dummyjson.com/products/7",
        title="Produto Precisão Decimal",
        category="smartphones",
        db_path=db_path,
    )

    add_price_record(
        tracked.id,
        Decimal(raw_price),
        currency="BRL",
        db_path=db_path,
    )

    rows = _fetch_all_rows(
        db_path,
        "SELECT price, typeof(price) FROM price_history",
    )
    assert rows == [(raw_price, "text")]

    history = get_price_history(tracked.id, db_path=db_path)
    assert history[0].price == Decimal(raw_price)


def test_enforces_foreign_keys_and_price_validation(tmp_path: Path) -> None:
    db_path = tmp_path / "prices.db"
    tracked = add_product(
        "DummyJSON",
        "1",
        "https://dummyjson.com/products/1",
        db_path=db_path,
    )

    with pytest.raises(ProductNotFoundError):
        add_price_record(999, Decimal("10.00"), db_path=db_path)

    with pytest.raises(ProductNotFoundError):
        get_price_history(999, db_path=db_path)

    with pytest.raises(ProductNotFoundError):
        get_product(999, db_path=db_path)

    with pytest.raises(StorageError, match="Decimal"):
        add_price_record(
            tracked.id,
            9.99,  # type: ignore[arg-type]
            db_path=db_path,
        )

    with pytest.raises(StorageError, match="não negativo"):
        add_price_record(tracked.id, Decimal("-1.00"), db_path=db_path)

    with pytest.raises(StorageError, match="currency"):
        add_price_record(
            tracked.id,
            Decimal("10.00"),
            currency="BR",
            db_path=db_path,
        )


def test_save_product_compatibility_reuses_product_and_appends_history(
    tmp_path: Path,
    sample_product: Product,
) -> None:
    db_path = tmp_path / "prices.db"
    discounted_product = Product(
        id=1,
        title="Essence Mascara Lash Princess",
        price=Decimal("8.49"),
        category="beauty",
        source="DummyJSON",
    )

    save_product(sample_product, db_path)
    save_product(discounted_product, db_path)

    products = list_products(db_path=db_path)
    assert len(products) == 1
    assert products[0].external_id == "1"
    assert products[0].url == "https://dummyjson.com/products/1"

    history = get_price_history(products[0].id, db_path=db_path)
    assert [item.price for item in history] == [
        Decimal("9.99"),
        Decimal("8.49"),
    ]
    assert all(item.currency == "USD" for item in history)


def test_migrates_v0_1_0_database_preserving_existing_history(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "legacy_prices.db"
    with closing(sqlite3.connect(db_path)) as connection:
        with connection:
            connection.execute(
                """
                CREATE TABLE price_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    price TEXT NOT NULL,
                    category TEXT NOT NULL,
                    source TEXT NOT NULL,
                    collected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.execute(
                """
                INSERT INTO price_history (
                    product_id, title, price, category, source, collected_at
                )
                VALUES (1, 'Título Antigo', '9.99', 'beauty', 'DummyJSON',
                        '2026-12-28 10:00:00')
                """
            )
            connection.execute(
                """
                INSERT INTO price_history (
                    product_id, title, price, category, source, collected_at
                )
                VALUES (1, 'Título Atual', '8.49', 'beauty', 'DummyJSON',
                        '2026-12-29 10:00:00')
                """
            )

    products = list_products(db_path=db_path)
    assert len(products) == 1
    assert products[0].source == "DummyJSON"
    assert products[0].external_id == "1"
    assert products[0].title == "Título Atual"
    assert products[0].url == "https://dummyjson.com/products/1"

    history = get_price_history(products[0].id, db_path=db_path)
    assert [(item.price, item.currency, item.collected_at) for item in history] == [
        (Decimal("9.99"), "USD", "2026-12-28 10:00:00"),
        (Decimal("8.49"), "USD", "2026-12-29 10:00:00"),
    ]

    version = _fetch_all_rows(db_path, "PRAGMA user_version")
    assert version == [(SCHEMA_VERSION,)]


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

    select_products_query = (
        "SELECT id, source, external_id, title FROM products ORDER BY id ASC"
    )
    select_history_query = (
        "SELECT id, product_id, price, currency FROM price_history ORDER BY id ASC"
    )
    expected_products = _fetch_all_rows(
        default_relative_db,
        select_products_query,
    )
    expected_history = _fetch_all_rows(
        default_relative_db,
        select_history_query,
    )
    assert len(expected_products) == 1
    assert len(expected_history) == 1

    another_isolated_db_path = tmp_path / "another" / "prices.db"
    save_product(sample_product, another_isolated_db_path)

    assert another_isolated_db_path.is_file()
    assert (
        _fetch_all_rows(default_relative_db, select_products_query)
        == expected_products
    )
    assert (
        _fetch_all_rows(default_relative_db, select_history_query)
        == expected_history
    )
