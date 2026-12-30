#!/usr/bin/env python3
"""Run every offline release check: tree structure, derived files, then the full test suite."""

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CHECKS = (
    ("scripts/verify_distribution.py",),
    ("scripts/sync_version.py", "--check"),
    ("-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"),
)


def main():
    if sys.version_info < (3, 10):
        print("FAIL: Python 3.10 or newer is required.", file=sys.stderr)
        return 3
    environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    for check in CHECKS:
        print("RUN: python3 -B " + " ".join(check), flush=True)
        result = subprocess.run([sys.executable, "-B", *check], cwd=ROOT, env=environment, check=False)
        if result.returncode != 0:
            print(f"FAIL: {check[0]} {' '.join(check[1:])} exited {result.returncode}", file=sys.stderr)
            return 1
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    print(f"VERIFIED: Dravux {version} release tree passed all offline checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
