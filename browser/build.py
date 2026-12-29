"""Build a clean static Space from an explicit allowlist."""
from pathlib import Path
import shutil
import cv2

here = Path(__file__).resolve().parent
space = here / "space"
if space.exists():
    shutil.rmtree(space)
space.mkdir()
for name in ("index.html", "style.css", "app.js", "signal.js", "neural.js",
             "README.md", "ORT-LICENSE.txt"):
    shutil.copyfile(here / "site" / name, space / name)
modules = here / "node_modules"
opencv = modules / "@techstark/opencv-js"
shutil.copyfile(opencv / "dist/opencv.js", space / "opencv.js")
shutil.copyfile(opencv / "LICENSE", space / "OpenCV-LICENSE.txt")
shutil.copyfile(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml", space / "face.xml")
for name in ("ort.wasm.min.js", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm"):
    shutil.copyfile(modules / "onnxruntime-web/dist" / name, space / name)
