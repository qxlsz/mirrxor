"""Run the actual worker and dashboard against generated patches. Never open a device."""
import json
import os
from pathlib import Path
import sys
import threading
import time

from . import native


def stream():
    import cv2
    from itertools import chain, repeat
    from macpulse.decoder import PulseDecoder
    from macpulse.verify import FixedFace, synthetic_frames
    from . import capture

    class Fixture:
        code = 1

        def __init__(self):
            self.i = 0
            first = iter(synthetic_frames(90))
            def setup():
                for frame in first:
                    yield frame
                yield from repeat(frame, 60)
            self.frames = chain(setup(), synthetic_frames(90), synthetic_frames(90))
            self.start = time.monotonic() - 62

        def read(self):
            if self.i == 1860:
                os.read(0, 1)
                return False, None
            frame = next(self.frames)
            # Abstract test face. Decorations leave every sampled pixel untouched.
            for x in (56, 144):
                cv2.ellipse(frame, (x, 86), (11, 7), 0, 180, 360, (49, 54, 72), 3, cv2.LINE_AA)
            cv2.ellipse(frame, (100, 143), (21, 15), 0, 20, 160, (64, 75, 103), 3, cv2.LINE_AA)
            self.stamp = self.start + self.i / 30
            self.i += 1
            return True, frame

        def release(self):
            pass

    def factory(path):
        decoder = PulseDecoder(path)
        decoder.detector = FixedFace()
        return decoder

    selection = json.loads(sys.stdin.buffer.readline())
    # Accelerate fixture time while keeping real IPC arrival timestamps.
    send = capture.send
    count = last_id = 0

    def selected(meta, pixels=b""):
        nonlocal count, last_id
        count += 1
        if "error" in meta:
            send(meta)
            return
        result = meta["result"]
        if count == 600 and result["bpm"] != 90:
            raise RuntimeError("Missing stationary positive control")
        if 600 < count < 1260 and result["bpm"] is not None:
            raise RuntimeError("Stale reading or premature recovery")
        if count == 660 and (result["status"] != "frozen" or result["trace"] or result["scores"]):
            raise RuntimeError("Freeze did not invalidate buffers")
        if count % 30 == 0 or result["reading_id"] != last_id:
            last_id = result["reading_id"]
            meta["time"] = time.monotonic()
            send(meta, pixels)

    capture.send = selected
    capture.run(native.ROOT / "macpulse" / selection["model"], threading.Event(), Fixture, factory)


def main():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from .app import Dashboard
    from .watch_relay import Receiver
    from calibration.personal import PersonalCalibration
    native.bridge()  # Link the native bridge, without listing or opening devices.
    app = QApplication([])
    ui = Dashboard()
    ui.synthetic = True
    ui.devices.clear()
    ui.devices.addItem("Test patches", "test")
    ui.show()
    app.processEvents()
    for model in range(2):
        ui.reset()
        ui.model.setCurrentIndex(model)
        ui.toggle()
        deadline = time.monotonic() + 20
        while ui.proc and len(ui.session.windows) < 21 and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.005)
        if ui.result.get("bpm") != 90 or len(ui.result.get("rois", [])) != 3:
            error = bytes(ui.proc.readAllStandardError()) if ui.proc else ui.note
            ui.reset()
            raise RuntimeError(f"Fixture failed: {error}")
        for row, bpm in zip(ui.session.windows[::5], (92, 93, 90, 88, 89)):
            ui.session.pair(row.end-.25, bpm, "CSV")
        if len(ui.session.windows) != 21 or len(ui.session.pairs) != 5:
            raise RuntimeError("Missing fixture windows")
        ui.note = "Synthetic Watch sample   ·   Paired within the camera window"
        ui.elapsed = 62 - (time.monotonic() - ui.started)
        ui.update()
        app.processEvents()
        if model == 0:
            ui.grab().save(str(Path.cwd() / "pulse-synthetic.png"))
        if ui.session.windows[1].end - ui.session.windows[0].end < 22:
            raise RuntimeError("Recovery window overlaps the freeze")
        until = time.monotonic() + 3
        while ui.proc and time.monotonic() < until:
            app.processEvents()
            time.sleep(.01)
        if ui.proc or ui.image or ui.result or "stalled" not in ui.note:
            raise RuntimeError("Watchdog failed during callback silence")
        ui.hide()
        if ui.proc or ui.image or ui.session.windows:
            raise RuntimeError("Hide failed")
        ui.show()
        app.processEvents()
    ui.close()
    print("PASS: both model formats, Metal, camera injection, ROI, freeze, recovery, watchdog, pairing, hide")
    return 0
