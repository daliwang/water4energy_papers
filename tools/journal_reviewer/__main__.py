"""Allow running as `python3 -m tools.journal_reviewer`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
