"""Tests and single-fault contract mutations for watch_reference/dryrun.py.

Proves both positive pass + read-only invariance on the real Mac v2 (77ecb4a) and
WatchReference contract, and negative control ("can the test fail?") across Swift
and Mac v2 Python contract mutations plus exit-code-2 prerequisite diagnostics.
"""

import builtins
import hashlib
import pathlib
import shutil
import subprocess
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


@unittest.skipUnless(
    dryrun._check_prerequisites(WATCH_ROOT, dryrun.DEFAULT_MAC_REF)[0] == [],
    "Requires macOS swiftc, git ref 77ecb4a, and cryptography>=42",
)
class DryrunContractAndMutationTests(unittest.TestCase):
    def test_baseline_passes_and_is_read_only(self):
        before = _snapshot_tree(WATCH_ROOT)
        res = dryrun.run_rehearsal(root=WATCH_ROOT)
        after = _snapshot_tree(WATCH_ROOT)
        self.assertEqual(before, after, "Rehearsal modified files under watch_reference/")
        self.assertTrue(res["ok"], dryrun.format_report(res))
        self.assertEqual(res["exit_code"], 0)
        self.assertTrue(str(res["mac_commit"]).startswith("77ecb4a"))
        self.assertEqual(len(res["checks"]), 12)
        self.assertTrue(all(c["ok"] for c in res["checks"]))

        # Verify key observed contract invariants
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

        report = dryrun.format_report(res, show_guide=True)
        self.assertIn("12/12 scenarios passed, 0 failed", report)
        self.assertIn("First-installation diagnostics guide:", report)

    def test_swift_contract_mutations_caught(self):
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
        ]
        with tempfile.TemporaryDirectory(prefix="dryrun_swift_mut_") as tmp:
            mac_dir = _extract_mac_v2(pathlib.Path(tmp) / "mac_v2")
            for name, filename, old, new, target_check in mutations:
                with self.subTest(mutation=name):
                    copy_root = pathlib.Path(tmp) / name
                    copy_root.mkdir()
                    for fname in (*dryrun.SWIFT_PHONE_FILES, "Pairing.swift", "watch_relay.py"):
                        shutil.copy2(WATCH_ROOT / fname, copy_root / fname)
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

    def test_mac_v2_contract_mutations_caught(self):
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
