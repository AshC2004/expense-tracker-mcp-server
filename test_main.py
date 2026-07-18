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


def test_add_expense_rejects_zero_amount(app):
    with pytest.raises(ValueError, match="amount must be non-zero"):
        app.add_expense.fn("2026-01-15", 0, "food")


def test_add_expense_rejects_empty_category(app):
    with pytest.raises(ValueError, match="category is required"):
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
