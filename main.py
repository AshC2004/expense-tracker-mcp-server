import os
import sqlite3
from datetime import date as date_type

from fastmcp import FastMCP

DB_PATH = os.environ.get(
    "EXPENSE_TRACKER_DB_PATH", os.path.join(os.path.dirname(__file__), "expenses.db")
)
CATEGORIES_PATH = os.path.join(os.path.dirname(__file__), "categories.json")

mcp = FastMCP("ExpenseTracker")


def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                amount REAL NOT NULL,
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
                balance REAL NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute("INSERT OR IGNORE INTO wallet(id, balance) VALUES (1, 0)")


init_db()


def _validate_date(value: str) -> str:
    try:
        date_type.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"date must be in YYYY-MM-DD format, got {value!r}") from exc
    return value


def _validate_amount(value: float) -> float:
    if value == 0:
        raise ValueError("amount must be non-zero")
    return value


@mcp.tool()
def add_expense(
    date: str, amount: float, category: str, subcategory: str = "", note: str = ""
) -> dict:
    """Add a new expense entry to the database."""
    date = _validate_date(date)
    amount = _validate_amount(amount)
    if not category.strip():
        raise ValueError("category is required")

    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "INSERT INTO expenses(date, amount, category, subcategory, note) VALUES (?,?,?,?,?)",
            (date, amount, category, subcategory, note),
        )
        return {"status": "ok", "id": cur.lastrowid}


@mcp.tool()
def list_expenses(start_date: str, end_date: str) -> list[dict]:
    """List expense entries within an inclusive date range."""
    start_date = _validate_date(start_date)
    end_date = _validate_date(end_date)

    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            """
            SELECT id, date, amount, category, subcategory, note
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

    with sqlite3.connect(DB_PATH) as conn:
        query = """
            SELECT category, SUM(amount) AS total_amount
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
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT balance FROM wallet WHERE id = 1").fetchone()
        return {"balance": row[0] if row else 0}


@mcp.tool()
def set_balance(amount: float) -> dict:
    """Set the wallet balance to a specific amount in Rs."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("UPDATE wallet SET balance = ? WHERE id = 1", (amount,))
        return {"status": "ok", "new_balance": amount}


@mcp.resource("expense://categories", mime_type="application/json")
def categories() -> str:
    # Read fresh each time so you can edit the file without restarting
    with open(CATEGORIES_PATH, "r", encoding="utf-8") as f:
        return f.read()


if __name__ == "__main__":
    mcp.run(show_banner=False, log_level="ERROR")
