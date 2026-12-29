#!/bin/sh
# Pass a clean, pinned upstream checkout. All staging stays local.
set -eu
root=$(cd "$1" && pwd)
test "$(git -C "$root" rev-parse HEAD)" = 64da953a8965aefc2c86ad137e99f692e350aa66
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir "$stage/lib" "$stage/app"
git -C "$root" archive HEAD | tar -xf - -C "$stage"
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
if [ "${2:-}" != "--check" ]; then
    test "$(uname -sm)" = "Linux x86_64"
    blood build rankcuda.main --release -o "$dest"
fi
