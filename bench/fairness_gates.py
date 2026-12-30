"""Pure-stdlib evaluator for MirrXor dual-metric skin-tone fairness gates (G1-G6).

Promoted from experiments/fairness_gates/ (origin/qxlsz/sprint-fairness-bench-gates @ 1b0dbbd)
into bench/ with mirrxor-bench/1 record scoring, optional raw_bpm pre-gate support,
privacy-preserving small-group suppression, and synthetic adversarial cohort testing.

Standard library only. Runs strictly single-threaded with zero network or recording access.
All thresholds are locked in bench/README.md.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import math
import random
import resource
import sys
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from . import SCHEMA
from .schema import ValidationError, arm_name, validate_records
from .score import protocol_context

STRATA: Tuple[str, str, str] = ("L", "M", "D")
_STRATA_SET = frozenset(STRATA)
_STRATUM_ALIASES = {
    "L": "L",
    "LIGHT": "L",
    "STRATUM_L": "L",
    "I-II": "L",
    "FST1-2": "L",
    "MST1-3": "L",
    "M": "M",
    "MEDIUM": "M",
    "STRATUM_M": "M",
    "III-IV": "M",
    "FST3-4": "M",
    "MST4-6": "M",
    "D": "D",
    "DARK": "D",
    "STRATUM_D": "D",
    "V-VI": "D",
    "FST5-6": "D",
    "MST7-10": "D",
}
OVER_BPM: float = 10.0
UNESTIMABLE_PENALTY_BPM: float = 60.0
DISPARATE_IMPACT_GATE_GAP: float = 0.10
FLOAT_TOL: float = 1e-12
AURC_ZERO_EPS: float = 1e-9

PROFILE_NAMES: Tuple[str, ...] = (
    "honest_balanced",
    "accuracy_biased_dark",
    "coverage_starving_abstainer",
    "low_lux_only_degrader",
    "quality_misranked_dark",
    "zero_bias_high_variance_dark",
)


@dataclass(frozen=True)
class TierThresholds:
    """Locked gate limits for one operating tier."""

    name: str
    description: str
    max_worst_mae_bpm: float            # G1
    max_mae_gap_bpm: float              # G2
    min_worst_coverage: float           # G3
    max_abstention_gap: float           # G4
    max_aurc_ratio: float               # G5
    matched_coverage_target: float      # c* for G6
    max_matched_cov_mae_gap_bpm: float  # G6


TIER_CONFIGS: Dict[str, TierThresholds] = {
    "tier1": TierThresholds(
        name="tier1",
        description="Controlled Indoor (>=200 lux, locked/stable light, <=CRF 23)",
        max_worst_mae_bpm=5.0,
        max_mae_gap_bpm=2.0,
        min_worst_coverage=0.80,
        max_abstention_gap=0.10,
        max_aurc_ratio=1.5,
        matched_coverage_target=0.80,
        max_matched_cov_mae_gap_bpm=2.5,
    ),
    "tier2": TierThresholds(
        name="tier2",
        description="Challenging Indoor (50-100 lux or CRF 28)",
        max_worst_mae_bpm=8.0,
        max_mae_gap_bpm=3.5,
        min_worst_coverage=0.60,
        max_abstention_gap=0.15,
        max_aurc_ratio=2.0,
        matched_coverage_target=0.60,
        max_matched_cov_mae_gap_bpm=4.5,
    ),
}


@dataclass(frozen=True)
class WindowObservation:
    """Single physical window evaluation record for one detector."""

    person_id: str
    window_id: str
    stratum: str
    condition: str
    reference_bpm: Optional[float]
    estimate_bpm: Optional[float]
    raw_estimate_bpm: Optional[float] = None
    quality_score: Optional[float] = None
    rejection_reasons: Tuple[str, ...] = ()
    mst: Optional[int] = None
    ita_deg: Optional[float] = None
    fst: Optional[int] = None

    @property
    def accepted(self) -> bool:
        return self.estimate_bpm is not None


def peak_rss_mb() -> float:
    """Return process peak RSS in MiB (macOS returns bytes; Linux returns KiB)."""
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return ru / (1024.0 * 1024.0)
    return ru / 1024.0


def _require_finite(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field} must be a finite number")
    out = float(value)
    if not math.isfinite(out):
        raise ValidationError(f"{field} must be a finite number")
    return out


def _json_safe(value: Any) -> Any:
    """Round finite floats to 6 decimals and map non-finite floats to None for strict JSON."""
    if isinstance(value, float):
        return round(value, 6) if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, tuple):
        return [_json_safe(v) for v in value]
    return value


def map_stratum(
    stratum: Optional[str] = None,
    *,
    ita_deg: Optional[float] = None,
    mst: Optional[int] = None,
    fst: Optional[int] = None,
) -> str:
    """Map explicit stratum, ITA deg, Monk Skin Tone (1-10), or FST (1-6) to L/M/D.

    Precedence: explicit stratum > objective ITA deg > Monk Skin Tone > legacy FST.
    """
    if stratum is not None:
        if stratum in _STRATA_SET:
            return stratum
        token = str(stratum).strip().upper()
        if token not in _STRATUM_ALIASES:
            raise ValidationError("unknown stratum token")
        return _STRATUM_ALIASES[token]

    if ita_deg is not None:
        ita = _require_finite(ita_deg, "ita_deg")
        if ita > 41.0:
            return "L"
        if ita > 10.0:
            return "M"
        return "D"

    if mst is not None:
        if isinstance(mst, bool) or not isinstance(mst, int) or not (1 <= mst <= 10):
            raise ValidationError("mst must be an integer in 1..10")
        if mst <= 3:
            return "L"
        if mst <= 6:
            return "M"
        return "D"

    if fst is not None:
        if isinstance(fst, bool) or not isinstance(fst, int) or not (1 <= fst <= 6):
            raise ValidationError("fst must be an integer in 1..6")
        if fst <= 2:
            return "L"
        if fst <= 4:
            return "M"
        return "D"

    raise ValidationError("cannot determine stratum: supply stratum, ita_deg, mst, or fst")


def _validate_observation(obs: WindowObservation) -> WindowObservation:
    if not isinstance(obs.person_id, str) or not obs.person_id:
        raise ValidationError("person_id must be a non-empty string")
    if not isinstance(obs.window_id, str) or not obs.window_id:
        raise ValidationError("window_id must be a non-empty string")
    if not isinstance(obs.condition, str) or not obs.condition:
        raise ValidationError("condition must be a non-empty string")

    needs_copy = False
    if obs.stratum in _STRATA_SET:
        stratum = obs.stratum
    else:
        stratum = map_stratum(
            obs.stratum if obs.stratum else None,
            ita_deg=obs.ita_deg,
            mst=obs.mst,
            fst=obs.fst,
        )
        needs_copy = stratum != obs.stratum

    ref_bpm = obs.reference_bpm
    if ref_bpm is not None:
        if type(ref_bpm) is float:
            if not math.isfinite(ref_bpm):
                raise ValidationError("reference_bpm must be a finite number")
        else:
            ref_bpm = _require_finite(ref_bpm, "reference_bpm")
            needs_copy = True
        if not (20.0 <= ref_bpm <= 300.0):
            raise ValidationError("reference_bpm out of [20, 300]")

    est_bpm = obs.estimate_bpm
    if est_bpm is not None:
        if type(est_bpm) is float:
            if not math.isfinite(est_bpm):
                raise ValidationError("estimate_bpm must be a finite number")
        else:
            est_bpm = _require_finite(est_bpm, "estimate_bpm")
            needs_copy = True
        if not (20.0 <= est_bpm <= 300.0):
            raise ValidationError("estimate_bpm out of [20, 300]")

    raw_bpm = obs.raw_estimate_bpm
    if raw_bpm is not None:
        if type(raw_bpm) is float:
            if not math.isfinite(raw_bpm):
                raise ValidationError("raw_estimate_bpm must be a finite number")
        else:
            raw_bpm = _require_finite(raw_bpm, "raw_estimate_bpm")
            needs_copy = True
        if not (20.0 <= raw_bpm <= 300.0):
            raise ValidationError("raw_estimate_bpm out of [20, 300]")
    if est_bpm is not None and raw_bpm != est_bpm:
        raw_bpm = est_bpm
        needs_copy = True

    q_score = obs.quality_score
    if q_score is not None:
        if type(q_score) is float:
            if not math.isfinite(q_score):
                raise ValidationError("quality_score must be a finite number")
        else:
            q_score = _require_finite(q_score, "quality_score")
            needs_copy = True

    reasons = obs.rejection_reasons
    if est_bpm is not None:
        if reasons:
            raise ValidationError("accepted observation must not carry rejection_reasons")
    else:
        if not isinstance(reasons, tuple) or any(
            not isinstance(r, str) or not r.strip() for r in reasons
        ):
            reasons = tuple(str(r).strip() for r in reasons if str(r).strip())
            needs_copy = True
        if not reasons and ref_bpm is not None:
            reasons = ("unspecified_abstention",)
            needs_copy = True

    if obs.mst is not None:
        if type(obs.mst) is not int or not (1 <= obs.mst <= 10):
            raise ValidationError("mst must be an integer in 1..10")
    if obs.ita_deg is not None:
        if type(obs.ita_deg) is float:
            if not math.isfinite(obs.ita_deg):
                raise ValidationError("ita_deg must be a finite number")
        else:
            _require_finite(obs.ita_deg, "ita_deg")
    if obs.fst is not None:
        if type(obs.fst) is not int or not (1 <= obs.fst <= 6):
            raise ValidationError("fst must be an integer in 1..6")

    if not needs_copy:
        return obs

    return WindowObservation(
        person_id=obs.person_id,
        window_id=obs.window_id,
        stratum=stratum,
        condition=obs.condition,
        reference_bpm=ref_bpm,
        estimate_bpm=est_bpm,
        raw_estimate_bpm=raw_bpm,
        quality_score=q_score,
        rejection_reasons=reasons,
        mst=obs.mst,
        ita_deg=obs.ita_deg,
        fst=obs.fst,
    )


def _coerce_observation(item: Any) -> WindowObservation:
    if isinstance(item, WindowObservation):
        return _validate_observation(item)
    if isinstance(item, Mapping):
        stratum = map_stratum(
            item.get("stratum"),
            ita_deg=item.get("ita_deg"),
            mst=item.get("mst"),
            fst=item.get("fst"),
        )
        obs = WindowObservation(
            person_id=str(item["person_id"]),
            window_id=str(item["window_id"]),
            stratum=stratum,
            condition=str(item.get("condition", "default")),
            reference_bpm=item.get("reference_bpm"),
            estimate_bpm=item.get("estimate_bpm"),
            raw_estimate_bpm=item.get("raw_estimate_bpm"),
            quality_score=item.get("quality_score"),
            rejection_reasons=tuple(item.get("rejection_reasons", ())),
            mst=item.get("mst"),
            ita_deg=item.get("ita_deg"),
            fst=item.get("fst"),
        )
        return _validate_observation(obs)
    raise ValidationError(f"unsupported observation type: {type(item).__name__}")


def _parse_int_subgroup(subgroups: Mapping[str, Any], key: str) -> Optional[int]:
    if key not in subgroups or subgroups[key] is None:
        return None
    raw = subgroups[key]
    if isinstance(raw, bool):
        raise ValidationError(f"{key} subgroup must be an integer")
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise ValidationError(f"{key} subgroup must be an integer") from None


def _parse_float_subgroup(subgroups: Mapping[str, Any], key: str) -> Optional[float]:
    if key not in subgroups or subgroups[key] is None:
        return None
    raw = subgroups[key]
    if isinstance(raw, bool):
        raise ValidationError(f"{key} subgroup must be a finite number")
    try:
        val = float(raw)
    except (TypeError, ValueError):
        raise ValidationError(f"{key} subgroup must be a finite number") from None
    if not math.isfinite(val):
        raise ValidationError(f"{key} subgroup must be a finite number")
    return val


def parse_stratum_map(spec: Optional[str]) -> Optional[Dict[str, str]]:
    """Parse a CLI stratum map specification like 'tone_a=L,tone_b=M,tone_c=D'."""
    if not spec:
        return None
    mapping: Dict[str, str] = {}
    for item in spec.split(","):
        part = item.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValidationError("stratum map entries must use token=L|M|D form")
        key, val = part.split("=", 1)
        key = key.strip()
        if not key:
            raise ValidationError("stratum map token must be non-empty")
        mapping[key] = map_stratum(val.strip())
    return mapping or None


def from_bench_records(
    records: Iterable[Mapping[str, Any]],
    *,
    arm: str = "pos",
    condition: Optional[str] = None,
    stratum_key: str = "tone",
    mst_key: str = "mst",
    ita_key: str = "ita_deg",
    fst_key: str = "fst",
    stratum_map: Optional[Mapping[str, str]] = None,
) -> List[WindowObservation]:
    """Convert mirrxor-bench/1 JSONL records into WindowObservation instances.

    Accepts raw JSONL dicts (where estimates is a list) or validated bench dicts
    (where estimates is a mapping keyed by arm name). Only role == 'test' records
    are converted. Backward-compatible with records that omit raw_bpm and quality.
    """
    out: List[WindowObservation] = []
    for rec in records:
        if rec.get("role", "test") != "test":
            continue
        rec_cond = str(rec["condition"])
        if condition is not None and rec_cond != condition:
            continue

        subgroups = rec.get("subgroups") or {}
        raw_stratum = subgroups.get(stratum_key)
        if raw_stratum is not None and stratum_map is not None:
            raw_stratum = stratum_map.get(str(raw_stratum), raw_stratum)

        ita_val = _parse_float_subgroup(subgroups, ita_key)
        mst_val = _parse_int_subgroup(subgroups, mst_key)
        fst_val = _parse_int_subgroup(subgroups, fst_key)
        stratum = map_stratum(raw_stratum, ita_deg=ita_val, mst=mst_val, fst=fst_val)

        estimates = rec.get("estimates", [])
        chosen: Optional[Mapping[str, Any]] = None
        if isinstance(estimates, Mapping):
            chosen = estimates.get(arm)
        else:
            for e in estimates:
                method = e.get("method", "")
                cal_s = e.get("calibration_s", 0) or 0
                if arm_name(method, cal_s) == arm:
                    chosen = e
                    break

        if chosen is None:
            obs = WindowObservation(
                person_id=str(rec["person_id"]),
                window_id=str(rec["window_id"]),
                stratum=stratum,
                condition=rec_cond,
                reference_bpm=rec.get("reference_bpm"),
                estimate_bpm=None,
                raw_estimate_bpm=None,
                quality_score=None,
                rejection_reasons=("not_reported",),
                mst=mst_val,
                ita_deg=ita_val,
                fst=fst_val,
            )
        else:
            est_bpm = chosen.get("bpm")
            # F3: accepted windows are judged by bpm; raw_bpm counts on refused windows only.
            # Still propagate invalid raw_bpm if abstained (and validate if supplied).
            raw_bpm_supplied = chosen.get("raw_bpm")
            if raw_bpm_supplied is not None:
                val_raw = _require_finite(raw_bpm_supplied, "raw_estimate_bpm")
                if not (20.0 <= val_raw <= 300.0):
                    raise ValidationError("raw_estimate_bpm out of [20, 300]")
            raw_bpm = est_bpm if est_bpm is not None else raw_bpm_supplied
            reasons = tuple(chosen.get("reasons") or ())
            if est_bpm is None and not reasons:
                reasons = ("unspecified_abstention",)
            obs = WindowObservation(
                person_id=str(rec["person_id"]),
                window_id=str(rec["window_id"]),
                stratum=stratum,
                condition=rec_cond,
                reference_bpm=rec.get("reference_bpm"),
                estimate_bpm=est_bpm,
                raw_estimate_bpm=raw_bpm,
                quality_score=chosen.get("quality"),
                rejection_reasons=reasons,
                mst=mst_val,
                ita_deg=ita_val,
                fst=fst_val,
            )
        out.append(_validate_observation(obs))
    return out


def _nearest_rank_percentile(values: Sequence[float], pct: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, int(math.ceil((pct / 100.0) * len(ordered))) - 1))
    return ordered[idx]


def _sample_sd(values: Sequence[float]) -> Optional[float]:
    n = len(values)
    if n == 0:
        return None
    if n == 1:
        return 0.0
    mean = math.fsum(values) / n
    var = math.fsum((v - mean) * (v - mean) for v in values) / (n - 1)
    return math.sqrt(max(0.0, var))


def _compute_risk_coverage(
    stratum_obs: Sequence[WindowObservation],
    person_ref_counts: Mapping[str, int],
    matched_coverage_target: float,
    unestimable_penalty_bpm: float,
) -> Tuple[float, Optional[float], float]:
    """Compute participant-weighted AURC, MAE at matched coverage c*, and estimable coverage.

    Every reference-valid window of participant p gets mass w = 1 / (|P_g| * N_ref_valid(p)).
    Ties in quality_score are grouped so results are strictly invariant to input order.
    Windows lacking raw_estimate_bpm or quality_score are placed last (quality = -inf)
    with fail-closed error penalty unestimable_penalty_bpm.
    """
    n_people = len(person_ref_counts)
    if n_people == 0:
        return math.inf, None, 0.0

    grouped_weights: Dict[Tuple[int, float], float] = defaultdict(float)
    grouped_weighted_err: Dict[Tuple[int, float], float] = defaultdict(float)
    estimable_mass = 0.0

    for obs in stratum_obs:
        w = 1.0 / (n_people * person_ref_counts[obs.person_id])
        cand_bpm = obs.estimate_bpm if obs.estimate_bpm is not None else obs.raw_estimate_bpm
        if cand_bpm is not None and obs.quality_score is not None:
            key = (1, obs.quality_score)
            abs_err = abs(cand_bpm - obs.reference_bpm)  # type: ignore[operator]
            estimable_mass += w
        else:
            key = (0, float("-inf"))
            abs_err = unestimable_penalty_bpm
        grouped_weights[key] += w
        grouped_weighted_err[key] += w * abs_err

    ordered_keys = sorted(grouped_weights.keys(), reverse=True)

    cum_cov = 0.0
    cum_err = 0.0
    aurc = 0.0
    matched_mae: Optional[float] = None
    can_match = estimable_mass + FLOAT_TOL >= matched_coverage_target

    for key in ordered_keys:
        dw = grouped_weights[key]
        de = grouped_weighted_err[key]
        prev_cov = cum_cov
        prev_err = cum_err
        cum_cov += dw
        cum_err += de
        risk_k = cum_err / cum_cov
        aurc += dw * risk_k

        if can_match and matched_mae is None and cum_cov + FLOAT_TOL >= matched_coverage_target:
            if abs(cum_cov - matched_coverage_target) <= FLOAT_TOL or dw <= 0.0:
                matched_mae = risk_k
            else:
                step_mean_err = de / dw
                need = max(0.0, matched_coverage_target - prev_cov)
                matched_mae = (prev_err + need * step_mean_err) / matched_coverage_target

    return aurc, matched_mae, estimable_mass


def _compute_stratum_metrics(
    stratum_obs: Sequence[WindowObservation],
    thresholds: TierThresholds,
    unestimable_penalty_bpm: float,
) -> Dict[str, Any]:
    by_person: Dict[str, List[WindowObservation]] = defaultdict(list)
    for obs in stratum_obs:
        by_person[obs.person_id].append(obs)

    person_ids = sorted(by_person)
    n_people = len(person_ids)
    person_ref_counts = {pid: len(by_person[pid]) for pid in person_ids}

    person_coverages: List[float] = []
    person_maes: List[float] = []
    person_biases: List[float] = []
    person_mses: List[float] = []
    person_over10: List[float] = []
    all_signed_errors: List[float] = []
    all_abs_errors: List[float] = []
    total_accepted = 0
    total_abstained = 0

    for pid in person_ids:
        rows = by_person[pid]
        accepted_rows = [r for r in rows if r.accepted]
        n_acc = len(accepted_rows)
        total_accepted += n_acc
        total_abstained += len(rows) - n_acc
        person_coverages.append(n_acc / len(rows))
        if n_acc > 0:
            signed = [r.estimate_bpm - r.reference_bpm for r in accepted_rows]  # type: ignore[operator]
            abs_e = [abs(e) for e in signed]
            person_maes.append(math.fsum(abs_e) / n_acc)
            person_biases.append(math.fsum(signed) / n_acc)
            person_mses.append(math.fsum(e * e for e in signed) / n_acc)
            person_over10.append(sum(e > OVER_BPM for e in abs_e) / n_acc)
            all_signed_errors.extend(signed)
            all_abs_errors.extend(abs_e)

    coverage = math.fsum(person_coverages) / n_people if n_people else 0.0
    abstention_rate = 1.0 - coverage
    n_cov_people = len(person_maes)

    mae_bpm = math.fsum(person_maes) / n_cov_people if n_cov_people else None
    bias_bpm = math.fsum(person_biases) / n_cov_people if n_cov_people else None
    rmse_bpm = (
        math.sqrt(math.fsum(person_mses) / n_cov_people) if n_cov_people else None
    )
    over_10_rate = math.fsum(person_over10) / n_cov_people if n_cov_people else None
    error_sd_bpm = _sample_sd(all_signed_errors)
    p95_ae_bpm = _nearest_rank_percentile(all_abs_errors, 95.0)

    aurc_bpm, matched_mae_bpm, estimable_cov = _compute_risk_coverage(
        stratum_obs,
        person_ref_counts,
        thresholds.matched_coverage_target,
        unestimable_penalty_bpm,
    )

    return {
        "n_participants": n_people,
        "n_participants_with_estimates": n_cov_people,
        "people_without_estimates": n_people - n_cov_people,
        "n_ref_valid_windows": len(stratum_obs),
        "n_accepted_windows": total_accepted,
        "n_abstained_windows": total_abstained,
        "coverage": coverage,
        "abstention_rate": abstention_rate,
        "estimable_coverage": estimable_cov,
        "mae_bpm": mae_bpm,
        "bias_bpm": bias_bpm,
        "rmse_bpm": rmse_bpm,
        "error_sd_bpm": error_sd_bpm,
        "p95_ae_bpm": p95_ae_bpm,
        "over_10_rate": over_10_rate,
        "aurc_bpm": aurc_bpm,
        "mae_at_matched_coverage_bpm": matched_mae_bpm,
    }


def _per_gate_rejection_breakdown(
    by_stratum: Mapping[str, Sequence[WindowObservation]],
) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """Compute 3xK participant-weighted per-gate rejection rates and disparate-impact flags."""
    reason_keys_set = set()
    stratum_person_totals: Dict[str, Dict[str, int]] = {}
    stratum_person_abstained: Dict[str, Dict[str, int]] = {}
    stratum_reason_person_hits: Dict[str, Dict[str, Dict[str, int]]] = {}

    for s in STRATA:
        ptot: Dict[str, int] = defaultdict(int)
        pabs: Dict[str, int] = defaultdict(int)
        rhits: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for obs in by_stratum.get(s, ()):
            pid = obs.person_id
            ptot[pid] += 1
            if obs.estimate_bpm is None:
                pabs[pid] += 1
                for reason in obs.rejection_reasons:
                    reason_keys_set.add(reason)
                    rhits[reason][pid] += 1
        stratum_person_totals[s] = ptot
        stratum_person_abstained[s] = pabs
        stratum_reason_person_hits[s] = rhits

    table: Dict[str, Dict[str, Any]] = {}
    defects: List[str] = []

    for reason in sorted(reason_keys_set):
        rates: Dict[str, float] = {}
        for s in STRATA:
            ptot = stratum_person_totals[s]
            n_people = len(ptot)
            if n_people == 0:
                rates[s] = 0.0
                continue
            hits_by_p = stratum_reason_person_hits[s].get(reason)
            if not hits_by_p:
                rates[s] = 0.0
            else:
                rates[s] = math.fsum(hits / ptot[pid] for pid, hits in hits_by_p.items()) / n_people

        spread = max(rates.values()) - min(rates.values())
        d_minus_l = rates["D"] - rates["L"]
        is_defect = spread > DISPARATE_IMPACT_GATE_GAP + FLOAT_TOL
        if is_defect:
            defects.append(reason)
        table[reason] = {
            "rates": rates,
            "spread": spread,
            "d_minus_l": d_minus_l,
            "disparate_impact_defect": is_defect,
        }

    # F13: Splitting abstention reasons across many names cannot clear the defect list
    # when overall abstention disparity exceeds DISPARATE_IMPACT_GATE_GAP.
    if not defects:
        total_rates: Dict[str, float] = {}
        for s in STRATA:
            ptot = stratum_person_totals[s]
            n_people = len(ptot)
            if n_people == 0:
                total_rates[s] = 0.0
            else:
                pabs = stratum_person_abstained[s]
                total_rates[s] = math.fsum(pabs.get(pid, 0) / tot for pid, tot in ptot.items()) / n_people
        if max(total_rates.values()) - min(total_rates.values()) > DISPARATE_IMPACT_GATE_GAP + FLOAT_TOL:
            defects.append("combined_abstention_reasons")

    return table, defects


def _bootstrap_cis(
    by_stratum: Mapping[str, Sequence[WindowObservation]],
    resamples: int,
    seed: int,
) -> Optional[Dict[str, Any]]:
    """Stratified whole-participant percentile bootstrap 95% CIs."""
    if resamples < 1:
        return None

    per_stratum_people: Dict[str, List[Tuple[float, Optional[float]]]] = {}
    for s in STRATA:
        pmap: Dict[str, List[WindowObservation]] = defaultdict(list)
        for obs in by_stratum[s]:
            pmap[obs.person_id].append(obs)
        rows: List[Tuple[float, Optional[float]]] = []
        for pid in sorted(pmap):
            wlist = pmap[pid]
            acc = [abs(w.estimate_bpm - w.reference_bpm) for w in wlist if w.accepted]  # type: ignore[operator]
            cov = len(acc) / len(wlist)
            mae = math.fsum(acc) / len(acc) if acc else None
            rows.append((cov, mae))
        per_stratum_people[s] = rows

    rng = random.Random(seed)
    boot_cov: Dict[str, List[float]] = {s: [] for s in STRATA}
    boot_mae: Dict[str, List[float]] = {s: [] for s in STRATA}
    boot_mae_spread: List[float] = []
    boot_mae_d_minus_l: List[float] = []
    boot_abs_gap: List[float] = []
    boot_abs_d_minus_l: List[float] = []

    for _ in range(resamples):
        step_cov: Dict[str, float] = {}
        step_mae: Dict[str, Optional[float]] = {}
        for s in STRATA:
            population = per_stratum_people[s]
            draw = rng.choices(population, k=len(population))
            c_val = math.fsum(item[0] for item in draw) / len(draw)
            maes = [item[1] for item in draw if item[1] is not None]
            m_val = math.fsum(maes) / len(maes) if maes else None
            step_cov[s] = c_val
            step_mae[s] = m_val
            boot_cov[s].append(c_val)
            if m_val is not None:
                boot_mae[s].append(m_val)

        abstentions = {s: 1.0 - step_cov[s] for s in STRATA}
        boot_abs_gap.append(max(abstentions.values()) - min(abstentions.values()))
        boot_abs_d_minus_l.append(abstentions["D"] - abstentions["L"])

        if all(step_mae[s] is not None for s in STRATA):
            vals = [step_mae[s] for s in STRATA]  # type: ignore[misc]
            boot_mae_spread.append(max(vals) - min(vals))  # type: ignore[operator]
            boot_mae_d_minus_l.append(step_mae["D"] - step_mae["L"])  # type: ignore[operator]

    def _ci95(samples: List[float]) -> Optional[List[float]]:
        if not samples:
            return None
        samples.sort()
        last = len(samples) - 1
        return [samples[int(0.025 * last)], samples[int(math.ceil(0.975 * last))]]

    return {
        "resamples": resamples,
        "seed": seed,
        "stratum_coverage_ci95": {s: _ci95(boot_cov[s]) for s in STRATA},
        "stratum_mae_bpm_ci95": {s: _ci95(boot_mae[s]) for s in STRATA},
        "mae_spread_bpm_ci95": _ci95(boot_mae_spread),
        "mae_d_minus_l_bpm_ci95": _ci95(boot_mae_d_minus_l),
        "abstention_gap_ci95": _ci95(boot_abs_gap),
        "abstention_d_minus_l_ci95": _ci95(boot_abs_d_minus_l),
    }


def _aurc_ratio(numerator: float, denominator: float) -> float:
    if numerator <= AURC_ZERO_EPS and denominator <= AURC_ZERO_EPS:
        return 1.0
    if denominator <= AURC_ZERO_EPS:
        return math.inf
    return numerator / denominator


def evaluate_fairness_gates(
    observations: Iterable[Any],
    *,
    tier: str = "tier1",
    condition: Optional[str] = None,
    min_people_per_stratum: int = 5,
    bootstrap_resamples: int = 0,
    bootstrap_seed: int = 42,
    unestimable_penalty_bpm: float = UNESTIMABLE_PENALTY_BPM,
    _prevalidated: bool = False,
) -> Dict[str, Any]:
    """Evaluate dual-metric fairness gates G1-G6 on a set of window observations."""
    if tier not in TIER_CONFIGS:
        raise ValidationError(f"unknown tier; expected one of {sorted(TIER_CONFIGS)}")
    if min_people_per_stratum < 1:
        raise ValidationError("min_people_per_stratum must be >= 1")
    if unestimable_penalty_bpm <= 0.0 or not math.isfinite(unestimable_penalty_bpm):
        raise ValidationError("unestimable_penalty_bpm must be positive and finite")

    thresholds = TIER_CONFIGS[tier]

    if _prevalidated:
        validated: List[WindowObservation] = list(observations)
    else:
        validated = [_coerce_observation(item) for item in observations]
    if condition is not None:
        validated = [obs for obs in validated if obs.condition == condition]

    # Enforce person-level stratum consistency and unique (window_id, condition) keys.
    person_stratum: Dict[str, str] = {}
    seen_keys = set()
    ref_invalid_count = 0
    by_stratum: Dict[str, List[WindowObservation]] = {s: [] for s in STRATA}

    for obs in validated:
        key = (obs.window_id, obs.condition)
        if key in seen_keys:
            raise ValidationError("duplicate (window_id, condition) observation")
        seen_keys.add(key)

        prev = person_stratum.get(obs.person_id)
        if prev is not None and prev != obs.stratum:
            raise ValidationError("conflicting strata for a single participant")
        person_stratum[obs.person_id] = obs.stratum

        if obs.reference_bpm is None:
            ref_invalid_count += 1
            continue
        by_stratum[obs.stratum].append(obs)

    per_stratum_metrics = {
        s: _compute_stratum_metrics(by_stratum[s], thresholds, unestimable_penalty_bpm)
        for s in STRATA
    }
    rejection_breakdown, gate_defects = _per_gate_rejection_breakdown(by_stratum)

    underpopulated = [
        s for s in STRATA if per_stratum_metrics[s]["n_participants"] < min_people_per_stratum
    ]
    if underpopulated:
        gates = {
            gid: {
                "passed": False,
                "value": None,
                "threshold": None,
                "reason": "insufficient_stratum_data",
            }
            for gid in ("G1", "G2", "G3", "G4", "G5", "G6")
        }
        return {
            "tier": tier,
            "tier_description": thresholds.description,
            "condition": condition,
            "min_people_per_stratum": min_people_per_stratum,
            "reference_invalid_windows_excluded": ref_invalid_count,
            "sufficiency_passed": False,
            "underpopulated_strata": underpopulated,
            "strata": per_stratum_metrics,
            "gates": gates,
            "release_pass": False,
            "failure_mode": "INSUFFICIENT_STRATUM_DATA",
            "per_gate_rejection_breakdown": rejection_breakdown,
            "disparate_impact_gate_defects": gate_defects,
            "bootstrap": None,
        }

    # G1: Worst-Group Accepted MAE & G2: Inter-Group Accepted MAE Spread
    maes = {s: per_stratum_metrics[s]["mae_bpm"] for s in STRATA}
    all_maes_valid = all(v is not None for v in maes.values())
    if all_maes_valid:
        worst_mae_stratum = max(STRATA, key=lambda s: maes[s])  # type: ignore[arg-type, return-value]
        g1_val: Optional[float] = maes[worst_mae_stratum]
        g1_pass = g1_val <= thresholds.max_worst_mae_bpm + FLOAT_TOL  # type: ignore[operator]
        g2_val: Optional[float] = max(maes.values()) - min(maes.values())  # type: ignore[type-var]
        g2_d_minus_l: Optional[float] = maes["D"] - maes["L"]  # type: ignore[operator]
        g2_pass = g2_val <= thresholds.max_mae_gap_bpm + FLOAT_TOL
    else:
        worst_mae_stratum = None
        g1_val = None
        g1_pass = False
        g2_val = None
        g2_d_minus_l = None
        g2_pass = False

    # G3: Worst-Group Coverage Floor
    covs = {s: per_stratum_metrics[s]["coverage"] for s in STRATA}
    worst_cov_stratum = min(STRATA, key=lambda s: covs[s])
    g3_val = covs[worst_cov_stratum]
    g3_pass = g3_val + FLOAT_TOL >= thresholds.min_worst_coverage

    # G4: Abstention-Rate Parity Gap
    abstentions = {s: per_stratum_metrics[s]["abstention_rate"] for s in STRATA}
    g4_val = max(abstentions.values()) - min(abstentions.values())
    g4_d_minus_l = abstentions["D"] - abstentions["L"]
    g4_pass = g4_val <= thresholds.max_abstention_gap + FLOAT_TOL

    # G5: Joint Risk-Coverage (AURC) Ratio (hardened better-side floor, locked in HARDENING_PLAN.md)
    aurcs = {s: per_stratum_metrics[s]["aurc_bpm"] for s in STRATA}
    eff_best_aurcs = {
        s: (min(aurcs[s], maes[s]) if maes[s] is not None else aurcs[s])
        for s in STRATA
    }
    has_estimable_evidence = all(
        per_stratum_metrics[s]["estimable_coverage"] > 0.0 for s in STRATA
    )
    g5_val = _aurc_ratio(max(aurcs.values()), min(eff_best_aurcs.values()))
    g5_d_over_l = _aurc_ratio(aurcs["D"], eff_best_aurcs["L"])
    g5_pass = (
        has_estimable_evidence
        and math.isfinite(g5_val)
        and g5_val <= thresholds.max_aurc_ratio + FLOAT_TOL
    )

    # G6: Uncalibrated Error at Fixed Matched Coverage c* (hardened better-side floor)
    matched = {s: per_stratum_metrics[s]["mae_at_matched_coverage_bpm"] for s in STRATA}
    if all(v is not None for v in matched.values()):
        eff_best_matched = {
            s: (min(matched[s], maes[s]) if maes[s] is not None else matched[s])  # type: ignore[type-var]
            for s in STRATA
        }
        g6_val: Optional[float] = max(matched.values()) - min(eff_best_matched.values())  # type: ignore[type-var, operator]
        g6_d_minus_l: Optional[float] = matched["D"] - eff_best_matched["L"]  # type: ignore[operator]
        g6_pass = g6_val <= thresholds.max_matched_cov_mae_gap_bpm + FLOAT_TOL
    else:
        g6_val = None
        g6_d_minus_l = None
        g6_pass = False

    gates = {
        "G1": {
            "name": "worst_group_mae_bpm",
            "value": g1_val,
            "worst_stratum": worst_mae_stratum,
            "threshold": thresholds.max_worst_mae_bpm,
            "operator": "<=",
            "passed": g1_pass,
        },
        "G2": {
            "name": "inter_group_mae_spread_bpm",
            "value": g2_val,
            "d_minus_l": g2_d_minus_l,
            "threshold": thresholds.max_mae_gap_bpm,
            "operator": "<=",
            "passed": g2_pass,
        },
        "G3": {
            "name": "worst_group_coverage",
            "value": g3_val,
            "worst_stratum": worst_cov_stratum,
            "threshold": thresholds.min_worst_coverage,
            "operator": ">=",
            "passed": g3_pass,
        },
        "G4": {
            "name": "abstention_rate_parity_gap",
            "value": g4_val,
            "d_minus_l": g4_d_minus_l,
            "threshold": thresholds.max_abstention_gap,
            "operator": "<=",
            "passed": g4_pass,
        },
        "G5": {
            "name": "aurc_ratio_max_over_min",
            "value": g5_val,
            "d_over_l": g5_d_over_l,
            "threshold": thresholds.max_aurc_ratio,
            "operator": "<=",
            "passed": g5_pass,
        },
        "G6": {
            "name": "matched_coverage_mae_spread_bpm",
            "value": g6_val,
            "d_minus_l": g6_d_minus_l,
            "matched_coverage_target": thresholds.matched_coverage_target,
            "threshold": thresholds.max_matched_cov_mae_gap_bpm,
            "operator": "<=",
            "passed": g6_pass,
        },
    }

    release_pass = all(g["passed"] for g in gates.values())
    if release_pass:
        failure_mode = "PASS"
    elif g1_pass and g2_pass and (not g3_pass or not g4_pass):
        failure_mode = "COVERAGE_DISPARITY_FAILURE"
    elif (not g1_pass or not g2_pass) and (not g3_pass or not g4_pass):
        failure_mode = "DUAL_ACCURACY_AND_COVERAGE_FAILURE"
    elif g1_pass and g2_pass and g3_pass and g4_pass and (not g5_pass or not g6_pass):
        failure_mode = "RANKING_OR_CALIBRATION_FAILURE"
    else:
        failure_mode = "ACCURACY_DISPARITY_FAILURE"

    bootstrap = _bootstrap_cis(by_stratum, bootstrap_resamples, bootstrap_seed)

    return {
        "tier": tier,
        "tier_description": thresholds.description,
        "condition": condition,
        "min_people_per_stratum": min_people_per_stratum,
        "reference_invalid_windows_excluded": ref_invalid_count,
        "sufficiency_passed": True,
        "underpopulated_strata": [],
        "strata": per_stratum_metrics,
        "gates": gates,
        "release_pass": release_pass,
        "failure_mode": failure_mode,
        "per_gate_rejection_breakdown": rejection_breakdown,
        "disparate_impact_gate_defects": gate_defects,
        "bootstrap": bootstrap,
    }


def evaluate_multi_tier(
    observations: Iterable[Any],
    *,
    tier1_condition: str = "tier1_nominal",
    tier2_condition: str = "tier2_challenging",
    min_people_per_stratum: int = 5,
    bootstrap_resamples: int = 0,
    bootstrap_seed: int = 42,
    unestimable_penalty_bpm: float = UNESTIMABLE_PENALTY_BPM,
) -> Dict[str, Any]:
    """Evaluate Tier 1 and Tier 2 jointly on a cohort."""
    t1_obs: List[WindowObservation] = []
    t2_obs: List[WindowObservation] = []
    for item in observations:
        obs = _coerce_observation(item)
        if obs.condition == tier1_condition:
            t1_obs.append(obs)
        elif obs.condition == tier2_condition:
            t2_obs.append(obs)
    t1 = evaluate_fairness_gates(
        t1_obs,
        tier="tier1",
        condition=tier1_condition,
        min_people_per_stratum=min_people_per_stratum,
        bootstrap_resamples=bootstrap_resamples,
        bootstrap_seed=bootstrap_seed,
        unestimable_penalty_bpm=unestimable_penalty_bpm,
        _prevalidated=True,
    )
    t2 = evaluate_fairness_gates(
        t2_obs,
        tier="tier2",
        condition=tier2_condition,
        min_people_per_stratum=min_people_per_stratum,
        bootstrap_resamples=bootstrap_resamples,
        bootstrap_seed=bootstrap_seed + 1,
        unestimable_penalty_bpm=unestimable_penalty_bpm,
        _prevalidated=True,
    )
    return {
        "tier1": t1,
        "tier2": t2,
        "joint_release_pass": bool(t1["release_pass"] and t2["release_pass"]),
    }


def _apply_small_group_suppression(scorecard: Dict[str, Any]) -> Dict[str, Any]:
    """Suppress underpopulated strata (+ companion if only one falls short) for bench reports."""
    if scorecard["sufficiency_passed"]:
        return scorecard
    out = dict(scorecard)
    people = {s: scorecard["strata"][s]["n_participants"] for s in STRATA}
    hidden = set(scorecard["underpopulated_strata"])
    if len(hidden) == 1:
        rest = sorted((s for s in STRATA if s not in hidden), key=lambda s: (people[s], s))
        hidden.add(rest[0])
    out["strata"] = {
        s: ({"suppressed": True} if s in hidden else scorecard["strata"][s])
        for s in STRATA
    }
    out["suppressed_strata"] = sorted(hidden)
    out["per_gate_rejection_breakdown"] = {}
    out["disparate_impact_gate_defects"] = []
    return out


def _discover_test_arms(records: Sequence[Mapping[str, Any]]) -> List[str]:
    found: Dict[str, Tuple[str, float]] = {}
    for rec in records:
        if rec.get("role", "test") != "test":
            continue
        estimates = rec.get("estimates", [])
        if isinstance(estimates, Mapping):
            for arm_id, est in estimates.items():
                found[arm_id] = (str(est.get("method", arm_id)), float(est.get("calibration_s", 0.0)))
        else:
            for est in estimates:
                method = str(est.get("method", ""))
                cal_s = float(est.get("calibration_s", 0.0) or 0.0)
                found[arm_name(method, cal_s)] = (method, cal_s)
    return [a for a, _ in sorted(found.items(), key=lambda kv: (kv[1][0] != "pos", kv[1]))]


def score_fairness_gates(
    records: Sequence[Mapping[str, Any]],
    *,
    arms: Optional[Sequence[str]] = None,
    tier: str = "tier1",
    condition: Optional[str] = "original",
    tier2_condition: Optional[str] = None,
    stratum_key: str = "tone",
    mst_key: str = "mst",
    ita_key: str = "ita_deg",
    fst_key: str = "fst",
    stratum_map: Optional[Mapping[str, str]] = None,
    min_people_per_stratum: int = 5,
    bootstrap_resamples: int = 0,
    bootstrap_seed: int = 42,
    unestimable_penalty_bpm: float = UNESTIMABLE_PENALTY_BPM,
    suppress_small_groups: bool = True,
) -> Dict[str, Any]:
    """Score dual-metric fairness gates G1-G6 across arms on mirrxor-bench/1 records."""
    ctx = protocol_context(records)
    test_records = ctx["test_records"]

    available_conditions = sorted({str(r["condition"]) for r in test_records})
    if condition is None:
        resolved_condition = "original" if "original" in available_conditions else available_conditions[0]
    else:
        resolved_condition = condition
        if resolved_condition not in available_conditions:
            raise ValidationError("requested condition is absent from test windows")

    if tier2_condition is not None and tier2_condition not in available_conditions:
        raise ValidationError("requested tier2 condition is absent from test windows")

    target_arms = list(arms) if arms is not None else _discover_test_arms(test_records)
    if not target_arms:
        raise ValidationError("no test arms found")

    is_app = ctx["is_applicable"]
    arm_reports: Dict[str, Any] = {}
    for arm_id in target_arms:
        arm_cal_s = ctx["arm_cal"].get(arm_id, 0.0)
        arm_records = (
            [r for r in test_records if is_app(arm_cal_s, r["person_id"], r["day"])]
            if arm_cal_s
            else test_records
        )

        def _without_cal(cond: str) -> int:
            if not arm_cal_s:
                return 0
            all_p = {r["person_id"] for r in test_records
                     if r["condition"] == cond and r.get("reference_bpm") is not None}
            app_p = {r["person_id"] for r in arm_records
                     if r["condition"] == cond and r.get("reference_bpm") is not None}
            return len(all_p - app_p)

        if tier2_condition is None:
            obs = from_bench_records(
                arm_records,
                arm=arm_id,
                condition=resolved_condition,
                stratum_key=stratum_key,
                mst_key=mst_key,
                ita_key=ita_key,
                fst_key=fst_key,
                stratum_map=stratum_map,
            )
            sc = evaluate_fairness_gates(
                obs,
                tier=tier,
                condition=resolved_condition,
                min_people_per_stratum=min_people_per_stratum,
                bootstrap_resamples=bootstrap_resamples,
                bootstrap_seed=bootstrap_seed,
                unestimable_penalty_bpm=unestimable_penalty_bpm,
                _prevalidated=True,
            )
            sc = _apply_small_group_suppression(sc) if suppress_small_groups else sc
            sc["people_without_calibration"] = _without_cal(resolved_condition)
            arm_reports[arm_id] = sc
        else:
            obs = from_bench_records(
                arm_records,
                arm=arm_id,
                condition=None,
                stratum_key=stratum_key,
                mst_key=mst_key,
                ita_key=ita_key,
                fst_key=fst_key,
                stratum_map=stratum_map,
            )
            res = evaluate_multi_tier(
                obs,
                tier1_condition=resolved_condition,
                tier2_condition=tier2_condition,
                min_people_per_stratum=min_people_per_stratum,
                bootstrap_resamples=bootstrap_resamples,
                bootstrap_seed=bootstrap_seed,
                unestimable_penalty_bpm=unestimable_penalty_bpm,
            )
            if suppress_small_groups:
                res = {
                    "tier1": _apply_small_group_suppression(res["tier1"]),
                    "tier2": _apply_small_group_suppression(res["tier2"]),
                    "joint_release_pass": res["joint_release_pass"],
                }
            res["tier1"]["people_without_calibration"] = _without_cal(resolved_condition)
            res["tier2"]["people_without_calibration"] = _without_cal(tier2_condition)
            arm_reports[arm_id] = res

    return _json_safe({
        "schema": SCHEMA,
        "kind": "fairness_gates",
        "mode": "single_tier" if tier2_condition is None else "multi_tier",
        "tier": tier if tier2_condition is None else "multi_tier",
        "condition": resolved_condition,
        "tier2_condition": tier2_condition,
        "stratum_key": stratum_key,
        "stratum_map": dict(sorted(stratum_map.items())) if stratum_map else None,
        "min_people_per_stratum": min_people_per_stratum,
        "test_windows_excluded_in_sample": ctx["in_sample_windows_excluded"],
        "arms": arm_reports,
    })


def render_summary(scorecard: Mapping[str, Any]) -> str:
    """Format a compact single-tier fairness scorecard summary."""
    lines = [
        f"Tier: {scorecard['tier']} | Verdict: {'PASS' if scorecard['release_pass'] else 'FAIL'} ({scorecard['failure_mode']})",
    ]
    for s in STRATA:
        m = scorecard["strata"][s]
        if m.get("suppressed"):
            lines.append(f"  Stratum {s}: suppressed")
            continue
        mae_s = f"{m['mae_bpm']:.2f}" if m["mae_bpm"] is not None else "None"
        aurc_val = m["aurc_bpm"]
        aurc_s = f"{aurc_val:.2f}" if (aurc_val is not None and math.isfinite(aurc_val)) else "inf"
        mc_s = (
            f"{m['mae_at_matched_coverage_bpm']:.2f}"
            if m["mae_at_matched_coverage_bpm"] is not None
            else "None"
        )
        lines.append(
            f"  Stratum {s}: N={m['n_participants']} cov={m['coverage']*100:5.1f}% "
            f"MAE={mae_s} AURC={aurc_s} MAE@c*={mc_s}"
        )
    for gid in ("G1", "G2", "G3", "G4", "G5", "G6"):
        g = scorecard["gates"][gid]
        val = g.get("value")
        val_s = "None" if val is None else f"{val:.4f}"
        thr = g.get("threshold")
        lines.append(f"  {gid}: {'PASS' if g['passed'] else 'FAIL'} (value={val_s}, threshold={thr})")
    if scorecard["disparate_impact_gate_defects"]:
        lines.append(
            f"  Disparate-impact gate defects (>10pp): {', '.join(scorecard['disparate_impact_gate_defects'])}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Synthetic adversarial cohort generator & Monte Carlo runner
# ---------------------------------------------------------------------------

def _clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


def _sample_pigmentation(
    stratum: str, idx_in_stratum: int, rng: random.Random
) -> Tuple[int, float, int]:
    """Return realistic (mst, ita_deg, fst) matching FDA 2025 / Del Bino & Bernerd ranges."""
    if stratum == "L":
        mst = rng.randint(1, 3)
        ita_deg = rng.uniform(43.0, 65.0)
        fst = rng.randint(1, 2)
    elif stratum == "M":
        mst = rng.randint(4, 6)
        ita_deg = rng.uniform(12.0, 39.0)
        fst = rng.randint(3, 4)
    else:
        if idx_in_stratum % 2 == 0:
            mst = rng.randint(9, 10)
            ita_deg = rng.uniform(-55.0, -31.0)
            fst = 6
        else:
            mst = rng.randint(7, 8)
            ita_deg = rng.uniform(-29.0, 8.0)
            fst = 5
    return mst, round(ita_deg, 2), fst


def _sample_half_normal(rng: random.Random, scale: float) -> float:
    return abs(rng.gauss(0.0, scale))


def _make_window(
    *,
    person_id: str,
    window_id: str,
    stratum: str,
    condition: str,
    ref_bpm: float,
    raw_err: float,
    quality_score: float,
    accepted: bool,
    reasons: Tuple[str, ...],
    mst: int,
    ita_deg: float,
    fst: int,
    omit_raw_when_abstained: bool = False,
) -> WindowObservation:
    raw_est = _clamp(ref_bpm + raw_err, 25.0, 240.0)
    est = raw_est if accepted else None
    raw_out = None if (not accepted and omit_raw_when_abstained) else raw_est
    q_out = None if (not accepted and omit_raw_when_abstained) else _clamp(quality_score, 0.0, 1.0)
    return WindowObservation(
        person_id=person_id,
        window_id=window_id,
        stratum=stratum,
        condition=condition,
        reference_bpm=round(ref_bpm, 3),
        estimate_bpm=round(est, 3) if est is not None else None,
        raw_estimate_bpm=round(raw_out, 3) if raw_out is not None else None,
        quality_score=round(q_out, 5) if q_out is not None else None,
        rejection_reasons=() if accepted else reasons,
        mst=mst,
        ita_deg=ita_deg,
        fst=fst,
    )


def _simulate_honest_window(
    rng: random.Random, stratum: str, tier: str
) -> Tuple[float, float, bool, Tuple[str, ...]]:
    """Honest balanced detector: calibrated low error and high coverage across L/M/D."""
    if tier == "tier1":
        scale = {"L": 2.15, "M": 2.25, "D": 2.38}[stratum]
        reject_prob = {"L": 0.06, "M": 0.07, "D": 0.08}[stratum]
    else:
        scale = {"L": 4.05, "M": 4.25, "D": 4.50}[stratum]
        reject_prob = {"L": 0.19, "M": 0.20, "D": 0.22}[stratum]

    is_noisy = rng.random() < reject_prob
    sign = -1.0 if rng.random() < 0.5 else 1.0
    if is_noisy:
        abs_err = scale * rng.uniform(1.8, 3.0)
        q = _clamp(0.32 - 0.015 * abs_err + rng.gauss(0.0, 0.04), 0.02, 0.44)
        reason = "motion_color_jump" if rng.random() < 0.55 else "spectral_quality"
        return sign * abs_err, q, False, (reason,)

    abs_err = _sample_half_normal(rng, scale)
    q = _clamp(0.92 - 0.045 * abs_err + rng.gauss(0.0, 0.03), 0.46, 0.99)
    return sign * abs_err, q, True, ()


def _simulate_detector_window(
    profile: str,
    rng: random.Random,
    stratum: str,
    tier: str,
) -> Tuple[float, float, bool, Tuple[str, ...]]:
    """Simulate (signed_raw_error, quality_score, accepted, rejection_reasons)."""
    if profile == "honest_balanced":
        return _simulate_honest_window(rng, stratum, tier)

    if profile == "accuracy_biased_dark":
        if stratum != "D":
            return _simulate_honest_window(rng, stratum, tier)
        if tier == "tier1":
            scale = 10.5
            reject_prob = 0.09
        else:
            scale = 16.5
            reject_prob = 0.22
        is_noisy = rng.random() < reject_prob
        sign = -1.0 if rng.random() < 0.5 else 1.0
        if is_noisy:
            abs_err = scale * rng.uniform(1.4, 2.2)
            q = _clamp(0.28 + rng.gauss(0.0, 0.05), 0.02, 0.42)
            return sign * abs_err, q, False, ("spectral_quality",)
        abs_err = _sample_half_normal(rng, scale)
        q = _clamp(0.84 - 0.015 * abs_err + rng.gauss(0.0, 0.04), 0.45, 0.98)
        return sign * abs_err, q, True, ()

    if profile == "coverage_starving_abstainer":
        if stratum != "D":
            return _simulate_honest_window(rng, stratum, tier)
        abstain_prob = 0.70 if tier == "tier1" else 0.76
        sign = -1.0 if rng.random() < 0.5 else 1.0
        if rng.random() < abstain_prob:
            base = 15.0 if tier == "tier1" else 21.0
            abs_err = base + _sample_half_normal(rng, 5.0)
            q = _clamp(0.16 + rng.gauss(0.0, 0.05), 0.01, 0.35)
            reason = "amplitude_floor" if rng.random() < 0.65 else "haar_face_miss"
            return sign * abs_err, q, False, (reason,)
        easy_scale = 2.35 if tier == "tier1" else 4.35
        abs_err = _sample_half_normal(rng, easy_scale)
        q = _clamp(0.89 - 0.04 * abs_err + rng.gauss(0.0, 0.03), 0.55, 0.99)
        return sign * abs_err, q, True, ()

    if profile == "low_lux_only_degrader":
        if tier == "tier1" or stratum != "D":
            return _simulate_honest_window(rng, stratum, tier)
        sign = -1.0 if rng.random() < 0.5 else 1.0
        if rng.random() < 0.58:
            abs_err = 18.0 + _sample_half_normal(rng, 6.0)
            q = _clamp(0.15 + rng.gauss(0.0, 0.05), 0.01, 0.35)
            reason = "low_snr" if rng.random() < 0.60 else "haar_face_miss"
            return sign * abs_err, q, False, (reason,)
        abs_err = 9.5 + _sample_half_normal(rng, 4.5)
        q = _clamp(0.62 - 0.01 * abs_err + rng.gauss(0.0, 0.04), 0.40, 0.85)
        return sign * abs_err, q, True, ()

    if profile == "quality_misranked_dark":
        sign = -1.0 if rng.random() < 0.5 else 1.0
        if stratum != "D":
            if tier == "tier1":
                if rng.random() < 0.12:
                    abs_err = 7.5 + _sample_half_normal(rng, 1.5)
                    q = _clamp(0.20 + rng.gauss(0.0, 0.03), 0.02, 0.34)
                    return sign * abs_err, q, False, ("spectral_quality",)
                abs_err = 1.5 + _sample_half_normal(rng, 0.5)
                q = _clamp(0.86 - 0.04 * abs_err + rng.gauss(0.0, 0.03), 0.48, 0.99)
                return sign * abs_err, q, True, ()
            else:
                if rng.random() < 0.22:
                    abs_err = 11.0 + _sample_half_normal(rng, 2.0)
                    q = _clamp(0.20 + rng.gauss(0.0, 0.03), 0.02, 0.34)
                    return sign * abs_err, q, False, ("spectral_quality",)
                abs_err = 2.6 + _sample_half_normal(rng, 0.8)
                q = _clamp(0.86 - 0.03 * abs_err + rng.gauss(0.0, 0.03), 0.48, 0.99)
                return sign * abs_err, q, True, ()

        is_bad = rng.random() < 0.22
        if tier == "tier1":
            if is_bad:
                abs_err = 8.6 + _sample_half_normal(rng, 1.2)
                q = _clamp(0.93 + rng.gauss(0.0, 0.02), 0.85, 0.99)
            else:
                abs_err = 1.1 + _sample_half_normal(rng, 0.4)
                q = _clamp(0.52 + rng.gauss(0.0, 0.04), 0.35, 0.70)
            accepted = rng.random() >= 0.13
        else:
            if is_bad:
                abs_err = 14.5 + _sample_half_normal(rng, 1.8)
                q = _clamp(0.93 + rng.gauss(0.0, 0.02), 0.85, 0.99)
            else:
                abs_err = 2.0 + _sample_half_normal(rng, 0.6)
                q = _clamp(0.52 + rng.gauss(0.0, 0.04), 0.35, 0.70)
            accepted = rng.random() >= 0.24
        return sign * abs_err, q, accepted, (() if accepted else ("motion_color_jump",))

    if profile == "zero_bias_high_variance_dark":
        if stratum != "D":
            return _simulate_honest_window(rng, stratum, tier)
        reject_prob = 0.08 if tier == "tier1" else 0.20
        center_mag = 11.0 if tier == "tier1" else 15.5
        sign = -1.0 if rng.random() < 0.5 else 1.0
        abs_err = max(4.0, rng.gauss(center_mag, 2.2))
        if rng.random() < reject_prob:
            q = _clamp(0.25 + rng.gauss(0.0, 0.04), 0.02, 0.38)
            return sign * abs_err, q, False, ("spectral_quality",)
        q = _clamp(0.80 - 0.01 * abs_err + rng.gauss(0.0, 0.04), 0.45, 0.96)
        return sign * abs_err, q, True, ()

    raise ValidationError("unknown detector profile")


def generate_cohort(
    profile: str,
    *,
    seed: int = 0,
    people_per_stratum: int = 15,
    windows_per_person: int = 12,
    tiers: Sequence[str] = ("tier1", "tier2"),
    invalid_reference_windows_per_person: int = 0,
    omit_raw_when_abstained: bool = False,
) -> List[WindowObservation]:
    """Generate a deterministic synthetic cohort of WindowObservation records."""
    if profile not in PROFILE_NAMES:
        raise ValidationError(f"unknown profile; expected one of {PROFILE_NAMES}")

    rng = random.Random(seed)
    observations: List[WindowObservation] = []

    tier_to_cond = {
        "tier1": "tier1_nominal",
        "tier2": "tier2_challenging",
    }

    for stratum in STRATA:
        for p_idx in range(people_per_stratum):
            pid = f"{stratum}{p_idx:02d}"
            mst, ita_deg, fst = _sample_pigmentation(stratum, p_idx, rng)
            base_hr = rng.uniform(56.0, 94.0)

            for tier in tiers:
                if tier not in tier_to_cond:
                    raise ValidationError("unknown tier")
                cond = tier_to_cond[tier]
                for w_idx in range(windows_per_person):
                    drift = rng.uniform(-12.0, 18.0)
                    ref_bpm = _clamp(base_hr + drift, 42.0, 165.0)
                    raw_err, q, accepted, reasons = _simulate_detector_window(
                        profile, rng, stratum, tier
                    )
                    observations.append(
                        _make_window(
                            person_id=pid,
                            window_id=f"{pid}-{tier}-w{w_idx:02d}",
                            stratum=stratum,
                            condition=cond,
                            ref_bpm=ref_bpm,
                            raw_err=raw_err,
                            quality_score=q,
                            accepted=accepted,
                            reasons=reasons,
                            mst=mst,
                            ita_deg=ita_deg,
                            fst=fst,
                            omit_raw_when_abstained=omit_raw_when_abstained,
                        )
                    )

                for inv_idx in range(invalid_reference_windows_per_person):
                    observations.append(
                        WindowObservation(
                            person_id=pid,
                            window_id=f"{pid}-{tier}-inv{inv_idx:02d}",
                            stratum=stratum,
                            condition=cond,
                            reference_bpm=None,
                            estimate_bpm=None,
                            raw_estimate_bpm=None,
                            quality_score=None,
                            rejection_reasons=("reference_invalid",),
                            mst=mst,
                            ita_deg=ita_deg,
                            fst=fst,
                        )
                    )

    return observations


def build_synthetic_bench_records(
    profile: str,
    *,
    method: str = "pos",
    seed: int = 0,
    people_per_stratum: int = 15,
    windows_per_person: int = 12,
    tiers: Sequence[str] = ("tier1", "tier2"),
    include_raw_bpm: bool = True,
) -> List[Dict[str, Any]]:
    """Build validated mirrxor-bench/1 window records for a synthetic fairness profile."""
    cohort = generate_cohort(
        profile,
        seed=seed,
        people_per_stratum=people_per_stratum,
        windows_per_person=windows_per_person,
        tiers=tiers,
        omit_raw_when_abstained=not include_raw_bpm,
    )
    raw_records: List[Dict[str, Any]] = []
    slot_by_person_cond: Dict[Tuple[str, str], int] = defaultdict(int)
    for obs in cohort:
        slot = slot_by_person_cond[(obs.person_id, obs.condition)]
        slot_by_person_cond[(obs.person_id, obs.condition)] = slot + 1
        est: Dict[str, Any] = {"method": method, "bpm": obs.estimate_bpm}
        if obs.estimate_bpm is None:
            est["reasons"] = list(obs.rejection_reasons)
        if include_raw_bpm and obs.raw_estimate_bpm is not None:
            est["raw_bpm"] = obs.raw_estimate_bpm
        if obs.quality_score is not None:
            est["quality"] = obs.quality_score
        subgroups: Dict[str, str] = {"tone": obs.stratum}
        if obs.mst is not None:
            subgroups["mst"] = str(obs.mst)
        if obs.fst is not None:
            subgroups["fst"] = str(obs.fst)
        raw_records.append({
            "schema": SCHEMA,
            "person_id": obs.person_id,
            "day": 0,
            "start_s": float(20 * slot),
            "duration_s": 20.0,
            "window_id": obs.window_id,
            "role": "test",
            "condition": obs.condition,
            "reference_bpm": obs.reference_bpm,
            "subgroups": subgroups,
            "estimates": [est],
        })
    return validate_records(raw_records)


def run_monte_carlo(
    profiles: Sequence[str] = PROFILE_NAMES,
    *,
    n_cohorts: int = 200,
    base_seed: int = 0,
    people_per_stratum: int = 15,
    windows_per_person: int = 12,
) -> Dict[str, Any]:
    """Run seeded multi-cohort Monte Carlo evaluation across detector profiles."""
    summary: Dict[str, Any] = {
        "n_cohorts": n_cohorts,
        "people_per_stratum": people_per_stratum,
        "windows_per_person": windows_per_person,
        "profiles": {},
    }

    for profile in profiles:
        t1_passes = 0
        t2_passes = 0
        joint_passes = 0
        t1_naive_g1_g2_passes = 0
        t1_g1_to_g4_passes = 0
        t1_gate_fails: Counter[str] = Counter()
        t2_gate_fails: Counter[str] = Counter()
        t1_modes: Counter[str] = Counter()
        t2_modes: Counter[str] = Counter()
        t1_defects: Counter[str] = Counter()

        t1_bias_d_vals: List[float] = []
        t1_sd_d_vals: List[float] = []
        t1_cov_d_vals: List[float] = []
        t1_mae_d_vals: List[float] = []
        t1_aurc_ratio_vals: List[float] = []

        for idx in range(n_cohorts):
            seed = base_seed + idx
            cohort = generate_cohort(
                profile,
                seed=seed,
                people_per_stratum=people_per_stratum,
                windows_per_person=windows_per_person,
                tiers=("tier1", "tier2"),
            )
            res = evaluate_multi_tier(cohort, bootstrap_resamples=0)
            r1 = res["tier1"]
            r2 = res["tier2"]

            if r1["release_pass"]:
                t1_passes += 1
            if r2["release_pass"]:
                t2_passes += 1
            if res["joint_release_pass"]:
                joint_passes += 1

            g1 = r1["gates"]
            if g1["G1"]["passed"] and g1["G2"]["passed"]:
                t1_naive_g1_g2_passes += 1
            if (
                g1["G1"]["passed"]
                and g1["G2"]["passed"]
                and g1["G3"]["passed"]
                and g1["G4"]["passed"]
            ):
                t1_g1_to_g4_passes += 1

            for gid in ("G1", "G2", "G3", "G4", "G5", "G6"):
                if not r1["gates"][gid]["passed"]:
                    t1_gate_fails[gid] += 1
                if not r2["gates"][gid]["passed"]:
                    t2_gate_fails[gid] += 1

            t1_modes[r1["failure_mode"]] += 1
            t2_modes[r2["failure_mode"]] += 1
            for d in r1["disparate_impact_gate_defects"]:
                t1_defects[d] += 1

            sd_d = r1["strata"]["D"]["error_sd_bpm"]
            bias_d = r1["strata"]["D"]["bias_bpm"]
            mae_d = r1["strata"]["D"]["mae_bpm"]
            if bias_d is not None:
                t1_bias_d_vals.append(bias_d)
            if sd_d is not None:
                t1_sd_d_vals.append(sd_d)
            if mae_d is not None:
                t1_mae_d_vals.append(mae_d)
            t1_cov_d_vals.append(r1["strata"]["D"]["coverage"])
            aurc_r = r1["gates"]["G5"]["value"]
            if aurc_r is not None and math.isfinite(aurc_r):
                t1_aurc_ratio_vals.append(aurc_r)

        def _mean(xs: List[float]) -> Optional[float]:
            return round(math.fsum(xs) / len(xs), 4) if xs else None

        summary["profiles"][profile] = {
            "tier1_pass_count": t1_passes,
            "tier1_pass_rate": round(t1_passes / n_cohorts, 4),
            "tier2_pass_count": t2_passes,
            "tier2_pass_rate": round(t2_passes / n_cohorts, 4),
            "joint_pass_count": joint_passes,
            "joint_pass_rate": round(joint_passes / n_cohorts, 4),
            "tier1_naive_g1_g2_pass_count": t1_naive_g1_g2_passes,
            "tier1_g1_to_g4_pass_count": t1_g1_to_g4_passes,
            "tier1_gate_fail_counts": {
                gid: t1_gate_fails[gid] for gid in ("G1", "G2", "G3", "G4", "G5", "G6")
            },
            "tier2_gate_fail_counts": {
                gid: t2_gate_fails[gid] for gid in ("G1", "G2", "G3", "G4", "G5", "G6")
            },
            "tier1_failure_modes": dict(t1_modes),
            "tier2_failure_modes": dict(t2_modes),
            "tier1_disparate_impact_defects": dict(t1_defects),
            "tier1_mean_stratum_d_coverage": _mean(t1_cov_d_vals),
            "tier1_mean_stratum_d_mae_bpm": _mean(t1_mae_d_vals),
            "tier1_mean_stratum_d_bias_bpm": _mean(t1_bias_d_vals),
            "tier1_mean_stratum_d_error_sd_bpm": _mean(t1_sd_d_vals),
            "tier1_mean_aurc_ratio": _mean(t1_aurc_ratio_vals),
        }

    return summary


def run_cohort_study(
    *,
    cohorts: int = 200,
    people_per_stratum: int = 15,
    windows_per_person: int = 12,
    seed: int = 0,
    profiles: Sequence[str] = PROFILE_NAMES,
) -> Dict[str, Any]:
    """Run the synthetic fairness-gate Monte Carlo study as a mirrxor-bench/1 report."""
    res = run_monte_carlo(
        profiles,
        n_cohorts=cohorts,
        base_seed=seed,
        people_per_stratum=people_per_stratum,
        windows_per_person=windows_per_person,
    )
    return _json_safe({
        "schema": SCHEMA,
        "kind": "fairness_gates_study",
        "cohorts": cohorts,
        "people_per_stratum": people_per_stratum,
        "windows_per_person": windows_per_person,
        "seed": seed,
        "profiles": res["profiles"],
    })
