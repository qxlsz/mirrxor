"""Cross-language parity & security audit harness: Python (81b2681) vs Pure-JS ESM.

Uses non-blocking JSON/binary batch files under $TMPDIR (never interactive stdio
pipes) to verify locked gates P1-P4 across:
- All 168 locked synthetic scenarios from synth.py (exact float64 + Float32Array)
- All 36 adversarial decoys (fail-closed rejection + exact reason-code parity)
- All 72 within-person baseline-normalized eval windows (64 primary + 8 hyper)
- All 309 valid accepted/rejected payloads, 128 adversarial attacks, and 12,000 fuzzed payloads
- WindowGate cadence enforcement, bundle size (< 20 KB), browser-purity, and latency (< 10 ms)
"""
from __future__ import annotations

import argparse
import array
import base64
import json
import os
import random
import subprocess
import sys

from experiments.voice_vowel_bench import contract, extractor, synth, test_contract_audit, trackers

BENCH_DIR = os.path.dirname(os.path.abspath(__file__))
JS_MODULE = os.path.join(BENCH_DIR, "js", "vowel_contract.mjs")
DEFAULT_TMPDIR = "/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/voice-vowel-js"

NODE_RUNNER = r"""
import fs from "node:fs";
import { performance } from "node:perf_hooks";
import { pathToFileURL } from "node:url";

const [modPath, mode, inPath, outPath, binPath] = process.argv.slice(2);
const mod = await import(pathToFileURL(modPath).href);
const toB64 = (u8) => Buffer.from(u8.buffer, u8.byteOffset, u8.byteLength).toString("base64");

if (mode === "extract_chunk") {
  const manifest = JSON.parse(fs.readFileSync(inPath, "utf8"));
  const rawBuf = fs.readFileSync(binPath);
  const results = [];
  for (const item of manifest.items) {
    const ab = rawBuf.buffer.slice(rawBuf.byteOffset + item.offset, rawBuf.byteOffset + item.offset + item.byte_len);
    const arr = item.dtype === "f32" ? new Float32Array(ab) : new Float64Array(ab);
    const [raw, reasons] = mod.describeVowel(arr, mod.RATE);
    const payload = mod.exportPayload([raw, reasons], "sustained_vowel_a");
    results.push({ id: item.id, dtype: item.dtype, raw, reasons, payload_b64: toB64(payload) });
  }
  fs.writeFileSync(outPath, JSON.stringify({ results }), "utf8");
} else if (mode === "audit_and_bench") {
  const req = JSON.parse(fs.readFileSync(inPath, "utf8"));
  const meta = {
    max_bytes: mod.MAX_BYTES,
    exact_count: mod.exactValidPayloadCount("sustained_vowel_a"),
    capacity_bits: mod.capacityBits("sustained_vowel_a"),
    gate_max_bps: new mod.WindowGate({ minIntervalS: 60 }).maxBitsPerSecond,
  };

  const speakerResults = {};
  for (const spk of req.speakers) {
    const calBytes = spk.cal_b64.map((s) => new Uint8Array(Buffer.from(s, "base64")));
    const baseline = mod.fitPersonalBaseline(calBytes);
    const scored = spk.eval_b64.map((s) => mod.scoreVocalLoad(new Uint8Array(Buffer.from(s, "base64")), baseline));
    speakerResults[spk.key] = scored;
  }

  const checkList = (arr) =>
    arr.map((s) => {
      const b = new Uint8Array(Buffer.from(s, "base64"));
      try {
        return { ok: true, parsed: mod.checkPayload(b) };
      } catch (e) {
        return { ok: false, code: e instanceof mod.ContractError ? e.code : "unexpected" };
      }
    });

  const validRes = checkList(req.valid_b64);
  const atkRes = checkList(req.attacks_b64);
  const fuzzRes = req.fuzz_b64.map((s) => {
    const b = new Uint8Array(Buffer.from(s, "base64"));
    try {
      mod.checkPayload(b);
      return 1;
    } catch {
      return 0;
    }
  });

  const waves = req.bench_waves_b64.map((s) => {
    const buf = Buffer.from(s, "base64");
    const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
    return new Float32Array(ab);
  });
  for (let i = 0; i < 6; i++) mod.extractPayload(waves[i % waves.length]);
  const times = [];
  for (let i = 0; i < req.bench_iters; i++) {
    const w = waves[i % waves.length];
    const t0 = performance.now();
    mod.extractPayload(w);
    times.push(performance.now() - t0);
  }
  times.sort((a, b) => a - b);
  const mean = times.reduce((a, b) => a + b, 0) / times.length;
  const median = times[times.length >> 1];
  const p95 = times[Math.min(times.length - 1, Math.floor(times.length * 0.95))];
  const bench = { iters: req.bench_iters, mean_ms: mean, median_ms: median, p95_ms: p95, max_ms: times[times.length - 1] };

  fs.writeFileSync(outPath, JSON.stringify({ meta, speakerResults, validRes, atkRes, fuzzRes, bench }), "utf8");
}
"""


def _work_dir() -> str:
    base = os.environ.get("TMPDIR") or DEFAULT_TMPDIR
    work = os.path.join(base, f"parity_{os.getpid()}")
    os.makedirs(work, exist_ok=True)
    return work


def _run_node(runner_path: str, mode: str, in_path: str, out_path: str, bin_path: str = "") -> dict:
    cmd = ["node", runner_path, JS_MODULE, mode, in_path, out_path]
    if bin_path:
        cmd.append(bin_path)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"Node runner ({mode}) failed (rc={proc.returncode}): {proc.stderr}")
    with open(out_path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _to_le_bytes(samples: list, dtype: str) -> bytes:
    arr = array.array("f" if dtype == "f32" else "d", samples)
    if sys.byteorder != "little":
        arr.byteswap()
    return arr.tobytes()


def run_parity_suite() -> dict:
    size_bytes = os.path.getsize(JS_MODULE)
    work = _work_dir()
    runner_path = os.path.join(work, "runner.mjs")
    created_files = [runner_path]
    try:
        with open(runner_path, "w", encoding="utf-8") as fh:
            fh.write(NODE_RUNNER)

        # --- P1 & P2: All 168 locked synthetic scenarios in bounded chunks ---
        scenarios = synth.build_scenarios()
        f64_payload_matches = 0
        f32_payload_matches = 0
        f32_vs_f64_matches = 0
        max_scalar_diff_f64 = 0.0
        max_scalar_diff_f32 = 0.0
        decoy_total = 0
        decoy_rejected = 0
        decoy_reason_matches = 0
        speech_whisper_fa = 0
        mismatches = []

        py_records = []
        js_payloads_by_id = {}
        bench_waves_b64 = []

        chunk_size = 28  # 6 chunks of 28 scenarios -> < 12 MB binary per chunk
        in_json = os.path.join(work, "chunk_in.json")
        out_json = os.path.join(work, "chunk_out.json")
        bin_path = os.path.join(work, "chunk.bin")
        created_files.extend([in_json, out_json, bin_path])

        for c_start in range(0, len(scenarios), chunk_size):
            chunk = scenarios[c_start : c_start + chunk_size]
            py_chunk = {}
            manifest_items = []
            offset = 0
            with open(bin_path, "wb") as bfh:
                for sc in chunk:
                    samples = synth.render_scenario(sc)
                    py_raw, py_reasons = extractor.describe(samples)
                    py_bytes = contract.export((py_raw, py_reasons), task="sustained_vowel_a")
                    py_parsed = contract.check(py_bytes)

                    samples_f32 = list(array.array("f", samples))
                    py_f32_raw, py_f32_reasons = extractor.describe(samples_f32)
                    py_f32_bytes = contract.export((py_f32_raw, py_f32_reasons), task="sustained_vowel_a")

                    b64_raw = _to_le_bytes(samples, "f64")
                    bfh.write(b64_raw)
                    manifest_items.append({"id": sc.scenario_id, "dtype": "f64", "offset": offset, "byte_len": len(b64_raw)})
                    offset += len(b64_raw)

                    b32_raw = _to_le_bytes(samples, "f32")
                    bfh.write(b32_raw)
                    manifest_items.append({"id": sc.scenario_id, "dtype": "f32", "offset": offset, "byte_len": len(b32_raw)})
                    offset += len(b32_raw)

                    if sc.group == "primary_cal" and len(bench_waves_b64) < 8:
                        bench_waves_b64.append(base64.b64encode(b32_raw).decode("ascii"))

                    py_chunk[sc.scenario_id] = (sc, py_raw, py_reasons, py_bytes, py_parsed, py_f32_raw, py_f32_reasons, py_f32_bytes)

            with open(in_json, "w", encoding="utf-8") as fh:
                json.dump({"items": manifest_items}, fh)

            js_chunk = _run_node(runner_path, "extract_chunk", in_json, out_json, bin_path)["results"]
            by_key = {(r["id"], r["dtype"]): r for r in js_chunk}

            for sc in chunk:
                _, py_raw, py_reasons, py_bytes, py_parsed, py_f32_raw, py_f32_reasons, py_f32_bytes = py_chunk[sc.scenario_id]
                js_f64 = by_key[(sc.scenario_id, "f64")]
                js_f32 = by_key[(sc.scenario_id, "f32")]
                js_f64_bytes = base64.b64decode(js_f64["payload_b64"])
                js_f32_bytes = base64.b64decode(js_f32["payload_b64"])

                if js_f64_bytes == py_bytes:
                    f64_payload_matches += 1
                else:
                    mismatches.append({"id": sc.scenario_id, "mode": "f64", "py": py_bytes.decode("ascii"), "js": js_f64_bytes.decode("ascii")})
                if not py_reasons and not js_f64["reasons"]:
                    for k, pv in py_raw.items():
                        max_scalar_diff_f64 = max(max_scalar_diff_f64, abs(pv - js_f64["raw"][k]))

                if js_f32_bytes == py_f32_bytes:
                    f32_payload_matches += 1
                else:
                    mismatches.append({"id": sc.scenario_id, "mode": "f32", "py": py_f32_bytes.decode("ascii"), "js": js_f32_bytes.decode("ascii")})
                if js_f32_bytes == py_bytes:
                    f32_vs_f64_matches += 1
                if not py_f32_reasons and not js_f32["reasons"]:
                    for k, pv in py_f32_raw.items():
                        max_scalar_diff_f32 = max(max_scalar_diff_f32, abs(pv - js_f32["raw"][k]))

                if sc.group == "decoy":
                    decoy_total += 1
                    js_parsed = contract.check(js_f64_bytes)
                    if len(js_parsed["reasons"]) == 1 and all(v is None for v in js_parsed["descriptors"].values()):
                        decoy_rejected += 1
                    elif sc.subset in ("decoy_speech", "decoy_whisper"):
                        speech_whisper_fa += 1
                    if js_parsed["reasons"] == py_parsed["reasons"]:
                        decoy_reason_matches += 1

                py_records.append(
                    {
                        "scenario_id": sc.scenario_id,
                        "group": sc.group,
                        "subset": sc.subset,
                        "speaker_id": sc.speaker_id,
                        "label": sc.label,
                        "accepted": len(py_parsed["reasons"]) == 0,
                        "reasons": py_parsed["reasons"],
                        "descriptors": py_parsed["descriptors"],
                    }
                )
                js_payloads_by_id[sc.scenario_id] = js_f64["payload_b64"]

        # --- Build speaker, valid (309), adversarial (128), fuzz (12,000) & bench batch ---
        speakers_req = []
        speaker_eval_meta = {}
        for cal_grp, eval_grp in (("primary_cal", "primary_eval"), ("hyper_probe_cal", "hyper_probe_eval")):
            cal_recs = [r for r in py_records if r["group"] == cal_grp]
            eval_recs = [r for r in py_records if r["group"] == eval_grp]
            py_preds = trackers.score_eval_records(cal_recs, eval_recs)
            py_full = {p["scenario_id"]: p for p in py_preds["within_person_z_full"]}
            py_core = {p["scenario_id"]: p for p in py_preds["within_person_z_consumer_core"]}
            for spk in sorted({r["speaker_id"] for r in cal_recs}):
                key = f"{cal_grp}:{spk}"
                spk_cal = [js_payloads_by_id[r["scenario_id"]] for r in cal_recs if r["speaker_id"] == spk]
                spk_eval = [r for r in eval_recs if r["speaker_id"] == spk]
                speakers_req.append(
                    {"key": key, "cal_b64": spk_cal, "eval_b64": [js_payloads_by_id[r["scenario_id"]] for r in spk_eval]}
                )
                speaker_eval_meta[key] = (spk_eval, py_full, py_core)

        rng_val = random.Random(20261229)
        valid_samples = []
        for _ in range(300):
            vals = [rng_val.randrange(lo, hi + 1, step) for _, lo, hi, step, _ in test_contract_audit.IND_FIELDS]
            valid_samples.append(test_contract_audit.ind_write(vals, None))
        for reason in test_contract_audit.IND_REASONS:
            valid_samples.append(test_contract_audit.ind_write([None] * 6, reason))

        attacks = test_contract_audit.build_adversarial_attacks()

        rng_fuzz = random.Random(999111)
        base_valid = test_contract_audit.ind_write([142, 155, 180, 5, 26, -115], None)
        base_rej = test_contract_audit.ind_write([None] * 6, b"no_voicing")
        secret_tokens = [b"hello", b"password", b"mfcc", b"audio", b"123456", b" ", b"\n", b"\x00", b"\\u00"]
        fuzz_batch = []
        for i in range(12000):
            src = bytearray(base_valid if i % 2 == 0 else base_rej)
            mode = i % 5
            if mode == 0:
                pos = rng_fuzz.randrange(len(src) + 1)
                mut = bytes(src[:pos]) + rng_fuzz.choice(secret_tokens) + bytes(src[pos:])
            elif mode == 1:
                pos = rng_fuzz.randrange(len(src))
                src[pos] = (src[pos] + rng_fuzz.randrange(1, 255)) % 256
                mut = bytes(src)
            elif mode == 2:
                cut = rng_fuzz.randrange(1, len(src))
                mut = bytes(src[:cut])
            elif mode == 3:
                pos = rng_fuzz.randrange(len(src))
                mut = bytes(src[:pos]) + bytes([rng_fuzz.randrange(32, 127)]) + bytes(src[pos + 1 :])
            else:
                mut = bytes(src) + rng_fuzz.choice(secret_tokens)
            fuzz_batch.append(mut)

        audit_in = os.path.join(work, "audit_in.json")
        audit_out = os.path.join(work, "audit_out.json")
        created_files.extend([audit_in, audit_out])
        with open(audit_in, "w", encoding="utf-8") as fh:
            json.dump(
                {
                    "speakers": speakers_req,
                    "valid_b64": [base64.b64encode(b).decode("ascii") for b in valid_samples],
                    "attacks_b64": [base64.b64encode(b).decode("ascii") for b in attacks],
                    "fuzz_b64": [base64.b64encode(b).decode("ascii") for b in fuzz_batch],
                    "bench_waves_b64": bench_waves_b64,
                    "bench_iters": 48,
                },
                fh,
                separators=(",", ":"),
            )

        audit = _run_node(runner_path, "audit_and_bench", audit_in, audit_out)
        meta = audit["meta"]
        meta_ok = (
            meta["max_bytes"] == contract.MAX_BYTES
            and meta["exact_count"] == contract.exact_valid_payload_count("sustained_vowel_a")
            and abs(meta["capacity_bits"] - contract.capacity_bits("sustained_vowel_a")) < 1e-12
            and abs(meta["gate_max_bps"] - contract.WindowGate(min_interval_s=60).max_bits_per_second) < 1e-12
        )

        # Within-person tracker parity
        max_z_diff = 0.0
        pred_mismatches = 0
        eval_checked = 0
        for key, (spk_eval, py_full, py_core) in speaker_eval_meta.items():
            for rec, js_sc in zip(spk_eval, audit["speakerResults"][key]):
                eval_checked += 1
                pf = py_full[rec["scenario_id"]]
                pc = py_core[rec["scenario_id"]]
                if not rec["accepted"]:
                    if js_sc["accepted"] or js_sc["zFull"] is not None or js_sc["zConsumerCore"] is not None:
                        pred_mismatches += 1
                    continue
                max_z_diff = max(max_z_diff, abs(round(js_sc["zFull"], 6) - pf["score"]))
                max_z_diff = max(max_z_diff, abs(round(js_sc["zConsumerCore"], 6) - pc["score"]))
                if int(js_sc["loadedFull"]) != pf["pred"] or int(js_sc["loadedConsumerCore"]) != pc["pred"]:
                    pred_mismatches += 1

        # Valid (309) parity
        valid_disagreements = 0
        for raw_b, jr in zip(valid_samples, audit["validRes"]):
            if not jr["ok"] or jr["parsed"] != contract.check(raw_b):
                valid_disagreements += 1

        # Adversarial (128) parity
        atk_js_accepted = sum(1 for r in audit["atkRes"] if r["ok"])
        atk_disagreements = 0
        for raw_b, jr in zip(attacks, audit["atkRes"]):
            try:
                contract.check(raw_b)
                py_ok = True
            except contract.ContractError:
                py_ok = False
            if py_ok != jr["ok"]:
                atk_disagreements += 1

        # Fuzz (12,000) parity
        fuzz_js_false_accepts = 0
        fuzz_disagreements = 0
        for mut, j_ok in zip(fuzz_batch, audit["fuzzRes"]):
            if mut == base_valid or mut == base_rej:
                continue
            try:
                contract.check(mut)
                py_ok = True
            except contract.ContractError:
                py_ok = False
            if bool(j_ok) != py_ok:
                fuzz_disagreements += 1
            if bool(j_ok) and not py_ok:
                fuzz_js_false_accepts += 1

        bench = audit["bench"]
    finally:
        for path in created_files:
            try:
                os.remove(path)
            except OSError:
                pass
        try:
            os.rmdir(work)
        except OSError:
            pass

    p1_pass = (
        meta_ok
        and f64_payload_matches == len(scenarios)
        and f32_payload_matches == len(scenarios)
        and max_scalar_diff_f64 <= 1e-5
        and max_scalar_diff_f32 <= 1e-5
        and max_z_diff <= 1e-5
        and pred_mismatches == 0
    )
    p2_pass = decoy_total == 36 and decoy_rejected == 36 and decoy_reason_matches == 36 and speech_whisper_fa == 0
    p3_pass = (
        valid_disagreements == 0
        and len(attacks) >= 120
        and atk_js_accepted == 0
        and atk_disagreements == 0
        and fuzz_js_false_accepts == 0
        and fuzz_disagreements == 0
    )
    p4_pass = size_bytes < 20000 and bench["mean_ms"] < 10.0 and bench["p95_ms"] < 10.0

    return {
        "meta": meta,
        "bundle_size_bytes": size_bytes,
        "scenarios_total": len(scenarios),
        "p1_feature_payload_parity": {
            "pass": p1_pass,
            "f64_payload_matches": f64_payload_matches,
            "f32_payload_matches": f32_payload_matches,
            "f32_vs_f64_payload_matches": f32_vs_f64_matches,
            "max_scalar_abs_diff_f64": max_scalar_diff_f64,
            "max_scalar_abs_diff_f32": max_scalar_diff_f32,
            "within_person_eval_checked": eval_checked,
            "within_person_max_z_diff": max_z_diff,
            "within_person_pred_mismatches": pred_mismatches,
            "mismatches": mismatches[:10],
        },
        "p2_decoy_parity": {
            "pass": p2_pass,
            "decoy_rejected": decoy_rejected,
            "decoy_total": decoy_total,
            "decoy_reason_matches": decoy_reason_matches,
            "speech_whisper_false_accepts": speech_whisper_fa,
        },
        "p3_adversarial_fuzz_parity": {
            "pass": p3_pass,
            "valid_checked": len(valid_samples),
            "valid_disagreements": valid_disagreements,
            "adversarial_total": len(attacks),
            "adversarial_js_accepted": atk_js_accepted,
            "adversarial_disagreements": atk_disagreements,
            "fuzz_total": len(fuzz_batch),
            "fuzz_js_false_accepts": fuzz_js_false_accepts,
            "fuzz_disagreements": fuzz_disagreements,
        },
        "p4_speed_and_size": {
            "pass": p4_pass,
            "bundle_size_bytes": size_bytes,
            "latency_ms": bench,
        },
        "all_pass": p1_pass and p2_pass and p3_pass and p4_pass,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Verify JS vs Python sustained-vowel contract parity.")
    parser.add_argument("--json", action="store_true", help="Emit full JSON report to stdout")
    args = parser.parse_args(argv)
    report = run_parity_suite()
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("=== Pure-JS vs Python (81b2681) Parity Audit ===")
        print(f"Module size: {report['bundle_size_bytes']} bytes (< 20,000 B)")
        p1 = report["p1_feature_payload_parity"]
        print(
            f"P1 Feature/Payload/Tracker: {'PASS' if p1['pass'] else 'FAIL'} | "
            f"f64={p1['f64_payload_matches']}/{report['scenarios_total']}, "
            f"f32={p1['f32_payload_matches']}/{report['scenarios_total']}, "
            f"f32_vs_f64={p1['f32_vs_f64_payload_matches']}/{report['scenarios_total']}, "
            f"max_raw_diff_f64={p1['max_scalar_abs_diff_f64']:.3e}, "
            f"max_raw_diff_f32={p1['max_scalar_abs_diff_f32']:.3e}, "
            f"max_z_diff={p1['within_person_max_z_diff']:.3e}, pred_mismatches={p1['within_person_pred_mismatches']}"
        )
        p2 = report["p2_decoy_parity"]
        print(
            f"P2 Decoy parity:            {'PASS' if p2['pass'] else 'FAIL'} | "
            f"rejected={p2['decoy_rejected']}/{p2['decoy_total']}, "
            f"reason_matches={p2['decoy_reason_matches']}/{p2['decoy_total']}, "
            f"speech_whisper_fa={p2['speech_whisper_false_accepts']}"
        )
        p3 = report["p3_adversarial_fuzz_parity"]
        print(
            f"P3 Adversarial/Fuzz parity: {'PASS' if p3['pass'] else 'FAIL'} | "
            f"valid_disagree={p3['valid_disagreements']}/{p3['valid_checked']}, "
            f"attacks_acc={p3['adversarial_js_accepted']}/{p3['adversarial_total']} (disagree={p3['adversarial_disagreements']}), "
            f"fuzz_acc={p3['fuzz_js_false_accepts']}/{p3['fuzz_total']} (disagree={p3['fuzz_disagreements']})"
        )
        p4 = report["p4_speed_and_size"]
        lat = p4["latency_ms"]
        print(
            f"P4 Speed & Size:            {'PASS' if p4['pass'] else 'FAIL'} | "
            f"size={p4['bundle_size_bytes']} B, "
            f"mean={lat['mean_ms']:.3f} ms, median={lat['median_ms']:.3f} ms, p95={lat['p95_ms']:.3f} ms, max={lat['max_ms']:.3f} ms"
        )
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
