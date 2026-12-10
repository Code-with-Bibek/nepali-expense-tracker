"""Command-line interface for the Nepali Expense Tracker.

Usage examples (run from the project root)::

    python -m expense_tracker add --date 2026-12-10 --category food \\
        --amount 350 --note "momo lunch"
    python -m expense_tracker list
    python -m expense_tracker summary --month 2026-12
    python -m expense_tracker budget set --month 2026-12 --amount 15000
    python -m expense_tracker budget check --month 2026-12
    python -m expense_tracker export --file expenses.csv
    python -m expense_tracker delete --id 3
    python -m expense_tracker seed

All amounts are in NPR. Dates are AD (Gregorian) YYYY-MM-DD — see the
README for why there is no Bikram Sambat conversion yet.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from . import __version__, db

DEFAULT_DB = Path("expenses.db")
DEMO_EXPENSES = [
    ("2026-12-01", "food", 350.00, "momo lunch in Baneshwor"),
    ("2026-12-02", "transport", 50.00, "micro bus fare"),
    ("2026-12-03", "study", 1200.00, "Python book"),
    ("2026-12-05", "food", 800.00, "weekly groceries"),
    ("2026-12-08", "entertainment", 500.00, "movie with friends"),
]


def _amount(value: str) -> float:
    """argparse type: parse an NPR amount, rejecting bad/negative input."""
    try:
        amount = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"'{value}' is not a number — give the amount in NPR, e.g. 350"
        ) from None
    if amount <= 0:
        raise argparse.ArgumentTypeError("amount must be greater than 0 NPR")
    return amount


def _month(value: str) -> str:
    """argparse type: validate a YYYY-MM month."""
    parts = value.split("-")
    if len(parts) != 2 or len(parts[0]) != 4 or len(parts[1]) != 2:
        raise argparse.ArgumentTypeError(f"'{value}' is not YYYY-MM")
    try:
        date.fromisoformat(value + "-01")
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{value}' is not a real month") from None
    return value


def _db_path(args: argparse.Namespace) -> Path:
    return Path(args.db) if args.db else DEFAULT_DB


def cmd_add(args: argparse.Namespace) -> int:
    conn = db.connect(_db_path(args))
    try:
        expense = db.add_expense(
            conn,
            spent_on=args.date or date.today().isoformat(),
            category=args.category,
            amount_npr=args.amount,
            note=args.note or "",
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(
        f"Added #{expense.id}: {expense.spent_on} | {expense.category} | "
        f"{db.format_npr(expense.amount_paisa)}"
        + (f" | {expense.note}" if expense.note else "")
    )
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    conn = db.connect(_db_path(args))
    expenses = db.list_expenses(conn, month=args.month, category=args.category)
    if not expenses:
        print("No expenses found.")
        return 0
    print(f"{'ID':>3}  {'Date':<10}  {'Category':<14}  {'Amount':>14}  Note")
    print("-" * 70)
    for e in expenses:
        print(
            f"{e.id:>3}  {e.spent_on:<10}  {e.category:<14}  "
            f"{db.format_npr(e.amount_paisa):>14}  {e.note}"
        )
    print("-" * 70)
    print(f"Total: {db.format_npr(sum(e.amount_paisa for e in expenses))}")
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    month = args.month or date.today().strftime("%Y-%m")
    conn = db.connect(_db_path(args))
    summary = db.monthly_summary(conn, month)
    spent = db.total_spent(conn, month)
    print(f"Summary for {month}")
    print("-" * 40)
    if not summary:
        print("No expenses this month.")
    for category, paisa in summary.items():
        share = (paisa / spent * 100) if spent else 0
        print(f"{category:<14} {db.format_npr(paisa):>14}  ({share:.1f}%)")
    print("-" * 40)
    print(f"{'Total':<14} {db.format_npr(spent):>14}")
    status = db.budget_status(conn, month)
    if status["budget_paisa"] is not None:
        if status["over_budget"]:
            print(
                f"⚠ Over budget! Budget was "
                f"{db.format_npr(status['budget_paisa'])}, you spent "
                f"{db.format_npr(spent)}."
            )
        else:
            print(
                f"Within budget: {db.format_npr(status['remaining_paisa'])} "
                f"left of {db.format_npr(status['budget_paisa'])}."
            )
    return 0


def cmd_total(args: argparse.Namespace) -> int:
    conn = db.connect(_db_path(args))
    spent = db.total_spent(conn, args.month)
    label = f"for {args.month}" if args.month else "overall"
    print(f"Total spent {label}: {db.format_npr(spent)}")
    return 0


def cmd_delete(args: argparse.Namespace) -> int:
    conn = db.connect(_db_path(args))
    if db.delete_expense(conn, args.id):
        print(f"Deleted expense #{args.id}.")
        return 0
    print(f"Error: no expense with id {args.id}.", file=sys.stderr)
    return 2


def cmd_export(args: argparse.Namespace) -> int:
    conn = db.connect(_db_path(args))
    count = db.export_csv(conn, args.file)
    print(f"Exported {count} expense(s) to {args.file}")
    return 0


def cmd_budget_set(args: argparse.Namespace) -> int:
    conn = db.connect(_db_path(args))
    try:
        db.set_budget(conn, args.month, args.amount)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(f"Budget for {args.month}: {db.format_npr(db.npr_to_paisa(args.amount))}")
    return 0


def cmd_budget_check(args: argparse.Namespace) -> int:
    month = args.month or date.today().strftime("%Y-%m")
    conn = db.connect(_db_path(args))
    status = db.budget_status(conn, month)
    if status["budget_paisa"] is None:
        print(f"No budget set for {month}. Set one with:")
        print(f"  python -m expense_tracker budget set --month {month} --amount 15000")
        return 0
    print(f"Budget {month}: {db.format_npr(status['budget_paisa'])}")
    print(f"Spent:          {db.format_npr(status['spent_paisa'])}")
    if status["over_budget"]:
        print(
            f"⚠ Over budget by "
            f"{db.format_npr(status['spent_paisa'] - status['budget_paisa'])}!"
        )
        return 1
    print(f"Remaining:      {db.format_npr(status['remaining_paisa'])}")
    return 0


def cmd_seed(args: argparse.Namespace) -> int:
    conn = db.connect(_db_path(args))
    for spent_on, category, amount, note in DEMO_EXPENSES:
        db.add_expense(conn, spent_on, category, amount, note)
    print(f"Added {len(DEMO_EXPENSES)} demo expenses (December 2026).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="expense_tracker",
        description="Nepali Expense Tracker — track spending in NPR (SQLite, no dependencies).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--db",
        default=None,
        help="path to the SQLite database file (default: expenses.db)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("add", help="add an expense")
    p.add_argument("--date", default=None, help="date YYYY-MM-DD (default: today)")
    p.add_argument("--category", required=True, help=f"e.g. {', '.join(db.CATEGORIES)}")
    p.add_argument("--amount", required=True, type=_amount, help="amount in NPR, e.g. 350")
    p.add_argument("--note", default="", help="optional note")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("list", help="list expenses")
    p.add_argument("--month", type=_month, default=None, help="filter by YYYY-MM")
    p.add_argument("--category", default=None, help="filter by category")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("summary", help="monthly summary by category")
    p.add_argument("--month", type=_month, default=None, help="YYYY-MM (default: this month)")
    p.set_defaults(func=cmd_summary)

    p = sub.add_parser("total", help="show total spent")
    p.add_argument("--month", type=_month, default=None, help="YYYY-MM (default: all time)")
    p.set_defaults(func=cmd_total)

    p = sub.add_parser("delete", help="delete an expense by id")
    p.add_argument("--id", required=True, type=int, help="expense id from `list`")
    p.set_defaults(func=cmd_delete)

    p = sub.add_parser("export", help="export all expenses to CSV")
    p.add_argument("--file", required=True, help="output CSV path, e.g. expenses.csv")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("budget", help="monthly budget commands")
    budget_sub = p.add_subparsers(dest="budget_command", required=True)
    pb = budget_sub.add_parser("set", help="set a monthly budget")
    pb.add_argument("--month", required=True, type=_month, help="YYYY-MM")
    pb.add_argument("--amount", required=True, type=_amount, help="budget in NPR")
    pb.set_defaults(func=cmd_budget_set)
    pb = budget_sub.add_parser("check", help="check spending against the budget")
    pb.add_argument("--month", type=_month, default=None, help="YYYY-MM (default: this month)")
    pb.set_defaults(func=cmd_budget_check)

    p = sub.add_parser("seed", help="add demo expenses (December 2026)")
    p.set_defaults(func=cmd_seed)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
