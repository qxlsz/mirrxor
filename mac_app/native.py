import ctypes as c
import json
import math
from pathlib import Path
import sys
import time

ROOT = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1] / ".private"

AUTH_NOT_DETERMINED = 0
AUTH_AUTHORIZED = 1
AUTH_DENIED = -2
AUTH_RESTRICTED = -3
AUTH_PENDING = -4
AUTH_UNKNOWN = -5
OPEN_UNAVAILABLE = -1
READ_DISCONTINUITY = -2
READ_INTERRUPTED = -3


def bridge():
    lib = c.CDLL(str(ROOT / "Camera.dylib"))
    lib.pulse_devices.argtypes = [c.c_void_p, c.c_size_t]
    lib.pulse_devices.restype = c.c_size_t
    if hasattr(lib, "pulse_auth_status"):
        lib.pulse_auth_status.argtypes = []
        lib.pulse_auth_status.restype = c.c_int32
    lib.pulse_open.argtypes = [c.c_char_p]
    lib.pulse_open.restype = c.c_int32
    lib.pulse_read.argtypes = [c.c_void_p, c.c_size_t, c.POINTER(c.c_double)]
    lib.pulse_read.restype = c.c_int32
    if hasattr(lib, "pulse_isp_status"):
        lib.pulse_isp_status.argtypes = [c.c_void_p, c.c_size_t]
        lib.pulse_isp_status.restype = c.c_size_t
    lib.pulse_close.restype = None
    return lib


def isp_status(lib=None):
    lib = bridge() if lib is None else lib
    fn = getattr(lib, "pulse_isp_status", None)
    if fn is None:
        return None
    buf = c.create_string_buffer(65536)
    n = int(fn(buf, len(buf)))
    if n <= 0:
        return None
    try:
        data = json.loads(buf.raw[:n])
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def auth_status():
    lib = bridge()
    fn = getattr(lib, "pulse_auth_status", None)
    return int(fn()) if fn is not None else None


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
            if code < 0:
                self.code = code
                break
            if code:
                age = details[2]
                if not math.isfinite(age) or age < 0 or age > 0.55:
                    self.code = READ_DISCONTINUITY
                    break
                if not (math.isfinite(details[0]) and math.isfinite(details[1])):
                    self.code = OPEN_UNAVAILABLE
                    break
                w, h = int(details[0]), int(details[1])
                if w <= 0 or h <= 0 or w * h * 4 > self.buffer.size:
                    self.code = OPEN_UNAVAILABLE
                    break
                self.stamp = time.monotonic() - age
                bgra = self.buffer[:w*h*4].reshape(h, w, 4)
                return True, cv2.cvtColor(bgra, cv2.COLOR_BGRA2BGR)
        return False, None

    def isp_status(self):
        return isp_status(self.lib)

    def release(self):
        self.lib.pulse_close()
        self.buffer.fill(0)
