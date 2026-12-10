"""Command-line interface for the Nepali Expense Tracker.

Usage examples (run from the project root)::

    python -m expense_tracker add --date 2026-12-10 --category food \\
        --amount 350 --note "momo lunch"
    python -m expense_tracker list
    python -m expense_tracker summary --month 2026-12
    python -m expense_tracker report --month 2026-12
    python -m expense_tracker edit --id 3 --amount 400
    python -m expense_tracker budget set --month 2026-12 --amount 15000
    python -m expense_tracker budget check --month 2026-12
    python -m expense_tracker export --file expenses.csv
    python -m expense_tracker import --file expenses.csv
    python -m expense_tracker backup --file backup.db
    python -m expense_tracker delete --id 3 --force
    python -m expense_tracker seed

All amounts are in NPR. Dates are AD (Gregorian) YYYY-MM-DD - see the
README for why there is no Bikram Sambat conversion yet.
"""

from __future__ import annotations

import argparse
import calendar
import math
import sys
from contextlib import closing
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

BAR_WIDTH = 30


def _amount(value: str) -> float:
    """argparse type: parse an NPR amount, rejecting bad/negative input."""
    try:
        amount = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"'{value}' is not a number - give the amount in NPR, e.g. 350"
        ) from None
    if not math.isfinite(amount):
        raise argparse.ArgumentTypeError(
            f"'{value}' is not a usable amount - give a plain number in NPR"
        )
    if amount <= 0:
        raise argparse.ArgumentTypeError("amount must be greater than 0 NPR")
    if amount > db.MAX_AMOUNT_NPR:
        raise argparse.ArgumentTypeError(
            f"amount is too large (over NPR {db.MAX_AMOUNT_NPR:,}) - "
            "check for an extra zero"
        )
    return amount


def _month(value: str) -> str:
    """argparse type: validate a YYYY-MM month (month 01-12)."""
    if not db.valid_month(value):
        raise argparse.ArgumentTypeError(
            f"'{value}' is not a real month - use YYYY-MM, e.g. 2026-12"
        )
    return value


def _date(value: str) -> str:
    """argparse type: validate a YYYY-MM-DD date."""
    try:
        db.validate_date(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"'{value}' is not a real date - use YYYY-MM-DD, e.g. 2026-12-10"
        ) from None
    return value


def _category(value: str) -> str:
    """argparse type: validate a category against the fixed list."""
    try:
        return db.validate_category(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _db_path(args: argparse.Namespace) -> Path:
    return Path(args.db) if args.db else DEFAULT_DB


def _open(args: argparse.Namespace):
    """Open the database, or print a clean error and exit 2."""
    try:
        return db.connect(_db_path(args))
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2) from None


def _bar(share: float) -> str:
    """ASCII bar for a 0-100 share, e.g. '██████████' for a third."""
    filled = round(share / 100 * BAR_WIDTH)
    return "█" * filled + "░" * (BAR_WIDTH - filled)


def _show_expense(e: db.Expense) -> str:
    note = f" | {e.note}" if e.note else ""
    return f"#{e.id}: {e.spent_on} | {e.category} | {db.format_npr(e.amount_paisa)}{note}"


def cmd_add(args: argparse.Namespace) -> int:
    with closing(_open(args)) as conn:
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
        dupes = db.find_duplicates(
            conn, expense.spent_on, expense.category,
            expense.amount_paisa, expense.note,
        )
        print(f"Added {_show_expense(expense)}")
        if len(dupes) > 1:  # the one just added plus an earlier identical row
            print(
                f"Note: identical expense #{dupes[0].id} already exists - "
                "added anyway. Use `delete` to remove a duplicate.",
                file=sys.stderr,
            )
        return 0


def cmd_edit(args: argparse.Namespace) -> int:
    if not any(v is not None for v in
               (args.date, args.category, args.amount, args.note)):
        print(
            "Error: nothing to change - give at least one of "
            "--date, --category, --amount, --note.",
            file=sys.stderr,
        )
        return 2
    with closing(_open(args)) as conn:
        try:
            updated = db.update_expense(
                conn, args.id,
                spent_on=args.date, category=args.category,
                amount_npr=args.amount, note=args.note,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        if updated is None:
            print(f"Error: no expense with id {args.id}.", file=sys.stderr)
            return 2
        print(f"Updated {_show_expense(updated)}")
        return 0


def cmd_list(args: argparse.Namespace) -> int:
    with closing(_open(args)) as conn:
        try:
            expenses = db.list_expenses(
                conn, month=args.month, category=args.category)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        if not expenses:
            print("No expenses found.")
            if args.month or args.category:
                print("Try `list` without filters, or check the month/category.")
            return 0
        print(f"{'ID':>3}  {'Date':<10}  {'Category':<14}  {'Amount':>14}  Note")
        print("-" * 70)
        for e in expenses:
            note = e.note if len(e.note) <= 60 else e.note[:57] + "..."
            print(
                f"{e.id:>3}  {e.spent_on:<10}  {e.category:<14}  "
                f"{db.format_npr(e.amount_paisa):>14}  {note}"
            )
        print("-" * 70)
        print(f"Total: {db.format_npr(sum(e.amount_paisa for e in expenses))}")
        return 0


def cmd_summary(args: argparse.Namespace) -> int:
    month = args.month or date.today().strftime("%Y-%m")
    with closing(_open(args)) as conn:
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
                    f"Over budget! Budget was "
                    f"{db.format_npr(status['budget_paisa'])}, you spent "
                    f"{db.format_npr(spent)}."
                )
            else:
                print(
                    f"Within budget: {db.format_npr(status['remaining_paisa'])} "
                    f"left of {db.format_npr(status['budget_paisa'])}."
                )
        return 0


def cmd_report(args: argparse.Namespace) -> int:
    month = args.month or date.today().strftime("%Y-%m")
    with closing(_open(args)) as conn:
        summary = db.monthly_summary(conn, month)
        spent = db.total_spent(conn, month)
        count = len(db.list_expenses(conn, month=month))
        year, mon = int(month[:4]), int(month[5:7])
        days = calendar.monthrange(year, mon)[1]
        biggest = db.largest_expense(conn, month)
        top = max(summary.items(), key=lambda kv: kv[1]) if summary else None
        print(f"Monthly report: {month}")
        print("=" * 56)
        if not summary:
            print("No expenses this month. Nothing to report yet -")
            print("add your first expense with:")
            print("  python -m expense_tracker add --category food --amount 350")
            return 0
        print(f"Expenses: {count}  |  Total: {db.format_npr(spent)}")
        print(f"Daily average: {db.format_npr(spent // days)} "
              f"({days} days in month)")
        if top:
            print(f"Top category: {top[0]} ({db.format_npr(top[1])})")
        if biggest:
            print(
                f"Biggest single expense: {_show_expense(biggest)}"
            )
        print()
        print("By category:")
        for category, paisa in summary.items():
            share = paisa / spent * 100 if spent else 0
            print(
                f"  {category:<14} {_bar(share)} "
                f"{db.format_npr(paisa):>14} ({share:.1f}%)"
            )
        print()
        status = db.budget_status(conn, month)
        if status["budget_paisa"] is None:
            print(
                f"No budget set for {month}. Set one with:\n"
                f"  python -m expense_tracker budget set "
                f"--month {month} --amount 15000"
            )
        elif status["over_budget"]:
            print(
                f"Over budget by "
                f"{db.format_npr(spent - status['budget_paisa'])} "
                f"(budget {db.format_npr(status['budget_paisa'])})."
            )
        else:
            print(
                f"Within budget: {db.format_npr(status['remaining_paisa'])} "
                f"left of {db.format_npr(status['budget_paisa'])}."
            )
        return 0


def cmd_total(args: argparse.Namespace) -> int:
    with closing(_open(args)) as conn:
        spent = db.total_spent(conn, args.month)
        label = f"for {args.month}" if args.month else "overall"
        print(f"Total spent {label}: {db.format_npr(spent)}")
        return 0


def cmd_categories(args: argparse.Namespace) -> int:
    with closing(_open(args)) as conn:
        totals = db.category_totals(conn)
        print("Categories (all-time totals):")
        for category in db.CATEGORIES:
            nepali = db.CATEGORY_NEPALI[category]
            total = totals.get(category, 0)
            print(f"  {category:<14} ({nepali})  {db.format_npr(total):>14}")
        return 0


def cmd_delete(args: argparse.Namespace) -> int:
    with closing(_open(args)) as conn:
        expense = db.get_expense(conn, args.id)
        if expense is None:
            print(f"Error: no expense with id {args.id}.", file=sys.stderr)
            return 2
        if not args.force:
            if not sys.stdin.isatty():
                print(
                    f"Refusing to delete {_show_expense(expense)} without "
                    "confirmation: stdin is not a terminal. Re-run with "
                    "--force to delete without asking, e.g.:\n"
                    f"  python -m expense_tracker delete --id {args.id} --force",
                    file=sys.stderr,
                )
                return 2
            print(f"Delete {_show_expense(expense)}?")
            try:
                answer = input("Type y to confirm, anything else to cancel: ")
            except (EOFError, KeyboardInterrupt):
                print("\nCancelled - nothing deleted.")
                return 0
            if answer.strip().lower() not in ("y", "yes"):
                print("Cancelled - nothing deleted.")
                return 0
        db.delete_expense(conn, args.id)
        print(f"Deleted expense #{args.id}.")
        return 0


def cmd_export(args: argparse.Namespace) -> int:
    with closing(_open(args)) as conn:
        try:
            count = db.export_csv(conn, args.file)
        except OSError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        print(f"Exported {count} expense(s) to {args.file}")
        return 0


def cmd_import(args: argparse.Namespace) -> int:
    with closing(_open(args)) as conn:
        try:
            result = db.import_csv(conn, args.file)
        except (OSError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        print(
            f"Imported {result['added']} expense(s) from {args.file} "
            f"({result['skipped_duplicates']} duplicate(s) skipped, "
            f"{result['skipped_bad']} bad row(s) skipped)."
        )
        for error in result["errors"]:
            print(f"  skipped: {error}", file=sys.stderr)
        return 0


def cmd_backup(args: argparse.Namespace) -> int:
    with closing(_open(args)) as conn:
        try:
            db.backup(conn, args.file)
        except OSError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        print(f"Backup written to {args.file}")
        return 0


def cmd_budget_set(args: argparse.Namespace) -> int:
    with closing(_open(args)) as conn:
        try:
            db.set_budget(conn, args.month, args.amount)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        print(f"Budget for {args.month}: {db.format_npr(db.npr_to_paisa(args.amount))}")
        return 0


def cmd_budget_check(args: argparse.Namespace) -> int:
    month = args.month or date.today().strftime("%Y-%m")
    with closing(_open(args)) as conn:
        status = db.budget_status(conn, month)
        if status["budget_paisa"] is None:
            print(f"No budget set for {month}. Set one with:")
            print(f"  python -m expense_tracker budget set --month {month} --amount 15000")
            return 0
        print(f"Budget {month}: {db.format_npr(status['budget_paisa'])}")
        print(f"Spent:          {db.format_npr(status['spent_paisa'])}")
        if status["over_budget"]:
            print(
                f"Over budget by "
                f"{db.format_npr(status['spent_paisa'] - status['budget_paisa'])}!"
            )
            return 1
        print(f"Remaining:      {db.format_npr(status['remaining_paisa'])}")
        return 0


def cmd_seed(args: argparse.Namespace) -> int:
    with closing(_open(args)) as conn:
        existing = db.count_expenses(conn)
        if existing and not args.force:
            print(
                f"Error: database already has {existing} expense(s). "
                "Seed adds demo data on top, so it refuses to run twice. "
                "Re-run with --force if you really want duplicates.",
                file=sys.stderr,
            )
            return 2
        for spent_on, category, amount, note in DEMO_EXPENSES:
            db.add_expense(conn, spent_on, category, amount, note)
        print(f"Added {len(DEMO_EXPENSES)} demo expenses (December 2026).")
        return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="expense_tracker",
        description="Nepali Expense Tracker - track spending in NPR (SQLite, no dependencies).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--db",
        default=None,
        help="path to the SQLite database file (default: expenses.db)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("add", help="add an expense")
    p.add_argument("--date", default=None, type=_date,
                   help="date YYYY-MM-DD (default: today)")
    p.add_argument("--category", required=True, type=_category,
                   help=f"one of: {', '.join(db.CATEGORIES)}")
    p.add_argument("--amount", required=True, type=_amount, help="amount in NPR, e.g. 350")
    p.add_argument("--note", default="", help="optional note (max 500 characters)")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("edit", help="change an expense by id")
    p.add_argument("--id", required=True, type=int, help="expense id from `list`")
    p.add_argument("--date", default=None, type=_date, help="new date YYYY-MM-DD")
    p.add_argument("--category", default=None, type=_category,
                   help=f"new category, one of: {', '.join(db.CATEGORIES)}")
    p.add_argument("--amount", default=None, type=_amount, help="new amount in NPR")
    p.add_argument("--note", default=None, help="new note (max 500 characters)")
    p.set_defaults(func=cmd_edit)

    p = sub.add_parser("list", help="list expenses")
    p.add_argument("--month", type=_month, default=None, help="filter by YYYY-MM")
    p.add_argument("--category", default=None, type=_category, help="filter by category")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("summary", help="monthly summary by category")
    p.add_argument("--month", type=_month, default=None, help="YYYY-MM (default: this month)")
    p.set_defaults(func=cmd_summary)

    p = sub.add_parser("report", help="formatted monthly report with bars and budget")
    p.add_argument("--month", type=_month, default=None, help="YYYY-MM (default: this month)")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("total", help="show total spent")
    p.add_argument("--month", type=_month, default=None, help="YYYY-MM (default: all time)")
    p.set_defaults(func=cmd_total)

    p = sub.add_parser("categories", help="list categories with Nepali names and totals")
    p.set_defaults(func=cmd_categories)

    p = sub.add_parser("delete", help="delete an expense by id")
    p.add_argument("--id", required=True, type=int, help="expense id from `list`")
    p.add_argument("--force", action="store_true",
                   help="delete without asking (for scripts)")
    p.set_defaults(func=cmd_delete)

    p = sub.add_parser("export", help="export all expenses to CSV")
    p.add_argument("--file", required=True, help="output CSV path, e.g. expenses.csv")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("import", help="import expenses from a CSV (export format)")
    p.add_argument("--file", required=True, help="input CSV path, e.g. expenses.csv")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("backup", help="write a copy of the database file")
    p.add_argument("--file", required=True, help="backup path, e.g. backup-2026-12.db")
    p.set_defaults(func=cmd_backup)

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
    p.add_argument("--force", action="store_true",
                   help="allow seeding a database that already has expenses")
    p.set_defaults(func=cmd_seed)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


def run(argv: list[str] | None = None) -> int:
    """Entry point: like main(), but Ctrl+C exits cleanly (code 130)
    instead of printing a traceback, and a broken pipe stays quiet."""
    try:
        return main(argv)
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(run())
