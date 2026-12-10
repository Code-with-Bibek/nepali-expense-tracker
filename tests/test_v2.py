"""Tests for v2 changes to the Nepali Expense Tracker.

Covers the four daytime bug fixes (regression tests), plus the new v2
features: edit, import, backup, report, categories, seed idempotency,
delete safety, and clean error handling. Run with:

    python -m unittest discover -s tests -v
"""

import csv
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from expense_tracker import db  # noqa: E402
from expense_tracker.cli import main, run  # noqa: E402


class RegressionTestCase(unittest.TestCase):
    """The four daytime bug fixes must hold in v2."""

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

    def test_category_zero_and_99_rejected(self):
        for bad in ("0", "99", "boguscat", "", "   "):
            with self.assertRaises(ValueError, msg=bad):
                self._add(category=bad)

    def test_category_typo_suggests(self):
        with self.assertRaises(ValueError) as ctx:
            self._add(category="fod")
        self.assertIn("food", str(ctx.exception))

    def test_category_case_and_whitespace_normalised(self):
        expense = self._add(category="  FOOD ")
        self.assertEqual(expense.category, "food")

    def test_paisa_two_decimal_display(self):
        self._add(amount_npr=19.99)
        self.assertEqual(db.format_npr(db.total_spent(self.conn)), "NPR 19.99")

    def test_paisa_half_up_rounding(self):
        # Banker's rounding would give 1000; half-up gives 1001.
        self.assertEqual(db.npr_to_paisa(10.005), 1001)
        self.assertEqual(db.npr_to_paisa(2.675), 268)

    def test_month_2026_13_rejected_everywhere(self):
        for bad in ("2026-13", "2026-00", "2026-1", "Dec 2026"):
            with self.assertRaises(ValueError, msg=bad):
                db.set_budget(self.conn, bad, 1000)
            with self.assertRaises(ValueError, msg=bad):
                db.total_spent(self.conn, bad)
            with self.assertRaises(ValueError, msg=bad):
                db.monthly_summary(self.conn, bad)
            with self.assertRaises(ValueError, msg=bad):
                db.list_expenses(self.conn, month=bad)

    def test_ctrl_c_exits_cleanly(self):
        # run() must turn KeyboardInterrupt into exit 130, no traceback.
        import expense_tracker.cli as cli

        original = cli.main
        cli.main = lambda argv=None: (_ for _ in ()).throw(KeyboardInterrupt())
        try:
            self.assertEqual(run([]), 130)
        finally:
            cli.main = original


class ValidationTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = db.connect(Path(self.tmp.name) / "test.db")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_nan_inf_and_huge_amounts_rejected(self):
        import math

        for bad in (math.nan, math.inf, -math.inf, 0, -5, 0.001):
            with self.assertRaises(ValueError, msg=str(bad)):
                db.add_expense(self.conn, "2026-12-10", "food", bad)
        with self.assertRaises(ValueError):
            db.add_expense(self.conn, "2026-12-10", "food", db.MAX_AMOUNT_NPR + 1)

    def test_bad_dates_rejected(self):
        for bad in ("2026-02-30", "2026-13-01", "10/12/2026", "2026-12-32"):
            with self.assertRaises(ValueError, msg=bad):
                db.add_expense(self.conn, bad, "food", 100)

    def test_note_too_long_rejected(self):
        with self.assertRaises(ValueError):
            db.add_expense(self.conn, "2026-12-10", "food", 100, "x" * 501)

    def test_empty_db_states(self):
        self.assertEqual(db.total_spent(self.conn), 0)
        self.assertEqual(db.monthly_summary(self.conn, "2026-12"), {})
        self.assertEqual(db.list_expenses(self.conn), [])
        self.assertIsNone(db.largest_expense(self.conn))
        self.assertEqual(db.count_expenses(self.conn), 0)


class CrudTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = db.connect(Path(self.tmp.name) / "test.db")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_edit_updates_fields(self):
        e = db.add_expense(self.conn, "2026-12-10", "food", 350.0, "momo")
        updated = db.update_expense(self.conn, e.id, amount_npr=400.0,
                                    note="momo + coke")
        self.assertEqual(updated.amount_paisa, 40000)
        self.assertEqual(updated.note, "momo + coke")
        self.assertEqual(updated.category, "food")  # unchanged
        self.assertEqual(db.get_expense(self.conn, e.id), updated)

    def test_edit_missing_and_bad_input(self):
        self.assertIsNone(db.update_expense(self.conn, 99, amount_npr=100))
        e = db.add_expense(self.conn, "2026-12-10", "food", 350.0)
        with self.assertRaises(ValueError):
            db.update_expense(self.conn, e.id, category="nope")
        with self.assertRaises(ValueError):
            db.update_expense(self.conn, e.id, amount_npr=-1)

    def test_duplicate_detection(self):
        e = db.add_expense(self.conn, "2026-12-10", "food", 350.0, "momo")
        dupes = db.find_duplicates(self.conn, "2026-12-10", "food", 35000, "momo")
        self.assertEqual([d.id for d in dupes], [e.id])
        self.assertEqual(
            db.find_duplicates(self.conn, "2026-12-11", "food", 35000, "momo"), [])

    def test_category_totals_and_largest(self):
        db.add_expense(self.conn, "2026-12-10", "food", 350.0)
        db.add_expense(self.conn, "2026-12-11", "transport", 50.0)
        db.add_expense(self.conn, "2026-12-12", "food", 800.0)
        self.assertEqual(db.category_totals(self.conn),
                         {"food": 115000, "transport": 5000})
        self.assertEqual(db.largest_expense(self.conn).amount_paisa, 80000)


class ImportExportBackupTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.conn = db.connect(self.dir / "test.db")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _seed(self):
        db.add_expense(self.conn, "2026-12-10", "food", 350.0, "momo")
        db.add_expense(self.conn, "2026-12-11", "transport", 50.0, "bus")

    def test_export_import_round_trip(self):
        self._seed()
        csv_path = self.dir / "out.csv"
        self.assertEqual(db.export_csv(self.conn, csv_path), 2)
        conn2 = db.connect(self.dir / "fresh.db")
        try:
            result = db.import_csv(conn2, csv_path)
        finally:
            conn2.close()
        self.assertEqual(result["added"], 2)
        self.assertEqual(result["skipped_duplicates"], 0)
        self.assertEqual(result["skipped_bad"], 0)
        conn2 = db.connect(self.dir / "fresh.db")
        try:
            self.assertEqual(db.total_spent(conn2), 40000)
        finally:
            conn2.close()

    def test_import_skips_duplicates_and_bad_rows(self):
        self._seed()
        csv_path = self.dir / "mixed.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["id", "date", "category", "amount_npr", "note"])
            w.writerow([1, "2026-12-10", "food", "350.00", "momo"])  # duplicate
            w.writerow([2, "2026-12-12", "study", "1200.00", "book"])  # new
            w.writerow([3, "2026-13-01", "food", "100.00", "bad date"])
            w.writerow([4, "2026-12-12", "nope", "100.00", "bad category"])
            w.writerow([5, "2026-12-12", "food", "abc", "bad amount"])
        result = db.import_csv(self.conn, csv_path)
        self.assertEqual(result["added"], 1)
        self.assertEqual(result["skipped_duplicates"], 1)
        self.assertEqual(result["skipped_bad"], 3)
        self.assertEqual(len(result["errors"]), 3)

    def test_import_rejects_non_csv(self):
        bad = self.dir / "bad.csv"
        bad.write_text("hello,world\n1,2\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            db.import_csv(self.conn, bad)

    def test_backup_is_restorable(self):
        self._seed()
        backup_path = self.dir / "backup.db"
        db.backup(self.conn, backup_path)
        self.assertTrue(backup_path.exists())
        conn2 = db.connect(backup_path)
        try:
            self.assertEqual(db.count_expenses(conn2), 2)
            self.assertEqual(db.total_spent(conn2), 40000)
        finally:
            conn2.close()

    def test_export_to_bad_path_raises_oserror(self):
        with self.assertRaises(OSError):
            db.export_csv(self.conn, self.dir / "nope" / "x.csv")

    def test_connect_to_bad_path_raises_oserror(self):
        with self.assertRaises(OSError):
            db.connect(self.dir / "nope" / "t.db")


class CliV2TestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, *args):
        return main(["--db", self.db_path, *args])

    def test_cli_category_0_rejected_cleanly(self):
        with self.assertRaises(SystemExit) as ctx:
            self._run("add", "--category", "0", "--amount", "100")
        self.assertEqual(ctx.exception.code, 2)

    def test_cli_category_typo_suggests(self):
        with self.assertRaises(SystemExit):
            self._run("add", "--category", "fod", "--amount", "100")

    def test_cli_month_2026_13_rejected(self):
        with self.assertRaises(SystemExit) as ctx:
            self._run("summary", "--month", "2026-13")
        self.assertEqual(ctx.exception.code, 2)

    def test_cli_inf_amount_rejected_no_traceback(self):
        with self.assertRaises(SystemExit) as ctx:
            self._run("add", "--category", "food", "--amount", "inf")
        self.assertEqual(ctx.exception.code, 2)

    def test_cli_export_bad_path_no_traceback(self):
        self.assertEqual(self._run("export", "--file", "/nonexistent-dir/x.csv"), 2)

    def test_cli_bad_db_path_no_traceback(self):
        # _open() exits via SystemExit(2), like argparse errors: clean, no traceback.
        with self.assertRaises(SystemExit) as ctx:
            main(["--db", "/nonexistent-dir/t.db", "list"])
        self.assertEqual(ctx.exception.code, 2)

    def test_cli_seed_twice_refuses_then_force(self):
        self.assertEqual(self._run("seed"), 0)
        self.assertEqual(self._run("seed"), 2)
        self.assertEqual(self._run("seed", "--force"), 0)
        self.assertEqual(self._run("total"), 0)  # total prints; exit 0

    def test_cli_delete_needs_confirmation_or_force(self):
        self.assertEqual(self._run("seed"), 0)
        # stdin is not a TTY in tests: delete without --force must refuse.
        self.assertEqual(self._run("delete", "--id", "1"), 2)
        self.assertEqual(self._run("delete", "--id", "1", "--force"), 0)
        self.assertEqual(self._run("delete", "--id", "1", "--force"), 2)

    def test_cli_edit_and_report_and_categories(self):
        self.assertEqual(self._run("seed"), 0)
        self.assertEqual(self._run("edit", "--id", "1", "--amount", "400"), 0)
        self.assertEqual(self._run("edit", "--id", "99", "--amount", "400"), 2)
        self.assertEqual(self._run("edit", "--id", "1"), 2)  # nothing to change
        self.assertEqual(self._run("report", "--month", "2026-12"), 0)
        self.assertEqual(self._run("report", "--month", "2026-11"), 0)  # empty
        self.assertEqual(self._run("categories"), 0)

    def test_cli_import_round_trip(self):
        self.assertEqual(self._run("seed"), 0)
        csv_path = str(Path(self.tmp.name) / "exp.csv")
        self.assertEqual(self._run("export", "--file", csv_path), 0)
        db2 = str(Path(self.tmp.name) / "t2.db")
        self.assertEqual(main(["--db", db2, "import", "--file", csv_path]), 0)
        # Re-importing the same file into the same DB skips duplicates.
        self.assertEqual(main(["--db", db2, "import", "--file", csv_path]), 0)
        self.assertEqual(main(["--db", db2, "total"]), 0)

    def test_cli_backup(self):
        self.assertEqual(self._run("seed"), 0)
        backup = str(Path(self.tmp.name) / "b.db")
        self.assertEqual(self._run("backup", "--file", backup), 0)
        self.assertTrue(Path(backup).exists())


if __name__ == "__main__":
    unittest.main()
