"""Regression tests from the December 2026 deep audit.

Each test pins a bug that was reproduced against the v2 code before
the fix: non-ISO dates vanishing from month views, string amounts
crashing validate_amount, corrupt databases dumping a traceback,
and spreadsheet formula injection through exported notes.
"""
import csv
import tempfile
import unittest
from pathlib import Path

from expense_tracker import db


class TestStrictDates(unittest.TestCase):
    def test_basic_and_week_dates_rejected(self):
        # date.fromisoformat accepts both; storing them verbatim made
        # the expense invisible to every YYYY-MM month filter.
        for bad in ("20261210", "2026-W50-3", "2026-2-5", " 2026-12-10"):
            with self.assertRaises(ValueError):
                db.validate_date(bad)

    def test_real_date_still_accepted_and_month_visible(self):
        conn = db.connect(":memory:")
        db.add_expense(conn, "2026-12-10", "food", 100, "momo")
        self.assertEqual(db.total_spent(conn, "2026-12"), 10000)
        self.assertEqual(db.monthly_summary(conn, "2026-12"), {"food": 10000})


class TestAmountValidation(unittest.TestCase):
    def test_string_amount_accepted(self):
        self.assertEqual(db.validate_amount("100"), 10000)
        self.assertEqual(db.validate_amount("10.005"), 1001)

    def test_bool_and_underscore_amounts_rejected(self):
        for bad in (True, "1_000", "1,000", "nan", "inf"):
            with self.assertRaises(ValueError):
                db.validate_amount(bad)

    def test_format_npr_exact_for_large_and_negative(self):
        self.assertEqual(db.format_npr(123456789012345), "NPR 1,234,567,890,123.45")
        self.assertEqual(db.format_npr(-150), "NPR -1.50")


class TestCorruptDatabase(unittest.TestCase):
    def test_corrupt_file_raises_clean_oserror(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.db"
            path.write_bytes(b"not a sqlite database" * 50)
            with self.assertRaises(OSError):
                db.connect(path)


class TestCsvSafety(unittest.TestCase):
    def test_formula_note_neutralised_and_round_trips(self):
        conn = db.connect(":memory:")
        db.add_expense(conn, "2026-12-10", "other", 50, "=2+5+cmd|' /C calc'!A0")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.csv"
            db.export_csv(conn, path)
            rows = list(csv.DictReader(path.open(encoding="utf-8")))
            self.assertTrue(rows[0]["note"].startswith("'="))
            fresh = db.connect(":memory:")
            result = db.import_csv(fresh, path)
            self.assertEqual(result["added"], 1)
            self.assertEqual(db.list_expenses(fresh)[0].note,
                             "=2+5+cmd|' /C calc'!A0")

    def test_import_amount_uses_exact_decimal(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "in.csv"
            path.write_text(
                "id,date,category,amount_npr,note\n"
                "1,2026-12-10,food,10.005,half paisa rounds up\n",
                encoding="utf-8")
            conn = db.connect(":memory:")
            db.import_csv(conn, path)
            self.assertEqual(db.list_expenses(conn)[0].amount_paisa, 1001)


class TestLimitValidation(unittest.TestCase):
    def test_negative_limit_rejected(self):
        conn = db.connect(":memory:")
        with self.assertRaises(ValueError):
            db.list_expenses(conn, limit=-1)


if __name__ == "__main__":
    unittest.main()
