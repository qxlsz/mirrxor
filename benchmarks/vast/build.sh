#!/bin/sh
# Pass a clean, pinned upstream checkout. All staging stays local.
set -eu
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir "$stage/lib" "$stage/app"
if [ -f "$1" ]; then
    # GitHub codeload tar.gz for the exact commit below, on Linux.
    echo "88cc5b8b3d3e91580508c936654348b76b334244d35e694edb9c51c0d4fc686c  $1" | sha256sum -c -
    tar xzf "$1" --strip-components=1 -C "$stage"
else
    root=$(cd "$1" && pwd)
    test "$(git -C "$root" rev-parse HEAD)" = 64da953a8965aefc2c86ad137e99f692e350aa66
    git -C "$root" archive HEAD | tar -xf - -C "$stage"
fi
for src in "$stage"/*.blood "$stage"/gpu/*.blood; do
    case "${src##*/}" in main.blood|checks.blood|workspace.blood|package.blood|*_tests.blood) continue;; esac
    cp "$src" "$stage/lib/"
done
sed -e '/entry:/d' -e 's/windows: Link/linux: Link/' "$stage/gpu/package.blood" > "$stage/lib/package.blood"
echo 'Workspace { members: ["lib","app"] }' > "$stage/workspace.blood"
echo 'Package { name: "rankcuda", entry: "rankcuda.main", deps: [Dep { name: "bloodtorch", source: .Path { path: "../lib" }, allow_ffi: true }] }' > "$stage/app/package.blood"
cp "$(dirname "$0")/main.blood" "$stage/app/"
dest=$PWD/rankcuda
cd "$stage"
blood check
if [ "${2:-}" = "--zig" ]; then
    test "$(uname -sm)" = "Linux x86_64"
    blood build rankcuda.main --target x86_64-unknown-linux-gnu --emit ir --release -o ir
    mkdir obj
    for src in ir/*.ll; do
        python -m ziglang cc -target x86_64-linux-gnu -O3 -ffp-contract=off -c "$src" -o "obj/${src##*/}.o"
    done
    python -m ziglang cc -target x86_64-linux-gnu -o "$dest" obj/*.o -lm "${CUDA_DRIVER:?}" "${CUBLAS:?}"
elif [ "${2:-}" = "--linux-ir" ]; then
    blood build rankcuda.main --target x86_64-unknown-linux-gnu --emit ir --release -o "$dest.ll"
elif [ "${2:-}" != "--check" ]; then
    test "$(uname -sm)" = "Linux x86_64"
    blood build rankcuda.main --release -o "$dest"
fi
