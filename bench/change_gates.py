"""Within-person pulse-rate change gates G2 to G4 for MirrXor Bench.

Ported from experiments/spo2_bp_audit/gates.py (commit 25e40a2) to score
within-person pulse-rate shifts directly on mirrxor-bench/1 window records.
Standard library only. Runs strictly single-threaded with zero network or
recording access.

All gate thresholds are locked in bench/README.md (commit 754352c). They are
engineering choices and not a clinical or regulatory standard.
"""
from collections import defaultdict
import math
import random
import statistics

from . import SCHEMA
from .schema import ValidationError, validate_records
from .score import protocol_context, rounded

# Locked thresholds from bench/README.md.
MIN_PEOPLE = 10
MIN_ACTIVE_COVERAGE = 0.80
CHANGE_THRESHOLD_BPM = 10.0
FLAT_THRESHOLD_BPM = 3.0
MIN_REF_DELTA_SD_BPM = 5.0
MIN_STATE_BETWEEN_SD_BPM = 3.0

SLOPE_RANGE = (0.70, 1.30)
MIN_OVERALL_CORR = 0.70
MIN_WITHIN_SLOPE = 0.50
MIN_WITHIN_CORR = 0.50

MIN_SKILL_VS_REST = 0.30
MIN_SKILL_VS_MANEUVER = 0.25
MAX_MISSED_SHARE = 0.10

MAX_SUBGROUP_CHANGE_MAE_GAP = 3.0
MAX_ENCODE_CHANGE_MAE_GAP = 3.0

DEFAULT_RESAMPLES = 200
DEFAULT_BOOTSTRAP_SEED = 11

TONES = ("I-II", "III-IV", "V-VI")
REST_STATE = "rest"
ACTIVE_STATES = ("activity", "recovery")
SYNTHETIC_CONDITIONS = ("original", "crf28")
MODEL_ORDER = (
    "resting_mean_memorizer",
    "maneuver_only_predictor",
    "lagged_damped_tracker",
    "weak_dark_skin_tracker",
    "weak_crf28_tracker",
    "clean_change_tracker",
)


def _mean(values):
    values = list(values)
    return math.fsum(values) / len(values) if values else None


def _median(values):
    values = list(values)
    return statistics.median(values) if values else None


def _sample_sd(values):
    values = list(values)
    if len(values) < 2:
        return None
    avg = _mean(values)
    return math.sqrt(math.fsum((v - avg) ** 2 for v in values) / (len(values) - 1))


def _clamp(value, low, high):
    return max(low, min(high, value))


def slope(x, y):
    """Least-squares slope of y on x, or None without spread in x."""
    if len(x) < 2 or len(x) != len(y):
        return None
    mx, my = _mean(x), _mean(y)
    spread = math.fsum((u - mx) ** 2 for u in x)
    if spread <= 1e-9:
        return None
    return math.fsum((u - mx) * (v - my) for u, v in zip(x, y)) / spread


def pearson_r(x, y):
    """Pearson correlation coefficient of x and y, or None if either is flat."""
    if len(x) < 2 or len(x) != len(y):
        return None
    mx, my = _mean(x), _mean(y)
    sx = math.fsum((u - mx) ** 2 for u in x)
    sy = math.fsum((v - my) ** 2 for v in y)
    if sx <= 1e-9 or sy <= 1e-9:
        return None
    cov = math.fsum((u - mx) * (v - my) for u, v in zip(x, y))
    return _clamp(cov / math.sqrt(sx * sy), -1.0, 1.0)


def _extract_change_rows_detailed(records, arm, condition="original", state_key="state",
                                  baseline_states=(REST_STATE,), active_states=None,
                                  protocol_ctx=None, arm_cal_s=0.0):
    """Compute within-person reference/predicted deltas plus rest & per-state coverage."""
    baseline_set = set(baseline_states)
    filtered = [r for r in records if r["role"] == "test" and r["condition"] == condition
                and state_key in r["subgroups"]]
    if arm_cal_s and protocol_ctx is not None:
        is_app = protocol_ctx["is_applicable"]
        filtered = [r for r in filtered if is_app(arm_cal_s, r["person_id"], r["day"])]
    if active_states is None:
        discovered = sorted({r["subgroups"][state_key] for r in filtered
                             if r["subgroups"][state_key] not in baseline_set})
    else:
        discovered = list(active_states)
    active_set = set(discovered)

    rest_refs = defaultdict(list)
    rest_preds = defaultdict(list)
    scheduled_rest = 0
    accepted_rest = 0
    for r in filtered:
        if r["reference_bpm"] is None:
            continue
        if r["subgroups"][state_key] not in baseline_set:
            continue
        scheduled_rest += 1
        est = r["estimates"].get(arm)
        if est is None or est["bpm"] is None:
            continue
        accepted_rest += 1
        person = r["person_id"]
        rest_refs[person].append(r["reference_bpm"])
        rest_preds[person].append(est["bpm"])

    zero_ref = {p: _median(vals) for p, vals in rest_refs.items()}
    zero_pred = {p: _median(vals) for p, vals in rest_preds.items()}

    rows = []
    scheduled_active = 0
    state_scheduled = defaultdict(int)
    for r in filtered:
        state = r["subgroups"][state_key]
        if state not in active_set or r["reference_bpm"] is None:
            continue
        scheduled_active += 1
        state_scheduled[state] += 1
        person = r["person_id"]
        est = r["estimates"].get(arm)
        if est is None or est["bpm"] is None or person not in zero_ref:
            continue
        rows.append(dict(
            person=person,
            state=state,
            condition=condition,
            subgroups=dict(r["subgroups"]),
            reference=r["reference_bpm"] - zero_ref[person],
            predicted=est["bpm"] - zero_pred[person],
        ))
    return rows, scheduled_active, discovered, scheduled_rest, accepted_rest, dict(state_scheduled)


def extract_change_rows(records, arm, condition="original", state_key="state",
                        baseline_states=(REST_STATE,), active_states=None):
    """Compute within-person reference and predicted deltas for one arm and condition.

    Resting baselines are each person's median reference and predicted BPM over
    jointly valid resting windows (valid reference and non-abstaining estimate).
    Returns (rows, scheduled_active, discovered_active_states).
    """
    rows, scheduled_active, discovered, _, _, _ = _extract_change_rows_detailed(
        records, arm, condition=condition, state_key=state_key,
        baseline_states=baseline_states, active_states=active_states)
    return rows, scheduled_active, discovered


def _within_state_stats(rows, active_states, state_scheduled=None):
    """Slope and Pearson r across people on per-person mean deltas inside each state."""
    out = {}
    for state in active_states:
        by_person = defaultdict(lambda: ([], []))
        accepted_windows = 0
        for r in rows:
            if r["state"] == state:
                accepted_windows += 1
                by_person[r["person"]][0].append(r["reference"])
                by_person[r["person"]][1].append(r["predicted"])
        people = sorted(by_person)
        xs = [_mean(by_person[p][0]) for p in people]
        ys = [_mean(by_person[p][1]) for p in people]
        st_slope = slope(xs, ys)
        st_r = pearson_r(xs, ys)
        passed = (st_slope is not None and st_slope >= MIN_WITHIN_SLOPE
                  and st_r is not None and st_r >= MIN_WITHIN_CORR)
        entry = dict(
            people=len(people),
            slope=st_slope,
            r=st_r,
            between_ref_sd=_sample_sd(xs),
            passed=passed,
        )
        if state_scheduled is not None:
            sched = state_scheduled.get(state, 0)
            entry["scheduled"] = sched
            entry["coverage"] = accepted_windows / sched if sched else None
        out[state] = entry
    return out


def _lopo_maneuver_baseline(rows):
    """Leave-one-person-out state-mean reference delta for each row."""
    state_sum = defaultdict(float)
    state_count = defaultdict(int)
    person_sum = defaultdict(float)
    person_count = defaultdict(int)
    for r in rows:
        st, person, ref = r["state"], r["person"], r["reference"]
        state_sum[st] += ref
        state_count[st] += 1
        person_sum[(st, person)] += ref
        person_count[(st, person)] += 1

    preds = []
    for r in rows:
        st, person = r["state"], r["person"]
        other_n = state_count[st] - person_count[(st, person)]
        if other_n > 0:
            preds.append((state_sum[st] - person_sum[(st, person)]) / other_n)
        else:
            preds.append(0.0)
    return preds


def _skill_with_lower_bound(rows, baseline_preds, resamples=DEFAULT_RESAMPLES,
                            seed=DEFAULT_BOOTSTRAP_SEED):
    """Skill = 1 - change_MAE(arm) / change_MAE(baseline), with 95% lower bound."""
    people = defaultdict(lambda: [0.0, 0.0])
    for r, base in zip(rows, baseline_preds):
        entry = people[r["person"]]
        entry[0] += abs(r["predicted"] - r["reference"])
        entry[1] += abs(base - r["reference"])
    totals = [people[p] for p in sorted(people)]

    def gain(items):
        denom = math.fsum(i[1] for i in items)
        if denom <= 1e-9:
            return None
        return 1.0 - math.fsum(i[0] for i in items) / denom

    point = gain(totals)
    if point is None or not totals or resamples < 1:
        return point, None
    rng = random.Random(seed)
    draws = []
    for _ in range(resamples):
        val = gain(rng.choices(totals, k=len(totals)))
        if val is None:
            return point, None
        draws.append(val)
    draws.sort()
    return point, draws[int(0.025 * (len(draws) - 1))]


def _missed_large_changes(rows):
    """Flags for large reference shifts called flat or in the wrong direction."""
    return [abs(r["predicted"]) < FLAT_THRESHOLD_BPM or r["predicted"] * r["reference"] < 0
            for r in rows if abs(r["reference"]) >= CHANGE_THRESHOLD_BPM]


def evaluate_core_gates(rows, scheduled_active, active_states, min_people=MIN_PEOPLE,
                        resamples=DEFAULT_RESAMPLES, seed=DEFAULT_BOOTSTRAP_SEED,
                        rest_scheduled=None, rest_accepted=None, state_scheduled=None):
    """Evaluate evaluability precondition, G2, and G3 on one set of change rows."""
    people_count = len({r["person"] for r in rows})
    coverage = len(rows) / scheduled_active if scheduled_active else 0.0
    moved_people = len({r["person"] for r in rows if abs(r["reference"]) >= CHANGE_THRESHOLD_BPM})
    refs = [r["reference"] for r in rows]
    preds = [r["predicted"] for r in rows]
    ref_sd = _sample_sd(refs)

    within = _within_state_stats(rows, active_states, state_scheduled=state_scheduled) if active_states else {}
    reasons = []
    if not active_states or not rows:
        reasons.append("no active change windows")
    else:
        if people_count < min_people:
            reasons.append("fewer than %d people (%d)" % (min_people, people_count))
        if coverage < MIN_ACTIVE_COVERAGE:
            reasons.append("active coverage %.3f below %.2f" % (coverage, MIN_ACTIVE_COVERAGE))
        if moved_people < min_people:
            reasons.append("fewer than %d people shifted >= %.1f BPM (%d)"
                           % (min_people, CHANGE_THRESHOLD_BPM, moved_people))
        if ref_sd is None or ref_sd < MIN_REF_DELTA_SD_BPM:
            reasons.append("reference delta SD below %.1f BPM" % MIN_REF_DELTA_SD_BPM)
        for state in active_states:
            st = within[state]
            if st["people"] < min_people:
                reasons.append("state %s has fewer than %d people (%d)"
                               % (state, min_people, st["people"]))
            elif st["between_ref_sd"] is None or st["between_ref_sd"] < MIN_STATE_BETWEEN_SD_BPM:
                reasons.append("state %s between-person ref delta SD below %.1f BPM"
                               % (state, MIN_STATE_BETWEEN_SD_BPM))

    evaluable = not reasons
    precondition = dict(
        passed=evaluable,
        people=people_count,
        windows=len(rows),
        scheduled_active=scheduled_active,
        coverage=coverage if scheduled_active else None,
        moved_people=moved_people,
        ref_delta_sd=ref_sd,
        reasons=reasons,
    )
    if rest_scheduled is not None:
        precondition["rest_scheduled"] = rest_scheduled
        precondition["rest_coverage"] = (
            rest_accepted / rest_scheduled if rest_scheduled else None
        )
    if not evaluable:
        blank = dict(passed=False, reason="not evaluable")
        return dict(evaluable=precondition, G2=blank, G3=blank, change_mae=None)

    overall_slope = slope(refs, preds)
    overall_r = pearson_r(refs, preds)
    overall_passed = (overall_slope is not None
                      and SLOPE_RANGE[0] <= overall_slope <= SLOPE_RANGE[1]
                      and overall_r is not None and overall_r >= MIN_OVERALL_CORR)
    within_passed = bool(within) and all(v["passed"] for v in within.values())
    g2 = dict(
        passed=overall_passed and within_passed,
        overall_slope=overall_slope,
        overall_r=overall_r,
        overall_passed=overall_passed,
        within_passed=within_passed,
        within=within,
    )

    arm_mae = _mean(abs(p - r) for r, p in zip(refs, preds))
    rest_mae = _mean(abs(r) for r in refs)
    maneuver_preds = _lopo_maneuver_baseline(rows)
    maneuver_mae = _mean(abs(m - r) for r, m in zip(refs, maneuver_preds))
    skill_rest, skill_rest_low = _skill_with_lower_bound(
        rows, [0.0] * len(rows), resamples=resamples, seed=seed)
    skill_maneuver, skill_maneuver_low = _skill_with_lower_bound(
        rows, maneuver_preds, resamples=resamples, seed=seed)
    missed = _missed_large_changes(rows)
    missed_share = _mean(missed) if missed else None
    rest_ok = (skill_rest is not None and skill_rest >= MIN_SKILL_VS_REST
               and skill_rest_low is not None and skill_rest_low > 0)
    maneuver_ok = (skill_maneuver is not None and skill_maneuver >= MIN_SKILL_VS_MANEUVER
                   and skill_maneuver_low is not None and skill_maneuver_low > 0)
    missed_ok = missed_share is not None and missed_share <= MAX_MISSED_SHARE
    g3 = dict(
        passed=rest_ok and maneuver_ok and missed_ok,
        change_mae=arm_mae,
        resting_baseline_mae=rest_mae,
        maneuver_baseline_mae=maneuver_mae,
        skill_vs_rest=skill_rest,
        skill_vs_rest_low=skill_rest_low,
        skill_vs_maneuver=skill_maneuver,
        skill_vs_maneuver_low=skill_maneuver_low,
        large_changes=len(missed),
        missed_share=missed_share,
        rest_passed=rest_ok,
        maneuver_passed=maneuver_ok,
        missed_passed=missed_ok,
    )
    return dict(evaluable=precondition, G2=g2, G3=g3, change_mae=arm_mae)


def _prepare_change_records(records, baseline_condition, state_key, subgroup_key):
    """Validate protocol, exclude in-sample windows, and enforce label/timestamp integrity."""
    ctx = protocol_context(records)
    test_records = ctx["test_records"]

    conditions = sorted({r["condition"] for r in test_records},
                        key=lambda c: (c != baseline_condition, c))
    if baseline_condition not in conditions:
        raise ValidationError("baseline condition is absent from test windows")

    # C7: Reject duplicate (person_id, day, start_s, condition) timestamps across distinct window_ids.
    seen_slots = set()
    for r in test_records:
        slot_key = (r["person_id"], r["day"], r["start_s"], r["condition"])
        if slot_key in seen_slots:
            raise ValidationError("duplicate window timestamp for a participant and condition")
        seen_slots.add(slot_key)

    # C5: Refuse partial state labels (some test windows carry state_key, others omit it).
    state_present = sum(1 for r in test_records if state_key in r["subgroups"])
    if 0 < state_present < len(test_records):
        raise ValidationError("some test windows are missing the required state label")

    # C5 + P4: Refuse partial subgroup labels, and refuse absent non-default subgroup_key.
    base_records = [r for r in test_records if r["condition"] == baseline_condition]
    sub_present = sum(1 for r in base_records if subgroup_key in r["subgroups"])
    if 0 < sub_present < len(base_records):
        raise ValidationError("some test windows are missing the subgroup label")
    if sub_present == 0 and subgroup_key != "tone":
        raise ValidationError("requested subgroup_key is absent from test windows")

    # C6: Enforce person-level subgroup_key consistency (one subgroup label per participant).
    person_group = {}
    for r in test_records:
        if subgroup_key in r["subgroups"]:
            val = r["subgroups"][subgroup_key]
            prev = person_group.get(r["person_id"])
            if prev is not None and prev != val:
                raise ValidationError("conflicting subgroup labels for a single participant")
            person_group[r["person_id"]] = val

    return ctx, test_records, conditions


def evaluate_arm(records, arm, baseline_condition="original", state_key="state",
                 baseline_states=(REST_STATE,), active_states=None,
                 subgroup_key="tone", min_people=MIN_PEOPLE,
                 min_group_people=MIN_PEOPLE, resamples=DEFAULT_RESAMPLES,
                 seed=DEFAULT_BOOTSTRAP_SEED, _protocol_ctx=None, _test_records=None,
                 _conditions=None):
    """Evaluate evaluability, G2, G3, and G4 for one arm on validated bench records."""
    if _protocol_ctx is None or _test_records is None or _conditions is None:
        ctx, test_records, conditions = _prepare_change_records(
            records, baseline_condition, state_key, subgroup_key)
    else:
        ctx, test_records, conditions = _protocol_ctx, _test_records, _conditions

    arm_cal_s = ctx["arm_cal"].get(arm, 0.0)
    rows, scheduled_active, discovered, rest_sched, rest_acc, state_sched = _extract_change_rows_detailed(
        test_records, arm, condition=baseline_condition, state_key=state_key,
        baseline_states=baseline_states, active_states=active_states,
        protocol_ctx=ctx, arm_cal_s=arm_cal_s)
    core = evaluate_core_gates(
        rows, scheduled_active, discovered, min_people=min_people,
        resamples=resamples, seed=seed,
        rest_scheduled=rest_sched, rest_accepted=rest_acc, state_scheduled=state_sched)
    core["evaluable"]["people_not_scored"] = len(
        {r["person_id"] for r in test_records} - {r["person"] for r in rows}
    )

    if not core["evaluable"]["passed"]:
        g4 = dict(passed=False, reason="not evaluable")
        checks = dict(evaluable=core["evaluable"], G2=core["G2"], G3=core["G3"], G4=g4)
        failed = [name for name in ("evaluable", "G2", "G3", "G4") if not checks[name]["passed"]]
        return dict(passed=False, failed=failed, **checks)

    # Axis 1: Subgroup (e.g., skin tone) consistency on baseline condition.
    is_app = ctx["is_applicable"]
    base_active_records = [
        r for r in test_records
        if r["condition"] == baseline_condition
        and r["reference_bpm"] is not None
        and r["subgroups"].get(state_key) in set(discovered)
        and (not arm_cal_s or is_app(arm_cal_s, r["person_id"], r["day"]))
    ]
    group_names = sorted({r["subgroups"][subgroup_key] for r in records
                          if r.get("role", "test") == "test" and subgroup_key in r["subgroups"]})
    subgroup_axis = dict(evaluated=False, passed=None, key=subgroup_key,
                         groups={}, suppressed_groups=0, change_mae_gap=None, reasons=[])
    if len(group_names) >= 2:
        subgroup_axis["evaluated"] = True
        group_rows_map = {
            gname: [r for r in rows if r["subgroups"].get(subgroup_key) == gname]
            for gname in group_names
        }
        group_people = {
            gname: len({r["person"] for r in group_rows_map[gname]})
            for gname in group_names
        }
        # C13: Suppress underpopulated groups (+ companion if exactly one falls short).
        hidden = {g for g in group_names if group_people[g] < min_group_people}
        if len(hidden) == 1 and len(group_names) > 1:
            rest_groups = sorted((g for g in group_names if g not in hidden),
                                 key=lambda g: (group_people[g], g))
            hidden.add(rest_groups[0])
        subgroup_axis["suppressed_groups"] = len(hidden)

        group_maes = []
        for gname in group_names:
            g_rows = group_rows_map[gname]
            g_sched_recs = [r for r in base_active_records
                            if r["subgroups"].get(subgroup_key) == gname]
            g_sched = len(g_sched_recs)
            g_state_sched = defaultdict(int)
            for r in g_sched_recs:
                g_state_sched[r["subgroups"][state_key]] += 1
            g_people = group_people[gname]
            if g_people < min_group_people:
                subgroup_axis["reasons"].append("subgroup below min_group_people")
                subgroup_axis["groups"][gname] = dict(
                    suppressed=True, passed=False, failed=["evaluable"])
                continue
            part = evaluate_core_gates(
                g_rows, g_sched, discovered, min_people=min_group_people,
                resamples=resamples, seed=seed, state_scheduled=dict(g_state_sched))
            failed_sub = [k for k in ("evaluable", "G2", "G3") if not part[k]["passed"]]
            if gname in hidden:
                subgroup_axis["groups"][gname] = dict(
                    suppressed=True, passed=not failed_sub, failed=failed_sub)
            else:
                subgroup_axis["groups"][gname] = dict(
                    people=g_people,
                    change_mae=part["change_mae"],
                    passed=not failed_sub,
                    failed=failed_sub,
                )
            if part["change_mae"] is not None:
                group_maes.append(part["change_mae"])
        if len(group_maes) == len(group_names) and not hidden:
            gap = max(group_maes) - min(group_maes)
            subgroup_axis["change_mae_gap"] = gap
            if gap > MAX_SUBGROUP_CHANGE_MAE_GAP:
                subgroup_axis["reasons"].append(
                    "change MAE gap %.2f exceeds %.1f BPM" % (gap, MAX_SUBGROUP_CHANGE_MAE_GAP))
        subgroup_axis["passed"] = (
            not hidden
            and not subgroup_axis["reasons"]
            and all(g["passed"] for g in subgroup_axis["groups"].values())
            and subgroup_axis["change_mae_gap"] is not None
            and subgroup_axis["change_mae_gap"] <= MAX_SUBGROUP_CHANGE_MAE_GAP
        )

    # Axis 2: Encode-level consistency across secondary conditions.
    secondary = [c for c in conditions if c != baseline_condition]
    encode_axis = dict(evaluated=False, passed=None, baseline_condition=baseline_condition,
                       conditions={}, max_degradation=None, reasons=[])
    if secondary:
        encode_axis["evaluated"] = True
        degradations = []
        base_mae = core["change_mae"]
        for cond in secondary:
            c_rows, c_sched, _, c_rest_sched, c_rest_acc, c_state_sched = _extract_change_rows_detailed(
                test_records, arm, condition=cond, state_key=state_key,
                baseline_states=baseline_states, active_states=discovered,
                protocol_ctx=ctx, arm_cal_s=arm_cal_s)
            part = evaluate_core_gates(
                c_rows, c_sched, discovered, min_people=min_people,
                resamples=resamples, seed=seed,
                rest_scheduled=c_rest_sched, rest_accepted=c_rest_acc,
                state_scheduled=c_state_sched)
            failed_cond = [k for k in ("evaluable", "G2", "G3") if not part[k]["passed"]]
            delta_mae = (None if part["change_mae"] is None or base_mae is None
                         else part["change_mae"] - base_mae)
            cond_ok = (not failed_cond and delta_mae is not None
                       and delta_mae <= MAX_ENCODE_CHANGE_MAE_GAP)
            if delta_mae is not None:
                degradations.append(delta_mae)
                if delta_mae > MAX_ENCODE_CHANGE_MAE_GAP:
                    encode_axis["reasons"].append(
                        "%s change MAE degradation %.2f exceeds %.1f BPM"
                        % (cond, delta_mae, MAX_ENCODE_CHANGE_MAE_GAP))
            if failed_cond:
                encode_axis["reasons"].append("%s failed %s" % (cond, ",".join(failed_cond)))
            encode_axis["conditions"][cond] = dict(
                people=part["evaluable"]["people"],
                change_mae=part["change_mae"],
                change_mae_delta=delta_mae,
                passed=cond_ok,
                failed=failed_cond,
            )
        if degradations:
            encode_axis["max_degradation"] = max(degradations)
        encode_axis["passed"] = (
            not encode_axis["reasons"]
            and all(c["passed"] for c in encode_axis["conditions"].values())
        )

    axes = [ax for ax in (subgroup_axis, encode_axis) if ax["evaluated"]]
    if not axes:
        g4 = dict(passed=False, reason="no subgroup or encode consistency axis",
                  subgroup=subgroup_axis, encode=encode_axis)
    else:
        g4 = dict(passed=all(ax["passed"] for ax in axes),
                  subgroup=subgroup_axis, encode=encode_axis)

    checks = dict(evaluable=core["evaluable"], G2=core["G2"], G3=core["G3"], G4=g4)
    failed = [name for name in ("evaluable", "G2", "G3", "G4") if not checks[name]["passed"]]
    return dict(passed=not failed, failed=failed, **checks)


def score_change_gates(records, baseline_condition="original", state_key="state",
                       baseline_states=(REST_STATE,), active_states=None,
                       subgroup_key="tone", min_people=MIN_PEOPLE,
                       min_group_people=MIN_PEOPLE, resamples=DEFAULT_RESAMPLES,
                       seed=DEFAULT_BOOTSTRAP_SEED):
    """Score G2 to G4 for every arm present in validated mirrxor-bench/1 records."""
    ctx, test_records, conditions = _prepare_change_records(
        records, baseline_condition, state_key, subgroup_key)
    arms = sorted({
        arm
        for r in test_records
        for arm in r["estimates"]
    })
    if not arms:
        raise ValidationError("no test estimates supplied")
    arm_reports = {
        arm: evaluate_arm(
            records, arm, baseline_condition=baseline_condition, state_key=state_key,
            baseline_states=baseline_states, active_states=active_states,
            subgroup_key=subgroup_key, min_people=min_people,
            min_group_people=min_group_people, resamples=resamples, seed=seed,
            _protocol_ctx=ctx, _test_records=test_records, _conditions=conditions)
        for arm in arms
    }
    return rounded(dict(
        schema=SCHEMA,
        kind="pulse_change_gates",
        baseline_condition=baseline_condition,
        state_key=state_key,
        baseline_states=list(baseline_states),
        subgroup_key=subgroup_key,
        conditions=conditions,
        test_windows_excluded_in_sample=ctx["in_sample_windows_excluded"],
        test_windows_without_reference=len(
            {r["window_id"] for r in test_records if r["reference_bpm"] is None}
        ),
        settings=dict(
            min_people=min_people,
            min_group_people=min_group_people,
            min_active_coverage=MIN_ACTIVE_COVERAGE,
            change_threshold_bpm=CHANGE_THRESHOLD_BPM,
            flat_threshold_bpm=FLAT_THRESHOLD_BPM,
            slope_range=list(SLOPE_RANGE),
            min_overall_corr=MIN_OVERALL_CORR,
            min_within_slope=MIN_WITHIN_SLOPE,
            min_within_corr=MIN_WITHIN_CORR,
            min_skill_vs_rest=MIN_SKILL_VS_REST,
            min_skill_vs_maneuver=MIN_SKILL_VS_MANEUVER,
            max_missed_share=MAX_MISSED_SHARE,
            max_subgroup_change_mae_gap=MAX_SUBGROUP_CHANGE_MAE_GAP,
            max_encode_change_mae_gap=MAX_ENCODE_CHANGE_MAE_GAP,
            resamples=resamples,
            seed=seed,
        ),
        arms=arm_reports,
    ))


def _generate_people_and_series(count, rng, static=False):
    """Invent people and chronological rest -> activity -> recovery HR series."""
    people = []
    series = []
    for index in range(count):
        person_id = "P%03d" % (index + 1)
        tone = TONES[index % len(TONES)]
        rest_hr = _clamp(rng.gauss(68.0, 9.0), 48.0, 100.0)
        gain = _clamp(rng.gauss(1.0, 0.05), 0.85, 1.15)
        offset = rng.gauss(0.0, 3.0)
        if static:
            act_shift = 0.0
            rec_shift = 0.0
        else:
            act_shift = _clamp(rng.gauss(22.0, 7.5), 6.0, 50.0)
            rec_shift = _clamp(0.45 * act_shift + rng.gauss(2.0, 5.0), -2.0, 35.0)
        people.append(dict(person_id=person_id, tone=tone, rest_hr=rest_hr,
                           gain=gain, offset=offset))

        plan = ([(REST_STATE, 0.0, 1.5)] * 4
                + [("activity", act_shift, 1.8 if not static else 1.5)] * 3
                + [("recovery", rec_shift + (0.0 if static else step), 1.5)
                   for step in (2.0, 0.0, -2.0)])
        windows = []
        for slot, (state, shift, jitter_sd) in enumerate(plan):
            true_bpm = _clamp(rest_hr + shift + rng.gauss(0.0, jitter_sd), 40.0, 195.0)
            ref_bpm = _clamp(true_bpm + rng.gauss(0.0, 1.0), 35.0, 200.0)
            windows.append(dict(
                slot=slot, state=state, true_bpm=true_bpm, reference_bpm=ref_bpm))
        series.append((people[-1], windows))
    return people, series


def _fit_maneuver_means(train_series):
    """Fit state-mean reference deltas on an independent training cohort."""
    deltas = defaultdict(list)
    for _, windows in train_series:
        rest_med = _median(w["reference_bpm"] for w in windows if w["state"] == REST_STATE)
        for w in windows:
            if w["state"] != REST_STATE:
                deltas[w["state"]].append(w["reference_bpm"] - rest_med)
    return {state: _mean(vals) for state, vals in deltas.items()}


def build_synthetic_cohort(count=60, seed=1, static=False,
                           conditions=SYNTHETIC_CONDITIONS, models=MODEL_ORDER):
    """Generate validated mirrxor-bench/1 records for synthetic change-gate cohorts.

    Covers resting-to-activity HR shifts, seated recovery, and static low-variance
    sessions across skin-tone groups and encode levels. Nothing here is measured.
    """
    train_rng = random.Random(seed * 10007 + 17)
    eval_rng = random.Random(seed * 10007 + 911)
    _, train_series = _generate_people_and_series(count, train_rng, static=False)
    maneuver_means = _fit_maneuver_means(train_series)
    _, eval_series = _generate_people_and_series(count, eval_rng, static=static)

    raw_records = []
    for person, windows in eval_series:
        pid = person["person_id"]
        rest_mean = _mean(w["reference_bpm"] for w in windows if w["state"] == REST_STATE)

        # Precompute per-condition predictions chronologically per person.
        preds = {cond: {m: [] for m in models} for cond in conditions}
        for cond in conditions:
            harsh = cond != "original"
            clean_noise_sd = 2.5 if harsh else 2.0
            ema_state = person["rest_hr"]
            for w in windows:
                delta_true = w["true_bpm"] - person["rest_hr"]
                ema_target = person["rest_hr"] + 0.60 * delta_true
                ema_state = 0.35 * ema_target + 0.65 * ema_state
                n_clean = eval_rng.gauss(0.0, clean_noise_sd)
                n_lag = eval_rng.gauss(0.0, clean_noise_sd)

                dark = person["tone"] == TONES[2]
                dark_gain = 0.45 * person["gain"] if dark else person["gain"]
                dark_noise = eval_rng.gauss(0.0, (4.0 if harsh else 3.5) if dark else clean_noise_sd)

                crf_gain = 0.45 * person["gain"] if harsh else person["gain"]
                crf_noise = eval_rng.gauss(0.0, 4.5 if harsh else 2.0)

                values = {
                    "resting_mean_memorizer": rest_mean,
                    "maneuver_only_predictor": rest_mean + maneuver_means.get(w["state"], 0.0),
                    "lagged_damped_tracker": ema_state + person["offset"] + n_lag,
                    "weak_dark_skin_tracker": (
                        person["rest_hr"] + person["offset"] + dark_gain * delta_true + dark_noise),
                    "weak_crf28_tracker": (
                        person["rest_hr"] + person["offset"] + crf_gain * delta_true + crf_noise),
                    "clean_change_tracker": (
                        person["rest_hr"] + person["offset"] + person["gain"] * delta_true + n_clean),
                }
                for m in models:
                    preds[cond][m].append(_clamp(values[m], 25.0, 250.0))

        for idx, w in enumerate(windows):
            wid = "%s-d0-w%02d" % (pid, w["slot"])
            for cond in conditions:
                estimates = [dict(method=m, bpm=round(preds[cond][m][idx], 4)) for m in models]
                raw_records.append(dict(
                    schema=SCHEMA,
                    person_id=pid,
                    day=0,
                    start_s=float(20 * w["slot"]),
                    duration_s=20.0,
                    window_id=wid,
                    role="test",
                    condition=cond,
                    reference_bpm=round(w["reference_bpm"], 4),
                    subgroups=dict(state=w["state"], tone=person["tone"]),
                    estimates=estimates,
                ))
    return validate_records(raw_records)


def run_cohort_study(cohorts=200, count=60, seed=0, resamples=DEFAULT_RESAMPLES,
                     conditions=SYNTHETIC_CONDITIONS, models=MODEL_ORDER):
    """Single-threaded synthetic study over dynamic and static low-variance cohorts."""
    summary = {}
    for regime, static in (("dynamic", False), ("static_low_variance", True)):
        stats = {
            m: dict(
                passed_all=0,
                evaluable_passed=0,
                g2_passed=0,
                g3_passed=0,
                g4_passed=0,
                overall_slopes=[],
                overall_rs=[],
                within_activity_slopes=[],
                within_recovery_slopes=[],
                change_maes=[],
                skill_vs_rest=[],
                skill_vs_maneuver=[],
                missed_shares=[],
                subgroup_gaps=[],
                encode_degradations=[],
            )
            for m in models
        }
        for i in range(cohorts):
            cohort_seed = seed + i + 1
            records = build_synthetic_cohort(
                count=count, seed=cohort_seed, static=static,
                conditions=conditions, models=models)
            report = score_change_gates(
                records, baseline_condition=conditions[0],
                resamples=resamples, seed=DEFAULT_BOOTSTRAP_SEED)
            for m in models:
                arm = report["arms"][m]
                entry = stats[m]
                entry["passed_all"] += int(arm["passed"])
                entry["evaluable_passed"] += int(arm["evaluable"]["passed"])
                entry["g2_passed"] += int(arm["G2"]["passed"])
                entry["g3_passed"] += int(arm["G3"]["passed"])
                entry["g4_passed"] += int(arm["G4"]["passed"])
                if arm["evaluable"]["passed"]:
                    g2, g3, g4 = arm["G2"], arm["G3"], arm["G4"]
                    if g2["overall_slope"] is not None:
                        entry["overall_slopes"].append(g2["overall_slope"])
                    if g2["overall_r"] is not None:
                        entry["overall_rs"].append(g2["overall_r"])
                    if g2["within"]["activity"]["slope"] is not None:
                        entry["within_activity_slopes"].append(g2["within"]["activity"]["slope"])
                    if g2["within"]["recovery"]["slope"] is not None:
                        entry["within_recovery_slopes"].append(g2["within"]["recovery"]["slope"])
                    if g3["change_mae"] is not None:
                        entry["change_maes"].append(g3["change_mae"])
                    if g3["skill_vs_rest"] is not None:
                        entry["skill_vs_rest"].append(g3["skill_vs_rest"])
                    if g3["skill_vs_maneuver"] is not None:
                        entry["skill_vs_maneuver"].append(g3["skill_vs_maneuver"])
                    if g3["missed_share"] is not None:
                        entry["missed_shares"].append(g3["missed_share"])
                    gap = g4["subgroup"].get("change_mae_gap")
                    if gap is not None:
                        entry["subgroup_gaps"].append(gap)
                    deg = g4["encode"].get("max_degradation")
                    if deg is not None:
                        entry["encode_degradations"].append(deg)

        regime_out = {}
        for m in models:
            e = stats[m]
            regime_out[m] = dict(
                cohorts=cohorts,
                passed_all=e["passed_all"],
                pass_rate=e["passed_all"] / cohorts if cohorts else None,
                evaluable_passed=e["evaluable_passed"],
                g2_passed=e["g2_passed"],
                g3_passed=e["g3_passed"],
                g4_passed=e["g4_passed"],
                mean_overall_slope=_mean(e["overall_slopes"]),
                mean_overall_r=_mean(e["overall_rs"]),
                mean_within_activity_slope=_mean(e["within_activity_slopes"]),
                mean_within_recovery_slope=_mean(e["within_recovery_slopes"]),
                mean_change_mae=_mean(e["change_maes"]),
                mean_skill_vs_rest=_mean(e["skill_vs_rest"]),
                mean_skill_vs_maneuver=_mean(e["skill_vs_maneuver"]),
                mean_missed_share=_mean(e["missed_shares"]),
                mean_subgroup_gap=_mean(e["subgroup_gaps"]),
                mean_encode_degradation=_mean(e["encode_degradations"]),
            )
        summary[regime] = regime_out

    return rounded(dict(
        schema=SCHEMA,
        kind="pulse_change_gates_study",
        cohorts=cohorts,
        people_per_cohort=count,
        seed=seed,
        resamples=resamples,
        conditions=list(conditions),
        regimes=summary,
    ))
