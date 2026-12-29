"""Public POS-only build. No private spec, model discovery or source-tree glob."""
import os
from pathlib import Path
import cv2

root = Path(SPECPATH).parent
assets = Path(os.environ["PULSE_BUILD_ASSETS"])
a = Analysis([str(root / "mac_app/public_main.py")], pathex=[str(root)],
    binaries=[(str(assets / "Camera.dylib"), ".")],
    datas=[(cv2.data.haarcascades + "haarcascade_frontalface_default.xml", "cv2/data")],
    excludes=["mlx", "safetensors", "macpulse.weights", "macpulse.decoder",
              "mac_app.profile_ui", "mac_app.watch_relay", "cryptography",
              "scipy", "av", "gguf", "torch", "PySide6.QtNetwork"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Pulse",
          console=False, target_arch="arm64", argv_emulation=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Pulse")
app = BUNDLE(coll, icon=str(assets / "Pulse.icns"), name="Pulse.app",
    bundle_identifier="local.mirrxor.pulse.public",
    info_plist={
        "NSCameraUsageDescription": "Estimate pulse locally after you press Start. No recording.",
        "NSCameraUseContinuityCameraDeviceType": True,
        "LSMinimumSystemVersion": "15.0",
        "CFBundleShortVersionString": "4.0",
        "NSHighResolutionCapable": True,
    })
