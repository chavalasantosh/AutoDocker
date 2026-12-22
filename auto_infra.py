#!/usr/bin/env python3
"""Flexible entrypoint alias for Auto Docker / Auto Infra."""

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from auto_docker import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
