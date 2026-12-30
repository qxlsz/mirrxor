#!/bin/zsh
# Offline, serial build with a pre-provisioned Python environment.
set -euo pipefail
umask 077
cd "${0:A:h}/.."
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export OPENCV_FOR_THREADS_NUM=1 NUMEXPR_NUM_THREADS=1 QT_THREAD_COUNT=1 PYTHONDONTWRITEBYTECODE=1
py=${PYTHON:-python3.13}
[[ $(uname -m) == arm64 && $("$py" -c 'import platform; print(platform.machine())') == arm64 ]]
out="$PWD/.private/public-dmg"
mkdir -p "$out"
tmp=$(mktemp -d "$out/build.XXXXXXXX")
mountpoint=$(mktemp -d /tmp/mirrxor-mount.XXXXXXXX)
mounted=0
cleanup() {
    if (( mounted )); then
        hdiutil detach "$mountpoint" || return 1
    fi
    rmdir "$mountpoint" 2>/dev/null || true
    rm -rf "$tmp"
}
trap cleanup EXIT
export PULSE_BUILD_ASSETS="$tmp/.private"
mkdir "$PULSE_BUILD_ASSETS"
swiftc -j 1 -num-threads 1 -O -emit-library -target arm64-apple-macos15.0 \
    -Xlinker -install_name -Xlinker @rpath/Camera.dylib \
    -o "$PULSE_BUILD_ASSETS/Camera.dylib" mac_app/Camera.swift mac_app/CameraISPGuard.swift mac_app/VisionFaceROI.swift
"$py" -c 'import os, runpy; p=os.path.abspath("mac_app/icon.py"); os.chdir(os.environ["PULSE_BUILD_ASSETS"]+"/.."); runpy.run_path(p)'
iconutil -c icns -o "$PULSE_BUILD_ASSETS/MirrXor.icns" "$PULSE_BUILD_ASSETS/Pulse.iconset"
stage="$tmp/dist"
"$py" -m PyInstaller --distpath "$stage" --workpath "$tmp/work" mac_app/Public.spec
rm -rf "$stage/MirrXor"
ln -s /Applications "$stage/Applications"
cp mac_app/README-First-Run.txt "$stage/"
verify() {
    "$py" -m mac_app.public_audit "$1"
    codesign --verify --deep --strict "$1/MirrXor.app"
    codesign -dv "$1/MirrXor.app" 2>&1 | grep -F "Signature=adhoc"
    "$1/MirrXor.app/Contents/MacOS/MirrXor" --check
}
verify "$stage"
name=MirrXor-arm64.dmg
hdiutil create -srcfolder "$stage" -fs HFS+ -volname "MirrXor" -format UDZO \
    -imagekey zlib-level=6 -imagekey threads=1 -nospotlight "$tmp/$name"
hdiutil attach -nobrowse -readonly -mountpoint "$mountpoint" "$tmp/$name"
mounted=1
verify "$mountpoint"
hdiutil detach "$mountpoint"
mounted=0
mv -f "$tmp/$name" "$out/$name"
stat -f '%z bytes' "$out/$name"
shasum -a 256 "$out/$name"
