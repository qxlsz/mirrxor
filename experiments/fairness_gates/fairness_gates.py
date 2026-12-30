"""Pure-stdlib evaluator for MirrXor dual-metric skin-tone fairness gates (G1-G6).

Implements the preregistered protocol in experiments/fairness_gates/README.md and
docs/rppg-skin-tone-fairness.md (origin/qxlsz/sprint-rppg-fairness-evidence @ 49f4e3c).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math
import random
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

STRATA: Tuple[str, str, str] = ("L", "M", "D")
_STRATA_SET = frozenset(STRATA)
_STRATUM_ALIASES = {
    "L": "L",
    "LIGHT": "L",
    "STRATUM_L": "L",
    "M": "M",
    "MEDIUM": "M",
    "STRATUM_M": "M",
    "D": "D",
    "DARK": "D",
    "STRATUM_D": "D",
}
OVER_BPM: float = 10.0
UNESTIMABLE_PENALTY_BPM: float = 60.0
DISPARATE_IMPACT_GATE_GAP: float = 0.10
FLOAT_TOL: float = 1e-12
AURC_ZERO_EPS: float = 1e-9


class ValidationError(ValueError):
    """Raised when input observations or configuration violate the fairness schema."""


@dataclass(frozen=True)
class TierThresholds:
    """Locked gate limits for one operating tier."""

    name: str
    description: str
    max_worst_mae_bpm: float          # G1
    max_mae_gap_bpm: float            # G2
    min_worst_coverage: float         # G3
    max_abstention_gap: float         # G4
    max_aurc_ratio: float             # G5
    matched_coverage_target: float    # c* for G6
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


def _require_finite(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field} must be a finite number")
    out = float(value)
    if not math.isfinite(out):
        raise ValidationError(f"{field} must be finite, got {value!r}")
    return out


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
            raise ValidationError(f"unknown stratum token: {stratum!r}")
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
            raise ValidationError(f"mst must be an integer in 1..10, got {mst!r}")
        if mst <= 3:
            return "L"
        if mst <= 6:
            return "M"
        return "D"

    if fst is not None:
        if isinstance(fst, bool) or not isinstance(fst, int) or not (1 <= fst <= 6):
            raise ValidationError(f"fst must be an integer in 1..6, got {fst!r}")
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
                raise ValidationError(f"reference_bpm must be finite, got {ref_bpm!r}")
        else:
            ref_bpm = _require_finite(ref_bpm, "reference_bpm")
            needs_copy = True
        if not (20.0 <= ref_bpm <= 300.0):
            raise ValidationError(f"reference_bpm out of [20, 300]: {ref_bpm}")

    est_bpm = obs.estimate_bpm
    if est_bpm is not None:
        if type(est_bpm) is float:
            if not math.isfinite(est_bpm):
                raise ValidationError(f"estimate_bpm must be finite, got {est_bpm!r}")
        else:
            est_bpm = _require_finite(est_bpm, "estimate_bpm")
            needs_copy = True
        if not (20.0 <= est_bpm <= 300.0):
            raise ValidationError(f"estimate_bpm out of [20, 300]: {est_bpm}")

    raw_bpm = obs.raw_estimate_bpm
    if raw_bpm is not None:
        if type(raw_bpm) is float:
            if not math.isfinite(raw_bpm):
                raise ValidationError(f"raw_estimate_bpm must be finite, got {raw_bpm!r}")
        else:
            raw_bpm = _require_finite(raw_bpm, "raw_estimate_bpm")
            needs_copy = True
        if not (20.0 <= raw_bpm <= 300.0):
            raise ValidationError(f"raw_estimate_bpm out of [20, 300]: {raw_bpm}")
    elif est_bpm is not None:
        raw_bpm = est_bpm
        needs_copy = True

    q_score = obs.quality_score
    if q_score is not None:
        if type(q_score) is float:
            if not math.isfinite(q_score):
                raise ValidationError(f"quality_score must be finite, got {q_score!r}")
        else:
            q_score = _require_finite(q_score, "quality_score")
            needs_copy = True

    reasons = obs.rejection_reasons
    if est_bpm is not None:
        if reasons:
            raise ValidationError("accepted observation must not carry rejection_reasons")
    else:
        if not isinstance(reasons, tuple) or any(not isinstance(r, str) or not r.strip() for r in reasons):
            reasons = tuple(str(r).strip() for r in reasons if str(r).strip())
            needs_copy = True
        if not reasons and ref_bpm is not None:
            reasons = ("unspecified_abstention",)
            needs_copy = True

    if obs.mst is not None:
        if type(obs.mst) is not int or not (1 <= obs.mst <= 10):
            raise ValidationError(f"mst must be an integer in 1..10, got {obs.mst!r}")
    if obs.ita_deg is not None:
        if type(obs.ita_deg) is float:
            if not math.isfinite(obs.ita_deg):
                raise ValidationError(f"ita_deg must be finite, got {obs.ita_deg!r}")
        else:
            _require_finite(obs.ita_deg, "ita_deg")
    if obs.fst is not None:
        if type(obs.fst) is not int or not (1 <= obs.fst <= 6):
            raise ValidationError(f"fst must be an integer in 1..6, got {obs.fst!r}")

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
    are converted.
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

        ita_val = float(subgroups[ita_key]) if ita_key in subgroups else None
        mst_val = int(subgroups[mst_key]) if mst_key in subgroups else None
        fst_val = int(subgroups[fst_key]) if fst_key in subgroups else None
        stratum = map_stratum(raw_stratum, ita_deg=ita_val, mst=mst_val, fst=fst_val)

        estimates = rec.get("estimates", [])
        chosen: Optional[Mapping[str, Any]] = None
        if isinstance(estimates, Mapping):
            chosen = estimates.get(arm)
        else:
            for e in estimates:
                method = e.get("method", "")
                cal_s = e.get("calibration_s", 0) or 0
                arm_id = f"{method}@{int(cal_s)}s" if cal_s else method
                if arm_id == arm:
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
            raw_bpm = chosen.get("raw_bpm", est_bpm)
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

    # Group by (is_estimable, quality_score) so finite scores sort strictly above unestimable.
    grouped_weights: Dict[Tuple[int, float], float] = defaultdict(float)
    grouped_weighted_err: Dict[Tuple[int, float], float] = defaultdict(float)
    estimable_mass = 0.0

    for obs in stratum_obs:
        w = 1.0 / (n_people * person_ref_counts[obs.person_id])
        if obs.raw_estimate_bpm is not None and obs.quality_score is not None:
            key = (1, obs.quality_score)
            abs_err = abs(obs.raw_estimate_bpm - obs.reference_bpm)  # type: ignore[operator]
            estimable_mass += w
        else:
            key = (0, float("-inf"))
            abs_err = unestimable_penalty_bpm
        grouped_weights[key] += w
        grouped_weighted_err[key] += w * abs_err

    # Sort descending by quality (estimable finite scores first, highest to lowest, then unestimable).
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
    stratum_reason_person_hits: Dict[str, Dict[str, Dict[str, int]]] = {}

    for s in STRATA:
        ptot: Dict[str, int] = defaultdict(int)
        rhits: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for obs in by_stratum.get(s, ()):
            pid = obs.person_id
            ptot[pid] += 1
            if obs.estimate_bpm is None:
                for reason in obs.rejection_reasons:
                    reason_keys_set.add(reason)
                    rhits[reason][pid] += 1
        stratum_person_totals[s] = ptot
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

    return table, defects


def _bootstrap_cis(
    by_stratum: Mapping[str, Sequence[WindowObservation]],
    resamples: int,
    seed: int,
) -> Optional[Dict[str, Any]]:
    """Stratified whole-participant percentile bootstrap 95% CIs."""
    if resamples < 1:
        return None

    # Pre-aggregate per-participant (coverage, mae_or_None) per stratum.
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
        raise ValidationError(f"unknown tier {tier!r}; expected one of {sorted(TIER_CONFIGS)}")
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
            raise ValidationError(f"duplicate (window_id, condition): {key!r}")
        seen_keys.add(key)

        prev = person_stratum.get(obs.person_id)
        if prev is not None and prev != obs.stratum:
            raise ValidationError(
                f"conflicting strata for person_id={obs.person_id!r}: {prev} vs {obs.stratum}"
            )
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
            gid: {"passed": False, "value": None, "threshold": None, "reason": "insufficient_stratum_data"}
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

    # G1: Worst-Group Accepted MAE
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

    # G5: Joint Risk-Coverage (AURC) Ratio
    aurcs = {s: per_stratum_metrics[s]["aurc_bpm"] for s in STRATA}
    g5_val = _aurc_ratio(max(aurcs.values()), min(aurcs.values()))
    g5_d_over_l = _aurc_ratio(aurcs["D"], aurcs["L"])
    g5_pass = math.isfinite(g5_val) and g5_val <= thresholds.max_aurc_ratio + FLOAT_TOL

    # G6: Uncalibrated Error at Fixed Matched Coverage c*
    matched = {s: per_stratum_metrics[s]["mae_at_matched_coverage_bpm"] for s in STRATA}
    if all(v is not None for v in matched.values()):
        g6_val: Optional[float] = max(matched.values()) - min(matched.values())  # type: ignore[type-var]
        g6_d_minus_l: Optional[float] = matched["D"] - matched["L"]  # type: ignore[operator]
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


def render_summary(scorecard: Mapping[str, Any]) -> str:
    """Format a compact single-tier fairness scorecard summary."""
    lines = [
        f"Tier: {scorecard['tier']} | Verdict: {'PASS' if scorecard['release_pass'] else 'FAIL'} ({scorecard['failure_mode']})",
    ]
    for s in STRATA:
        m = scorecard["strata"][s]
        mae_s = f"{m['mae_bpm']:.2f}" if m["mae_bpm"] is not None else "None"
        aurc_s = f"{m['aurc_bpm']:.2f}" if math.isfinite(m["aurc_bpm"]) else "inf"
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
