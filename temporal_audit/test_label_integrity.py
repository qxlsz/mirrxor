"""Tests for the isolated independent source-of-truth label integrity prototype."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import development
import label_integrity as li
import temporal_audit as audit
import v07

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
V07_LOCK = v07.load_lock()
BASE_LOCK = V07_LOCK['base']
START = 'e' * 64


def _to_v07_pairs(export):
    """Wrap synthetic paired window rows into a valid v07-pairs/1 payload for read-only cross-checks."""
    folds = {
        f'fold{k}': dict(
            checkpoint_sha256=f'{k}' * 64,
            v04_sha256=f'{k + 4}' * 64,
            fit_participants=[p for p in BASE_LOCK['fit'] if p % 4 != k],
        )
        for k in range(4)
    }
    folds['full'] = dict(
        checkpoint_sha256='f' * 64,
        v04_sha256=V07_LOCK['v04_full_sha256'],
        fit_participants=list(BASE_LOCK['fit']),
    )
    windows = [
        dict(
            participant=r['participant'],
            window=r['window'],
            codec=r['codec'],
            label=r['label'],
            fold=r['fold'],
            usable=r['usable'],
            v04=r['v04'],
            v07=r['v07'],
        )
        for r in export['windows']
    ]
    controls = [
        dict(
            kind=kind,
            seed=seed,
            fold='full',
            v04=int(kind) if kind in BASE_LOCK['positives'] else None,
            v07=int(kind) if kind in BASE_LOCK['positives'] else None,
        )
        for kind in BASE_LOCK['kinds']
        for seed in development.SEEDS
    ]
    return dict(
        schema=v07.PAIRS,
        freeze=dict(
            model='synthetic label integrity fixture',
            commit='a' * 40,
            lock=V07_LOCK['id'],
            start_sha256=START,
            folds=folds,
        ),
        windows=windows,
        controls=controls,
    )


def _run_locked_v07(export):
    pairs = _to_v07_pairs(export)
    files = {n: m['checkpoint_sha256'] for n, m in pairs['freeze']['folds'].items()}
    return v07.audit_pairs(pairs, V07_LOCK, files=files, start=START)


class HonestAndCorruptExports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenarios = li.build_synthetic_scenarios()

    def _verify(self, name, **kwargs):
        spec = self.scenarios[name]
        opts = dict(
            expected_manifest_sha256=spec['expected_manifest_sha256'],
            identity_sidecar=spec['identity_sidecar'],
            require_identities=True,
            check_baseline_v04=True,
            expected_v04_counts=li.V04_FIT_COUNTS,
        )
        opts.update(kwargs)
        return li.verify_paired_rows(spec['manifest'], spec['export'], **opts)

    def test_honest_exports_pass_both_locked_v07_and_source_of_truth_check(self):
        # 1. Honest baseline copy.
        _, pub_copy = self._verify('honest_baseline_copy')
        self.assertEqual(pub_copy['status'], 'pass')
        self.assertTrue(pub_copy['pre_execution_freeze_verified'])
        for check in li.CHECKS:
            self.assertEqual(pub_copy['checks'][check]['status'], 'pass', check)
        for policy in li.POLICIES:
            self.assertEqual(pub_copy['policy_comparison'][policy]['status'], 'pass', policy)
        _, v07_copy = _run_locked_v07(self.scenarios['honest_baseline_copy']['export'])
        self.assertEqual(v07_copy['verdict'], 'no_improvement')
        self.assertEqual(v07_copy['checks']['paired_encodes']['status'], 'pass')
        self.assertEqual(v07_copy['checks']['baseline_replay']['status'], 'pass')

        # 2. Honest improved candidate.
        _, pub_imp = self._verify('honest_improved_candidate')
        self.assertEqual(pub_imp['status'], 'pass')
        self.assertTrue(pub_imp['pre_execution_freeze_verified'])
        self.assertEqual(pub_imp['counts']['identities_verified'], 672)
        _, v07_imp = _run_locked_v07(self.scenarios['honest_improved_candidate']['export'])
        self.assertEqual(v07_imp['verdict'], 'pass')
        self.assertEqual(v07_imp['decision'], 'may_propose_replay')

    def test_corrupt_exports_bypass_locked_v07_but_fail_independent_manifest_check(self):
        # Every corrupt scenario below passes unmodified locked v07.py (may_propose_replay!)
        # while failing our pre-frozen independent source-of-truth check.
        expected_codes = {
            'common_rewrite_on_v04_abstentions': ('common_rewritten_labels', 'common_rewrite_on_v04_abstention'),
            'common_rewrite_coshifted_baseline': ('common_rewritten_labels', 'common_rewrite_coshifted_v04', 'baseline_v04_mismatch'),
            'common_rewrite_bucket_preserving': ('common_rewritten_labels', 'common_rewrite_bucket_preserving'),
            'swapped_subjects_same_fold': ('swapped_subjects_label_profile', 'swapped_subjects_same_fold', 'swapped_subjects_identity'),
            'swapped_subjects_cross_fold': ('swapped_subjects_label_profile', 'swapped_subjects_cross_fold', 'swapped_subjects_identity'),
            'swapped_media_identity_unchanged_labels': ('swapped_subjects_identity', 'encode_ref_sha256_mismatch', 'cross_encode_identity_drift'),
            'missing_reference_imputed': ('manifest_missing_reference', 'export_imputed_missing_reference'),
            'shifted_structural_mask': ('usability_mask_mismatch', 'reference_unusable_row_scored'),
            'tampered_manifest_post_freeze': ('manifest_freeze_mismatch',),
        }
        for name, want_codes in expected_codes.items():
            with self.subTest(scenario=name):
                # Prove unmodified locked v07.py is completely fooled.
                _, v07_pub = _run_locked_v07(self.scenarios[name]['export'])
                self.assertEqual(v07_pub['verdict'], 'pass', f'{name} unexpectedly failed v07.py')
                self.assertEqual(v07_pub['decision'], 'may_propose_replay')
                self.assertEqual(v07_pub['checks']['paired_encodes']['status'], 'pass')
                self.assertEqual(v07_pub['checks']['matched_rows']['status'], 'pass')
                self.assertEqual(v07_pub['checks']['baseline_replay']['status'], 'pass')
                self.assertEqual(v07_pub['checks']['fold_provenance']['status'], 'pass')

                # Prove our independent source-of-truth check decisively catches it.
                _, pub = self._verify(name)
                self.assertEqual(pub['status'], 'fail')
                self.assertEqual(pub['policy_comparison']['paired_checks_only']['status'], 'pass')
                self.assertEqual(pub['policy_comparison']['manifest_identity_and_label']['status'], 'fail')
                got_codes = set(pub['policy_comparison']['manifest_identity_and_label']['trigger_codes'])
                for code in want_codes:
                    self.assertIn(code, got_codes)

    def test_identity_binding_catches_media_swap_that_label_only_manifest_misses(self):
        _, pub = self._verify('swapped_media_identity_unchanged_labels')
        self.assertEqual(pub['policy_comparison']['paired_checks_only']['status'], 'pass')
        self.assertEqual(pub['policy_comparison']['manifest_label_only']['status'], 'pass')
        self.assertEqual(pub['policy_comparison']['manifest_identity_and_label']['status'], 'fail')
        self.assertEqual(pub['counts']['label_mismatches'], 0)
        self.assertEqual(pub['counts']['swapped_identity_participants'], 2)
        self.assertEqual(pub['counts']['encode_ref_sha256_mismatches'], 16)

    def test_same_subject_wrong_encode_substitution_is_caught_with_dedicated_code(self):
        spec = self.scenarios['honest_improved_candidate']
        sidecar = li._clone(spec['identity_sidecar'])
        by_key = {(r['participant'], r['window'], r['codec']): r for r in sidecar['rows']}
        # Substitute avi encode digest into CRF 28 for participant 4 (same subject & window).
        for w in range(li.DEFAULT_WINDOWS):
            by_key[(4, w, '28')]['encode_ref_sha256'] = by_key[(4, w, 'avi')]['encode_ref_sha256']
        _, v07_pub = _run_locked_v07(spec['export'])
        self.assertEqual(v07_pub['verdict'], 'pass')
        _, pub = li.verify_paired_rows(
            spec['manifest'],
            spec['export'],
            expected_manifest_sha256=spec['expected_manifest_sha256'],
            identity_sidecar=sidecar,
            require_identities=True,
            expected_v04_counts=li.V04_FIT_COUNTS,
        )
        self.assertEqual(pub['policy_comparison']['paired_checks_only']['status'], 'pass')
        self.assertEqual(pub['policy_comparison']['manifest_label_only']['status'], 'pass')
        self.assertEqual(pub['policy_comparison']['manifest_identity_and_label']['status'], 'fail')
        self.assertEqual(pub['counts']['wrong_encode_substitutions'], 8)
        self.assertIn('wrong_encode_substitution', pub['checks']['identity_across_encodes']['trigger_codes'])

    def test_single_encode_label_drift_pinpoints_corrupt_codec(self):
        _, v07_pub = _run_locked_v07(self.scenarios['single_encode_label_drift']['export'])
        self.assertEqual(v07_pub['checks']['paired_encodes']['status'], 'fail')

        priv, pub = self._verify('single_encode_label_drift')
        self.assertEqual(pub['status'], 'fail')
        self.assertEqual(pub['counts']['cross_encode_label_drift_windows'], 1)
        self.assertEqual(pub['counts']['label_mismatches_by_codec'], {'avi': 0, '28': 1, '43': 0})
        self.assertEqual(priv['private_diagnostics']['cross_encode_label_drift'][0]['corrupt_codecs'], ['28'])

    def test_missing_export_rows_and_extra_or_duplicate_rows_fail(self):
        _, pub = self._verify('missing_export_rows')
        self.assertEqual(pub['status'], 'fail')
        self.assertEqual(pub['counts']['missing_export_rows'], 3)
        self.assertIn('missing_export_rows', pub['checks']['missing_references']['trigger_codes'])

        # Duplicate row in export.
        spec = self.scenarios['honest_improved_candidate']
        dup_exp = li._clone(spec['export'])
        dup_exp['windows'].append(dict(dup_exp['windows'][0]))
        _, pub_dup = li.verify_paired_rows(
            spec['manifest'], dup_exp,
            expected_manifest_sha256=spec['expected_manifest_sha256'],
            identity_sidecar=spec['identity_sidecar'],
            require_identities=True,
        )
        self.assertEqual(pub_dup['status'], 'fail')
        self.assertEqual(pub_dup['counts']['duplicate_export_rows'], 1)
        self.assertIn('duplicate_export_row', pub_dup['checks']['missing_references']['trigger_codes'])

        # Extra row with no reference in manifest (participant 23 outside FIT).
        extra_exp = li._clone(spec['export'])
        extra_row = dict(extra_exp['windows'][0], participant=23, fold='fold3')
        extra_exp['windows'].append(extra_row)
        _, pub_extra = li.verify_paired_rows(
            spec['manifest'], extra_exp,
            expected_manifest_sha256=spec['expected_manifest_sha256'],
            identity_sidecar=spec['identity_sidecar'],
            require_identities=True,
        )
        self.assertEqual(pub_extra['status'], 'fail')
        self.assertEqual(pub_extra['counts']['export_without_reference'], 1)
        self.assertIn('export_without_reference', pub_extra['checks']['missing_references']['trigger_codes'])

    def test_plain_v07_pairs_without_sidecar_warns_when_optional_and_fails_when_required(self):
        spec = self.scenarios['honest_improved_candidate']
        _, pub_opt = li.verify_paired_rows(
            spec['manifest'], spec['export'],
            expected_manifest_sha256=spec['expected_manifest_sha256'],
            identity_sidecar=None,
            require_identities=False,
        )
        self.assertEqual(pub_opt['status'], 'warn')
        self.assertEqual(pub_opt['checks']['identity_across_encodes']['status'], 'warn')
        self.assertIn('identity_bindings_unattested', pub_opt['checks']['identity_across_encodes']['trigger_codes'])
        self.assertEqual(pub_opt['checks']['label_integrity']['status'], 'pass')

        _, pub_req = li.verify_paired_rows(
            spec['manifest'], spec['export'],
            expected_manifest_sha256=spec['expected_manifest_sha256'],
            identity_sidecar=None,
            require_identities=True,
        )
        self.assertEqual(pub_req['status'], 'fail')
        self.assertIn('missing_identity_binding', pub_req['checks']['identity_across_encodes']['trigger_codes'])

    def test_unsealed_manifest_tamper_fails_even_without_expected_digest(self):
        spec = self.scenarios['honest_improved_candidate']
        tampered = li._clone(spec['manifest'])
        tampered['entries'][0]['label'] += 5.0
        _, pub = li.verify_paired_rows(
            tampered, spec['export'],
            expected_manifest_sha256=None,
            identity_sidecar=spec['identity_sidecar'],
            require_identities=True,
        )
        self.assertEqual(pub['status'], 'fail')
        codes = set(pub['checks']['manifest_integrity']['trigger_codes'])
        self.assertIn('manifest_self_hash_mismatch', codes)
        self.assertIn('manifest_commitment_mismatch', codes)

    def test_known_boundary_limit_fabricated_v07_passes_manifest_only_checks(self):
        _, pub = self._verify('limit_v07_fabricated_matching_manifest')
        self.assertEqual(pub['status'], 'pass')
        for policy in li.POLICIES:
            self.assertEqual(pub['policy_comparison'][policy]['status'], 'pass', policy)


class ManifestValidationHygieneAndCLI(unittest.TestCase):
    def test_reserved_holdout_ranks_are_refused_everywhere(self):
        manifest, export, sidecar = li.build_synthetic_base()
        for rank in (57, 60, 64):
            bad_entries = li._clone(manifest['entries'])
            bad_entries[0]['participant'] = rank
            with self.assertRaises(li.Refusal):
                li.freeze_manifest(bad_entries)

            bad_export = li._clone(export)
            bad_export['windows'][0]['participant'] = rank
            with self.assertRaises(li.Refusal):
                li.verify_paired_rows(manifest, bad_export)

            bad_sidecar = li._clone(sidecar)
            bad_sidecar['rows'][0]['participant'] = rank
            with self.assertRaises(li.Refusal):
                li.verify_paired_rows(manifest, export, identity_sidecar=bad_sidecar)

    def test_manifest_freeze_enforces_invariants_before_adapter_execution(self):
        manifest, _, _ = li.build_synthetic_base()

        # Cross-encode label disagreement inside source manifest refused at freeze time.
        bad_lbl = li._clone(manifest['entries'])
        bad_lbl[0]['label'] += 3.0
        with self.assertRaises(li.Refusal):
            li.freeze_manifest(bad_lbl)

        # Shared subject_ref_id across two distinct participants refused.
        bad_subj = li._clone(manifest['entries'])
        p0_subj = bad_subj[0]['subject_ref_id']
        for e in bad_subj:
            if e['participant'] == li.FIT_PARTICIPANTS[1]:
                e['subject_ref_id'] = p0_subj
        with self.assertRaises(li.Refusal):
            li.freeze_manifest(bad_subj)

        # Duplicate encode_ref_sha256 across two encodes refused.
        bad_enc = li._clone(manifest['entries'])
        bad_enc[1]['encode_ref_sha256'] = bad_enc[0]['encode_ref_sha256']
        with self.assertRaises(li.Refusal):
            li.freeze_manifest(bad_enc)

        # Missing reference refused when require_complete_references=True.
        bad_miss = li._clone(manifest['entries'])
        p0 = li.FIT_PARTICIPANTS[0]
        for e in bad_miss:
            if e['participant'] == p0 and e['window'] == 0:
                e['reference_present'] = False
                e['label'] = None
        with self.assertRaises(li.Refusal):
            li.freeze_manifest(bad_miss, require_complete_references=True)
        # Allowed when require_complete_references=False, and recorded in receipt.
        frozen_miss = li.freeze_manifest(bad_miss, require_complete_references=False)
        self.assertEqual(frozen_miss['missing_reference_entries'], 3)

    def test_all_public_outputs_contain_no_private_keys_and_keep_boundaries_closed(self):
        suite = li.run_synthetic_suite()
        self.assertEqual(suite['scenario_count'], 14)
        self.assertFalse(set(li._walk_keys(suite)) & li.PRIVATE_KEYS)
        self.assertIs(suite['holdout_eligible'], False)
        self.assertIs(suite['replay_opened'], False)
        self.assertIs(suite['prospective_only'], True)

        scenarios = li.build_synthetic_scenarios()
        for name, spec in scenarios.items():
            receipt = li.manifest_receipt(spec['manifest'])
            self.assertFalse(set(li._walk_keys(receipt)) & li.PRIVATE_KEYS, name)
            _, pub = li.verify_paired_rows(
                spec['manifest'],
                spec['export'],
                expected_manifest_sha256=spec['expected_manifest_sha256'],
                identity_sidecar=spec['identity_sidecar'],
                require_identities=True,
                expected_v04_counts=li.V04_FIT_COUNTS,
            )
            leaked = set(li._walk_keys(pub)) & li.PRIVATE_KEYS
            self.assertFalse(leaked, f'{name} leaked {leaked}')
            self.assertIs(pub['holdout_eligible'], False)
            self.assertIs(pub['replay_opened'], False)

    def _cli(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = li.main(list(argv))
        return code, json.loads(buf.getvalue())

    def test_witnessed_pre_execution_freeze_and_verify_cli_lifecycle(self):
        code, suite = self._cli('synthetic')
        self.assertEqual(code, 0)
        self.assertEqual(suite['scenario_count'], 14)

        manifest, base_export, sidecar = li.build_synthetic_base()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            priv = root / '.private'
            priv.mkdir()
            source_path = priv / 'raw_entries.json'
            source_path.write_text(json.dumps(dict(entries=manifest['entries'])))

            # Refuses freeze outside .private/.
            code, refused = self._cli('freeze', str(source_path), '--out', str(root / 'public_manifest.json'))
            self.assertEqual((code, refused['status']), (2, 'refused'))

            # Step 1 (before adapter execution): freeze reference manifest under .private/.
            manifest_path = priv / 'reference' / 'manifest.json'
            code, receipt = self._cli(
                'freeze', str(source_path), '--scope', 'fit-development-synthetic', '--out', str(manifest_path),
            )
            self.assertEqual(code, 0)
            pre_exec_sha = receipt['manifest_sha256']
            self.assertEqual(pre_exec_sha, manifest['manifest_sha256'])
            self.assertEqual(manifest_path.stat().st_mode & 0o077, 0)
            self.assertFalse(set(li._walk_keys(receipt)) & li.PRIVATE_KEYS)

            # Step 2 (honest adapter execution): emit honest pairs + identity sidecar.
            honest_export = li._make_promoted_honest(base_export)
            export_path = priv / 'work' / 'pairs.json'
            export_path.parent.mkdir(parents=True)
            export_path.write_text(json.dumps(honest_export))
            identities_path = priv / 'work' / 'identities.json'
            identities_path.write_text(json.dumps(sidecar))

            # Refuses verify --out outside .private/.
            code, refused_v = self._cli(
                'verify', '--manifest', str(manifest_path), '--export', str(export_path),
                '--out', str(root / 'public_out'),
            )
            self.assertEqual((code, refused_v['status']), (2, 'refused'))

            # Step 3 (post-execution verification of honest export): exit 0, writes private + public files.
            audit_dir = priv / 'audit'
            code, pub_honest = self._cli(
                'verify',
                '--manifest', str(manifest_path),
                '--export', str(export_path),
                '--identities', str(identities_path),
                '--expected-manifest-sha256', pre_exec_sha,
                '--require-identities',
                '--out', str(audit_dir),
            )
            self.assertEqual((code, pub_honest['status']), (0, 'pass'))
            self.assertTrue(pub_honest['pre_execution_freeze_verified'])
            written = sorted(p.name for p in audit_dir.iterdir())
            self.assertEqual(len(written), 2)
            self.assertTrue(any(n.startswith('integrity-public-') for n in written))
            self.assertTrue(any(n.startswith('integrity-report-') for n in written))
            for p in audit_dir.iterdir():
                self.assertEqual(p.stat().st_mode & 0o077, 0)

            # Step 4 (corrupt adapter tampers with manifest AND export together after freeze): exit 1!
            tampered_entries = li._clone(manifest['entries'])
            target_pw = (tampered_entries[0]['participant'], tampered_entries[0]['window'])
            for e in tampered_entries:
                if (e['participant'], e['window']) == target_pw:
                    e['label'] += 15.0
            tampered_manifest = li.freeze_manifest(tampered_entries, scope='fit-development-synthetic')
            manifest_path.write_text(json.dumps(tampered_manifest))

            tampered_export = li._clone(honest_export)
            for r in tampered_export['windows']:
                if (r['participant'], r['window']) == target_pw:
                    r['label'] += 15.0
                    if r['v04'] is not None:
                        r['v04'] += 15.0
                    if r['v07'] is not None:
                        r['v07'] += 15.0
            export_path.write_text(json.dumps(tampered_export))

            code, pub_corrupt = self._cli(
                'verify',
                '--manifest', str(manifest_path),
                '--export', str(export_path),
                '--identities', str(identities_path),
                '--expected-manifest-sha256', pre_exec_sha,
                '--require-identities',
                '--out', str(audit_dir),
            )
            self.assertEqual((code, pub_corrupt['status']), (1, 'fail'))
            self.assertFalse(pub_corrupt['pre_execution_freeze_verified'])
            self.assertEqual(pub_corrupt['counts']['label_mismatches'], 0)
            self.assertIn('manifest_freeze_mismatch', pub_corrupt['checks']['manifest_integrity']['trigger_codes'])

    def test_isolation_and_untouched_locks_and_ledger(self):
        text = (HERE / 'label_integrity.py').read_text()
        for forbidden in (
            'import pulse', 'import temporal_audit', 'import v07', 'import ratchet',
            'import coverage_audit', 'import numpy', 'import torch',
            'urllib', 'requests', 'socket', 'huggingface',
        ):
            self.assertNotIn(forbidden, text)

        # Verify all existing locks and the ratchet ledger remain completely intact.
        self.assertEqual(audit.load_lock()['id'], BASE_LOCK['id'])
        self.assertEqual(v07.load_lock()['id'], V07_LOCK['id'])
        sys.path.insert(0, str(REPO / 'ratchet'))
        import ratchet  # noqa: E402
        rlock = ratchet.load_lock()
        res = ratchet.verify(REPO, rlock, REPO / ratchet.LEDGER)
        self.assertEqual(res['verdict'], 'pass')
        self.assertEqual(res['problems'], [])


if __name__ == '__main__':
    unittest.main()
