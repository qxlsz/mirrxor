#!/bin/sh
# Run from repository root with Blood 0.0.26 on PATH and the pinned local BloodTorch checkout.
set -eu
umask 077
blood --version | grep -qF 'blood 0.0.26 '
mkdir -p .private
root=$PWD/.private
stage=$(mktemp -d "$root/build.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
test "$(git -C "$1" rev-parse HEAD)" = 64da953a8965aefc2c86ad137e99f692e350aa66
mkdir "$stage/app" "$stage/torch"
git -C "$1" archive HEAD | tar -xf - -C "$stage/torch"
echo 'Workspace { members: ["torch","app"] }' > "$stage/workspace.blood"
echo 'Package { name: "v11", entry: "v11.main", deps: [Dep { name: "bloodtorch", source: .Path { path: "../torch" } }] }' > "$stage/app/package.blood"
cp v11/head.blood "$stage/app/main.blood"
cd "$stage/app"
export HOME="$root/home"
blood check
blood build --release -o "$root/v11"
