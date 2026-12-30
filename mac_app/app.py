"""Desktop UI. No camera discovery until refresh and no capture until consent."""
import csv
import json
import math
import sys
import time
import weakref

from PySide6.QtCore import QEvent, QProcess, QTimer, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QLineEdit,
                               QMessageBox, QPushButton, QWidget)

from . import charts, native
from .camera_status import (CAMERA_CHANGED_NOTE, CLOCK_CHANGED_NOTE, CameraStatusController,
                            make_host_environment)
from .isp_guard_bridge import evaluate_isp_guard_event, quiet_effects_hint
from .preflight import PermissionStatus
from .session import TYPED, Session
from .session_quality import SessionQualityTracker


# Only signal-quality dips can retain a display value. Unknown statuses,
# changes in face tracking and replay guards always discard it.
DISPLAY_DIPS = frozenset(("awb_step", "weak_consensus", "weak_peak", "competing_peak",
                          "pos_disagreement", "unstable", "spatial_correlation",
                          "temporal_noise", "edge", "outside_band"))


class Dashboard(QWidget):
    def __init__(self, *, public=False):
        super().__init__()
        self.setWindowTitle("MirrXor")
        self.public = public
        self.setMinimumSize(960, 644)
        self.resize(charts.WIDTH, charts.HEIGHT)
        self.items = []
        self.proc = self.receiver = self.profile = None
        self.active = False
        self.reading_id = 0
        self.started = 0.0
        self.offset = 0.0
        self.last_frame = None
        self._last_display = None
        self.isp_guard = None
        self.face_lock = None
        self._face_lock_epoch = None
        self._session_device_uid = None
        self._active_device_uid = None
        self._last_selected_device_uid = None
        self._profile_device_uid = None
        self._clock_discontinuity = False
        self._populating_devices = False
        self._closed = False
        self.link_dialog = self.lan_choice_dialog = None
        self.lan_inventory_provider = None
        self.receiver_factory = None
        self.watch_stamp = None
        self.watch_state = "Offline"
        self.camera_status = CameraStatusController(
            env=make_host_environment(frozen=getattr(sys, "frozen", False))
        )
        self.quality = SessionQualityTracker()  # Only watches. Nothing below reads it except the chart.
        self.setStyleSheet("""
            QWidget {color:#edf3ff; font: 14px 'Helvetica Neue';}
            QPushButton, QComboBox, QLineEdit {background:#233145; border:1px solid #35445a;
                border-radius:8px; padding:4px 8px;}
            QComboBox QAbstractItemView, QMessageBox, QDialog {background:#151e2a;}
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
        if public:
            self.model.addItem("POS", "pos")
            self.model.setToolTip("Experimental local POS spectrum · no trained pulse model")
        else:
            self.model.addItem("MLX", "model.safetensors")
            self.model.addItem("GGUF", "model.gguf")
        self.entry = self.place(QLineEdit(self), 699, 245, 112)
        self.entry.setMaxLength(6)
        self.entry.setPlaceholderText("BPM now")
        self.entry.textEdited.connect(self.edit)
        self.entry.returnPressed.connect(self.submit)
        self.add = self.button("Pair", self.submit, 819, 245, 73)
        self.relay = self.button("Link iPhone", self.link, 900, 245, 136)
        self.trace_dialog = None
        self.trace = self.button("Trace…", self.comparison, 506, 648, 98)
        self.load = self.button("Import CSV", self.import_csv, 610, 648, 111)
        self.save = self.button("Pairs UTC", self.export_csv, 727, 648, 102)
        self.save.setToolTip("Private CSV includes absolute dates. Use Trace for research.")
        self.train = self.button("Personalize", self.personalize, 835, 648, 122)
        if public:
            from .settings_ui import Updates, consent
            self.train.hide()
            self.updates = Updates(self)
            self.update_button = self.button("Updates…", self.updates.show, 835, 648, 122)
            self.button("Settings && Consent", lambda: consent(self), 155, 19, 190)
        self.button("Reset", self.reset, 963, 648, 93)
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
                self.note = CAMERA_CHANGED_NOTE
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
        if not self._closed:  # Closing twice must not disconnect twice.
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
        if live or getattr(self, "synthetic", False):
            self.action.setEnabled(True)
        else:
            self.action.setEnabled(self.camera_status.can_start())
        self.model.setEnabled(not live and not self.session.windows)
        collecting = bool(self.session.camera_category)
        preview = collecting and bool(self.session.windows)
        self.trace.setText("Preview…" if preview else "Trace on" if collecting else "Trace…")
        self.trace.setEnabled(not live and (preview or (not collecting and not self.session.windows)))
        self.save.setEnabled(not live and bool(self.session.pairs))
        if self.public:
            self.train.setEnabled(False)
            self.train.setText("Paused")
            self.train.setToolTip("Personalize is paused")
        else:
            self.train.setText("Profile on" if self.profile else "Personalize")
        self.update()

    def find(self):
        if self.proc or self._closed:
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
        if self._closed:
            return  # Without a window or its timer, nothing would show or stop the camera.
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
                self.note = CAMERA_CHANGED_NOTE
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
            start_note = "Type current Watch BPM. Timed from your first key, so pairs stay provisional."
        offset = time.time() - time.monotonic()
        if self._clock_discontinuity or (self.session_offset is not None and
                                        abs(offset - self.session_offset) > 1):
            start_note = "Clock changed. Starting a new session with Trace off."
            self._pause_profile()
            self._clock_discontinuity = False
            if self.trace_dialog:
                self.trace_dialog.reject()
            self.session = Session()
            self._session_device_uid = None
            self.elapsed = 0
            self.quality.reset()
        self._active_device_uid = selected_uid
        self.offset = self.session_offset = offset
        self.started = time.monotonic()
        if self.session.camera_category and self.session.capture_start is None:
            self.session.capture_start = self.started + offset
        self.quality.record_start(self.started, permission_pending=self.camera_status.permission_pending)
        self.last_frame = None
        self._last_display = None
        self.isp_guard = None
        self.face_lock = None
        self._face_lock_epoch = None
        self.reading_id = 0
        self.result = {}
        self.image = self.header = self.personal = None
        self.note = start_note
        proc = self.proc = QProcess(self)
        # The dashboard owns this process. If the callbacks kept the dashboard alive in return,
        # deleting the process could delete the dashboard, and with it the process again.
        me = weakref.proxy(self)
        proc.readyReadStandardOutput.connect(lambda: me.receive(proc))
        proc.finished.connect(lambda: me.failed(proc))
        proc.errorOccurred.connect(lambda: me.failed(proc))
        args = [] if getattr(sys, "frozen", False) else ["-m", "mac_app.public_main" if self.public else "mac_app"]
        proc.start(sys.executable, args + ["--fixture" if getattr(self, "synthetic", False) else "--capture"])
        proc.write(json.dumps(dict(model=self.model.currentData(),
                                   uid=selected_uid, include_signal=self.session.include_signal)).encode() + b"\n")
        self.controls()

    def failed(self, proc):
        if proc is self.proc:
            self.stop("Capture failed. Check camera access and refresh." if self.public else
                      "Capture failed. Check camera access and local models, then refresh.")

    def stop(self, reason="Paused. Import Watch CSV, export pairs, or resume with a fresh window."):
        self.unlink()
        self.watch_stamp = None
        self.watch_state = "Offline"
        self.camera_status.on_stop()
        stopped = time.monotonic()
        self.quality.record_stop(stopped, reason)
        if self.proc and self.session.camera_category:
            if self.session.capture_start is None:
                self.session.capture_start = self.started + self.offset
            self.session.capture_end = stopped + self.offset
            self.session.capture_summary = self.quality.summary()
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
        self._last_display = None
        self.isp_guard = None
        self.face_lock = None
        self._face_lock_epoch = None
        self.result = {}
        self.image = self.header = self.personal = None
        self.pending = []
        self.edit_time = None
        self.entry.clear()
        self.note = reason
        self.controls()

    def arm_trace(self, category, signal):
        self.session = Session(category, signal)
        self.session_offset = time.time() - time.monotonic()
        self._clock_discontinuity = False
        self.quality.reset()
        self.elapsed = 0

    def comparison(self):
        from .comparison_ui import comparison
        comparison(self)

    def reset(self):
        if self.trace_dialog:
            self.trace_dialog.reject()
        self.session = Session()
        self._session_device_uid = None
        self._last_selected_device_uid = None
        self._clock_discontinuity = False
        self.session_offset = None
        self.elapsed = 0
        self.camera_status.on_reset()
        snap = self.camera_status.snapshot()
        reason = (snap.note if not snap.can_start
                  else "Refresh to list cameras. Start only when alone and with consent.")
        self.stop(reason)
        self.elapsed = 0
        self.quality.reset()

    def quality_summary(self):
        return self.quality.summary(at_t=time.monotonic() if self.proc else None)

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
                    self.quality.record_permission_pending(time.monotonic())
                    self.result = {}
                    self.image = self.personal = None
                    self.note = snap.note
                    self.update()
                continue
            if "isp_guard" in meta and "w" not in meta:
                self.header = None
                self._update_isp_guard(meta["isp_guard"])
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
        if self._closed or not self.proc:
            return
        t, w, h = meta["time"], meta["w"], meta["h"]
        if "multiple_faces" in meta["result"]["status"]:
            if isinstance(meta.get("face_lock"), dict) and meta["face_lock"].get("epoch_reset"):
                self._apply_face_lock(meta["face_lock"], t)
            self.stop("Multiple faces detected. Paused for privacy. Restart only when alone.")
            return
        clock = time.monotonic()
        if abs(time.time() - clock - self.offset) > 1:
            self._clock_discontinuity = True
            self._pause_profile()
            self.stop(CLOCK_CHANGED_NOTE)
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
        if "isp_guard" in meta:
            self._update_isp_guard(meta["isp_guard"])
        if "face_lock" in meta:
            self._apply_face_lock(meta["face_lock"], t)
        self.last_frame = t
        self.quality.record_decoder_result(t, meta["result"])
        self.image = QImage(pixels, w, h, 3*w, QImage.Format_BGR888).copy()
        r = self.result = meta["result"]
        if r["status"] != "accepted" and r["status"] not in DISPLAY_DIPS:
            self._last_display = None
        if r["status"] == "gap":
            self.stop("Frame gap. Restart for a fresh 20-second window.")
            return
        if r["status"] in ("stale", "frozen", "repeated_frame"):
            self.result = dict(status=r["status"])
            self.image = self.personal = None
            self.update()
            return
        if r["reading_id"] > self.reading_id and r["window_end"] is not None:
            self.reading_id = r["reading_id"]
            # After a clock change the session can skip a window. Storing the last one again could
            # save a window from before consent.
            row = self.session.append(
                r,
                self.offset,
                identity_epoch=self._face_lock_epoch,
                active_distorting_effects=(
                    self.isp_guard.active_distorting_effects
                    if self.isp_guard is not None and self.isp_guard.valid
                    else ()
                ),
            )
            if row is not None:
                if self.public and row.camera is not None and not row.is_early_or_masked:
                    self._last_display = (row.camera, t)
                if self._session_device_uid is None and self._active_device_uid is not None:
                    self._session_device_uid = self._active_device_uid
                if self.profile:
                    if row.is_early_or_masked:
                        # Early (10-19 s) and disturbance-masked estimates are strictly excluded
                        # from calibration and Personalize buffers.
                        self.personal = None
                    elif (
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

    def _update_isp_guard(self, payload):
        if payload is None:
            return
        state = evaluate_isp_guard_event(payload)
        self.isp_guard = state if state.valid else None

    def _apply_face_lock(self, payload, t):
        if not isinstance(payload, dict):
            return
        self.face_lock = payload
        raw_epoch = payload.get("identity_epoch")
        epoch = (
            int(raw_epoch)
            if isinstance(raw_epoch, int) and not isinstance(raw_epoch, bool)
            else None
        )
        prev_epoch = self._face_lock_epoch
        epoch_bumped = bool(payload.get("epoch_reset")) or (
            epoch is not None
            and prev_epoch is not None
            and epoch > prev_epoch
        )
        if epoch is not None:
            self._face_lock_epoch = epoch
        if epoch_bumped:
            self._last_display = None
            self.personal = None
            self.quality.record_identity_epoch_reset(t if math.isfinite(t) else None)
            if prev_epoch is not None and prev_epoch > 0 and self.profile is not None:
                self._pause_profile(
                    "Face lock changed. Personalization paused to avoid mixing people."
                )

    def isp_hint(self):
        """Quiet, non-nagging hint only when Portrait Effect or Studio Light is active."""
        if not self.proc:
            return None
        return quiet_effects_hint(self.isp_guard)

    def previous_estimate(self):
        """Paint only. Never substitute a prior BPM into the decoder result."""
        if (not self.proc or self._last_display is None or self.last_frame is None
                or self.result.get("status") not in DISPLAY_DIPS):
            return None
        bpm, stamp = self._last_display
        now = time.monotonic()
        age = now - stamp
        if 0 <= now - self.last_frame <= .55 and 0 <= age < 20:
            return bpm, int(age)
        return None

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
            span = (charts.local(self.result["window_start"] + self.offset)
                    + " – " + charts.local(self.result["window_end"] + self.offset))
            raw_ws = self.result.get("window_seconds")
            short_win = (
                isinstance(raw_ws, (int, float))
                and not isinstance(raw_ws, bool)
                and 0 < raw_ws < 20
            )
            if bool(self.result.get("early")) or short_win:
                ws = int(raw_ws) if short_win else max(1, round(self.result["window_end"] - self.result["window_start"]))
                window_text = f"Early {ws} s window  {span}"
            elif bool(self.result.get("masked")) or bool(self.result.get("provisional")):
                ws = int(raw_ws) if isinstance(raw_ws, (int, float)) and not isinstance(raw_ws, bool) and raw_ws > 0 else 20
                window_text = f"Bridged {ws} s window  {span}"
            else:
                window_text = "Window  " + span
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
            self.pending.append((self.edit_time, bpm, TYPED, None))
            self.note = "Waiting for the matching window…"
        self.entry.clear()
        self.edit_time = None
        self.update()

    def tick(self):
        if self._closed or not self.proc:
            return
        clock = time.monotonic()
        now = clock + self.offset
        if abs(time.time() - now) > 1:
            self._clock_discontinuity = True
            self._pause_profile()
            self.stop(CLOCK_CHANGED_NOTE)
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
                self.pending.append((t, bpm, "Relay", now))
            if self.receiver.status == "disconnected":
                self.unlink()
        pending, self.pending = self.pending, []
        for t, bpm, source, *receipt in sorted(pending):
            received = receipt[0] if receipt else None
            status = self.session.pair(t, bpm, source, received=received)
            if status == "Pending":
                if now-t < 1.6:
                    self.pending.append((t, bpm, source, received))
                    continue
                status = "No matching camera window"
            if source == "Relay" and now-t > 15:
                status = "Historical pair" if status == "Paired" else "Delayed sample skipped · " + status
            if status in ("Paired", "Historical pair"):
                # Never handed to the profile. A timestamp cannot prove its window, however fresh.
                status += "   ·   Provisional"
            self.note = f"{source}   ·   {charts.local(t)}   ·   {status}"
        self.update()

    def import_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Local Watch samples", "", "CSV (*.csv)")
        if not path:
            return
        try:
            earlier = len(self.session.disputed)
            n, skipped = self.session.load(path, received=time.time())
            clashes = len(self.session.disputed) - earlier
            self.note = (f"Watch import   ·   {n} matched   ·   {skipped} skipped   ·   Provisional"
                         + (f"   ·   {clashes} with conflicting BPM" if clashes else ""))
        except (OSError, csv.Error, ValueError, OverflowError):
            self.note = "Invalid file. Use timestamp_utc,bpm with ISO 8601 UTC times."
        self.controls()

    def export_csv(self):
        session = self.session
        path, _ = QFileDialog.getSaveFileName(self, "Private pairs with absolute dates — local use only",
                                              "MirrXor-pairs.csv", "CSV (*.csv)")
        if path and self.session is session:
            try:
                self.session.export(path)
                self.note = "Paired measurements saved."
            except OSError:
                self.note = "Save failed. No new file saved. Check disk space and filename."
            self.update()

    def watch_status(self):
        if self.watch_stamp is None:
            return self.watch_state + (" · Waiting for measurement" if self.receiver else " · No measurement")
        age = max(0, time.time() - self.watch_stamp)
        freshness = "Stale" if age > 15 else "Latest sample"
        return f"{self.watch_state}   ·   {freshness}   ·   {age:.0f} s ago"

    def unlink(self):
        if self.lan_choice_dialog:
            self.lan_choice_dialog.reject()
        if self.link_dialog:
            self.link_dialog.setInformativeText("")
            self.link_dialog.reject()
        if self.receiver:
            self.receiver.close()
            self.receiver = None
            self.watch_state = "Disconnected"
        self.relay.setText("Link iPhone")

    def _lan_inventory(self):
        from .lan import LanInventory, discover_lan_inventory, evaluate_inventory
        if self.lan_inventory_provider is not None:
            provided = self.lan_inventory_provider()
            if isinstance(provided, LanInventory):
                return provided
            return evaluate_inventory(provided)
        return discover_lan_inventory()

    def link(self):
        if self.receiver:
            self.unlink()
            return
        if self._closed or not self.proc:
            return
        from . import lan_ui
        from .lan import NO_PRIVATE_LAN_MESSAGE, resolve_selection, sanitize_diagnostic
        inventory = self._lan_inventory()
        if not inventory.candidates:
            self.note = NO_PRIVATE_LAN_MESSAGE
            self.update()
            return
        chosen = lan_ui.choose_lan(self, inventory)
        if chosen is None or self._closed or not self.proc:
            if not self._closed and self.proc:
                self.note = "Private network link cancelled. No listener opened."
                self.update()
            return
        decision = resolve_selection(inventory, selected=chosen.key)
        if not decision.allowed or decision.candidate is None:
            self.note = sanitize_diagnostic(decision.message)
            self.update()
            return
        candidate = decision.candidate
        from .watch_relay import Receiver
        self.watch_stamp = None
        if self.receiver_factory is not None:
            self.receiver = self.receiver_factory(candidate, inventory)
        else:
            self.receiver = Receiver(
                host=candidate.address,
                interface=candidate.interface,
                inventory=inventory,
            )
        try:
            url = self.receiver.start()
        except Exception:
            self.unlink()
            self.note = f"Could not open listener on {candidate.label}. Use manual entry or CSV."
            self.update()
            return
        self.watch_state = self.receiver.status.capitalize()
        self.relay.setText("End link")
        self.note = f"Private listener waiting on {candidate.label}. Copy the link within two minutes."
        self.update()
        dialog = self.link_dialog = QMessageBox(self)
        dialog.setWindowTitle("Watch Reference")
        dialog.setText(
            f"Listening on {candidate.label}.\n"
            "Select and copy the private link below. Paste in Watch Reference within two minutes."
        )
        dialog.setInformativeText(url)
        dialog.setTextInteractionFlags(Qt.TextSelectableByMouse)
        try:
            dialog.exec()
        finally:
            dialog.setInformativeText("")
            dialog.deleteLater()
            if self.link_dialog is dialog:
                self.link_dialog = None

    def personalize(self):
        if self.public:
            return
        from .profile_ui import settings
        settings(self)
        if self.profile is None:
            self._profile_device_uid = None
        self.controls()


def main(*, public=False):
    app = QApplication(sys.argv)
    app.setApplicationName("MirrXor")
    win = Dashboard(public=public)
    app.aboutToQuit.connect(win.reset)
    win.show()
    if public:
        win.updates.startup()
    return app.exec()
