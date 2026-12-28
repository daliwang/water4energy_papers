"""Module entrypoint for `python3 -m tools.paper_pipeline`."""

from __future__ import annotations

from tools.paper_pipeline.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
