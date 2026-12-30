"""Within-person baseline-normalized vs. cross-person uncalibrated vocal-load trackers.

Every tracker consumes ONLY contract-validated scalar descriptor dicts emitted by
`contract.check()` — zero access to waveforms, frames, or raw audio.
"""
from __future__ import annotations

import math

QUALITY_FEATURES = (
    "cpps_db",
    "hnr_db",
    "jitter_local_pct",
    "shimmer_local_pct",
    "spectral_tilt_db_oct",
)

CONSUMER_CORE_FEATURES = (
    "cpps_db",
    "hnr_db",
    "spectral_tilt_db_oct",
)

CLINICAL_FEATURES = (
    "cpps_db",
    "hnr_db",
)

# Polarity: +1 means higher value indicates greater breathy vocal-load strain;
# -1 means lower value indicates greater breathy vocal-load strain.
POLARITY = {
    "cpps_db": -1.0,
    "hnr_db": -1.0,
    "jitter_local_pct": 1.0,
    "shimmer_local_pct": 1.0,
    "spectral_tilt_db_oct": -1.0,
}

# Pre-specified measurement noise floors (locked in README Section 4)
SIGMA_FLOOR = {
    "cpps_db": 0.7,
    "hnr_db": 0.9,
    "jitter_local_pct": 0.15,
    "shimmer_local_pct": 0.40,
    "spectral_tilt_db_oct": 0.7,
    "f0_median_hz": 3.0,
}

WITHIN_THRESHOLD = 1.5
CROSS_POP_THRESHOLD = 1.0


def _mean_and_var(vals: list) -> tuple:
    n = len(vals)
    if n == 0:
        return 0.0, 0.0
    m = sum(vals) / n
    if n == 1:
        return m, 0.0
    v = sum((x - m) ** 2 for x in vals) / (n - 1)
    return m, v


def _percentile(vals: list, q: float) -> float:
    s = sorted(vals)
    pos = (len(s) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (pos - lo) * (s[hi] - s[lo])


def fit_within_person_baselines(cal_records: list) -> dict:
    """Fit personal baseline mean and regularized SD per speaker from accepted cal windows."""
    by_spk = {}
    for rec in cal_records:
        if not rec["accepted"]:
            continue
        by_spk.setdefault(rec["speaker_id"], []).append(rec["descriptors"])

    baselines = {}
    for spk, rows in sorted(by_spk.items()):
        stats = {}
        for feat in QUALITY_FEATURES + ("f0_median_hz",):
            vals = [r[feat] for r in rows]
            mean_v, var_v = _mean_and_var(vals)
            floor = SIGMA_FLOOR[feat]
            reg_sd = math.sqrt(var_v + floor * floor)
            stats[feat] = (mean_v, reg_sd)
        baselines[spk] = {"n_cal": len(rows), "stats": stats}
    return baselines


def _fit_loso_population(cal_records: list, exclude_speaker: str, features: tuple) -> dict:
    """Fit cross-person population baseline stats strictly excluding `exclude_speaker`."""
    rows = [r["descriptors"] for r in cal_records if r["accepted"] and r["speaker_id"] != exclude_speaker]
    stats = {}
    for feat in features:
        vals = [r[feat] for r in rows]
        mean_v, var_v = _mean_and_var(vals)
        sd_v = math.sqrt(var_v) if var_v > 1e-12 else SIGMA_FLOOR[feat]
        stats[feat] = (mean_v, sd_v)
    return stats, rows


def _composite_z(desc: dict, stats: dict, features: tuple) -> float:
    total = 0.0
    for feat in features:
        mean_v, sd_v = stats[feat]
        z = (desc[feat] - mean_v) / sd_v
        total += POLARITY[feat] * z
    return total / len(features)


def score_eval_records(cal_records: list, eval_records: list) -> dict:
    """Score all four locked trackers on accepted eval records."""
    personal = fit_within_person_baselines(cal_records)
    loso_cache = {}
    results = {
        "within_person_z_full": [],
        "within_person_z_consumer_core": [],
        "cross_person_population_z": [],
        "cross_person_clinical_cutoff": [],
    }

    for rec in eval_records:
        spk = rec["speaker_id"]
        base_entry = {
            "scenario_id": rec["scenario_id"],
            "speaker_id": spk,
            "subset": rec["subset"],
            "label": rec["label"],
            "accepted": rec["accepted"],
        }
        if not rec["accepted"] or spk not in personal:
            for name in results:
                results[name].append({**base_entry, "score": None, "pred": None})
            continue

        desc = rec["descriptors"]
        p_stats = personal[spk]["stats"]

        # 1. Within-person full 5-scalar z-score
        z_full = _composite_z(desc, p_stats, QUALITY_FEATURES)
        results["within_person_z_full"].append(
            {**base_entry, "score": round(z_full, 6), "pred": int(z_full >= WITHIN_THRESHOLD)}
        )

        # 2. Within-person consumer-mic core (without raw jitter/shimmer)
        z_core = _composite_z(desc, p_stats, CONSUMER_CORE_FEATURES)
        results["within_person_z_consumer_core"].append(
            {**base_entry, "score": round(z_core, 6), "pred": int(z_core >= WITHIN_THRESHOLD)}
        )

        # 3 & 4. Cross-person LOSO baselines (zero target-speaker calibration)
        if spk not in loso_cache:
            pop_stats, pop_rows = _fit_loso_population(cal_records, spk, QUALITY_FEATURES)
            clin_scores = [_composite_z(row, pop_stats, CLINICAL_FEATURES) for row in pop_rows]
            clin_cut = _percentile(clin_scores, 0.90) if clin_scores else 1.28
            loso_cache[spk] = (pop_stats, clin_cut)
        pop_stats, clin_cut = loso_cache[spk]

        z_pop = _composite_z(desc, pop_stats, QUALITY_FEATURES)
        results["cross_person_population_z"].append(
            {**base_entry, "score": round(z_pop, 6), "pred": int(z_pop >= CROSS_POP_THRESHOLD)}
        )

        z_clin = _composite_z(desc, pop_stats, CLINICAL_FEATURES)
        results["cross_person_clinical_cutoff"].append(
            {**base_entry, "score": round(z_clin, 6), "pred": int(z_clin >= clin_cut)}
        )

    return results


def compute_roc_auc(labels: list, scores: list) -> float:
    """Exact Mann-Whitney U ROC-AUC with 0.5 tie handling."""
    pos = [s for y, s in zip(labels, scores) if y == 1]
    neg = [s for y, s in zip(labels, scores) if y == 0]
    if not pos or not neg:
        return 0.0
    wins = 0.0
    for sp in pos:
        for sn in neg:
            if sp > sn:
                wins += 1.0
            elif sp == sn:
                wins += 0.5
    return wins / (len(pos) * len(neg))


def summarize_predictions(preds: list) -> dict:
    """Compute coverage, ROC-AUC, balanced accuracy, sensitivity, specificity, and F1."""
    n_total = len(preds)
    valid = [p for p in preds if p["accepted"] and p["score"] is not None]
    n_acc = len(valid)
    coverage = n_acc / n_total if n_total else 0.0

    tp = sum(1 for p in valid if p["label"] == 1 and p["pred"] == 1)
    fn = sum(1 for p in valid if p["label"] == 1 and p["pred"] == 0)
    tn = sum(1 for p in valid if p["label"] == 0 and p["pred"] == 0)
    fp = sum(1 for p in valid if p["label"] == 0 and p["pred"] == 1)

    sens = tp / (tp + fn) if (tp + fn) else 0.0
    spec = tn / (tn + fp) if (tn + fp) else 0.0
    bacc = 0.5 * (sens + spec)
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    f1 = (2.0 * prec * sens / (prec + sens)) if (prec + sens) > 0.0 else 0.0
    auc = compute_roc_auc([p["label"] for p in valid], [p["score"] for p in valid])

    return {
        "n_total": n_total,
        "n_accepted": n_acc,
        "coverage": round(coverage, 4),
        "roc_auc": round(auc, 4),
        "balanced_accuracy": round(bacc, 4),
        "sensitivity": round(sens, 4),
        "specificity": round(spec, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
    }
