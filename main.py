import json
import math
import os
import sqlite3
from contextlib import closing
from datetime import date as date_type
from decimal import Decimal, InvalidOperation

from fastmcp import FastMCP

DB_PATH = os.environ.get(
    "EXPENSE_TRACKER_DB_PATH", os.path.join(os.path.dirname(__file__), "expenses.db")
)
CATEGORIES_PATH = os.path.join(os.path.dirname(__file__), "categories.json")

mcp = FastMCP("ExpenseTracker")


def init_db() -> None:
    with closing(sqlite3.connect(DB_PATH)) as conn, conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                amount_paise INTEGER NOT NULL,
                category TEXT NOT NULL,
                subcategory TEXT DEFAULT '',
                note TEXT DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS wallet(
                id INTEGER PRIMARY KEY CHECK (id = 1),
                balance_paise INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        # Migrate pre-paise databases (REAL rupee columns) once.
        exp_cols = [r[1] for r in conn.execute("PRAGMA table_info(expenses)")]
        if "amount" in exp_cols and "amount_paise" not in exp_cols:
            conn.execute(
                "ALTER TABLE expenses ADD COLUMN amount_paise INTEGER NOT NULL DEFAULT 0"
            )
            conn.execute("UPDATE expenses SET amount_paise = CAST(ROUND(amount * 100) AS INTEGER)")
        wallet_cols = [r[1] for r in conn.execute("PRAGMA table_info(wallet)")]
        if "balance" in wallet_cols and "balance_paise" not in wallet_cols:
            conn.execute(
                "ALTER TABLE wallet ADD COLUMN balance_paise INTEGER NOT NULL DEFAULT 0"
            )
            conn.execute("UPDATE wallet SET balance_paise = CAST(ROUND(balance * 100) AS INTEGER)")
        conn.execute("INSERT OR IGNORE INTO wallet(id, balance_paise) VALUES (1, 0)")


init_db()


def _validate_date(value: str) -> str:
    try:
        date_type.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"date must be in YYYY-MM-DD format, got {value!r}") from exc
    return value


def _validate_amount(value: float) -> float:
    if not math.isfinite(value) or value <= 0:
        raise ValueError("amount must be a finite positive number")
    return value


def _to_paise(value: float) -> int:
    # Decimal(str(...)) avoids binary-float rounding at the boundary.
    try:
        return int((Decimal(str(value)) * 100).to_integral_value())
    except InvalidOperation as exc:
        raise ValueError("amount must be a finite positive number") from exc


def _validate_category(category: str, subcategory: str) -> tuple[str, str]:
    with open(CATEGORIES_PATH, encoding="utf-8") as f:
        taxonomy: dict = json.load(f)
    if category not in taxonomy:
        raise ValueError(f"unknown category {category!r}; see expense://categories")
    if subcategory and subcategory not in taxonomy[category]:
        raise ValueError(
            f"unknown subcategory {subcategory!r} for category {category!r}; "
            "see expense://categories"
        )
    return category, subcategory


@mcp.tool()
def add_expense(
    date: str, amount: float, category: str, subcategory: str = "", note: str = ""
) -> dict:
    """Add a new expense entry to the database."""
    date = _validate_date(date)
    amount = _validate_amount(amount)
    category, subcategory = _validate_category(category.strip(), subcategory.strip())

    with closing(sqlite3.connect(DB_PATH)) as conn, conn:
        cur = conn.execute(
            "INSERT INTO expenses(date, amount_paise, category, subcategory, note) VALUES (?,?,?,?,?)",
            (date, _to_paise(amount), category, subcategory, note),
        )
        return {"status": "ok", "id": cur.lastrowid}


@mcp.tool()
def list_expenses(start_date: str, end_date: str) -> list[dict]:
    """List expense entries within an inclusive date range."""
    start_date = _validate_date(start_date)
    end_date = _validate_date(end_date)

    with closing(sqlite3.connect(DB_PATH)) as conn, conn:
        cur = conn.execute(
            """
            SELECT id, date, amount_paise / 100.0 AS amount, category, subcategory, note
            FROM expenses
            WHERE date BETWEEN ? AND ?
            ORDER BY id ASC
            """,
            (start_date, end_date),
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


@mcp.tool()
def summarize(start_date: str, end_date: str, category: str = "") -> list[dict]:
    """Summarize expenses by category within an inclusive date range."""
    start_date = _validate_date(start_date)
    end_date = _validate_date(end_date)

    with closing(sqlite3.connect(DB_PATH)) as conn, conn:
        query = """
            SELECT category, SUM(amount_paise) / 100.0 AS total_amount
            FROM expenses
            WHERE date BETWEEN ? AND ?
        """
        params: list[str] = [start_date, end_date]

        if category:
            query += " AND category = ?"
            params.append(category)

        query += " GROUP BY category ORDER BY category ASC"

        cur = conn.execute(query, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


@mcp.tool()
def get_balance() -> dict:
    """Get the current wallet balance in Rs."""
    with closing(sqlite3.connect(DB_PATH)) as conn, conn:
        row = conn.execute("SELECT balance_paise FROM wallet WHERE id = 1").fetchone()
        return {"balance": (row[0] if row else 0) / 100.0}


@mcp.tool()
def set_balance(amount: float) -> dict:
    """Set the wallet balance to a specific amount in Rs."""
    if not math.isfinite(amount) or amount < 0:
        raise ValueError("balance must be a finite non-negative number")
    with closing(sqlite3.connect(DB_PATH)) as conn, conn:
        conn.execute("UPDATE wallet SET balance_paise = ? WHERE id = 1", (_to_paise(amount),))
        return {"status": "ok", "new_balance": amount}


@mcp.resource("expense://categories", mime_type="application/json")
def categories() -> str:
    # Read fresh each time so you can edit the file without restarting
    with open(CATEGORIES_PATH, "r", encoding="utf-8") as f:
        return f.read()


if __name__ == "__main__":
    mcp.run(show_banner=False, log_level="ERROR")