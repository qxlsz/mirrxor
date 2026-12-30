# Build only into .private/. Package the two pinned owner-local files explicitly.
from pathlib import Path
import mlx.core
import cv2

root = Path(SPECPATH).parent
private = root / ".private"
mlx_lib = Path(mlx.core.__file__).parent / "lib"
a = Analysis([str(root / "mac_app/__main__.py")], pathex=[str(root)],
    binaries=[(str(private / "Camera.dylib"), "."),
              (str(mlx_lib / "libmlx.dylib"), "mlx/lib")],
    datas=[(cv2.data.haarcascades + "haarcascade_frontalface_default.xml", "cv2/data"), (str(mlx_lib / "mlx.metallib"), "mlx/lib")] +
          [(str(private / "macpulse" / file), "macpulse")
           for file in ("model.safetensors", "model.gguf")],
    hiddenimports=["mlx.core", "mlx._reprlib_fix", "mlx._os_warning", "safetensors.numpy"],
    excludes=["scipy", "av", "gguf", "torch", "PySide6.QtNetwork"])
# The pinned wheel's Rust build inventory embeds its CI runner's absolute
# paths. Keep runtime metadata and licenses, omit only that build artifact.
inventory = "cryptography-51.0.1.dist-info/sboms/cryptography-rust.cyclonedx.json"
a.datas = [entry for entry in a.datas if entry[0] != inventory]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Pulse",
          console=False, target_arch="arm64", argv_emulation=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Pulse")
app = BUNDLE(coll, icon=str(private / "Pulse.icns"), name="Pulse.app", bundle_identifier="local.mirrxor.pulse",
    info_plist={
        "NSCameraUsageDescription": "Measure a research pulse estimate locally after you press Start. No recording.",
        "NSCameraUseContinuityCameraDeviceType": True,
        "NSCameraReactionEffectGesturesEnabledDefault": False,
        "NSLocalNetworkUsageDescription": "Optional private Watch Reference pairing, only when you choose Link iPhone.",
        "LSMinimumSystemVersion": "15.0",
        "NSHighResolutionCapable": True,
    })
