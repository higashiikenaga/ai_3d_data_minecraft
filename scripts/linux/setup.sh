#!/usr/bin/env bash
# Basic install (free cloud APIs, node builder, VLM loop, tests). No GPU needed.
# Usage: scripts/linux/setup.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

PY="${PYTHON:-python3}"
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
    echo "[NG] Python 3.9+ is required (set PYTHON=/path/to/python3 to choose one)" >&2
    exit 1
fi
if [ ! -d .venv ]; then
    "$PY" -m venv .venv || { echo "[NG] could not create .venv (Debian/Ubuntu: sudo apt install python3-venv)" >&2; exit 1; }
fi
# shellcheck disable=SC1091
. .venv/bin/activate
python -m pip install --upgrade pip >/dev/null
pip install -e ".[dev]"

echo
echo "[OK] mc3d installed in $(pwd)/.venv"
echo "Next:"
echo "  scripts/linux/smoke_test.sh            # check that everything works"
echo "  scripts/linux/start_server.sh cloud    # generation server for the /ai3d plugin"
echo "  docs/GPU_SETUP.md                      # local GPU (TRELLIS)"
