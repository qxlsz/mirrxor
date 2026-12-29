"""Isolated experimental prospective participant coverage audit on matched window rows.

Standard library only (Python 3.9+). Imports nothing from pulse/, runs no
model, reads no recordings or weights, uses no network and edits no locked
judge, lock or ledger.

Purpose
  Pooled window counts (accepted, within 5 BPM, over 10 BPM) and equal-window
  macro-averaged coverage cannot detect when a candidate drops all readings
  for a subset of participants (for example, 8 of 28) while compensating on
  other participants. Following review 37d0754, detailed public tables and
  suppression-disabled outputs are removed: public output is restricted to at
  most a single non-approving review status (`review_required` or
  `no_review_flag`), with `automatic_approval: false` and `guard_active: false`.
  Detailed diagnostics may be written only to an explicit private destination
  file under `.private/`, created exclusively (`O_CREAT | O_EXCL`) with
  restrictive `0600` permissions.

Modes
  synthetic   run the synthetic scenario suite and print status-only public JSON
  rows        audit a local private matched-rows JSON file, write the detailed
              report exclusively to --private-report under .private/, and print
              status-only public JSON to stdout

Experimental diagnostic only. Activates no guard, never grants automatic
approval, never modifies a locked verdict, never reviews stale aggregate
reports and never opens replay or the holdout.
"""
import argparse
from collections import Counter
import errno
import json
import math
import os
from pathlib import Path
import sys

SCHEMA = 'prospective-coverage-audit/2'
DEFAULT_CODECS = ('avi', '28', '43')
DEFAULT_GATED_CODECS = ('avi', '28')
RESERVED_PARTICIPANTS = frozenset(range(57, 65))
FIT_PARTICIPANTS = (
    1, 2, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16,
    17, 18, 19, 20, 21, 22, 33, 34, 35, 36, 37, 38, 39, 40,
)
# Tracked public single-window v0.4 FIT development counts (224 attempts/encode).
V04_FIT_COUNTS = {
    'avi': dict(total=224, accepted=101, within5=95, over10=1, structural=53),
    '28': dict(total=224, accepted=53, within5=49, over10=3, structural=53),
    '43': dict(total=224, accepted=4, within5=1, over10=2, structural=48),
}
FLAG_POLICIES = (
    'pooled_only',
    'net_people_half',
    'within5_sign_test',
    'zero_total_dropout',
    'effective_coverage_concentration',
    'prospective_coverage_guard',
)
PUBLIC_REVIEW_STATUSES = frozenset({'review_required', 'no_review_flag'})
PUBLIC_KEYS = frozenset({
    'schema',
    'scope',
    'review_status',
    'automatic_approval',
    'guard_active',
    'prospective_only',
    'holdout_eligible',
    'replay_opened',
})
PRIVATE_KEYS = frozenset({
    'participant', 'participants', 'label', 'bpm', 'v04', 'v07',
    'people', 'windows', 'per_participant', 'dropped_participants',
    'vendored', 'findings', 'detail', 'summary', 'raw_summary',
    'subgroups', 'by_codec', 'flags', 'flag_details', 'trigger_codes',
    'suppression', 'suppression_comparison', 'attempt_counts',
})
STATUS_RANK = {'pass': 0, 'review': 1, 'fail': 2}


class Refusal(Exception):
    """The prospective audit refused the input or destination before acting."""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _bpm(value):
    return value is None or _number(value)


def _state(error):
    if error is None:
        return 'A'
    return 'G' if abs(error) <= 5 else 'M' if abs(error) <= 10 else 'B'


def _sign_test(better, worse):
    """Exact two-sided binomial sign test dropping ties."""
    n = better + worse
    if not n:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(better, worse) + 1)) / (2 ** n)
    return min(1.0, 2.0 * tail)


def _worst(statuses):
    if not statuses:
        return 'pass'
    return max(statuses, key=lambda s: STATUS_RANK[s])


def _walk_keys(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield key
            yield from _walk_keys(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from _walk_keys(item)


# ---------------------------------------------------------------- admission

def pair_window_files(baseline, candidate):
    """Join two per-window files ({windows: [...]}) into matched rows before admission."""
    if not isinstance(baseline, dict) or not isinstance(candidate, dict):
        raise Refusal('baseline and candidate must be JSON objects with windows lists')
    if not isinstance(baseline.get('windows'), list) or not isinstance(candidate.get('windows'), list):
        raise Refusal('baseline and candidate each need a windows list')
    base_map = {}
    for row in baseline['windows']:
        if not isinstance(row, dict):
            raise Refusal('window row must be an object')
        key = (row.get('participant'), row.get('window'), row.get('codec'))
        if key in base_map:
            raise Refusal(f'duplicate baseline window {key}')
        base_map[key] = row
    cand_map = {}
    for row in candidate['windows']:
        if not isinstance(row, dict):
            raise Refusal('window row must be an object')
        key = (row.get('participant'), row.get('window'), row.get('codec'))
        if key in cand_map:
            raise Refusal(f'duplicate candidate window {key}')
        cand_map[key] = row
    if base_map.keys() != cand_map.keys():
        diff = len(base_map.keys() ^ cand_map.keys())
        raise Refusal(f'{diff} scheduled attempts appear in only one model')
    windows = []
    for key in sorted(base_map, key=lambda k: (str(k[2]), k[0], k[1])):
        b, c = base_map[key], cand_map[key]
        if b.get('label') != c.get('label'):
            raise Refusal(f'mismatched label at {key}')
        subgroup = b.get('subgroup', c.get('subgroup', b.get('group', c.get('group'))))
        if (b.get('subgroup') is not None and c.get('subgroup') is not None
                and b['subgroup'] != c['subgroup']):
            raise Refusal(f'mismatched subgroup at {key}')
        row = dict(
            participant=b['participant'],
            window=b['window'],
            codec=b['codec'],
            label=b['label'],
            baseline=b.get('bpm'),
            candidate=c.get('bpm'),
            usable=b.get('usable', True) and c.get('usable', True),
        )
        if subgroup is not None:
            row['subgroup'] = subgroup
        windows.append(row)
    return dict(windows=windows)


def admit_matched_rows(data, reserved=RESERVED_PARTICIPANTS, codecs=None):
    """Validate matched baseline/candidate window rows before computing any metric.

    Accepts either:
      - matched rows with keys baseline/candidate (or v04/v07 from v07-pairs/1)
      - a dict containing 'windows': [...]
    """
    if isinstance(data, dict):
        if not isinstance(data.get('windows'), list):
            raise Refusal('expected an object with a windows list')
        raw_rows = data['windows']
    elif isinstance(data, list):
        raw_rows = data
    else:
        raise Refusal('expected a matched-rows object or list of window rows')
    if not raw_rows:
        raise Refusal('windows list is empty')

    seen = set()
    normalized = []
    person_subgroups = {}
    person_slots = {}
    codec_set = set()
    for row in raw_rows:
        if not isinstance(row, dict):
            raise Refusal('each window row must be a JSON object')
        if 'baseline' in row and 'candidate' in row:
            b_val, c_val = row['baseline'], row['candidate']
        elif 'v04' in row and 'v07' in row:
            b_val, c_val = row['v04'], row['v07']
        else:
            raise Refusal('window rows must provide baseline/candidate or v04/v07 estimates')

        person = row.get('participant')
        window = row.get('window')
        codec = row.get('codec')
        label = row.get('label')
        usable = row.get('usable', True)
        if (type(person) is not int or type(window) is not int or window < 0
                or not isinstance(codec, str) or not codec
                or not _number(label) or type(usable) is not bool
                or not _bpm(b_val) or not _bpm(c_val)):
            raise Refusal('window row has a missing or invalid field type')
        if person in reserved:
            raise Refusal('names a reserved holdout participant. Ranks 57-64 stay closed')
        if codecs is not None and codec not in codecs:
            raise Refusal(f'unexpected codec {codec!r}')
        if not usable and (b_val is not None or c_val is not None):
            raise Refusal('structural unusable attempt carries a reading')

        key = (person, window, codec)
        if key in seen:
            raise Refusal(f'duplicate scheduled attempt {key}')
        seen.add(key)
        codec_set.add(codec)
        person_slots.setdefault(person, set()).add((window, codec))

        subgroup = row.get('subgroup', row.get('fold', row.get('group')))
        if subgroup is not None:
            if not isinstance(subgroup, str) or not subgroup:
                raise Refusal('subgroup label must be a non-empty string when present')
            prev = person_subgroups.setdefault(person, subgroup)
            if prev != subgroup:
                raise Refusal(f'participant {person} assigned to multiple subgroups ({prev}, {subgroup})')

        normalized.append(dict(
            participant=person,
            window=window,
            codec=codec,
            label=float(label),
            baseline=None if b_val is None else float(b_val),
            candidate=None if c_val is None else float(c_val),
            usable=usable,
            subgroup=subgroup,
        ))

    if person_subgroups and len(person_subgroups) != len(person_slots):
        raise Refusal('subgroup must be present for all participants or none')

    # Verify labels match across encodes for the same (participant, window).
    labels = {}
    for row in normalized:
        pw = (row['participant'], row['window'])
        prev = labels.setdefault(pw, row['label'])
        if prev != row['label']:
            raise Refusal(f'label differs across encodes for participant window {pw}')

    # Verify every participant has identical scheduled (window, codec) slots.
    slot_sets = {frozenset(slots) for slots in person_slots.values()}
    if len(slot_sets) > 1:
        raise Refusal('participants do not share identical scheduled (window, codec) attempts')

    ordered_codecs = tuple(c for c in DEFAULT_CODECS if c in codec_set) + tuple(
        sorted(codec_set - set(DEFAULT_CODECS))
    )
    return normalized, ordered_codecs


# ---------------------------------------------------------------- accounting

def _window_counts(rows, side):
    states = Counter(_state(None if r[side] is None else r[side] - r['label']) for r in rows)
    total = len(rows)
    return dict(
        total=total,
        accepted=total - states['A'],
        abstained=states['A'],
        within5=states['G'],
        over10=states['B'],
        structural=sum(not r['usable'] for r in rows),
    )


def _effective_participants(accepted_counts):
    """Inverse Herfindahl index of accepted readings across participants."""
    total = sum(accepted_counts)
    if total <= 0:
        return 0.0
    denom = sum((c / total) ** 2 for c in accepted_counts if c > 0)
    return 0.0 if denom == 0 else round(1.0 / denom, 4)


def _bottom_quartile_mean(counts):
    """Mean accepted readings among the lowest-coverage 25% of participants."""
    if not counts:
        return 0.0
    ordered = sorted(counts)
    k = max(1, len(ordered) // 4)
    return round(sum(ordered[:k]) / k, 4)


def summarize_scope(rows):
    """Compute pooled, macro-window and participant-level coverage metrics for a row slice."""
    by_person = {}
    for row in rows:
        by_person.setdefault(row['participant'], []).append(row)

    people_stats = []
    for person in sorted(by_person):
        prows = by_person[person]
        b_states = [_state(None if r['baseline'] is None else r['baseline'] - r['label']) for r in prows]
        c_states = [_state(None if r['candidate'] is None else r['candidate'] - r['label']) for r in prows]
        b_acc = sum(s != 'A' for s in b_states)
        c_acc = sum(s != 'A' for s in c_states)
        b_w5 = sum(s == 'G' for s in b_states)
        c_w5 = sum(s == 'G' for s in c_states)
        b_o10 = sum(s == 'B' for s in b_states)
        c_o10 = sum(s == 'B' for s in c_states)
        over10_only_loss = b_acc > 0 and c_acc == 0 and b_o10 == b_acc
        people_stats.append(dict(
            participant=person,
            total=len(prows),
            baseline_accepted=b_acc,
            candidate_accepted=c_acc,
            baseline_within5=b_w5,
            candidate_within5=c_w5,
            baseline_over10=b_o10,
            candidate_over10=c_o10,
            lost_all=(b_acc > 0 and c_acc == 0),
            harmful_lost_all=(b_acc > 0 and c_acc == 0 and not over10_only_loss),
            lost_all_over10_only=over10_only_loss,
            lost_all_within5=(b_w5 > 0 and c_w5 == 0),
            gained_from_zero=(b_acc == 0 and c_acc > 0),
            gained_within5_from_zero=(b_w5 == 0 and c_w5 > 0),
        ))

    n_people = len(people_stats)
    b_win = _window_counts(rows, 'baseline')
    c_win = _window_counts(rows, 'candidate')

    b_cov = sum(p['baseline_accepted'] > 0 for p in people_stats)
    c_cov = sum(p['candidate_accepted'] > 0 for p in people_stats)
    retained = sum(p['baseline_accepted'] > 0 and p['candidate_accepted'] > 0 for p in people_stats)
    lost_all = sum(p['lost_all'] for p in people_stats)
    harmful_lost_all = sum(p['harmful_lost_all'] for p in people_stats)
    lost_all_over10_only = sum(p['lost_all_over10_only'] for p in people_stats)
    gained_from_zero = sum(p['gained_from_zero'] for p in people_stats)
    never_covered = sum(p['baseline_accepted'] == 0 and p['candidate_accepted'] == 0 for p in people_stats)

    b_w5_cov = sum(p['baseline_within5'] > 0 for p in people_stats)
    c_w5_cov = sum(p['candidate_within5'] > 0 for p in people_stats)
    lost_all_w5 = sum(p['lost_all_within5'] for p in people_stats)
    gained_w5_zero = sum(p['gained_within5_from_zero'] for p in people_stats)

    acc_better = sum(p['candidate_accepted'] > p['baseline_accepted'] for p in people_stats)
    acc_worse = sum(p['candidate_accepted'] < p['baseline_accepted'] for p in people_stats)
    acc_tied = n_people - acc_better - acc_worse
    w5_better = sum(p['candidate_within5'] > p['baseline_within5'] for p in people_stats)
    w5_worse = sum(p['candidate_within5'] < p['baseline_within5'] for p in people_stats)
    w5_tied = n_people - w5_better - w5_worse

    b_acc_list = [p['baseline_accepted'] for p in people_stats]
    c_acc_list = [p['candidate_accepted'] for p in people_stats]
    b_macro = round(sum(p['baseline_accepted'] / p['total'] for p in people_stats) / n_people, 6) if n_people else 0.0
    c_macro = round(sum(p['candidate_accepted'] / p['total'] for p in people_stats) / n_people, 6) if n_people else 0.0

    b_pooled_rate = round(b_win['accepted'] / b_win['total'], 6) if b_win['total'] else 0.0
    c_pooled_rate = round(c_win['accepted'] / c_win['total'], 6) if c_win['total'] else 0.0

    aggregate = dict(
        total_participants=n_people,
        attempt_counts=dict(baseline=b_win, candidate=c_win),
        pooled_window_coverage=dict(baseline=b_pooled_rate, candidate=c_pooled_rate),
        macro_window_coverage=dict(baseline=b_macro, candidate=c_macro),
        baseline_covered=b_cov,
        candidate_covered=c_cov,
        retained=retained,
        lost_all=lost_all,
        harmful_lost_all=harmful_lost_all,
        lost_all_over10_only=lost_all_over10_only,
        gained_from_zero=gained_from_zero,
        never_covered=never_covered,
        net_covered_delta=c_cov - b_cov,
        baseline_within5_covered=b_w5_cov,
        candidate_within5_covered=c_w5_cov,
        lost_all_within5=lost_all_w5,
        gained_within5_from_zero=gained_w5_zero,
        accepted_movement=dict(
            better=acc_better,
            worse=acc_worse,
            tied=acc_tied,
            sign_p=round(_sign_test(acc_better, acc_worse), 6),
        ),
        within5_movement=dict(
            better=w5_better,
            worse=w5_worse,
            tied=w5_tied,
            sign_p=round(_sign_test(w5_better, w5_worse), 6),
        ),
        effective_participants=dict(
            baseline=_effective_participants(b_acc_list),
            candidate=_effective_participants(c_acc_list),
        ),
        bottom_quartile_mean_accepted=dict(
            baseline=_bottom_quartile_mean(b_acc_list),
            candidate=_bottom_quartile_mean(c_acc_list),
        ),
    )
    private_detail = dict(
        per_participant=people_stats,
        dropped_participants=[p['participant'] for p in people_stats if p['lost_all']],
    )
    return aggregate, private_detail


# ---------------------------------------------------------------- private review flags

def _rate(num, den):
    return 0.0 if den <= 0 else num / den


def evaluate_flags(summary, codecs=DEFAULT_CODECS, gated_codecs=DEFAULT_GATED_CODECS,
                   min_baseline_covered=5, min_subgroup_covered=4):
    """Evaluate experimental private review flag policies on one coverage summary.

    Private diagnostic output only. None of these policies is an active gate.
    """
    overall = summary['overall']
    by_codec = summary['by_codec']
    subgroups = summary['subgroups']
    gated = [c for c in gated_codecs if c in by_codec]

    out = {}

    # 1. pooled_only: mirrors locked v0.7/ratchet pooled & per-encode non-regression.
    pooled_reasons, pooled_codes, pooled_statuses = [], [], []
    for scope_name, cell in [('overall', overall)] + [(f'codec/{c}', by_codec[c]) for c in codecs if c in by_codec]:
        bw, cw = cell['attempt_counts']['baseline'], cell['attempt_counts']['candidate']
        prefix = 'overall' if scope_name == 'overall' else f'codec_{scope_name.split("/")[1]}'
        if cw['within5'] < bw['within5']:
            pooled_statuses.append('fail')
            pooled_codes.append(f'{prefix}_within5_drop')
            pooled_reasons.append(f'{scope_name}: within5 fell {bw["within5"]} -> {cw["within5"]}')
        if cw['accepted'] < bw['accepted']:
            pooled_statuses.append('fail')
            pooled_codes.append(f'{prefix}_accepted_drop')
            pooled_reasons.append(f'{scope_name}: accepted fell {bw["accepted"]} -> {cw["accepted"]}')
        if cw['over10'] > bw['over10']:
            pooled_statuses.append('fail')
            pooled_codes.append(f'{prefix}_over10_rise')
            pooled_reasons.append(f'{scope_name}: over10 rose {bw["over10"]} -> {cw["over10"]}')
    out['pooled_only'] = dict(status=_worst(pooled_statuses), trigger_codes=pooled_codes, reasons=pooled_reasons)

    # 2. net_people_half: closest repo prior from pulse_audit.py:383-385 (pb*2 <= pa).
    net_reasons, net_codes, net_statuses = [], [], []
    for scope_name, cell in [('overall', overall)] + [(f'codec/{c}', by_codec[c]) for c in codecs if c in by_codec]:
        pa, pb = cell['baseline_covered'], cell['candidate_covered']
        prefix = 'overall' if scope_name == 'overall' else f'codec_{scope_name.split("/")[1]}'
        if pb < pa:
            level = 'fail' if pa > 0 and pb * 2 <= pa else 'review'
            net_statuses.append(level)
            net_codes.append(f'{prefix}_net_half_drop' if level == 'fail' else f'{prefix}_net_drop')
            net_reasons.append(f'{scope_name}: people with output {pa} -> {pb}')
    out['net_people_half'] = dict(status=_worst(net_statuses), trigger_codes=net_codes, reasons=net_reasons)

    # 3. within5_sign_test: closest repo paired check from temporal_audit.py:413-416.
    sign_reasons, sign_codes, sign_statuses = [], [], []
    for scope_name, cell in [('overall', overall)] + [(f'codec/{c}', by_codec[c]) for c in gated]:
        mv = cell['within5_movement']
        prefix = 'overall' if scope_name == 'overall' else f'codec_{scope_name.split("/")[1]}'
        if mv['worse'] > mv['better']:
            level = 'fail' if mv['sign_p'] < 0.05 else 'review'
            sign_statuses.append(level)
            sign_codes.append(f'{prefix}_sign_test_fail' if level == 'fail' else f'{prefix}_sign_test_warn')
            sign_reasons.append(
                f'{scope_name}: within5 people worse={mv["worse"]} > better={mv["better"]} '
                f'(sign_p={mv["sign_p"]:.4f})'
            )
    out['within5_sign_test'] = dict(status=_worst(sign_statuses), trigger_codes=sign_codes, reasons=sign_reasons)

    # 4. zero_total_dropout: naive strict rule flagging any lost_all >= 1.
    zero_reasons, zero_codes, zero_statuses = [], [], []
    if overall['lost_all'] > 0:
        zero_statuses.append('fail')
        zero_codes.append('overall_any_dropout')
        zero_reasons.append(f'overall: {overall["lost_all"]} of {overall["baseline_covered"]} lost all readings')
    for c in codecs:
        if c not in by_codec:
            continue
        cell = by_codec[c]
        if cell['lost_all'] > 0:
            level = 'fail' if c in gated else 'review'
            zero_statuses.append(level)
            zero_codes.append(f'codec_{c}_any_dropout')
            zero_reasons.append(f'codec/{c}: {cell["lost_all"]} of {cell["baseline_covered"]} lost all readings')
    out['zero_total_dropout'] = dict(status=_worst(zero_statuses), trigger_codes=zero_codes, reasons=zero_reasons)

    # 5. effective_coverage_concentration: effective participant count + bottom-quartile tail.
    conc_reasons, conc_codes, conc_statuses = [], [], []
    for scope_name, cell in [('overall', overall)] + [(f'codec/{c}', by_codec[c]) for c in gated]:
        if cell['baseline_covered'] < min_baseline_covered:
            continue
        prefix = 'overall' if scope_name == 'overall' else f'codec_{scope_name.split("/")[1]}'
        eb = cell['effective_participants']['baseline']
        ec = cell['effective_participants']['candidate']
        drop = 0.0 if eb <= 0 else (eb - ec) / eb
        if drop >= 0.20:
            conc_statuses.append('fail')
            conc_codes.append(f'{prefix}_effective_participants_drop_fail')
            conc_reasons.append(f'{scope_name}: effective participants {eb:.2f} -> {ec:.2f} (-{drop:.1%})')
        elif drop >= 0.10:
            conc_statuses.append('review')
            conc_codes.append(f'{prefix}_effective_participants_drop_review')
            conc_reasons.append(f'{scope_name}: effective participants {eb:.2f} -> {ec:.2f} (-{drop:.1%})')
        qb = cell['bottom_quartile_mean_accepted']['baseline']
        qc = cell['bottom_quartile_mean_accepted']['candidate']
        if qb > 0 and qc < qb * 0.5:
            conc_statuses.append('fail')
            conc_codes.append(f'{prefix}_bottom_quartile_drop_fail')
            conc_reasons.append(f'{scope_name}: bottom-quartile mean accepted {qb:.2f} -> {qc:.2f}')
        elif qc < qb:
            conc_statuses.append('review')
            conc_codes.append(f'{prefix}_bottom_quartile_drop_review')
            conc_reasons.append(f'{scope_name}: bottom-quartile mean accepted {qb:.2f} -> {qc:.2f}')
    out['effective_coverage_concentration'] = dict(
        status=_worst(conc_statuses), trigger_codes=conc_codes, reasons=conc_reasons,
    )

    # 6. prospective_coverage_guard: experimental heuristic challenged in 37d0754 (not active).
    guard_reasons, guard_codes, guard_statuses = [], [], []
    for scope_name, cell in [('overall', overall)] + [(f'codec/{c}', by_codec[c]) for c in gated]:
        prefix = 'overall' if scope_name == 'overall' else f'codec_{scope_name.split("/")[1]}'
        b_cov = cell['baseline_covered']
        c_cov = cell['candidate_covered']
        harmful_lost = cell['harmful_lost_all']
        b_w5_cov = cell['baseline_within5_covered']
        c_w5_cov = cell['candidate_within5_covered']
        lost_w5 = cell['lost_all_within5']
        if b_cov == 0:
            continue
        if b_cov < min_baseline_covered:
            if b_w5_cov >= 2 and c_w5_cov == 0:
                guard_statuses.append('review')
                guard_codes.append(f'{prefix}_sparse_collapse')
                guard_reasons.append(
                    f'{scope_name}: sparse baseline lost all {b_w5_cov} within5-covered participants'
                )
            continue
        # Net retention excludes beneficial over-10-only withholdings from effective baseline denominator.
        adj_base = max(0, b_cov - cell['lost_all_over10_only'])
        if adj_base >= min_baseline_covered and c_cov * 10 < adj_base * 9:
            guard_statuses.append('fail')
            guard_codes.append(f'{prefix}_net_retention_fail')
            guard_reasons.append(
                f'{scope_name}: net covered participants {b_cov} -> {c_cov} '
                f'(below 90% of {adj_base} non-over10-only baseline covered)'
            )
        harmful_rate = _rate(harmful_lost, b_cov)
        if harmful_rate >= 0.20 and harmful_lost >= 2:
            guard_statuses.append('fail')
            guard_codes.append(f'{prefix}_gross_dropout_fail')
            guard_reasons.append(
                f'{scope_name}: {harmful_lost} of {b_cov} ({harmful_rate:.1%}) baseline-covered '
                'participants lost all readings'
            )
        elif (b_w5_cov >= min_baseline_covered
              and lost_w5 >= max(3, math.ceil(0.15 * b_w5_cov))):
            guard_statuses.append('fail')
            guard_codes.append(f'{prefix}_within5_dropout_fail')
            guard_reasons.append(
                f'{scope_name}: {lost_w5} of {b_w5_cov} within5-covered participants lost all within5 readings'
            )
        elif harmful_lost >= 2 or (harmful_rate >= 0.10 and harmful_lost >= 1):
            guard_statuses.append('review')
            guard_codes.append(f'{prefix}_gross_dropout_review')
            guard_reasons.append(
                f'{scope_name}: {harmful_lost} of {b_cov} ({harmful_rate:.1%}) lost all readings'
            )
        elif adj_base > 0 and c_cov < adj_base:
            guard_statuses.append('review')
            guard_codes.append(f'{prefix}_net_retention_review')
            guard_reasons.append(
                f'{scope_name}: net covered participants declined {b_cov} -> {c_cov}'
            )

    # Diagnostic (non-gated) codecs: never hard-fail on sparse counts, review only on full collapse.
    for c in codecs:
        if c not in by_codec or c in gated:
            continue
        cell = by_codec[c]
        if cell['baseline_within5_covered'] >= 2 and cell['candidate_within5_covered'] == 0:
            guard_statuses.append('review')
            guard_codes.append(f'codec_{c}_diagnostic_collapse')
            guard_reasons.append(
                f'codec/{c}: diagnostic encode lost all {cell["baseline_within5_covered"]} within5-covered participants'
            )

    # Subgroup floor checks across declared subgroups.
    worst_subgroup_dropout = 0.0
    subgroup_fail_count = 0
    subgroup_review_count = 0
    for name in sorted(subgroups):
        cell = subgroups[name]
        b_cov = cell['baseline_covered']
        c_cov = cell['candidate_covered']
        harmful_lost = cell['harmful_lost_all']
        b_w5_cov = cell['baseline_within5_covered']
        if b_cov == 0:
            continue
        rate = _rate(harmful_lost, b_cov)
        worst_subgroup_dropout = max(worst_subgroup_dropout, rate)
        if b_w5_cov >= 2 and c_cov == 0:
            guard_statuses.append('fail')
            subgroup_fail_count += 1
            guard_codes.append('subgroup_collapse_fail')
            guard_reasons.append(f'subgroup/{name}: complete coverage collapse ({b_cov} -> 0)')
        elif b_cov >= min_subgroup_covered and harmful_lost >= 2 and rate >= 0.50:
            guard_statuses.append('fail')
            subgroup_fail_count += 1
            guard_codes.append('subgroup_dropout_fail')
            guard_reasons.append(
                f'subgroup/{name}: disproportionate dropout {harmful_lost}/{b_cov} ({rate:.1%})'
            )
        elif b_cov >= min_subgroup_covered and harmful_lost >= 2 and rate >= 0.25:
            guard_statuses.append('review')
            subgroup_review_count += 1
            guard_codes.append('subgroup_dropout_review')
            guard_reasons.append(
                f'subgroup/{name}: elevated dropout {harmful_lost}/{b_cov} ({rate:.1%})'
            )

    out['prospective_coverage_guard'] = dict(
        status=_worst(guard_statuses),
        trigger_codes=sorted(set(guard_codes)),
        reasons=guard_reasons,
        subgroup_fail_count=subgroup_fail_count,
        subgroup_review_count=subgroup_review_count,
        worst_subgroup_harmful_dropout_rate=round(worst_subgroup_dropout, 4),
    )
    return out


# ---------------------------------------------------------------- main audit

def _public_status_payload(review_status):
    if review_status not in PUBLIC_REVIEW_STATUSES:
        raise RuntimeError(f'invalid public review_status {review_status!r}')
    public = dict(
        schema=SCHEMA,
        scope='prospective-coverage-status',
        review_status=review_status,
        automatic_approval=False,
        guard_active=False,
        prospective_only=True,
        holdout_eligible=False,
        replay_opened=False,
    )
    keys = set(_walk_keys(public))
    if keys != PUBLIC_KEYS or (keys & PRIVATE_KEYS):
        raise RuntimeError('internal hygiene violation: public output exceeded status-only contract')
    return public


def audit_matched_rows(data, reserved=RESERVED_PARTICIPANTS, gated_codecs=DEFAULT_GATED_CODECS,
                       suppression='status_only', min_baseline_covered=5,
                       min_subgroup_covered=4):
    """Run the isolated experimental prospective participant coverage audit.

    Returns (private_report, public_status). Raises Refusal before scoring on
    schema, pairing, holdout-boundary or suppression-policy violations.

    Public output contains at most a single non-approving review status and
    never includes detailed tables, counts, trigger codes or automatic approval.
    """
    if suppression != 'status_only':
        raise Refusal(
            'detailed public tables and disabled suppression are prohibited; '
            'public output is restricted to status_only'
        )
    rows, codecs = admit_matched_rows(data, reserved=reserved)
    overall, overall_private = summarize_scope(rows)
    by_codec = {}
    by_codec_private = {}
    for codec in codecs:
        agg, priv = summarize_scope([r for r in rows if r['codec'] == codec])
        by_codec[codec] = agg
        by_codec_private[codec] = priv

    subgroups = {}
    subgroups_private = {}
    subgroup_names = sorted({r['subgroup'] for r in rows if r['subgroup'] is not None})
    for name in subgroup_names:
        agg, priv = summarize_scope([r for r in rows if r['subgroup'] == name])
        subgroups[name] = agg
        subgroups_private[name] = priv

    raw_summary = dict(overall=overall, by_codec=by_codec, subgroups=subgroups)
    flags = evaluate_flags(
        raw_summary,
        codecs=codecs,
        gated_codecs=gated_codecs,
        min_baseline_covered=min_baseline_covered,
        min_subgroup_covered=min_subgroup_covered,
    )
    review_status = (
        'review_required'
        if flags['prospective_coverage_guard']['status'] != 'pass'
        else 'no_review_flag'
    )
    public = _public_status_payload(review_status)
    private = dict(
        public,
        codecs=list(codecs),
        gated_codecs=[c for c in gated_codecs if c in codecs],
        flag_details=flags,
        raw_summary=raw_summary,
        private_detail=dict(
            overall=overall_private,
            by_codec=by_codec_private,
            subgroups=subgroups_private,
        ),
    )
    return private, public


# ---------------------------------------------------------------- private report writer

def _validate_private_destination(destination):
    """Validate an explicit destination file path under a .private/ directory.

    Rejects missing paths, paths outside .private/, symlinks (including
    dangling symlinks and symlinked ancestors under .private/), directories,
    and any existing path so prior files are always preserved.
    """
    if destination is None or not str(destination).strip():
        raise Refusal('--private-report requires an explicit file path under a .private/ directory')
    raw_path = Path(destination)
    if not raw_path.name or raw_path.name in ('.', '..', '.private'):
        raise Refusal('--private-report must name a file inside a .private/ directory, not a directory')

    abs_path = Path(os.path.abspath(str(raw_path)))
    parts = abs_path.parts
    if '.private' not in parts:
        raise Refusal('--private-report must lie under a .private/ directory, which Git ignores')
    priv_idx = len(parts) - 1 - parts[::-1].index('.private')
    if priv_idx == len(parts) - 1:
        raise Refusal('--private-report must name a file inside .private/, not .private itself')

    # Walk from .private down to target: refuse any symlink at or beneath .private,
    # and refuse any existing target (file, symlink or directory).
    cur = Path(*parts[:priv_idx + 1])
    if cur.is_symlink():
        raise Refusal('--private-report .private directory must not be a symlink')
    for part in parts[priv_idx + 1:-1]:
        cur = cur / part
        if cur.is_symlink():
            raise Refusal('--private-report parent directory under .private/ must not be a symlink')
        if cur.exists() and not cur.is_dir():
            raise Refusal('--private-report parent path is not a directory')

    if abs_path.is_symlink() or abs_path.exists():
        raise Refusal('--private-report destination already exists; refusing to overwrite')

    # Confirm the resolved nearest existing ancestor still keeps .private in its resolved path
    # once joined with the relative suffix (guards against symlinked ancestors above .private).
    existing = abs_path.parent
    suffix = []
    while not existing.exists() and existing != existing.parent:
        suffix.append(existing.name)
        existing = existing.parent
    resolved_parent = existing.resolve()
    for part in reversed(suffix):
        resolved_parent = resolved_parent / part
    if '.private' not in resolved_parent.parts:
        raise Refusal('--private-report resolved parent escapes .private/')
    return abs_path, priv_idx


def _ensure_private_dirs(abs_path, priv_idx):
    """Create missing directories from .private down to abs_path.parent with 0700 mode."""
    parts = abs_path.parts
    # First ensure any missing ancestors above .private exist? No: refuse if parent of .private is missing
    # so typos do not create stray directories outside an existing root.
    above = Path(*parts[:priv_idx])
    if not above.is_dir():
        raise Refusal('parent directory of .private/ does not exist')
    cur = above
    for part in parts[priv_idx:-1]:
        cur = cur / part
        if cur.is_symlink():
            raise Refusal('--private-report path component under .private/ is a symlink')
        if not cur.exists():
            os.mkdir(cur, 0o700)
            os.chmod(cur, 0o700)
        elif not cur.is_dir():
            raise Refusal('--private-report parent path is not a directory')


def write_private_report(report, destination):
    """Atomically and exclusively create a 0600 private report file under .private/."""
    abs_path, priv_idx = _validate_private_destination(destination)
    payload = json.dumps(report, indent=2, allow_nan=False) + '\n'
    _ensure_private_dirs(abs_path, priv_idx)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    fd = None
    created = False
    try:
        fd = os.open(str(abs_path), flags, 0o600)
        created = True
        if hasattr(os, 'fchmod'):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            fd = None
            handle.write(payload)
            handle.flush()
    except FileExistsError:
        raise Refusal('--private-report destination already exists; refusing to overwrite') from None
    except OSError as error:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if created:
            try:
                os.unlink(str(abs_path))
            except OSError:
                pass
        if error.errno in (errno.EEXIST, errno.ELOOP, errno.EISDIR):
            raise Refusal('--private-report destination already exists or is not a regular file') from None
        raise
    return abs_path


# ---------------------------------------------------------------- synthetic fixtures

def _label(person, window):
    return 70 + (person * 7 + window * 3) % 60


def _fold(rank):
    return f'fold{rank % 4}'


def _make_base_rows(counts=V04_FIT_COUNTS, participants=FIT_PARTICIPANTS,
                    subgroup_map=None, covered_participants=None):
    """Build deterministic synthetic matched rows matching exact pooled counts.

    By default distributes accepted readings across all 28 FIT participants
    (round-robin by window slot), then assigns structural failures only to
    abstained slots.
    """
    participants = tuple(participants)
    covered = list(participants if covered_participants is None else covered_participants)
    uncovered = [p for p in participants if p not in set(covered)]
    subgroup_map = subgroup_map or {p: _fold(p) for p in participants}

    windows = []
    for codec, spec in counts.items():
        slots = [(p, w) for w in range(8) for p in covered]
        slots += [(p, w) for w in range(8) for p in uncovered]
        mid = spec['accepted'] - spec['within5'] - spec['over10']
        errors = [(-1) ** i * (i % 5) for i in range(spec['within5'])]
        errors += [7] * mid
        errors += [(-1) ** i * 20 for i in range(spec['over10'])]
        errors += [None] * (spec['total'] - spec['accepted'])
        for (person, slot), err in zip(slots, errors):
            truth = _label(person, slot)
            bpm = None if err is None else truth + err
            windows.append(dict(
                participant=person,
                window=slot,
                codec=codec,
                label=truth,
                fold=_fold(person),
                subgroup=subgroup_map[person],
                usable=True,
                v04=bpm,
                v07=bpm,
            ))
        # Assign structural failures to highest-window abstained slots across all participants
        # so every participant retains usable early windows unless explicitly constructed otherwise.
        abstained = [r for r in windows if r['codec'] == codec and r['v04'] is None]
        abstained.sort(key=lambda r: (-r['window'], -r['participant']))
        for r in abstained[:spec['structural']]:
            r['usable'] = False
    return dict(windows=windows)


def _reassign_dropped_readings(rows, dropped_set, codecs=DEFAULT_CODECS,
                               target_pool=None, prefer_many_recipients=True):
    """Zero out all candidate readings on dropped_set and move exact error counts onto recipients.

    Preserves pooled and per-encode accepted, within5, mid(6-10) and over10
    counts identically while silencing dropped_set completely.
    """
    dropped_set = set(dropped_set)
    for codec in codecs:
        crows = [r for r in rows if r['codec'] == codec]
        displaced = []
        for r in crows:
            if r['participant'] in dropped_set and r['v07'] is not None:
                displaced.append(r['v07'] - r['label'])
                r['v07'] = None
        if not displaced:
            continue
        allowed = (set(target_pool) if target_pool is not None
                   else {r['participant'] for r in crows} - dropped_set)
        free = [r for r in crows if r['participant'] in allowed and r['usable'] and r['v07'] is None]
        if prefer_many_recipients:
            by_p = {}
            for r in free:
                by_p.setdefault(r['participant'], []).append(r)
            ordered = []
            max_len = max((len(v) for v in by_p.values()), default=0)
            for idx in range(max_len):
                for p in sorted(by_p):
                    if idx < len(by_p[p]):
                        ordered.append(by_p[p][idx])
            free = ordered
        if len(free) < len(displaced):
            raise ValueError(f'not enough usable abstention slots on {codec} to preserve pooled counts')
        for slot, err in zip(free, displaced):
            slot['v07'] = slot['label'] + err


def build_synthetic_scenarios():
    """Return the nine deterministic synthetic matched-row scenarios."""
    scenarios = {}

    # 1. Core counterexample: 8 of 28 participants lose ALL readings at unchanged pooled counts.
    s1 = _make_base_rows()
    dropped8 = list(FIT_PARTICIPANTS[4:12])  # ranks 7..14: 2 per fold, no baseline over10 errors
    _reassign_dropped_readings(s1['windows'], dropped8, codecs=DEFAULT_CODECS)
    scenarios['unchanged_pooled_8_of_28_lost'] = s1

    # 2. Promoted variant: 8 of 28 lose ALL readings while the remaining 20 correct all 6 over10
    #    errors and gain +2 within5 readings -> passes locked v07.py AND ratchet pooled gates.
    s2 = _make_base_rows()
    _reassign_dropped_readings(s2['windows'], dropped8, codecs=DEFAULT_CODECS)
    for r in s2['windows']:
        if r['v07'] is not None and abs(r['v07'] - r['label']) > 10:
            r['v07'] = r['label']
    extra_avi = [r for r in s2['windows']
                 if r['codec'] == 'avi' and r['usable'] and r['v07'] is None
                 and r['participant'] not in set(dropped8)]
    for r in extra_avi[:2]:
        r['v07'] = r['label']
    scenarios['promoted_pooled_8_of_28_lost'] = s2

    # 3. 1-for-1 swap churn: baseline covers 20 of 28 (leaving 8 uncovered), then 8 covered lose
    #    all readings while the 8 uncovered absorb the exact same reading distribution.
    cov20 = list(FIT_PARTICIPANTS[:20])
    uncov8 = list(FIT_PARTICIPANTS[20:])
    s3 = _make_base_rows(covered_participants=cov20)
    for codec, spec in V04_FIT_COUNTS.items():
        crows = [r for r in s3['windows'] if r['codec'] == codec]
        for r in crows:
            r['usable'] = True
        abstained_cov = [r for r in crows if r['v04'] is None and r['participant'] in set(cov20)]
        abstained_uncov = [r for r in crows if r['v04'] is None and r['participant'] in set(uncov8)]
        pool = abstained_cov + list(reversed(abstained_uncov))
        for r in pool[:spec['structural']]:
            r['usable'] = False
    drop_swap = cov20[:8]
    for codec in DEFAULT_CODECS:
        crows = [r for r in s3['windows'] if r['codec'] == codec]
        for src, dst in zip(drop_swap, uncov8):
            src_rows = [r for r in crows if r['participant'] == src and r['v07'] is not None]
            dst_free = [r for r in crows if r['participant'] == dst and r['usable'] and r['v07'] is None]
            for sr, dr in zip(src_rows, dst_free):
                dr['v07'] = dr['label'] + (sr['v07'] - sr['label'])
                sr['v07'] = None
    scenarios['swap_churn_8_of_28'] = s3

    # 4. Per-encode loss on CRF 28 only: all 28 stay covered on avi (overall 28 -> 28),
    #    while 8 of 28 lose ALL CRF 28 readings at unchanged CRF 28 pooled counts (53/49/3).
    s4 = _make_base_rows()
    _reassign_dropped_readings(s4['windows'], dropped8, codecs=('28',))
    scenarios['per_encode_loss_crf28'] = s4

    # 5. Subgroup collapse: 4 declared subgroups of 7 participants each, with 6 baseline-covered
    #    per subgroup (24 baseline-covered total, 1 uncovered per subgroup). 3 of 6 (50.0%) in
    #    stratum_a lose ALL readings while 2 uncovered participants in stratum_b/stratum_c gain.
    strata = {p: f'stratum_{"abcd"[i // 7]}' for i, p in enumerate(FIT_PARTICIPANTS)}
    cov24 = [p for i, p in enumerate(FIT_PARTICIPANTS) if i % 7 != 6]
    uncov_by_s = [p for i, p in enumerate(FIT_PARTICIPANTS) if i % 7 == 6]
    s5 = _make_base_rows(subgroup_map=strata, covered_participants=cov24)
    drop_sub = list(FIT_PARTICIPANTS[:3])
    recipients_s5 = [p for p in FIT_PARTICIPANTS if strata[p] != 'stratum_a' and p != uncov_by_s[3]]
    for codec in DEFAULT_CODECS:
        crows = [r for r in s5['windows'] if r['codec'] == codec]
        displaced = []
        for r in crows:
            if r['participant'] in set(drop_sub) and r['v07'] is not None:
                displaced.append(r['v07'] - r['label'])
                r['v07'] = None
        if not displaced:
            continue
        priority_free = [r for r in crows if r['participant'] in (uncov_by_s[1], uncov_by_s[2])
                         and r['usable'] and r['v07'] is None]
        other_free = [r for r in crows if r['participant'] in set(recipients_s5) - {uncov_by_s[1], uncov_by_s[2]}
                      and r['usable'] and r['v07'] is None]
        seeded = []
        for up in (uncov_by_s[1], uncov_by_s[2]):
            slot = next((r for r in priority_free if r['participant'] == up), None)
            if slot is not None:
                seeded.append(slot)
        used_ids = {id(x) for x in seeded}
        rest = [r for r in other_free + priority_free if id(r) not in used_ids]
        by_p = {}
        for r in rest:
            by_p.setdefault(r['participant'], []).append(r)
        ordered = list(seeded)
        max_len = max((len(v) for v in by_p.values()), default=0)
        for idx in range(max_len):
            for p in sorted(by_p):
                if idx < len(by_p[p]):
                    ordered.append(by_p[p][idx])
        for slot, err in zip(ordered, displaced):
            slot['v07'] = slot['label'] + err
    scenarios['subgroup_collapse'] = s5

    # 6. Sparse baseline jitter: baseline covers 4 of 28 on avi/28 and 2 on CRF 43.
    sparse_counts = {
        'avi': dict(total=224, accepted=4, within5=3, over10=0, structural=53),
        '28': dict(total=224, accepted=4, within5=3, over10=0, structural=53),
        '43': dict(total=224, accepted=2, within5=1, over10=0, structural=48),
    }
    s6 = _make_base_rows(counts=sparse_counts, covered_participants=FIT_PARTICIPANTS[:4])
    p_drop = FIT_PARTICIPANTS[3]
    for r in s6['windows']:
        if r['participant'] == p_drop and r['v07'] is not None:
            r['v07'] = None
    c43_mid = next(r for r in s6['windows']
                   if r['codec'] == '43' and r['v07'] is not None and abs(r['v07'] - r['label']) > 5)
    c43_mid['v07'] = None
    for codec in ('avi', '28'):
        for p_new in FIT_PARTICIPANTS[4:6]:
            slot = next(r for r in s6['windows']
                        if r['codec'] == codec and r['participant'] == p_new and r['usable'] and r['v07'] is None)
            slot['v07'] = slot['label']
    scenarios['sparse_baseline_jitter'] = s6

    # 7. Beneficial over10-only withholding: 2 participants whose ONLY baseline reading was over10.
    s7 = _make_base_rows(covered_participants=FIT_PARTICIPANTS[:26])
    over10_rows = [r for r in s7['windows'] if r['v04'] is not None and abs(r['v04'] - r['label']) > 10][:2]
    for idx, r in enumerate(over10_rows):
        err = r['v04'] - r['label']
        r['v04'] = None
        r['v07'] = None
        target_p = FIT_PARTICIPANTS[26 + idx]
        target_row = next(x for x in s7['windows']
                          if x['codec'] == r['codec'] and x['participant'] == target_p and x['usable']
                          and x['v04'] is None)
        target_row['v04'] = target_row['label'] + err
        target_row['v07'] = None
    scenarios['beneficial_over10_withholding'] = s7

    # 8. Benign gains: all 28 baseline-covered participants remain covered and over10 errors fixed.
    s8 = _make_base_rows()
    for r in s8['windows']:
        if r['v07'] is not None and abs(r['v07'] - r['label']) > 10:
            r['v07'] = r['label']
    for codec in DEFAULT_CODECS:
        free = [r for r in s8['windows'] if r['codec'] == codec and r['usable'] and r['v07'] is None]
        for r in free[:6]:
            r['v07'] = r['label']
    scenarios['benign_gains'] = s8

    # 9. Small-subgroup disclosure stress case: uneven subgroups (sizes 4, 8, 8, 8).
    uneven = {}
    for i, p in enumerate(FIT_PARTICIPANTS):
        if i < 4:
            uneven[p] = 'small_n4'
        elif i < 12:
            uneven[p] = 'group_b'
        elif i < 20:
            uneven[p] = 'group_c'
        else:
            uneven[p] = 'group_d'
    s9 = _make_base_rows(subgroup_map=uneven)
    drop_disc = list(FIT_PARTICIPANTS[4:6]) + list(FIT_PARTICIPANTS[12:20])
    for r in s9['windows']:
        if r['participant'] in set(drop_disc):
            r['v07'] = None
    scenarios['small_subgroup_disclosure'] = s9

    return scenarios


def run_synthetic_suite():
    """Run all synthetic scenarios and return strictly status-only public JSON."""
    scenarios = build_synthetic_scenarios()
    statuses = {}
    for name, data in scenarios.items():
        _, public = audit_matched_rows(data)
        statuses[name] = public['review_status']
    return dict(
        schema=SCHEMA,
        scope='synthetic-status-only',
        automatic_approval=False,
        guard_active=False,
        prospective_only=True,
        holdout_eligible=False,
        replay_opened=False,
        scenarios=statuses,
    )


# ---------------------------------------------------------------- CLI

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='mode', required=True)
    sub.add_parser('synthetic', help='run synthetic scenarios and print status-only JSON')
    r = sub.add_parser('rows', help='audit a local matched-rows JSON file (status-only stdout)')
    r.add_argument('rows', type=Path)
    r.add_argument(
        '--private-report',
        type=Path,
        required=True,
        help='explicit non-existing destination file under a .private/ directory (created 0600 exclusively)',
    )
    args = parser.parse_args(argv)
    try:
        if args.mode == 'synthetic':
            result = run_synthetic_suite()
            print(json.dumps(result, indent=2, allow_nan=False))
            return 0
        os.umask(0o077)
        # Validate destination before reading or scoring so invalid/existing paths fail cleanly
        # with zero side effects and preserve existing files.
        _validate_private_destination(args.private_report)
        raw = json.loads(args.rows.read_text())
        private, public = audit_matched_rows(raw)
        write_private_report(private, args.private_report)
        print(json.dumps(public, indent=2, allow_nan=False))
        return 0 if public['review_status'] == 'no_review_flag' else 1
    except Refusal as error:
        print(json.dumps(dict(
            schema=SCHEMA,
            review_status='refused',
            automatic_approval=False,
            guard_active=False,
            prospective_only=True,
            holdout_eligible=False,
            replay_opened=False,
            reason=str(error),
        ), indent=2))
        return 2
    except (OSError, ValueError) as error:
        print(json.dumps(dict(
            schema=SCHEMA,
            review_status='refused',
            automatic_approval=False,
            guard_active=False,
            prospective_only=True,
            holdout_eligible=False,
            replay_opened=False,
            reason=f'input could not be read: {type(error).__name__}',
        ), indent=2))
        return 2


if __name__ == '__main__':
    sys.exit(main())
