#!/usr/bin/env bash
# Usage: scripts/linux/start_server.sh [local|cloud] [extra `mc3d serve` options...]
#   scripts/linux/start_server.sh cloud
#   scripts/linux/start_server.sh local --quality
#   scripts/linux/start_server.sh cloud --vlm-model gemma3:12b
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
[ -f .venv/bin/activate ] || { echo "run scripts/linux/setup.sh first" >&2; exit 1; }
# shellcheck disable=SC1091
. .venv/bin/activate
BACKEND="${1:-local}"
[ $# -gt 0 ] && shift
export MC3D_TRELLIS_DIR="${MC3D_TRELLIS_DIR:-$(pwd)/third_party/TRELLIS}"
export PYTHONUTF8=1
echo "Starting: mc3d serve --backend $BACKEND $* (Ctrl+C to stop)"
exec mc3d serve --backend "$BACKEND" "$@"
