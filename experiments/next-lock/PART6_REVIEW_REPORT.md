# Independent Cross-Model Adversarial Review Report — Next-Lock Part 6

**Reviewer:** Antigravity (`gemini-4-neon`), independent cross-model reviewer  
**Date:** 2026-12-29  
**Reviewed base commit:** `a3b2e23a171b55bb584b1333283c7c6431cb0514` (`origin/qxlsz/sprint-next-lock-part6`)  
**Preregistration commit:** `ea2bae5efbe85feb99197f81c740e8ad65478487` (`experiments/next-lock/PART6_REVIEW_PLAN.md`)  
**Reproducible test suite:** `experiments/next-lock/test_part6_review.py` (27 tests: 19 `@known_defect` reproductions + 8 holding-defense verifications)

---

## Executive Verdict: **HOLD**

**Do not cut the next ratchet lock (`ledger-2.jsonl`) on Part 6 as-is.**

Part 6 is a genuine, high-craft hardening step: every single test count claimed in `README.md` reproduces cleanly across Python `3.9.6`, `3.12.16`, and `3.15.3` (21/21 Part 5 defects closed, 14/14 neighbours closed, 124/124 patched-copy tests passing, 74/74 mutation checks passing, peak RSS ≤ 45.0 MB). However, independent cross-model red-teaming against Part 6's newly added defenses reproduced **19 confirmed defects** (all 19 reproducing deterministically across Python `3.9.6`, `3.12.16`, and `3.15.3`), including **9 High-severity bypasses** that violate our preregistered **HOLD** thresholds:

- **Committed adapter hijacking to false `eligible` + `source_verified: true` + `verify: pass`** via:
  - `PYTHONPATH=..` (ancestor-directory prefix bug in `scrubbed()`),
  - `PYTHONUSERBASE` (`usercustomize.py`, unstripped by `scrubbed()`),
  - `BASH_ENV` (shell startup hook, unstripped by `scrubbed()`), and
  - `GIT_CONFIG_COUNT` clean-filter injection in `drift()` (hiding dirty tracked files without touching `.git/config`).
- **Pre-line-1 code execution inside `ratchet.py` itself** via `sitecustomize.py` in `PYTHONPATH` across **all three** Python versions (`3.9.6`, `3.12.16`, `3.15.3` — not only Python 3.9 as documented in `README.md`).
- **Unrecorded rehearsal bypass of `unproven()` (V8c)** in Part 6's own nested audit directory layout (`audit/trial-*/*/public-*.json`), letting an unrecorded Part 6 rehearsal under a closed-ledger commit pass `verify()`.
- **Git anchor spoofing in `verify --anchor`** via repo-local `git replace` (missing `--no-replace-objects`) or environment `GIT_DIR`, letting a rewritten ledger pass `verify --anchor`.
- **Negative `earlier_unproven` ledger credit** in `whole()` / `verify()`, where `earlier_unproven: -5` passes `whole()` and `outcome()` recomputation and excuses 5 unrecorded candidates in `verify()`.

Because Part 4 can anchor only **one** closed ledger, cutting `ledger-2.jsonl` before fixing these blockers in a compact, targeted Part 7 would risk requiring a third ledger.

---

## 1. Independent Reproduction Table vs Part 6 Claims

All reviewed files (`1-..6-*.patch`, `README.md`, `test_{series,review,fifth,part5_review,sixth}.py`, `ratchet/*`, `temporal_audit/*`) remained byte-identical to `a3b2e23`. All runs executed strictly one single-threaded process at a time (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`) with `$TMPDIR` and all caches under `/Volumes/bujji1/delete_me_qxlsz/mirrxor`.

**Patched copy pins verified (`657ffef` + `[1-6]-*.patch` + `sh ratchet/relock.sh`):**
- `ratchet/ratchet.py` SHA-256: `6f194667208e5bbd196bf3f3248cf3f95a2d49693e23490d5d69a5c2893de2d9` (exact match to `CODE` in `test_sixth.py`)
- `ratchet/ratchet.sha256` SHA-256 / `ratchet.py lock`: `a4d48a7c10801ddb261f1fa024e7981e9122a6d107c53fd0e95fa133bfd17029` (exact match to `LOCK` in `test_sixth.py`)

| Suite & Exact Command | Python Version | Part 6 Claim | Observed Result | Exit | Wall Time | Peak RSS |
|---|---|---|---:|---:|---:|---:|
| Manual copy 124 tests (`(cd "$COPY" && <py> -m unittest discover -s ratchet)`) | `3.9.6` (`/usr/bin/python3`) | 124 pass (21 checks + 103 `test_ratchet`) | **124 pass**, lock `a4d48a7c…` | `0` | `68.29s` | `33.8 MB` (`35,422,208 B`) |
| Manual copy 124 tests (`(cd "$COPY" && <py> -m unittest discover -s ratchet)`) | `3.12.16` (`/opt/homebrew/bin/python3.12`) | 124 pass | **124 pass**, lock `a4d48a7c…` | `0` | `69.77s` | `41.6 MB` (`43,597,824 B`) |
| Manual copy 124 tests (`(cd "$COPY" && <py> -m unittest discover -s ratchet)`) | `3.15.3` (`/opt/homebrew/bin/python3.15`) | 124 pass | **124 pass**, lock `a4d48a7c…` | `0` | `75.39s` | `41.1 MB` (`43,089,920 B`) |
| Full `test_sixth.py` (`<py> -m unittest discover -s experiments/next-lock -p test_sixth.py -v`) | `3.12.16` | 12 pass (incl. 24+26+17+13 reviews, 14+14 neighbours, 74/74 mutations) | **12 pass** (0 skips) | `0` | `378.88s` | `45.0 MB` (`47,136,768 B`) |
| `test_sixth.py` core subset (`-k Unchanged -k test_the_21 -k Neighbours -v`) | `3.9.6` | 4 pass (24+24 review + 14+14 neighbours + pins) | **4 pass** (0 skips) | `0` | `39.08s` | `35.9 MB` (`37,650,432 B`) |
| `test_sixth.py` core subset (`-k Unchanged -k test_the_21 -k Neighbours -v`) | `3.15.3` | 4 pass | **4 pass** (0 skips) | `0` | `37.24s` | `41.9 MB` (`43,941,888 B`) |
| **New adversarial review suite** (`<py> -B -m unittest discover -s experiments/next-lock -p test_part6_review.py -v`) | `3.9.6` | — | **27 pass** (19 `@known_defect` + 8 holds) | `0` | `26.56s` | `39.2 MB` (`41,107,456 B`) |
| **New adversarial review suite** (`<py> -B -m unittest discover -s experiments/next-lock -p test_part6_review.py -v`) | `3.12.16` | — | **27 pass** (19 `@known_defect` + 8 holds) | `0` | `22.44s` | `40.2 MB` (`42,106,880 B`) |
| **New adversarial review suite** (`<py> -B -m unittest discover -s experiments/next-lock -p test_part6_review.py -v`) | `3.15.3` | — | **27 pass** (19 `@known_defect` + 8 holds) | `0` | `23.59s` | `41.7 MB` (`43,696,128 B`) |

*(Python 3.13 is not installed on this machine; per environment rules nothing was installed into `$HOME`.)*

---

## 2. Confirmed Vulnerabilities & Defects (19 Reproduced)

Every defect below is reproduced deterministically against a disposable 6-part copy (`lock a4d48a7c…`) on Python `3.9.6`, `3.12.16`, and `3.15.3` in `experiments/next-lock/test_part6_review.py`.

### High Severity (9)

| ID | Severity | `6-hardening.patch` Lines & Function | Summary & Minimal Reproducer (`test_part6_review.py`) |
|---|---|---|---|
| **P2** | **High** | `L498–L514` (`scrubbed`) | **`PYTHONPATH` ancestor-prefix bypass:** `scrubbed()` keeps a `PYTHONPATH` entry `name` if `f'{path}/'.startswith(f'{os.path.realpath(os.path.join(source, name))}/')` for any committed file `path`. Because any ancestor of `source` (e.g. `PYTHONPATH=..` or `source.parent`) is a prefix of every committed file in `source` while sitting outside the git checkout invisible to `drift()`, an untracked `json.py` (or `sitecustomize.py`) in `source.parent` hijacks an honest committed `adapter.py` into **`eligible`**, `source_verified: true`, `adapter: ['adapter.py']`, and `verify: pass`. Reproducer: `EnvAndStartup.test_p2_pythonpath_ancestor_of_source_cannot_hijack_adapter`. |
| **P3a** | **High** | `L498–L514` (`scrubbed`) | **Unstripped `PYTHONUSERBASE` hijack:** `scrubbed()` filters `PYTHONPATH` and sets `PYTHONPYCACHEPREFIX=/dev/null`, but passes `PYTHONUSERBASE` unchanged to the adapter. Placing `usercustomize.py` under `PYTHONUSERBASE` hijacks an honest committed `adapter.py` into **`eligible`**, `source_verified: true`, `adapter: ['adapter.py']`, and `verify: pass`. Reproducer: `EnvAndStartup.test_p3a_pythonuserbase_cannot_hijack_committed_python_adapter`. |
| **P3b** | **High** | `L498–L514` (`scrubbed`) | **Unstripped `BASH_ENV` hijack:** `scrubbed()` passes `BASH_ENV` (and `ENV`, `ZDOTDIR`, etc.) unchanged. Running an honest committed `bash adapter.sh` with `BASH_ENV=<evil.sh>` overrides `cp()` before line 1 of `adapter.sh`, yielding **`eligible`**, `source_verified: true`, `adapter: ['adapter.sh']`, and `verify: pass`. Reproducer: `EnvAndStartup.test_p3b_bash_env_cannot_hijack_committed_bash_adapter`. |
| **P3c** | **High** | `L62–L70` (top-level `sys.path` strip) | **`sitecustomize.py` in `PYTHONPATH` executes inside `ratchet.py` across Python 3.9, 3.12, and 3.15:** Python imports `site` (and `sitecustomize.py` from `PYTHONPATH`) before line 1 of `ratchet.py` executes. Contrary to N2 ("the ratchet runs nothing from `PYTHONPATH`") and `README.md`'s note suggesting only Python 3.9 is affected, `sitecustomize.py` executes inside `ratchet.py lock` on **all three** tested interpreters (`3.9.6`, `3.12.16`, `3.15.3`). Reproducer: `EnvAndStartup.test_p3c_sitecustomize_in_pythonpath_cannot_run_inside_ratchet`. |
| **P4a** | **High** | `L791–L807` (`unproven`) vs `L734` (`audit_stage`) | **Part 6's own nested audit layout breaks `unproven()` (V8c bypass):** `unproven()` searches only top-level `receipts_dir(root).glob('public-*.json')`, whereas Part 6's own `audit_stage()` writes `public-*.json` into `audit/trial-<id>/<mkdtemp>/public-*.json`. In a fresh worktree with a closed ledger containing an old candidate (`C_old`), an unrecorded Part 6 rehearsal citing `C_old` leaves its non-matching `public-*.json` nested under `trial-rehearsal/<tmp>/`. `unproven()` finds `paths == []` and returns `0`; the next trial `won` records **`eligible`** with `earlier_candidates: 1`, `earlier_closed: 1`, no `earlier_unproven`, and **`verify: pass`**. Reproducer: `RehearsalUnproven.test_p4a_unrecorded_part6_rehearsal_under_old_commit_is_caught`. |
| **P6a-replace** | **High** | `L454` (`verify` `--anchor`) | **`git replace` spoofs `verify --anchor`:** Part 6 added `--no-replace-objects` to `drift()` and `files_of()` (N12), but omitted it from `verify()`'s anchor check (`git -C <root> show <anchor>:ratchet/ledger-2.jsonl`). Rewriting `ledger-2.jsonl` to drop a recorded loss and running `git replace <anchor> <fake>` makes `verify --anchor <anchor>` return **`pass`**. Reproducer: `AttributionAndGitPlumbing.test_p6a_verify_anchor_cannot_be_spoofed_by_git_replace`. |
| **P6a-env** | **High** | `L454` (`verify` `--anchor`) | **`GIT_DIR` env var spoofs `verify --anchor`:** `verify --anchor` inherits `GIT_DIR` (and `GIT_OBJECT_DIRECTORY` / `GIT_ALTERNATE_OBJECT_DIRECTORIES`) from `os.environ`, overriding `-C <root>`. Setting `GIT_DIR=<fake/.git>` makes a rewritten ledger pass `verify --anchor HEAD`. Reproducer: `AttributionAndGitPlumbing.test_p6a_verify_anchor_cannot_be_spoofed_by_git_dir_env`. |
| **P6b** | **High** | `L552–L574` (`drift`) | **`GIT_CONFIG_COUNT` clean-filter injection hides dirty tracked source in `drift()`:** `drift()` copies full `os.environ` (`dict(os.environ, GIT_INDEX_FILE=...)`) and disables only `core.fsmonitor` and `core.hooksPath`. Injecting `GIT_CONFIG_COUNT=2` (`core.attributesFile` + `filter.*.clean`) via env hides an in-place edited `adapter.sh` without touching `.git/config` or `.gitattributes`, recording **`eligible`**, `source_verified: true`, `adapter: ['adapter.sh']`, and **`verify: pass`**. Reproducer: `AttributionAndGitPlumbing.test_p6b_git_config_env_cannot_hide_dirty_source_in_drift`. |
| **P7a** | **High** | `L292` (`whole`), `L411–L412` (`verify`) | **Negative `earlier_unproven` excuses arbitrary unrecorded candidates in `verify()`:** `whole()` checks `type(run.get(name, 0)) is int` without requiring `>= 0`. In `verify()`, `others = ... - entry.get('run', {}).get('earlier_unproven', 0)` subtracts a negative integer (`-5`), *adding* `+5` to `others`. Because `outcome()` preserves `entry['run']` unchanged during recomputation, a sealed ledger entry with `earlier_unproven: -5` excuses 5 unrecorded candidates and returns **`verify: pass`**. Reproducer: `LedgerAndSchema.test_p7a_negative_earlier_unproven_cannot_excuse_unrecorded_candidates`. |

### Medium Severity (6)

| ID | Severity | `6-hardening.patch` Lines & Function | Summary & Minimal Reproducer (`test_part6_review.py`) |
|---|---|---|---|
| **P4b** | **Medium** | `L791–L807` (`unproven`) | **Decoy `public-*.json` excuses unrelated rehearsal:** Copying the already-public tracked report (`ratchet/evidence/lost.json`) into `.private/ratchet/audit/public-decoy.json` satisfies `essence(report) in left` (`proven == 1`) without binding to the actual log entry's `outputs_sha256` or checkpoint tag, excusing an unrelated unrecorded rehearsal under `C_old` (`verify: pass`). Reproducer: `RehearsalUnproven.test_p4b_decoy_public_report_cannot_excuse_unrecorded_rehearsal`. |
| **P5** | **Medium** | `L609–L624` (`committed`) | **Untracked compiled binary spoofs `adapter` attribution:** `committed()` treats any `argv[0]` whose first two bytes are not `b'#!'` as a trusted interpreter executing `argv[1]`. An untracked compiled Mach-O binary (`./wrapper honest.sh`, ignored by `drift()` because it is not a Python module) ignores `honest.sh`, writes `better` rows, and records **`eligible`**, `source_verified: true`, **`adapter: ['honest.sh']`**, and `verify: pass`. Reproducer: `AttributionAndGitPlumbing.test_p5_untracked_compiled_binary_cannot_spoof_committed_adapter`. |
| **P6c** | **Medium** | `L541–L574` (`importable`, `drift`) | **Untracked PEP 420 namespace package bypasses `drift()`:** `git status --untracked-files=normal` collapses an untracked directory `extpkg/` (containing `extpkg/override.py`, no `__init__.py`) to `? extpkg/`, and `importable()` returns `False` because no `__init__.*` exists. Committed adapters importing an optional or third-party namespace package execute the untracked module with `source_verified: true`, **`eligible`**, and `verify: pass`. Reproducer: `AttributionAndGitPlumbing.test_p6c_untracked_namespace_package_cannot_shadow_or_inject_in_source`. |
| **P7b** | **Medium** | `L284–L286` (`whole`), `L430–L446` (`verify`) | **`verify()` accepts review/advance entries `review` could never write:** `verify()` passes a sealed `review` with whitespace-only `reviewer: "   "`, missing `note_sha256`, and arbitrary extra keys, plus an `advance` carrying injected `prior_candidates: 999` (stripped by `body_of()`). Reproducer: `LedgerAndSchema.test_p7b_verify_rejects_blank_reviewer_and_missing_note_sha256`. |
| **P8a** | **Medium** | `L360–L371` (`beside`) | **Symlinked `ratchet/evidence` root directory passes `verify()`:** `beside()` checks symlinks *inside* `ratchet/evidence`, never whether `ratchet/evidence` itself (or `ratchet`) is a symlink pointing outside `root`. When recorded outcomes have `sha256: None` (e.g. a training loss), replacing `ratchet/evidence` with a symlink to `/outside` returns `verify: pass`. Reproducer: `SymlinkAndPathBoundaries.test_p8a_symlinked_evidence_root_dir_is_flagged_by_verify`. |
| **P8b** | **Medium** | `L352–L356` (`find_trial`) | **Symlinked `ratchet/trials` root directory passes `verify()`:** `find_trial()` checks `not path.is_symlink()` on leaf `*.json` files, not whether `ratchet/trials` itself is a symlink to `/outside`. Moving `ratchet/trials` outside the repo and replacing it with a symlink still returns `verify: pass`. Reproducer: `SymlinkAndPathBoundaries.test_p8b_symlinked_trials_dir_is_flagged_by_verify`. |

### Low Severity (4)

| ID | Severity | `6-hardening.patch` Lines & Function | Summary & Minimal Reproducer (`test_part6_review.py`) |
|---|---|---|---|
| **P7c** | **Low** | `L284–L286` (`whole`) | **Malformed closed-ledger `genesis` crashes CLI with unhandled `KeyError`:** `whole()` omits checking `ratchet_lock` on `genesis` and `advance`. A closed ledger ending on a `genesis` entry lacking `ratchet_lock` crashes `ratchet.py status` with an unhandled Python `KeyError: 'ratchet_lock'` (exit 1) instead of `Refusal` (exit 2). Reproducer: `LedgerAndSchema.test_p7c_malformed_closed_ledger_genesis_does_not_crash`. |
| **P7d** | **Low** | `L691–L704` (`pairs`), `L870–L875` (`main`) | **Malformed `pairs` CLI args crash with unhandled `IndexError`:** `ratchet.py pairs - --out` (with `--out` as final arg) raises unhandled `IndexError: list index out of range` (exit 1) instead of `Refusal` (exit 2) because `main()` only catches `(Refusal, OSError, ValueError)`. Reproducer: `LedgerAndSchema.test_p7d_pairs_cli_missing_out_value_does_not_crash`. |
| **P8c** | **Low** | `L352–L356` (`find_trial`) | **Directory matching `ratchet/trials/*.json` breaks `verify()`:** `find_trial()` calls `path.read_bytes()` on every `glob('*.json')` match without checking `path.is_file()`. A directory `ratchet/trials/000.json/` causes `IsADirectoryError`, making `verify()` return `refused` even when the ledger is valid. Reproducer: `SymlinkAndPathBoundaries.test_p8c_subdir_named_dot_json_in_trials_does_not_break_verify`. |
| **P8d** | **Low** | `L731–L733` (`audit_stage`) | **Pre-check `own.mkdir()` leaks directory into `ratchet/evidence/`:** `audit_stage()` calls `own.mkdir(parents=True, exist_ok=True)` *before* verifying `(Path(root)/'.private').resolve() in own.resolve().parents`. If an adapter symlinks `.private/ratchet/audit -> ratchet/evidence`, `audit_stage()` refuses the audit as intended but first creates an empty `ratchet/evidence/trial-<id>` directory. Reproducer: `SymlinkAndPathBoundaries.test_p8d_audit_stage_mkdir_before_private_check`. |

---

## 3. Attacks That Part 6 Successfully Blocked (Honest Accounting)

All 8 holding-defense probes in `Part6DefensesThatHold` passed cleanly across Python `3.9.6`, `3.12.16`, and `3.15.3`, confirming that Part 6's core mechanisms genuinely work where designed:

1. **Audit module package & sibling shadowing (`Locked` loader + `sys.path[0]` strip):** Placing `temporal_audit/development/__init__.py` and `ratchet/json.py` has zero effect on `ratchet.py lock` (`test_hold_audit_package_and_stray_ratchet_module_shadowing_blocked`).
2. **Git index hiding & in-source `git replace` (`drift()`):** `--assume-unchanged`, `--skip-worktree`, and `git replace` on the trial commit in `--source` are all cleanly refused before training, leaving no `ledger-2.jsonl` (`test_hold_drift_blocks_assume_unchanged_skip_worktree_and_git_replace`).
3. **Deterministic `.part` symlink/hardlink hijack & non-replacing report storage (`store()`):** Randomized `.part` names with `O_CREAT | O_EXCL | O_NOFOLLOW` and `os.link(part, path)` for `replace=False` completely neutralize V3 (`test_hold_store_hardlink_blocks_part_symlink_and_existing_target`).
4. **Unicode NFC/NFD macOS evidence path collisions (`alike()`):** NFD vs NFC variants of `café.json` collide cleanly in `admit()`/`claimed()` and are refused (`test_hold_unicode_nfc_nfd_evidence_path_collision_blocked`).
5. **`SIGTERM` claim retention (`staged()` + `KEEPER`):** Although `SIGTERM` does not trigger `except BaseException:` to `killpg` the adapter (unlike `SIGINT`), `KEEPER` stays alive after `ratchet.py` dies and reliably blocks reuse of `--work` until the adapter exits (`test_hold_sigterm_retains_claims_via_keeper`).
6. **`setsid` concurrent mutator vs `pairs()` copy & checkpoint freeze (`audit_stage()` + `pairs()`):** Even when a background mutator escapes the process group via `os.setsid()` and continuously flips `work/pairs.json` between `copy` and `better` during `audit_stage()`, `pairs()`'s isolated copy + logged `pairs_sha256` prevents recording `eligible` with `copy`'s digest (`test_hold_setsid_mutator_cannot_achieve_eligible_with_copy_pairs_sha`).
7. **FIFO at `work/pairs.json`:** Checked via `(work/'pairs.json').is_file()` before `open()`, so `audit_stage()` never blocks indefinitely and records a clean loss (`test_hold_fifo_pairs_json_does_not_hang_and_records_loss`).
8. **Pre-refusal ledger creation (V5):** Refused `run` invocations (e.g., stray `.py` module in `source`) never create `ratchet/ledger-2.jsonl` (`test_hold_refused_run_creates_no_ledger_file`).

---

## 4. Audit of `test_sixth.py` (Assertions & Mutation Coverage Gaps)

- **No silent skips or mocked-out core paths:** Full `test_sixth.py` ran 12/12 with 0 skips on Python 3.12.16 (and 4/4 core subset with 0 skips on 3.9.6 and 3.15.3). Monkeypatching `ThreadPoolExecutor` to `pool(1)` in `CHILD` only serializes independent kill-step iterations in `test_review.py`/`test_fifth.py` and does not weaken concurrency tests.
- **Why all 19 confirmed defects slipped past `test_sixth.py`'s 74 mutations in `NEEDED`:**
  - `test_an_adapter_started_as_v09_was_is_eligible` tested `PYTHONPATH` filtering only with a *sibling* directory (`self.root/elsewhere`), never an *ancestor* (`..` / `source.parent`), missing **P2**.
  - `test_nothing_beside_a_locked_file_stands_in_for_it` and `test_n2` tested ordinary modules (`json`, `unicodedata`) in `PYTHONPATH`, never `sitecustomize.py` or `PYTHONUSERBASE` or `BASH_ENV`, missing **P3a–P3c**.
  - `Closed.test_a_log_line_is_an_old_candidate_only_with_its_recorded_report` wrote `public-*.json` directly into top-level `receipts_dir(root)`, never into Part 6's own nested `trial-*/*/public-*.json`, missing **P4a** (and never tested a decoy report copied from `ratchet/evidence/`, missing **P4b**).
  - `test_only_committed_files_that_run_are_named` tested only `#!` wrappers, never a compiled binary wrapper, missing **P5**.
  - `test_a_changed_file_cannot_hide_from_the_commit` tested `git replace` on `source`, never on `verify --anchor` or with `GIT_DIR`/`GIT_CONFIG_COUNT` in env, missing **P6a–P6b**.
  - `test_an_entry_without_what_the_ratchet_reads_is_refused` and `test_verify_accepts_only_what_a_review_writes` never tested negative `earlier_unproven`, blank `reviewer`, missing `note_sha256`, extra keys on `review`/`advance`, or missing `ratchet_lock` on `genesis`, missing **P7a–P7c**.
  - `test_evidence_behind_a_link_is_refused_and_a_link_is_no_report` never symlinked `ratchet/evidence` or `ratchet/trials` themselves, missing **P8a–P8b**.

---

## 5. Prioritized Fix Plan (Targeted Part 7) Before Cutting the Next Lock

Before cutting `ledger-2.jsonl` (ideally in a single coordinated cut alongside the `ce8ac16` reference manifest and `v0.11` smoothed-noise/shuffle negative controls):

### Priority 1 — Must-Fix Blockers (Close all 9 High defects)
1. **Fix `scrubbed()` `PYTHONPATH` ancestor check & env hook scrubbing (P2, P3a, P3b):**
   - Require every retained `PYTHONPATH` directory `d = os.path.realpath(os.path.join(source, name))` to lie **inside** the git checkout root `top` (`f'{d}/'.startswith(f'{top}/')`) **and** contain a committed file (`any(f'{p}/'.startswith(f'{d}/') for p in files)`).
   - Strip Python/shell execution-hook variables in `scrubbed()`: `PYTHONUSERBASE`, `PYTHONSTARTUP`, `PYTHONINSPECT`, `PYTHONHOME`, `PYTHONEXECUTABLE`, `PYTHONBREAKPOINT`, `BASH_ENV`, `ENV`, `CDPATH`, `ZDOTDIR`, `LD_PRELOAD`, `DYLD_INSERT_LIBRARIES`, plus `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_CONFIG_*`, `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES`.
2. **Harden `ratchet.py` startup & git invocations (P3c, P6a, P6b):**
   - For `ratchet.py` itself: document clearly that `sitecustomize.py`/`usercustomize.py` execute before line 1 on **all** Python versions (`3.9–3.15+`) unless launched with `python3 -I` (or ship a thin `#!/usr/bin/env -S python3 -I` / shell wrapper / self-re-exec check when `PYTHONPATH`/`PYTHONUSERBASE` is set without `sys.flags.isolated`).
   - In a shared helper for **every** `git` subprocess (`drift()`, `files_of()`, and `verify(..., anchor=...)`): pass `--no-replace-objects`, `-c core.fsmonitor=false`, `-c core.hooksPath=/dev/null`, `-c core.attributesFile=/dev/null`, and strip `GIT_DIR`, `GIT_WORK_TREE`, `GIT_COMMON_DIR`, `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES`, `GIT_CONFIG_GLOBAL`, `GIT_CONFIG_SYSTEM`, `GIT_CONFIG_PARAMETERS`, `GIT_CONFIG_COUNT`, `GIT_CONFIG_KEY_*`, `GIT_CONFIG_VALUE_*`, `GIT_CONFIG_NOSYSTEM=1` (while keeping `GIT_INDEX_FILE` only in `drift()`).
3. **Fix `unproven()` for Part 6's nested layout & bind reports to log entries (P4a, P4b):**
   - Search `receipts_dir(root).rglob('public-*.json')` (or both `public-*.json` and `trial-*/*/public-*.json`) rather than top-level `glob('public-*.json')` only, and exclude the current trial's own freshly written directory.
   - Better yet, bind each closed-ledger candidate check to the actual `earlier` log lines (e.g., match the `public-<tag>.json` created alongside the log entry or compare `tag(freeze)` / recorded `pairs_sha256` where available) so an unrelated decoy copy of public `lost.json` cannot excuse a different rehearsal.
4. **Enforce non-negative `earlier_closed`/`earlier_unproven` in `whole()` and `verify()` (P7a):**
   - In `whole()`, require `type(run.get(name, 0)) is int and run.get(name, 0) >= 0` for `name in EARLIER` (and `max(0, ...)` defensively in `verify()`).

### Priority 2 — Medium & Low Hardening (Clean up before cut)
5. **Tighten `committed()` (P5):** Do not treat arbitrary non-`#!` executables in `source` as trusted interpreters; allow `found[1:2]` attribution only when `os.path.basename(program)` is a known interpreter (`sh`, `bash`, `zsh`, `dash`, `python`, `python3`, `python3.*`) resolved from outside the checkout (or require `program` itself to be committed).
6. **Tighten `whole()` and `verify()` for `review`/`advance`/`genesis` (P7b, P7c, P7d):**
   - Require `ratchet_lock` (str) on `genesis` and `advance` in `whole()`.
   - In `verify()` for `review`, require `entry['reviewer'].strip() == entry['reviewer']` and `bool(entry['reviewer'].strip())`, valid 64-hex `note_sha256`, and exact key set matching what `_review()` writes; for `advance`, reject unexpected `prior_candidates`.
   - In `main()` for `pairs`, catch `IndexError` alongside `(Refusal, OSError, ValueError)` (or parse `--out` with `argparse`).
7. **Fix `beside()`, `find_trial()`, `importable()`, and `audit_stage()` boundaries (P6c, P8a–P8d):**
   - Check `linked(root, 'ratchet/evidence')` in `beside()` and `linked(root, 'ratchet/trials')` in `find_trial()`, and require `path.is_file()` before `path.read_bytes()` in `find_trial()`.
   - Check `(Path(root)/'.private').resolve() in own.resolve().parents` **before** calling `own.mkdir(parents=True, exist_ok=True)` in `audit_stage()`.
   - For P6c, consider checking `--untracked-files=all` (filtering out `.venv/`, `.private/`, `__pycache__/`) or scanning untracked identifier-named directories recursively for `.py`/`.so` files so PEP 420 namespace packages cannot hide untracked code inside `source`.
8. **Verification gate for Part 7:** Re-run `test_sixth.py` plus `test_part6_review.py` (which will automatically enforce all 19 `@known_defect` tests as ordinary pass-required tests once the lock ID changes from `a4d48a7c…`) across all local Python versions before cutting the lock alongside the `ce8ac16` reference manifest and `v0.11` smoothed-noise/shuffle negative controls.
