"""Database layer for the Nepali Expense Tracker.

Everything here uses only the Python standard library (``sqlite3``).
Amounts are stored as integer paisa (1 NPR = 100 paisa) so totals never
suffer floating-point rounding errors.
"""

from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

# Suggested categories. The CLI accepts any non-empty category, but these
# are the ones shown in help text and used by the demo seed data.
CATEGORIES = [
    "food",
    "transport",
    "rent",
    "study",
    "entertainment",
    "health",
    "shopping",
    "other",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    spent_on TEXT NOT NULL,          -- ISO date, YYYY-MM-DD (AD)
    category TEXT NOT NULL,
    amount_paisa INTEGER NOT NULL CHECK (amount_paisa > 0),
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS budgets (
    month TEXT PRIMARY KEY,          -- YYYY-MM
    amount_paisa INTEGER NOT NULL CHECK (amount_paisa > 0)
);
"""


@dataclass(frozen=True)
class Expense:
    """One recorded expense."""

    id: int
    spent_on: str  # YYYY-MM-DD
    category: str
    amount_paisa: int
    note: str = ""

    @property
    def amount_npr(self) -> float:
        return self.amount_paisa / 100


def npr_to_paisa(amount_npr: float) -> int:
    """Convert an NPR amount to integer paisa, rounding to the nearest paisa."""
    return int(round(amount_npr * 100))


def format_npr(amount_paisa: int) -> str:
    """Format integer paisa as NPR, e.g. 125050 -> 'NPR 1,250.50'."""
    return f"NPR {amount_paisa / 100:,.2f}"


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open (creating if needed) the SQLite database and ensure the schema."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def add_expense(
    conn: sqlite3.Connection,
    spent_on: str,
    category: str,
    amount_npr: float,
    note: str = "",
) -> Expense:
    """Insert an expense and return it. Raises ValueError on bad input."""
    # Validate the date is a real calendar date in ISO format.
    try:
        date.fromisoformat(spent_on)
    except ValueError as exc:
        raise ValueError(f"Invalid date '{spent_on}': use YYYY-MM-DD.") from exc
    category = category.strip().lower()
    if not category:
        raise ValueError("Category must not be empty.")
    if amount_npr <= 0:
        raise ValueError("Amount must be greater than 0.")
    amount_paisa = npr_to_paisa(amount_npr)
    if amount_paisa <= 0:
        raise ValueError("Amount is too small (rounds to 0 paisa).")
    cur = conn.execute(
        "INSERT INTO expenses (spent_on, category, amount_paisa, note)"
        " VALUES (?, ?, ?, ?)",
        (spent_on, category, amount_paisa, note.strip()),
    )
    conn.commit()
    return Expense(cur.lastrowid, spent_on, category, amount_paisa, note.strip())


def list_expenses(
    conn: sqlite3.Connection,
    month: str | None = None,
    category: str | None = None,
    limit: int | None = None,
) -> list[Expense]:
    """Return expenses, newest first, optionally filtered by month/category."""
    query = "SELECT * FROM expenses"
    conditions: list[str] = []
    params: list[object] = []
    if month is not None:
        conditions.append("substr(spent_on, 1, 7) = ?")
        params.append(month)
    if category is not None:
        conditions.append("category = ?")
        params.append(category.strip().lower())
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY spent_on DESC, id DESC"
    if limit is not None:
        query += " LIMIT ?"
        params.append(limit)
    rows = conn.execute(query, params).fetchall()
    return [
        Expense(r["id"], r["spent_on"], r["category"], r["amount_paisa"], r["note"])
        for r in rows
    ]


def delete_expense(conn: sqlite3.Connection, expense_id: int) -> bool:
    """Delete an expense by id. Returns True if a row was deleted."""
    cur = conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
    conn.commit()
    return cur.rowcount > 0


def total_spent(conn: sqlite3.Connection, month: str | None = None) -> int:
    """Total spent in paisa, optionally for one month (YYYY-MM)."""
    if month is not None:
        row = conn.execute(
            "SELECT COALESCE(SUM(amount_paisa), 0) AS total FROM expenses"
            " WHERE substr(spent_on, 1, 7) = ?",
            (month,),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT COALESCE(SUM(amount_paisa), 0) AS total FROM expenses"
        ).fetchone()
    return int(row["total"])


def monthly_summary(conn: sqlite3.Connection, month: str) -> dict[str, int]:
    """Total spent per category (in paisa) for a month (YYYY-MM)."""
    rows = conn.execute(
        "SELECT category, SUM(amount_paisa) AS total FROM expenses"
        " WHERE substr(spent_on, 1, 7) = ? GROUP BY category"
        " ORDER BY total DESC",
        (month,),
    ).fetchall()
    return {r["category"]: int(r["total"]) for r in rows}


def set_budget(conn: sqlite3.Connection, month: str, amount_npr: float) -> None:
    """Set (or replace) the monthly budget for YYYY-MM. Raises ValueError."""
    if len(month) != 7 or month[4] != "-":
        raise ValueError(f"Invalid month '{month}': use YYYY-MM.")
    try:
        month_date = date.fromisoformat(month + "-01")
    except ValueError as exc:
        raise ValueError(f"Invalid month '{month}': use YYYY-MM.") from exc
    if month_date.month < 1:  # pragma: no cover - fromisoformat already guards
        raise ValueError(f"Invalid month '{month}'.")
    if amount_npr <= 0:
        raise ValueError("Budget must be greater than 0.")
    conn.execute(
        "INSERT INTO budgets (month, amount_paisa) VALUES (?, ?)"
        " ON CONFLICT(month) DO UPDATE SET amount_paisa = excluded.amount_paisa",
        (month, npr_to_paisa(amount_npr)),
    )
    conn.commit()


def get_budget(conn: sqlite3.Connection, month: str) -> int | None:
    """Monthly budget in paisa for YYYY-MM, or None if not set."""
    row = conn.execute(
        "SELECT amount_paisa FROM budgets WHERE month = ?", (month,)
    ).fetchone()
    return int(row["amount_paisa"]) if row else None


def budget_status(conn: sqlite3.Connection, month: str) -> dict:
    """Budget check for a month: budget, spent, remaining, over-budget flag."""
    budget = get_budget(conn, month)
    spent = total_spent(conn, month)
    return {
        "month": month,
        "budget_paisa": budget,
        "spent_paisa": spent,
        "remaining_paisa": (budget - spent) if budget is not None else None,
        "over_budget": budget is not None and spent > budget,
    }


def export_csv(conn: sqlite3.Connection, csv_path: str | Path) -> int:
    """Export all expenses to CSV (newest first). Returns rows written."""
    expenses = list_expenses(conn)
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "date", "category", "amount_npr", "note"])
        for e in expenses:
            writer.writerow([e.id, e.spent_on, e.category, f"{e.amount_npr:.2f}", e.note])
    return len(expenses)
