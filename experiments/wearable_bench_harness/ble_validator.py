"""Python wrapper over read-only Node BLE 0x180D / 0x2A37 parser & HRV bridge.

Strictly communicates with ble_bridge.mjs via JSON files inside $TMPDIR
(never interactive stdio pipes) and cleans up its temporary work directory.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
BLE_BRIDGE_SCRIPT = HERE / "ble_bridge.mjs"
DEFAULT_EXTERNAL_TMPDIR = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/wearable-bench-harness")


def get_harness_tmpdir() -> Path:
    """Return external $TMPDIR (creating it if needed); never fall back to /tmp."""
    env_tmp = os.environ.get("TMPDIR")
    if env_tmp and not env_tmp.startswith("/tmp"):
        target = Path(env_tmp)
    else:
        target = DEFAULT_EXTERNAL_TMPDIR
    target.mkdir(parents=True, exist_ok=True)
    return target


def validate_ble_packets_file(
    path: Path,
    *,
    session_start_epoch_ms: int,
) -> Dict[str, Any]:
    """Decode BLE 0x2A37 stream via webapp/public/{ble_hr_parser,rr_hrv_engine}.mjs."""
    if not path.exists():
        return {
            "ok": False,
            "source_type": "ble_hr",
            "source": "ble_hr:generic",
            "packet_count": 0,
            "valid_record_count": 0,
            "gated_count": 0,
            "gated_reasons": {},
            "times_s": [],
            "bpms": [],
            "hrv": None,
            "errors": [{"code": "ERR_BLE_IO", "message": f"BLE packets file not found: {path.name}"}],
            "diagnostics": [f"BLE packet stream file is missing: {path.name}"],
        }

    tmp_base = get_harness_tmpdir()
    work_dir = Path(tempfile.mkdtemp(prefix="ble_bridge_", dir=str(tmp_base)))
    try:
        in_path = work_dir / "ble_in.json"
        out_path = work_dir / "ble_out.json"
        shutil.copyfile(path, in_path)

        proc = subprocess.run(
            ["node", str(BLE_BRIDGE_SCRIPT), str(in_path), str(out_path)],
            cwd=str(REPO_ROOT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0 or not out_path.exists():
            err_msg = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
            return {
                "ok": False,
                "source_type": "ble_hr",
                "source": "ble_hr:generic",
                "packet_count": 0,
                "valid_record_count": 0,
                "gated_count": 0,
                "gated_reasons": {},
                "times_s": [],
                "bpms": [],
                "hrv": None,
                "errors": [{"code": "ERR_BLE_BRIDGE_FAILED", "message": f"Node BLE bridge failed: {err_msg}"}],
                "diagnostics": [f"BLE parser bridge failed cleanly: {err_msg}"],
            }

        raw_out = json.loads(out_path.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    errors: List[Dict[str, Any]] = list(raw_out.get("errors", []))
    tuples = raw_out.get("wearableTuples", [])
    ok = bool(raw_out.get("ok")) and len(errors) == 0

    diagnostics: List[str] = []
    if not ok:
        for err in errors:
            diagnostics.append(f"[{err.get('code', 'ERR')}] {err.get('message', '')}".strip())
        return {
            "ok": False,
            "source_type": "ble_hr",
            "source": raw_out.get("source", "ble_hr:generic"),
            "packet_count": int(raw_out.get("packetCount", 0)),
            "valid_record_count": int(raw_out.get("validRecordCount", 0)),
            "gated_count": int(raw_out.get("gatedCount", 0)),
            "gated_reasons": dict(raw_out.get("gatedReasons", {})),
            "times_s": [],
            "bpms": [],
            "hrv": None,
            "errors": errors,
            "diagnostics": diagnostics,
        }

    times_s = [round((t[1] - session_start_epoch_ms) / 1000.0, 6) for t in tuples]
    bpms = [float(t[2]) for t in tuples]
    hrv = raw_out.get("hrv")

    hrv_summary = "HRV abstained"
    if isinstance(hrv, dict) and hrv.get("status") == "ok":
        rmssd = hrv.get("rmssdMs")
        sdnn = hrv.get("sdnnMs")
        art = hrv.get("artifactCount", 0)
        frac = float(hrv.get("artifactFraction", 0.0)) * 100.0
        hrv_summary = (
            f"HRV ok (RMSSD={rmssd:.1f} ms, SDNN={sdnn:.1f} ms, "
            f"artifacts={art} [{frac:.1f}%])"
        )
    elif isinstance(hrv, dict):
        reasons = ", ".join(hrv.get("abstentionReasons", [])) or "unspecified"
        hrv_summary = f"HRV abstained ({reasons})"

    diagnostics.append(
        f"BLE 0x180D ({raw_out.get('source', 'ble_hr:generic')}) verified: "
        f"{len(tuples)}/{raw_out.get('packetCount', 0)} valid HR packets; {hrv_summary}."
    )

    return {
        "ok": True,
        "source_type": "ble_hr",
        "source": raw_out.get("source", "ble_hr:generic"),
        "packet_count": int(raw_out.get("packetCount", 0)),
        "valid_record_count": int(raw_out.get("validRecordCount", 0)),
        "gated_count": int(raw_out.get("gatedCount", 0)),
        "gated_reasons": dict(raw_out.get("gatedReasons", {})),
        "times_s": times_s,
        "bpms": bpms,
        "hrv": hrv,
        "errors": [],
        "diagnostics": diagnostics,
    }
