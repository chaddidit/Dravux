#!/bin/sh
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)"
command -v python3 >/dev/null 2>&1 || {
  printf 'FAIL: python3 is required.\n' >&2
  exit 3
}
exec python3 -B scripts/verify_release.py
