#!/usr/bin/env python3
"""Entry point for the MA Ocean Animation Studio engine (stdlib only, Python 3.10+)."""
import pathlib
import sys

if sys.version_info < (3, 10):
    sys.stderr.write("Python 3.10 or newer is required.\n")
    sys.exit(3)
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "lib"))
from studio_engine.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
