#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
python3 scripts/build-shortcut.py
# shortcuts sign cannot save directly to some mounted volumes.
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
cp scripts/MirrXor-Watch-Sync.unsigned.shortcut "$stage/MirrXor Watch Sync.shortcut"
/usr/bin/shortcuts sign --mode anyone --input "$stage/MirrXor Watch Sync.shortcut" --output "$stage/signed.shortcut"
mkdir -p public/shortcuts
install -m 644 "$stage/signed.shortcut" public/shortcuts/MirrXor-Watch-Sync.shortcut
python3 scripts/verify-shortcut.py
