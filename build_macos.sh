#!/usr/bin/env bash
set -euo pipefail

# Always run relative to the repository folder containing this script.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Python 3.12 is the preferred build interpreter. Select an installed version
# that PySide6 supports; do not silently build under a too-new system Python.
PYTHON_BIN=""
for candidate in "${PYTHON_BIN_OVERRIDE:-}" python3.12 python3.13 python3.14 python3.15 python3.11 python3.10; do
    [ -n "$candidate" ] || continue
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(0 if (3, 10) <= sys.version_info[:2] < (3, 16) else 1)' >/dev/null 2>&1; then
        PYTHON_BIN="$candidate"
        break
    fi
done

if [ -z "$PYTHON_BIN" ]; then
    echo "Build requires Python 3.10–3.15; install Python 3.12 (recommended) and rerun." >&2
    exit 2
fi

# Rebuild a stale/incompatible venv instead of reusing it after a Python upgrade.
if [ -x .venv/bin/python ] && ! .venv/bin/python -c 'import sys; raise SystemExit(0 if (3, 10) <= sys.version_info[:2] < (3, 16) else 1)' >/dev/null 2>&1; then
    rm -rf .venv
fi
if [ ! -x .venv/bin/python ]; then
    "$PYTHON_BIN" -m venv .venv
fi

source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt -r build_requirements.txt
python build_macos_installer.py
