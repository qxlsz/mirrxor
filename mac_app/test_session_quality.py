"""Offline synthetic tests for standalone in-memory Mac session quality summary.

Run with standard-library Python 3.9+ from the repository root:
    python3 -m unittest mac_app.test_session_quality
    python3.13 -m unittest mac_app.test_session_quality

Uses synthetic fixtures and injected states only. Never opens cameras, never
reads participant files, never modifies app code, and never persists files.
"""
from __future__ import annotations

import ast
import math
from pathlib import Path
from unittest import TestCase

from mac_app import camera_status, session_quality
from mac_app.camera_status import (
    BRIDGE_AUTH_AUTHORIZED,
    BRIDGE_AUTH_DENIED,
    BRIDGE_AUTH_NOT_DETERMINED,
    BRIDGE_AUTH_PENDING,
    BRIDGE_AUTH_RESTRICTED,
    BRIDGE_AUTH_UNKNOWN,
    BRIDGE_OPEN_UNAVAILABLE,
    BRIDGE_READ_DISCONTINUITY,
    CameraStatusController,
    make_host_environment,
    open_error_payload,
    read_error_message,
)
from mac_app.preflight import (
    HostEnvironment,
    PermissionEvent,
    PermissionStatus,
    RunMode,
)
from mac_app.session_quality import (
    MAX_FRAME_GAP_SECONDS,
    MAX_FRESH_AGE_SECONDS,
    NOMINAL_FPS,
    QualityCategory,
    SessionQualitySummary,
    SessionQualityTracker,
    classify_camera_status,
    classify_capture_error,
    classify_decoder_status,
    summarize_events,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SESSION_QUALITY_PATH = REPO_ROOT / "mac_app" / "session_quality.py"
DECODER_PATH = REPO_ROOT / "macpulse" / "decoder.py"
STREAM_PATH = REPO_ROOT / "macpulse" / "stream.py"
FEATURES_PATH = REPO_ROOT / "macpulse" / "features.py"
APP_PATH = REPO_ROOT / "mac_app" / "app.py"
CAPTURE_PATH = REPO_ROOT / "mac_app" / "capture.py"
CAMERA_SWIFT_PATH = REPO_ROOT / "mac_app" / "Camera.swift"
SESSION_PATH = REPO_ROOT / "mac_app" / "session.py"


def _written(path: Path, *, calls=(), names=()) -> set[str]:
    """Words the source passes to these calls, or gives to these names, arguments or keys.

    A name imported from camera_status counts as the words it stands for.
    """
    words: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        values: list[ast.AST] = []
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and node.func.attr in calls:
                values += node.args
            values += [k.value for k in node.keywords if k.arg in names]
        elif isinstance(node, ast.Assign):
            target = node.targets[0]
            if isinstance(target, ast.Subscript):
                target = target.slice
            if getattr(target, "id", getattr(target, "value", None)) in names:
                values.append(node.value)
        for part in (n for v in values for n in ast.walk(v)):
            word = getattr(camera_status, part.id, None) if isinstance(part, ast.Name) else getattr(part, "value", None)
            words |= {word} if isinstance(word, str) else set()
    return words - set(names)  # A lookup such as row["reasons"] is not a word it can emit.


def _frame_result(
    status: str,
    *,
    reading_id: int = 0,
    bpm: float | None = None,
    window_start: float | None = None,
    window_end: float | None = None,
) -> dict:
    if status == "accepted" and bpm is None:
        bpm = 72.0
    return {
        "reading_id": reading_id,
        "bpm": bpm,
        "status": status,
        "window_start": window_start,
        "window_end": window_end,
        "bpm_axis": [],
        "scores": [],
        "progress": 1.0 if status != "collecting" else 0.5,
        "rois": [],
        "trace": [],
    }


def _assert_partition_exact(tc: TestCase, summary: SessionQualitySummary, places: int = 9) -> None:
    parts = (
        summary.fresh_reading_seconds
        + summary.warmup_seconds
        + summary.camera_loss_seconds
        + summary.missed_detection_seconds
        + summary.lost_frame_seconds
        + summary.quality_abstention_seconds
        + summary.unavailable_seconds
    )
    tc.assertAlmostEqual(summary.active_seconds, parts, places=places)
    if summary.active_seconds > 0.0:
        frac_sum = (
            summary.fresh_reading_fraction
            + summary.warmup_fraction
            + summary.camera_loss_fraction
            + summary.missed_detection_fraction
            + summary.lost_frame_fraction
            + summary.quality_abstention_fraction
            + summary.unavailable_fraction
        )
        tc.assertAlmostEqual(frac_sum, 1.0, places=places)
    else:
        tc.assertEqual(summary.fresh_reading_fraction, 0.0)
        tc.assertEqual(summary.post_warmup_fresh_fraction, 0.0)
    # Every cause duration breakdown must sum cleanly to its category duration.
    tc.assertAlmostEqual(
        sum(summary.camera_loss_cause_seconds.values()),
        summary.camera_loss_seconds,
        places=places,
    )
    tc.assertAlmostEqual(
        sum(summary.missed_detection_cause_seconds.values()),
        summary.missed_detection_seconds,
        places=places,
    )
    tc.assertAlmostEqual(
        sum(summary.lost_frame_cause_seconds.values()),
        summary.lost_frame_seconds,
        places=places,
    )
    tc.assertAlmostEqual(
        sum(summary.quality_abstention_cause_seconds.values()),
        summary.quality_abstention_seconds,
        places=places,
    )
    tc.assertAlmostEqual(
        sum(summary.unavailable_cause_seconds.values()),
        summary.unavailable_seconds,
        places=places,
    )


class PurityAndExistingAppContractTests(TestCase):
    def test_module_imports_only_pure_stdlib_and_preflight_status_without_io_or_clock(self) -> None:
        tree = ast.parse(SESSION_QUALITY_PATH.read_text(encoding="utf-8"))
        allowed_roots = {
            "__future__",
            "dataclasses",
            "enum",
            "math",
            "typing",
            "camera_status",
            "preflight",
        }
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module.split(".")[0])
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(
                    node.func.id,
                    {"open", "exec", "eval", "__import__"},
                    f"Forbidden builtin call in session_quality.py: {node.func.id}",
                )
        self.assertTrue(
            imported.issubset(allowed_roots),
            f"Unexpected imports in session_quality.py: {sorted(imported - allowed_roots)}",
        )

    def test_timing_constants_match_existing_app_contracts(self) -> None:
        self.assertEqual(MAX_FRAME_GAP_SECONDS, 0.55)
        self.assertEqual(MAX_FRESH_AGE_SECONDS, 1.6)
        self.assertEqual(NOMINAL_FPS, 30.0)
        self.assertIn("0.55", CAMERA_SWIFT_PATH.read_text(encoding="utf-8"))
        self.assertIn(".55", STREAM_PATH.read_text(encoding="utf-8"))
        self.assertIn(".55", APP_PATH.read_text(encoding="utf-8"))
        self.assertIn("MAX_LAG = 1.6", SESSION_PATH.read_text(encoding="utf-8"))

    def test_all_existing_decoder_and_feature_statuses_classify_explicitly(self) -> None:
        expected_map = {
            "accepted": (QualityCategory.FRESH_READING, "accepted"),
            "collecting": (QualityCategory.WARMUP, "collecting"),
            "frozen": (QualityCategory.CAMERA_LOSS, "frozen"),
            "stale": (QualityCategory.CAMERA_LOSS, "loop"),
            "gap": (QualityCategory.LOST_FRAMES, "gap"),
            "repeated_frame": (QualityCategory.LOST_FRAMES, "repeated_frame"),
            "low_fps": (QualityCategory.LOST_FRAMES, "low_fps"),
            "short": (QualityCategory.LOST_FRAMES, "short"),
            "face": (QualityCategory.MISSED_DETECTION, "face"),
            "move_to_center": (QualityCategory.MISSED_DETECTION, "face"),
            "multiple_faces": (QualityCategory.MISSED_DETECTION, "multiple_faces"),
            "cut": (QualityCategory.QUALITY_ABSTENTION, "cut"),
            "motion": (QualityCategory.QUALITY_ABSTENTION, "motion"),
            "compression_or_low_resolution": (
                QualityCategory.QUALITY_ABSTENTION,
                "compression_or_low_resolution",
            ),
            "color_jump": (QualityCategory.QUALITY_ABSTENTION, "color_jump"),
            "awb_step": (QualityCategory.QUALITY_ABSTENTION, "awb_step"),
            "flat": (QualityCategory.QUALITY_ABSTENTION, "flat"),
            "outside_band": (QualityCategory.QUALITY_ABSTENTION, "outside_band"),
            "stale_chroma": (QualityCategory.QUALITY_ABSTENTION, "stale_chroma"),
            "edge": (QualityCategory.QUALITY_ABSTENTION, "edge"),
            "temporal_noise": (QualityCategory.QUALITY_ABSTENTION, "temporal_noise"),
            "spatial_correlation": (QualityCategory.QUALITY_ABSTENTION, "spatial_correlation"),
            "unstable": (QualityCategory.QUALITY_ABSTENTION, "unstable"),
            "pos_disagreement": (QualityCategory.QUALITY_ABSTENTION, "pos_disagreement"),
            "weak_consensus": (QualityCategory.QUALITY_ABSTENTION, "weak_consensus"),
            "weak_peak": (QualityCategory.QUALITY_ABSTENTION, "weak_peak"),
            "competing_peak": (QualityCategory.QUALITY_ABSTENTION, "competing_peak"),
            "non_finite_input": (QualityCategory.QUALITY_ABSTENTION, "non_finite_input"),
            "non_finite_score": (QualityCategory.QUALITY_ABSTENTION, "non_finite_score"),
        }
        # Read them from the source, so a new status cannot slip into "unknown" unseen.
        emitted = set().union(*(
            _written(path, calls=("add", "_invalidate", "_blank", "_block"), names=("status", "reason", "reasons"))
            for path in (CAPTURE_PATH, DECODER_PATH, STREAM_PATH, FEATURES_PATH)
        ))
        self.assertEqual({word for word in emitted if word.isidentifier()}, set(expected_map))
        for token, expected in expected_map.items():
            self.assertEqual(classify_decoder_status(token), expected)

    def test_every_stop_reason_the_app_can_give_is_recognized(self) -> None:
        reasons = _written(APP_PATH, calls=("stop",), names=("error",)) | _written(CAPTURE_PATH, names=("error",))
        self.assertGreater(len(reasons), 5)
        reasons |= {read_error_message(code) for code in range(-9, 0)}
        for code in range(BRIDGE_AUTH_UNKNOWN, 0):
            reasons.add(CameraStatusController(env=make_host_environment(frozen=True)).on_open_error(code).note)
        for reason in reasons:
            with self.subTest(reason):
                self.assertNotIn(classify_capture_error(reason), (None, (QualityCategory.UNAVAILABLE, "unknown_unavailable")))

    def test_all_existing_bridge_open_and_read_errors_classify_explicitly(self) -> None:
        env = make_host_environment(frozen=True)
        expected_open = {
            BRIDGE_AUTH_DENIED: (QualityCategory.UNAVAILABLE, "permission_denied"),
            BRIDGE_AUTH_RESTRICTED: (QualityCategory.UNAVAILABLE, "permission_restricted"),
            BRIDGE_AUTH_PENDING: (QualityCategory.UNAVAILABLE, "permission_pending"),
            BRIDGE_AUTH_UNKNOWN: (QualityCategory.UNAVAILABLE, "permission_unknown"),
            BRIDGE_OPEN_UNAVAILABLE: (QualityCategory.UNAVAILABLE, "camera_unavailable"),
        }
        for code, expected in expected_open.items():
            payload = open_error_payload(code, env=env)
            actual = classify_capture_error(
                payload["error"],
                camera_code=payload.get("camera_code"),
                permission_status=payload.get("permission_status"),
                finding_code=payload.get("finding_code"),
            )
            self.assertEqual(actual, expected)

        self.assertEqual(
            classify_capture_error(read_error_message(BRIDGE_READ_DISCONTINUITY), had_frame=True),
            (QualityCategory.CAMERA_LOSS, "camera_time_jumped"),
        )
        self.assertEqual(
            classify_capture_error(read_error_message(-1), had_frame=True),
            (QualityCategory.CAMERA_LOSS, "camera_disconnected"),
        )

        # What each stop reason means. The next test reads them all from the source.
        app_messages = [
            (
                "Model unavailable. Check the local weights and config.",
                False,
                (QualityCategory.UNAVAILABLE, "model_unavailable"),
            ),
            (
                "Multiple faces detected. Paused for privacy. Restart only when alone.",
                True,
                (QualityCategory.MISSED_DETECTION, "multiple_faces"),
            ),
            (
                "Clock changed. Check time synchronization and restart.",
                True,
                (QualityCategory.CAMERA_LOSS, "clock_changed"),
            ),
            (
                "Frame gap. Restart for a fresh 20-second window.",
                True,
                (QualityCategory.LOST_FRAMES, "gap"),
            ),
            (
                "Camera stalled. Restart for a fresh 20-second window.",
                True,
                (QualityCategory.CAMERA_LOSS, "camera_stalled"),
            ),
            (
                "Capture failed. Check camera access and local models, then refresh.",
                True,
                (QualityCategory.CAMERA_LOSS, "capture_failed"),
            ),
            (
                "Capture failed. Check camera access and local models, then refresh.",
                False,
                (QualityCategory.UNAVAILABLE, "capture_failed"),
            ),
            (
                "Paused. Import Watch CSV, export pairs, or resume with a fresh window.",
                True,
                None,
            ),
        ]
        for msg, had_frame, expected in app_messages:
            self.assertEqual(classify_capture_error(msg, had_frame=had_frame), expected)


class ClassificationAndCompoundStatusTests(TestCase):
    def test_compound_decoder_status_precedence(self) -> None:
        self.assertEqual(
            classify_decoder_status("compression_or_low_resolution+multiple_faces"),
            (QualityCategory.MISSED_DETECTION, "multiple_faces"),
        )
        self.assertEqual(
            classify_decoder_status("face+gap"),
            (QualityCategory.LOST_FRAMES, "gap"),
        )
        self.assertEqual(
            classify_decoder_status("face+low_fps"),
            (QualityCategory.LOST_FRAMES, "low_fps"),
        )
        self.assertEqual(
            classify_decoder_status("cut+motion"),
            (QualityCategory.QUALITY_ABSTENTION, "cut"),
        )
        self.assertEqual(
            classify_decoder_status("frozen+motion"),
            (QualityCategory.CAMERA_LOSS, "frozen"),
        )
        self.assertEqual(
            classify_decoder_status("color_jump+weak_peak"),
            (QualityCategory.QUALITY_ABSTENTION, "color_jump"),
        )
        self.assertEqual(
            classify_decoder_status(""),
            (QualityCategory.QUALITY_ABSTENTION, "unknown_abstention"),
        )
        self.assertEqual(
            classify_decoder_status(None),
            (QualityCategory.QUALITY_ABSTENTION, "unknown_abstention"),
        )
        self.assertEqual(
            classify_decoder_status("unexpected_custom_flag"),
            (QualityCategory.QUALITY_ABSTENTION, "unknown_abstention"),
        )

    def test_classify_camera_status_covers_all_preflight_unavailable_causes(self) -> None:
        # Rosetta compatibility blocker.
        rosetta_ctrl = CameraStatusController(
            env=HostEnvironment(
                arch="arm64",
                rosetta_translated=True,
                run_mode=RunMode.BUNDLED_APP,
            )
        )
        self.assertEqual(classify_camera_status(rosetta_ctrl.snapshot()), "rosetta_translation")
        self.assertEqual(classify_camera_status(rosetta_ctrl.report()), "rosetta_translation")

        # Missing Metal GPU blocker.
        no_metal = CameraStatusController(
            env=HostEnvironment(metal_available=False, run_mode=RunMode.BUNDLED_APP)
        )
        self.assertEqual(classify_camera_status(no_metal.snapshot()), "metal_unavailable")

        # Missing Camera.dylib bridge.
        ctrl = CameraStatusController(env=make_host_environment(frozen=True))
        self.assertEqual(classify_camera_status(ctrl.apply_bridge_missing()), "camera_bridge_missing")

        # Empty refresh -> no_camera.
        ctrl_empty = CameraStatusController(env=make_host_environment(frozen=True))
        snap_empty = ctrl_empty.apply_refresh([], auth_code=BRIDGE_AUTH_AUTHORIZED)
        self.assertEqual(classify_camera_status(snap_empty), "no_camera")

        # Denied -> restart required -> relaunched ready.
        ctrl_perm = CameraStatusController(env=make_host_environment(frozen=True))
        ctrl_perm.apply_refresh([("cam-1", "FaceTime HD")], auth_code=BRIDGE_AUTH_NOT_DETERMINED)
        allowed, pending_snap = ctrl_perm.begin_start("cam-1")
        self.assertTrue(allowed)
        self.assertEqual(classify_camera_status(pending_snap), "permission_pending")

        denied_snap = ctrl_perm.on_open_error(BRIDGE_AUTH_DENIED)
        self.assertEqual(classify_camera_status(denied_snap), "permission_denied")

        restart_snap = ctrl_perm.apply_refresh([("cam-1", "FaceTime HD")], auth_code=BRIDGE_AUTH_AUTHORIZED)
        self.assertEqual(classify_camera_status(restart_snap), "relaunch_required")

        _, relaunched = ctrl_perm.apply_event(PermissionEvent.APP_RELAUNCHED)
        self.assertIsNone(classify_camera_status(relaunched))

        # Restricted and unknown.
        ctrl_r = CameraStatusController(env=make_host_environment(frozen=True))
        self.assertEqual(
            classify_camera_status(ctrl_r.on_open_error(BRIDGE_AUTH_RESTRICTED)),
            "permission_restricted",
        )
        ctrl_u = CameraStatusController(env=make_host_environment(frozen=True))
        self.assertEqual(
            classify_camera_status(ctrl_u.on_open_error(BRIDGE_AUTH_UNKNOWN)),
            "permission_unknown",
        )


class HandComputedIrregularSyntheticSessionTests(TestCase):
    def test_full_seven_category_irregular_synthetic_session_exact_hand_calculation(self) -> None:
        """Verify all 7 categories against exact hand-computed irregular intervals."""
        tracker = SessionQualityTracker()

        # 1. Start at t=100.0 with macOS permission prompt pending for 2.5 s.
        tracker.record_start(100.0, permission_pending=True)
        # First frame arrives at t=102.5 -> 2.5 s unavailable (permission_pending).
        # Warmup #1: irregular steps summing to exactly 20.0 s (102.5 -> 122.5):
        # 40 steps of 0.5 s each (each <= 0.55 s max_frame_gap, each dropping round(0.5*30)-1 = 14 frames).
        t = 102.5
        tracker.record_decoder_result(t, _frame_result("collecting", reading_id=0))
        warmup1_steps = [0.25, 0.45, 0.30, 0.50, 0.50] * 10  # sum = 2.0 * 10 = 20.0 s
        expected_dropped = 0
        for step in warmup1_steps:
            expected_dropped += int(math.floor(step * 30.0 + 1e-9)) - 1  # all steps > 0.05 s
            t = round(t + step, 6)
            if t < 122.5:
                tracker.record_decoder_result(t, _frame_result("collecting", reading_id=0))
            else:
                tracker.record_decoder_result(t, _frame_result("accepted", reading_id=1))
        self.assertAlmostEqual(t, 122.5, places=9)

        # 2. Fresh readings with irregular steps + a brief repeated_frame dip:
        # 122.5 -> 122.8 (+0.3 fresh, id=1)
        # 122.8 -> 123.2 (+0.4 fresh, id=1)
        # 123.2 -> 123.5 (+0.3 fresh, id=2 refreshes age to 0)
        # 123.5 -> 123.9 (+0.4 fresh, enters repeated_frame at 123.9)
        # 123.9 -> 124.1 (+0.2 lost_frames: repeated_frame, returns to accepted id=2 at age=0.6 <= 1.6)
        # 124.1 -> 124.5 (+0.4 fresh, id=3 refreshes age to 0)
        # 124.5 -> 125.0 (+0.5 fresh, enters face missed detection at 125.0)
        seq = [
            (122.8, _frame_result("accepted", reading_id=1)),
            (123.2, _frame_result("accepted", reading_id=1)),
            (123.5, _frame_result("accepted", reading_id=2)),
            (123.9, _frame_result("repeated_frame", reading_id=2)),
            (124.1, _frame_result("accepted", reading_id=2)),
            (124.5, _frame_result("accepted", reading_id=3)),
            (125.0, _frame_result("face", reading_id=3)),
            # 3. Missed detection (face): 125.0 -> 125.4 (+0.4), 125.4 -> 125.7 (+0.3) = 0.7 s
            (125.4, _frame_result("face", reading_id=3)),
            (125.7, _frame_result("collecting", reading_id=3)),
        ]
        prev = 122.5
        for ts, res in seq:
            expected_dropped += int(math.floor((ts - prev) * 30.0 + 1e-9)) - 1
            tracker.record_decoder_result(ts, res)
            prev = ts

        # 4. Warmup #2 after face invalidation: 125.7 -> 145.7 (exact 20.0 s in 0.5 s steps).
        t = 125.7
        for i in range(40):
            step = 0.5
            expected_dropped += int(math.floor(step * 30.0 + 1e-9)) - 1
            t = round(t + step, 6)
            if i < 39:
                tracker.record_decoder_result(t, _frame_result("collecting", reading_id=3))
            else:
                tracker.record_decoder_result(t, _frame_result("weak_peak", reading_id=4))
        self.assertAlmostEqual(t, 145.7, places=9)

        # 5. Quality abstention (weak_peak): 145.7 -> 146.2 (+0.5), 146.2 -> 146.7 (+0.5) = 1.0 s
        # 6. Fresh reading resumes at 146.7 (id=5): 146.7 -> 147.0 (+0.3 fresh)
        # 7. Frame gap > 0.55 s: 147.0 -> 147.8 (+0.8 lost_frames: gap), 147.8 -> 148.2 (+0.4 lost_frames: gap) = 1.2 s
        # 8. Warmup #3 at 148.2: 148.2 -> 148.6 (+0.4 warmup) -> enters frozen at 148.6
        # 9. Camera loss (frozen): 148.6 -> 149.1 (+0.5), 149.1 -> 149.6 (+0.5), 149.6 -> 150.1 (+0.5) = 1.5 s
        # 10. Warmup #4 resumes at 150.1 -> clean user stop at 150.5 (+0.4 warmup)
        tail = [
            (146.2, _frame_result("weak_peak", reading_id=4)),
            (146.7, _frame_result("accepted", reading_id=5)),
            (147.0, _frame_result("accepted", reading_id=5)),
            (147.8, _frame_result("gap", reading_id=5)),
            (148.2, _frame_result("collecting", reading_id=5)),
            (148.6, _frame_result("frozen", reading_id=5)),
            (149.1, _frame_result("frozen", reading_id=5)),
            (149.6, _frame_result("frozen", reading_id=5)),
            (150.1, _frame_result("collecting", reading_id=5)),
        ]
        prev = 145.7
        for ts, res in tail:
            expected_dropped += int(math.floor((ts - prev) * 30.0 + 1e-9)) - 1
            tracker.record_decoder_result(ts, res)
            prev = ts
        tracker.record_stop(150.5)

        s = tracker.summary()
        _assert_partition_exact(self, s)

        # Exact hand-computed durations (total = 150.5 - 100.0 = 50.5 s).
        self.assertAlmostEqual(s.active_seconds, 50.5, places=9)
        self.assertAlmostEqual(s.unavailable_seconds, 2.5, places=9)
        self.assertAlmostEqual(s.warmup_seconds, 40.8, places=9)
        self.assertAlmostEqual(s.fresh_reading_seconds, 2.6, places=9)
        self.assertAlmostEqual(s.lost_frame_seconds, 1.4, places=9)
        self.assertAlmostEqual(s.missed_detection_seconds, 0.7, places=9)
        self.assertAlmostEqual(s.quality_abstention_seconds, 1.0, places=9)
        self.assertAlmostEqual(s.camera_loss_seconds, 1.5, places=9)

        # Fractions.
        self.assertAlmostEqual(s.fresh_reading_fraction, 2.6 / 50.5, places=9)
        # Post-warmup denominator = 50.5 - 40.8 - 2.5 = 7.2 s.
        self.assertAlmostEqual(s.post_warmup_fresh_fraction, 2.6 / 7.2, places=9)

        # Counts and cause breakdowns.
        self.assertEqual(s.run_count, 1)
        self.assertEqual(s.fresh_reading_updates, 4)  # ids 1, 2, 3, 5
        self.assertEqual(s.abstained_window_updates, 1)  # id 4
        self.assertEqual(s.warmup_episodes, 4)
        self.assertEqual(s.repeated_frame_count, 1)
        self.assertEqual(s.estimated_dropped_frames, expected_dropped)

        self.assertEqual(s.unavailable_cause_counts, {"permission_pending": 1})
        self.assertAlmostEqual(s.unavailable_cause_seconds["permission_pending"], 2.5, places=9)
        self.assertEqual(s.missed_detection_cause_counts, {"face": 1})
        self.assertAlmostEqual(s.missed_detection_cause_seconds["face"], 0.7, places=9)
        self.assertEqual(s.lost_frame_cause_counts, {"repeated_frame": 1, "gap": 1})
        self.assertAlmostEqual(s.lost_frame_cause_seconds["repeated_frame"], 0.2, places=9)
        self.assertAlmostEqual(s.lost_frame_cause_seconds["gap"], 1.2, places=9)
        self.assertEqual(s.quality_abstention_cause_counts, {"weak_peak": 1})
        self.assertAlmostEqual(s.quality_abstention_cause_seconds["weak_peak"], 1.0, places=9)
        self.assertEqual(s.camera_loss_cause_counts, {"frozen": 1})
        self.assertAlmostEqual(s.camera_loss_cause_seconds["frozen"], 1.5, places=9)

    def test_actual_time_equals_wall_duration_not_frame_count_across_cadences(self) -> None:
        """Smooth 30 Hz and irregular ~4 Hz streams over identical 10.0 s yield identical fresh time."""
        # Stream A: smooth 30 Hz for 10.0 s (301 frames, 10 distinct 1 Hz readings).
        smooth = SessionQualityTracker()
        smooth.record_start(0.0)
        for i in range(301):
            t = i / 30.0
            smooth.record_decoder_result(t, _frame_result("accepted", reading_id=1 + int(t)))
        smooth.record_stop(10.0)

        # Stream B: irregular cadence (0.15..0.50 s steps summing to exact 10.0 s).
        irregular = SessionQualityTracker()
        irregular.record_start(0.0)
        steps = [0.15, 0.35, 0.50, 0.20, 0.45, 0.35] * 5  # 2.0 * 5 = 10.0 s
        t = 0.0
        irregular.record_decoder_result(t, _frame_result("accepted", reading_id=1))
        expected_drops = 0
        for step in steps:
            expected_dropped_step = int(math.floor(step * 30.0 + 1e-9)) - 1
            expected_drops += expected_dropped_step
            t = round(t + step, 6)
            irregular.record_decoder_result(t, _frame_result("accepted", reading_id=1 + int(t)))
        irregular.record_stop(10.0)

        s_smooth = smooth.summary()
        s_irreg = irregular.summary()
        _assert_partition_exact(self, s_smooth)
        _assert_partition_exact(self, s_irreg)

        self.assertAlmostEqual(s_smooth.fresh_reading_seconds, 10.0, places=9)
        self.assertAlmostEqual(s_irreg.fresh_reading_seconds, 10.0, places=9)
        self.assertEqual(s_smooth.estimated_dropped_frames, 0)
        self.assertEqual(s_irreg.estimated_dropped_frames, expected_drops)
        self.assertGreater(s_irreg.estimated_dropped_frames, 200)
        self.assertGreater(s_smooth.fresh_reading_frames, s_irreg.fresh_reading_frames * 8)

    def test_stale_accepted_reading_splits_exactly_at_max_fresh_age_and_recovers(self) -> None:
        tracker = SessionQualityTracker()
        # Same reading_id=1 held at 0.5 s steps from 20.0 -> 22.4 (past 1.6 s max_fresh_age).
        tracker.record_decoder_result(20.0, _frame_result("accepted", reading_id=1))
        tracker.record_decoder_result(20.5, _frame_result("accepted", reading_id=1))  # +0.5 fresh (age 0.5)
        tracker.record_decoder_result(21.0, _frame_result("accepted", reading_id=1))  # +0.5 fresh (age 1.0)
        tracker.record_decoder_result(21.5, _frame_result("accepted", reading_id=1))  # +0.5 fresh (age 1.5)
        tracker.record_decoder_result(22.0, _frame_result("accepted", reading_id=1))  # +0.1 fresh, +0.4 stale
        tracker.record_decoder_result(22.4, _frame_result("accepted", reading_id=1))  # +0.4 stale
        # New reading_id=2 arrives at 22.8 (+0.4 stale before refresh, then fresh from 22.8 -> 23.2).
        tracker.record_decoder_result(22.8, _frame_result("accepted", reading_id=2))
        tracker.record_decoder_result(23.2, _frame_result("accepted", reading_id=2))
        # Gap of 0.7 s (> 0.55 s) followed by SAME reading_id=2 must stay stale, NOT fresh!
        tracker.record_decoder_result(23.9, _frame_result("accepted", reading_id=2))  # +0.7 gap
        tracker.record_decoder_result(24.3, _frame_result("accepted", reading_id=2))  # +0.4 stale
        # Accepted status with explicit bpm=None must also abstain.
        tracker.record_decoder_result(
            24.6,
            {"status": "accepted", "reading_id": 3, "bpm": None},
        )
        tracker.record_stop(24.9)

        s = tracker.summary()
        _assert_partition_exact(self, s)
        self.assertAlmostEqual(s.active_seconds, 4.9, places=9)
        self.assertAlmostEqual(s.fresh_reading_seconds, 2.0, places=9)  # 1.6 + 0.4
        self.assertAlmostEqual(s.lost_frame_seconds, 0.7, places=9)
        self.assertAlmostEqual(s.quality_abstention_seconds, 2.2, places=9)  # 1.2 + 0.4 + 0.3 + 0.3
        self.assertAlmostEqual(s.quality_abstention_cause_seconds["stale_reading"], 1.9, places=9)
        self.assertAlmostEqual(s.quality_abstention_cause_seconds["unknown_abstention"], 0.3, places=9)
        self.assertEqual(s.fresh_reading_updates, 2)

    def test_multi_run_camera_losses_voluntary_pauses_and_reading_id_restart(self) -> None:
        """Multiple runs in one session: reading_id restarts at 1 and outages stay outside active time."""
        tracker = SessionQualityTracker()

        # Run 1: 0.0 -> 2.0 fresh (ids 1..3), then camera_disconnected at 2.2 (+0.2 camera_loss).
        tracker.record_start(0.0)
        tracker.record_decoder_result(0.0, _frame_result("accepted", reading_id=1))
        tracker.record_decoder_result(0.5, _frame_result("accepted", reading_id=1))
        tracker.record_decoder_result(1.0, _frame_result("accepted", reading_id=2))
        tracker.record_decoder_result(1.5, _frame_result("accepted", reading_id=2))
        tracker.record_decoder_result(2.0, _frame_result("accepted", reading_id=3))
        tracker.record_capture_message({"error": read_error_message(-1)}, at_t=2.2)
        # Duplicate stop at exact same timestamp (as Dashboard.receive -> stop) must not double-count.
        tracker.record_stop(2.2, reason=read_error_message(-1))

        # 7.8 s reconnect outage (2.2 -> 10.0) before Run 2 starts.
        tracker.record_start(10.0)
        # Run 2: reading_id restarts at 1! Must be treated as fresh, NOT stale!
        tracker.record_decoder_result(10.0, _frame_result("accepted", reading_id=1))
        tracker.record_decoder_result(10.4, _frame_result("accepted", reading_id=1))
        # Watchdog stall at 11.1 (+0.7 camera_loss: camera_stalled).
        tracker.record_stop(11.1, reason="Camera stalled. Restart for a fresh 20-second window.")

        # 3.9 s outage (11.1 -> 15.0) before Run 3 starts.
        tracker.record_start(15.0)
        tracker.record_decoder_result(15.0, _frame_result("collecting", reading_id=0))
        tracker.record_decoder_result(15.4, _frame_result("collecting", reading_id=0))
        # Voluntary user pause at 15.6 (+0.2 warmup).
        tracker.record_stop(
            15.6, reason="Paused. Import Watch CSV, export pairs, or resume with a fresh window."
        )

        # 12.4 s voluntary pause (15.6 -> 28.0) before Run 4.
        tracker.record_start(28.0)
        tracker.record_decoder_result(28.0, _frame_result("accepted", reading_id=1))
        # Camera time jumped at 28.3 (+0.3 camera_loss: camera_time_jumped).
        tracker.record_capture_message(
            {"error": read_error_message(BRIDGE_READ_DISCONTINUITY)}, at_t=28.3
        )

        # Run 5 at 30.0 (outage +1.7 s): clock changed at 30.4 (+0.4 camera_loss: clock_changed).
        tracker.record_start(30.0)
        tracker.record_decoder_result(30.0, _frame_result("accepted", reading_id=1))
        tracker.record_stop(30.4, reason="Clock changed. Check time synchronization and restart.")

        # Run 6 at 32.0 (outage +1.6 s): multiple_faces frame + immediate stop at same t (no double count).
        tracker.record_start(32.0)
        tracker.record_decoder_result(32.0, _frame_result("accepted", reading_id=1))
        tracker.record_decoder_result(32.3, _frame_result("multiple_faces", reading_id=1))
        tracker.record_stop(
            32.3,
            reason="Multiple faces detected. Paused for privacy. Restart only when alone.",
        )

        s = tracker.summary()
        _assert_partition_exact(self, s)
        self.assertEqual(s.run_count, 6)
        self.assertAlmostEqual(s.fresh_reading_seconds, 2.7, places=9)  # 2.0 + 0.4 + 0.3
        self.assertAlmostEqual(s.warmup_seconds, 0.6, places=9)
        self.assertAlmostEqual(s.camera_loss_seconds, 1.6, places=9)  # 0.2 + 0.7 + 0.3 + 0.4
        self.assertAlmostEqual(s.missed_detection_seconds, 0.0, places=9)
        self.assertAlmostEqual(s.active_seconds, 4.9, places=9)
        self.assertAlmostEqual(s.paused_between_runs_seconds, 12.4, places=9)
        self.assertAlmostEqual(s.outage_between_runs_seconds, 7.8 + 3.9 + 1.7 + 1.6, places=9)
        self.assertEqual(s.fresh_reading_updates, 7)  # 3 + 1 + 0 + 1 + 1 + 1
        self.assertEqual(s.missed_detection_events, 1)
        self.assertEqual(s.missed_detection_cause_counts, {"multiple_faces": 1})
        self.assertEqual(
            s.camera_loss_cause_counts,
            {
                "camera_disconnected": 1,
                "camera_stalled": 1,
                "camera_time_jumped": 1,
                "clock_changed": 1,
            },
        )

    def test_unavailable_causes_and_midstream_permission_revocation(self) -> None:
        env = make_host_environment(frozen=True)
        tracker = SessionQualityTracker()

        # 1. Offline preflight unavailable states (bridge missing, empty refresh, restart required).
        ctrl = CameraStatusController(env=env)
        self.assertEqual(
            tracker.record_camera_status(ctrl.apply_bridge_missing()), "camera_bridge_missing"
        )
        self.assertEqual(
            tracker.record_camera_status(ctrl.apply_refresh([], auth_code=BRIDGE_AUTH_AUTHORIZED)),
            "no_camera",
        )

        # 2. Prompt pending (0.0 -> 3.5) -> user denies (-2).
        tracker.record_start(0.0, permission_pending=True)
        tracker.record_capture_message(open_error_payload(BRIDGE_AUTH_DENIED, env=env), at_t=3.5)

        # 3. Restricted (-3) fails immediately after 0.4 s.
        tracker.record_start(10.0)
        tracker.record_capture_message(
            open_error_payload(BRIDGE_AUTH_RESTRICTED, env=env), at_t=10.4
        )

        # 4. Model unavailable after 0.25 s.
        tracker.record_start(15.0)
        tracker.record_capture_message(
            {"error": "Model unavailable. Check the local weights and config."}, at_t=15.25
        )

        # 5. Permission pending -> 45 s prompt timeout.
        tracker.record_start(20.0)
        tracker.record_capture_message({"permission": "pending"}, at_t=20.0)
        ctrl_to = CameraStatusController(env=env)
        ctrl_to.apply_refresh([("cam-1", "FaceTime HD")], auth_code=BRIDGE_AUTH_NOT_DETERMINED)
        ctrl_to.begin_start("cam-1")
        timeout_snap = ctrl_to.on_timeout()
        tracker.record_stop(65.0, reason=timeout_snap.note)

        # 6. Normal startup -> 45 s camera startup timeout.
        tracker.record_start(70.0)
        ctrl_to2 = CameraStatusController(env=env)
        ctrl_to2.apply_refresh([("cam-1", "FaceTime HD")], auth_code=BRIDGE_AUTH_AUTHORIZED)
        ctrl_to2.begin_start("cam-1")
        tracker.record_stop(115.0, reason=ctrl_to2.on_timeout().note)

        # 7. Capture process crash before first frame (unavailable) vs after first frame (camera_loss).
        tracker.record_start(120.0)
        tracker.record_stop(
            120.5, reason="Capture failed. Check camera access and local models, then refresh."
        )
        tracker.record_start(125.0)
        tracker.record_decoder_result(125.0, _frame_result("accepted", reading_id=1))
        tracker.record_stop(
            125.3, reason="Capture failed. Check camera access and local models, then refresh."
        )

        # 8. Mid-stream permission revocation via CameraStatusController snapshot.
        tracker.record_start(130.0)
        tracker.record_decoder_result(130.0, _frame_result("accepted", reading_id=1))
        ctrl_live = CameraStatusController(env=env)
        ctrl_live.apply_refresh([("cam-1", "FaceTime HD")], auth_code=BRIDGE_AUTH_AUTHORIZED)
        ctrl_live.begin_start("cam-1")
        _, revoked_snap = ctrl_live.apply_event(PermissionEvent.SYSTEM_SETTINGS_REVOKED)
        tracker.record_camera_status(revoked_snap, at_t=130.2)

        s = tracker.summary()
        _assert_partition_exact(self, s)
        self.assertAlmostEqual(
            s.unavailable_seconds, 3.5 + 0.4 + 0.25 + 45.0 + 45.0 + 0.5, places=9
        )
        self.assertAlmostEqual(s.camera_loss_seconds, 0.3 + 0.2, places=9)
        self.assertEqual(s.unavailable_cause_counts["camera_bridge_missing"], 1)
        self.assertEqual(s.unavailable_cause_counts["no_camera"], 1)
        self.assertEqual(s.unavailable_cause_counts["permission_pending"], 2)
        self.assertEqual(s.unavailable_cause_counts["permission_denied"], 1)
        self.assertEqual(s.unavailable_cause_counts["permission_restricted"], 1)
        self.assertEqual(s.unavailable_cause_counts["model_unavailable"], 1)
        self.assertEqual(s.unavailable_cause_counts["permission_timeout"], 1)
        self.assertEqual(s.unavailable_cause_counts["startup_timeout"], 1)
        self.assertEqual(s.unavailable_cause_counts["capture_failed"], 1)
        self.assertEqual(
            s.camera_loss_cause_counts,
            {"capture_failed": 1, "camera_permission_revoked": 1},
        )


class OverlapTests(TestCase):
    """A busy window can handle a message after the next frame was captured. No moment counts twice."""

    def test_frames_older_than_the_last_message_add_no_time(self) -> None:
        for name, handled, frames in [
            ("prompt handled late", 103.0, (102.5, 102.9, 103.3, 103.7)),
            ("frame from before Start", None, (99.6, 100.0, 100.4, 100.8)),
            ("missing frames across the overlap", 103.0, (102.5, 103.3, 103.7)),
        ]:
            with self.subTest(name):
                tracker = SessionQualityTracker()
                tracker.record_start(100.0, permission_pending=handled is not None)
                if handled is not None:
                    tracker.record_permission_pending(handled)
                for t in frames:
                    tracker.record_decoder_result(t, _frame_result("collecting"))
                self.assertAlmostEqual(tracker.summary(at_t=frames[-1] + 0.2).active_seconds, frames[-1] - 99.8, places=9)
                tracker.record_stop(frames[-1] + 0.3)
                s = tracker.summary()
                _assert_partition_exact(self, s)
                self.assertAlmostEqual(s.active_seconds, frames[-1] - 99.7, places=9)
                self.assertAlmostEqual(s.unavailable_seconds, handled - 100 if handled else 0, places=9)
                self.assertAlmostEqual(s.lost_frame_seconds, 0.3 if len(frames) == 3 else 0, places=9)
                self.assertEqual(s.non_monotonic_events, 0)  # The frames themselves were in order.


class ResetAndIsolationTests(TestCase):
    def test_reset_wipes_all_state_and_allows_earlier_timestamps_without_bleedover(self) -> None:
        tracker = SessionQualityTracker()
        tracker.record_start(500.0, permission_pending=True)
        tracker.record_decoder_result(501.0, _frame_result("collecting", reading_id=0))
        tracker.record_decoder_result(501.5, _frame_result("accepted", reading_id=1))
        tracker.record_decoder_result(502.0, _frame_result("face", reading_id=1))
        tracker.record_decoder_result(502.4, _frame_result("weak_peak", reading_id=2))
        tracker.record_decoder_result(503.2, _frame_result("frozen", reading_id=2))
        tracker.record_stop(503.5, reason="Camera stalled. Restart for a fresh 20-second window.")

        before = tracker.summary()
        self.assertGreater(before.active_seconds, 3.0)
        self.assertEqual(before.run_count, 1)

        # Reset (Dashboard.reset / hide / minimize / close).
        tracker.reset()
        empty = tracker.summary()
        _assert_partition_exact(self, empty)
        self.assertEqual(empty.active_seconds, 0.0)
        self.assertEqual(empty.fresh_reading_seconds, 0.0)
        self.assertEqual(empty.warmup_seconds, 0.0)
        self.assertEqual(empty.camera_loss_seconds, 0.0)
        self.assertEqual(empty.missed_detection_seconds, 0.0)
        self.assertEqual(empty.lost_frame_seconds, 0.0)
        self.assertEqual(empty.quality_abstention_seconds, 0.0)
        self.assertEqual(empty.unavailable_seconds, 0.0)
        self.assertEqual(empty.paused_between_runs_seconds, 0.0)
        self.assertEqual(empty.outage_between_runs_seconds, 0.0)
        self.assertEqual(empty.run_count, 0)
        self.assertEqual(empty.frame_count, 0)
        self.assertEqual(empty.fresh_reading_updates, 0)
        self.assertEqual(empty.abstained_window_updates, 0)
        self.assertEqual(empty.warmup_episodes, 0)
        self.assertEqual(empty.estimated_dropped_frames, 0)
        self.assertEqual(empty.camera_loss_cause_counts, {})
        self.assertEqual(empty.missed_detection_cause_counts, {})
        self.assertEqual(empty.lost_frame_cause_counts, {})
        self.assertEqual(empty.quality_abstention_cause_counts, {})
        self.assertEqual(empty.unavailable_cause_counts, {})

        # New session starting at an EARLIER monotonic timestamp (t=5.0) and reading_id=1.
        tracker.record_start(5.0)
        tracker.record_decoder_result(5.0, _frame_result("accepted", reading_id=1))
        tracker.record_decoder_result(5.4, _frame_result("accepted", reading_id=1))
        tracker.record_stop(5.7)

        after = tracker.summary()
        _assert_partition_exact(self, after)
        self.assertAlmostEqual(after.active_seconds, 0.7, places=9)
        self.assertAlmostEqual(after.fresh_reading_seconds, 0.7, places=9)
        self.assertEqual(after.run_count, 1)
        self.assertEqual(after.fresh_reading_updates, 1)
        self.assertEqual(after.paused_between_runs_seconds, 0.0)
        self.assertEqual(after.outage_between_runs_seconds, 0.0)

    def test_mid_run_decoder_reset_and_summarize_events_with_reset(self) -> None:
        events = [
            {"kind": "start", "t": 10.0},
            {"kind": "frame", "t": 10.0, "result": _frame_result("accepted", reading_id=1)},
            {"kind": "frame", "t": 10.4, "result": _frame_result("accepted", reading_id=1)},
            {"kind": "reset"},
            # Everything before reset is discarded; post-reset run includes mid-run decoder reset (id -> 0).
            {"kind": "start", "t": 1.0},
            {"kind": "frame", "t": 1.0, "result": _frame_result("accepted", reading_id=5)},
            {"kind": "frame", "t": 1.4, "result": _frame_result("collecting", reading_id=0)},
            {"kind": "frame", "t": 1.9, "result": _frame_result("accepted", reading_id=1)},
            {"kind": "stop", "t": 2.2},
        ]
        s = summarize_events(events)
        _assert_partition_exact(self, s)
        self.assertAlmostEqual(s.active_seconds, 1.2, places=9)
        self.assertAlmostEqual(s.fresh_reading_seconds, 0.7, places=9)  # 0.4 + 0.3
        self.assertAlmostEqual(s.warmup_seconds, 0.5, places=9)
        self.assertEqual(s.run_count, 1)
        self.assertEqual(s.fresh_reading_updates, 2)  # id=5 then id=1 after decoder reset


class PrivacyAndEdgeCaseTests(TestCase):
    def test_privacy_canary_no_frames_ids_bpm_or_timestamps_in_summary_or_post_reset_state(self) -> None:
        tracker = SessionQualityTracker()
        ctrl = CameraStatusController(
            env=make_host_environment(frozen=False, host_app_name="SecretHostApp99")
        )
        ctrl.apply_refresh([("SECRET-CAM-UID-001", "Owner Private Webcam")], auth_code=BRIDGE_AUTH_DENIED)
        tracker.record_camera_status(ctrl.snapshot())

        tracker.record_start(1700001234.5)
        tracker.record_capture_message(
            {
                "time": 1700001234.5,
                "w": 640,
                "h": 480,
                "pixels": b"FRAME_CANARY_BYTES_9999",
                "uid": "SECRET-CAM-UID-001",
                "result": {
                    "reading_id": 98765,
                    "bpm": 73.4567,
                    "status": "accepted",
                    "window_start": 1700001214.5,
                    "window_end": 1700001234.5,
                    "bpm_axis": [73.4567],
                    "scores": [0.98765],
                    "rois": [[11, 22, 33, 44]],
                    "trace": [123.456],
                },
            }
        )
        tracker.record_capture_message(
            {
                "time": 1700001234.8,
                "result": {
                    "reading_id": 98766,
                    "bpm": 74.1234,
                    "status": "LEAK_STATUS_CANARY_XYZ",
                    "window_start": 1700001214.8,
                    "window_end": 1700001234.8,
                },
            }
        )
        tracker.record_stop(1700001235.0, reason="LEAK_ERROR_CANARY_XYZ")

        summary = tracker.summary()
        payload = summary.to_dict()
        serialized = repr(summary) + "\n" + repr(payload)

        forbidden_substrings = (
            "FRAME_CANARY",
            "SECRET-CAM-UID",
            "Owner Private Webcam",
            "SecretHostApp99",
            "73.4567",
            "74.1234",
            "98765",
            "98766",
            "1700001234",
            "1700001214",
            "1700001235",
            "0.98765",
            "123.456",
            "LEAK_STATUS_CANARY",
            "LEAK_ERROR_CANARY",
        )
        for token in forbidden_substrings:
            self.assertNotIn(token, serialized, f"Sensitive canary leaked into summary: {token}")

        forbidden_keys = {
            "pixels",
            "frame",
            "frames",
            "image",
            "rois",
            "trace",
            "scores",
            "bpm",
            "bpm_axis",
            "uid",
            "device_id",
            "camera_id",
            "reading_id",
            "user_id",
            "name",
            "host_app_name",
            "time",
            "timestamp",
            "timestamp_utc",
            "window_start",
            "window_end",
            "observed",
        }
        self.assertTrue(forbidden_keys.isdisjoint(payload.keys()))

        # After reset, not even transient monotonic cursors remain in tracker state.
        tracker.reset()
        tracker_repr = repr(vars(tracker))
        for token in forbidden_substrings:
            self.assertNotIn(token, tracker_repr)

    def test_non_monotonic_nan_boundaries_and_readonly_projection(self) -> None:
        tracker = SessionQualityTracker()
        tracker.record_start(10.0)
        tracker.record_decoder_result(10.0, _frame_result("accepted", reading_id=1))
        # Exact 0.55 s step is NOT a gap.
        tracker.record_decoder_result(10.55, _frame_result("accepted", reading_id=1))
        # Read-only projection at 10.85 must NOT mutate tracker.
        proj = tracker.summary(at_t=10.85)
        self.assertAlmostEqual(proj.fresh_reading_seconds, 0.85, places=9)
        self.assertAlmostEqual(tracker.summary().fresh_reading_seconds, 0.55, places=9)

        # Duplicate and backward timestamps must not subtract time or crash.
        tracker.record_decoder_result(10.55, _frame_result("accepted", reading_id=1))
        tracker.record_decoder_result(9.0, _frame_result("accepted", reading_id=1))
        tracker.record_decoder_result(float("nan"), _frame_result("accepted", reading_id=1))
        tracker.record_decoder_result(float("inf"), _frame_result("accepted", reading_id=1))

        # Step of 0.551 s (> 0.55) IS a gap.
        tracker.record_decoder_result(11.101, _frame_result("collecting", reading_id=1))
        tracker.record_stop(11.301)

        s = tracker.summary()
        _assert_partition_exact(self, s)
        self.assertAlmostEqual(s.fresh_reading_seconds, 0.55, places=9)
        self.assertAlmostEqual(s.lost_frame_seconds, 0.551, places=9)
        self.assertAlmostEqual(s.warmup_seconds, 0.2, places=9)
        self.assertEqual(s.non_monotonic_events, 4)

        # Mutating to_dict() output must not mutate tracker internals.
        d = s.to_dict()
        d["lost_frame_cause_counts"]["gap"] = 999
        self.assertNotEqual(tracker.summary().lost_frame_cause_counts["gap"], 999)

        # Invalid configuration fails fast.
        with self.assertRaises(ValueError):
            SessionQualityTracker(max_frame_gap=0.0)
        with self.assertRaises(ValueError):
            SessionQualityTracker(max_fresh_age=math.nan)
        with self.assertRaises(ValueError):
            SessionQualityTracker(nominal_fps=-30.0)

    def test_startup_waits_aborted_starts_and_clean_stop_after_gap(self) -> None:
        # 1. Pre-first-frame startup wait merges into one warmup episode when collecting starts.
        tracker = SessionQualityTracker()
        tracker.record_start(0.0)
        # Read-only projection before first frame reports warmup without mutating.
        pre_proj = tracker.summary(at_t=0.2)
        self.assertAlmostEqual(pre_proj.warmup_seconds, 0.2, places=9)
        self.assertEqual(pre_proj.warmup_episodes, 1)
        self.assertEqual(tracker.summary().warmup_seconds, 0.0)

        tracker.record_decoder_result(0.3, _frame_result("collecting", reading_id=0))
        tracker.record_decoder_result(0.7, _frame_result("accepted", reading_id=1))
        # Clean stop 0.9 s (> 0.55 s) after last frame must count as lost_frames gap, not fresh!
        tracker.record_stop(1.6)
        s = tracker.summary()
        _assert_partition_exact(self, s)
        self.assertAlmostEqual(s.warmup_seconds, 0.7, places=9)
        self.assertEqual(s.warmup_episodes, 1)
        self.assertAlmostEqual(s.fresh_reading_seconds, 0.0, places=9)
        self.assertAlmostEqual(s.lost_frame_seconds, 0.9, places=9)
        self.assertEqual(s.lost_frame_cause_counts, {"gap": 1})

        # 2. Aborted startup before first frame (non-pending -> warmup; pending -> unavailable).
        t2 = SessionQualityTracker()
        t2.record_start(10.0)
        t2.record_stop(11.2)
        t2.record_start(20.0, permission_pending=True)
        pend_proj = t2.summary(at_t=20.6)
        self.assertAlmostEqual(pend_proj.unavailable_seconds, 0.6, places=9)
        t2.record_stop(21.5)
        s2 = t2.summary()
        _assert_partition_exact(self, s2)
        self.assertAlmostEqual(s2.warmup_seconds, 1.2, places=9)
        self.assertAlmostEqual(s2.unavailable_seconds, 1.5, places=9)
        self.assertAlmostEqual(s2.paused_between_runs_seconds, 8.8, places=9)

    def test_raw_capture_message_replay_multi_abstention_and_projection_boundaries(self) -> None:
        raw_stream = [
            {"permission": "pending", "time": 0.0},
            {"time": 1.0, "w": 640, "h": 480, "result": _frame_result("collecting", reading_id=0)},
            {"time": 1.5, "w": 640, "h": 480, "result": _frame_result("motion", reading_id=0)},
            {"time": 1.8, "w": 640, "h": 480, "result": _frame_result("color_jump", reading_id=1)},
            {"time": 2.2, "w": 640, "h": 480, "result": _frame_result("competing_peak", reading_id=2)},
            {"time": 2.6, "w": 640, "h": 480, "result": _frame_result("low_fps", reading_id=3)},
            {"time": 3.0, "w": 640, "h": 480, "result": _frame_result("short", reading_id=4)},
            {"error": "Frame gap. Restart for a fresh 20-second window.", "time": 3.7},
        ]
        s = summarize_events(raw_stream)
        _assert_partition_exact(self, s)
        self.assertAlmostEqual(s.active_seconds, 3.7, places=9)
        self.assertAlmostEqual(s.unavailable_seconds, 1.0, places=9)
        self.assertAlmostEqual(s.warmup_seconds, 0.5, places=9)
        self.assertAlmostEqual(s.quality_abstention_seconds, 1.1, places=9)  # 0.3 + 0.4 + 0.4
        self.assertAlmostEqual(s.lost_frame_seconds, 1.1, places=9)  # 0.4 (low_fps) + 0.7 (gap stop)
        self.assertEqual(s.abstained_window_updates, 2)  # ids 1 and 2
        self.assertEqual(
            s.quality_abstention_cause_counts,
            {"motion": 1, "color_jump": 1, "competing_peak": 1},
        )
        self.assertEqual(
            s.lost_frame_cause_counts,
            {"low_fps": 1, "short": 1, "gap": 1},
        )

        # Projection across max_fresh_age and max_frame_gap leaves tracker unmutated.
        tr = SessionQualityTracker()
        tr.record_decoder_result(0.0, _frame_result("accepted", reading_id=1))
        tr.record_decoder_result(0.5, _frame_result("accepted", reading_id=1))
        tr.record_decoder_result(1.0, _frame_result("accepted", reading_id=1))
        tr.record_decoder_result(1.4, _frame_result("accepted", reading_id=1))  # age = 1.4
        proj_stale = tr.summary(at_t=1.8)  # dt=0.4 <= 0.55 -> +0.2 fresh, +0.2 stale
        _assert_partition_exact(self, proj_stale)
        self.assertAlmostEqual(proj_stale.fresh_reading_seconds, 1.6, places=9)
        self.assertAlmostEqual(proj_stale.quality_abstention_seconds, 0.2, places=9)
        proj_gap = tr.summary(at_t=2.2)  # dt=0.8 > 0.55 -> +0.8 lost_frames gap
        _assert_partition_exact(self, proj_gap)
        self.assertAlmostEqual(proj_gap.fresh_reading_seconds, 1.4, places=9)
        self.assertAlmostEqual(proj_gap.lost_frame_seconds, 0.8, places=9)
        # Tracker state remains untouched at t=1.4.
        base = tr.summary()
        self.assertAlmostEqual(base.fresh_reading_seconds, 1.4, places=9)
        self.assertAlmostEqual(base.quality_abstention_seconds, 0.0, places=9)
        self.assertAlmostEqual(base.lost_frame_seconds, 0.0, places=9)
