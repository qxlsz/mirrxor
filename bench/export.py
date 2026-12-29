"""Convert a complete benchmark_v02.py run to private bench records."""
import json
import os
from pathlib import Path
import tempfile

from . import SCHEMA, schema

PRIVATE = Path(__file__).resolve().parents[1] / ".private"
CONDITIONS = ("original", "crf28", "crf43")
REASONS = {
    "compression", "cut", "multiple_faces", "motion", "compression_or_low_resolution",
    "too_short", "insufficient_face", "low_frame_rate", "gap", "insufficient_signal",
    "missing_crop", "flat_prediction",
}


def windows(run):
    # The benchmark checkpoints after each participant. Refuse partial runs.
    if not isinstance(run, list) or len(run) != 4:
        raise schema.ValidationError("expected a complete four-person v0.2 run")
    rows = []
    for slot, conditions in enumerate(run, 1):
        if not isinstance(conditions, dict) or set(conditions) != set(CONDITIONS):
            raise schema.ValidationError("expected all three v0.2 conditions")
        for condition in CONDITIONS:
            row = conditions[condition]
            if (not isinstance(row, dict) or type(row.get("start_s")) not in (int, float)
                    or row["start_s"] != 0 or row.get("end_s") != 20
                    or row.get("target") is None):
                raise schema.ValidationError("expected a labelled 0–20 s window")
            estimates = []
            for method, prefix in (("pos", "pos_"), ("rhythmformer", "")):
                if prefix + "bpm" not in row or prefix + "reasons" not in row:
                    raise schema.ValidationError("missing v0.2 method output")
                reasons = row[prefix + "reasons"]
                if not isinstance(reasons, list) or any(
                        not isinstance(r, str) or r not in REASONS for r in reasons):
                    raise schema.ValidationError("unexpected v0.2 abstention reason")
                estimates.append(dict(method=method, bpm=row[prefix + "bpm"], reasons=reasons))
            rows.append(dict(schema=SCHEMA, person_id=f"p{slot}", window_id=f"w{slot}",
                             day=0, role="test", start_s=0, duration_s=20, condition=condition,
                             reference_bpm=row["target"], estimates=estimates))
    schema.validate_records(rows)
    return rows


def export_v02():
    if PRIVATE.is_symlink():
        raise schema.ValidationError("expected a local .private directory")
    try:
        run = json.loads((PRIVATE / "records.json").read_text(encoding="utf-8"))
    except ValueError:
        raise schema.ValidationError("invalid v0.2 JSON") from None
    rows = windows(run)
    # Replace the directory entry atomically, never follow an old output symlink.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=PRIVATE,
                                     delete=False) as output:
        temp = Path(output.name)
        try:
            for row in rows:
                print(json.dumps(row, allow_nan=False), file=output)
            output.close()
            os.replace(temp, PRIVATE / "bench-v02.jsonl")
        finally:
            temp.unlink(missing_ok=True)
    return len(rows)
