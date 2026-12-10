# Nepali Expense Tracker

A small command-line expense tracker written in Python, using **only the
Python standard library** — no packages to install. It stores expenses in
SQLite, works entirely in **NPR**, and runs on any machine with Python 3.10+.

## Why it matters

Most expense apps are either paid, ad-filled, or built for dollars and
euros. This one is deliberately small and local: your spending data lives
in a single SQLite file on your own computer, in Nepali rupees, with
nothing sent anywhere. It is also a portfolio project — a complete,
working CLI app with tests, not a tutorial copy: the structure, the
paisa-based money handling, and the budget logic are original work.

## Install / run

Requires **Python 3.10 or newer**. No dependencies to install.

```bash
git clone https://github.com/Code-with-Bibek/nepali-expense-tracker.git
cd nepali-expense-tracker
python3 -m expense_tracker --help
```

On Windows, use `python` instead of `python3`. The first command you run
creates `expenses.db` in the current directory. To keep your data in a
specific file, pass `--db path/to/file.db` before the subcommand.

Optional: install it as a command with `pip install .`, then use
`expense-tracker` instead of `python3 -m expense_tracker`.

## Example commands (with real output)

Seed some demo data first:

```bash
$ python3 -m expense_tracker seed
Added 5 demo expenses (December 2026).
```

Add an expense:

```bash
$ python3 -m expense_tracker add --date 2026-12-10 --category food --amount 350 --note "momo lunch"
Added #6: 2026-12-10 | food | NPR 350.00 | momo lunch
```

List expenses (newest first):

```bash
$ python3 -m expense_tracker list
 ID  Date        Category                Amount  Note
----------------------------------------------------------------------
  6  2026-12-10  food                NPR 350.00  momo lunch
  5  2026-12-08  entertainment       NPR 500.00  movie with friends
  4  2026-12-05  food                NPR 800.00  weekly groceries
  3  2026-12-03  study             NPR 1,200.00  Python book
  2  2026-12-02  transport            NPR 50.00  micro bus fare
  1  2026-12-01  food                NPR 350.00  momo lunch in Baneshwor
----------------------------------------------------------------------
Total: NPR 3,250.00
```

Monthly summary by category, and total spent:

```bash
$ python3 -m expense_tracker summary --month 2026-12
Summary for 2026-12
----------------------------------------
food             NPR 1,500.00  (46.2%)
study            NPR 1,200.00  (36.9%)
entertainment      NPR 500.00  (15.4%)
transport           NPR 50.00  (1.5%)
----------------------------------------
Total            NPR 3,250.00

$ python3 -m expense_tracker total --month 2026-12
Total spent for 2026-12: NPR 3,250.00
```

Set a monthly budget and check it:

```bash
$ python3 -m expense_tracker budget set --month 2026-12 --amount 15000
Budget for 2026-12: NPR 15,000.00

$ python3 -m expense_tracker budget check --month 2026-12
Budget 2026-12: NPR 15,000.00
Spent:          NPR 3,250.00
Remaining:      NPR 11,750.00
```

If spending goes over budget, the check warns you (and exits with code 1,
so it can be used in scripts):

```bash
$ python3 -m expense_tracker budget set --month 2026-12 --amount 1000
Budget for 2026-12: NPR 1,000.00

$ python3 -m expense_tracker budget check --month 2026-12
Budget 2026-12: NPR 1,000.00
Spent:          NPR 3,250.00
⚠ Over budget by NPR 2,250.00!
```

Export to CSV, then delete an expense:

```bash
$ python3 -m expense_tracker export --file expenses.csv
Exported 6 expense(s) to expenses.csv

$ python3 -m expense_tracker delete --id 6
Deleted expense #6.

$ python3 -m expense_tracker total --month 2026-12
Total spent for 2026-12: NPR 2,900.00
```

Bad input is rejected cleanly instead of crashing:

```bash
$ python3 -m expense_tracker add --category food --amount -50
expense_tracker add: error: argument --amount: amount must be greater than 0 NPR

$ python3 -m expense_tracker add --date 2026-13-40 --category food --amount 100
Error: Invalid date '2026-13-40': use YYYY-MM-DD.

$ python3 -m expense_tracker delete --id 99
Error: no expense with id 99.
```

Other useful filters:

```bash
python3 -m expense_tracker list --month 2026-12 --category food
python3 -m expense_tracker total            # all-time total
python3 -m expense_tracker summary          # this month, by default
```

## Project structure

```
nepali-expense-tracker/
├── expense_tracker/
│   ├── __init__.py      # package version / metadata
│   ├── __main__.py      # makes `python -m expense_tracker` work
│   ├── cli.py           # argparse CLI: subcommands, validation, output
│   └── db.py            # SQLite layer: CRUD, summaries, budgets, CSV export
├── tests/
│   └── test_tracker.py  # unit + CLI smoke tests (unittest, pytest-compatible)
├── sample-expenses.csv  # the demo seed data, for reference
├── pyproject.toml       # packaging (no dependencies)
├── LICENSE              # MIT
└── README.md
```

Design notes:

- **Money is stored as integer paisa** (1 NPR = 100 paisa) in SQLite, so
  totals never suffer floating-point errors like `0.1 + 0.2 = 0.30000000000000004`.
- **`db.py` knows nothing about the terminal** and `cli.py` knows nothing
  about SQL — the two can be tested and changed independently.
- **Dates are AD (Gregorian), `YYYY-MM-DD`.** Bikram Sambat dates are not
  included: correct BS conversion needs a verified BS month-length table
  for each year, and I did not want to ship a half-correct converter.
  Adding one (with a proper table and tests) is a planned next step.

## How to run tests

The tests use only the standard library `unittest`, so they run anywhere:

```bash
python3 -m unittest discover -s tests -v
```

They are written as plain test classes with no pytest-only features, so
they also run under pytest if it is installed:

```bash
python3 -m pytest
```

Expected result: **12 tests, all passing** (verified on Python 3.12;
`pytest` was not installed in the build environment, so the `unittest`
path is the verified one).

## What I learned / next steps

What I learned building this:

- How to structure a real CLI app: `argparse` subcommands, a separate
  database layer, and a thin CLI layer on top.
- Why money should be stored as integers (paisa), not floats — and how
  to test for it (see `test_paisa_rounding_no_float_errors`).
- How SQLite constraints (`CHECK (amount_paisa > 0)`) back up input
  validation, and how to make bad input fail with a clear message
  instead of a traceback.
- How to write tests that cover both the database functions and the CLI
  itself, including exit codes.

Next steps:

- Correct Bikram Sambat (BS) date support, using a verified BS
  month-length table, with tests against known AD/BS date pairs.
- A monthly report command that prints a formatted text summary.
- Optional categories report and a simple chart (still stdlib-only).
- A `--db` default per user (e.g. in the home directory) so the data
  file is not tied to the current folder.

## License

MIT — see [LICENSE](LICENSE). Copyright © 2026 Bibek Lamichhane.
