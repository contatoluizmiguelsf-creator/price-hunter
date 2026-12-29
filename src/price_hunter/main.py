"""Interface de linha de comando (CLI) e orquestração do Price Hunter."""

import argparse
import logging
import os
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from price_hunter.collector import CollectorError, collect_product_quote
from price_hunter.storage import (
    DEFAULT_DB_PATH,
    DuplicateProductError,
    ProductNotFoundError,
    StorageError,
    add_price_record,
    add_product,
    get_price_history,
    get_product,
    get_product_by_external_id,
    list_products,
    set_product_active,
    update_product_metadata,
)
from price_hunter.urls import URLValidationError, parse_product_url

logger = logging.getLogger(__name__)


def configure_logging() -> None:
    """Configura o logging padrão a partir de PRICE_HUNTER_LOG_LEVEL."""
    level_name = os.environ.get("PRICE_HUNTER_LOG_LEVEL", "WARNING").upper()
    level = getattr(logging, level_name, logging.WARNING)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def _format_source_label(source: str) -> str:
    if source == "DummyJSON":
        return "DummyJSON (dados fictícios)"
    return source


def _resolve_db_path(args: argparse.Namespace) -> Path:
    cli_db = getattr(args, "db", None)
    if isinstance(cli_db, Path):
        return cli_db

    env_db = os.environ.get("PRICE_HUNTER_DB_PATH", "").strip()
    if env_db:
        return Path(env_db)

    return DEFAULT_DB_PATH


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--db",
        type=Path,
        default=argparse.SUPPRESS,
        help="Caminho personalizado para o arquivo SQLite.",
    )

    parser = argparse.ArgumentParser(
        prog="price-hunter",
        description="Monitoramento seguro de preços via fontes oficiais.",
        parents=[common],
    )
    subparsers = parser.add_subparsers(dest="command")

    add_parser = subparsers.add_parser(
        "add",
        parents=[common],
        help="Cadastra um produto para monitoramento a partir de sua URL.",
    )
    add_parser.add_argument("url", help="URL HTTPS do produto.")
    add_parser.add_argument(
        "--no-collect",
        action="store_true",
        help="Apenas cadastra o produto sem realizar a coleta inicial.",
    )

    list_parser = subparsers.add_parser(
        "list",
        parents=[common],
        help="Lista os produtos cadastrados no banco local.",
    )
    list_parser.add_argument(
        "--active-only",
        action="store_true",
        help="Exibe somente produtos com monitoramento ativo.",
    )

    collect_parser = subparsers.add_parser(
        "collect",
        parents=[common],
        help="Coleta preços atuais dos produtos ativos em lote.",
    )
    collect_parser.add_argument(
        "--id",
        dest="product_id",
        type=int,
        default=None,
        help="Coleta apenas o produto com o ID interno informado.",
    )
    collect_parser.add_argument(
        "--delay",
        type=float,
        default=0.0,
        help="Intervalo em segundos entre requisições consecutivas.",
    )

    history_parser = subparsers.add_parser(
        "history",
        parents=[common],
        help="Exibe o histórico de preços de um produto cadastrado.",
    )
    history_parser.add_argument(
        "product_id",
        type=int,
        help="ID interno do produto cadastrado.",
    )
    history_parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Quantidade máxima de leituras mais recentes a exibir.",
    )

    pause_parser = subparsers.add_parser(
        "pause",
        parents=[common],
        help="Pausa o monitoramento periódico de um produto.",
    )
    pause_parser.add_argument("product_id", type=int, help="ID do produto.")

    resume_parser = subparsers.add_parser(
        "resume",
        parents=[common],
        help="Reativa o monitoramento periódico de um produto.",
    )
    resume_parser.add_argument("product_id", type=int, help="ID do produto.")

    return parser


def _handle_add(args: argparse.Namespace, db_path: Path) -> int:
    parsed = parse_product_url(args.url)

    existing = get_product_by_external_id(
        parsed.source,
        parsed.external_id,
        db_path=db_path,
    )
    if existing is not None:
        print(
            f"Erro: produto já cadastrado com ID #{existing.id} "
            f"({existing.title}).",
            file=sys.stderr,
        )
        return 1

    if args.no_collect:
        tracked = add_product(
            parsed.source,
            parsed.external_id,
            parsed.canonical_url,
            db_path=db_path,
        )
        print("Produto cadastrado com sucesso (coleta inicial adiada):")
        print(f"  ID     : #{tracked.id}")
        print(f"  Fonte  : {_format_source_label(tracked.source)}")
        print(f"  Título : {tracked.title}")
        print(f"  URL    : {tracked.url}")
        return 0

    quote = collect_product_quote(parsed.source, parsed.external_id)
    tracked = add_product(
        parsed.source,
        parsed.external_id,
        parsed.canonical_url,
        title=quote.title,
        category=quote.category,
        db_path=db_path,
    )
    record = add_price_record(
        tracked.id,
        quote.price,
        currency=quote.currency,
        available=quote.available,
        db_path=db_path,
    )

    print("Produto cadastrado e coletado com sucesso:")
    print(f"  ID        : #{tracked.id}")
    print(f"  Fonte     : {_format_source_label(tracked.source)}")
    print(f"  Título    : {tracked.title}")
    print(f"  Categoria : {tracked.category}")
    print(f"  Preço     : {record.currency} {record.price}")
    print(f"  URL       : {tracked.url}")
    return 0


def _handle_list(args: argparse.Namespace, db_path: Path) -> int:
    products = list_products(active_only=args.active_only, db_path=db_path)
    if not products:
        print("Nenhum produto cadastrado.")
        return 0

    print(f"Produtos monitorados ({len(products)}):")
    for item in products:
        status = "ATIVO" if item.active else "PAUSADO"
        print(
            f"  #{item.id} | [{status}] | {item.source} | "
            f"{item.title} | {item.url}"
        )
    return 0


def _handle_collect(args: argparse.Namespace, db_path: Path) -> int:
    if args.delay < 0:
        print(
            "Erro: o parâmetro --delay não pode ser negativo.",
            file=sys.stderr,
        )
        return 1

    if args.product_id is not None:
        products = [get_product(args.product_id, db_path=db_path)]
    else:
        products = list_products(active_only=True, db_path=db_path)

    if not products:
        print("Nenhum produto ativo para coleta.")
        return 0

    success_count = 0
    failure_count = 0

    for index, item in enumerate(products):
        if index > 0 and args.delay > 0:
            time.sleep(args.delay)

        try:
            quote = collect_product_quote(item.source, item.external_id)
            updated = update_product_metadata(
                item.id,
                title=quote.title,
                category=quote.category,
                db_path=db_path,
            )
            record = add_price_record(
                updated.id,
                quote.price,
                currency=quote.currency,
                available=quote.available,
                db_path=db_path,
            )
            suffix = "" if record.available else " (indisponível)"
            print(
                f"[OK] #{updated.id} {updated.title}: "
                f"{record.currency} {record.price}{suffix}"
            )
            success_count += 1
        except (CollectorError, StorageError) as exc:
            logger.warning("Falha ao coletar produto #%s: %s", item.id, exc)
            print(f"[ERRO] #{item.id} ({item.title}): {exc}")
            failure_count += 1

    print(
        f"Resumo da coleta: {success_count} sucesso(s), "
        f"{failure_count} falha(s) em {len(products)} produto(s)."
    )
    return 0 if failure_count == 0 else 1


def _handle_history(args: argparse.Namespace, db_path: Path) -> int:
    product = get_product(args.product_id, db_path=db_path)
    records = get_price_history(
        product.id,
        limit=args.limit,
        db_path=db_path,
    )

    status = "ATIVO" if product.active else "PAUSADO"
    print(f"Histórico de preços — #{product.id} {product.title}")
    print(
        f"Fonte: {_format_source_label(product.source)} | Status: {status}"
    )
    print(f"URL: {product.url}")

    if not records:
        print("Nenhuma leitura de preço registrada ainda.")
        return 0

    for rec in records:
        availability = "disponível" if rec.available else "indisponível"
        print(
            f"  {rec.collected_at} | {rec.currency} {rec.price} | "
            f"{availability}"
        )
    return 0


def _handle_set_active(
    product_id: int,
    *,
    active: bool,
    db_path: Path,
) -> int:
    updated = set_product_active(product_id, active=active, db_path=db_path)
    action = "reativado" if updated.active else "pausado"
    print(
        f"Monitoramento {action} para #{updated.id} ({updated.title})."
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Executa a CLI do Price Hunter e retorna o código de saída."""
    configure_logging()
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return 0

    db_path = _resolve_db_path(args)

    try:
        if args.command == "add":
            return _handle_add(args, db_path)
        if args.command == "list":
            return _handle_list(args, db_path)
        if args.command == "collect":
            return _handle_collect(args, db_path)
        if args.command == "history":
            return _handle_history(args, db_path)
        if args.command == "pause":
            return _handle_set_active(
                args.product_id,
                active=False,
                db_path=db_path,
            )
        if args.command == "resume":
            return _handle_set_active(
                args.product_id,
                active=True,
                db_path=db_path,
            )
    except (
        URLValidationError,
        DuplicateProductError,
        ProductNotFoundError,
        CollectorError,
        StorageError,
    ) as exc:
        logger.debug("Erro tratado na CLI: %s", exc)
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
    except Exception:
        logger.exception("Erro inesperado durante a execução.")
        print("Erro inesperado durante a execução.", file=sys.stderr)
        return 1

    return 0


def run() -> None:
    """Ponto de entrada para script de console do pyproject.toml."""
    raise SystemExit(main())


if __name__ == "__main__":
    run()
