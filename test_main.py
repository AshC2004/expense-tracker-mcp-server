import importlib

import pytest


@pytest.fixture()
def app(tmp_path, monkeypatch):
    """Import main.py against a fresh temp database for each test."""
    db_path = tmp_path / "test_expenses.db"
    monkeypatch.setenv("EXPENSE_TRACKER_DB_PATH", str(db_path))

    import main as main_module

    importlib.reload(main_module)
    return main_module


def test_add_expense_creates_row(app):
    result = app.add_expense.fn("2026-01-15", 250.0, "food", "groceries", "weekly shop")
    assert result["status"] == "ok"
    assert result["id"] == 1


def test_add_expense_rejects_bad_date(app):
    with pytest.raises(ValueError, match="date must be in YYYY-MM-DD format"):
        app.add_expense.fn("15-01-2026", 250.0, "food")


def test_add_expense_rejects_non_positive_amount(app):
    with pytest.raises(ValueError, match="finite positive"):
        app.add_expense.fn("2026-01-15", 0, "food")
    with pytest.raises(ValueError, match="finite positive"):
        app.add_expense.fn("2026-01-15", -5.0, "food")


def test_add_expense_rejects_nan_and_inf(app):
    with pytest.raises(ValueError, match="finite positive"):
        app.add_expense.fn("2026-01-15", float("nan"), "food")
    with pytest.raises(ValueError, match="finite positive"):
        app.add_expense.fn("2026-01-15", float("inf"), "food")


def test_add_expense_rejects_unknown_category(app):
    with pytest.raises(ValueError, match="unknown category"):
        app.add_expense.fn("2026-01-15", 100.0, "fodo")


def test_add_expense_rejects_unknown_subcategory(app):
    with pytest.raises(ValueError, match="unknown subcategory"):
        app.add_expense.fn("2026-01-15", 100.0, "food", "groceriesx")


def test_add_expense_rejects_empty_category(app):
    with pytest.raises(ValueError, match="unknown category"):
        app.add_expense.fn("2026-01-15", 100.0, "")


def test_list_expenses_filters_by_date_range(app):
    app.add_expense.fn("2026-01-01", 100.0, "food")
    app.add_expense.fn("2026-02-01", 200.0, "transport")

    rows = app.list_expenses.fn("2026-01-01", "2026-01-31")
    assert len(rows) == 1
    assert rows[0]["category"] == "food"


def test_summarize_groups_by_category(app):
    app.add_expense.fn("2026-01-01", 100.0, "food")
    app.add_expense.fn("2026-01-05", 50.0, "food")
    app.add_expense.fn("2026-01-10", 300.0, "transport")

    summary = app.summarize.fn("2026-01-01", "2026-01-31")
    totals = {row["category"]: row["total_amount"] for row in summary}
    assert totals["food"] == 150.0
    assert totals["transport"] == 300.0


def test_get_and_set_balance(app):
    assert app.get_balance.fn()["balance"] == 0
    result = app.set_balance.fn(5000.0)
    assert result["new_balance"] == 5000.0
    assert app.get_balance.fn()["balance"] == 5000.0


def test_set_balance_rejects_negative_and_nan(app):
    with pytest.raises(ValueError, match="finite non-negative"):
        app.set_balance.fn(-1.0)
    with pytest.raises(ValueError, match="finite non-negative"):
        app.set_balance.fn(float("nan"))


def test_float_sums_are_exact_in_paise(app):
    # 0.1 + 0.2 must total exactly 0.3, not 0.30000000000000004
    app.add_expense.fn("2026-01-01", 0.1, "food")
    app.add_expense.fn("2026-01-02", 0.2, "food")
    summary = app.summarize.fn("2026-01-01", "2026-01-31")
    assert summary[0]["total_amount"] == 0.3


def test_old_real_schema_migrates_to_paise(app):
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(app.DB_PATH)) as conn, conn:
        conn.execute("DROP TABLE expenses")
        conn.execute("DROP TABLE wallet")
        conn.execute(
            "CREATE TABLE expenses(id INTEGER PRIMARY KEY, date TEXT, amount REAL, "
            "category TEXT, subcategory TEXT DEFAULT '', note TEXT DEFAULT '')"
        )
        conn.execute("CREATE TABLE wallet(id INTEGER PRIMARY KEY, balance REAL)")
        conn.execute("INSERT INTO expenses(date, amount, category) VALUES ('2026-01-01', 12.34, 'food')")
        conn.execute("INSERT INTO wallet(id, balance) VALUES (1, 50.55)")
    app.init_db()
    assert app.list_expenses.fn("2026-01-01", "2026-01-31")[0]["amount"] == 12.34
    assert app.get_balance.fn()["balance"] == 50.55
