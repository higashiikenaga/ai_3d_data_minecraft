#!/usr/bin/env bash
# Local GPU backend (TRELLIS + SDXL-Turbo) for Linux / WSL2.
#
# Usage: scripts/linux/setup_gpu.sh [--quality] [--arch 7.0] [--force]
#   --quality  also build nvdiffrast / diff-gaussian-rasterization / diffoctreerast
#              (only needed for `mc3d serve --quality`; needs nvcc matching CUDA 12.x)
#   --arch     CUDA compute capability for those builds (V100 = 7.0)
#   --force    continue even if no NVIDIA GPU / unsupported Python is detected
# Env: PYTHON=python3.11 to pick the interpreter, DRY_RUN=1 to only print the commands.
#
# Prebuilt wheels are used for PyTorch (CUDA 12.4), xformers, spconv and kaolin, so no
# system CUDA toolkit is needed unless you pass --quality.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
ROOT="$(pwd)"
TRELLIS_DIR="$ROOT/third_party/TRELLIS"

QUALITY=0; ARCH=7.0; FORCE=0
while [ $# -gt 0 ]; do
    case "$1" in
        --quality) QUALITY=1 ;;
        --arch) ARCH="${2:?--arch needs a value}"; shift ;;
        --force) FORCE=1 ;;
        -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
        *) echo "unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done

DRY="${DRY_RUN:-0}"
step() { printf '\n=== %s ===\n' "$1"; }
run() { echo "+ $*"; [ "$DRY" = 1 ] || "$@"; }
try() { echo "+ $*"; [ "$DRY" = 1 ] || "$@" || echo "[warn] failed (continuing): $*"; }
die() { echo "[NG] $*" >&2; exit 1; }

step "Checking prerequisites"
command -v git >/dev/null || die "git not found"
if command -v nvidia-smi >/dev/null && nvidia-smi -L >/dev/null 2>&1; then
    nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
else
    echo "[warn] no NVIDIA GPU / driver detected (nvidia-smi failed)."
    echo "       The local backend cannot run without one; 'mc3d serve --backend cloud' still works."
    [ "$FORCE" = 1 ] || die "install the NVIDIA driver (and the GPU), or re-run with --force"
fi
PY="${PYTHON:-python3}"
"$PY" -c 'import sys; print("Python", sys.version.split()[0])'
if ! "$PY" -c 'import sys; sys.exit(0 if (3, 9) <= sys.version_info[:2] <= (3, 12) else 1)'; then
    echo "[warn] TRELLIS dependencies (PyTorch 2.5 / spconv wheels) support Python 3.9-3.12."
    echo "       Install python3.11 and run: PYTHON=python3.11 $0"
    [ "$FORCE" = 1 ] || die "unsupported Python (use --force to try anyway)"
fi
if [ "$QUALITY" = 1 ]; then
    command -v nvcc >/dev/null || die "--quality needs nvcc (CUDA Toolkit 12.x)"
    nvcc --version | grep release
    nvcc --version | grep -q "release 12" || echo "[warn] nvcc is not CUDA 12.x; extension builds may fail against torch cu124"
fi

step "Python virtual environment (.venv)"
[ -d .venv ] || run "$PY" -m venv .venv
PYV="$ROOT/.venv/bin/python"
[ "$DRY" = 1 ] && PYV=python
run "$PYV" -m pip install --upgrade pip wheel setuptools ninja
run "$PYV" -m pip install -e .

step "PyTorch 2.5.1 (CUDA 12.4) + xformers"
run "$PYV" -m pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cu124
run "$PYV" -m pip install xformers==0.0.28.post3 --index-url https://download.pytorch.org/whl/cu124

step "TRELLIS source"
mkdir -p third_party
[ -d "$TRELLIS_DIR" ] || run git clone --recurse-submodules https://github.com/microsoft/TRELLIS.git "$TRELLIS_DIR"

step "TRELLIS dependencies"
run "$PYV" -m pip install pillow imageio imageio-ffmpeg tqdm easydict opencv-python-headless scipy \
    rembg onnxruntime trimesh xatlas pyvista pymeshfix igraph transformers safetensors huggingface_hub \
    spconv-cu120 \
    "git+https://github.com/EasternJournalist/utils3d.git@9a4eb15e4021b67b12c460c7057d642626897ec8"
try "$PYV" -m pip install kaolin==0.17.0 -f https://nvidia-kaolin.s3.us-east-2.amazonaws.com/torch-2.5.1_cu124.html

step "Text-to-image (SDXL-Turbo via diffusers)"
run "$PYV" -m pip install "diffusers>=0.30" accelerate

if [ "$QUALITY" = 1 ]; then
    step "Texture baking extras (compiling CUDA extensions, takes a while)"
    export TORCH_CUDA_ARCH_LIST="$ARCH" FORCE_CUDA=1
    try "$PYV" -m pip install --no-build-isolation "git+https://github.com/NVlabs/nvdiffrast.git"
    [ -d third_party/mip-splatting ] || run git clone https://github.com/autonomousvision/mip-splatting.git third_party/mip-splatting
    try "$PYV" -m pip install --no-build-isolation third_party/mip-splatting/submodules/diff-gaussian-rasterization
    [ -d third_party/diffoctreerast ] || run git clone --recurse-submodules https://github.com/JeffreyXiang/diffoctreerast.git third_party/diffoctreerast
    try "$PYV" -m pip install --no-build-isolation third_party/diffoctreerast
fi

step "Checking the installation"
export MC3D_TRELLIS_DIR="$TRELLIS_DIR"
if [ "$DRY" = 1 ]; then
    echo "+ $PYV -m mc3d doctor --trellis-dir $TRELLIS_DIR"
elif "$PYV" -m mc3d doctor --trellis-dir "$TRELLIS_DIR"; then
    echo; echo "Done. Start the server with:  scripts/linux/start_server.sh"
else
    echo; echo "[warn] some checks failed (see [NG] above). The cloud backend still works: scripts/linux/start_server.sh cloud"
fi
