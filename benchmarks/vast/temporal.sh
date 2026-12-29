set -euo pipefail
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export PATH=/opt/conda/bin:/usr/local/bin:/usr/local/cuda/bin:/usr/sbin:/usr/bin:/bin
cd "$(mktemp -d)"
tar xf -
stage() { echo "RUN_STAGE=$1"; }
trap 'echo "FAILED_LINE=$LINENO"' ERR
stage python
test "$(uname -sm)" = "Linux x86_64"
python -m pip install --disable-pip-version-check -q --no-cache-dir nvidia-ml-py numpy
stage clang
echo 'ziglang==0.13.0 --hash=sha256:3ce0c9f16547e5d61b32e0d226926e9a2552ef4b91fccf7ab5ea1a623a77824b' > pins
python -m pip install --disable-pip-version-check -q --no-cache-dir --only-binary=:all: --require-hashes -r pins
python -m ziglang cc --version | grep 'clang version 18.1.6'
stage libraries
CUDA_DRIVER=$(ldconfig -p | awk '/libcuda.so.1 / && !found {print $NF;found=1}')
CUBLAS=$(find /opt/conda /usr/local -name libcublas.so.13 -print -quit)
test -f "$CUDA_DRIVER"
test -f "$CUBLAS"
export CUDA_DRIVER CUBLAS
export LD_LIBRARY_PATH="$(dirname "$CUBLAS"):${LD_LIBRARY_PATH:-}"
echo 'extern int cuInit(unsigned); extern int cublasCreate_v2(void **); extern int cublasDestroy_v2(void *); int main(void){void *h;return cuInit(0)||cublasCreate_v2(&h)||cublasDestroy_v2(h);}' > probe.c
python -m ziglang cc -target x86_64-linux-gnu probe.c "$CUDA_DRIVER" "$CUBLAS" -o probe
./probe
stage source
python -c 'import urllib.request as u; u.urlretrieve("https://github.com/anomalyco/blood/releases/download/v0.0.25/blood-0.0.25-linux-x86_64.tar.gz","blood.tgz")'
echo '0c5e90877eda2a174500dbe02f37b35b0c5e771a7e60919b3eb42cb517fd7e84  blood.tgz' | sha256sum -c -
mkdir compiler
tar xzf blood.tgz -C compiler
export PATH="$PWD/compiler:$PATH"
blood --version
python -c 'import urllib.request as u; u.urlretrieve("https://codeload.github.com/tribaxat/blood-torch/tar.gz/64da953a8965aefc2c86ad137e99f692e350aa66","lib.tgz")'
printf '#!/bin/sh\nexec python -m ziglang cc "$@"\n' > compiler/clang
chmod +x compiler/clang
stage build
sh build.sh lib.tgz --zig
stage blood
python -u run.py
test -f checkpoint.npz
test "$(stat -c %s checkpoint.npz)" -le 16777216
echo "SHA256=$(sha256sum checkpoint.npz | cut -d' ' -f1)"
echo "CHECKPOINT=$(base64 -w0 checkpoint.npz)"
