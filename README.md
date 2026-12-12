# Nepali Expense Tracker

A small command-line expense tracker written in Python, using **only the
Python standard library**, no packages to install. It stores expenses in
SQLite, works entirely in **NPR**, and runs on any machine with Python 3.10+.

## Why it matters

Most expense apps are either paid, ad-filled, or built for dollars and
euros. This one is deliberately small and local: your spending data lives
in a single SQLite file on your own computer, in Nepali rupees, with
nothing sent anywhere. It is also a portfolio project, a complete,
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

Monthly summary by category, total spent, and the formatted report:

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

$ python3 -m expense_tracker report --month 2026-12
Monthly report: 2026-12
========================================================
Expenses: 6  |  Total: NPR 3,250.00
Daily average: NPR 104.84 (31 days in month)
Top category: food (NPR 1,500.00)
Biggest single expense: #3: 2026-12-03 | study | NPR 1,200.00 | Python book

By category:
  food           ██████████████░░░░░░░░░░░░░░░░   NPR 1,500.00 (46.2%)
  study          ███████████░░░░░░░░░░░░░░░░░░░   NPR 1,200.00 (36.9%)
  entertainment  █████░░░░░░░░░░░░░░░░░░░░░░░░░     NPR 500.00 (15.4%)
  transport      ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░      NPR 50.00 (1.5%)

No budget set for 2026-12. Set one with:
  python -m expense_tracker budget set --month 2026-12 --amount 15000
```

Fix a mistake with `edit`, and see the categories (with Nepali names):

```bash
$ python3 -m expense_tracker edit --id 6 --amount 400
Updated #6: 2026-12-10 | food | NPR 400.00 | momo lunch

$ python3 -m expense_tracker categories
Categories (all-time totals):
  food           (खाना)        NPR 1,550.00
  transport      (यातायात)          NPR 50.00
  rent           (भाडा)             NPR 0.00
  study          (अध्ययन)       NPR 1,200.00
  entertainment  (मनोरञ्जन)        NPR 500.00
  health         (स्वास्थ्य)          NPR 0.00
  shopping       (किनमेल)            NPR 0.00
  other          (अन्य)             NPR 0.00
```

Set a monthly budget and check it:

```bash
$ python3 -m expense_tracker budget set --month 2026-12 --amount 15000
Budget for 2026-12: NPR 15,000.00

$ python3 -m expense_tracker budget check --month 2026-12
Budget 2026-12: NPR 15,000.00
Spent:          NPR 3,300.00
Remaining:      NPR 11,700.00
```

If spending goes over budget, the check warns you (and exits with code 1,
so it can be used in scripts):

```bash
$ python3 -m expense_tracker budget set --month 2026-12 --amount 1000
Budget for 2026-12: NPR 1,000.00

$ python3 -m expense_tracker budget check --month 2026-12
Budget 2026-12: NPR 1,000.00
Spent:          NPR 3,300.00
Over budget by NPR 2,300.00!
```

Export to CSV, import it back, back up the database, then delete an expense:

```bash
$ python3 -m expense_tracker export --file expenses.csv
Exported 6 expense(s) to expenses.csv

$ python3 -m expense_tracker import --file expenses.csv
Imported 0 expense(s) from expenses.csv (6 duplicate(s) skipped, 0 bad row(s) skipped).

$ python3 -m expense_tracker backup --file backup-2026-12.db
Backup written to backup-2026-12.db

$ python3 -m expense_tracker delete --id 6 --force
Deleted expense #6.
```

Without `--force`, `delete` asks for confirmation when run in a terminal,
and refuses (with instructions) when run from a script or pipe, so a
typo in a script cannot wipe a row silently.

Bad input is rejected cleanly instead of crashing:

```bash
$ python3 -m expense_tracker add --category food --amount -50
expense_tracker add: error: argument --amount: amount must be greater than 0 NPR

$ python3 -m expense_tracker add --category 0 --amount 100
expense_tracker add: error: argument --category: Unknown category '0'. Valid categories: food, transport, rent, study, entertainment, health, shopping, other.

$ python3 -m expense_tracker add --category fod --amount 100
expense_tracker add: error: argument --category: Unknown category 'fod'. Did you mean 'food'? Valid categories: food, transport, rent, study, entertainment, health, shopping, other.

$ python3 -m expense_tracker add --date 2026-13-40 --category food --amount 100
expense_tracker add: error: argument --date: '2026-13-40' is not a real date, use YYYY-MM-DD, e.g. 2026-12-10

$ python3 -m expense_tracker summary --month 2026-13
expense_tracker summary: error: argument --month: '2026-13' is not a real month, use YYYY-MM, e.g. 2026-12

$ python3 -m expense_tracker delete --id 99 --force
Error: no expense with id 99.
```

Other useful filters:

```bash
python3 -m expense_tracker list --month 2026-12 --category food
python3 -m expense_tracker total            # all-time total
python3 -m expense_tracker summary          # this month, by default
python3 -m expense_tracker report           # this month, by default
```

## Categories

Only these 8 categories are accepted (a typo suggests the closest one):

| Category | Nepali | For |
|---|---|---|
| food | खाना | meals, groceries, tea |
| transport | यातायात | bus, micro, taxi, petrol |
| rent | भाडा | room / flat rent |
| study | अध्ययन | books, courses, exam fees |
| entertainment | मनोरञ्जन | movies, games, outings |
| health | स्वास्थ्य | medicine, doctor, gym |
| shopping | किनमेल | clothes, gadgets, household |
| other | अन्य | anything that fits nowhere else |

## Project structure

```
nepali-expense-tracker/
├── expense_tracker/
│   ├── __init__.py      # package version / metadata
│   ├── __main__.py      # makes `python -m expense_tracker` work
│   ├── cli.py           # argparse CLI: subcommands, validation, output
│   └── db.py            # SQLite layer: CRUD, summaries, budgets, CSV, backup
├── tests/
│   ├── test_tracker.py  # v1 unit + CLI smoke tests (12 tests)
│   ├── test_v2.py       # v2 regression + feature tests (32 tests)
│   └── test_audit.py    # December 2026 deep audit regressions (9 tests)
├── sample-expenses.csv  # the demo seed data, for reference
├── pyproject.toml       # packaging (no dependencies)
├── LICENSE              # MIT
└── README.md
```

Design notes:

- **Money is stored as integer paisa** (1 NPR = 100 paisa) in SQLite, so
  totals never suffer floating-point errors like `0.1 + 0.2 = 0.30000000000000004`.
  Conversion uses `decimal.Decimal` with ROUND_HALF_UP, so 10.005 NPR
  becomes 1001 paisa, the way a person rounds.
- **`db.py` knows nothing about the terminal** and `cli.py` knows nothing
  about SQL, the two can be tested and changed independently.
- **Dates are AD (Gregorian), `YYYY-MM-DD`.** Bikram Sambat dates are not
  included: correct BS conversion needs a verified BS month-length table
  for each year, and I did not want to ship a half-correct converter.
  Adding one (with a proper table and tests) is a planned next step.
- **No web UI, deliberately.** Research found the
  Nepal-specific apps that win are phone apps with BS dates, bank/wallet
  import and udharo ledgers, a local web dashboard adds hosting and
  security work without matching any of that. The CLI stays fast and
  offline; a phone app is the honest next platform, not a web page.
- **Your data never leaves your computer.** No accounts, no network,
  no analytics. Back it up with `backup` and keep the copy somewhere safe.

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

Expected result: **53 tests, all passing** (verified on Python 3.12;
12 original v1 tests, 32 v2 tests, and 9 deep audit regression tests).

## What changed in v2.0.0

Breaking changes (hence the major version bump):

- **Categories are now a fixed list of 8.** Free-text categories such as
  `0`, `99` or `boguscat` are rejected; a close typo suggests the right
  one. Old databases with custom categories still read fine, but new
  entries and `--category` filters must use the list.
- **`delete` now asks for confirmation** in a terminal, and refuses
  without `--force` when stdin is not a terminal. Scripts must add
  `--force`.

New in v2:

- `edit`, change date, category, amount or note of an expense by id.
- `report`, formatted monthly report: daily average, top category,
  biggest expense, ASCII bar chart, budget status.
- `categories`, the 8 categories with Nepali names and all-time totals.
- `import`, CSV import (export format) with duplicate and bad-row
  skipping, per-row error reporting.
- `backup`, consistent SQLite backup to a file.
- `seed` refuses to run twice on a database that already has expenses
  (use `--force` to allow it).
- Duplicate warning on `add` when an identical expense already exists.
- Money rounding is now half-up via `Decimal` (10.005 NPR → 1001 paisa).
- Amounts are capped at NPR 10 crore per entry; NaN/infinity rejected.
- Notes capped at 500 characters.
- Export, database-open and other file errors now print a clean
  `Error:` message and exit 2 instead of a traceback.
- Ctrl+C exits cleanly (code 130) instead of a traceback.
- Database connections are closed after every command.

## What I learned / next steps

What I learned building this:

- How to structure a real CLI app: `argparse` subcommands, a separate
  database layer, and a thin CLI layer on top.
- Why money should be stored as integers (paisa), not floats, and how
  to test for it (see `test_paisa_rounding_no_float_errors`), including
  why banker's rounding is wrong for money.
- How SQLite constraints (`CHECK (amount_paisa > 0)`) back up input
  validation, and how to make bad input fail with a clear message
  instead of a traceback.
- How to write tests that cover both the database functions and the CLI
  itself, including exit codes.

Next steps (full roadmap in the release notes):

- Correct Bikram Sambat (BS) date support, using a verified BS
  month-length table, with tests against known AD/BS date pairs.
- Income tracking (money in, not just money out) and a monthly
  cash-flow view.
- Recurring expenses (rent on the 1st, every month).
- An Android app is the real next platform, the CLI proves the model,
  but Nepali users track spending on their phones.

## License

MIT, see [LICENSE](LICENSE). Copyright © 2026 Bibek Lamichhane.

## December 2026 deep audit fixes

A line by line audit reproduced and fixed four real bugs, each pinned
by a regression test in `tests/test_audit.py`:

- Dates like `20261210` or `2026-W50-3` were accepted and stored
  verbatim, which made the expense invisible to every monthly summary
  and total. Only strict `YYYY-MM-DD` is accepted now.
- `validate_amount` crashed with a `TypeError` on string amounts; it
  now validates the converted paisa value, and CSV import reads amounts
  as exact decimal text instead of going through `float`.
- Opening a corrupt or non-SQLite database file dumped a traceback;
  it now exits with a clean error message.
- A note starting with `=` could run as a spreadsheet formula when an
  exported CSV was opened in Excel or Sheets. Exported notes are
  neutralised, and import restores the original text so files still
  round trip.
