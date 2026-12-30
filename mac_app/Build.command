#!/bin/zsh
# One-time private build, from Finder or the project root.
set -eu
umask 077
cd "${0:A:h}/.."
[[ $(uname -m) == arm64 ]] || { echo "Use Apple Silicon with native Python."; exit 1; }
for model in .private/macpulse/model.{safetensors,gguf}; do
    [[ -f "$model" ]] || { echo "Missing local $model. See mac_app/README.md"; exit 1; }
done
envdir=.private/package
if [[ ! -x "$envdir/bin/python" ]]; then
    "${PYTHON:-python3.13}" -m venv "$envdir"
fi
py="$envdir/bin/python"
"$py" -m pip install --disable-pip-version-check -r mac_app/requirements.txt pyinstaller==6.22.3
"$py" -m unittest macpulse.test_fixtures mac_app.test_icon mac_app.test_mlx_guardrails mac_app.test_awb_guard mac_app.test_camera_isp_guard mac_app.test_face_lock mac_app.test_short_window_pos mac_app.test_lag_align_v3 mac_app.test_vision_roi_integration mac_app.test_app mac_app.test_pairing mac_app.test_comparison mac_app.test_camera_resume mac_app.test_camera_bridge mac_app.test_receiver mac_app.test_lan mac_app.test_preflight mac_app.test_camera_status mac_app.test_session_quality mac_app.test_v4_interactions mac_app.test_loop mac_app.test_close calibration.test_personal calibration.test_baseline calibration.test_consent
sandbox-exec -D PRIVATE="$(pwd -P)/.private/macpulse" -f mac_app/offline.sb "$py" -m unittest mac_app.test_soak
# The weights being packaged must pass as well. Without these settings missing weights only skip the tests.
MIRRXOR_REQUIRE_REAL_MODELS=1 MIRRXOR_REAL_MODEL_DIR=.private/macpulse "$py" -m unittest mac_app.test_real_model_parity
swiftc -O -emit-library -target arm64-apple-macos15.0 -Xlinker -install_name -Xlinker @rpath/Camera.dylib -o .private/Camera.dylib mac_app/Camera.swift mac_app/CameraISPGuard.swift mac_app/VisionFaceROI.swift
"$py" mac_app/icon.py
iconutil -c icns .private/Pulse.iconset
"$py" -m PyInstaller --noconfirm --distpath .private/v2/dist --workpath .private/build313 mac_app/Pulse.spec
"$py" -m mac_app.portability --source . --bundle .private/v2/dist/Pulse.app --relocate
cd .private/v2
codesign --verify --deep --strict dist/Pulse.app
dist/Pulse.app/Contents/MacOS/Pulse --check
ditto -c -k --keepParent --norsrc dist/Pulse.app Pulse-v2-Mac-arm64.zip
echo "Private build and ZIP are ready. Double-click Launch.command."
