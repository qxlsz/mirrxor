"""Short-lived camera owner. Only the UI launches this after consent."""
import json
import os
import sys
import threading

import cv2

from macpulse.decoder import PulseDecoder
from .camera_status import (
    make_host_environment,
    open_error_payload,
    read_error_message,
)


def send(meta, pixels=b""):
    header = json.dumps(meta, allow_nan=False, separators=(",", ":")).encode()
    stream = sys.stdout.buffer
    stream.write(header + b"\n")
    stream.write(pixels)
    stream.flush()


def run(path, stop, source, factory=PulseDecoder, env=None):
    try:
        decoder = factory(path)
    except Exception:
        send(dict(error="Model unavailable. Check the local weights and config."))
        return
    if stop.is_set():
        return
    cap = None
    try:
        cap = source()
        if cap.code != 1:
            host_env = env or make_host_environment(frozen=getattr(sys, "frozen", False))
            send(open_error_payload(cap.code, env=host_env))
            return
        while not stop.is_set():
            ok, frame = cap.read()
            if stop.is_set():
                break
            if not ok:
                send(dict(error=read_error_message(cap.code)))
                break
            now = cap.stamp
            h, w = frame.shape[:2]
            if max(h, w) > 800:
                scale = 800 / max(h, w)
                frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                h, w = frame.shape[:2]
            result = decoder.push(frame, now)
            send(dict(time=now, w=w, h=h, result=result), frame.tobytes())
    finally:
        if cap is not None:
            cap.release()
        decoder.reset()


def main():
    from .native import AUTH_NOT_DETERMINED, Camera, ROOT, auth_status
    selection = json.loads(sys.stdin.buffer.readline())
    stop = threading.Event()

    def watch_parent():
        os.read(0, 1)
        stop.set()

    threading.Thread(target=watch_parent, daemon=True).start()

    def open_camera():
        if auth_status() == AUTH_NOT_DETERMINED:
            send(dict(permission="pending"))
        return Camera(selection["uid"], stop)

    run(ROOT / "macpulse" / selection["model"], stop, open_camera)


if __name__ == "__main__":
    main()
