import ctypes as c
import json
from pathlib import Path
import sys
import time

ROOT = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1] / ".private"


def bridge():
    lib = c.CDLL(str(ROOT / "Camera.dylib"))
    lib.pulse_devices.argtypes = [c.c_void_p, c.c_size_t]
    lib.pulse_devices.restype = c.c_size_t
    lib.pulse_open.argtypes = [c.c_char_p]
    lib.pulse_read.argtypes = [c.c_void_p, c.c_size_t, c.POINTER(c.c_double)]
    lib.pulse_close.restype = None
    return lib


def discover():
    buf = c.create_string_buffer(65536)
    n = bridge().pulse_devices(buf, len(buf))
    return json.loads(buf.raw[:n]) if n else []


class Camera:
    def __init__(self, uid, stop):
        import numpy as np
        self.lib = bridge()
        self.buffer = np.empty(4096*2160*4, np.uint8)
        self.stop = stop
        self.code = self.lib.pulse_open(uid.encode())
        self.stamp = None

    def read(self):
        import cv2
        details = (c.c_double * 3)()
        while not self.stop.is_set():
            code = self.lib.pulse_read(self.buffer.ctypes.data, self.buffer.size, details)
            if code == -2:
                self.code = -2
            if code < 0:
                break
            if code:
                self.stamp = time.monotonic() - details[2]
                w, h = map(int, details[:2])
                bgra = self.buffer[:w*h*4].reshape(h, w, 4)
                return True, cv2.cvtColor(bgra, cv2.COLOR_BGRA2BGR)
        return False, None

    def release(self):
        self.lib.pulse_close()
        self.buffer.fill(0)
