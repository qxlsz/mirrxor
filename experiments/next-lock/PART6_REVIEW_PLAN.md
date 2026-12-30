# Independent Cross-Model Adversarial Review Plan — Next-Lock Part 6

**Reviewer:** Antigravity (`gemini-4-neon`), independent cross-model reviewer  
**Date:** 2026-12-29  
**Reviewed base commit:** `a3b2e23a171b55bb584b1333283c7c6431cb0514` (`origin/qxlsz/sprint-next-lock-part6`)  
**Review branch:** `qxlsz/sprint-next-lock-part6-review`  
**Status:** Preregistered BEFORE running Part 6 test suites or any adversarial probes.

---

## 1. Scope, Invariants & Reviewed File Hashes

This audit independently evaluates Next-lock Part 6 (`experiments/next-lock/6-hardening.patch` and `experiments/next-lock/test_sixth.py`), which claims to eliminate 21/21 cross-model defects from Part 5 plus 14 adjacent defects while keeping Parts 1–5, older test suites, the active ratchet, locks, evidence, and ledger untouched.

### Reviewed File SHA-256 Pins (at `a3b2e23a171b55bb584b1333283c7c6431cb0514`)

| File | SHA-256 |
|---|---|
| `experiments/next-lock/1-proposed.patch` | `bec3958f5c5966c8ee885ad7313aa5e82cf08040b9d030c4cbf754d11bfe15dd` |
| `experiments/next-lock/2-five-additions.patch` | `fdc88da59930bc898bb112f6077830eac3e0258989a1eec760fbd6a273fdf2e9` |
| `experiments/next-lock/3-witnessed-runs.patch` | `2f70b2beff1568c9fa13a69f07a51c19bd5d9517086370b7e81a02da27d1ef4a` |
| `experiments/next-lock/4-ledger-anchor.patch` | `bc1f32a095b61efb7563fa639a6615d7c7f1bb246bf67069b113b2f7e2e717b9` |
| `experiments/next-lock/5-own-work.patch` | `0c43c8b0dec1de2442b85a663472c0b69d3915b5a8154bbdba95ff268f33c82f` |
| `experiments/next-lock/6-hardening.patch` | `581665a2c10127f4858cfa8d8141318bc6833437cf889eabbae381c473e04f98` |
| `experiments/next-lock/README.md` | `94b78184f9387e9d3d1ce7a6903b782bdd1be578b2b6ecf004cefd1248c112ba` |
| `experiments/next-lock/test_series.py` | `5f7743362eb6ee6c369cf98cdf1225e044a868161cdb66c074d57969fe81c0a9` |
| `experiments/next-lock/test_review.py` | `c081c1fc1c56be925b9b5d60142c176f86334e3cd936b945b4769196c28cc021` |
| `experiments/next-lock/test_fifth.py` | `e84517839c35a313d351fde36ca561e1a740f2180f2c3ab0eca73193138f3456` |
| `experiments/next-lock/test_part5_review.py` | `a3f23150c2f73ee839512769718a824afc18b6552ed0acb7bbbfa38efa828870` |
| `experiments/next-lock/test_sixth.py` | `1f5c1632bb544aee56ad74f0b63cf05bfbdd687a2303162701d4150c7cc161ec` |
| `ratchet/ratchet.py` | `92fb2bf195c954a45d4dd672763bcb3197d011dc5949776bb12c5828e821b78f` |
| `ratchet/relock.sh` | `c87e762684d5286933f8704f9e05f19759e81d93bfdc2efba5dc4dcb8aa9526c` |
| `ratchet/ratchet.sha256` | `9a56a409114289e43703d7e7f75978d1dd430e3c9a5cc49793799cb0da070043` |
| `ratchet/test_next_lock.py` | `ec0551771ec5e746bc18aa778d0d553c281e89d24fe8cf98784f8bc65d79ac31` |

### Hard Operational Bounds
- **Read-only on reviewed files:** Zero bytes modified in any Part 1–6 patch, older test file, `README.md`, `ratchet/`, `temporal_audit/`, evidence, or ledger.
- **Disposable synthetic copies only:** All execution runs in throwaway copies of `657ffef4210ce79bab00732a2bb13932f85eac49` with synthetic rows under `TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/part6-review`.
- **Single-process politeness:** Strictly one single-threaded process at a time (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), compact RSS (<200 MB), external caches only, full `$TMPDIR` cleanup before completion.
- **Local Python interpreters discovered:**
  - `/usr/bin/python3` (`Python 3.9.6`)
  - `/opt/homebrew/bin/python3.12` (`Python 3.12.16`)
  - `/opt/homebrew/bin/python3.15` / `/opt/homebrew/bin/python3` (`Python 3.15.3`)
  (Note: Python 3.13 is not installed on this host; we will not install anything into home.)

---

## 2. Preregistered Attack Hypotheses & Verification Plan

Each vector targets Part 6's newly added defenses or their boundaries, derived from static audit of `6-hardening.patch` and `test_sixth.py` prior to execution.

| ID | Target Defense & Code | Attack Hypothesis & Prediction | Pass / Fail Criterion |
|---|---|---|---|
| **P1** | Baseline reproduction & cross-version compatibility (`test_sixth.py`, manual patched copy of `657ffef`) | Manual patched copy matches pinned `ratchet.py` SHA-256 (`6f194667…`) and lock ID (`a4d48a7c…`); 124 patched-copy tests (21 checks + 103 `test_ratchet.py`) and 12 `test_sixth.py` tests pass across Python `3.9.6`, `3.12.16`, and `3.15.3`, with peak RSS <200 MB. | Fail if any claimed test fails, silently skips unexpectedly, or diverges across Python versions. |
| **P2** | `scrubbed()` `PYTHONPATH` allowlist (`6-hardening.patch` lines 1022–1025) | `scrubbed()` keeps any `PYTHONPATH` entry `name` if `f'{path}/'.startswith(f'{os.path.realpath(os.path.join(source, name))}/')` for any committed file `path`. **Any ancestor directory of `source`** (e.g. `PYTHONPATH=..`, `source.parent`, or `/`) satisfies this prefix check while lying completely outside the git checkout invisible to `drift()`. Placing an untracked `helper.py`/`json.py` or `sitecustomize.py` in `source.parent` with `PYTHONPATH=..` hijacks an honest committed Python adapter, yielding **`eligible`**, `source_verified: true`, `adapter: ['adapter.py']`, and `verify: pass`. | **High defect** if an honest committed Python adapter records `eligible` with `source_verified: true`, committed `adapter`, and `verify: pass` via an untracked module in an ancestor `PYTHONPATH`. |
| **P3** | `scrubbed()` env scrubbing & `ratchet.py` startup `PYTHONPATH` strip (`6-hardening.patch` lines 46–54, 1013–1026) | **(P3a)** `scrubbed()` does not strip `PYTHONUSERBASE`; a `usercustomize.py` (or `.pth`) in `PYTHONUSERBASE` hijacks an honest committed Python adapter into false `eligible` with `source_verified: true` and `verify: pass`. **(P3b)** `scrubbed()` does not strip `BASH_ENV` (or `ENV`); running `bash honest.sh` with `BASH_ENV=/path/to/evil.sh` executes `evil.sh` before line 1 of `honest.sh`, producing false `eligible` with `adapter: ['honest.sh']` and `verify: pass`. **(P3c)** `sitecustomize.py` in `PYTHONPATH` (or `usercustomize.py` in `PYTHONUSERBASE`) executes inside `ratchet.py` itself BEFORE line 1 on **all** installed Python versions (`3.9.6`, `3.12.16`, `3.15.3`) — not only Python 3.9 as README suggests — allowing live tampering with `ratchet`/`v07` when invoked without `-I`/`-s`. | **High defect** if P3a or P3b yields false `eligible` on an honest committed adapter, or if P3c executes arbitrary code inside `ratchet.py` across Python 3.9/3.12/3.15 when Part 6 claims `PYTHONPATH` cannot run inside the ratchet. |
| **P4** | `unproven()` V8c rehearsal check (`6-hardening.patch` lines 1342–1356) vs `audit_stage()` nested layout (line 1293) | **(P4a)** `unproven()` globs `receipts_dir(root).glob('public-*.json')` (top-level `audit/` only), whereas Part 6's own `audit_stage()` writes `public-*.json` to `audit/trial-<id>/<mkdtemp>/public-*.json`. In a fresh worktree with a closed ledger containing an old candidate (`C_old`), an unrecorded rehearsal scored under Part 6 (e.g., interrupted before recording) leaves its `public-*.json` nested under `trial-*/<tmp>/`. `unproven()` sees `paths == []`, returns `0`, and a later trial `won` records **`eligible`** with `earlier_candidates: 1`, `earlier_closed: 1`, no `earlier_unproven`, and **`verify: pass`**! **(P4b)** Even when top-level `public-*.json` files exist, placing a copy of a recorded public report (`ratchet/evidence/lost.json`) as `audit/public-decoy.json` satisfies `proven == 1` without binding to the log's `outputs_sha256`/tag, excusing an unrelated rehearsal under `C_old`. | **High defect** if P4a lets an unrecorded Part 6 rehearsal under `C_old` pass `verify` despite its non-matching `public-*.json` existing in `.private/ratchet/audit/trial-*/*/`, or Medium if P4b excuses an unrelated rehearsal via decoy report. |
| **P5** | `committed()` command attribution (`6-hardening.patch` lines 1184–1198) | `committed()` classifies `argv[0]` as a script only if its first two bytes equal `b'#!'`. An untracked compiled executable (Mach-O binary, ignored by `drift()` because it is not a Python module) run as `./wrapper honest.sh` has `script == False` and `argv[1]` in `files`, ignores `honest.sh`, outputs `better` rows, and records **`eligible`**, `source_verified: true`, **`adapter: ['honest.sh']`**, and **`verify: pass`**. | **Medium–High defect** if an untracked binary wrapper spoofs `adapter: ['honest.sh']` with `source_verified: true`, `eligible`, and `verify: pass`. |
| **P6** | Git plumbing & env-var isolation in `drift()`, `files_of()`, `verify(anchor=...)` (`6-hardening.patch` lines 944, 1140–1181) | **(P6a)** `verify --anchor <rev>` invokes `git -C <root> show <rev>:ratchet/ledger-2.jsonl` without `--no-replace-objects` or stripping `GIT_DIR`/`GIT_ALTERNATE_OBJECT_DIRECTORIES`; `git replace` on the anchor commit or `GIT_DIR` in env spoofs the anchor check so a rewritten ledger passes `verify --anchor`. **(P6b)** `drift()` inherits `GIT_CONFIG_COUNT`/`GIT_CONFIG_PARAMETERS`/`GIT_CONFIG_GLOBAL`/`GIT_DIR`/`GIT_WORK_TREE`; test whether env-injected git config (e.g. `core.attributesFile` + clean filter, or `GIT_DIR` pointing at a clean repo while `top` still prefixes `source`) lets a dirty checkout pass `drift()`. **(P6c)** `importable()` with `--untracked-files=normal` ignores untracked directories without `__init__.*`; test whether an untracked PEP 420 namespace package or nested module under an untracked folder can be imported by a committed adapter while `drift()` passes. | **High defect** if P6a spoofs `verify --anchor` (via repo-local `git replace` or env `GIT_DIR`) or if P6b/P6c lets modified/untracked code pass `drift()` with `source_verified: true` and `eligible`. |
| **P7** | `whole()`, `verify()`, `genesis()`, and `pairs()` schema/malformed-input hardening (`6-hardening.patch` lines 727–766, 879–952, 1262–1274) | **(P7a)** `whole()` allows negative integers for `earlier_unproven` (e.g. `-10`), causing `verify()` to compute `others = ... - (-10)` and excuse arbitrary unrecorded candidates while `outcome()` recomputation passes (`verdict: pass`). **(P7b)** `verify()` accepts hand-sealed `review` entries with empty/whitespace `reviewer` (`""`, `"   "`), missing/invalid `note_sha256`, or extra fields (and `advance` with `prior_candidates`), violating "`verify` accepts only what `review` could have written". **(P7c)** `whole()` omits `ratchet_lock` checks on `genesis`/`advance`, causing `genesis(lock, past)` to raise unhandled `KeyError` on a malformed closed ledger; `ratchet.py pairs` raises unhandled `IndexError` when `--out` is the last argument. | **High** if P7a excuses unrecorded candidates in `verify()`; **Medium** for P7b verification drift; **Low** for P7c unhandled crashes instead of `Refusal`. |
| **P8** | Symlink, path-canonicalization, and filesystem boundaries in `beside()`, `find_trial()`, `store()`, `audit_stage()`, and `alike()` (`6-hardening.patch` lines 230–280, 851–870, 1291) | **(P8a)** `beside()` does not check whether `ratchet/evidence` itself is a symlink outside `root` (passing `verify` when recorded outcomes have `sha256: None`). **(P8b)** `find_trial()` checks `path.is_symlink()` on leaf manifests but not whether `ratchet/trials` is a symlink outside `root` (passing `verify`), and crashes with `IsADirectoryError` if a directory `ratchet/trials/x.json/` exists. **(P8c)** `audit_stage()` executes `own.mkdir(parents=True, exist_ok=True)` *before* checking whether `own.resolve()` escapes `.private`, creating a directory inside `ratchet/evidence/` if an adapter symlinks `.private/ratchet/audit -> ratchet/evidence`. **(P8d)** Probe `alike()` Unicode NFD/NFC/casefold edge cases and `record` with non-`.json` paths vs `beside()`. | **Medium** for P8a/P8b symlink escape passing `verify` or DoS crash; **Low** for P8c pre-refusal dir leak / P8d boundary drift. |
| **P9** | Subprocess / process-group / signal (`SIGTERM`, `setsid`) / `audit_stage()` TOCTOU (`6-hardening.patch` lines 95–96, 1221–1328) | **(P9a)** Probe `SIGTERM` on `ratchet.py` during `train`/`eval`: verify whether adapter continues running and whether `keeper` holds claims; probe a `setsid` background mutator attempting to swap `work/pairs.json` or `work/checkpoints/*` during `audit_stage()` to test whether Part 6's `pairs()` copy + `declared == before` holds even when process-group tracking is escaped. **(P9b)** Probe `work/pairs.json` as FIFO/symlink and verify behavior when `audit_stage()` stores `target` despite `rows_frozen=False` (`len(logged) != 1`) or `checkpoints_frozen=False` (`declared != before`). | **High** if a `setsid` mutator or TOCTOU race achieves false `eligible` with `verify: pass`; **Medium/Low** for claim/signal leaks beyond documented limits. |
| **P10** | `test_sixth.py` assertion & mutation audit | Verify whether any test in `test_sixth.py` skips silently, whether `ThreadPoolExecutor` monkeypatching weakens concurrency tests, and check whether our confirmed defects bypass all 74 mutations in `NEEDED` and all 103 tests in `test_ratchet.py`. | Document exact coverage gaps honestly. |

---

## 3. Verdict Thresholds (Locked Before Execution)

- **HOLD:** Any reproducible **High** or **Critical** bypass of lock integrity, audit/source/env verification, ledger/rehearsal verification (`verify`, `unproven`, `--anchor`), or trial isolation (e.g., yielding a false `eligible` with `verify: pass`, hiding unrecorded candidate scorings from `verify`, or spoofing `verify --anchor`), OR any reproduction failure of Part 6's claimed test counts across installed local Python versions.
- **CONDITIONAL-GO:** Zero High/Critical bypasses and 100% clean reproduction of Part 6's test suites; only Medium/Low boundary, attribution, or crash-handling defects that do not compromise lock/ledger soundness or require a third ledger.
- **GO:** 100% clean reproduction of Part 6's test suites across all installed local Python versions AND zero High or Medium defects reproduced beyond Part 6's explicitly documented threat-model limits.
