"""Confirm the virtualenv has Python 3.12 and Harbor 0.25.0."""

from __future__ import annotations

import importlib.metadata
import sys


def main() -> None:
    version = importlib.metadata.version("harbor")
    print(f"Harbor {version} is installed in .venv. Do not upgrade to 0.27.")
    if version != "0.25.0":
        raise SystemExit(f"Harbor {version} is not 0.25.0")
    if sys.version_info[:2] != (3, 12):
        raise SystemExit(f"Python {sys.version} is not 3.12")


if __name__ == "__main__":
    main()
