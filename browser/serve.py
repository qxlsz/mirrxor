"""Loopback preview. Only the explicit ONNX endpoint is outside the Space."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil

here = Path(__file__).resolve().parent
model = here.parent / ".private/rhythm.onnx"


class Preview(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(here / "space"), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Permissions-Policy", "microphone=(), camera=(self)")
        super().end_headers()

    def do_GET(self):
        if self.headers.get("Host") != "127.0.0.1:8754":
            return self.send_error(403)
        if self.path == "/rhythm.onnx" and model.is_file():
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(model.stat().st_size))
            self.end_headers()
            with model.open("rb") as src:
                shutil.copyfileobj(src, self.wfile)
        else:
            super().do_GET()


ThreadingHTTPServer(("127.0.0.1", 8754), Preview).serve_forever()
