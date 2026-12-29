"""Independent challenge of the prospective participant coverage audit.

Standard library only (Python 3.9+). coverage_audit.py is imported unchanged
as the thing under test. Every panel is invented, with person ids from 101 so
none can be mistaken for a dataset rank. Of the project's results it reads
only tracked public counts. No recording, private row, weight, ledger or
network is used, and nothing is written.

Modes
  tables   min/max audit of the public tables: which hidden cells can a reader
           work out exactly from the published report alone
  panels   hand-built panels and the smallest loss each gate reacts to
  grid     the locked simulation, 1,000 seeded panels per cell
  public   the published counts the simulated panels are matched to
  all      everything, the content of coverage-challenge.json

The plan, rival gates and criteria were committed at ec45e21 before any run.
See the last section of README.md.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import random
import sys

import coverage_audit as ca

ENCODES = ('avi', '28', '43')
GATED = ('avi', '28')
WINDOWS = 8
PEOPLE = tuple(range(101, 129))
OFFSET = {'a': 0, 'm': 7, 'x': 20}      # accurate, 6-10 BPM off, over 10 BPM off
SPREADS = (0, 1, 1.5, 2)
CHURN = (0.05, 0.10, 0.20, 0.35)
PANELS = 1000
PULSE = Path(ca.__file__).resolve().parent.parent/'pulse'

# ---------------------------------------------------------------- min/max audit of the public tables

COUNTS = ('baseline_covered', 'candidate_covered', 'retained', 'lost_all', 'harmful_lost_all',
          'lost_all_over10_only', 'gained_from_zero', 'never_covered', 'baseline_within5_covered',
          'candidate_within5_covered', 'lost_all_within5', 'gained_within5_from_zero')
MOVES = tuple(f'{m}/{s}' for m in ('accepted_movement', 'within5_movement')
              for s in ('better', 'worse', 'tied'))
CELLS = COUNTS + MOVES
# True for any set of people, straight from the definitions of the fields. kept5 and never5 are the
# two unpublished groups that complete the within-5 split.
SUMS = (
    ('people', ('retained', 'lost_all', 'gained_from_zero', 'never_covered')),
    ('baseline_covered', ('retained', 'lost_all')),
    ('candidate_covered', ('retained', 'gained_from_zero')),
    ('lost_all', ('harmful_lost_all', 'lost_all_over10_only')),
    ('people', ('kept5', 'lost_all_within5', 'gained_within5_from_zero', 'never5')),
    ('baseline_within5_covered', ('kept5', 'lost_all_within5')),
    ('candidate_within5_covered', ('kept5', 'gained_within5_from_zero')),
    ('people', MOVES[:3]),
    ('people', MOVES[3:]),
)
AT_MOST = (
    ('baseline_within5_covered', 'baseline_covered'), ('candidate_within5_covered', 'candidate_covered'),
    ('lost_all', 'accepted_movement/worse'), ('gained_from_zero', 'accepted_movement/better'),
    ('never_covered', 'accepted_movement/tied'), ('lost_all_within5', 'within5_movement/worse'),
    ('gained_within5_from_zero', 'within5_movement/better'), ('never5', 'within5_movement/tied'),
    ('lost_all_over10_only', 'never5'),
)
ROUTES = ('rows', 'attempts', 'effective', 'subgroups', 'encodes', 'flags')


def hidden_by_rule(value, people, k=5):
    """The small-cell rule of coverage_audit.py, restated: small, near-unanimous or a small group."""
    return people < k or 0 < value < k or (value > 0 and people-value < k)


def read(cell, name):
    if '/' in name:
        move, side = name.split('/')
        return cell[move][side]
    return cell['total_participants' if name == 'people' else name]


def scopes(summary):
    yield 'overall', summary['overall']
    for part in ('by_codec', 'subgroups'):
        for name, cell in summary[part].items():
            yield f'{part}/{name}', cell


@lru_cache(maxsize=None)
def _square_sums(readings, most, people):
    """Bit q of entry n is set when n people can share the readings with squared counts summing to q."""
    rows = [1] + [0]*readings
    out = [rows[readings]]
    for _ in range(people):
        rows = [0] + [_union(rows[total-c] << c*c for c in range(1, min(most, total)+1))
                      for total in range(1, readings+1)]
        out.append(rows[readings])
    return out


def _union(masks):
    out = 0
    for mask in masks:
        out |= mask
    return out


def covered_from_effective(readings, most, people, effective):
    """How many people can hold the readings, given the published effective number of participants."""
    if not readings:
        return {0}
    near = readings*readings/effective
    squares = [q for q in range(max(1, int(near)-1), int(near)+3)
               if abs(readings*readings/q-effective) < 1e-4]
    sums = _square_sums(readings, most, people)
    return {n for n in range(people+1) if any(sums[n] >> q & 1 for q in squares)}


def tighten(bounds, limits):
    """Shrink integer intervals under sum(a*x) <= limit until nothing changes."""
    changed = True
    while changed:
        changed = False
        for terms, limit in limits:
            slack = limit-sum(a*bounds[v][0 if a > 0 else 1] for a, v in terms)
            if slack < 0:
                raise ValueError('published values contradict each other')
            for a, v in terms:
                low, high = bounds[v]
                if a > 0 and low+slack//a < high:
                    bounds[v][1], changed = low+slack//a, True
                elif a < 0 and high-slack//-a > low:
                    bounds[v][0], changed = high-slack//-a, True
    return bounds


def min_max(public, routes=ROUTES):
    """Smallest and largest value of every cell consistent with the public report.

    Uses only the report and the field definitions. Interval propagation can miss a cell that a full
    integer program would pin down, so the exact recoveries it finds are a lower bound.
    """
    summary, flags = public['summary'], public['flags']
    cells = dict(scopes(summary))
    everyone = cells['overall']['total_participants']
    names = CELLS+('people', 'kept5', 'never5')
    bounds = {(s, f): [0, everyone] for s in cells for f in names}
    limits = []

    def at_most(terms, limit=0):
        limits.append((terms, limit))

    def equal(left, right):
        terms = [(1, left)]+[(-1, v) for v in right]
        at_most(terms)
        at_most([(-a, v) for a, v in terms])

    def within(var, low, high):
        bounds[var] = [max(bounds[var][0], low), min(bounds[var][1], high)]
        if bounds[var][0] > bounds[var][1]:
            raise ValueError('published values contradict each other')

    for s, cell in cells.items():
        for f in CELLS+('people',):
            value = read(cell, f)
            if value is not None:
                bounds[s, f] = [value, value]
        if 'rows' in routes:
            for left, right in SUMS:
                equal((s, left), [(s, f) for f in right])
            for small, large in AT_MOST:
                at_most([(1, (s, small)), (-1, (s, large))])
        counts = cell['attempt_counts']
        if 'attempts' not in routes or counts['baseline']['total'] is None:
            continue
        whole = cells[s if s.startswith('by_codec') else 'overall']
        most = whole['attempt_counts']['baseline']['total']//whole['total_participants']
        people = counts['baseline']['total']//most
        within((s, 'people'), people, people)
        within((s, 'lost_all_over10_only'), 0, counts['baseline']['over10'])
        for side in ('baseline', 'candidate'):
            for field, state in ((f'{side}_covered', 'accepted'), (f'{side}_within5_covered', 'within5')):
                n = counts[side][state]
                within((s, field), -(-n//most), min(n, people))
            effective = cell['effective_participants'][side]
            if 'effective' in routes and effective is not None:
                fits = covered_from_effective(counts[side]['accepted'], most, people, effective)
                within((s, f'{side}_covered'), min(fits), max(fits))
                tail = max(1, people//4)
                empty = cell['bottom_quartile_mean_accepted'][side] == 0
                within((s, f'{side}_covered'), 0 if empty else people-tail+1,
                       people-tail if empty else people)
    groups = [s for s in cells if s.startswith('subgroups/')]
    if 'subgroups' in routes and groups:
        for f in names:
            equal(('overall', f), [(g, f) for g in groups])
    if 'encodes' in routes:
        encodes = [s for s in cells if s.startswith('by_codec/')]
        for f in ('baseline_covered', 'candidate_covered', 'baseline_within5_covered',
                  'candidate_within5_covered', 'retained', 'lost_all', 'gained_from_zero'):
            if f not in ('lost_all', 'gained_from_zero'):
                for s in encodes:
                    at_most([(1, (s, f)), (-1, ('overall', f))])
            if f != 'retained':
                at_most([(1, ('overall', f))]+[(-1, (s, f)) for s in encodes])
    if 'flags' in routes:
        dropped = set(flags['zero_total_dropout']['trigger_codes'])
        net = set(flags['net_people_half']['trigger_codes'])
        for s in cells:
            if s.startswith('subgroups/'):
                continue
            prefix = 'overall' if s == 'overall' else 'codec_'+s.split('/')[1]
            lost, before, after = (s, 'lost_all'), (s, 'baseline_covered'), (s, 'candidate_covered')
            within(lost, *((1, everyone) if f'{prefix}_any_dropout' in dropped else (0, 0)))
            if f'{prefix}_net_half_drop' in net:
                at_most([(2, after), (-1, before)])
            elif f'{prefix}_net_drop' in net:
                at_most([(1, after), (-1, before)], -1)
                at_most([(1, before), (-2, after)], -1)
            else:
                at_most([(1, before), (-1, after)])
            collapse = {f'{prefix}_sparse_collapse', f'{prefix}_diagnostic_collapse'}
            if collapse & set(flags['prospective_coverage_guard']['trigger_codes']):
                within((s, 'baseline_within5_covered'), 2, everyone)
                within((s, 'candidate_within5_covered'), 0, 0)
    return tighten(bounds, limits)


def disclosed(private, public, routes=ROUTES):
    """Cells the small-cell rule hides that the public report still gives back exactly."""
    bounds = min_max(public, routes)
    truth, shown = dict(scopes(private['raw_summary'])), dict(scopes(public['summary']))
    found, hidden = [], 0
    for s in shown:
        for f in CELLS+(('people',) if s.startswith('subgroups/') else ()):
            value, people = read(truth[s], f), truth[s]['total_participants']
            sensitive = people < 5 if f == 'people' else hidden_by_rule(value, people)
            if not sensitive or read(shown[s], f) is not None:
                continue
            hidden += 1
            if bounds[s, f][0] == bounds[s, f][1]:
                found.append((s, f, bounds[s, f][0]))
    return found, hidden


def reduced(public, people_counts):
    """The report without its extras: effective participants, quartile means and subgroup attempts.

    Without people_counts the subgroup table and every count of people go too, which leaves pooled
    attempts and flags.
    """
    out = json.loads(json.dumps(public))
    if not people_counts:
        out['summary']['subgroups'] = {}
    for s, cell in scopes(out['summary']):
        for name in ('effective_participants', 'bottom_quartile_mean_accepted'):
            cell[name] = dict(baseline=None, candidate=None)
        if s.startswith('subgroups/'):
            for side in cell['attempt_counts'].values():
                side.update(dict.fromkeys(side))
        if not people_counts:
            cell.update(dict.fromkeys(COUNTS), net_covered_delta=None)
            for name in ('accepted_movement', 'within5_movement'):
                cell[name] = dict.fromkeys(cell[name])
    return out


# ---------------------------------------------------------------- hand-built panels

def rows_from(people, windows=WINDOWS):
    """Matched rows from readable states, one character per window.

    people maps a person to (group, {encode: (baseline, candidate)}). States are a for accurate, m for
    6-10 BPM off, x for over 10 BPM off and . for an abstention.
    """
    encodes = [c for c in ENCODES if any(c in cells for _, cells in people.values())]
    rows = []
    for person, (group, cells) in people.items():
        for codec in encodes:
            sides = [s.ljust(windows, '.') for s in cells.get(codec, ('', ''))]
            for w in range(windows):
                label = 72+w
                base, cand = (None if s[w] == '.' else label+OFFSET[s[w]] for s in sides)
                rows.append(dict(participant=person, window=w, codec=codec, label=label, usable=True,
                                 baseline=base, candidate=cand, subgroup=group))
    return rows


def crowd(*blocks):
    """A panel from (count, group, {encode: (baseline, candidate)}) blocks, folds when group is None."""
    people = {}
    for count, group, cells in blocks:
        for _ in range(count):
            person = PEOPLE[0]+len(people)
            people[person] = (group or f'fold{person % 4}', cells)
    return rows_from(people)


def same(states):
    return {c: (states, states) for c in GATED}


def change(before, after):
    return {c: (before, after) for c in GATED}


def table_panels():
    """New panels for the public tables, all with 28 people unless named otherwise."""
    keep, silent, lose, gain = same('aaa'), same(''), change('aaa', ''), change('', 'aa')
    return {
        'four folds of 7, 3 people lost': crowd((3, None, lose), (22, None, keep), (3, None, silent)),
        'tiny group of 3': crowd((2, 'tiny', keep), (1, 'tiny', lose), (12, 'b', keep), (13, 'c', keep)),
        'tiny groups of 1 and 4': crowd((1, 'one', lose), (4, 'four', keep), (11, 'c', keep), (12, 'd', keep)),
        'group of 6 loses everyone': crowd((6, 'a', lose), (10, 'b', keep), (12, 'c', keep)),
        'swap of 5 people': crowd((5, 'a', lose), (9, 'a', keep), (5, 'b', gain), (9, 'b', keep)),
        'one person holds CRF 43': crowd((1, None, dict(keep, **{'43': ('aa', '')})), (27, None, keep)),
        'loss on CRF 28 only': crowd((4, 'a', {'avi': ('aaa', 'aaa'), '28': ('aa', '')}), (10, 'a', keep),
                                     (14, 'b', keep)),
        '10 people in two halves': crowd((2, 'a', lose), (3, 'a', keep), (5, 'b', keep)),
    }


def gate_panels():
    """Panels whose right answer does not depend on a threshold, or where two panels should agree."""
    steady = (22, None, change('aaa', 'aaaa'))
    others = (24, None, change('aaaa', 'aaaaa'))
    return {
        '4 people covered, 3 lose everything': crowd(
            (3, None, change('aaa', '')), (1, None, same('aaa')), (24, None, same(''))),
        '5 people covered, 1 loses everything': crowd(
            (1, None, change('aaa', '')), (4, None, same('aaa')), (23, None, same(''))),
        'safer: 6 people lose only errors (xxm to none)': crowd((6, None, change('xxm', '')), steady),
        'less safe: the same 6 keep one error over 10': crowd((6, None, change('xxm', 'x')), steady),
        '4 people lose all accurate readings, silent': crowd((4, None, change('aaaa', '')), others),
        '4 people lose all accurate readings, wrong instead': crowd((4, None, change('aaaa', 'xxxx')), others),
        'tiny group of 3 loses all accurate readings, silent': crowd((3, 'tiny', change('aaaa', '')),
                                                                     (25, 'rest', change('aaaa', 'aaaaa'))),
        'tiny group of 3 loses all accurate readings, wrong instead': crowd(
            (3, 'tiny', change('aaaa', 'xxxx')), (25, 'rest', change('aaaa', 'aaaaa'))),
        '8 people drop from 6 accurate readings to 1': crowd(
            (8, None, change('aaaaaa', 'a')), (20, None, change('aaa', 'aaaaa'))),
    }


# ---------------------------------------------------------------- gates

def rule_a(rows):
    """prospective_coverage_guard exactly as audit_matched_rows evaluates it."""
    return guard(rows)['status']


def guard(rows):
    admitted, codecs = ca.admit_matched_rows(rows)
    groups = {}
    for r in admitted:
        groups.setdefault(r['subgroup'], []).append(r)
    summary = dict(
        overall=ca.summarize_scope(admitted)[0],
        by_codec={c: ca.summarize_scope([r for r in admitted if r['codec'] == c])[0] for c in codecs},
        subgroups={g: ca.summarize_scope(rs)[0] for g, rs in groups.items() if g is not None})
    return ca.evaluate_flags(summary, codecs=codecs)['prospective_coverage_guard']


def losses(rows):
    """For the whole panel and each gated encode: accurate baseline readings of every person who had
    one, and how many of those people have no accurate candidate reading."""
    counts = {scope: {} for scope in ('all',)+GATED}
    for r in rows:
        good = [r[side] is not None and abs(r[side]-r['label']) <= 5 for side in ('baseline', 'candidate')]
        if any(good):
            for scope in ('all', r['codec']):
                if scope in counts:
                    pair = counts[scope].setdefault(r['participant'], [0, 0])
                    pair[0] += good[0]
                    pair[1] += good[1]
    out = []
    for people in counts.values():
        had = [pair for pair in people.values() if pair[0]]
        out.append((tuple(sorted(b for b, _ in had)), sum(c == 0 for _, c in had)))
    return out


def judge(found, limit):
    """fail beats not evaluable beats pass. limit gives the failing number of people, or None."""
    marks = set()
    for had, lost in found:
        bound = limit(had)
        marks.add('not_evaluable' if bound is None else 'fail' if lost >= bound else 'pass')
    return next(m for m in ('fail', 'not_evaluable', 'pass') if m in marks)


def limit_b(had):
    return max(3, math.ceil(len(had)/5)) if len(had) >= 10 else None


@lru_cache(maxsize=None)
def limit_c(had, withheld=0.20, level=0.05/3):
    """Smallest number of total losses that is improbable when readings are withheld independently."""
    chance = [1.0]
    for n in had:
        p = withheld**n
        chance = [a*(1-p)+b*p for a, b in zip(chance+[0.0], [0.0]+chance)]
    tail, bound = 0.0, len(chance)
    while bound and tail+chance[bound-1] <= level:
        bound -= 1
        tail += chance[bound]
    return bound if 2*bound <= len(had) else None


def rule_b(rows):
    return judge(losses(rows), limit_b)


def rule_c(rows):
    return judge(losses(rows), limit_c)


RULES = {'A': rule_a, 'B': rule_b, 'C': rule_c}
SEVERITY = {'pass': 0, 'not_evaluable': 0, 'review': 1, 'fail': 2}


def loss_table(rule, sizes=range(1, 29), states='aaa'):
    """For each number of covered people: largest loss that passes and smallest that fails."""
    out = {}
    for size in sizes:
        marks = [rule(crowd((lost, None, change(states, '')), (size-lost, None, same(states)),
                            (28-size, None, same('')))) for lost in range(size+1)]
        out[size] = (max((i for i, m in enumerate(marks) if m == 'pass'), default=None),
                     next((i for i, m in enumerate(marks) if m == 'fail'), None))
    return out


def passes_half_lost(table):
    """Criterion 5: a pass although at least two people and at least half lost everything."""
    return any(passed is not None and passed >= 2 and 2*passed >= int(size)
               for size, (passed, _) in table.items())


def wrong_way(rows, seed, accurate_flips=40):
    """Per gate, how many single-reading improvements were tried and how many raised its severity.

    Withholds every candidate error over 10 BPM, one at a time, then makes a sample of the other
    readings accurate. Every gate sees the same changes.
    """
    errors = [r for r in rows if r['candidate'] is not None and abs(r['candidate']-r['label']) > 10]
    poor = [r for r in rows if r['usable'] and (r['candidate'] is None or abs(r['candidate']-r['label']) > 5)]
    poor = random.Random(seed).sample(poor, min(accurate_flips, len(poor)))
    start = {name: SEVERITY[rule(rows)] for name, rule in RULES.items()}
    tally = {name: Counter() for name in RULES}
    for kind, flips in (('error_withheld', errors), ('made_accurate', poor)):
        for r in flips:
            old, r['candidate'] = r['candidate'], None if kind == 'error_withheld' else r['label']
            for name, rule in RULES.items():
                tally[name][f'{kind}_tried'] += 1
                tally[name][f'{kind}_raised'] += SEVERITY[rule(rows)] > start[name]
            r['candidate'] = old
    return tally


# ---------------------------------------------------------------- simulated panels

# accepted, accurate, over 10 and structural failures of 224 attempts, the tracked v0.4 FIT counts
TRACKED = {c: (v['accepted'], v['within5'], v['over10'], v['structural']) for c, v in ca.V04_FIT_COUNTS.items()}
ERRONEOUS = {'avi': (101, 86, 10, 53), '28': (53, 40, 12, 53), '43': (4, 1, 2, 48)}


class Shortage(Exception):
    """Not enough usable windows to move readings to. The panel is drawn again."""


def _ranked(rng, windows, weight):
    """Order of repeated draws without replacement, chance proportional to exp(weight)."""
    return sorted(windows, key=lambda k: math.log(-math.log(rng.random()))-weight(k))


def baseline_panel(rng, spread, counts, errors_on_low=False):
    score = {p: rng.gauss(0, 1)*spread for p in PEOPLE}
    base, usable = {}, {}
    for codec, (accepted, within5, over10, structural) in counts.items():
        order = _ranked(rng, [(p, w) for p in PEOPLE for w in range(WINDOWS)], lambda k: score[k[0]])
        kept, rest = order[:accepted], order[accepted:]
        kept = _ranked(rng, kept, (lambda k: -score[k[0]]) if errors_on_low else (lambda k: 0))
        states = 'x'*over10+'m'*(accepted-within5-over10)+'a'*within5
        base[codec] = dict(zip(kept, states))
        broken = set(rng.sample(rest, structural))
        usable[codec] = [k for k in rest if k not in broken]
    return score, base, usable


def place(rng, cand, free, states, score):
    """Give states to free windows, more often to people with a high score."""
    if len(states) > len(free):
        raise Shortage
    states = list(states)
    rng.shuffle(states)
    for key, state in zip(_ranked(rng, free, lambda k: score[k[0]]), states):
        cand[key] = state


def simulate(seed, scenario, spread, churn=0.1, dropped=0, clustering=0.3):
    """One seeded panel as matched rows. Scenarios are described in the locked plan."""
    rng = random.Random(seed)
    while True:
        try:
            return _simulate(rng, scenario, spread, churn, dropped, clustering)
        except Shortage:
            continue


def _simulate(rng, scenario, spread, churn, dropped, clustering):
    safer = scenario == 'safer'
    score, base, usable = baseline_panel(rng, spread, ERRONEOUS if safer else TRACKED, safer)
    gone, rate = set(), None
    if scenario == 'dropout':
        gone = set(rng.sample(sorted({p for cells in base.values() for p, _ in cells}), dropped))
    if scenario == 'clustered':
        a = (1-clustering)/clustering
        rate = {p: rng.betavariate(churn*a, (1-churn)*a) for p in PEOPLE}
    rows = []
    for codec, before in base.items():
        cand = dict(before)
        free = [k for k in usable[codec] if k[0] not in gone]
        moved = [cand.pop(k) for k in list(cand) if k[0] in gone]
        if safer:
            errors = sorted(k for k, s in cand.items() if s == 'x')
            errors = rng.sample(errors, round(0.9*len(errors)))
            for k in errors:
                del cand[k]
            moved += 'a'*len(errors)
        pool = sorted(k for k, s in cand.items() if not (safer and s == 'x'))
        if rate:
            withheld = [k for k in pool if rng.random() < rate[k[0]]]
        else:
            withheld = rng.sample(pool, round(churn*len(pool)))
        moved += [cand.pop(k) for k in withheld]
        place(rng, cand, free, moved, score)
        rows += encode_rows(codec, before, cand, set(before) | set(usable[codec]))
    return rows


def encode_rows(codec, base, cand, usable):
    rows = []
    for p in PEOPLE:
        for w in range(WINDOWS):
            label = 72+w
            b, c = (None if (p, w) not in side else label+OFFSET[side[p, w]] for side in (base, cand))
            rows.append(dict(participant=p, window=w, codec=codec, label=label, usable=(p, w) in usable,
                             baseline=b, candidate=c, subgroup=f'fold{p % 4}'))
    return rows


def silent_and_wrong(seed, spread, people=2):
    """Two candidates that differ on a few people who lose every accurate CRF 28 reading.

    One stays silent on them. The other gives each one reading over 10 BPM off. Both correct all six
    baseline errors over 10 BPM and move the lost readings to other people, so no pooled count gets worse.
    """
    rng = random.Random(seed)
    while True:
        score, base, usable = baseline_panel(rng, spread, TRACKED)
        wrong = {p for (p, _), s in base['28'].items() if s == 'x'}
        open_to = {p for p, _ in usable['28']}
        able = sorted({p for (p, _), s in base['28'].items() if s == 'a'} & open_to-wrong)
        if len(able) >= people:
            break
    gone = set(rng.sample(able, people))
    panels = [], []
    for codec, before in base.items():
        cand = {k: 'a' if s == 'x' else s for k, s in before.items()}
        spare = {}
        if codec == '28':
            moved = [cand.pop(k) for k in list(cand) if k[0] in gone]
            place(rng, cand, [k for k in usable[codec] if k[0] not in gone], moved, score)
            spare = {next(k for k in usable[codec] if k[0] == p): 'x' for p in gone}
        for rows, extra in zip(panels, ({}, spare)):
            rows += encode_rows(codec, before, {**cand, **extra}, set(before) | set(usable[codec]))
    return panels


# ---------------------------------------------------------------- published counts

def accepted_updates():
    """Per encode, readings the older release accepted and how many of them the newer one withheld.

    Covers v0.1 to v0.3 and v0.3 to single-window v0.4 on every group with published matched counts.
    """
    expanded, v04, fit = (json.loads((PULSE/name).read_text()) for name in (
        'expanded-results.json', 'v04-results.json', 'pair-development.json'))
    out = {}
    for codec in ENCODES:
        pairs = [(expanded[g][codec]['prior']['accepted'], expanded[g][codec]['matched'])
                 for g in ('fresh', 'replay')]
        pairs += [(v04['first'][g][codec]['prior']['accepted'], v04['first'][g][codec]['matched'])
                  for g in ('independent', 'replay41', 'replay23')]
        cell = fit['development'][codec]
        pairs.append((cell['expanded']['accepted'], cell['vs']['expanded']['matched']))
        out[codec] = dict(accepted=sum(a for a, _ in pairs), withheld=sum(a-m for a, m in pairs))
    return out


def people_with_output():
    """Published (people, accepted readings, people with output) of earlier releases, 8 windows each."""
    first, expanded = (json.loads((PULSE/name).read_text()) for name in ('results.json', 'expanded-results.json'))
    cells = [(10, first['new'][c]) for c in ENCODES]
    cells += [(8, expanded['fresh'][c][side]) for side in ('prior', 'candidate') for c in ENCODES]
    cells += [(10, expanded['replay'][c]['candidate']) for c in ENCODES]
    return [(n, c['accepted'], c['people_with_output']) for n, c in cells if c['accepted']]


def spread_fit(spread, draws=1000):
    """Expected people with output over the published cells, and the log-likelihood of the real ones."""
    rng, expected, fit = random.Random(f'spread-fit/{spread}'), 0, 0
    for people, accepted, seen in people_with_output():
        counts = Counter()
        for _ in range(draws):
            score = [rng.gauss(0, 1)*spread for _ in range(people)]
            order = _ranked(rng, [p for p in range(people) for _ in range(WINDOWS)], score.__getitem__)
            counts[len(set(order[:accepted]))] += 1
        expected += sum(n*k for n, k in counts.items())/draws
        fit += math.log((counts[seen]+0.5)/(draws+1))
    return dict(expected_people=round(expected, 1), log_likelihood=round(fit, 1))


def people_behind_update(clustering, spread=1.5, panels=1000):
    """How many people the FIT readings withheld from v0.3 to v0.4 would belong to: 5%, median, 95%.

    The published number of readings is drawn per gated encode, with odds that vary by person when
    clustering is above zero. The real number is private.
    """
    fit = json.loads((PULSE/'pair-development.json').read_text())['development']
    counts, withheld = {}, {}
    for codec in GATED:
        old = fit[codec]['expanded']
        counts[codec] = (old['accepted'], old['within5'], old['over10'], TRACKED[codec][3])
        withheld[codec] = old['accepted']-fit[codec]['vs']['expanded']['matched']
    mean = sum(withheld.values())/sum(c[0] for c in counts.values())
    seen = []
    for i in range(panels):
        rng = random.Random(f'update/{clustering}/{i}')
        base, odds = baseline_panel(rng, spread, counts)[1], dict.fromkeys(PEOPLE, 0)
        if clustering:
            a = (1-clustering)/clustering
            for p in PEOPLE:
                rate = min(max(rng.betavariate(mean*a, (1-mean)*a), 1e-12), 1-1e-12)
                odds[p] = math.log(rate/(1-rate))
        seen.append(len({p for codec, n in withheld.items()
                         for p, _ in _ranked(rng, list(base[codec]), lambda k: odds[k[0]])[:n]}))
    seen.sort()
    return dict(withheld=sum(withheld.values()), people=[seen[panels//20], seen[panels//2], seen[-panels//20]])


def public_report(workers=6):
    clusterings = (0, 0.3, 0.5, 0.7)
    with ProcessPoolExecutor(workers) as pool:
        fits = dict(zip(SPREADS, pool.map(spread_fit, SPREADS)))
        behind = dict(zip(clusterings, pool.map(people_behind_update, clusterings)))
    return dict(accepted_updates=accepted_updates(), cells=len(people_with_output()),
                people_with_output=sum(seen for _, _, seen in people_with_output()), spread_fit=fits,
                people_behind_fit_update_by_clustering=behind)


# ---------------------------------------------------------------- the locked grid

def grid_cells():
    for spread in SPREADS:
        for churn in CHURN:
            yield dict(scenario='harmless', spread=spread, churn=churn)
            yield dict(scenario='clustered', spread=spread, churn=churn)
        for dropped in (4, 8):
            yield dict(scenario='dropout', spread=spread, dropped=dropped)
        yield dict(scenario='safer', spread=spread)


def added_cells():
    """Stronger person-level clustering, added after the locked grid had been seen."""
    for spread in SPREADS:
        for clustering in (0.5, 0.7):
            yield dict(scenario='clustered', spread=spread, churn=0.20, clustering=clustering)


def run_cell(cell, start=0, stop=PANELS):
    """Status counts per gate, and the guard's failing trigger codes, over seeds start to stop-1."""
    tally = {name: Counter() for name in RULES}
    codes = Counter()
    for i in range(start, stop):
        rows = simulate(f'coverage-challenge/{json.dumps(cell, sort_keys=True)}/{i}', **cell)
        flag = guard(rows)
        tally['A'][flag['status']] += 1
        if flag['status'] == 'fail':
            codes.update(c for c in flag['trigger_codes'] if c.endswith('_fail'))
        found = losses(rows)
        tally['B'][judge(found, limit_b)] += 1
        tally['C'][judge(found, limit_c)] += 1
    return dict(tally, codes=codes)


def run_grid(cells, panels=PANELS, workers=6, step=100):
    cells = list(cells)
    jobs = [(c, i, min(i+step, panels)) for c in cells for i in range(0, panels, step)]
    totals = [{name: Counter() for name in (*RULES, 'codes')} for _ in cells]
    with ProcessPoolExecutor(workers) as pool:
        for (cell, _, _), part in zip(jobs, pool.map(run_cell, *zip(*jobs))):
            for name, counter in part.items():
                totals[cells.index(cell)][name].update(counter)
    return [dict(cell, panels=panels, **{k: dict(sorted(v.items())) for k, v in total.items()})
            for cell, total in zip(cells, totals)]


def criteria(cells, panels):
    """The five locked criteria per gate. Rates are the worst over the four spreads."""
    def worst(rule, pick, wanted):
        rates = [c[rule].get('fail', 0)/c['panels'] for c in cells if pick(c)]
        return min(rates) if wanted else max(rates)
    out = {}
    for rule in RULES:
        harmless = worst(rule, lambda c: c['scenario'] == 'harmless' and c['churn'] <= 0.2, False)
        dropout = worst(rule, lambda c: c.get('dropped') == 8, True)
        safer = worst(rule, lambda c: c['scenario'] == 'safer', False)
        raised = sum(panels['improvements'][rule][k] for k in ('error_withheld_raised', 'made_accurate_raised'))
        half = any(passes_half_lost(t) for t in panels['largest_pass_and_smallest_fail'][rule].values())
        out[rule] = dict(harmless_worst=harmless, dropout8_worst=dropout, safer_worst=safer,
                         dropout4_worst=worst(rule, lambda c: c.get('dropped') == 4, True),
                         improvements_raising_severity=raised, passes_with_half_lost=half,
                         met=[harmless <= 0.05, dropout >= 0.90, safer <= 0.05, not raised, not half])
    return out


# ---------------------------------------------------------------- command line

def tables_report():
    """Hidden cells, and how many of them each version of the public report gives back exactly."""
    own = {n: d['windows'] for n, d in ca.build_synthetic_scenarios().items()}
    out = {}
    for source, panels in (('a922a0b', own), ('new', table_panels())):
        rows_out = out[source] = {}
        for name, rows in panels.items():
            private, public = ca.audit_matched_rows(rows)
            pooled, no_flags = reduced(public, False), tuple(r for r in ROUTES if r != 'flags')
            found, hidden = disclosed(private, public)
            rows_out[name] = dict(
                hidden=hidden, recovered=len(found),
                **{f'recovered_up_to_{route}': len(disclosed(private, public, ROUTES[:i+1])[0])
                   for i, route in enumerate(ROUTES[:-1])},
                recovered_without_extras=len(disclosed(private, reduced(public, True))[0]),
                recovered_from_pooled_counts_and_codes=len(disclosed(private, pooled)[0]),
                recovered_from_pooled_counts=len(disclosed(private, pooled, no_flags)[0]),
                self_audit_leaks=public['suppression_comparison']['complementary_k5'][
                    'disclosure_audit']['total_leaks'])
        rows_out['total'] = {k: sum(r[k] for r in rows_out.values()) for k in rows_out[name]}
    return out


def typical_limits(spread, panels=200):
    """Smallest, median and largest failing number of rule C over v0.4-like baselines."""
    found = {scope: [] for scope in ('all',)+GATED}
    for i in range(panels):
        _, base, _ = baseline_panel(random.Random(f'limits/{spread}/{i}'), spread, TRACKED)
        rows = [r for codec, cells in base.items() for r in encode_rows(codec, cells, {}, cells)]
        for scope, (had, _) in zip(found, losses(rows)):
            found[scope].append(limit_c(had))
    return {scope: [min(v), sorted(v)[len(v)//2], max(v)] if None not in v else None
            for scope, v in found.items()}


def panels_report(workers=6):
    hand = gate_panels()
    flipped = list(hand.values())+[
        simulate(f'wrong-way/{scenario}/{spread}/{i}', scenario, spread, dropped=4)
        for scenario in ('harmless', 'dropout', 'safer') for spread in SPREADS for i in range(5)]
    improvements = {name: Counter() for name in RULES}
    with ProcessPoolExecutor(workers) as pool:
        for tally in pool.map(wrong_way, flipped, [f'wrong-way/{i}' for i in range(len(flipped))]):
            for name in RULES:
                improvements[name].update(tally[name])
        tables = {(name, s): pool.submit(loss_table, RULES[name], states=s)
                  for name in RULES for s in ('a', 'aaa')}
        tables = {key: job.result() for key, job in tables.items()}
        limits = dict(zip(SPREADS, pool.map(typical_limits, SPREADS)))
    instead = {}
    for spread in (0, 1.5):
        pairs = Counter()
        for i in range(60):
            silent, wrong = silent_and_wrong(f'silent-or-wrong/{i}', spread)
            pairs[f'silent {rule_a(silent)}, wrong {rule_a(wrong)}'] += 1
        instead[f'spread {spread}'] = dict(sorted(pairs.items()))
    return dict(
        hand_built={name: {rule: RULES[rule](rows) for rule in RULES} for name, rows in hand.items()},
        guard_when_two_people_get_wrong_readings_instead_of_silence=instead,
        largest_pass_and_smallest_fail={
            name: {s: tables[name, s] for s in ('a', 'aaa')} for name in RULES},
        rule_c_limit_min_median_max=limits,
        improvements={name: dict(sorted(c.items())) for name, c in improvements.items()})


def record(workers=6):
    subject = open(ca.__file__, 'rb').read()
    panels, cells = panels_report(workers), run_grid(grid_cells(), workers=workers)
    return dict(schema='coverage-challenge/1', plan_commit='ec45e21',
                subject=dict(file='coverage_audit.py', commit='a922a0b',
                             sha256=hashlib.sha256(subject).hexdigest()),
                criteria=criteria(cells, panels), public=public_report(workers), tables=tables_report(),
                panels=panels, grid=cells,
                added_after_plan=run_grid(added_cells(), workers=workers))


def lines(obj, depth=3):
    """JSON with one entry per line down to the given depth."""
    if depth == 0 or not isinstance(obj, (dict, list)):
        return json.dumps(obj)
    if isinstance(obj, dict):
        return '{\n'+',\n'.join(f'{json.dumps(str(k))}: {lines(v, depth-1)}' for k, v in obj.items())+'\n}'
    return '[\n'+',\n'.join(lines(v, 0) for v in obj)+'\n]'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('mode', choices=('tables', 'panels', 'grid', 'public', 'all'))
    parser.add_argument('--workers', type=int, default=6)
    args = parser.parse_args(argv)
    result = {'tables': tables_report, 'panels': lambda: panels_report(args.workers),
              'grid': lambda: run_grid(grid_cells(), workers=args.workers),
              'public': lambda: public_report(args.workers), 'all': lambda: record(args.workers)}[args.mode]()
    print(lines(result))
    return 0


if __name__ == '__main__':
    sys.exit(main())
