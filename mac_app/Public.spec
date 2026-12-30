"""Public POS-only build. No private spec, model discovery or source-tree glob."""
import os
from pathlib import Path
import cv2

root = Path(SPECPATH).parent
assets = Path(os.environ["PULSE_BUILD_ASSETS"])
a = Analysis([str(root / "mac_app/public_main.py")], pathex=[str(root)],
    binaries=[(str(assets / "Camera.dylib"), ".")],
    datas=[(str(root / "mac_app/updater.py"), "mac_app"),
           (cv2.data.haarcascades + "haarcascade_frontalface_default.xml", "cv2/data")],
    excludes=["mlx", "safetensors", "macpulse.weights", "macpulse.decoder",
              "mac_app.profile_ui",
              "scipy", "av", "gguf", "torch", "PySide6.QtNetwork"])
# As in Pulse.spec, omit the Rust CI path inventory, retaining licenses.
inventory = "cryptography-51.0.1.dist-info/sboms/cryptography-rust.cyclonedx.json"
a.datas = [entry for entry in a.datas if entry[0] != inventory]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MirrXor",
          console=False, target_arch="arm64", argv_emulation=False)
coll = COLLECT(exe, a.binaries, a.datas, name="MirrXor")
app = BUNDLE(coll, icon=str(assets / "MirrXor.icns"), name="MirrXor.app",
    bundle_identifier="local.mirrxor.pulse.public",
    info_plist={
        "NSCameraUsageDescription": "Estimate pulse locally after you press Start. No recording.",
        "NSCameraUseContinuityCameraDeviceType": True,
        "NSCameraReactionEffectGesturesEnabledDefault": False,
        "NSLocalNetworkUsageDescription": "Receive Watch readings on your chosen private network when you select Link iPhone.",
        "LSMinimumSystemVersion": "15.0",
        "CFBundleName": "MirrXor",
        "CFBundleDisplayName": "MirrXor",
        "CFBundleVersion": "0.4.1",
        "CFBundleShortVersionString": "0.4.1",
        "NSHighResolutionCapable": True,
    })
