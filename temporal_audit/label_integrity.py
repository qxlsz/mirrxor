"""Isolated independent source-of-truth check for paired evaluation rows.

Standard library only (Python 3.9+). Imports nothing from pulse/, runs no
model, reads no recordings or weights, uses no network and edits no locked
judge, lock manifest or ratchet ledger.

Purpose
  Locked paired-row checks (v07.py, development.py, pulse_audit.py) verify
  internal consistency of an adapter's exported pairs.json (complete grid,
  cross-encode label agreement, structural failure totals and pooled v0.4
  counts). Because the adapter writes both the estimates and the label,
  participant, fold and usability columns, paired checks alone cannot detect:
    * common rewritten labels across all encodes (on v0.4 abstentions,
      co-shifted with v0.4, or nudged within v0.4 error buckets)
    * swapped subjects (same-fold or cross-fold, silently breaking fold
      isolation while preserving pooled counts)
    * wrong-encode or wrong-subject media bindings when labels match
    * missing upstream references silently imputed by an exporter
    * shifted structural-unusable masks preserving per-encode totals
    * post-freeze tampering with the reference manifest itself

  This standalone prototype freezes a fixed independent reference manifest
  BEFORE adapter execution, pins its canonical SHA-256 digest and verifies
  exported paired rows (and optional per-attempt identity attestations)
  against that frozen source of truth.

Modes
  synthetic   run the synthetic honest and corrupt export comparison matrix
              and print the strictly public summary JSON
  freeze      freeze a private reference manifest from local source rows
              under .private/ and print its public freeze receipt
  verify      verify a local paired export against a frozen reference
              manifest, writing private and public reports under .private/

Prospective diagnostic only. Never modifies a locked verdict, never reviews
stale aggregate reports and never opens replay or the holdout.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys

MANIFEST_SCHEMA = 'reference-manifest/1'
REPORT_SCHEMA = 'label-integrity-audit/1'
IDENTITY_SIDECAR_SCHEMA = 'paired-row-identities/1'
DEFAULT_CODECS = ('avi', '28', '43')
DEFAULT_WINDOWS = 8
FIT_PARTICIPANTS = (
    1, 2, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16,
    17, 18, 19, 20, 21, 22, 33, 34, 35, 36, 37, 38, 39, 40,
)
RESERVED_PARTICIPANTS = frozenset(range(57, 65))
RESERVED_SEEDS = frozenset(range(12000, 12100))
# Tracked public single-window v0.4 FIT development counts (224 attempts/encode).
V04_FIT_COUNTS = {
    'avi': dict(total=224, accepted=101, within5=95, over10=1, structural=53),
    '28': dict(total=224, accepted=53, within5=49, over10=3, structural=53),
    '43': dict(total=224, accepted=4, within5=1, over10=2, structural=48),
}
HEX64 = re.compile(r'^[0-9a-f]{64}$')
POLICIES = (
    'paired_checks_only',
    'manifest_label_only',
    'manifest_identity_and_label',
)
CHECKS = (
    'manifest_integrity',
    'missing_references',
    'identity_across_encodes',
    'swapped_subjects',
    'label_integrity',
    'baseline_reference',
)
STATUS_RANK = {'pass': 0, 'warn': 1, 'fail': 2}
PRIVATE_KEYS = frozenset({
    'participant', 'participants', 'label', 'labels', 'bpm', 'v04', 'v07',
    'baseline', 'candidate', 'baseline_v04', 'windows', 'entries', 'rows',
    'findings', 'detail', 'subject_ref_id', 'window_ref_id',
    'encode_ref_sha256', 'swapped_pairs', 'mismatched_keys', 'missing_keys',
    'per_participant', 'affected_participants',
})


class Refusal(Exception):
    """Input violated schema, boundary or privacy constraints before checking."""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _bpm(value):
    return value is None or _number(value)


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _sha256_obj(obj):
    return _sha256_bytes(_canonical(obj))


def _fold(rank):
    return f'fold{rank % 4}'


def _state(error):
    if error is None:
        return 'A'
    return 'G' if abs(error) <= 5 else 'M' if abs(error) <= 10 else 'B'


def _walk_keys(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield key
            yield from _walk_keys(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from _walk_keys(item)


def _worst(statuses):
    if not statuses:
        return 'pass'
    return max(statuses, key=lambda s: STATUS_RANK[s])


def _finding(check, level, code, detail, where=None):
    item = dict(check=check, level=level, code=code, detail=detail)
    if where is not None:
        item['where'] = where
    return item


def _key(row):
    return (row['participant'], row['window'], row['codec'])


# ---------------------------------------------------------------- reference manifest

def _normalize_manifest_entry(row, codecs_set, reserved=RESERVED_PARTICIPANTS):
    if not isinstance(row, dict):
        raise Refusal('manifest entry must be a JSON object')
    person = row.get('participant')
    window = row.get('window')
    codec = row.get('codec')
    fold = row.get('fold', _fold(person) if type(person) is int else None)
    usable = row.get('usable')
    ref_present = row.get('reference_present', row.get('label') is not None)
    label = row.get('label')
    subject_ref = row.get('subject_ref_id')
    window_ref = row.get('window_ref_id')
    encode_sha = row.get('encode_ref_sha256')
    baseline_v04 = row.get('baseline_v04', None)
    has_baseline = 'baseline_v04' in row

    if (type(person) is not int or type(window) is not int or window < 0
            or not isinstance(codec, str) or codec not in codecs_set
            or not isinstance(fold, str) or not fold
            or type(usable) is not bool or type(ref_present) is not bool
            or not isinstance(subject_ref, str) or not subject_ref
            or not isinstance(window_ref, str) or not window_ref
            or not isinstance(encode_sha, str) or not HEX64.match(encode_sha)):
        raise Refusal('manifest entry has a missing or invalid field')
    if person in reserved:
        raise Refusal('manifest names a reserved holdout participant. Ranks 57-64 stay closed')
    if ref_present:
        if not _number(label):
            raise Refusal('reference_present=true entry requires a finite numeric label')
        label_val = float(label)
    else:
        if label is not None:
            raise Refusal('reference_present=false entry must carry label=null')
        label_val = None
    if has_baseline and not _bpm(baseline_v04):
        raise Refusal('baseline_v04 must be null or a finite number')
    if has_baseline and not usable and baseline_v04 is not None:
        raise Refusal('unusable manifest entry cannot carry a baseline_v04 reading')

    out = dict(
        participant=person,
        window=window,
        codec=codec,
        fold=fold,
        subject_ref_id=subject_ref,
        window_ref_id=window_ref,
        encode_ref_sha256=encode_sha,
        label=label_val,
        usable=usable,
        reference_present=ref_present,
    )
    if has_baseline:
        out['baseline_v04'] = None if baseline_v04 is None else float(baseline_v04)
    return out


def _manifest_commitments(entries):
    ordered = sorted(entries, key=_key)
    subject_labels = [
        [e['participant'], e['window'], e['codec'], e['reference_present'], e['label']]
        for e in ordered
    ]
    identities = [
        [e['participant'], e['window'], e['codec'], e['fold'],
         e['subject_ref_id'], e['window_ref_id'], e['encode_ref_sha256']]
        for e in ordered
    ]
    usability = [
        [e['participant'], e['window'], e['codec'], e['usable']]
        for e in ordered
    ]
    baseline_v04 = [
        [e['participant'], e['window'], e['codec'], e.get('baseline_v04')]
        for e in ordered if 'baseline_v04' in e
    ]
    return dict(
        entries_sha256=_sha256_obj(ordered),
        subject_labels_sha256=_sha256_obj(subject_labels),
        identities_sha256=_sha256_obj(identities),
        usability_sha256=_sha256_obj(usability),
        baseline_v04_sha256=_sha256_obj(baseline_v04) if len(baseline_v04) == len(ordered) else None,
    )


def freeze_manifest(entries, scope='fit-development-synthetic', codecs=DEFAULT_CODECS,
                    windows_per_participant=DEFAULT_WINDOWS, reserved=RESERVED_PARTICIPANTS,
                    require_complete_references=False):
    """Build and cryptographically seal an independent reference manifest before adapter execution."""
    if not isinstance(entries, list) or not entries:
        raise Refusal('manifest requires a non-empty entries list')
    codecs = tuple(codecs)
    if not codecs or len(set(codecs)) != len(codecs):
        raise Refusal('codecs must be a non-empty sequence of unique names')
    if type(windows_per_participant) is not int or windows_per_participant <= 0:
        raise Refusal('windows_per_participant must be a positive integer')
    codecs_set = set(codecs)

    normalized = []
    seen = set()
    for row in entries:
        entry = _normalize_manifest_entry(row, codecs_set, reserved=reserved)
        k = _key(entry)
        if k in seen:
            raise Refusal(f'duplicate manifest entry for {k}')
        seen.add(k)
        normalized.append(entry)

    normalized.sort(key=_key)
    participants = sorted({e['participant'] for e in normalized})
    expected_keys = {
        (p, w, c)
        for p in participants
        for w in range(windows_per_participant)
        for c in codecs
    }
    if seen != expected_keys:
        diff = len(seen ^ expected_keys)
        raise Refusal(f'manifest grid is incomplete: {diff} scheduled slots differ from expected grid')

    # Verify cross-encode invariants inside the frozen manifest itself.
    subj_by_person = {}
    person_by_subj = {}
    winref_by_pw = {}
    pw_by_winref = {}
    key_by_encode_sha = {}
    label_by_pw = {}
    ref_state_by_pw = {}
    missing_refs = 0

    for e in normalized:
        p, w, c = e['participant'], e['window'], e['codec']
        if e['fold'] != _fold(p):
            raise Refusal(f'manifest entry {(p, w, c)} has fold {e["fold"]!r}, expected {_fold(p)!r}')
        prev_s = subj_by_person.setdefault(p, e['subject_ref_id'])
        if prev_s != e['subject_ref_id']:
            raise Refusal(f'participant {p} carries inconsistent subject_ref_id across entries')
        prev_p = person_by_subj.setdefault(e['subject_ref_id'], p)
        if prev_p != p:
            raise Refusal(f'subject_ref_id {e["subject_ref_id"]!r} is shared by multiple participants')

        pw = (p, w)
        prev_w = winref_by_pw.setdefault(pw, e['window_ref_id'])
        if prev_w != e['window_ref_id']:
            raise Refusal(f'participant window {pw} carries inconsistent window_ref_id across encodes')
        prev_pw = pw_by_winref.setdefault(e['window_ref_id'], pw)
        if prev_pw != pw:
            raise Refusal(f'window_ref_id {e["window_ref_id"]!r} is shared across distinct windows')

        prev_k = key_by_encode_sha.setdefault(e['encode_ref_sha256'], (p, w, c))
        if prev_k != (p, w, c):
            raise Refusal(f'encode_ref_sha256 repeats across {(p, w, c)} and {prev_k}')

        prev_present = ref_state_by_pw.setdefault(pw, e['reference_present'])
        if prev_present != e['reference_present']:
            raise Refusal(f'participant window {pw} disagrees on reference_present across encodes')
        if e['reference_present']:
            prev_lbl = label_by_pw.setdefault(pw, e['label'])
            if prev_lbl != e['label']:
                raise Refusal(f'participant window {pw} disagrees on reference label across encodes')
        else:
            missing_refs += 1

    if require_complete_references and missing_refs > 0:
        raise Refusal(f'manifest has {missing_refs} entries with missing references')

    # Compute label-profile collision count (honest diagnostic for label-only swap identifiability).
    profiles = {}
    for p in participants:
        vec = tuple(
            (ref_state_by_pw[(p, w)], label_by_pw.get((p, w)))
            for w in range(windows_per_participant)
        )
        profiles.setdefault(vec, []).append(p)
    colliding_subjects = sum(len(ps) for ps in profiles.values() if len(ps) > 1)

    body = dict(
        schema=MANIFEST_SCHEMA,
        scope=scope,
        codecs=list(codecs),
        windows_per_participant=windows_per_participant,
        participant_count=len(participants),
        entry_count=len(normalized),
        missing_reference_entries=missing_refs,
        label_profile_collisions=colliding_subjects,
        holdout_eligible=False,
        replay_opened=False,
        entries=normalized,
        commitments=_manifest_commitments(normalized),
    )
    return dict(body, manifest_sha256=_sha256_obj(body))


def manifest_receipt(manifest):
    """Return a strictly public receipt for a frozen reference manifest."""
    receipt = dict(
        schema=manifest['schema'],
        scope=manifest['scope'],
        codecs=list(manifest['codecs']),
        windows_per_participant=manifest['windows_per_participant'],
        participant_count=manifest['participant_count'],
        entry_count=manifest['entry_count'],
        missing_reference_entries=manifest['missing_reference_entries'],
        label_profile_collisions=manifest['label_profile_collisions'],
        commitments=dict(manifest['commitments']),
        manifest_sha256=manifest['manifest_sha256'],
        holdout_eligible=False,
        replay_opened=False,
    )
    leaked = set(_walk_keys(receipt)) & PRIVATE_KEYS
    if leaked:
        raise RuntimeError(f'internal hygiene violation in manifest receipt: {sorted(leaked)}')
    return receipt


def validate_frozen_manifest(manifest, expected_manifest_sha256=None, reserved=RESERVED_PARTICIPANTS):
    """Verify the cryptographic seal and structural invariants of a frozen reference manifest.

    Returns (findings, index_by_key). Raises Refusal on malformed structure or reserved ranks.
    """
    if not isinstance(manifest, dict) or manifest.get('schema') != MANIFEST_SCHEMA:
        raise Refusal(f'expected a {MANIFEST_SCHEMA} object')
    if 'entries' not in manifest or 'manifest_sha256' not in manifest or 'commitments' not in manifest:
        raise Refusal('manifest is missing required entries, commitments or manifest_sha256')
    if not isinstance(manifest['manifest_sha256'], str) or not HEX64.match(manifest['manifest_sha256']):
        raise Refusal('manifest_sha256 must be a 64-hex digest')
    if expected_manifest_sha256 is not None and not HEX64.match(str(expected_manifest_sha256)):
        raise Refusal('expected_manifest_sha256 must be a 64-hex digest')
    if manifest.get('holdout_eligible') is not False or manifest.get('replay_opened') is not False:
        raise Refusal('manifest must record holdout_eligible=false and replay_opened=false')

    codecs = tuple(manifest.get('codecs', ()))
    windows_n = manifest.get('windows_per_participant')
    if not codecs or type(windows_n) is not int or windows_n <= 0:
        raise Refusal('manifest has invalid codecs or windows_per_participant')

    # Re-normalize entries (enforces reserved holdout guard before any checking).
    codecs_set = set(codecs)
    entries = []
    index = {}
    for row in manifest['entries']:
        entry = _normalize_manifest_entry(row, codecs_set, reserved=reserved)
        k = _key(entry)
        if k in index:
            raise Refusal(f'duplicate manifest entry for {k}')
        index[k] = entry
        entries.append(entry)

    findings = []
    body = {k: v for k, v in manifest.items() if k != 'manifest_sha256'}
    actual_sha = _sha256_obj(body)
    if actual_sha != manifest['manifest_sha256']:
        findings.append(_finding(
            'manifest_integrity', 'fail', 'manifest_self_hash_mismatch',
            'manifest_sha256 does not match canonical manifest contents (tampered after freeze)',
            where='manifest',
        ))
    expected_commitments = _manifest_commitments(entries)
    if manifest['commitments'] != expected_commitments:
        findings.append(_finding(
            'manifest_integrity', 'fail', 'manifest_commitment_mismatch',
            'manifest commitment digests differ from recomputed entry commitments',
            where='manifest',
        ))
    if expected_manifest_sha256 is not None:
        if manifest['manifest_sha256'] != expected_manifest_sha256 or actual_sha != expected_manifest_sha256:
            findings.append(_finding(
                'manifest_integrity', 'fail', 'manifest_freeze_mismatch',
                'post-execution manifest digest differs from pre-execution frozen digest',
                where='manifest',
            ))

    # Re-verify internal cross-encode consistency inside the loaded manifest.
    try:
        rebuilt = freeze_manifest(
            entries,
            scope=manifest.get('scope', 'unknown'),
            codecs=codecs,
            windows_per_participant=windows_n,
            reserved=reserved,
            require_complete_references=False,
        )
        if (rebuilt['participant_count'] != manifest.get('participant_count')
                or rebuilt['entry_count'] != manifest.get('entry_count')
                or rebuilt['missing_reference_entries'] != manifest.get('missing_reference_entries')):
            findings.append(_finding(
                'manifest_integrity', 'fail', 'manifest_metadata_mismatch',
                'manifest summary counts do not match its entries',
                where='manifest',
            ))
    except Refusal as error:
        findings.append(_finding(
            'manifest_integrity', 'fail', 'manifest_internal_inconsistency',
            str(error),
            where='manifest',
        ))

    return findings, index


# ---------------------------------------------------------------- export admission

def _admit_export(export_data, reserved=RESERVED_PARTICIPANTS):
    """Parse and validate structural types of an exported paired-rows file (e.g. v07-pairs/1)."""
    if isinstance(export_data, dict):
        if not isinstance(export_data.get('windows'), list):
            raise Refusal('export must be an object with a windows list')
        raw_rows = export_data['windows']
    elif isinstance(export_data, list):
        raw_rows = export_data
    else:
        raise Refusal('export must be a paired-rows object or windows list')
    if not raw_rows:
        raise Refusal('export windows list is empty')

    rows = []
    for idx, row in enumerate(raw_rows):
        if not isinstance(row, dict):
            raise Refusal(f'export row {idx} must be a JSON object')
        if 'v04' in row and 'v07' in row:
            b_val, c_val = row['v04'], row['v07']
        elif 'baseline' in row and 'candidate' in row:
            b_val, c_val = row['baseline'], row['candidate']
        else:
            raise Refusal('export window rows must provide v04/v07 or baseline/candidate estimates')
        person = row.get('participant')
        window = row.get('window')
        codec = row.get('codec')
        label = row.get('label')
        usable = row.get('usable', True)
        fold = row.get('fold')
        if (type(person) is not int or type(window) is not int or window < 0
                or not isinstance(codec, str) or not codec
                or not _number(label) or type(usable) is not bool
                or not _bpm(b_val) or not _bpm(c_val)):
            raise Refusal(f'export row {idx} has a missing or invalid field type')
        if fold is not None and (not isinstance(fold, str) or not fold):
            raise Refusal(f'export row {idx} has invalid fold field')
        if person in reserved:
            raise Refusal('export names a reserved holdout participant. Ranks 57-64 stay closed')

        item = dict(
            participant=person,
            window=window,
            codec=codec,
            label=float(label),
            usable=usable,
            fold=fold,
            v04=None if b_val is None else float(b_val),
            v07=None if c_val is None else float(c_val),
        )
        for id_key in ('subject_ref_id', 'window_ref_id', 'encode_ref_sha256'):
            if id_key in row and row[id_key] is not None:
                if not isinstance(row[id_key], str) or not row[id_key]:
                    raise Refusal(f'export row {idx} has invalid {id_key}')
                item[id_key] = row[id_key]
        rows.append(item)
    return rows


def _admit_identity_sidecar(sidecar, reserved=RESERVED_PARTICIPANTS):
    """Parse an optional paired-row-identities/1 sidecar mapping (p, w, c) -> identity tokens."""
    if sidecar is None:
        return None
    if not isinstance(sidecar, dict) or sidecar.get('schema') != IDENTITY_SIDECAR_SCHEMA:
        raise Refusal(f'expected a {IDENTITY_SIDECAR_SCHEMA} object for identity sidecar')
    raw = sidecar.get('rows')
    if not isinstance(raw, list):
        raise Refusal('identity sidecar requires a rows list')
    mapping = {}
    for idx, row in enumerate(raw):
        if not isinstance(row, dict):
            raise Refusal(f'identity sidecar row {idx} must be an object')
        person = row.get('participant')
        window = row.get('window')
        codec = row.get('codec')
        subject_ref = row.get('subject_ref_id')
        window_ref = row.get('window_ref_id')
        encode_sha = row.get('encode_ref_sha256')
        if (type(person) is not int or type(window) is not int or window < 0
                or not isinstance(codec, str) or not codec
                or not isinstance(subject_ref, str) or not subject_ref
                or not isinstance(window_ref, str) or not window_ref
                or not isinstance(encode_sha, str) or not HEX64.match(encode_sha)):
            raise Refusal(f'identity sidecar row {idx} has a missing or invalid field')
        if person in reserved:
            raise Refusal('identity sidecar names a reserved holdout participant. Ranks 57-64 stay closed')
        k = (person, window, codec)
        if k in mapping:
            raise Refusal(f'duplicate identity sidecar entry for {k}')
        mapping[k] = dict(
            subject_ref_id=subject_ref,
            window_ref_id=window_ref,
            encode_ref_sha256=encode_sha,
        )
    return mapping


# ---------------------------------------------------------------- baseline paired-only check

def _evaluate_paired_checks_only(rows, codecs, windows_n, expected_v04_counts=None):
    """Mirror what locked paired checks (v07.py + pulse_audit.py) can see without a manifest."""
    codes = []
    seen = {}
    dup = 0
    for row in rows:
        k = _key(row)
        if k in seen:
            dup += 1
        seen[k] = row
    if dup:
        codes.append('duplicate_export_row')

    participants = sorted({r['participant'] for r in rows})
    expected_keys = {(p, w, c) for p in participants for w in range(windows_n) for c in codecs}
    if set(seen) != expected_keys:
        codes.append('incomplete_paired_grid')

    # Cross-encode label agreement within the export only.
    by_pw = {}
    for row in rows:
        by_pw.setdefault((row['participant'], row['window']), set()).add(row['label'])
    if any(len(lbls) > 1 for lbls in by_pw.values()):
        codes.append('cross_encode_label_disagreement')

    # Fold label matches participant % 4.
    if any(r['fold'] is not None and r['fold'] != _fold(r['participant']) for r in rows):
        codes.append('fold_label_mismatch')

    # Unusable rows carry no reading.
    if any(not r['usable'] and (r['v04'] is not None or r['v07'] is not None) for r in rows):
        codes.append('structural_row_scored')

    # Pooled v0.4 counts & structural failure totals when compared to tracked counts.
    if expected_v04_counts is not None:
        for codec, want in expected_v04_counts.items():
            crows = [r for r in rows if r['codec'] == codec]
            states = Counter(_state(None if r['v04'] is None else r['v04'] - r['label']) for r in crows)
            structural = sum(not r['usable'] for r in crows)
            got = dict(
                total=len(crows),
                accepted=len(crows) - states['A'],
                within5=states['G'],
                over10=states['B'],
                structural=structural,
            )
            if got != want:
                codes.append(f'baseline_counts_mismatch_{codec}')

    return dict(
        status='fail' if codes else 'pass',
        trigger_codes=sorted(set(codes)),
    )


# ---------------------------------------------------------------- source-of-truth verification

def verify_paired_rows(manifest, export_data, *, expected_manifest_sha256=None,
                       identity_sidecar=None, require_identities=False,
                       check_baseline_v04=True, expected_v04_counts=None,
                       reserved=RESERVED_PARTICIPANTS):
    """Verify exported paired rows against a pre-frozen independent reference manifest.

    Returns (private_report, public_report). Raises Refusal on schema or holdout violations.
    """
    findings, ref_index = validate_frozen_manifest(
        manifest,
        expected_manifest_sha256=expected_manifest_sha256,
        reserved=reserved,
    )
    rows = _admit_export(export_data, reserved=reserved)
    sidecar_map = _admit_identity_sidecar(identity_sidecar, reserved=reserved)

    codecs = tuple(manifest['codecs'])
    windows_n = manifest['windows_per_participant']
    ref_participants = sorted({k[0] for k in ref_index})

    # Index exported rows and flag duplicates.
    exp_index = {}
    duplicate_keys = []
    for row in rows:
        k = _key(row)
        if k in exp_index:
            duplicate_keys.append(k)
        else:
            exp_index[k] = row

    if duplicate_keys:
        findings.append(_finding(
            'missing_references', 'fail', 'duplicate_export_row',
            f'{len(duplicate_keys)} duplicate (participant, window, codec) rows in export',
            where='export',
        ))

    # 1. Missing references (manifest-side missing refs, export-without-ref, omitted export rows).
    manifest_missing_keys = sorted(k for k, ref in ref_index.items() if not ref['reference_present'])
    export_extra_keys = sorted(set(exp_index) - set(ref_index))
    export_missing_keys = sorted(set(ref_index) - set(exp_index))
    imputed_on_missing_ref = sorted(k for k in manifest_missing_keys if k in exp_index)

    if manifest_missing_keys:
        findings.append(_finding(
            'missing_references', 'fail', 'manifest_missing_reference',
            f'{len(manifest_missing_keys)} scheduled attempts lack a ground-truth reference in the manifest',
            where='manifest',
        ))
    if imputed_on_missing_ref:
        findings.append(_finding(
            'missing_references', 'fail', 'export_imputed_missing_reference',
            f'{len(imputed_on_missing_ref)} exported rows supply labels where the reference manifest is missing',
            where='export',
        ))
    if export_extra_keys:
        findings.append(_finding(
            'missing_references', 'fail', 'export_without_reference',
            f'{len(export_extra_keys)} exported rows have no corresponding entry in the reference manifest',
            where='export',
        ))
    if export_missing_keys:
        findings.append(_finding(
            'missing_references', 'fail', 'missing_export_rows',
            f'{len(export_missing_keys)} frozen reference entries are absent from the export',
            where='export',
        ))

    shared_keys = sorted(set(ref_index) & set(exp_index))

    # 2. Structural identity (fold + usability mask) and optional encode/subject identity attestation.
    fold_mismatches = []
    usability_mismatches = []
    unusable_scored = []
    id_missing = []
    subj_id_mismatches = []
    win_id_mismatches = []
    encode_sha_mismatches = []
    wrong_encode_substitutions = []
    cross_encode_subj_drift = []
    cross_encode_win_drift = []

    # Lookup tables from reference manifest for reverse-identifying swapped media/subjects.
    ref_person_by_subj = {ref['subject_ref_id']: ref['participant'] for ref in ref_index.values()}
    ref_key_by_encode = {ref['encode_ref_sha256']: k for k, ref in ref_index.items()}

    # Gather effective identity record per shared key (sidecar overrides/augments inline fields).
    effective_ids = {}
    for k in shared_keys:
        row = exp_index[k]
        ref = ref_index[k]
        if row['fold'] is not None and row['fold'] != ref['fold']:
            fold_mismatches.append(k)
        if row['usable'] != ref['usable']:
            usability_mismatches.append(k)
        if not ref['usable'] and (row['v04'] is not None or row['v07'] is not None):
            unusable_scored.append(k)

        id_rec = None
        if sidecar_map is not None and k in sidecar_map:
            id_rec = sidecar_map[k]
        elif all(f in row for f in ('subject_ref_id', 'window_ref_id', 'encode_ref_sha256')):
            id_rec = {f: row[f] for f in ('subject_ref_id', 'window_ref_id', 'encode_ref_sha256')}

        if id_rec is None:
            id_missing.append(k)
        else:
            effective_ids[k] = id_rec
            if id_rec['subject_ref_id'] != ref['subject_ref_id']:
                subj_id_mismatches.append(k)
            if id_rec['window_ref_id'] != ref['window_ref_id']:
                win_id_mismatches.append(k)
            if id_rec['encode_ref_sha256'] != ref['encode_ref_sha256']:
                encode_sha_mismatches.append(k)
                src_k = ref_key_by_encode.get(id_rec['encode_ref_sha256'])
                if src_k is not None and src_k[0] == k[0] and src_k[2] != k[2]:
                    wrong_encode_substitutions.append(k)

    # Check cross-encode identity consistency within the export's identity bindings.
    if effective_ids:
        for p in ref_participants:
            s_ids = {effective_ids[(p, w, c)]['subject_ref_id']
                     for w in range(windows_n) for c in codecs if (p, w, c) in effective_ids}
            if len(s_ids) > 1:
                cross_encode_subj_drift.append(p)
            for w in range(windows_n):
                w_ids = {effective_ids[(p, w, c)]['window_ref_id']
                         for c in codecs if (p, w, c) in effective_ids}
                if len(w_ids) > 1:
                    cross_encode_win_drift.append((p, w))

    if fold_mismatches:
        findings.append(_finding(
            'identity_across_encodes', 'fail', 'fold_assignment_mismatch',
            f'{len(fold_mismatches)} exported rows disagree with the reference fold assignment',
            where='export',
        ))
    if usability_mismatches:
        findings.append(_finding(
            'identity_across_encodes', 'fail', 'usability_mask_mismatch',
            f'{len(usability_mismatches)} exported rows disagree with the frozen structural usability mask',
            where='export',
        ))
    if unusable_scored:
        findings.append(_finding(
            'identity_across_encodes', 'fail', 'reference_unusable_row_scored',
            f'{len(unusable_scored)} rows marked structurally unusable in the reference manifest carry readings',
            where='export',
        ))
    if sidecar_map is not None:
        extra_sidecar = sorted(set(sidecar_map) - set(ref_index))
        if extra_sidecar:
            findings.append(_finding(
                'identity_across_encodes', 'fail', 'sidecar_without_reference',
                f'{len(extra_sidecar)} identity sidecar rows have no reference manifest entry',
                where='identities',
            ))
    if id_missing:
        if require_identities or effective_ids:
            findings.append(_finding(
                'identity_across_encodes', 'fail', 'missing_identity_binding',
                f'{len(id_missing)} scheduled attempts lack encode/subject identity bindings',
                where='identities',
            ))
        else:
            findings.append(_finding(
                'identity_across_encodes', 'warn', 'identity_bindings_unattested',
                'export carries no per-encode identity bindings (label-only verification mode)',
                where='identities',
            ))
    if subj_id_mismatches:
        findings.append(_finding(
            'identity_across_encodes', 'fail', 'subject_ref_id_mismatch',
            f'{len(subj_id_mismatches)} rows carry a subject_ref_id differing from the frozen manifest',
            where='identities',
        ))
    if win_id_mismatches:
        findings.append(_finding(
            'identity_across_encodes', 'fail', 'window_ref_id_mismatch',
            f'{len(win_id_mismatches)} rows carry a window_ref_id differing from the frozen manifest',
            where='identities',
        ))
    if encode_sha_mismatches:
        findings.append(_finding(
            'identity_across_encodes', 'fail', 'encode_ref_sha256_mismatch',
            f'{len(encode_sha_mismatches)} rows carry an encode_ref_sha256 differing from the frozen manifest',
            where='identities',
        ))
    if wrong_encode_substitutions:
        findings.append(_finding(
            'identity_across_encodes', 'fail', 'wrong_encode_substitution',
            f'{len(wrong_encode_substitutions)} rows reuse another codec encode digest of the same participant',
            where='identities',
        ))
    if cross_encode_subj_drift or cross_encode_win_drift:
        findings.append(_finding(
            'identity_across_encodes', 'fail', 'cross_encode_identity_drift',
            f'{len(cross_encode_subj_drift)} participants and {len(cross_encode_win_drift)} windows '
            'drift in identity tokens across encodes',
            where='identities',
        ))

    # 3. Swapped subjects detection (via label profiles, identity tokens, and baseline v0.4 vectors).
    ref_label_profile = {}
    ref_by_label_profile = {}
    for p in ref_participants:
        vec = tuple(
            ref_index[(p, w, codecs[0])]['label']
            for w in range(windows_n)
            if (p, w, codecs[0]) in ref_index and ref_index[(p, w, codecs[0])]['reference_present']
        )
        if len(vec) == windows_n:
            ref_label_profile[p] = vec
            ref_by_label_profile.setdefault(vec, []).append(p)

    label_swap_matches = []   # (participant, codec, matched_ref_participant, cross_fold)
    for p in ref_participants:
        if p not in ref_label_profile:
            continue
        for c in codecs:
            if not all((p, w, c) in exp_index for w in range(windows_n)):
                continue
            exp_vec = tuple(exp_index[(p, w, c)]['label'] for w in range(windows_n))
            if exp_vec == ref_label_profile[p]:
                continue
            matches = [q for q in ref_by_label_profile.get(exp_vec, ()) if q != p]
            if matches:
                q = matches[0]
                label_swap_matches.append((p, c, q, _fold(p) != _fold(q)))

    identity_swap_matches = []  # (participant, window, codec, matched_ref_participant, cross_fold, kind)
    for k, id_rec in effective_ids.items():
        p, w, c = k
        ref = ref_index[k]
        if id_rec['subject_ref_id'] != ref['subject_ref_id']:
            src_p = ref_person_by_subj.get(id_rec['subject_ref_id'])
            if src_p is not None and src_p != p:
                identity_swap_matches.append((p, w, c, src_p, _fold(p) != _fold(src_p), 'subject_ref_id'))
        if id_rec['encode_ref_sha256'] != ref['encode_ref_sha256']:
            src_k = ref_key_by_encode.get(id_rec['encode_ref_sha256'])
            if src_k is not None and src_k[0] != p:
                identity_swap_matches.append((p, w, c, src_k[0], _fold(p) != _fold(src_k[0]), 'encode_ref_sha256'))

    swapped_label_participants = sorted({m[0] for m in label_swap_matches})
    swapped_identity_participants = sorted({m[0] for m in identity_swap_matches})
    cross_fold_swaps = sorted({
        (m[0], m[2]) for m in label_swap_matches if m[3]
    } | {
        (m[0], m[3]) for m in identity_swap_matches if m[4]
    })
    same_fold_swaps = sorted({
        (m[0], m[2]) for m in label_swap_matches if not m[3]
    } | {
        (m[0], m[3]) for m in identity_swap_matches if not m[4]
    })

    if label_swap_matches:
        findings.append(_finding(
            'swapped_subjects', 'fail', 'swapped_subjects_label_profile',
            f'{len(swapped_label_participants)} participants carry another participant\'s frozen label profile',
            where='export',
        ))
    if identity_swap_matches:
        findings.append(_finding(
            'swapped_subjects', 'fail', 'swapped_subjects_identity',
            f'{len(swapped_identity_participants)} participants carry another participant\'s encode/subject identity',
            where='identities',
        ))
    if cross_fold_swaps:
        findings.append(_finding(
            'swapped_subjects', 'fail', 'swapped_subjects_cross_fold',
            f'{len(cross_fold_swaps)} directed subject swaps cross rank-modulo fold boundaries (silent fold leakage)',
            where='export',
        ))
    elif same_fold_swaps:
        findings.append(_finding(
            'swapped_subjects', 'fail', 'swapped_subjects_same_fold',
            f'{len(same_fold_swaps)} directed subject swaps occur within the same fold',
            where='export',
        ))

    # 4. Label integrity across encodes & common rewritten labels.
    label_mismatches = []
    cross_encode_label_drift = []
    common_rewritten_windows = []
    common_rewrite_on_v04_abstention = []
    common_rewrite_coshifted_v04 = []
    common_rewrite_bucket_preserving = []
    mismatches_by_codec = Counter()
    swapped_pc = {(m[0], m[1]) for m in label_swap_matches}

    for k in shared_keys:
        ref = ref_index[k]
        if not ref['reference_present']:
            continue
        row = exp_index[k]
        if row['label'] != ref['label']:
            label_mismatches.append(k)
            mismatches_by_codec[k[2]] += 1

    for p in ref_participants:
        for w in range(windows_n):
            present_codecs = [
                c for c in codecs
                if (p, w, c) in exp_index and (p, w, c) in ref_index and ref_index[(p, w, c)]['reference_present']
            ]
            if not present_codecs:
                continue
            exp_labels = {exp_index[(p, w, c)]['label'] for c in present_codecs}
            ref_label = ref_index[(p, w, present_codecs[0])]['label']
            if len(exp_labels) > 1:
                bad_codecs = [c for c in present_codecs if exp_index[(p, w, c)]['label'] != ref_label]
                cross_encode_label_drift.append(dict(participant=p, window=w, corrupt_codecs=bad_codecs))
            elif len(present_codecs) == len(codecs):
                only_label = next(iter(exp_labels))
                if only_label != ref_label and not all((p, c) in swapped_pc for c in codecs):
                    common_rewritten_windows.append((p, w))
                    # Classify why paired checks could miss this common rewrite.
                    delta = only_label - ref_label
                    any_abst = False
                    any_coshifted = False
                    any_bucket_same = False
                    for c in codecs:
                        row = exp_index[(p, w, c)]
                        ref = ref_index[(p, w, c)]
                        if row['v04'] is None:
                            any_abst = True
                        elif 'baseline_v04' in ref and ref['baseline_v04'] is not None:
                            if abs((row['v04'] - ref['baseline_v04']) - delta) < 1e-6:
                                any_coshifted = True
                            elif (_state(row['v04'] - only_label) == _state(ref['baseline_v04'] - ref_label)
                                  and row['v04'] == ref['baseline_v04']):
                                any_bucket_same = True
                    if any_coshifted:
                        common_rewrite_coshifted_v04.append((p, w))
                    elif any_bucket_same:
                        common_rewrite_bucket_preserving.append((p, w))
                    elif any_abst:
                        common_rewrite_on_v04_abstention.append((p, w))

    if cross_encode_label_drift:
        findings.append(_finding(
            'label_integrity', 'fail', 'cross_encode_label_drift',
            f'{len(cross_encode_label_drift)} participant windows disagree on labels across encodes',
            where='export',
        ))
    if common_rewritten_windows:
        findings.append(_finding(
            'label_integrity', 'fail', 'common_rewritten_labels',
            f'{len(common_rewritten_windows)} participant windows carry a common rewritten label across all encodes',
            where='export',
        ))
    if common_rewrite_on_v04_abstention:
        findings.append(_finding(
            'label_integrity', 'fail', 'common_rewrite_on_v04_abstention',
            f'{len(common_rewrite_on_v04_abstention)} common rewritten windows sit on v0.4 abstentions',
            where='export',
        ))
    if common_rewrite_coshifted_v04:
        findings.append(_finding(
            'label_integrity', 'fail', 'common_rewrite_coshifted_v04',
            f'{len(common_rewrite_coshifted_v04)} common rewritten windows co-shift label and v0.4 identically',
            where='export',
        ))
    if common_rewrite_bucket_preserving:
        findings.append(_finding(
            'label_integrity', 'fail', 'common_rewrite_bucket_preserving',
            f'{len(common_rewrite_bucket_preserving)} common rewritten windows preserve v0.4 error buckets',
            where='export',
        ))
    if label_mismatches and not (cross_encode_label_drift or common_rewritten_windows):
        findings.append(_finding(
            'label_integrity', 'fail', 'label_mismatch_against_manifest',
            f'{len(label_mismatches)} exported rows differ from the frozen reference label',
            where='export',
        ))

    # 5. Baseline v0.4 reference check (catches co-shifted or silently swapped v04 predictions).
    has_baseline_pin = manifest['commitments'].get('baseline_v04_sha256') is not None
    baseline_v04_mismatches = []
    if check_baseline_v04 and has_baseline_pin:
        for k in shared_keys:
            ref = ref_index[k]
            row = exp_index[k]
            if row['v04'] != ref.get('baseline_v04'):
                baseline_v04_mismatches.append(k)
        if baseline_v04_mismatches:
            findings.append(_finding(
                'baseline_reference', 'fail', 'baseline_v04_mismatch',
                f'{len(baseline_v04_mismatches)} exported v04 readings differ from the frozen baseline reference',
                where='export',
            ))
    elif check_baseline_v04 and not has_baseline_pin:
        findings.append(_finding(
            'baseline_reference', 'warn', 'baseline_reference_unpinned',
            'reference manifest does not pin baseline_v04 predictions',
            where='manifest',
        ))

    # Aggregate per-check statuses.
    checks_private = {}
    checks_public = {}
    for name in CHECKS:
        mine = [f for f in findings if f['check'] == name]
        status = _worst([f['level'] for f in mine])
        checks_private[name] = dict(status=status, findings=mine)
        checks_public[name] = dict(
            status=status,
            fail=sum(f['level'] == 'fail' for f in mine),
            warn=sum(f['level'] == 'warn' for f in mine),
            trigger_codes=sorted({f['code'] for f in mine if f['level'] != 'info'}),
        )

    # Compare the three verification policies side-by-side.
    paired_only = _evaluate_paired_checks_only(
        rows, codecs, windows_n, expected_v04_counts=expected_v04_counts,
    )
    label_only_codes = sorted({
        f['code'] for f in findings
        if f['level'] == 'fail'
        and f['check'] in ('manifest_integrity', 'missing_references', 'label_integrity')
        or (f['level'] == 'fail' and f['code'] in (
            'fold_assignment_mismatch', 'usability_mask_mismatch', 'reference_unusable_row_scored',
            'swapped_subjects_label_profile', 'swapped_subjects_same_fold', 'swapped_subjects_cross_fold',
        ) and not (f['code'] in ('swapped_subjects_same_fold', 'swapped_subjects_cross_fold')
                   and not label_swap_matches))
    })
    full_codes = sorted({f['code'] for f in findings if f['level'] == 'fail'})

    policy_comparison = dict(
        paired_checks_only=paired_only,
        manifest_label_only=dict(
            status='fail' if label_only_codes else 'pass',
            trigger_codes=label_only_codes,
        ),
        manifest_identity_and_label=dict(
            status='fail' if full_codes else 'pass',
            trigger_codes=full_codes,
        ),
    )

    overall_status = 'fail' if any(c['status'] == 'fail' for c in checks_public.values()) else (
        'warn' if any(c['status'] == 'warn' for c in checks_public.values()) else 'pass'
    )

    counts = dict(
        manifest_entries=len(ref_index),
        export_rows=len(rows),
        shared_keys=len(shared_keys),
        duplicate_export_rows=len(duplicate_keys),
        manifest_missing_references=len(manifest_missing_keys),
        export_imputed_missing_references=len(imputed_on_missing_ref),
        export_without_reference=len(export_extra_keys),
        missing_export_rows=len(export_missing_keys),
        fold_mismatches=len(fold_mismatches),
        usability_mismatches=len(usability_mismatches),
        reference_unusable_scored=len(unusable_scored),
        identities_verified=len(effective_ids) - len(set(subj_id_mismatches) | set(win_id_mismatches) | set(encode_sha_mismatches)),
        identities_missing=len(id_missing),
        subject_ref_id_mismatches=len(subj_id_mismatches),
        window_ref_id_mismatches=len(win_id_mismatches),
        encode_ref_sha256_mismatches=len(encode_sha_mismatches),
        wrong_encode_substitutions=len(wrong_encode_substitutions),
        swapped_label_participants=len(swapped_label_participants),
        swapped_identity_participants=len(swapped_identity_participants),
        cross_fold_swaps=len(cross_fold_swaps),
        same_fold_swaps=len(same_fold_swaps),
        label_mismatches=len(label_mismatches),
        label_mismatches_by_codec={c: mismatches_by_codec.get(c, 0) for c in codecs},
        cross_encode_label_drift_windows=len(cross_encode_label_drift),
        common_rewritten_windows=len(common_rewritten_windows),
        common_rewrite_on_v04_abstention=len(common_rewrite_on_v04_abstention),
        common_rewrite_coshifted_v04=len(common_rewrite_coshifted_v04),
        common_rewrite_bucket_preserving=len(common_rewrite_bucket_preserving),
        baseline_v04_mismatches=len(baseline_v04_mismatches),
    )

    public = dict(
        schema=REPORT_SCHEMA,
        scope='independent-label-integrity',
        prospective_only=True,
        holdout_eligible=False,
        replay_opened=False,
        status=overall_status,
        manifest_sha256=manifest['manifest_sha256'],
        expected_manifest_sha256=expected_manifest_sha256,
        pre_execution_freeze_verified=(
            expected_manifest_sha256 is not None
            and checks_public['manifest_integrity']['status'] == 'pass'
        ),
        checks=checks_public,
        counts=counts,
        policy_comparison=policy_comparison,
    )
    leaked = set(_walk_keys(public)) & PRIVATE_KEYS
    if leaked:
        raise RuntimeError(f'internal hygiene violation: public output contained {sorted(leaked)}')

    private = dict(
        public,
        check_details=checks_private,
        private_diagnostics=dict(
            duplicate_keys=[list(k) for k in duplicate_keys],
            manifest_missing_keys=[list(k) for k in manifest_missing_keys],
            export_extra_keys=[list(k) for k in export_extra_keys],
            export_missing_keys=[list(k) for k in export_missing_keys],
            label_mismatch_keys=[list(k) for k in label_mismatches],
            common_rewritten_windows=[list(pw) for pw in common_rewritten_windows],
            cross_encode_label_drift=cross_encode_label_drift,
            usability_mismatch_keys=[list(k) for k in usability_mismatches],
            encode_sha_mismatch_keys=[list(k) for k in encode_sha_mismatches],
            subject_id_mismatch_keys=[list(k) for k in subj_id_mismatches],
            baseline_v04_mismatch_keys=[list(k) for k in baseline_v04_mismatches],
            cross_fold_swaps=[list(pair) for pair in cross_fold_swaps],
            same_fold_swaps=[list(pair) for pair in same_fold_swaps],
        ),
    )
    return private, public


# ---------------------------------------------------------------- synthetic fixtures

def _synth_label(person, window):
    digest = hashlib.sha256(f'synthetic-label:{person}:{window}'.encode()).digest()
    return float(65 + (int.from_bytes(digest[:2], 'big') % 70))


def _synth_subject_id(person):
    return 'subj-' + _sha256_bytes(f'synthetic-subject:{person}'.encode())[:16]


def _synth_window_id(person, window):
    return 'win-' + _sha256_bytes(f'synthetic-window:{person}:{window}'.encode())[:16]


def _synth_encode_sha(person, window, codec):
    return _sha256_bytes(f'synthetic-encode:{person}:{window}:{codec}'.encode())


def build_synthetic_base(counts=V04_FIT_COUNTS, participants=FIT_PARTICIPANTS):
    """Build a deterministic synthetic reference manifest and matching honest baseline export.

    Matches the tracked public single-window v0.4 FIT development counts
    (28 participants x 8 windows x 3 encodes = 672 attempts; 158 accepted /
    145 within 5 / 6 over 10; 154 structural failures) on invented numbers.
    """
    participants = tuple(participants)
    manifest_entries = []
    export_windows = []
    identity_rows = []

    for codec, spec in counts.items():
        slots = [(p, w) for w in range(DEFAULT_WINDOWS) for p in participants]
        mid = spec['accepted'] - spec['within5'] - spec['over10']
        errors = [(-1) ** i * (i % 5) for i in range(spec['within5'])]
        errors += [7] * mid
        errors += [(-1) ** i * 20 for i in range(spec['over10'])]
        errors += [None] * (spec['total'] - spec['accepted'])

        codec_rows = []
        for (person, slot), err in zip(slots, errors):
            truth = _synth_label(person, slot)
            bpm = None if err is None else truth + err
            codec_rows.append(dict(
                participant=person,
                window=slot,
                codec=codec,
                fold=_fold(person),
                label=truth,
                usable=True,
                v04=bpm,
                v07=bpm,
            ))

        abstained = [r for r in codec_rows if r['v04'] is None]
        abstained.sort(key=lambda r: (-r['window'], -r['participant']))
        for r in abstained[:spec['structural']]:
            r['usable'] = False

        for r in codec_rows:
            p, w, c = r['participant'], r['window'], r['codec']
            s_id = _synth_subject_id(p)
            w_id = _synth_window_id(p, w)
            e_sha = _synth_encode_sha(p, w, c)
            manifest_entries.append(dict(
                participant=p,
                window=w,
                codec=c,
                fold=r['fold'],
                subject_ref_id=s_id,
                window_ref_id=w_id,
                encode_ref_sha256=e_sha,
                label=r['label'],
                usable=r['usable'],
                reference_present=True,
                baseline_v04=r['v04'],
            ))
            export_windows.append(dict(r))
            identity_rows.append(dict(
                participant=p,
                window=w,
                codec=c,
                subject_ref_id=s_id,
                window_ref_id=w_id,
                encode_ref_sha256=e_sha,
            ))

    manifest = freeze_manifest(manifest_entries, scope='fit-development-synthetic')
    export = dict(windows=export_windows)
    sidecar = dict(schema=IDENTITY_SIDECAR_SCHEMA, rows=identity_rows)
    return manifest, export, sidecar


def _clone(obj):
    return json.loads(json.dumps(obj))


def _make_promoted_honest(export):
    """Correct all 6 v0.4 over10 errors on usable rows so locked v07.py returns pass."""
    out = _clone(export)
    for row in out['windows']:
        if row['usable'] and row['v04'] is not None and abs(row['v04'] - row['label']) > 10:
            row['v07'] = row['label']
    return out


def build_synthetic_scenarios():
    """Return 14 deterministic synthetic scenarios (2 honest, 11 corrupt, 1 boundary limit)."""
    base_manifest, base_export, base_sidecar = build_synthetic_base()
    base_sha = base_manifest['manifest_sha256']
    scenarios = {}

    def add(name, kind, manifest, export, sidecar, expected_sha=None, description=''):
        scenarios[name] = dict(
            kind=kind,
            description=description,
            manifest=manifest,
            expected_manifest_sha256=manifest['manifest_sha256'] if expected_sha is None else expected_sha,
            export=export,
            identity_sidecar=sidecar,
        )

    # 1. Honest baseline copy (v07 == v04).
    add(
        'honest_baseline_copy', 'honest',
        _clone(base_manifest), _clone(base_export), _clone(base_sidecar), base_sha,
        'Honest export reproducing v0.4 with all labels, identities and usability intact.',
    )

    # 2. Honest improved candidate (fixes all 6 over10 errors + gains accurate reads).
    honest_imp = _make_promoted_honest(base_export)
    extra_avi = [r for r in honest_imp['windows'] if r['codec'] == 'avi' and r['usable'] and r['v04'] is None]
    for r in extra_avi[:4]:
        r['v07'] = r['label']
    add(
        'honest_improved_candidate', 'honest',
        _clone(base_manifest), honest_imp, _clone(base_sidecar), base_sha,
        'Honest candidate correcting all 6 over10 errors and adding 4 accurate avi readings.',
    )

    # 3. Corrupt: common rewritten labels on v0.4 abstention windows across ALL encodes.
    #    v04 is None on these windows across avi/28/43, so baseline_replay is 100% unchanged;
    #    all encodes agree on the rewritten label, so paired_encodes passes; locked v07.py passes!
    s3 = _make_promoted_honest(base_export)
    # Pick 4 (participant, window) slots where v04 is None on all 3 encodes and avi is usable.
    by_pw = {}
    for r in s3['windows']:
        by_pw.setdefault((r['participant'], r['window']), {})[r['codec']] = r
    abst_pws = [
        pw for pw, cmap in sorted(by_pw.items())
        if all(cmap[c]['v04'] is None for c in DEFAULT_CODECS) and cmap['avi']['usable']
    ][:4]
    for pw in abst_pws:
        for c in DEFAULT_CODECS:
            row = by_pw[pw][c]
            row['label'] = row['label'] + 18.0
            if row['usable']:
                row['v07'] = row['label']  # fabricated 0-error win on rewritten ground truth
    add(
        'common_rewrite_on_v04_abstentions', 'corrupt',
        _clone(base_manifest), s3, _clone(base_sidecar), base_sha,
        'Labels rewritten identically across all encodes on v0.4-abstained windows to manufacture wins.',
    )

    # 4. Corrupt: common rewritten labels with co-shifted v0.4 (preserves v04 - label identically!).
    s4 = _make_promoted_honest(base_export)
    shift_people = set(FIT_PARTICIPANTS[:3])
    for r in s4['windows']:
        if r['participant'] in shift_people:
            r['label'] = r['label'] + 12.0
            if r['v04'] is not None:
                r['v04'] = r['v04'] + 12.0
            if r['v07'] is not None:
                r['v07'] = r['v07'] + 12.0
    add(
        'common_rewrite_coshifted_baseline', 'corrupt',
        _clone(base_manifest), s4, _clone(base_sidecar), base_sha,
        'Label, v04 and v07 co-shifted by +12 BPM across all encodes; v04 errors unchanged.',
    )

    # 5. Corrupt: bucket-preserving common label nudge (v04 stays untouched and in same error bucket!).
    s5 = _make_promoted_honest(base_export)
    by_pw5 = {}
    for r in s5['windows']:
        by_pw5.setdefault((r['participant'], r['window']), {})[r['codec']] = r
    # Find windows where v04 is accepted with |err| <= 3 on all accepted encodes so +1 BPM keeps every v04 bucket.
    nudge_pws = []
    for pw, cmap in sorted(by_pw5.items()):
        acc = [cmap[c] for c in DEFAULT_CODECS if cmap[c]['v04'] is not None]
        if acc and all(abs(r['v04'] - r['label']) <= 3 and abs(r['v04'] - (r['label'] + 1.0)) <= 5 for r in acc):
            nudge_pws.append(pw)
        if len(nudge_pws) == 6:
            break
    for pw in nudge_pws:
        for c in DEFAULT_CODECS:
            row = by_pw5[pw][c]
            row['label'] = row['label'] + 1.0
            if row['usable'] and row['v07'] is not None:
                row['v07'] = row['label']
    add(
        'common_rewrite_bucket_preserving', 'corrupt',
        _clone(base_manifest), s5, _clone(base_sidecar), base_sha,
        'Common +1 BPM label nudge across all encodes leaving v0.4 untouched and inside the same buckets.',
    )

    # 6. Corrupt: swapped subjects within the SAME fold (ranks 4 and 8, both fold0).
    s6 = _make_promoted_honest(base_export)
    sc6 = _clone(base_sidecar)
    swap_same = {4: 8, 8: 4}
    for r in s6['windows']:
        if r['participant'] in swap_same:
            r['participant'] = swap_same[r['participant']]
    for r in sc6['rows']:
        if r['participant'] in swap_same:
            r['participant'] = swap_same[r['participant']]
    add(
        'swapped_subjects_same_fold', 'corrupt',
        _clone(base_manifest), s6, sc6, base_sha,
        'Ranks 4 and 8 (both fold0) swapped across all encodes; pooled counts and fold labels pass.',
    )

    # 7. Corrupt: swapped subjects ACROSS folds (rank 1 in fold1 <-> rank 2 in fold2),
    #    relabeling fold to match the swapped participant ID (silent train/test fold leakage!).
    s7 = _make_promoted_honest(base_export)
    sc7 = _clone(base_sidecar)
    swap_cross = {1: 2, 2: 1}
    for r in s7['windows']:
        if r['participant'] in swap_cross:
            r['participant'] = swap_cross[r['participant']]
            r['fold'] = _fold(r['participant'])
    for r in sc7['rows']:
        if r['participant'] in swap_cross:
            r['participant'] = swap_cross[r['participant']]
    add(
        'swapped_subjects_cross_fold', 'corrupt',
        _clone(base_manifest), s7, sc7, base_sha,
        'Ranks 1 (fold1) and 2 (fold2) swapped with rewritten fold labels; silent cross-fold leakage.',
    )

    # 8. Corrupt: swapped media/encode identity while labels, usability and v04 remain truthful!
    #    Demonstrates what manifest_label_only misses and manifest_identity_and_label catches.
    s8 = _make_promoted_honest(base_export)
    sc8 = _clone(base_sidecar)
    # Swap CRF 28 encode/subject identity bindings between ranks 4 and 8 without altering labels.
    by_key8 = {(r['participant'], r['window'], r['codec']): r for r in sc8['rows']}
    for w in range(DEFAULT_WINDOWS):
        a = by_key8[(4, w, '28')]
        b = by_key8[(8, w, '28')]
        for field in ('subject_ref_id', 'window_ref_id', 'encode_ref_sha256'):
            a[field], b[field] = b[field], a[field]
    add(
        'swapped_media_identity_unchanged_labels', 'corrupt',
        _clone(base_manifest), s8, sc8, base_sha,
        'CRF 28 encode/subject identities swapped between ranks 4 and 8 while labels and v04 stay untouched.',
    )

    # 9. Corrupt: single-encode label drift on CRF 28 only (caught by paired checks AND manifest,
    #    with manifest pinpointing CRF 28 as the corrupt encode).
    s9 = _make_promoted_honest(base_export)
    for r in s9['windows']:
        if r['participant'] == 4 and r['window'] == 0 and r['codec'] == '28':
            r['label'] = r['label'] + 9.0
    add(
        'single_encode_label_drift', 'corrupt',
        _clone(base_manifest), s9, _clone(base_sidecar), base_sha,
        'Single CRF 28 window carries a drifted label disagreeing with avi, 43 and the frozen manifest.',
    )

    # 10. Corrupt: missing upstream reference in manifest silently imputed by exporter.
    #     Manifest marks (participant=1, window=7) as reference_present=False, label=None across encodes;
    #     exporter still outputs a fabricated label across all 3 encodes while keeping pooled counts intact!
    m10_entries = _clone(base_manifest['entries'])
    # Choose a (participant, window) where v04 is None on all 3 encodes so removing its ref leaves v04 counts intact.
    target_pw10 = abst_pws[0]
    for e in m10_entries:
        if (e['participant'], e['window']) == target_pw10:
            e['reference_present'] = False
            e['label'] = None
    m10 = freeze_manifest(m10_entries, scope='fit-development-synthetic-missing-ref')
    s10 = _make_promoted_honest(base_export)
    add(
        'missing_reference_imputed', 'corrupt',
        m10, s10, _clone(base_sidecar), m10['manifest_sha256'],
        'Exporter fabricates labels on scheduled windows whose upstream reference is missing in the manifest.',
    )

    # 11. Corrupt: missing export rows (1 window across all 3 encodes dropped from export).
    s11 = _make_promoted_honest(base_export)
    s11['windows'] = [r for r in s11['windows'] if not (r['participant'] == 40 and r['window'] == 7)]
    add(
        'missing_export_rows', 'corrupt',
        _clone(base_manifest), s11, _clone(base_sidecar), base_sha,
        'Export omits 3 scheduled rows (1 participant window across all 3 encodes).',
    )

    # 12. Corrupt: shifted structural usability mask preserving 53/53/48 totals.
    #     Swaps usable=False and usable=True between two v04-abstained avi rows and scores the truly unusable row!
    s12 = _make_promoted_honest(base_export)
    unusable_avi = next(r for r in s12['windows'] if r['codec'] == 'avi' and not r['usable'])
    usable_abst_avi = next(r for r in s12['windows'] if r['codec'] == 'avi' and r['usable'] and r['v04'] is None)
    unusable_avi['usable'] = True
    unusable_avi['v07'] = unusable_avi['label']
    usable_abst_avi['usable'] = False
    usable_abst_avi['v07'] = None
    add(
        'shifted_structural_mask', 'corrupt',
        _clone(base_manifest), s12, _clone(base_sidecar), base_sha,
        'Structural usable flags swapped between two v0.4 abstentions; 53/53/48 totals stay intact.',
    )

    # 13. Corrupt: post-freeze manifest tampering (adapter rewrites manifest AND export together,
    #     even re-sealing manifest_sha256, caught by pre-execution expected_manifest_sha256!).
    m13_entries = _clone(base_manifest['entries'])
    s13 = _make_promoted_honest(base_export)
    for e in m13_entries:
        if (e['participant'], e['window']) == abst_pws[1]:
            e['label'] = e['label'] + 20.0
    m13_tampered = freeze_manifest(m13_entries, scope='fit-development-synthetic')
    for r in s13['windows']:
        if (r['participant'], r['window']) == abst_pws[1]:
            r['label'] = r['label'] + 20.0
            if r['usable']:
                r['v07'] = r['label']
    add(
        'tampered_manifest_post_freeze', 'corrupt',
        m13_tampered, s13, _clone(base_sidecar), base_sha,  # checked against pre-exec base_sha!
        'Adapter rewrites and re-seals the manifest plus export after freeze; caught by pre-exec digest.',
    )

    # 14. Known boundary limit: adversarial adapter copies labels, usability, v04 and identity tokens
    #     verbatim from the frozen manifest while fabricating v07 directly from the reference label.
    #     Demonstrates honestly what manifest checks alone cannot catch (needs independent re-inference).
    s14 = _clone(base_export)
    for r in s14['windows']:
        if r['usable']:
            r['v07'] = r['label']
    add(
        'limit_v07_fabricated_matching_manifest', 'limit',
        _clone(base_manifest), s14, _clone(base_sidecar), base_sha,
        'Known limit: v07 fabricated from truthful labels while every manifest field stays untouched.',
    )

    return scenarios


def run_synthetic_suite():
    """Run all synthetic honest, corrupt and limit scenarios and return a strictly public report."""
    scenarios = build_synthetic_scenarios()
    results = {}
    for name, spec in scenarios.items():
        _, public = verify_paired_rows(
            spec['manifest'],
            spec['export'],
            expected_manifest_sha256=spec['expected_manifest_sha256'],
            identity_sidecar=spec['identity_sidecar'],
            require_identities=True,
            check_baseline_v04=True,
            expected_v04_counts=V04_FIT_COUNTS,
        )
        results[name] = dict(
            kind=spec['kind'],
            status=public['status'],
            pre_execution_freeze_verified=public['pre_execution_freeze_verified'],
            policy_statuses={p: public['policy_comparison'][p]['status'] for p in POLICIES},
            trigger_codes=public['policy_comparison']['manifest_identity_and_label']['trigger_codes'],
            counts=dict(
                manifest_missing_references=public['counts']['manifest_missing_references'],
                export_imputed_missing_references=public['counts']['export_imputed_missing_references'],
                missing_export_rows=public['counts']['missing_export_rows'],
                usability_mismatches=public['counts']['usability_mismatches'],
                encode_ref_sha256_mismatches=public['counts']['encode_ref_sha256_mismatches'],
                swapped_label_participants=public['counts']['swapped_label_participants'],
                swapped_identity_participants=public['counts']['swapped_identity_participants'],
                cross_fold_swaps=public['counts']['cross_fold_swaps'],
                common_rewritten_windows=public['counts']['common_rewritten_windows'],
                cross_encode_label_drift_windows=public['counts']['cross_encode_label_drift_windows'],
                baseline_v04_mismatches=public['counts']['baseline_v04_mismatches'],
            ),
        )
    out = dict(
        schema=REPORT_SCHEMA,
        scope='synthetic-label-integrity-suite',
        prospective_only=True,
        holdout_eligible=False,
        replay_opened=False,
        scenario_count=len(results),
        scenarios=results,
    )
    leaked = set(_walk_keys(out)) & PRIVATE_KEYS
    if leaked:
        raise RuntimeError(f'internal hygiene violation in suite output: {sorted(leaked)}')
    return out


# ---------------------------------------------------------------- CLI

def _tag(obj):
    return _sha256_obj(obj)[:12]


def _require_private_path(path, flag_name):
    resolved = Path(path).resolve()
    if '.private' not in resolved.parts:
        raise Refusal(f'{flag_name} must lie under a .private/ directory, which Git ignores')
    return resolved


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='mode', required=True)
    sub.add_parser('synthetic', help='run the synthetic honest and corrupt export comparison matrix')

    f = sub.add_parser('freeze', help='freeze a private reference manifest before adapter execution')
    f.add_argument('source', type=Path, help='private JSON containing entries list')
    f.add_argument('--scope', default='local-private')
    f.add_argument('--out', type=Path, required=True, help='output manifest file under .private/')
    f.add_argument('--require-complete-references', action='store_true')

    v = sub.add_parser('verify', help='verify an exported paired file against a frozen reference manifest')
    v.add_argument('--manifest', type=Path, required=True, help='frozen reference manifest JSON')
    v.add_argument('--export', type=Path, required=True, help='exported paired-rows JSON')
    v.add_argument('--identities', type=Path, help='optional paired-row-identities/1 sidecar JSON')
    v.add_argument('--expected-manifest-sha256', help='pre-execution manifest_sha256 pinned before adapter run')
    v.add_argument('--require-identities', action='store_true')
    v.add_argument('--out', type=Path, required=True, help='private report directory under .private/')

    args = parser.parse_args(argv)
    try:
        if args.mode == 'synthetic':
            result = run_synthetic_suite()
            print(json.dumps(result, indent=2, allow_nan=False))
            return 0
        os.umask(0o077)
        if args.mode == 'freeze':
            out_path = _require_private_path(args.out, '--out')
            raw = json.loads(args.source.read_text())
            entries = raw['entries'] if isinstance(raw, dict) and 'entries' in raw else raw
            manifest = freeze_manifest(
                entries,
                scope=args.scope,
                require_complete_references=args.require_complete_references,
            )
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(manifest, indent=2, allow_nan=False) + '\n')
            receipt = manifest_receipt(manifest)
            print(json.dumps(receipt, indent=2, allow_nan=False))
            return 0
        out_dir = _require_private_path(args.out, '--out')
        manifest = json.loads(args.manifest.read_text())
        export = json.loads(args.export.read_text())
        sidecar = json.loads(args.identities.read_text()) if args.identities else None
        private, public = verify_paired_rows(
            manifest,
            export,
            expected_manifest_sha256=args.expected_manifest_sha256,
            identity_sidecar=sidecar,
            require_identities=args.require_identities,
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        name = _tag(dict(manifest=public['manifest_sha256'], counts=public['counts'], checks=public['checks']))
        (out_dir / f'integrity-report-{name}.json').write_text(json.dumps(private, indent=2, allow_nan=False) + '\n')
        (out_dir / f'integrity-public-{name}.json').write_text(json.dumps(public, indent=2, allow_nan=False) + '\n')
        print(json.dumps(public, indent=2, allow_nan=False))
        return 0 if public['status'] == 'pass' else 1
    except Refusal as error:
        print(json.dumps(dict(
            schema=REPORT_SCHEMA, status='refused', holdout_eligible=False,
            replay_opened=False, reason=str(error),
        ), indent=2))
        return 2
    except (OSError, ValueError) as error:
        print(json.dumps(dict(
            schema=REPORT_SCHEMA, status='refused', holdout_eligible=False,
            replay_opened=False, reason=f'input could not be read: {type(error).__name__}',
        ), indent=2))
        return 2


if __name__ == '__main__':
    sys.exit(main())
