#!/bin/sh
# Build v14_blood/head.blood with Blood 0.0.26 against the pinned BloodTorch checkout.
#   sh v14_blood/build.sh <pinned-blood-torch-dir> <output-binary-path> [stage-parent-dir]
set -eu
umask 077
torch_dir=$1
out_bin=$2
stage_root=${3:-$(dirname "$out_bin")}
blood --version | grep -qF 'blood 0.0.26 '
mkdir -p "$stage_root" "$(dirname "$out_bin")"
stage=$(mktemp -d "$stage_root/build.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
test "$(git -C "$torch_dir" rev-parse HEAD)" = 64da953a8965aefc2c86ad137e99f692e350aa66
mkdir "$stage/app" "$stage/torch" "$stage/home"
git -C "$torch_dir" archive HEAD | tar -xf - -C "$stage/torch"
echo 'Workspace { members: ["torch","app"] }' > "$stage/workspace.blood"
echo 'Package { name: "v14", entry: "v14.main", deps: [Dep { name: "bloodtorch", source: .Path { path: "../torch" } }] }' > "$stage/app/package.blood"
cp v14_blood/head.blood "$stage/app/main.blood"
out_abs=$(cd "$(dirname "$out_bin")" && pwd)/$(basename "$out_bin")
cd "$stage/app"
export HOME="$stage/home"
blood check
blood build --release -o "$out_abs"
shasum -a 256 "$out_abs"
