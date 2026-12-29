#!/bin/sh
# From pulse/ with Blood 0.0.26 on PATH and a local BloodTorch Git checkout.
set -eu
umask 077
blood --version | grep -F 'blood 0.0.26 '
root="$PWD/.private"
mkdir -p "$root"
work=$(mktemp -d "$root/pair.XXXXXXXX")
mkdir -p "$work/fit" "$work/torch" "$root/pair-home"
export HOME="$root/pair-home"
git -C "$1" archive 64da953a8965aefc2c86ad137e99f692e350aa66 > "$work/torch.tar"
tar xf "$work/torch.tar" -C "$work/torch"
cp pair-fit/*.blood "$work/fit/"
echo 'Workspace { members: ["fit","torch"] }' > "$work/workspace.blood"
(cd "$work/fit" && blood check && blood build --release -o "$root/pair-fit")
