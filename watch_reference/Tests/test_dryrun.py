"""Tests and single-fault contract mutations for watch_reference/dryrun.py.

Exercises the combined WatchReference companion (three-way source attribution,
CSV cancellation/revocation, desk stop/timeout, fast refusal & expired-link
recovery) against Pulse v3 (db59867) + multi-LAN receiver (63ec546) extracted
from local Git objects into isolated temporary directories over loopback only.

Proves version provenance, read-only tree invariance, and negative control
("can the test fail?") across 11 Swift + 7 Mac v3/multi-LAN mutations.
"""

import builtins
import hashlib
import pathlib
import shutil
import sys
import tempfile
import unittest
from unittest import mock

WATCH_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WATCH_ROOT))
import dryrun  # noqa: E402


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


def _copy_watch_worktree(dest):
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for fname in dryrun.WATCH_EXTRACT_FILES:
        shutil.copy2(WATCH_ROOT / fname, dest / fname)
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
        res = dryrun.run_rehearsal(
            root=WATCH_ROOT,
            mac_ref="0000000000000000000000000000000000000000",
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 2)
        self.assertTrue(any("git ref" in m["dependency"] for m in res["prerequisites_missing"]))

    def test_missing_mac_lan_ref_returns_exit_2(self):
        res = dryrun.run_rehearsal(
            root=WATCH_ROOT,
            mac_lan_ref="0000000000000000000000000000000000000000",
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 2)
        self.assertTrue(any("git ref" in m["dependency"] for m in res["prerequisites_missing"]))

    def test_missing_watch_ref_returns_exit_2(self):
        res = dryrun.run_rehearsal(
            root=WATCH_ROOT,
            watch_ref="0000000000000000000000000000000000000000",
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 2)
        self.assertTrue(any("git ref" in m["dependency"] for m in res["prerequisites_missing"]))


@unittest.skipUnless(
    dryrun._check_prerequisites(
        WATCH_ROOT, dryrun.DEFAULT_MAC_REF, mac_lan_ref=dryrun.DEFAULT_MAC_LAN_REF
    )[0] == [],
    "Requires macOS swiftc, git refs db59867 and 63ec546, and cryptography>=42",
)
class DryrunContractAndMutationTests(unittest.TestCase):
    def test_combined_watch_and_mac_v3_multi_lan_passes_all_14_checks_with_provenance(self):
        before = _snapshot_tree(WATCH_ROOT)
        res = dryrun.run_rehearsal(
            root=WATCH_ROOT,
            mac_ref=dryrun.DEFAULT_MAC_REF,
            mac_lan_ref=dryrun.DEFAULT_MAC_LAN_REF,
        )
        after = _snapshot_tree(WATCH_ROOT)
        self.assertEqual(before, after, "Rehearsal modified files under watch_reference/")
        self.assertTrue(res["ok"], dryrun.format_report(res))
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(len(res["checks"]), 14)
        self.assertTrue(all(c["ok"] for c in res["checks"]))

        prov = res["provenance"]
        self.assertTrue(prov["mac_commit"].startswith("db59867"))
        self.assertTrue(prov["mac_lan_commit"].startswith("63ec546"))
        self.assertEqual(len(prov["mac_commit"]), 40)
        self.assertEqual(len(prov["mac_lan_commit"]), 40)
        self.assertIn("mac_app/lan.py", prov["mac_files_sha256"])
        self.assertIn("mac_app/watch_relay.py", prov["mac_files_sha256"])
        self.assertIn("watch_reference/Relay.swift", prov["watch_files_sha256"])

        by_id = {c["id"]: c for c in res["checks"]}
        self.assertEqual(by_id["mac_v3_receiver_parity_and_multi_lan"]["observed"]["usb_en5_only_candidates"], ["en5"])
        self.assertLess(by_id["expired_refused_reused_link_recovery"]["observed"]["refused_consumed_s"], 1.0)
        self.assertLess(by_id["expired_refused_reused_link_recovery"]["observed"]["reused_local_s"], 0.2)
        self.assertTrue(by_id["expired_refused_reused_link_recovery"]["observed"]["recovery_active"])
        self.assertEqual(by_id["excluded_external_sensor_and_source_attribution"]["observed"]["desk_received_bpms"], [72.5])
        self.assertEqual(by_id["csv_preview_cancellation_and_revocation"]["observed"]["temp_files_created"], 0)

    def test_swift_contract_mutations_all_caught(self):
        mutations = [
            (
                "pairing_allows_public_ip",
                "Pairing.swift",
                "octets[0] == 10 ||",
                "octets[0] == 8 || octets[0] == 10 ||",
                "pairing_uri_validation",
            ),
            (
                "pairing_bypasses_tls_pin",
                "Pairing.swift",
                'complete(digest.map { String(format: "%02x", $0) }.joined() == pin)',
                "complete(true)",
                "wrong_tls_pin",
            ),
            (
                "workout_wire_key_mismatch",
                "WorkoutWire.swift",
                r'Data("{\"timestamp_utc\":\"\(timestamp)\",\"bpm\":\(bpm)}\n".utf8)',
                r'Data("{\"timestamp\":\"\(timestamp)\",\"bpm\":\(bpm)}\n".utf8)',
                "first_provisional_comparison_workout",
            ),
            (
                "reference_skips_non_wrist_sensor_veto",
                "Reference.swift",
                "if let loc = sensorLocation, loc != 2 && loc != 0 {",
                "if false, let loc = sensorLocation, loc != 2 && loc != 0 {",
                "excluded_external_sensor_and_source_attribution",
            ),
            (
                "reference_drops_missing_device_unknown_gate",
                "Reference.swift",
                "return .unknown(.missingOrPartialDevice)",
                "return .eligible",
                "excluded_external_sensor_and_source_attribution",
            ),
            (
                "reference_csv_header_drift",
                "Reference.swift",
                'static let header = "timestamp_utc,bpm"',
                'static let header = "time,bpm"',
                "csv_fallback_and_private_export",
            ),
            (
                "csv_drops_background_clear",
                "HealthReader.swift",
                "    func handleBackground() {\n        clear()\n    }",
                "    func handleBackground() {\n    }",
                "csv_preview_cancellation_and_revocation",
            ),
            (
                "relay_reintroduces_refusal_stall",
                "Relay.swift",
                "        case .posix(.ECONNREFUSED):\n            return .refused",
                "        case .posix(.ECONNREFUSED):\n            return .transient",
                "expired_refused_reused_link_recovery",
            ),
            (
                "relay_skips_local_reuse_check",
                "Relay.swift",
                "        if usedLinks.contains(fingerprint) {",
                "        if false && usedLinks.contains(fingerprint) {",
                "expired_refused_reused_link_recovery",
            ),
            (
                "desk_drops_pre_auth_cancel_guard",
                "Relay.swift",
                "        task = Task {\n            guard !Task.isCancelled else { return }\n            let store = HKHealthStore()",
                "        task = Task {\n            let store = HKHealthStore()",
                "desk_cancellation_stop_and_timeout",
            ),
            (
                "desk_drops_in_loop_timeout_guard",
                "Relay.swift",
                '                    guard web != nil || now.timeIntervalSince(lastResponse) < 20 else {\n                        stop("Connection timed out. Pair again."); return\n                    }',
                "                    // timeout guard removed",
                "desk_cancellation_stop_and_timeout",
            ),
        ]
        with tempfile.TemporaryDirectory(prefix="dryrun_v3_swift_mut_") as tmp:
            mac_dir = pathlib.Path(tmp) / "mac_v3"
            dryrun.extract_mac_v3(
                mac_dir,
                WATCH_ROOT,
                mac_ref=dryrun.DEFAULT_MAC_REF,
                mac_lan_ref=dryrun.DEFAULT_MAC_LAN_REF,
            )
            for name, filename, old, new, target_check in mutations:
                with self.subTest(mutation=name):
                    copy_root = _copy_watch_worktree(pathlib.Path(tmp) / name)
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

    def test_mac_v3_and_multi_lan_mutations_all_caught(self):
        mutations = [
            (
                "lan_auto_binds_multi_lan",
                "lan.py",
                "        return SelectionDecision(\n            allowed=False,\n            candidate=None,\n            reason=\"explicit_choice_required\",",
                "        return SelectionDecision(\n            allowed=True,\n            candidate=inventory.candidates[0],\n            reason=\"auto\",",
                "mac_v3_receiver_parity_and_multi_lan",
            ),
            (
                "lan_excludes_usb_en5",
                "lan.py",
                '_EN_NAME_RE = re.compile(r"^en(\\d+)$")',
                '_EN_NAME_RE = re.compile(r"^en([0-2])$")',
                "mac_v3_receiver_parity_and_multi_lan",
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
                'if r["status"] in ("stale", "frozen", "repeated_frame"):',
                'if r["status"] in ("stale", "repeated_frame"):',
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
        with tempfile.TemporaryDirectory(prefix="dryrun_v3_mac_mut_") as tmp:
            for name, filename, old, new, target_check in mutations:
                with self.subTest(mutation=name):
                    mac_dir = pathlib.Path(tmp) / name
                    dryrun.extract_mac_v3(
                        mac_dir,
                        WATCH_ROOT,
                        mac_ref=dryrun.DEFAULT_MAC_REF,
                        mac_lan_ref=dryrun.DEFAULT_MAC_LAN_REF,
                    )
                    _swap_once(mac_dir / filename, old, new)
                    res = dryrun.run_rehearsal(
                        root=WATCH_ROOT,
                        mac_override_dir=mac_dir,
                        only=target_check,
                    )
                    self.assertFalse(res["ok"], f"Mac v3/multi-LAN mutation {name} was not caught")
                    self.assertEqual(res["exit_code"], 1)
                    self.assertEqual(res["checks"][0]["id"], target_check)
                    self.assertFalse(res["checks"][0]["ok"])
                    self.assertTrue(res["checks"][0]["failures"])


if __name__ == "__main__":
    unittest.main()
