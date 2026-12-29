#!/bin/sh
# Installs every tool the benchmark needs into benchmarks/blood/.tools and
# nowhere else. Tested on macOS arm64 only. Each download is pinned by SHA-256.
# Rerunning reuses finished downloads. Needs curl, git, tar and shasum.
set -eu
cd "$(dirname "$0")"
[ "$(uname -sm)" = "Darwin arm64" ] || { echo "Pinned artifacts are for macOS arm64 only" >&2; exit 1; }
T="$PWD/.tools"
mkdir -p "$T/dl" "$T/home" "$T/tmp"

BLOOD=0.0.25
BLOODTORCH=64da953a8965aefc2c86ad137e99f692e350aa66
HEMERA=hemera_blood-0.60.0-py315-none-macosx_15_0_arm64.whl

fetch() {  # url, sha256
    file="$T/dl/$(basename "$1")"
    if [ ! -f "$file" ]; then
        curl -fsSL --proto '=https' --tlsv1.2 -o "$file.part" "$1"
        mv "$file.part" "$file"
    fi
    echo "$2  $file" | shasum -a 256 -c - >/dev/null || { echo "Checksum mismatch: $file" >&2; exit 1; }
}

fetch "https://github.com/anomalyco/blood/releases/download/v$BLOOD/blood-$BLOOD-macos-arm64.tar.gz" \
    d480f13c805a11a829297fd5dcc9cb0cef71fbcbbacae87725dd3edaabdbe566
fetch "https://github.com/astral-sh/uv/releases/download/0.14.0/uv-aarch64-apple-darwin.tar.gz" \
    9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1
fetch "https://github.com/aahmed-se/hemera/releases/download/v0.60.0/$HEMERA" \
    68b765e6091c36cfed59e71ad9bf34fcbd34f20def08ee3058d5d6d27de78c48

[ -x "$T/blood/blood" ] || { mkdir -p "$T/blood" && tar -xzf "$T/dl/blood-$BLOOD-macos-arm64.tar.gz" -C "$T/blood"; }
[ -x "$T/uv/uv" ] || { mkdir -p "$T/uv" && tar -xzf "$T/dl/uv-aarch64-apple-darwin.tar.gz" -C "$T/uv" --strip-components 1; }

# BloodTorch has no macOS release. Use its source at one commit, never executed from here.
if [ ! -d "$T/blood-torch/.git" ]; then
    git clone -q https://github.com/tribaxat/blood-torch "$T/blood-torch"
fi
git -C "$T/blood-torch" -c advice.detachedHead=false checkout -q "$BLOODTORCH"
[ "$(git -C "$T/blood-torch" rev-parse HEAD)" = "$BLOODTORCH" ]

# A private Python 3.15 with NumPy, PyTorch and the Hemera wheel. No user caches.
export HOME="$T/home" UV_CACHE_DIR="$T/uv-cache" UV_PYTHON_INSTALL_DIR="$T/python" UV_PYTHON_PREFERENCE=only-managed
if [ ! -x "$T/venv/bin/python" ]; then
    "$T/uv/uv" python install -q 3.15.3
    "$T/uv/uv" venv -q --python 3.15.3 "$T/venv"
fi
"$T/uv/uv" pip install -q --python "$T/venv/bin/python" --only-binary :all: --require-hashes -r requirements.txt
"$T/uv/uv" pip install -q --python "$T/venv/bin/python" --no-index --no-deps "$T/dl/$HEMERA"
(cd "$T/home" && "$T/venv/bin/python" -I -c 'import numpy, torch, hemera; print("numpy", numpy.__version__, "torch", torch.__version__, "hemera", hemera.__version__)')
env -i HOME="$T/home" PATH="$T/blood:/usr/bin:/bin" TMPDIR="$T/tmp" "$T/blood/blood" --version
echo "Tools ready in $T"
