"""Check the distribution directory before imaging and again after mounting."""
import os
from pathlib import Path
import sys
import plistlib

WEIGHTS = {".safetensors", ".gguf", ".pt", ".pth", ".onnx", ".ckpt", ".npz",
           ".npy", ".mlmodel", ".mlpackage", ".weights", ".tflite", ".h5", ".bin"}


def audit_python(executable, markers):
    from PyInstaller.archive.readers import CArchiveReader

    contents = executable.parent.parent
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    if (any(info.get(key) != "MirrXor" for key in
            ("CFBundleName", "CFBundleDisplayName", "CFBundleExecutable"))
            or info.get("CFBundleShortVersionString") != "0.4.1"
            or not info.get("NSLocalNetworkUsageDescription")):
        raise ValueError("Incorrect public metadata")
    if (contents / "Resources/mac_app/updater.py").read_bytes() != Path(__file__).with_name("updater.py").read_bytes():
        raise ValueError("Updater source mismatch")
    archive = CArchiveReader(str(executable))
    modules = archive.open_embedded_archive("PYZ.pyz")
    if "mac_app.updater" not in modules.toc or b"Built by Blood" not in modules.extract("mac_app.charts", raw=True):
        raise ValueError("Missing updater or attribution")
    allowed = {"macpulse", "macpulse.stream", "macpulse.features", "macpulse.pos_decoder"}
    if {m for m in modules.toc if m.split(".")[0] == "macpulse"} != allowed:
        raise ValueError("Unexpected pulse modules in executable")
    for name in modules.toc:
        data = modules.extract(name, raw=True) or b""
        if any(m in data for m in markers):
            raise ValueError(f"Local build path in {name}")


def audit(root):
    root = Path(root).resolve()
    app = root / "MirrXor.app"
    link = root / "Applications"
    if not link.is_symlink() or os.readlink(link) != "/Applications":
        raise ValueError("Invalid drag-install target")
    if not app.is_dir() or not (root / "README-First-Run.txt").is_file():
        raise ValueError("Incomplete installer")
    markers = (os.fsencode(Path.cwd()), os.fsencode(Path.home()) + b"/",
               os.fsencode(sys.prefix), b"/.private/", b".private/macpulse")
    for path in root.rglob("*"):
        if path.name.casefold() == ".private" or path.suffix.lower() in WEIGHTS:
            raise ValueError(f"Forbidden asset: {path}")
        if path.is_symlink():
            if path == link:
                continue
            target = Path(os.readlink(path))
            if (target.is_absolute() or ".private" in target.parts or
                    not path.resolve(strict=True).is_relative_to(app)):
                raise ValueError(f"External link: {path}")
        elif path.is_file():
            with path.open("rb") as f:
                header = f.peek(128)[:128]
                if header.startswith(b"GGUF") or (header[8:9] == b"{" and
                        b'"dtype"' in header and int.from_bytes(header[:8], "little") < 100_000_000):
                    raise ValueError(f"Disguised model: {path}")
                previous = b""
                while chunk := f.read(1024 * 1024):
                    data = previous + chunk
                    if any(m in data for m in markers):
                        raise ValueError(f"Local build path: {path}")
                    previous = data[-max(map(len, markers)):]
    audit_python(app / "Contents/MacOS/MirrXor", markers)
    print("Public audit passed: 0 weight files, 0 private or local build paths")


if __name__ == "__main__":
    audit(sys.argv[1])
