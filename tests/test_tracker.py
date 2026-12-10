"""Tests for the Nepali Expense Tracker.

Written with the standard library ``unittest`` so they run with::

    python -m unittest discover -s tests -v

They are also plain test functions/classes that ``pytest`` can run
unchanged (``python -m pytest``) once pytest is installed — there are
no pytest-only features here, on purpose.
"""

import csv
import sys
import tempfile
import unittest
from pathlib import Path

# Allow running the tests from the project root without installing.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from expense_tracker import db  # noqa: E402


class TrackerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = db.connect(Path(self.tmp.name) / "test.db")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _add(self, **kwargs):
        defaults = dict(
            spent_on="2026-12-10", category="food", amount_npr=350.0, note="momo"
        )
        defaults.update(kwargs)
        return db.add_expense(self.conn, **defaults)

    def test_add_and_list(self):
        expense = self._add()
        self.assertEqual(expense.amount_paisa, 35000)
        listed = db.list_expenses(self.conn)
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0].category, "food")

    def test_negative_amount_rejected(self):
        with self.assertRaises(ValueError):
            self._add(amount_npr=-100)
        with self.assertRaises(ValueError):
            self._add(amount_npr=0)

    def test_bad_date_rejected(self):
        with self.assertRaises(ValueError):
            self._add(spent_on="2026-13-40")
        with self.assertRaises(ValueError):
            self._add(spent_on="10/12/2026")

    def test_total_and_monthly_summary(self):
        self._add(amount_npr=350.0)
        self._add(category="transport", amount_npr=50.0)
        self._add(spent_on="2026-11-01", amount_npr=1000.0)
        self.assertEqual(db.total_spent(self.conn, "2026-12"), 40000)
        self.assertEqual(db.total_spent(self.conn), 140000)
        self.assertEqual(
            db.monthly_summary(self.conn, "2026-12"),
            {"food": 35000, "transport": 5000},
        )

    def test_delete(self):
        expense = self._add()
        self.assertTrue(db.delete_expense(self.conn, expense.id))
        self.assertFalse(db.delete_expense(self.conn, expense.id))
        self.assertEqual(db.list_expenses(self.conn), [])

    def test_budget_over_and_within(self):
        db.set_budget(self.conn, "2026-12", 500.0)
        self._add(amount_npr=350.0)
        status = db.budget_status(self.conn, "2026-12")
        self.assertFalse(status["over_budget"])
        self.assertEqual(status["remaining_paisa"], 15000)
        self._add(amount_npr=200.0)
        self.assertTrue(db.budget_status(self.conn, "2026-12")["over_budget"])

    def test_budget_invalid(self):
        with self.assertRaises(ValueError):
            db.set_budget(self.conn, "2026-12", -5)
        with self.assertRaises(ValueError):
            db.set_budget(self.conn, "Dec 2026", 1000)
        self.assertIsNone(db.get_budget(self.conn, "2026-12"))

    def test_export_csv(self):
        self._add()
        self._add(category="transport", amount_npr=50.0, note="bus")
        csv_path = Path(self.tmp.name) / "out.csv"
        self.assertEqual(db.export_csv(self.conn, csv_path), 2)
        with open(csv_path, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["category"], "transport")  # newest first
        self.assertEqual(rows[1]["amount_npr"], "350.00")

    def test_paisa_rounding_no_float_errors(self):
        # 0.1 + 0.2 style float traps must not leak into totals.
        self._add(amount_npr=19.99)
        self._add(amount_npr=0.01)
        self.assertEqual(db.total_spent(self.conn), 2000)

    def test_list_filters(self):
        self._add()
        self._add(category="transport", amount_npr=50.0)
        self.assertEqual(len(db.list_expenses(self.conn, category="food")), 1)
        self.assertEqual(len(db.list_expenses(self.conn, month="2026-11")), 0)


class CliTestCase(unittest.TestCase):
    """Smoke tests for the CLI layer (bad input must not crash)."""

    def test_cli_rejects_negative_amount(self):
        from expense_tracker.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            # argparse exits with code 2 on a bad --amount value.
            with self.assertRaises(SystemExit) as ctx:
                main(["--db", str(Path(tmp) / "t.db"), "add",
                      "--category", "food", "--amount", "-50"])
            self.assertEqual(ctx.exception.code, 2)

    def test_cli_delete_missing_id(self):
        from expense_tracker.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            code = main(["--db", str(Path(tmp) / "t.db"), "delete", "--id", "99"])
            self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
