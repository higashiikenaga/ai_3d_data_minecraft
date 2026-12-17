#!/usr/bin/env bash
# Quick end-to-end check of everything that works offline, plus optional VLM / GPU probes.
# Usage: scripts/linux/smoke_test.sh [--vlm]     (--vlm also runs a real `mc3d design`)
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
[ -f .venv/bin/activate ] || { echo "run scripts/linux/setup.sh first" >&2; exit 1; }
# shellcheck disable=SC1091
. .venv/bin/activate

OUT=output/smoke
mkdir -p "$OUT"
fail=0
step() { printf '\n=== %s ===\n' "$1"; }
check() { if "$@"; then echo "[OK] $*"; else echo "[NG] $*"; fail=1; fi; }

step "unit tests"
check python -m pytest -q

step "node builder (examples)"
check mc3d build examples/house.json -o "$OUT/house.schem" --no-preview
check mc3d build examples/house.json -o "$OUT/house3.schem" --set floors=3 --set w=15 --no-preview
check mc3d build examples/tower.json -o "$OUT/tower.schem"
for f in house house3 tower; do
    check test -s "$OUT/$f.schem"
done

step "structured-output schemas"
check sh -c 'mc3d schema | python -c "import json,sys; json.load(sys.stdin)"'
check sh -c 'mc3d schema --patch | python -c "import json,sys; json.load(sys.stdin)"'

step "local GPU backend (optional)"
mc3d doctor | tail -4 || true

step "VLM server (optional)"
URL="${MC3D_VLM_URL:-http://localhost:11434/v1}"
MODEL="${MC3D_VLM_MODEL:-qwen2.5vl:7b}"
if curl -fsS --max-time 3 "$URL/models" >/tmp/mc3d_vlm_models.json 2>/dev/null; then
    echo "[OK] VLM server reachable at $URL (model: $MODEL)"
    python - <<PY
import json
ids = [m.get("id") for m in json.load(open("/tmp/mc3d_vlm_models.json")).get("data", [])]
print("     models:", ", ".join(ids) or "(none)")
print("     [OK] model installed" if "$MODEL" in ids else "     [..] '$MODEL' not in the list: ollama pull $MODEL, or set MC3D_VLM_MODEL")
PY
    if [ "${1:-}" = "--vlm" ]; then
        step "mc3d design (real VLM, no reference image)"
        check mc3d design "a small stone cottage with a red roof" -o "$OUT/cottage.schem" \
            --reference none --iterations 2 --vlm-model "$MODEL"
    else
        echo "     run with --vlm to test a real design"
    fi
else
    echo "[..] no VLM server at $URL (fine; install Ollama or set MC3D_VLM_URL to test mc3d design)"
fi

echo
if [ "$fail" = 0 ]; then
    echo "All checks passed. Outputs: $(pwd)/$OUT"
else
    echo "Some checks FAILED (see [NG] above)."
fi
exit "$fail"
