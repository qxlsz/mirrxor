"""Tests and single-fault contract mutations for watch_reference/dryrun.py.

Exercises both the original WatchReference baseline (2475354 / worktree) and the
replacement WatchReference (1b9a41d) against Mac v2 (77ecb4a) from local Git
objects, keeping both comparisons distinct. Proves version provenance, read-only
tree invariance, desk cancellation after stop and timeout, and negative control
("can the test fail?") across 8 Swift + 6 Mac v2 single-fault mutations.
"""

import builtins
import hashlib
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

WATCH_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WATCH_ROOT))
import dryrun  # noqa: E402

ORIGINAL_WATCH_REF = "2475354"
REPLACEMENT_WATCH_REF = "1b9a41d"


def _snapshot_tree(root):
    root = pathlib.Path(root)
    snap = {}
    for p in sorted(root.rglob("*")):
        if "__pycache__" in p.parts:
            continue
        if p.is_file():
            snap[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return snap


def _swap_once(path, old, new):
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise AssertionError(f"Expected 1 occurrence of {old!r} in {path.name}, found {text.count(old)}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _extract_mac_v2(dest, mac_ref=dryrun.DEFAULT_MAC_REF):
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for fname in dryrun.MAC_APP_FILES:
        raw = subprocess.check_output(
            ["git", "-C", str(WATCH_ROOT), "show", f"{mac_ref}:mac_app/{fname}"],
            timeout=15,
        )
        (dest / fname).write_bytes(raw)
    return dest


def _extract_watch_ref(dest, watch_ref):
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for fname in dryrun.WATCH_EXTRACT_FILES:
        raw = subprocess.check_output(
            ["git", "-C", str(WATCH_ROOT), "show", f"{watch_ref}:watch_reference/{fname}"],
            timeout=15,
        )
        (dest / fname).write_bytes(raw)
    return dest


class DryrunPrerequisiteTests(unittest.TestCase):
    def test_missing_cryptography_returns_exit_2_with_diagnostic(self):
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "cryptography":
                raise ImportError("No module named 'cryptography'")
            return real_import(name, *args, **kwargs)

        with mock.patch.object(builtins, "__import__", side_effect=fake_import):
            res = dryrun.run_rehearsal(root=WATCH_ROOT)
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 2)
        deps = [item["dependency"] for item in res["prerequisites_missing"]]
        self.assertIn("cryptography>=42", deps)
        report = dryrun.format_report(res)
        self.assertIn("BLOCKED (exit 2", report)
        self.assertIn("cryptography>=42", report)

    def test_missing_mac_ref_returns_exit_2(self):
        res = dryrun.run_rehearsal(root=WATCH_ROOT, mac_ref="0000000000000000000000000000000000000000")
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 2)
        self.assertTrue(any("git ref" in m["dependency"] for m in res["prerequisites_missing"]))

    def test_missing_watch_ref_returns_exit_2(self):
        res = dryrun.run_rehearsal(root=WATCH_ROOT, watch_ref="0000000000000000000000000000000000000000")
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 2)
        self.assertTrue(any("git ref" in m["dependency"] for m in res["prerequisites_missing"]))


@unittest.skipUnless(
    dryrun._check_prerequisites(WATCH_ROOT, dryrun.DEFAULT_MAC_REF, watch_ref=REPLACEMENT_WATCH_REF)[0] == []
    and dryrun._check_prerequisites(WATCH_ROOT, dryrun.DEFAULT_MAC_REF, watch_ref=ORIGINAL_WATCH_REF)[0] == [],
    "Requires macOS swiftc, git refs 2475354, 1b9a41d, 77ecb4a, and cryptography>=42",
)
class DryrunContractAndMutationTests(unittest.TestCase):
    def test_replacement_1b9a41d_passes_all_13_checks_with_provenance(self):
        before = _snapshot_tree(WATCH_ROOT)
        res = dryrun.run_rehearsal(
            root=WATCH_ROOT,
            mac_ref=dryrun.DEFAULT_MAC_REF,
            watch_ref=REPLACEMENT_WATCH_REF,
        )
        after = _snapshot_tree(WATCH_ROOT)
        self.assertEqual(before, after, "Rehearsal modified files under watch_reference/")
        self.assertTrue(res["ok"], dryrun.format_report(res))
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(len(res["checks"]), 13)
        self.assertTrue(all(c["ok"] for c in res["checks"]))

        # Verify version provenance
        prov = res["provenance"]
        self.assertEqual(prov["watch_source"], f"git:{REPLACEMENT_WATCH_REF}")
        self.assertTrue(prov["watch_commit"].startswith(REPLACEMENT_WATCH_REF))
        self.assertEqual(prov["mac_source"], f"git:{dryrun.DEFAULT_MAC_REF}")
        self.assertTrue(prov["mac_commit"].startswith(dryrun.DEFAULT_MAC_REF))
        self.assertEqual(
            prov["watch_files_sha256"]["watch_reference/watch_relay.py"],
            prov["mac_files_sha256"]["mac_app/watch_relay.py"],
        )

        # Verify key observed contract invariants + desk cancellation
        by_id = {c["id"]: c["observed"] for c in res["checks"]}
        self.assertTrue(by_id["mac_v2_receiver_parity"]["watch_relay_identical"])
        self.assertEqual(by_id["pairing_uri_validation"]["valid_accepted"], 4)
        self.assertEqual(by_id["pairing_uri_validation"]["invalid_rejected"], 15)
        self.assertEqual(by_id["wrong_tls_pin"]["relay_status"], "Connection failed. Pair again.")
        self.assertEqual(by_id["wrong_bearer_token"]["relay_status"], "Disconnected. Pair again.")
        self.assertEqual(by_id["wrong_bearer_token"]["receiver_status_after_reject"], "waiting")
        self.assertEqual(by_id["first_provisional_comparison_workout"]["cam_minus_watch"], "+1.5")
        self.assertIn("Stale", by_id["stale_freshness_and_historical_match"]["delayed_match_status"])
        self.assertIn("Historical pair", by_id["stale_freshness_and_historical_match"]["delayed_match_note"])
        self.assertIn("Stale", by_id["stale_freshness_and_historical_match"]["aged_at_18s"])
        self.assertEqual(by_id["csv_fallback_and_private_export"]["export_mode"], "0o600")

        desk = by_id["desk_cancellation_stop_and_timeout"]
        self.assertEqual(desk["auth_requests_after_rapid_stop"], 0)
        self.assertEqual(desk["query_starts_after_stop_on_ok"], 0)
        self.assertEqual(desk["desk_provisional_stats"], [1, 1.5, 1.5])
        self.assertEqual(desk["post_stop_leaked_readings"], 0)
        self.assertFalse(desk["post_timeout_relay_active"])
        self.assertEqual(desk["post_timeout_relay_sent"], 0)
        self.assertEqual(desk["post_timeout_leaked_readings"], 0)

        report = dryrun.format_report(res, show_guide=True)
        self.assertIn("13/13 scenarios passed, 0 failed", report)
        self.assertIn("Provenance:", report)
        self.assertIn("First-installation diagnostics guide:", report)

    def test_original_2475354_distinct_from_1b9a41d_on_desk_cancellation(self):
        """Original 2475354 passes the 12 core checks but distinctly fails desk stop/timeout cancellation."""
        res_orig = dryrun.run_rehearsal(
            root=WATCH_ROOT,
            mac_ref=dryrun.DEFAULT_MAC_REF,
            watch_ref=ORIGINAL_WATCH_REF,
        )
        self.assertTrue(res_orig["provenance"]["watch_commit"].startswith(ORIGINAL_WATCH_REF))
        self.assertEqual(len(res_orig["checks"]), 13)

        by_check = {c["id"]: c for c in res_orig["checks"]}
        # Original 12 pairing checks still pass on 2475354
        for cid, chk in by_check.items():
            if cid != "desk_cancellation_stop_and_timeout":
                self.assertTrue(chk["ok"], f"Unexpected failure on original 2475354 for {cid}: {chk['failures']}")

        # Desk cancellation distinctly catches all 3 pre-fix leaks on 2475354
        desk_chk = by_check["desk_cancellation_stop_and_timeout"]
        self.assertFalse(desk_chk["ok"], "Expected original 2475354 to fail desk cancellation check")
        self.assertEqual(res_orig["exit_code"], 1)
        obs = desk_chk["observed"]
        self.assertEqual(obs["auth_requests_after_rapid_stop"], 1)
        self.assertEqual(obs["query_starts_after_stop_on_ok"], 1)
        self.assertEqual(obs["post_timeout_leaked_readings"], 1)
        self.assertTrue(obs["post_timeout_relay_active"])

        # Provenance distinguishes Relay.swift hash between 2475354 and 1b9a41d
        res_rep = dryrun.run_rehearsal(
            root=WATCH_ROOT,
            mac_ref=dryrun.DEFAULT_MAC_REF,
            watch_ref=REPLACEMENT_WATCH_REF,
            only="mac_v2_receiver_parity",
        )
        self.assertNotEqual(
            res_orig["provenance"]["watch_files_sha256"]["watch_reference/Relay.swift"],
            res_rep["provenance"]["watch_files_sha256"]["watch_reference/Relay.swift"],
        )

    def test_replacement_1b9a41d_swift_mutations_caught(self):
        mutations = [
            (
                "pairing_accepts_public_ip",
                "Pairing.swift",
                "octets[0] == 10 ||",
                "octets[0] == 8 || octets[0] == 10 ||",
                "pairing_uri_validation",
            ),
            (
                "pairing_skips_tls_pin",
                "Pairing.swift",
                'complete(digest.map { String(format: "%02x", $0) }.joined() == pin)',
                "complete(true)",
                "wrong_tls_pin",
            ),
            (
                "workout_wire_wrong_json_key",
                "WorkoutWire.swift",
                r'Data("{\"timestamp_utc\":\"\(timestamp)\",\"bpm\":\(bpm)}\n".utf8)',
                r'Data("{\"timestamp\":\"\(timestamp)\",\"bpm\":\(bpm)}\n".utf8)',
                "first_provisional_comparison_workout",
            ),
            (
                "reference_drops_watch_product_check",
                "Reference.swift",
                'product?.range(of: #"^Watch[0-9]+,[0-9]+$"#, options: .regularExpression) != nil',
                "true",
                "malformed_frame_and_invalid_bpm",
            ),
            (
                "reference_wrong_csv_header",
                "Reference.swift",
                'static let header = "timestamp_utc,bpm"',
                'static let header = "time,bpm"',
                "csv_fallback_and_private_export",
            ),
            (
                "desk_drops_pre_auth_cancel_guard",
                "Relay.swift",
                "        task = Task {\n            guard !Task.isCancelled else { return }\n            let store = HKHealthStore()",
                "        task = Task {\n            let store = HKHealthStore()",
                "desk_cancellation_stop_and_timeout",
            ),
            (
                "desk_drops_pre_query_cancel_guard",
                "Relay.swift",
                "        task = Task {\n            guard !Task.isCancelled, connection === client else { return }\n            do {",
                "        task = Task {\n            do {",
                "desk_cancellation_stop_and_timeout",
            ),
            (
                "desk_drops_in_loop_timeout_guard",
                "Relay.swift",
                '                    guard now.timeIntervalSince(lastResponse) < 20 else {\n                        stop("Connection timed out. Pair again."); return\n                    }',
                "                    // timeout guard removed",
                "desk_cancellation_stop_and_timeout",
            ),
        ]
        with tempfile.TemporaryDirectory(prefix="dryrun_swift_mut_") as tmp:
            mac_dir = _extract_mac_v2(pathlib.Path(tmp) / "mac_v2")
            for name, filename, old, new, target_check in mutations:
                with self.subTest(mutation=name):
                    copy_root = _extract_watch_ref(pathlib.Path(tmp) / name, REPLACEMENT_WATCH_REF)
                    _swap_once(copy_root / filename, old, new)
                    res = dryrun.run_rehearsal(
                        root=copy_root,
                        mac_override_dir=mac_dir,
                        only=target_check,
                    )
                    self.assertFalse(res["ok"], f"Swift mutation {name} was not caught")
                    self.assertEqual(res["exit_code"], 1)
                    self.assertEqual(res["checks"][0]["id"], target_check)
                    self.assertFalse(res["checks"][0]["ok"])
                    self.assertTrue(res["checks"][0]["failures"])

    def test_replacement_1b9a41d_mac_v2_mutations_caught(self):
        mutations = [
            (
                "watch_relay_drift",
                "watch_relay.py",
                "_LAN = ",
                "# drifted\n_LAN = ",
                "mac_v2_receiver_parity",
            ),
            (
                "watch_relay_skips_token_auth",
                "watch_relay.py",
                'if not hmac.compare_digest(stream.readline(64), (token + "\\n").encode()):',
                "if not stream.readline(64):",
                "wrong_bearer_token",
            ),
            (
                "app_skips_future_clock_guard",
                "app.py",
                "if t > now:",
                "if False:",
                "future_clock_skew",
            ),
            (
                "app_hides_stale_label",
                "app.py",
                'freshness = "Stale" if age > 15 else "Latest sample"',
                'freshness = "Latest sample"',
                "stale_freshness_and_historical_match",
            ),
            (
                "app_drops_frozen_invalidation",
                "app.py",
                'if r["status"] in ("frozen", "repeated_frame", "gap"):',
                'if r["status"] in ("repeated_frame", "gap"):',
                "timing_and_abstention_boundaries",
            ),
            (
                "session_widens_max_lag",
                "session.py",
                "MAX_LAG = 1.6",
                "MAX_LAG = 10.0",
                "timing_and_abstention_boundaries",
            ),
        ]
        with tempfile.TemporaryDirectory(prefix="dryrun_mac_mut_") as tmp:
            for name, filename, old, new, target_check in mutations:
                with self.subTest(mutation=name):
                    mac_dir = _extract_mac_v2(pathlib.Path(tmp) / name)
                    _swap_once(mac_dir / filename, old, new)
                    res = dryrun.run_rehearsal(
                        root=WATCH_ROOT,
                        watch_ref=REPLACEMENT_WATCH_REF,
                        mac_override_dir=mac_dir,
                        only=target_check,
                    )
                    self.assertFalse(res["ok"], f"Mac v2 mutation {name} was not caught")
                    self.assertEqual(res["exit_code"], 1)
                    self.assertEqual(res["checks"][0]["id"], target_check)
                    self.assertFalse(res["checks"][0]["ok"])
                    self.assertTrue(res["checks"][0]["failures"])


if __name__ == "__main__":
    unittest.main()
