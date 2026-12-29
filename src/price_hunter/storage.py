"""Camada de persistência SQLite para produtos monitorados e histórico."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from decimal import Decimal
from pathlib import Path

from price_hunter.models import PriceRecord, Product, TrackedProduct

DEFAULT_DB_PATH = Path("data/prices.db")
SCHEMA_VERSION = 2

_CREATE_PRODUCTS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (source, external_id)
)
"""

_CREATE_PRICE_HISTORY_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    price TEXT NOT NULL,
    currency TEXT NOT NULL DEFAULT 'BRL',
    available INTEGER NOT NULL DEFAULT 1 CHECK (available IN (0, 1)),
    collected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
)
"""

_CREATE_PRICE_HISTORY_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_price_history_product_collected
ON price_history (product_id, collected_at, id)
"""

_PRODUCT_COLUMNS = (
    "id, source, external_id, url, title, category, active, created_at, updated_at"
)
_PRICE_RECORD_COLUMNS = (
    "id, product_id, price, currency, available, collected_at"
)


class StorageError(Exception):
    """Erro base da camada de persistência SQLite."""


class DuplicateProductError(StorageError):
    """Erro lançado ao tentar cadastrar um produto já monitorado."""


class ProductNotFoundError(StorageError):
    """Erro lançado quando o produto solicitado não existe no banco."""


def _validate_non_empty_str(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise StorageError(
            f"O campo '{field_name}' deve ser uma string não vazia."
        )
    return value.strip()


def _validate_positive_int(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise StorageError(
            f"O campo '{field_name}' deve ser um inteiro positivo."
        )
    return value


def _validate_decimal_price(price: Decimal) -> Decimal:
    if isinstance(price, bool) or not isinstance(price, Decimal):
        raise StorageError("O campo 'price' deve ser uma instância de Decimal.")
    if not price.is_finite() or price < Decimal("0"):
        raise StorageError(
            "O campo 'price' deve ser um Decimal finito e não negativo."
        )
    return price


def _validate_currency(currency: str) -> str:
    if not isinstance(currency, str):
        raise StorageError("O campo 'currency' deve ser uma string.")
    normalized = currency.strip().upper()
    if (
        len(normalized) != 3
        or not normalized.isalpha()
        or not normalized.isascii()
    ):
        raise StorageError(
            "O campo 'currency' deve ser um código ISO de 3 letras "
            "(ex.: 'BRL', 'USD')."
        )
    return normalized


def _build_default_url(source: str, external_id: str) -> str:
    if source == "DummyJSON":
        return f"https://dummyjson.com/products/{external_id}"
    return f"https://legacy.local/{source}/{external_id}"


def _has_table(connection: sqlite3.Connection, table_name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _migrate_v1_to_v2(connection: sqlite3.Connection) -> None:
    """Migra banco existente da v0.1.0 para o esquema relacional v2."""
    legacy_rows = connection.execute(
        """
        SELECT product_id, title, price, category, source, collected_at
        FROM price_history
        ORDER BY id ASC
        """
    ).fetchall()

    with connection:
        connection.execute(
            "ALTER TABLE price_history RENAME TO _legacy_price_history_v1"
        )
        connection.execute(_CREATE_PRODUCTS_TABLE_SQL)
        connection.execute(_CREATE_PRICE_HISTORY_TABLE_SQL)
        connection.execute(_CREATE_PRICE_HISTORY_INDEX_SQL)

        product_map: dict[tuple[str, str], int] = {}
        for (
            raw_product_id,
            title,
            price,
            category,
            source,
            collected_at,
        ) in legacy_rows:
            clean_source = str(source)
            external_id = str(raw_product_id)
            key = (clean_source, external_id)
            tracked_id = product_map.get(key)

            if tracked_id is None:
                cursor = connection.execute(
                    """
                    INSERT INTO products (
                        source,
                        external_id,
                        url,
                        title,
                        category,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        clean_source,
                        external_id,
                        _build_default_url(clean_source, external_id),
                        str(title),
                        str(category),
                        str(collected_at),
                        str(collected_at),
                    ),
                )
                tracked_id = int(cursor.lastrowid or 0)
                product_map[key] = tracked_id
            else:
                connection.execute(
                    """
                    UPDATE products
                    SET title = ?, category = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (str(title), str(category), str(collected_at), tracked_id),
                )

            currency = "USD" if clean_source == "DummyJSON" else "BRL"
            connection.execute(
                """
                INSERT INTO price_history (
                    product_id,
                    price,
                    currency,
                    available,
                    collected_at
                )
                VALUES (?, ?, ?, 1, ?)
                """,
                (tracked_id, str(price), currency, str(collected_at)),
            )

        connection.execute("DROP TABLE _legacy_price_history_v1")
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _ensure_schema(connection: sqlite3.Connection) -> None:
    version_row = connection.execute("PRAGMA user_version").fetchone()
    user_version = int(version_row[0]) if version_row is not None else 0

    if user_version == SCHEMA_VERSION:
        return

    if user_version == 0:
        has_legacy = _has_table(connection, "price_history") and not _has_table(
            connection, "products"
        )
        if has_legacy:
            _migrate_v1_to_v2(connection)
            return

        with connection:
            connection.execute(_CREATE_PRODUCTS_TABLE_SQL)
            connection.execute(_CREATE_PRICE_HISTORY_TABLE_SQL)
            connection.execute(_CREATE_PRICE_HISTORY_INDEX_SQL)
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        return

    raise StorageError(
        f"Versão de esquema SQLite não suportada: {user_version}."
    )


@contextmanager
def _open_connection(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Abre conexão SQLite com chaves estrangeiras e esquema v2 garantidos."""
    resolved_path = Path(db_path)
    try:
        resolved_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(resolved_path)) as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            _ensure_schema(connection)
            yield connection
    except StorageError:
        raise
    except sqlite3.Error as exc:
        raise StorageError(f"Erro no banco de dados SQLite: {exc}") from exc
    except OSError as exc:
        raise StorageError(
            f"Erro de acesso ao arquivo do banco: {exc}"
        ) from exc


def _row_to_tracked_product(row: tuple[object, ...]) -> TrackedProduct:
    return TrackedProduct(
        id=int(str(row[0])),
        source=str(row[1]),
        external_id=str(row[2]),
        url=str(row[3]),
        title=str(row[4]),
        category=str(row[5]),
        active=bool(row[6]),
        created_at=str(row[7]),
        updated_at=str(row[8]),
    )


def _row_to_price_record(row: tuple[object, ...]) -> PriceRecord:
    return PriceRecord(
        id=int(str(row[0])),
        product_id=int(str(row[1])),
        price=Decimal(str(row[2])),
        currency=str(row[3]),
        available=bool(row[4]),
        collected_at=str(row[5]),
    )


def _fetch_product_by_id(
    connection: sqlite3.Connection,
    product_id: int,
) -> TrackedProduct:
    row = connection.execute(
        f"SELECT {_PRODUCT_COLUMNS} FROM products WHERE id = ?",
        (product_id,),
    ).fetchone()
    if row is None:
        raise ProductNotFoundError(
            f"Produto com id={product_id} não encontrado."
        )
    return _row_to_tracked_product(row)


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Inicializa ou migra o banco de dados SQLite para o esquema atual."""
    with _open_connection(db_path):
        pass


def add_product(
    source: str,
    external_id: str,
    url: str,
    *,
    title: str = "",
    category: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> TrackedProduct:
    """Cadastra um novo produto para monitoramento evitando duplicidade."""
    clean_source = _validate_non_empty_str(source, "source")
    clean_external_id = _validate_non_empty_str(external_id, "external_id")
    clean_url = _validate_non_empty_str(url, "url")

    if not isinstance(title, str) or not isinstance(category, str):
        raise StorageError("Os campos 'title' e 'category' devem ser strings.")

    clean_title = title.strip() or f"{clean_source} #{clean_external_id}"
    clean_category = category.strip()

    with _open_connection(db_path) as connection:
        try:
            with connection:
                cursor = connection.execute(
                    """
                    INSERT INTO products (
                        source,
                        external_id,
                        url,
                        title,
                        category
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        clean_source,
                        clean_external_id,
                        clean_url,
                        clean_title,
                        clean_category,
                    ),
                )
                product_id = int(cursor.lastrowid or 0)
        except sqlite3.IntegrityError as exc:
            raise DuplicateProductError(
                f"Produto já cadastrado para source={clean_source!r} "
                f"e external_id={clean_external_id!r}."
            ) from exc

        return _fetch_product_by_id(connection, product_id)


def get_product(
    product_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> TrackedProduct:
    """Busca um produto monitorado pelo seu identificador interno."""
    checked_id = _validate_positive_int(product_id, "product_id")
    with _open_connection(db_path) as connection:
        return _fetch_product_by_id(connection, checked_id)


def get_product_by_external_id(
    source: str,
    external_id: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> TrackedProduct | None:
    """Retorna o produto correspondente a (source, external_id), se existir."""
    clean_source = _validate_non_empty_str(source, "source")
    clean_external_id = _validate_non_empty_str(external_id, "external_id")

    with _open_connection(db_path) as connection:
        row = connection.execute(
            f"""
            SELECT {_PRODUCT_COLUMNS}
            FROM products
            WHERE source = ? AND external_id = ?
            """,
            (clean_source, clean_external_id),
        ).fetchone()

    if row is None:
        return None
    return _row_to_tracked_product(row)


def list_products(
    *,
    active_only: bool = False,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[TrackedProduct]:
    """Lista os produtos cadastrados ordenados por ID interno."""
    query = f"SELECT {_PRODUCT_COLUMNS} FROM products"
    if active_only:
        query += " WHERE active = 1"
    query += " ORDER BY id ASC"

    with _open_connection(db_path) as connection:
        rows = connection.execute(query).fetchall()

    return [_row_to_tracked_product(row) for row in rows]


def set_product_active(
    product_id: int,
    *,
    active: bool,
    db_path: Path = DEFAULT_DB_PATH,
) -> TrackedProduct:
    """Ativa ou pausa o monitoramento de um produto cadastrado."""
    checked_id = _validate_positive_int(product_id, "product_id")
    if not isinstance(active, bool):
        raise StorageError("O campo 'active' deve ser booleano.")

    with _open_connection(db_path) as connection:
        _fetch_product_by_id(connection, checked_id)
        with connection:
            connection.execute(
                """
                UPDATE products
                SET active = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (1 if active else 0, checked_id),
            )
        return _fetch_product_by_id(connection, checked_id)


def update_product_metadata(
    product_id: int,
    *,
    title: str,
    category: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> TrackedProduct:
    """Atualiza título e categoria do produto após nova coleta oficial."""
    checked_id = _validate_positive_int(product_id, "product_id")
    clean_title = _validate_non_empty_str(title, "title")
    if not isinstance(category, str):
        raise StorageError("O campo 'category' deve ser uma string.")
    clean_category = category.strip()

    with _open_connection(db_path) as connection:
        _fetch_product_by_id(connection, checked_id)
        with connection:
            connection.execute(
                """
                UPDATE products
                SET title = ?, category = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (clean_title, clean_category, checked_id),
            )
        return _fetch_product_by_id(connection, checked_id)


def add_price_record(
    product_id: int,
    price: Decimal,
    *,
    currency: str = "BRL",
    available: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> PriceRecord:
    """Adiciona uma nova leitura histórica de preço sem sobrescrever anteriores."""
    checked_id = _validate_positive_int(product_id, "product_id")
    checked_price = _validate_decimal_price(price)
    checked_currency = _validate_currency(currency)
    if not isinstance(available, bool):
        raise StorageError("O campo 'available' deve ser booleano.")

    with _open_connection(db_path) as connection:
        try:
            with connection:
                cursor = connection.execute(
                    """
                    INSERT INTO price_history (
                        product_id,
                        price,
                        currency,
                        available
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        checked_id,
                        str(checked_price),
                        checked_currency,
                        1 if available else 0,
                    ),
                )
                record_id = int(cursor.lastrowid or 0)
        except sqlite3.IntegrityError as exc:
            raise ProductNotFoundError(
                f"Produto com id={checked_id} não encontrado."
            ) from exc

        row = connection.execute(
            f"SELECT {_PRICE_RECORD_COLUMNS} FROM price_history WHERE id = ?",
            (record_id,),
        ).fetchone()

    if row is None:
        raise StorageError(
            "Falha ao recuperar o registro de preço recém-gravado."
        )
    return _row_to_price_record(row)


def get_price_history(
    product_id: int,
    *,
    limit: int | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[PriceRecord]:
    """Retorna o histórico cronológico de preços de um produto monitorado."""
    checked_id = _validate_positive_int(product_id, "product_id")
    checked_limit = (
        _validate_positive_int(limit, "limit") if limit is not None else None
    )

    with _open_connection(db_path) as connection:
        _fetch_product_by_id(connection, checked_id)

        if checked_limit is not None:
            rows = connection.execute(
                f"""
                SELECT {_PRICE_RECORD_COLUMNS}
                FROM (
                    SELECT {_PRICE_RECORD_COLUMNS}
                    FROM price_history
                    WHERE product_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                )
                ORDER BY id ASC
                """,
                (checked_id, checked_limit),
            ).fetchall()
        else:
            rows = connection.execute(
                f"""
                SELECT {_PRICE_RECORD_COLUMNS}
                FROM price_history
                WHERE product_id = ?
                ORDER BY id ASC
                """,
                (checked_id,),
            ).fetchall()

    return [_row_to_price_record(row) for row in rows]


def save_product(
    product: Product,
    db_path: Path = DEFAULT_DB_PATH,
) -> PriceRecord:
    """Persiste um Product (compatível com v0.1.0) nas tabelas do esquema v2."""
    checked_price = _validate_decimal_price(product.price)
    clean_source = _validate_non_empty_str(product.source, "source")
    clean_title = _validate_non_empty_str(product.title, "title")
    clean_category = _validate_non_empty_str(product.category, "category")
    external_id = str(product.id)
    currency = "USD" if clean_source == "DummyJSON" else "BRL"
    default_url = _build_default_url(clean_source, external_id)

    existing = get_product_by_external_id(
        clean_source,
        external_id,
        db_path=db_path,
    )
    if existing is None:
        tracked = add_product(
            clean_source,
            external_id,
            default_url,
            title=clean_title,
            category=clean_category,
            db_path=db_path,
        )
    else:
        tracked = update_product_metadata(
            existing.id,
            title=clean_title,
            category=clean_category,
            db_path=db_path,
        )

    return add_price_record(
        tracked.id,
        checked_price,
        currency=currency,
        available=True,
        db_path=db_path,
    )
