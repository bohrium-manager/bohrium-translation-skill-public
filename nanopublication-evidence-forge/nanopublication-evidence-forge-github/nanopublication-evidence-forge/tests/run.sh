#!/usr/bin/env bash
set -euo pipefail
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
python3 -B "$ROOT/scripts/contract.py" --self-test
python3 -B "$ROOT/scripts/nanopub.py" selftest --fixtures "$ROOT/tests/fixtures.json"
