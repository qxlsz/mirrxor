"""Short-lived camera owner. Only the UI launches this after consent."""
import json
import os
import sys
import threading

import cv2

from macpulse.decoder import PulseDecoder


def send(meta, pixels=b""):
    header = json.dumps(meta, allow_nan=False, separators=(",", ":")).encode()
    stream = sys.stdout.buffer
    stream.write(header + b"\n")
    stream.write(pixels)
    stream.flush()


def run(path, stop, source, factory=PulseDecoder):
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
            send(dict(error="Allow Camera in System Settings → Privacy & Security → Camera." if cap.code == -2 else "Camera unavailable. Refresh and choose a connected device."))
            return
        while not stop.is_set():
            ok, frame = cap.read()
            if stop.is_set():
                break
            if not ok:
                reason = ("Camera time jumped. Restart for a fresh window." if cap.code == -2
                          else "Camera disconnected. Reconnect and start again.")
                send(dict(error=reason))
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
    from .native import Camera, ROOT
    selection = json.loads(sys.stdin.buffer.readline())
    stop = threading.Event()

    def watch_parent():
        os.read(0, 1)
        stop.set()

    threading.Thread(target=watch_parent, daemon=True).start()
    run(ROOT / "macpulse" / selection["model"], stop,
        lambda: Camera(selection["uid"], stop))


if __name__ == "__main__":
    main()
