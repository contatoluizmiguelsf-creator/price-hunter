"""Testes automatizados da CLI e da coleta em lote (main.py)."""

from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

from price_hunter.collector import CollectedQuote, CollectorNetworkError
from price_hunter.main import main
from price_hunter.storage import get_price_history, list_products


def _sample_quote(
    external_id: str = "1",
    title: str = "Essence Mascara Lash Princess",
    price: str = "9.99",
    available: bool = True,
) -> CollectedQuote:
    return CollectedQuote(
        source="DummyJSON",
        external_id=external_id,
        title=title,
        price=Decimal(price),
        currency="USD",
        category="beauty",
        available=available,
    )


def test_main_without_arguments_prints_help(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main([])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "price-hunter" in captured.out


def test_add_registers_and_collects_initial_price(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_path = tmp_path / "prices.db"

    with patch(
        "price_hunter.main.collect_product_quote",
        return_value=_sample_quote(),
    ) as mock_collect:
        exit_code = main(
            [
                "add",
                "https://dummyjson.com/products/1?utm_source=test",
                "--db",
                str(db_path),
            ]
        )

    captured = capsys.readouterr()
    assert exit_code == 0
    mock_collect.assert_called_once_with("DummyJSON", "1")
    assert "Essence Mascara Lash Princess" in captured.out
    assert "USD 9.99" in captured.out

    products = list_products(db_path=db_path)
    assert len(products) == 1
    assert products[0].url == "https://dummyjson.com/products/1"

    history = get_price_history(products[0].id, db_path=db_path)
    assert len(history) == 1
    assert history[0].price == Decimal("9.99")


def test_add_no_collect_skips_network_and_registers_product(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "prices.db"

    with patch("price_hunter.main.collect_product_quote") as mock_collect:
        exit_code = main(
            [
                "add",
                "https://dummyjson.com/products/2",
                "--no-collect",
                "--db",
                str(db_path),
            ]
        )

    assert exit_code == 0
    mock_collect.assert_not_called()

    products = list_products(db_path=db_path)
    assert len(products) == 1
    assert products[0].external_id == "2"
    assert get_price_history(products[0].id, db_path=db_path) == []


def test_add_rejects_duplicate_and_failed_initial_fetch_leaves_db_clean(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_path = tmp_path / "prices.db"

    with patch(
        "price_hunter.main.collect_product_quote",
        side_effect=CollectorNetworkError("erro HTTP (status 404)"),
    ):
        failed_code = main(
            [
                "add",
                "https://dummyjson.com/products/999",
                "--db",
                str(db_path),
            ]
        )

    assert failed_code == 1
    assert list_products(db_path=db_path) == []

    main(
        [
            "add",
            "https://dummyjson.com/products/1",
            "--no-collect",
            "--db",
            str(db_path),
        ]
    )
    capsys.readouterr()

    with patch("price_hunter.main.collect_product_quote") as mock_collect:
        dup_code = main(
            [
                "add",
                "https://dummyjson.com/products/1/",
                "--db",
                str(db_path),
            ]
        )

    captured = capsys.readouterr()
    assert dup_code == 1
    mock_collect.assert_not_called()
    assert "já cadastrado" in captured.err


def test_list_pause_and_resume_workflow(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_path = tmp_path / "prices.db"

    assert main(["list", "--db", str(db_path)]) == 0
    assert "Nenhum produto cadastrado." in capsys.readouterr().out

    main(
        [
            "add",
            "https://dummyjson.com/products/1",
            "--no-collect",
            "--db",
            str(db_path),
        ]
    )
    main(
        [
            "add",
            "https://dummyjson.com/products/2",
            "--no-collect",
            "--db",
            str(db_path),
        ]
    )
    assert main(["pause", "2", "--db", str(db_path)]) == 0
    capsys.readouterr()

    assert main(["list", "--active-only", "--db", str(db_path)]) == 0
    active_out = capsys.readouterr().out
    assert "#1" in active_out
    assert "#2" not in active_out

    assert main(["resume", "2", "--db", str(db_path)]) == 0
    assert main(["list", "--db", str(db_path)]) == 0
    all_out = capsys.readouterr().out
    assert "#1" in all_out and "#2" in all_out


def test_collect_batch_isolates_partial_failures(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_path = tmp_path / "prices.db"

    for ext_id in ("1", "2", "3"):
        main(
            [
                "add",
                f"https://dummyjson.com/products/{ext_id}",
                "--no-collect",
                "--db",
                str(db_path),
            ]
        )
    main(["pause", "3", "--db", str(db_path)])
    capsys.readouterr()

    def _fake_collect(source: str, external_id: str) -> CollectedQuote:
        if external_id == "1":
            return _sample_quote("1", "Produto Um", "10.50")
        raise CollectorNetworkError("Timeout simulado")

    with patch(
        "price_hunter.main.collect_product_quote",
        side_effect=_fake_collect,
    ):
        exit_code = main(["collect", "--db", str(db_path)])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert "[OK] #1 Produto Um: USD 10.50" in out
    assert "[ERRO] #2" in out
    assert "1 sucesso(s), 1 falha(s) em 2 produto(s)" in out

    assert len(get_price_history(1, db_path=db_path)) == 1
    assert get_price_history(2, db_path=db_path) == []
    assert get_price_history(3, db_path=db_path) == []


def test_history_and_env_db_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_path = tmp_path / "env_prices.db"
    monkeypatch.setenv("PRICE_HUNTER_DB_PATH", str(db_path))

    with patch(
        "price_hunter.main.collect_product_quote",
        side_effect=[
            _sample_quote("1", "Produto Histórico", "19.90"),
            _sample_quote("1", "Produto Histórico", "15.90", available=False),
        ],
    ):
        assert main(["add", "https://dummyjson.com/products/1"]) == 0
        assert main(["collect"]) == 0

    capsys.readouterr()
    assert main(["history", "1", "--limit", "1"]) == 0
    hist_out = capsys.readouterr().out
    assert "USD 15.90" in hist_out
    assert "indisponível" in hist_out
    assert "USD 19.90" not in hist_out

    assert main(["history", "999"]) == 1
