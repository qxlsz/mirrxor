#!/bin/sh
# Run from the repository root with Blood 0.0.26 on PATH.
set -eu
umask 077
root=$PWD/.private
mkdir -p "$root"
work=$(mktemp -d "$root/build.XXXXXXXX")
torch=64da953a8965aefc2c86ad137e99f692e350aa66
cli=967bde041196558c43c8fbd2262fb5f800494df3
git clone -q https://github.com/tribaxat/blood-torch.git "$work/torch"
git -C "$work/torch" checkout -q --detach "$torch"
test "$(git -C "$work/torch" rev-parse HEAD)" = "$torch"
git archive "$cli" pulse-blood > "$work/scorer.tar"
tar xf "$work/scorer.tar" -C "$root"
export HOME="$root/home"
blood --version | grep -F 'blood 0.0.26 '
mkdir "$work/fit"
cp pulse-fit/*.blood "$work/fit/"
echo 'Workspace { members: ["fit","torch"] }' > "$work/workspace.blood"
(cd "$work/fit" && blood check && blood build --release -o "$root/fit")
(cd "$root/pulse-blood" && blood build --release -o "$root/score")
