"""Entry point so `python -m expense_tracker` works."""

from .cli import run

if __name__ == "__main__":
    raise SystemExit(run())
