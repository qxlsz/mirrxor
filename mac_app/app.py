"""Desktop UI. No camera discovery until refresh and no capture until consent."""
from collections import deque
import csv
import json
import math
import sys
import time

from PySide6.QtCore import QEvent, QProcess, QTimer, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QLineEdit,
                               QMessageBox, QPushButton, QWidget)

from . import charts, native
from .camera_status import CameraStatusController, make_host_environment
from .preflight import PermissionStatus
from .session import Session


class Dashboard(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MirrXor Pulse  ·  Research only")
        self.setMinimumSize(960, 644)
        self.resize(charts.WIDTH, charts.HEIGHT)
        self.items = []
        self.proc = self.receiver = self.profile = None
        self.active = False
        self.labels = deque()
        self.summary = ""
        self.reading_id = 0
        self.started = 0.0
        self.offset = 0.0
        self.last_frame = None
        self._label_generation = 0
        self._session_device_uid = None
        self._active_device_uid = None
        self._last_selected_device_uid = None
        self._profile_device_uid = None
        self._clock_discontinuity = False
        self._populating_devices = False
        self._closed = False
        self.link_dialog = None
        self.watch_stamp = None
        self.watch_state = "Offline"
        self.camera_status = CameraStatusController(
            env=make_host_environment(frozen=getattr(sys, "frozen", False))
        )
        self.setStyleSheet("""
            QWidget {color:#edf3ff; font: 14px 'Helvetica Neue';}
            QPushButton, QComboBox, QLineEdit {background:#233145; border:1px solid #35445a;
                border-radius:8px; padding:4px 8px;}
            QComboBox QAbstractItemView, QMessageBox {background:#151e2a;}
            QPushButton:hover {background:#344765;}
            QPushButton:disabled, QLineEdit:disabled, QComboBox:disabled {color:#788aa1;}
            QPushButton#go {color:#06281e; font-weight:bold; background:#58e4bd;}
            QPushButton#stop {color:#321614; font-weight:bold; background:#ffb898;}
        """)
        self.devices = self.place(QComboBox(self), 666, 19, 147)
        self.devices.addItem("Select camera")
        self.devices.currentIndexChanged.connect(self._device_selected)
        self.refresh = self.button("Refresh", self.find, 820, 19, 79)
        self.action = self.button("", self.toggle, 906, 19, 150)
        self.model = self.place(QComboBox(self), 740, 86, 102, 29)
        self.model.addItem("MLX", "model.safetensors")
        self.model.addItem("GGUF", "model.gguf")
        self.entry = self.place(QLineEdit(self), 699, 245, 112)
        self.entry.setMaxLength(6)
        self.entry.setPlaceholderText("BPM now")
        self.entry.textEdited.connect(self.edit)
        self.entry.returnPressed.connect(self.submit)
        self.add = self.button("Pair", self.submit, 819, 245, 73)
        self.relay = self.button("Link iPhone", self.link, 900, 245, 136)
        self.load = self.button("Import CSV", self.import_csv, 506, 648, 130)
        self.save = self.button("Export pairs", self.export_csv, 646, 648, 133)
        self.train = self.button("Personalize", self.personalize, 789, 648, 149)
        self.button("Reset", self.reset, 949, 648, 107)
        self.reset()
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        QApplication.instance().applicationStateChanged.connect(self.state_changed)

    def place(self, widget, x, y, w, h=36):
        self.items.append((widget, (x, y, w, h)))
        return widget

    def button(self, text, fn, *rect):
        b = self.place(QPushButton(text, self), *rect)
        b.clicked.connect(fn)
        return b

    def resizeEvent(self, event):
        sx, sy = self.width()/charts.WIDTH, self.height()/charts.HEIGHT
        for widget, (x, y, w, h) in self.items:
            widget.setGeometry(round(x*sx), round(y*sy), round(w*sx), round(h*sy))

    def paintEvent(self, event):
        charts.draw(self)

    def _pause_profile(self, note=None):
        if self.profile is not None or self.active or self.personal is not None:
            self.profile = None
            self.active = False
            self.personal = None
            self._profile_device_uid = None
            if note:
                self.note = note

    def _device_selected(self, _index=None):
        if self._populating_devices:
            return
        uid = self.devices.currentData()
        self.camera_status.select_camera(uid)
        if uid is not None:
            self._last_selected_device_uid = uid
            if self._profile_device_uid is not None and uid != self._profile_device_uid:
                self._pause_profile(
                    "Camera changed. Personalization paused to avoid mixing setups."
                )
            if (
                self.session.windows
                and self._session_device_uid is not None
                and uid != self._session_device_uid
            ):
                self.note = "Camera changed. Export pairs or Reset before starting with another camera."
            if not self.proc:
                self.controls()

    def state_changed(self, state):
        if self._closed:
            return
        if state == Qt.ApplicationSuspended:
            self._pause_profile()
            self.reset()
        elif state == Qt.ApplicationHidden:
            self.reset()

    def changeEvent(self, event):
        if event.type() == QEvent.WindowStateChange and self.isMinimized():
            self.reset()
        super().changeEvent(event)

    def hideEvent(self, event):
        self.reset()

    def closeEvent(self, event):
        self._closed = True
        if hasattr(self, "timer") and hasattr(self.timer, "stop"):
            self.timer.stop()
        app = QApplication.instance()
        if app is not None and hasattr(app, "applicationStateChanged"):
            try:
                app.applicationStateChanged.disconnect(self.state_changed)
            except (RuntimeError, TypeError):
                pass
        self._pause_profile()
        self.reset()
        event.accept()

    def controls(self):
        live = self.proc is not None
        self.action.setText("Pause / Stop" if live else "I consent · Start")
        self.action.setObjectName("stop" if live else "go")
        self.action.style().polish(self.action)
        for w in (self.entry, self.add, self.relay):
            w.setEnabled(live)
        for w in (self.devices, self.refresh, self.train, self.load):
            w.setEnabled(not live)
        if self.labels:
            for w in (self.action, self.train, self.load):
                w.setEnabled(False)
        elif live or getattr(self, "synthetic", False):
            self.action.setEnabled(True)
        else:
            self.action.setEnabled(self.camera_status.can_start())
        self.model.setEnabled(not live and not self.session.windows)
        self.save.setEnabled(not live and bool(self.session.pairs))
        self.train.setText("Profile on" if self.profile else "Personalize")
        self.update()

    def find(self):
        if self.proc:
            return
        prev_uid = self.devices.currentData()
        if prev_uid is None and self.camera_status.selected_camera_id:
            prev_uid = self.camera_status.selected_camera_id
        anchor_uid = prev_uid or self._session_device_uid or self._last_selected_device_uid
        self._populating_devices = True
        try:
            self.devices.clear()
            try:
                found = native.discover()
                auth_code = native.auth_status()
            except OSError:
                snap = self.camera_status.apply_bridge_missing()
                self.note = snap.note
                self.controls()
                return
            found_uids = [uid for uid, _ in found]
            previous_missing = anchor_uid is not None and anchor_uid not in found_uids
            if previous_missing and found:
                self.devices.addItem("Select camera", None)
            for uid, name in found:
                self.devices.addItem(name, uid)
            if anchor_uid is not None and anchor_uid in found_uids:
                target_idx = found_uids.index(anchor_uid)
                if hasattr(self.devices, "setCurrentIndex"):
                    self.devices.setCurrentIndex(target_idx)
            elif previous_missing and found:
                if hasattr(self.devices, "setCurrentIndex"):
                    self.devices.setCurrentIndex(0)
        finally:
            self._populating_devices = False
        selected_uid = self.devices.currentData()
        if selected_uid is not None:
            self._last_selected_device_uid = selected_uid
        self.camera_status.select_camera(selected_uid)
        snap = self.camera_status.apply_refresh(found, auth_code=auth_code)
        if previous_missing and found:
            self.camera_status.select_camera(None)
        if not snap.can_start:
            self.result = {}
            self.image = self.personal = None
        if previous_missing and found and snap.can_start:
            self.note = "Previous camera disconnected. Reconnect it or choose another camera."
        else:
            self.note = snap.note
        self.controls()

    def toggle(self):
        if self.proc:
            self.stop()
            return
        if not getattr(self, "synthetic", False):
            if not self.camera_status.can_start():
                self.note = self.camera_status.snapshot().note
                self.controls()
                return
            selected_uid = self.devices.currentData()
            if not selected_uid:
                self.find()
                return
            if (
                self.session.windows
                and self._session_device_uid is not None
                and selected_uid != self._session_device_uid
            ):
                self._pause_profile()
                self.note = "Camera changed. Export pairs or Reset before starting with another camera."
                self.controls()
                return
            if (
                self.profile is not None
                and self._profile_device_uid is not None
                and selected_uid != self._profile_device_uid
            ):
                self._pause_profile()
            allowed, snap = self.camera_status.begin_start(selected_uid)
            if not allowed:
                self.note = snap.note
                self.controls()
                return
            start_note = snap.note
        else:
            selected_uid = self.devices.currentData()
            if not selected_uid:
                self.find()
                return
            start_note = "Type current Watch BPM. Timing is approximate from first keystroke."
        if self._clock_discontinuity:
            self._clock_discontinuity = False
            self.session = Session()
            self._session_device_uid = None
            self.elapsed = 0
        self._active_device_uid = selected_uid
        self.offset = time.time() - time.monotonic()
        self.started = time.monotonic()
        self.last_frame = None
        self.reading_id = 0
        self.result = {}
        self.image = self.header = self.personal = None
        self.note = start_note
        proc = self.proc = QProcess(self)
        proc.readyReadStandardOutput.connect(lambda: self.receive(proc))
        proc.finished.connect(lambda: self.failed(proc))
        proc.errorOccurred.connect(lambda: self.failed(proc))
        args = [] if getattr(sys, "frozen", False) else ["-m", "mac_app"]
        proc.start(sys.executable, args + ["--fixture" if getattr(self, "synthetic", False) else "--capture"])
        proc.write(json.dumps(dict(model=self.model.currentData(),
                                   uid=selected_uid)).encode() + b"\n")
        self.controls()

    def failed(self, proc):
        if proc is self.proc:
            self.stop("Capture failed. Check camera access and local models, then refresh.")

    def stop(self, reason="Paused. Import Watch CSV, export pairs, or resume with a fresh window."):
        self.unlink()
        self.watch_stamp = None
        self.watch_state = "Offline"
        self.camera_status.on_stop()
        proc, self.proc = self.proc, None
        self._active_device_uid = None
        if proc:
            self.elapsed += max(0.0, time.monotonic() - self.started)
            proc.closeWriteChannel()
            if not proc.waitForFinished(350):
                proc.kill()
                proc.waitForFinished(1000)
            proc.deleteLater()
        self.last_frame = None
        self.result = {}
        self.image = self.header = self.personal = None
        self.pending = []
        self.edit_time = None
        self.entry.clear()
        self.note = reason
        self.controls()

    def reset(self):
        self._label_generation += 1
        self.labels.clear()
        self.summary = ""
        self.session = Session()
        self._session_device_uid = None
        self._last_selected_device_uid = None
        self._clock_discontinuity = False
        self.elapsed = 0
        self.camera_status.on_reset()
        snap = self.camera_status.snapshot()
        reason = (snap.note if not snap.can_start
                  else "Refresh to list cameras. Start only when alone and with consent.")
        self.stop(reason)
        self.elapsed = 0

    def receive(self, proc):
        while proc is self.proc:
            if self.header is None:
                if not proc.canReadLine():
                    return
                try:
                    self.header = json.loads(bytes(proc.readLine()))
                except (ValueError, TypeError):
                    self.stop("Capture stream interrupted. Restart for a fresh window.")
                    return
            meta = self.header
            if not isinstance(meta, dict):
                self.header = None
                self.stop("Capture stream interrupted. Restart for a fresh window.")
                return
            if "permission" in meta:
                self.header = None
                if meta["permission"] == "pending":
                    snap = self.camera_status.on_permission_pending()
                    self.result = {}
                    self.image = self.personal = None
                    self.note = snap.note
                    self.update()
                continue
            if "error" in meta:
                self.header = None
                if meta.get("clock_discontinuity"):
                    self._clock_discontinuity = True
                    self._pause_profile()
                    self.stop(meta["error"])
                    return
                if "camera_code" in meta or "permission_status" in meta:
                    snap = self.camera_status.on_open_error(
                        meta.get("camera_code"),
                        permission_status=meta.get("permission_status"),
                    )
                    self.stop(snap.note)
                else:
                    self.stop(meta["error"])
                return
            w, h = meta["w"], meta["h"]
            if proc.bytesAvailable() < 3*w*h:
                return
            pixels = bytes(proc.read(3*w*h))
            self.header = None
            self.accept(meta, pixels)

    def accept(self, meta, pixels):
        if not self.proc:
            return
        t, w, h = meta["time"], meta["w"], meta["h"]
        if "multiple_faces" in meta["result"]["status"]:
            self.stop("Multiple faces detected. Paused for privacy. Restart only when alone.")
            return
        clock = time.monotonic()
        if abs(time.time() - clock - self.offset) > 1:
            self._clock_discontinuity = True
            self._pause_profile()
            self.stop("Clock changed. Check time synchronization and restart.")
            return
        if (
            not math.isfinite(t)
            or t < self.started - 1e-6
            or not 0 <= clock - t <= .55
            or (self.last_frame is not None and (t < self.last_frame or t - self.last_frame > .55))
        ):
            self.stop("Frame gap. Restart for a fresh 20-second window.")
            return
        if self.camera_status.permission_pending:
            snap = self.camera_status.on_first_frame()
            self.note = snap.note
        self.last_frame = t
        self.image = QImage(pixels, w, h, 3*w, QImage.Format_BGR888).copy()
        r = self.result = meta["result"]
        if r["status"] == "gap":
            self.stop("Frame gap. Restart for a fresh 20-second window.")
            return
        if r["status"] in ("frozen", "repeated_frame"):
            self.result = dict(status=r["status"])
            self.image = self.personal = None
            self.update()
            return
        if r["reading_id"] > self.reading_id and r["window_end"] is not None:
            self.reading_id = r["reading_id"]
            row = self.session.append(r, self.offset)
            if row is not None:
                if self._session_device_uid is None and self._active_device_uid is not None:
                    self._session_device_uid = self._active_device_uid
                if self.profile:
                    if (
                        self._profile_device_uid is not None
                        and self._active_device_uid is not None
                        and self._active_device_uid != self._profile_device_uid
                    ):
                        self._pause_profile(
                            "Camera changed. Personalization paused to avoid mixing setups."
                        )
                    else:
                        try:
                            self.personal = self.profile.observe(
                                row.start, row.end, row.camera, row.camera is not None
                            )
                            if self._profile_device_uid is None and self._active_device_uid is not None:
                                self._profile_device_uid = self._active_device_uid
                        except Exception:
                            self._pause_profile("Profile write failed. Personalization disabled.")
        if r["bpm"] is None:
            self.personal = None
        self.update()

    def status_headline(self):
        return self.camera_status.status_headline(live=self.proc is not None, result=self.result)

    def apply_camera_event(self, event, *, synced_status=None):
        res, snap = self.camera_status.apply_event(event, synced_status=synced_status)
        if self.proc and (
            snap.permission_status in (
                PermissionStatus.DENIED,
                PermissionStatus.RESTRICTED,
                PermissionStatus.UNKNOWN,
            )
            or snap.relaunch_required
        ):
            self.stop(snap.note)
        else:
            if not snap.can_start:
                self.result = {}
                self.image = self.personal = None
            self.note = snap.note
            self.controls()
        return res, snap

    def guidance(self):
        window_text = None
        if self.proc and self.result.get("status") == "accepted":
            window_text = ("Window  " + charts.local(self.result["window_start"] + self.offset)
                           + " – " + charts.local(self.result["window_end"] + self.offset))
        return self.camera_status.guidance(
            live=self.proc is not None,
            result=self.result,
            window_text=window_text,
        )

    def edit(self, text):
        if not text:
            self.edit_time = None
        elif self.edit_time is None:
            self.edit_time = time.monotonic() + self.offset

    def submit(self):
        if self.edit_time is None or not self.proc:
            return
        try:
            bpm = float(self.entry.text())
            if not 0 < bpm <= 300:
                raise ValueError
        except ValueError:
            self.note = "Enter a numeric Watch reading between 0 and 300 BPM."
            return
        if time.monotonic() + self.offset - self.edit_time > 8:
            self.note = "Entry expired. Read the Watch again."
        else:
            self.pending.append((self.edit_time, bpm, "Manual ≈"))
            self.note = "Waiting for the matching window…"
        self.entry.clear()
        self.edit_time = None
        self.update()

    def tick(self):
        if not self.proc:
            return
        clock = time.monotonic()
        now = clock + self.offset
        if abs(time.time() - now) > 1:
            self._clock_discontinuity = True
            self._pause_profile()
            self.stop("Clock changed. Check clock synchronization and restart.")
            return
        if self.last_frame is not None and clock - self.last_frame > .55:
            self.stop("Camera stalled. Restart for a fresh 20-second window.")
            return
        if self.last_frame is None and clock - self.started > 45:
            snap = self.camera_status.on_timeout()
            self.stop(snap.note)
            return
        if self.receiver:
            self.watch_state = self.receiver.status.capitalize()
            self.relay.setText("End link")
            for t, bpm in self.receiver.poll():
                if t > now:
                    self.note = "Future Watch sample skipped. Check device clocks."
                    continue
                if self.watch_stamp is None or t > self.watch_stamp:
                    self.watch_stamp = t
                self.pending.append((t, bpm, "Relay"))
            if self.receiver.status == "disconnected":
                self.unlink()
        pending, self.pending = self.pending, []
        for t, bpm, source in sorted(pending):
            status = self.session.pair(t, bpm, source)
            if status == "Pending":
                if now-t < 1.6:
                    self.pending.append((t, bpm, source))
                    continue
                status = "No matching camera window"
            if status in ("Paired", "Camera abstained"):
                self.attach(t, bpm, source)
            if source == "Relay" and now-t > 15:
                status = "Historical pair" if status == "Paired" else "Delayed sample skipped · " + status
            self.note = f"{source}   ·   {charts.local(t)}   ·   {status}"
        self.update()

    def attach(self, t, bpm, source):
        if self.profile:
            try:
                consumed = self.profile.pair(str(t), t, bpm, source.split()[0].lower())
                if self.active and consumed and self.profile.report()["mode"] != "active":
                    self.active = False
                    self.personal = None
                    self.train.setText("Rolled back")
            except Exception:
                self.profile = self.personal = None
                self.labels.clear()
                self.active = False
                self.note = "Profile unavailable. Training disabled."

    def import_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Local Watch samples", "", "CSV (*.csv)")
        if not path:
            return
        try:
            self._label_generation += 1
            gen = self._label_generation
            def queue(t, bpm, source):
                self.labels.append((t, bpm, source))
            n, skipped = self.session.load(path, queue if self.profile else None)
            self.summary = f"Watch import   ·   {n} matched   ·   {skipped} skipped"
            self.consume_labels(gen)
        except (OSError, csv.Error, ValueError, OverflowError):
            self.note = "Invalid file. Use timestamp_utc,bpm with ISO 8601 UTC times."
        self.controls()

    def consume_labels(self, generation=None):
        # Yield to the GUI between short SQLite batches. Reset cancels the queue.
        if generation is not None and generation != self._label_generation:
            return
        if not self.labels:
            if self.summary:
                self.note = self.summary
            return
        for _ in range(16):
            if not self.labels:
                break
            self.attach(*self.labels.popleft())
            if not self.profile:
                self.controls()
                return
        if self.labels:
            gen = self._label_generation if generation is None else generation
            self.note = f"Updating profile   ·   {len(self.labels)} references remaining"
            QTimer.singleShot(10, lambda g=gen: self.consume_labels(g))
        else:
            if self.summary:
                self.note = self.summary
        self.controls()

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save only paired measurements locally",
                                              "pulse-pairs.csv", "CSV (*.csv)")
        if path:
            try:
                self.session.export(path)
                self.note = "Paired measurements saved."
            except OSError:
                self.note = "Choose a new writable filename. Existing files are preserved."
            self.update()

    def watch_status(self):
        if self.watch_stamp is None:
            return self.watch_state + (" · Waiting for measurement" if self.receiver else " · No measurement")
        age = max(0, time.time() - self.watch_stamp)
        freshness = "Stale" if age > 15 else "Latest sample"
        return f"{self.watch_state}   ·   {freshness}   ·   {age:.0f} s ago"

    def unlink(self):
        if self.link_dialog:
            self.link_dialog.reject()
        if self.receiver:
            self.receiver.close()
            self.receiver = None
            self.watch_state = "Disconnected"
        self.relay.setText("Link iPhone")

    def link(self):
        if self.receiver:
            self.unlink()
            return
        if QMessageBox.question(self, "Private network",
                "Open an encrypted local listener for incoming Watch BPM and timestamps? "
                "Use only on a trusted private network. Stop closes the listener.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes or not self.proc:
            return
        from .watch_relay import Receiver
        self.watch_stamp = None
        self.receiver = Receiver()
        try:
            url = self.receiver.start()
        except Exception:
            self.unlink()
            self.note = "No private LAN available. Use manual entry or CSV."
            return
        dialog = self.link_dialog = QMessageBox(self)
        dialog.setWindowTitle("Watch Reference")
        dialog.setText("Select and copy the private link below. Paste in Watch Reference within two minutes.")
        dialog.setInformativeText(url)
        dialog.setTextInteractionFlags(Qt.TextSelectableByMouse)
        dialog.exec()
        dialog.setInformativeText("")
        dialog.deleteLater()
        self.link_dialog = None

    def personalize(self):
        from .profile_ui import settings
        settings(self)
        if self.profile is None:
            self._profile_device_uid = None
        self.controls()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("MirrXor Pulse")
    win = Dashboard()
    app.aboutToQuit.connect(win.reset)
    win.show()
    return app.exec()
