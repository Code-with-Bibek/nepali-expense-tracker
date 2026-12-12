"""Database layer for the Nepali Expense Tracker.

Everything here uses only the Python standard library (``sqlite3``).
Amounts are stored as integer paisa (1 NPR = 100 paisa) so totals never
suffer floating-point rounding errors. Conversion from NPR uses
``decimal.Decimal`` with ROUND_HALF_UP, so 10.005 NPR becomes 1001 paisa
(the way a shopkeeper rounds), not 1000 (Python's banker's rounding).
"""

from __future__ import annotations

import csv
import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

# The only accepted categories. Anything else is rejected with a helpful
# error (see validate_category). "other" is the escape hatch for spending
# that fits nowhere else; free-text categories used to silently create
# junk buckets like "0" or "99" that broke every summary.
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

# Nepali (Devanagari) label for each category, shown by `categories`.
CATEGORY_NEPALI = {
    "food": "खाना",
    "transport": "यातायात",
    "rent": "भाडा",
    "study": "अध्ययन",
    "entertainment": "मनोरञ्जन",
    "health": "स्वास्थ्य",
    "shopping": "किनमेल",
    "other": "अन्य",
}

# A single expense larger than this is almost certainly a typo
# (an extra zero, or a yearly figure typed as one expense).
# NPR 10 crore covers any realistic student / small-shop expense.
MAX_AMOUNT_NPR = 100_000_000

# Notes are free text, but a 5000-character note is a paste accident.
MAX_NOTE_CHARS = 500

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
    """Convert an NPR amount to integer paisa, rounding half-up.

    Uses Decimal on the string form so 19.99 -> 1999 and 10.005 -> 1001.
    Raises ValueError for NaN / infinity / non-numeric input.
    """
    if isinstance(amount_npr, bool):
        raise ValueError(f"'{amount_npr}' is not a valid amount.")
    if isinstance(amount_npr, str) and ("_" in amount_npr or "," in amount_npr):
        raise ValueError(f"'{amount_npr}' is not a valid amount.")
    try:
        dec = Decimal(str(amount_npr).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"'{amount_npr}' is not a valid amount.") from exc
    if not dec.is_finite():
        raise ValueError(f"'{amount_npr}' is not a finite amount.")
    return int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_npr(amount_paisa: int) -> str:
    """Format integer paisa as NPR, e.g. 125050 -> 'NPR 1,250.50'."""
    sign = "-" if amount_paisa < 0 else ""
    rupees, paisa = divmod(abs(int(amount_paisa)), 100)
    return f"NPR {sign}{rupees:,}.{paisa:02d}"


def valid_month(month: str) -> bool:
    """True if `month` is a real YYYY-MM month (month 01-12)."""
    if not isinstance(month, str) or len(month) != 7 or month[4] != "-":
        return False
    try:
        date.fromisoformat(month + "-01")
    except ValueError:
        return False
    return True


def validate_month(month: str) -> str:
    """Return `month` or raise ValueError if it is not a real YYYY-MM."""
    if not valid_month(month):
        raise ValueError(f"Invalid month '{month}': use YYYY-MM (month 01-12).")
    return month


def validate_date(spent_on: str) -> str:
    """Return `spent_on` or raise ValueError if not a real YYYY-MM-DD date."""
    # Strict YYYY-MM-DD only. date.fromisoformat also accepts the basic
    # form "20261210" and week dates "2026-W50-3"; storing those verbatim
    # made the expense invisible to every month filter (substr(spent_on,
    # 1, 7) never equals "2026-12"), so it silently vanished from
    # summaries and monthly totals while still existing in the database.
    if not isinstance(spent_on, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", spent_on):
        raise ValueError(f"Invalid date '{spent_on}': use YYYY-MM-DD.")
    try:
        return date.fromisoformat(spent_on).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid date '{spent_on}': use YYYY-MM-DD.") from exc


def validate_category(category: str) -> str:
    """Normalise and validate a category, or raise ValueError.

    Rejects empty values, numbers like "0"/"99", and typos. Suggests the
    closest valid category when one is close (e.g. "fod" -> "food").
    """
    if category is None:
        raise ValueError("Category must not be empty.")
    cleaned = category.strip().lower()
    if not cleaned:
        raise ValueError("Category must not be empty.")
    if cleaned in CATEGORIES:
        return cleaned
    import difflib

    close = difflib.get_close_matches(cleaned, CATEGORIES, n=1, cutoff=0.6)
    hint = f" Did you mean '{close[0]}'?" if close else ""
    raise ValueError(
        f"Unknown category '{category}'.{hint} "
        f"Valid categories: {', '.join(CATEGORIES)}."
    )


def validate_amount(amount_npr: float) -> int:
    """Validate an NPR amount and return it as integer paisa."""
    try:
        amount_paisa = npr_to_paisa(amount_npr)
    except ValueError:
        raise
    except (OverflowError, TypeError) as exc:
        raise ValueError(f"'{amount_npr}' is not a valid amount.") from exc
    if amount_paisa <= 0:
        raise ValueError("Amount must be greater than 0.")
    if amount_paisa > MAX_AMOUNT_NPR * 100:
        raise ValueError(
            f"Amount is too large (over NPR {MAX_AMOUNT_NPR:,}). "
            "Check for an extra zero."
        )
    return amount_paisa


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open (creating if needed) the SQLite database and ensure the schema.

    Raises OSError with a plain message if the file cannot be opened
    (e.g. the parent directory does not exist).
    """
    try:
        conn = sqlite3.connect(db_path)
    except sqlite3.OperationalError as exc:
        raise OSError(f"Cannot open database '{db_path}': {exc}") from exc
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    except sqlite3.Error as exc:
        conn.close()
        raise OSError(
            f"Cannot open database '{db_path}': {exc}. "
            "The file may be corrupt or not a SQLite database."
        ) from exc
    return conn


def backup(conn: sqlite3.Connection, backup_path: str | Path) -> None:
    """Write a consistent copy of the database to `backup_path`."""
    try:
        dest = sqlite3.connect(backup_path)
    except sqlite3.OperationalError as exc:
        raise OSError(f"Cannot write backup '{backup_path}': {exc}") from exc
    try:
        conn.backup(dest)
    except sqlite3.Error as exc:
        raise OSError(f"Cannot write backup '{backup_path}': {exc}") from exc
    finally:
        dest.close()


def add_expense(
    conn: sqlite3.Connection,
    spent_on: str,
    category: str,
    amount_npr: float,
    note: str = "",
) -> Expense:
    """Insert an expense and return it. Raises ValueError on bad input."""
    validate_date(spent_on)
    category = validate_category(category)
    amount_paisa = validate_amount(amount_npr)
    note = (note or "").strip()
    if len(note) > MAX_NOTE_CHARS:
        raise ValueError(
            f"Note is too long ({len(note)} characters, max {MAX_NOTE_CHARS})."
        )
    cur = conn.execute(
        "INSERT INTO expenses (spent_on, category, amount_paisa, note)"
        " VALUES (?, ?, ?, ?)",
        (spent_on, category, amount_paisa, note),
    )
    conn.commit()
    return Expense(cur.lastrowid, spent_on, category, amount_paisa, note)


def find_duplicates(
    conn: sqlite3.Connection,
    spent_on: str,
    category: str,
    amount_paisa: int,
    note: str = "",
) -> list[Expense]:
    """Expenses identical to the given one (same date, category, amount, note)."""
    rows = conn.execute(
        "SELECT * FROM expenses WHERE spent_on = ? AND category = ?"
        " AND amount_paisa = ? AND note = ? ORDER BY id",
        (spent_on, category, amount_paisa, note),
    ).fetchall()
    return [
        Expense(r["id"], r["spent_on"], r["category"], r["amount_paisa"], r["note"])
        for r in rows
    ]


def get_expense(conn: sqlite3.Connection, expense_id: int) -> Expense | None:
    """One expense by id, or None."""
    row = conn.execute(
        "SELECT * FROM expenses WHERE id = ?", (expense_id,)
    ).fetchone()
    if row is None:
        return None
    return Expense(row["id"], row["spent_on"], row["category"],
                   row["amount_paisa"], row["note"])


def update_expense(
    conn: sqlite3.Connection,
    expense_id: int,
    *,
    spent_on: str | None = None,
    category: str | None = None,
    amount_npr: float | None = None,
    note: str | None = None,
) -> Expense | None:
    """Update the given fields of an expense. Returns it, or None if missing.

    Raises ValueError on bad input. Fields left as None are unchanged.
    """
    current = get_expense(conn, expense_id)
    if current is None:
        return None
    new_date = validate_date(spent_on) if spent_on is not None else current.spent_on
    new_cat = validate_category(category) if category is not None else current.category
    new_paisa = (
        validate_amount(amount_npr) if amount_npr is not None
        else current.amount_paisa
    )
    new_note = current.note
    if note is not None:
        new_note = note.strip()
        if len(new_note) > MAX_NOTE_CHARS:
            raise ValueError(
                f"Note is too long ({len(new_note)} characters, max {MAX_NOTE_CHARS})."
            )
    conn.execute(
        "UPDATE expenses SET spent_on = ?, category = ?, amount_paisa = ?,"
        " note = ? WHERE id = ?",
        (new_date, new_cat, new_paisa, new_note, expense_id),
    )
    conn.commit()
    return Expense(expense_id, new_date, new_cat, new_paisa, new_note)


def list_expenses(
    conn: sqlite3.Connection,
    month: str | None = None,
    category: str | None = None,
    limit: int | None = None,
) -> list[Expense]:
    """Return expenses, newest first, optionally filtered by month/category."""
    if month is not None:
        validate_month(month)
    if category is not None:
        category = validate_category(category)
    query = "SELECT * FROM expenses"
    conditions: list[str] = []
    params: list[object] = []
    if month is not None:
        conditions.append("substr(spent_on, 1, 7) = ?")
        params.append(month)
    if category is not None:
        conditions.append("category = ?")
        params.append(category)
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY spent_on DESC, id DESC"
    if limit is not None:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
            raise ValueError("Limit must be a non-negative integer.")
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
        validate_month(month)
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
    validate_month(month)
    rows = conn.execute(
        "SELECT category, SUM(amount_paisa) AS total FROM expenses"
        " WHERE substr(spent_on, 1, 7) = ? GROUP BY category"
        " ORDER BY total DESC",
        (month,),
    ).fetchall()
    return {r["category"]: int(r["total"]) for r in rows}


def category_totals(conn: sqlite3.Connection) -> dict[str, int]:
    """All-time total spent per category (in paisa), highest first."""
    rows = conn.execute(
        "SELECT category, SUM(amount_paisa) AS total FROM expenses"
        " GROUP BY category ORDER BY total DESC"
    ).fetchall()
    return {r["category"]: int(r["total"]) for r in rows}


def largest_expense(conn: sqlite3.Connection, month: str | None = None) -> Expense | None:
    """The single biggest expense, optionally within one month."""
    if month is not None:
        validate_month(month)
        row = conn.execute(
            "SELECT * FROM expenses WHERE substr(spent_on, 1, 7) = ?"
            " ORDER BY amount_paisa DESC, id DESC LIMIT 1",
            (month,),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM expenses ORDER BY amount_paisa DESC, id DESC LIMIT 1"
        ).fetchone()
    if row is None:
        return None
    return Expense(row["id"], row["spent_on"], row["category"],
                   row["amount_paisa"], row["note"])


def count_expenses(conn: sqlite3.Connection) -> int:
    """Number of expenses stored."""
    row = conn.execute("SELECT COUNT(*) AS n FROM expenses").fetchone()
    return int(row["n"])


def set_budget(conn: sqlite3.Connection, month: str, amount_npr: float) -> None:
    """Set (or replace) the monthly budget for YYYY-MM. Raises ValueError."""
    validate_month(month)
    amount_paisa = validate_amount(amount_npr)
    conn.execute(
        "INSERT INTO budgets (month, amount_paisa) VALUES (?, ?)"
        " ON CONFLICT(month) DO UPDATE SET amount_paisa = excluded.amount_paisa",
        (month, amount_paisa),
    )
    conn.commit()


def get_budget(conn: sqlite3.Connection, month: str) -> int | None:
    """Monthly budget in paisa for YYYY-MM, or None if not set."""
    validate_month(month)
    row = conn.execute(
        "SELECT amount_paisa FROM budgets WHERE month = ?", (month,)
    ).fetchone()
    return int(row["amount_paisa"]) if row else None


def budget_status(conn: sqlite3.Connection, month: str) -> dict:
    """Budget check for a month: budget, spent, remaining, over-budget flag."""
    validate_month(month)
    budget = get_budget(conn, month)
    spent = total_spent(conn, month)
    return {
        "month": month,
        "budget_paisa": budget,
        "spent_paisa": spent,
        "remaining_paisa": (budget - spent) if budget is not None else None,
        "over_budget": budget is not None and spent > budget,
    }


_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe_note(note: str) -> str:
    """Neutralise spreadsheet formula injection in an exported note.

    A note like "=cmd|..." would run as a formula when the CSV is opened
    in Excel/Sheets. Prefixing a single quote makes it plain text;
    import_csv strips that quote back off, so export/import round-trips.
    """
    return "'" + note if note.startswith(_CSV_FORMULA_PREFIXES) else note


def _csv_unsafe_note(note: str) -> str:
    if note.startswith("'") and note[1:].startswith(_CSV_FORMULA_PREFIXES):
        return note[1:]
    return note


def export_csv(conn: sqlite3.Connection, csv_path: str | Path) -> int:
    """Export all expenses to CSV (newest first). Returns rows written."""
    expenses = list_expenses(conn)
    try:
        f = open(csv_path, "w", newline="", encoding="utf-8")
    except OSError as exc:
        raise OSError(f"Cannot write CSV '{csv_path}': {exc}") from exc
    with f:
        writer = csv.writer(f)
        writer.writerow(["id", "date", "category", "amount_npr", "note"])
        for e in expenses:
            writer.writerow([e.id, e.spent_on, e.category, f"{e.amount_npr:.2f}", _csv_safe_note(e.note)])
    return len(expenses)


def import_csv(
    conn: sqlite3.Connection, csv_path: str | Path
) -> dict[str, int | list[str]]:
    """Import expenses from a CSV in the export format.

    Returns {"added": n, "skipped_duplicates": n, "skipped_bad": n,
    "errors": [...]}. A bad row never stops the import; its reason is
    recorded in "errors" (at most the first 10 are kept in full detail).
    Exact duplicates of rows already in the database are skipped.
    """
    added = skipped_dup = skipped_bad = 0
    errors: list[str] = []
    try:
        f = open(csv_path, newline="", encoding="utf-8")
    except OSError as exc:
        raise OSError(f"Cannot read CSV '{csv_path}': {exc}") from exc
    with f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None or "amount_npr" not in reader.fieldnames:
            raise ValueError(
                f"'{csv_path}' does not look like an expense CSV "
                "(missing 'amount_npr' column)."
            )
        for lineno, row in enumerate(reader, start=2):
            try:
                spent_on = (row.get("date") or "").strip()
                category = (row.get("category") or "").strip()
                # Keep the amount as text so Decimal sees exactly what the
                # CSV says (float("10.005") style detours can shift paisa).
                amount = (row.get("amount_npr") or "").strip()
                note = _csv_unsafe_note((row.get("note") or "").strip())
                validate_date(spent_on)
                category = validate_category(category)
                amount_paisa = validate_amount(amount)
                if len(note) > MAX_NOTE_CHARS:
                    raise ValueError("note too long")
            except (ValueError, TypeError) as exc:
                skipped_bad += 1
                if len(errors) < 10:
                    errors.append(f"row {lineno}: {exc}")
                continue
            if find_duplicates(conn, spent_on, category, amount_paisa, note):
                skipped_dup += 1
                continue
            conn.execute(
                "INSERT INTO expenses (spent_on, category, amount_paisa, note)"
                " VALUES (?, ?, ?, ?)",
                (spent_on, category, amount_paisa, note),
            )
            added += 1
    conn.commit()
    return {
        "added": added,
        "skipped_duplicates": skipped_dup,
        "skipped_bad": skipped_bad,
        "errors": errors,
    }
