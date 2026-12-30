"""Cross-feature synthetic interaction tests for Mac v4 integration.

Verifies Trace + Coverage + Multi-LAN selection + Watch pairing + Loop detection +
Clock-discontinuity restart + Close finality + Erase + paused Personalize working
together without interference, stale state, or secret leaks.

Uses synthetic fixtures, mocked sockets/QProcess/camera/clock, and offscreen Qt only.
Never accesses real cameras, private weights, or external networks.
"""
from __future__ import annotations

import gc
import json
import math
import os
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import Mock, patch
import warnings
import weakref

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QMessageBox,
)

from calibration.personal import PersonalCalibration
from . import app as app_mod, charts, lan_ui, native, profile_ui
from .app import Dashboard
from .camera_status import (
    BRIDGE_READ_INTERRUPTED,
    CLOCK_CHANGED_NOTE,
    CameraStatusController,
    make_host_environment,
    read_error_message,
)
from .comparison import CAMERAS, snapshot
from .lan import InterfaceRecord, evaluate_inventory
from .session import Session, TYPED
from .session_quality import QualityCategory, SessionQualityTracker, classify_capture_error
from .test_app import _MockLanSocket, _SyntheticProcess
from .watch_relay import Receiver


REPO_ROOT = Path(__file__).resolve().parents[1]


def _frame_payload(
    t: float,
    status: str,
    *,
    reading_id: int = 0,
    bpm: float | None = None,
    window_end: float | None = None,
    quality: float | None = 0.25,
    include_signal: bool = False,
) -> bytes:
    if status == "accepted" and bpm is None:
        bpm = 74.0
    if window_end is None and reading_id > 0:
        window_end = t
    result = {
        "window_start": (window_end - 20.0) if window_end is not None else None,
        "window_end": window_end,
        "bpm": bpm,
        "reading_id": reading_id,
        "status": status,
        "progress": 1.0 if status != "collecting" else 0.5,
        "trace": [0.2, 0.4, 0.6] if status == "accepted" else [],
        "bpm_axis": [60, 74, 90] if status == "accepted" else [],
        "scores": [0.1, 0.9, 0.2] if status == "accepted" else [],
        "rois": [[0, 0, 1, 1]],
        "quality": quality,
    }
    if include_signal:
        result["green_ac"] = [-0.5, 0.5] * 100
    meta = {"time": t, "w": 2, "h": 2, "result": result}
    return json.dumps(meta).encode() + b"\n" + bytes(2 * 2 * 3)


class MacV4InteractionTests(unittest.TestCase):
    """Cross-feature offscreen tests for the Mac v4 merge candidate."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        _SyntheticProcess.instances.clear()
        self.clock = [1000.0]
        self.wall_offset = [1700000000.0]
        self.provider_calls = 0
        self.sockets: list[_MockLanSocket] = []
        self.discover_mock = Mock(return_value=[("cam-1", "Synthetic USB Cam")])
        self.auth_mock = Mock(return_value=native.AUTH_AUTHORIZED)
        self.multi_lan_inventory = evaluate_inventory(
            [
                InterfaceRecord("en0", ("192.168.1.40/24",), hardware_port="Wi-Fi"),
                InterfaceRecord("en5", ("10.0.20.15/24",), hardware_port="USB 10/100/1000 LAN"),
                InterfaceRecord("utun3", ("10.8.0.2",), is_point_to_point=True),
                InterfaceRecord("en8", ("172.20.10.2/28",), hardware_port="iPhone USB"),
            ]
        )
        self._patches = [
            patch.object(native, "bridge", side_effect=AssertionError("native.bridge forbidden")),
            patch.object(native, "discover", self.discover_mock),
            patch.object(native, "auth_status", self.auth_mock),
            patch.object(native, "Camera", side_effect=AssertionError("native.Camera forbidden")),
            patch.object(app_mod, "QProcess", _SyntheticProcess),
            patch.object(profile_ui, "QProcess", _SyntheticProcess),
            patch("mac_app.lan.subprocess.run", side_effect=AssertionError("live LAN discovery forbidden")),
            patch.object(app_mod.time, "monotonic", side_effect=lambda: self.clock[0]),
            patch.object(app_mod.time, "time", side_effect=lambda: self.wall_offset[0] + self.clock[0]),
            patch.object(charts.time, "monotonic", side_effect=lambda: self.clock[0]),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self) -> None:
        self.app.processEvents()
        for p in reversed(self._patches):
            p.stop()

    def _new_dashboard(self) -> Dashboard:
        ui = Dashboard()
        ui.camera_status = CameraStatusController(env=make_host_environment(frozen=True))
        ui.lan_inventory_provider = self._provide_inventory
        ui.receiver_factory = self._make_receiver
        ui.show()
        self.app.processEvents()
        return ui

    def _provide_inventory(self):
        self.provider_calls += 1
        return self.multi_lan_inventory

    def _make_receiver(self, candidate, inventory):
        def sock_factory():
            sock = _MockLanSocket(port=55100 + len(self.sockets))
            self.sockets.append(sock)
            return sock

        return Receiver(
            host=candidate.address,
            interface=candidate.interface,
            inventory=inventory,
            socket_factory=sock_factory,
        )

    def _arm_trace(self, ui: Dashboard, *, category_index: int = 1, include_signal: bool = True) -> None:
        def accept_trace(dialog):
            dialog.findChild(QComboBox).setCurrentIndex(category_index)
            dialog.findChild(QCheckBox).setChecked(include_signal)
            return int(QDialog.Accepted)

        with patch.object(QDialog, "exec", accept_trace):
            ui.trace.click()

    def _select_lan_and_open(self, ui: Dashboard, interface_name: str) -> str:
        captured = {}

        def drive_dialogs():
            box = QApplication.activeModalWidget()
            if isinstance(box, lan_ui.LanChoiceDialog):
                self.assertTrue(box.cancel_button.isDefault())
                self.assertFalse(box.open_button.isEnabled())
                items = [box.selector.itemText(i) for i in range(box.selector.count())]
                self.assertFalse(any("utun3" in item or "iPhone USB" in item for item in items))
                for idx in range(box.selector.count()):
                    cand = box.selector.itemData(idx)
                    if cand is not None and cand.interface == interface_name:
                        box.selector.setCurrentIndex(idx)
                        break
                self.assertTrue(box.open_button.isEnabled())
                box.open_button.click()
            elif isinstance(box, QMessageBox):
                captured["url"] = box.informativeText()
                box.done(0)

        timer = QTimer(interval=0)
        timer.timeout.connect(drive_dialogs)
        timer.start()
        ui.relay.click()
        timer.stop()
        self.app.processEvents()
        self.assertIn("url", captured)
        return captured["url"]

    def _assert_no_secrets_in_text(self, url: str, texts: list[str]) -> None:
        pin, token = url.split("/")[-2:]
        for text in texts:
            self.assertNotIn("watchref://", text)
            self.assertNotIn(pin, text)
            self.assertNotIn(token, text)

    def test_trace_coverage_loop_and_recovery_end_to_end(self) -> None:
        """H1: Trace + Coverage + Loop detection (stale/frozen/repeated_frame) + charts render."""
        ui = self._new_dashboard()
        self.addCleanup(ui.close)
        ui.find()
        self._arm_trace(ui, category_index=1, include_signal=True)
        self.assertEqual(ui.session.camera_category, CAMERAS[1])
        self.assertTrue(ui.session.include_signal)

        ui.toggle()
        worker = ui.proc
        self.assertIsNotNone(worker)
        start_cfg = json.loads(b"".join(worker.written).decode())
        self.assertTrue(start_cfg["include_signal"])

        # Collecting -> accepted -> stale (loop) -> frozen -> repeated_frame -> collecting -> accepted
        stream = [
            (1000.0, "collecting", 0, None, False),
            (1000.5, "accepted", 1, 72.0, True),
            (1001.0, "accepted", 1, 72.0, True),
            (1001.5, "stale", 1, None, False),
            (1002.0, "stale", 1, None, False),
            (1002.5, "frozen", 1, None, False),
            (1003.0, "repeated_frame", 1, None, False),
            (1003.5, "collecting", 1, None, False),
            (1004.0, "accepted", 2, 76.0, True),
            (1004.5, "accepted", 2, 76.0, True),
        ]
        for t, status, rid, bpm, sig in stream:
            self.clock[0] = t
            worker.feed(_frame_payload(t, status, reading_id=rid, bpm=bpm, include_signal=sig))

        # Render live with coverage + trace privacy notice.
        with patch.object(charts, "label", wraps=charts.label) as label_spy:
            pixmap = ui.grab()
            self.assertFalse(pixmap.isNull())
        drawn = " | ".join(str(call.args[3]) for call in label_spy.call_args_list)
        self.assertIn("Capture coverage (not accuracy)", drawn)
        self.assertIn("Trace in memory · Reset clears", drawn)
        self.assertIn("No video saved", drawn)

        self.clock[0] = 1005.0
        ui.stop()

        q = ui.quality_summary()
        self.assertAlmostEqual(q.active_seconds, 5.0, places=6)
        self.assertAlmostEqual(q.warmup_seconds, 1.0, places=6)
        self.assertAlmostEqual(q.fresh_reading_seconds, 2.0, places=6)
        self.assertAlmostEqual(q.camera_loss_seconds + q.lost_frame_seconds, 2.0, places=6)
        self.assertEqual(q.quality_abstention_cause_counts.get("unknown_abstention", 0), 0)
        self.assertEqual(q.unavailable_cause_counts.get("unknown_unavailable", 0), 0)
        _, causes = charts.capture_time(q)
        self.assertTrue(any("looped frames" in c for c in causes), causes)

        # Looped/frozen/repeated frames must never enter Session.windows or Trace JSON.
        self.assertEqual(len(ui.session.windows), 2)
        self.assertEqual([w.camera for w in ui.session.windows], [72.0, 76.0])
        for research in (False, True):
            raw = snapshot(ui.session, research=research)
            parsed = json.loads(raw)
            self.assertEqual(parsed["camera_category"], CAMERAS[1])
            self.assertEqual(parsed["purpose"], "research handback" if research else "local only")
            self.assertEqual(len(parsed["windows"]), 2)
            self.assertEqual(len(parsed["windows"][0]["green_ac_10hz"]), 200)
            self.assertEqual([w["camera_bpm"] for w in parsed["windows"]], [72.0, 76.0])
            self.assertNotIn("cam-1", raw)
            self.assertNotIn("170000", raw)

    def test_multi_lan_switch_watch_relay_trace_and_coverage_isolation(self) -> None:
        """H2: Multi-LAN choice + interface switch + Watch relay receipt ages + Coverage isolation."""
        ui = self._new_dashboard()
        self.addCleanup(ui.close)
        ui.find()
        self._arm_trace(ui, category_index=0, include_signal=True)
        ui.toggle()
        worker = ui.proc
        self.assertEqual(self.provider_calls, 0)

        # Feed accepted window 1.
        self.clock[0] = 1000.0
        worker.feed(_frame_payload(1000.0, "accepted", reading_id=1, bpm=72.0, window_end=1000.0, include_signal=True))

        # 1. Link on Wi-Fi en0 and deliver Watch sample 1.
        url_wifi = self._select_lan_and_open(ui, "en0")
        self.assertTrue(url_wifi.startswith("watchref://192.168.1.40:"))
        self.assertEqual(self.sockets[-1].bound, ("192.168.1.40", 55100)[:1] + (0,))
        self.assertEqual(ui.receiver.interface, "en0")

        now_wall = self.wall_offset[0] + self.clock[0]
        ui.receiver._queue.append((now_wall - 0.5, 70.0))
        self.clock[0] = 1000.25
        ui.tick()
        self.assertEqual(len(ui.session.pairs), 1)
        cov_before_switch = ui.quality_summary()

        # 2. End link -> cancel re-link -> re-link on USB Ethernet en5.
        ui.relay.click()
        self.assertIsNone(ui.receiver)
        self.assertTrue(self.sockets[-1].closed)
        self.assertEqual(len(ui.session.windows), 1)
        self.assertEqual(ui.session.camera_category, CAMERAS[0])
        self.assertTrue(ui.session.include_signal)
        self.assertEqual(ui.quality_summary(), cov_before_switch)

        # Cancel multi-LAN dialog mid-switch -> no socket created, state intact.
        sock_count = len(self.sockets)

        def cancel_lan():
            dlg = ui.lan_choice_dialog
            if dlg is not None and dlg.isVisible():
                dlg.cancel_button.click()

        timer = QTimer(interval=0)
        timer.timeout.connect(cancel_lan)
        timer.start()
        ui.relay.click()
        timer.stop()
        self.assertEqual(len(self.sockets), sock_count)
        self.assertIsNone(ui.receiver)

        # Now switch to USB Ethernet en5.
        url_usb = self._select_lan_and_open(ui, "en5")
        self.assertTrue(url_usb.startswith("watchref://10.0.20.15:"))
        self.assertEqual(self.sockets[-1].bound, ("10.0.20.15", 0))
        self.assertEqual(ui.receiver.interface, "en5")

        # Feed accepted window 2 (within 0.55 s frame-gap bound) and relay Watch sample 2 over en5.
        self.clock[0] = 1000.45
        worker.feed(_frame_payload(1000.45, "accepted", reading_id=2, bpm=75.0, window_end=1000.45, include_signal=True))
        now_wall2 = self.wall_offset[0] + self.clock[0]
        ui.receiver._queue.append((now_wall2 - 0.3, 74.0))
        self.clock[0] = 1000.70
        ui.tick()
        diag_text = repr(ui.receiver) + " " + json.dumps(ui.receiver.diagnostics())

        ui.stop()
        self.assertTrue(self.sockets[-1].closed)

        trace_json = snapshot(ui.session)
        data = json.loads(trace_json)
        self.assertEqual(len(data["windows"]), 2)
        self.assertTrue(all(w["watch"]["source"] == "relay" for w in data["windows"]))
        self.assertTrue(all(w["watch"]["provisional"] is True for w in data["windows"]))
        self.assertAlmostEqual(data["windows"][0]["watch"]["age_at_receipt_s"], 0.75, places=3)
        self.assertAlmostEqual(data["windows"][1]["watch"]["age_at_receipt_s"], 0.55, places=3)

        # Coverage must match elapsed active time (0.7 s), unaffected by LAN switching.
        q = ui.quality_summary()
        self.assertAlmostEqual(q.active_seconds, 0.70, places=6)
        self.assertAlmostEqual(q.fresh_reading_seconds, 0.70, places=6)

        # Pairing secrets never leak into notes, diagnostics, quality summary, or Trace JSON.
        surface = [ui.note, ui.watch_status(), diag_text, json.dumps(q.to_dict()), trace_json]
        self._assert_no_secrets_in_text(url_wifi, surface)
        self._assert_no_secrets_in_text(url_usb, surface)

    def test_clock_discontinuity_restart_clears_trace_and_coverage(self) -> None:
        """H3: Sleep/clock jump stops cleanly; next Start resets Session, Trace opt-in, and Coverage."""
        ui = self._new_dashboard()
        self.addCleanup(ui.close)
        ui.find()
        self._arm_trace(ui, category_index=2, include_signal=True)
        ui.toggle()
        worker1 = ui.proc
        self.clock[0] = 1000.0
        worker1.feed(_frame_payload(1000.0, "accepted", reading_id=1, bpm=71.0, window_end=1000.0, include_signal=True))
        self.clock[0] = 1000.4
        worker1.feed(_frame_payload(1000.4, "accepted", reading_id=1, bpm=71.0, window_end=1000.0, include_signal=True))

        # Simulate macOS sleep / 1-hour wall-clock jump.
        self.wall_offset[0] += 3600.0
        self.clock[0] = 1000.5
        ui.tick()
        self.assertIsNone(ui.proc)
        self.assertEqual(ui.note, CLOCK_CHANGED_NOTE)
        self.assertTrue(ui._clock_discontinuity)
        q_before = ui.quality_summary()
        self.assertGreater(q_before.fresh_reading_seconds, 0.0)
        self.assertEqual(q_before.camera_loss_cause_counts.get("clock_changed"), 1)
        # Pre-sleep Trace/windows remain available for export before Start.
        self.assertEqual(len(ui.session.windows), 1)
        self.assertTrue(ui.session.include_signal)

        # Pressing Start after sleep/clock jump resets Session, Trace opt-in, elapsed, and Coverage.
        self.clock[0] = 1010.0
        ui.toggle()
        worker2 = ui.proc
        self.assertIsNotNone(worker2)
        self.assertFalse(ui._clock_discontinuity)
        self.assertEqual(ui.session.windows, [])
        self.assertEqual(ui.session.pairs, [])
        self.assertEqual(ui.session.stats(), (0, None, None))
        self.assertIsNone(ui.session.latest_pair())
        self.assertEqual(ui.session.typed_count(), 0)
        self.assertEqual(ui.session._watch.sum_delta._partials, [])
        self.assertEqual(ui.session._typed.sum_delta._partials, [])
        self.assertIsNone(ui.session.camera_category)
        self.assertFalse(ui.session.include_signal)
        self.assertEqual(ui.elapsed, 0)
        self.assertFalse(json.loads(b"".join(worker2.written).decode())["include_signal"])
        q_after = ui.quality_summary()
        self.assertAlmostEqual(q_after.fresh_reading_seconds, 0.0, places=9)
        self.assertAlmostEqual(q_after.camera_loss_seconds, 0.0, places=9)
        self.assertAlmostEqual(q_after.active_seconds, 0.0, places=9)

        # Camera interruption & stream interruption stop reasons classify as CAMERA_LOSS.
        self.assertEqual(
            classify_capture_error(read_error_message(BRIDGE_READ_INTERRUPTED)),
            (QualityCategory.CAMERA_LOSS, "camera_interrupted"),
        )
        self.assertEqual(
            classify_capture_error("Capture stream interrupted. Restart for a fresh window."),
            (QualityCategory.CAMERA_LOSS, "capture_stream_interrupted"),
        )

    def test_erase_profile_and_paused_personalize_clear_trace_coverage_and_lan(self) -> None:
        """H4: Personalize stays paused; Erase deletes profile and resets Trace, Coverage, and LAN."""
        self.assertTrue(profile_ui.PAUSED)
        with tempfile.TemporaryDirectory() as home_tmp:
            home = Path(home_tmp)
            profile_dir = home / "Library/Application Support/MirrXor Pulse"
            old_profile = PersonalCalibration(profile_dir, "local-owner", opted_in=True)
            old_profile.observe(0.0, 20.0, 72.0, True)
            self.assertTrue(list(profile_dir.iterdir()))

            with patch.object(Path, "home", return_value=home):
                ui = self._new_dashboard()
                self.addCleanup(ui.close)
                ui.find()
                self._arm_trace(ui, category_index=0, include_signal=True)
                ui.toggle()
                worker = ui.proc

                self.clock[0] = 1000.0
                worker.feed(_frame_payload(1000.0, "accepted", reading_id=1, bpm=73.0, window_end=1000.0, include_signal=True))
                url = self._select_lan_and_open(ui, "en5")
                now_wall = self.wall_offset[0] + self.clock[0]
                ui.receiver._queue.append((now_wall - 0.2, 72.0))
                self.clock[0] = 1000.3
                ui.tick()
                self.assertEqual(len(ui.session.pairs), 1)
                self.assertGreater(ui.quality_summary().fresh_reading_seconds, 0.0)
                self.assertIsNotNone(ui.receiver)

                # Direct erase while live with Trace + Coverage + active multi-LAN relay.
                profile_ui.erase_profile(ui, old_profile)

                self.assertIsNone(ui.proc)
                self.assertIsNone(ui.profile)
                self.assertFalse(ui.active)
                self.assertIsNone(ui.receiver)
                self.assertTrue(self.sockets[-1].closed)
                self.assertEqual(ui.session.windows, [])
                self.assertEqual(ui.session.pairs, [])
                self.assertEqual(ui.session.stats(), (0, None, None))
                self.assertIsNone(ui.session.latest_pair())
                self.assertEqual(ui.session.typed_count(), 0)
                self.assertEqual(ui.session._watch.sum_delta._partials, [])
                self.assertEqual(ui.session._typed.sum_delta._partials, [])
                self.assertIsNone(ui.session.camera_category)
                self.assertFalse(ui.session.include_signal)
                self.assertEqual(ui.quality_summary(), SessionQualityTracker().summary())
                self.assertEqual(ui.trace.text(), "Trace…")
                self.assertFalse(ui.save.isEnabled())
                self.assertEqual(list(profile_dir.iterdir()), [])
                self._assert_no_secrets_in_text(url, [ui.note, ui.watch_status()])

                # Re-opening Personalize still cannot opt in while PAUSED.
                def click_opt_in(box):
                    for btn in box.buttons():
                        if btn.text() == "Opt in and save":
                            self.assertFalse(btn.isEnabled())
                            box._clicked = btn
                    return 0

                with patch.object(QMessageBox, "exec", click_opt_in), \
                     patch.object(QMessageBox, "clickedButton", lambda b: getattr(b, "_clicked", None)):
                    ui.personalize()
                self.assertIsNone(ui.profile)
                self.assertFalse(ui.active)
                self.assertEqual(list(profile_dir.iterdir()), [])

    def test_close_finality_with_trace_coverage_and_multi_lan_releases_dashboard(self) -> None:
        """H5: Window close stops worker & multi-LAN relay, clears Trace & Coverage, blocks reuse, and collects."""
        refs = []
        with warnings.catch_warnings(record=True) as warned:
            warnings.simplefilter("always")
            for _ in range(2):
                ui = self._new_dashboard()
                ui.find()
                self._arm_trace(ui, category_index=1, include_signal=True)
                ui.toggle()
                worker = ui.proc
                self.clock[0] += 0.25
                worker.feed(_frame_payload(self.clock[0], "accepted", reading_id=1, bpm=74.0, include_signal=True))
                url = self._select_lan_and_open(ui, "en5")
                lan_sock = self.sockets[-1]
                self.clock[0] += 0.25
                worker.feed(_frame_payload(self.clock[0], "accepted", reading_id=1, bpm=74.0, include_signal=True))
                self.assertGreater(ui.quality_summary().fresh_reading_seconds, 0.0)

                discover_before = self.discover_mock.call_count
                lan_before = self.provider_calls
                procs_before = len(_SyntheticProcess.instances)

                ui.close()

                self.assertTrue(ui._closed)
                self.assertFalse(ui.timer.isActive())
                self.assertIsNone(ui.proc)
                self.assertIsNone(ui.receiver)
                self.assertTrue(lan_sock.closed)
                self.assertEqual(ui.session.windows, [])
                self.assertEqual(ui.session.pairs, [])
                self.assertEqual(ui.session.stats(), (0, None, None))
                self.assertIsNone(ui.session.latest_pair())
                self.assertEqual(ui.session.typed_count(), 0)
                self.assertEqual(ui.session._watch.sum_delta._partials, [])
                self.assertEqual(ui.session._typed.sum_delta._partials, [])
                self.assertIsNone(ui.session.camera_category)
                self.assertFalse(ui.session.include_signal)
                self.assertEqual(ui.quality_summary(), SessionQualityTracker().summary())
                self._assert_no_secrets_in_text(url, [ui.note, ui.watch_status()])

                # Post-close calls must all be strict no-ops.
                with patch.object(QDialog, "exec", side_effect=AssertionError("dialog after close")), \
                     patch.object(lan_ui, "choose_lan", side_effect=AssertionError("lan dialog after close")):
                    ui.find()
                    ui.toggle()
                    ui.link()
                    ui.comparison()
                    ui.tick()
                    ui.accept(
                        {
                            "time": self.clock[0],
                            "w": 2,
                            "h": 2,
                            "result": {
                                "status": "accepted",
                                "bpm": 74.0,
                                "reading_id": 2,
                                "window_start": self.clock[0] - 20.0,
                                "window_end": self.clock[0],
                                "progress": 1.0,
                                "trace": [1.0],
                                "bpm_axis": [74.0],
                                "scores": [1.0],
                                "rois": [],
                            },
                        },
                        bytes(2 * 2 * 3),
                    )
                    self.app.applicationStateChanged.emit(Qt.ApplicationSuspended)

                self.assertEqual(self.discover_mock.call_count, discover_before)
                self.assertEqual(self.provider_calls, lan_before)
                self.assertEqual(len(_SyntheticProcess.instances), procs_before)
                self.assertEqual(ui.quality_summary(), SessionQualityTracker().summary())

                refs.append(weakref.ref(ui))
                del ui

            _SyntheticProcess.instances.clear()
            for _ in range(3):
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
                self.app.processEvents()
                gc.collect()

            self.assertEqual([r() for r in refs], [None, None])
            self.assertEqual([str(w.message) for w in warned if w.category is RuntimeWarning], [])

    def test_incremental_stats_parity_with_trace_export_conflicts_reset_and_coverage(self) -> None:
        """v4+perf H1/H2: Exact incremental stats agree with linear fsum and Trace JSON across overwrites, conflicts, cancellation, and resets."""
        def assert_exact_and_trace_parity(sess: Session, label: str) -> dict:
            deltas = [p.delta for p in sess.pairs if not p.typed] or [p.delta for p in sess.pairs]
            ref_stats = (
                (len(deltas), math.fsum(map(abs, deltas)) / len(deltas), math.fsum(deltas) / len(deltas))
                if deltas
                else (0, None, None)
            )
            ref_latest = max(sess.pairs, key=lambda w: w.end, default=None)
            ref_typed = sum(w.typed for w in sess.pairs)
            self.assertEqual(sess.stats(), ref_stats, f"{label}: stats mismatch")
            self.assertIs(sess.latest_pair(), ref_latest, f"{label}: latest_pair mismatch")
            self.assertEqual(sess.typed_count(), ref_typed, f"{label}: typed_count mismatch")

            parsed = json.loads(snapshot(sess))
            trace_watch = [
                w["camera_bpm"] - w["watch"]["bpm"]
                for w in parsed["windows"]
                if w["watch"] is not None and w["watch"]["source"] != "typed"
            ]
            trace_typed = [
                w["camera_bpm"] - w["watch"]["bpm"]
                for w in parsed["windows"]
                if w["watch"] is not None and w["watch"]["source"] == "typed"
            ]
            trace_deltas = trace_watch or trace_typed
            if trace_deltas:
                t_n = len(trace_deltas)
                t_mae = math.fsum(map(abs, trace_deltas)) / t_n
                t_bias = math.fsum(trace_deltas) / t_n
                self.assertEqual(sess.stats()[0], t_n, f"{label}: trace count mismatch")
                self.assertAlmostEqual(sess.stats()[1], t_mae, places=5, msg=f"{label}: trace MAE mismatch")
                self.assertAlmostEqual(sess.stats()[2], t_bias, places=5, msg=f"{label}: trace bias mismatch")
            else:
                self.assertEqual(sess.stats(), (0, None, None), f"{label}: expected empty stats")
            self.assertEqual(sess.typed_count(), len(trace_typed), f"{label}: trace typed count mismatch")
            return parsed

        ui = self._new_dashboard()
        self.addCleanup(ui.close)
        ui.find()
        self._arm_trace(ui, category_index=0, include_signal=True)
        ui.toggle()
        worker = ui.proc

        # Feed 4 windows (3 accepted, 1 withheld) with real coverage tracking and signal.
        feed_plan = [
            (1000.0, "accepted", 1, 72.25, 1000.0, True),
            (1000.4, "weak_peak", 2, None, 1000.4, True),
            (1000.8, "accepted", 3, 75.5, 1000.8, True),
            (1001.2, "accepted", 4, 78.75, 1001.2, True),
        ]
        for t, st, rid, bpm, wend, sig in feed_plan:
            self.clock[0] = t
            worker.feed(_frame_payload(t, st, reading_id=rid, bpm=bpm, window_end=wend, include_signal=sig))

        sess = ui.session
        base_wall = self.wall_offset[0]

        # 1. Typed-only pairs: stats use typed bucket; Trace records age_at_receipt_s=None.
        self.assertEqual(sess.pair(base_wall + 999.6, 70.0, TYPED, received=base_wall + 1002.0), "Paired")
        self.assertEqual(sess.pair(base_wall + 1000.5, 73.0, TYPED), "Paired")
        d1 = assert_exact_and_trace_parity(sess, "typed-only")
        self.assertIsNone(d1["windows"][0]["watch"]["age_at_receipt_s"])

        # 2. Watch sample overwrites typed pair on window 3: typed_count drops, received propagates.
        self.assertEqual(
            sess.pair(base_wall + 1000.6, 74.25, "Relay", received=base_wall + 1001.1),
            "Paired",
        )
        d2 = assert_exact_and_trace_parity(sess, "watch-overwrites-typed")
        self.assertEqual(d2["windows"][2]["watch"]["source"], "relay")
        self.assertAlmostEqual(d2["windows"][2]["watch"]["age_at_receipt_s"], 0.5, places=6)

        # 3. Pair latest window 4, then cancel latest via conflict -> dirty latest_pair + watch cleared in Trace.
        self.assertEqual(
            sess.pair(base_wall + 1001.0, 77.5, "Relay", received=base_wall + 1001.3),
            "Paired",
        )
        assert_exact_and_trace_parity(sess, "latest-paired")
        self.assertEqual(
            sess.pair(base_wall + 1001.0, 99.0, "CSV", "CSV 1", received=base_wall + 1005.0),
            "Conflicting Watch BPM",
        )
        d3 = assert_exact_and_trace_parity(sess, "cancel-latest-conflict")
        self.assertIsNone(d3["windows"][3]["watch"])
        self.assertIsNone(sess.windows[3].received)

        # 4. Render offscreen Dashboard with incremental stats + coverage + Trace notice together.
        with patch.object(charts, "label", wraps=charts.label) as label_spy:
            pix = ui.grab()
            self.assertFalse(pix.isNull())
        drawn = " | ".join(str(call.args[3]) for call in label_spy.call_args_list)
        n, mae, bias = sess.stats()
        self.assertIn(f"{n} provisional pair", drawn)
        self.assertIn(f"MAE   {mae:.1f} BPM", drawn)
        self.assertIn(f"Bias   {bias:+.1f} BPM", drawn)
        self.assertIn("1 typed left out", drawn)
        self.assertIn("Capture coverage (not accuracy)", drawn)
        self.assertIn("Trace in memory · Reset clears", drawn)

        # 5. Adversarial catastrophic cancellation on a Trace-opted-in Session stays bit-exact.
        adv = Session(CAMERAS[1], include_signal=False)
        adv.append({"window_start": 0.0, "window_end": 20.0, "bpm": 72.000001, "status": "accepted", "quality": 0.3}, base_wall)
        self.assertEqual(adv.pair(base_wall + 19.5, 72.0, "Relay", received=base_wall + 20.0), "Paired")
        rng = random.Random(404)
        cancelled = []
        for idx in range(1, 501):
            end_rel = 20.0 + idx
            cam = round(180.0 - rng.random() * 0.01, 6)
            wat = round(5.0 + rng.random() * 0.01, 6)
            adv.append({"window_start": end_rel - 20.0, "window_end": end_rel, "bpm": cam, "status": "accepted", "quality": 0.3}, base_wall)
            stamp = base_wall + end_rel - 0.5
            self.assertEqual(adv.pair(stamp, wat, "Relay", received=stamp + 0.4), "Paired")
            cancelled.append((stamp, wat))
        for stamp, wat in cancelled:
            self.assertEqual(adv.pair(stamp, wat + 15.0, "CSV", "CSV 1", received=stamp + 5.0), "Conflicting Watch BPM")
        adv_parsed = assert_exact_and_trace_parity(adv, "trace-adversarial-cancel")
        self.assertEqual(adv.stats()[0], 1)
        self.assertEqual(sum(1 for w in adv_parsed["windows"] if w["watch"] is not None), 1)

        # 6. Direct Session.reset() clears incremental accumulators AND Trace opt-in/signal together.
        adv.reset()
        self.assertEqual(adv.stats(), (0, None, None))
        self.assertIsNone(adv.latest_pair())
        self.assertEqual(adv.typed_count(), 0)
        self.assertEqual(adv._watch.sum_delta._partials, [])
        self.assertEqual(adv._typed.sum_delta._partials, [])
        self.assertIsNone(adv.camera_category)
        self.assertFalse(adv.include_signal)
        with self.assertRaises(ValueError):
            snapshot(adv)

        # 7. Dashboard.reset() clears Session accumulators, Trace opt-in, and Coverage together.
        ui.reset()
        self.assertEqual(ui.session.stats(), (0, None, None))
        self.assertIsNone(ui.session.latest_pair())
        self.assertEqual(ui.session.typed_count(), 0)
        self.assertIsNone(ui.session.camera_category)
        self.assertFalse(ui.session.include_signal)
        self.assertEqual(ui.quality_summary(), SessionQualityTracker().summary())

    def test_nan_inf_fail_closed_frames_count_in_coverage_export_withheld_and_preserve_incremental_stats(
        self,
    ) -> None:
        """U1: Real PulseDecoder NaN/Inf fail-closed frames count in Coverage, export withheld in Trace, and never corrupt ExactIncrementalSession."""
        import numpy as np
        from macpulse import features as pulse_signal
        from macpulse.decoder import PulseDecoder
        from macpulse.fixtures import load_synthetic_weights, write_synthetic_model_pair

        def synth_rgb(bpm_hz: int, seed: int) -> np.ndarray:
            rng = np.random.default_rng(seed)
            rgb = np.zeros((600, 3, 3), dtype=np.float64) + [165.0, 122.0, 95.0]
            wave = np.sin(2 * np.pi * bpm_hz / 60.0 * np.arange(600) / 30.0 + rng.uniform(0, 2 * np.pi))
            rgb += wave[:, None, None] * [0.12, 0.55, 0.08]
            rgb += rng.normal(0.0, 0.25, (600, 3, 3))
            return rgb

        def decoder_packet(t: float, reading: dict) -> bytes:
            result = dict(
                reading,
                progress=1.0,
                trace=[0.2, 0.4, 0.6] if reading["status"] == "accepted" else [],
                rois=[[0, 0, 1, 1]],
            )
            payload = json.dumps({"time": t, "w": 2, "h": 2, "result": result}, allow_nan=False).encode()
            return payload + b"\n" + bytes(2 * 2 * 3)

        rgb_90 = synth_rgb(90, seed=17)
        rgb_72 = synth_rgb(72, seed=29)
        clean_data_90 = pulse_signal.transform(pulse_signal.features(rgb_90))
        inf_peak_mat = clean_data_90[0].copy()
        inf_peak_mat[48, 0] = np.float32(np.inf)  # Previously false-accepted at 90 BPM before 5c975dc.
        overflow_mat = np.full((len(pulse_signal.BPM), 35), np.float32(3e38), dtype=np.float32)

        with tempfile.TemporaryDirectory() as tmp:
            st_path, _ = write_synthetic_model_pair(tmp)
            decoder = PulseDecoder(st_path, weight_loader=load_synthetic_weights, include_signal=True)
            self.addCleanup(decoder.close)

            def eval_reading(start_s: float, rgb_arr: np.ndarray, *, transform_override=None) -> dict:
                decoder.batch.clear()
                decoder.batch.extend((start_s + i / 30.0, rgb_arr[i], set()) for i in range(600))
                with patch.object(pulse_signal, "resample", return_value=rgb_arr):
                    if transform_override is not None:
                        with patch.object(pulse_signal, "transform", return_value=transform_override):
                            decoder._evaluate(start_s)
                    else:
                        decoder._evaluate(start_s)
                return dict(decoder.reading)

            bad_rgb_nan = rgb_90.copy()
            bad_rgb_nan[300, 1, 1] = np.nan

            # Window 1: accepted (90 BPM on Metal f32)
            r1 = eval_reading(980.0, rgb_90)
            # Window 2: NaN RGB input -> non_finite_input on Metal f32 (green_ac omitted)
            r2 = eval_reading(980.4, bad_rgb_nan)
            # Window 3: float32 score overflow -> non_finite_score (triggers cpu_float32 fallback and still fails closed)
            r3 = eval_reading(980.8, rgb_90, transform_override=(overflow_mat, *clean_data_90[1:]))
            # Window 4: +Inf at BPM-90 peak -> non_finite_input on cpu_float32 (0 false accept; finite RGB -> finite green_ac)
            r4 = eval_reading(981.2, rgb_90, transform_override=(inf_peak_mat, *clean_data_90[1:]))
            # Window 5: accepted (72 BPM on cpu_float32 after fallback)
            r5 = eval_reading(981.6, rgb_72)

            self.assertEqual(r1["status"], "accepted")
            self.assertEqual(r1["bpm"], 90.0)
            self.assertEqual(r2["status"], "non_finite_input")
            self.assertIsNone(r2["bpm"])
            self.assertNotIn("green_ac", r2)
            self.assertEqual(r3["status"], "non_finite_score")
            self.assertIsNone(r3["bpm"])
            self.assertTrue(decoder.fallback_used)
            self.assertEqual(r4["status"], "non_finite_input")
            self.assertIsNone(r4["bpm"])
            self.assertEqual(r5["status"], "accepted")
            self.assertEqual(r5["bpm"], 72.0)

            ui = self._new_dashboard()
            self.addCleanup(ui.close)
            ui.find()
            self._arm_trace(ui, category_index=0, include_signal=True)
            ui.toggle()
            worker = ui.proc

            timeline = [
                (1000.0, r1),
                (1000.4, r2),
                (1000.8, r3),
                (1001.2, r4),
                (1001.6, r5),
            ]
            with warnings.catch_warnings(record=True) as warned:
                warnings.simplefilter("always")
                for t, reading in timeline:
                    self.clock[0] = t
                    worker.feed(decoder_packet(t, reading))

                sess = ui.session
                base_wall = self.wall_offset[0]

                # Pair accepted window 1, attempt to pair Watch samples on all 3 fail-closed windows, pair window 5.
                self.assertEqual(
                    sess.pair(base_wall + 999.8, 88.0, "Relay", received=base_wall + 1000.1),
                    "Paired",
                )
                self.assertEqual(
                    sess.pair(base_wall + 1000.2, 89.0, "Relay", received=base_wall + 1000.5),
                    "Camera abstained",
                )
                self.assertEqual(
                    sess.pair(base_wall + 1000.6, 89.5, "Relay", received=base_wall + 1000.9),
                    "Camera abstained",
                )
                self.assertEqual(
                    sess.pair(base_wall + 1001.0, 90.0, "Relay", received=base_wall + 1001.3),
                    "Camera abstained",
                )
                self.assertEqual(
                    sess.pair(base_wall + 1001.4, 75.0, "Relay", received=base_wall + 1001.7),
                    "Paired",
                )

                # Defensive guard: even if an external caller passed status="accepted" with NaN/Inf BPM,
                # Session.append() fails closed and never poisons ExactSum.
                for idx, bad_bpm in enumerate((float("nan"), float("inf"), float("-inf")), start=1):
                    end_s = 1002.0 + 0.4 * idx
                    row = sess.append(
                        {
                            "window_start": end_s - 20.0,
                            "window_end": end_s,
                            "bpm": bad_bpm,
                            "status": "accepted",
                            "quality": 0.0,
                        },
                        base_wall,
                    )
                    self.assertIsNotNone(row)
                    self.assertIsNone(row.camera)
                    self.assertEqual(
                        sess.pair(base_wall + end_s - 0.1, 70.0, "Relay", received=base_wall + end_s + 0.1),
                        "Camera abstained",
                    )

                with patch.object(charts, "label", wraps=charts.label) as label_spy:
                    pix = ui.grab()
                    self.assertFalse(pix.isNull())
                drawn = " | ".join(str(call.args[3]) for call in label_spy.call_args_list)
                self.assertIn("Capture coverage (not accuracy)", drawn)
                self.assertIn("Trace in memory · Reset clears", drawn)

                self.clock[0] = 1002.0
                ui.stop()

            self.assertEqual([w for w in warned if issubclass(w.category, RuntimeWarning)], [])

            # 1. SessionQualityTracker: exact accounting with zero unknown abstentions.
            q = ui.quality_summary()
            self.assertAlmostEqual(q.active_seconds, 2.0, places=6)
            self.assertAlmostEqual(q.fresh_reading_seconds, 0.8, places=6)
            self.assertAlmostEqual(q.quality_abstention_seconds, 1.2, places=6)
            self.assertEqual(q.quality_abstention_cause_counts.get("non_finite_input"), 2)
            self.assertEqual(q.quality_abstention_cause_counts.get("non_finite_score"), 1)
            self.assertAlmostEqual(q.quality_abstention_cause_seconds.get("non_finite_input", 0.0), 0.8, places=6)
            self.assertAlmostEqual(q.quality_abstention_cause_seconds.get("non_finite_score", 0.0), 0.4, places=6)
            self.assertEqual(q.quality_abstention_cause_counts.get("unknown_abstention", 0), 0)
            self.assertEqual(q.unavailable_cause_counts.get("unknown_unavailable", 0), 0)

            # 2. ExactIncrementalSession: bit-exact stats over the 2 accepted pairs, zero NaN/Inf contamination.
            deltas = [p.delta for p in sess.pairs if not p.typed]
            self.assertEqual(deltas, [2.0, -3.0])
            expected_stats = (2, math.fsum(map(abs, deltas)) / 2, math.fsum(deltas) / 2)
            self.assertEqual(sess.usable, 2)
            self.assertEqual(sess.stats(), expected_stats)
            self.assertEqual(sess.typed_count(), 0)
            self.assertIs(sess.latest_pair(), sess.windows[4])
            for bucket in (sess._watch, sess._typed):
                self.assertTrue(all(math.isfinite(x) for x in bucket.sum_delta._partials))
                self.assertTrue(all(math.isfinite(x) for x in bucket.sum_abs_delta._partials))

            # 3. Trace export: strictly valid allow_nan=False JSON with withheld fail-closed reasons preserved.
            for research in (False, True):
                raw_trace = snapshot(sess, research=research)
                self.assertNotIn("NaN", raw_trace)
                self.assertNotIn("Infinity", raw_trace)
                parsed = json.loads(raw_trace)
                rows = parsed["windows"]
                self.assertEqual(len(rows), 8)
                self.assertEqual(rows[0]["status"], "accepted")
                self.assertEqual(rows[0]["camera_bpm"], 90.0)
                self.assertEqual(len(rows[0]["green_ac_10hz"]), 200)
                self.assertEqual(rows[1]["status"], "withheld")
                self.assertIsNone(rows[1]["camera_bpm"])
                self.assertEqual(rows[1]["reasons"], ["non_finite_input"])
                self.assertEqual(rows[1]["quality"], 0.0)
                self.assertIsNone(rows[1]["green_ac_10hz"])
                self.assertIsNone(rows[1]["watch"])
                self.assertEqual(rows[2]["status"], "withheld")
                self.assertIsNone(rows[2]["camera_bpm"])
                self.assertEqual(rows[2]["reasons"], ["non_finite_score"])
                self.assertEqual(rows[2]["quality"], 0.0)
                self.assertEqual(len(rows[2]["green_ac_10hz"]), 200)
                self.assertIsNone(rows[2]["watch"])
                self.assertEqual(rows[3]["status"], "withheld")
                self.assertIsNone(rows[3]["camera_bpm"])
                self.assertEqual(rows[3]["reasons"], ["non_finite_input"])
                self.assertEqual(rows[3]["quality"], 0.0)
                self.assertEqual(len(rows[3]["green_ac_10hz"]), 200)
                self.assertIsNone(rows[3]["watch"])
                self.assertEqual(rows[4]["status"], "accepted")
                self.assertEqual(rows[4]["camera_bpm"], 72.0)
                self.assertEqual(len(rows[4]["green_ac_10hz"]), 200)

                trace_deltas = [
                    w["camera_bpm"] - w["watch"]["bpm"]
                    for w in rows
                    if w["watch"] is not None
                ]
                self.assertEqual(trace_deltas, [2.0, -3.0])

            # 4. Reset clears incremental accumulators, Trace opt-in, and Coverage atomically.
            ui.reset()
            self.assertEqual(ui.session.stats(), (0, None, None))
            self.assertIsNone(ui.session.latest_pair())
            self.assertEqual(ui.session.typed_count(), 0)
            self.assertEqual(ui.session._watch.sum_delta._partials, [])
            self.assertEqual(ui.session._typed.sum_delta._partials, [])
            self.assertIsNone(ui.session.camera_category)
            self.assertFalse(ui.session.include_signal)
            self.assertEqual(ui.quality_summary(), SessionQualityTracker().summary())

    def test_build_command_and_spec_preserve_v3_and_v4_gates(self) -> None:
        """H6/H4/U3: Build.command gates MLX guardrails, all v4 suites, sandboxed soak gate, and real-weight parity; Pulse.spec omits CI inventory."""
        build_lines = (REPO_ROOT / "mac_app" / "Build.command").read_text(encoding="utf-8").splitlines()
        build_text = "\n".join(build_lines)
        for mod in (
            "macpulse.test_fixtures",
            "mac_app.test_mlx_guardrails",
            "mac_app.test_awb_guard",
            "mac_app.test_app",
            "mac_app.test_pairing",
            "mac_app.test_comparison",
            "mac_app.test_camera_resume",
            "mac_app.test_camera_bridge",
            "mac_app.test_receiver",
            "mac_app.test_lan",
            "mac_app.test_preflight",
            "mac_app.test_camera_status",
            "mac_app.test_session_quality",
            "mac_app.test_v4_interactions",
            "mac_app.test_loop",
            "mac_app.test_close",
        ):
            self.assertIn(mod, build_text)
        mlx_idx = next(i for i, l in enumerate(build_lines) if "mac_app.test_mlx_guardrails" in l)
        unit_idx = next(i for i, l in enumerate(build_lines) if "mac_app.test_v4_interactions" in l)
        soak_idx = next(i for i, l in enumerate(build_lines) if "mac_app.test_soak" in l)
        parity_idx = next(i for i, l in enumerate(build_lines) if "mac_app.test_real_model_parity" in l)
        self.assertEqual(mlx_idx, unit_idx)
        self.assertLess(unit_idx, soak_idx)
        self.assertLess(soak_idx, parity_idx)
        soak_line = build_lines[soak_idx]
        self.assertIn("sandbox-exec", soak_line)
        self.assertIn('-D PRIVATE="$(pwd -P)/.private/macpulse"', soak_line)
        self.assertIn("-f mac_app/offline.sb", soak_line)
        self.assertIn("MIRRXOR_REQUIRE_REAL_MODELS=1 MIRRXOR_REAL_MODEL_DIR=.private/macpulse", build_lines[parity_idx])

        spec_text = (REPO_ROOT / "mac_app" / "Pulse.spec").read_text(encoding="utf-8")
        self.assertIn("cryptography-51.0.1.dist-info/sboms/cryptography-rust.cyclonedx.json", spec_text)


if __name__ == "__main__":
    unittest.main()
