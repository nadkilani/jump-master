"""Module entrypoint for `python -m scripts.reflex_windows`."""

from __future__ import annotations

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
