# MRXR v1 Hardening Plan (Preregistration)

**Status:** Locked before any code edits  
**Base:** `origin/qxlsz/sprint-mrxr-security-audit` (`ff82b4e`)  
**Target Branch:** `qxlsz/sprint-mrxr-hardening`  
**Scope:** Isolated strictly to `experiments/mrxr_codec/` (`mrxr.mjs`, `mrxr.py`, `ephemeral_store.py`, baseline tests in `test_ephemeral_store.py`, and `README.md`). Zero modifications to `test_mrxr_audit.py`, `test_mrxr_audit.mjs`, or production directories (`tools/studio_ingest/`, `webapp/`, `mac_app/`).

---

## 1. Objective & Ship Gate

Resolve every High (13) and Medium (24) finding documented in [AUDIT_REPORT.md](AUDIT_REPORT.md) (plus low-risk Low findings where clean and zero-regression) without weakening any audit assertion, so that:

1. All **28 / 28 baseline tests** pass (`test_mrxr_js.mjs`, `test_mrxr_py.py`, `test_ephemeral_store.py`, `test_cross_language.py`).
2. All **64 / 64 adversarial audit tests** pass under `MRXR_AUDIT_GATE=1` (`54` Python tests in `test_mrxr_audit.py` + `10` Node tests in `test_mrxr_audit.mjs`, including full `MRXR_AUDIT_FUZZ_BATCHES=20` parity verification).
3. All suites run single-threaded, serially, with caches/temp under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp` and peak memory `< 200 MiB`.

---

## 2. Finding-by-Finding Fix Plan

### 2.1 Container Codec & Validator Parity (`mrxr.mjs`, `mrxr.py`)

| Findings | Root Cause | Concrete Fix |
|---|---|---|
| **C4 (High)** | Node `zlib.inflateRawSync` ignores trailing bytes after deflate EOF. | Call `zlib.inflateRawSync(input, { maxOutputLength: expectedLen, info: true })` and throw `MrxrError('CORRUPT_DEFLATE', ...)` whenever `engine.bytesWritten !== input.byteLength`. |
| **C8b (Medium)** | `evaluateRoiHygiene` in `mrxr.mjs` does not validate rect shape/types; `NaN`/empty/string inputs evaluate comparisons to `false` and return `ok: true`. | Require 4 rects of 4 finite integers `[x, y, w, h]` in `0..65535` with `w > 0`, `h > 0`, `x + w <= 65535`, `y + h <= 65535` before geometric checks. |
| **C8a (Medium)** | Neither `mrxr.mjs` nor `mrxr.py` invokes ROI geometry hygiene during encode/validate/decode. | Enforce identical IEEE-754 normalized ROI geometry bounds (periocular, oral, nasal bridge, and `bg_ref` non-overlap) inside `validateTelemetryEntry` (`mrxr.mjs`) and `_validate_telemetry` (`mrxr.py`), covering encode, validate, and decode with 100% JS↔Python parity. |
| **C10 (Low)** | `encode_mrxr` divides by `keyframe_interval` before range validation. | Validate `1 <= keyframe_interval <= MAX_KEYFRAME_INTERVAL` before computing `chunk_count` so `interval=0` raises `MrxrError('INVALID_KEYFRAME_INTERVAL')`. |

### 2.2 Filesystem Containment & Strict ID Allowlist (`ephemeral_store.py`)

| Findings | Root Cause | Concrete Fix |
|---|---|---|
| **F1b, F1c (High)** | IDs loaded from `state.json` or returned by receiver to `OfflinePuller` were trusted in path joins. | Enforce strict canonical regex `^[0-9a-f]{32}$` on every `ingestId` across API calls, `_clip_paths()`, `state.json` load, and `OfflinePuller.decrypt_and_verify()` / `pull_and_ack()`. |
| **F1d (High)** | `OfflinePuller` overwrote existing `<cid>.mrxr` via `os.replace`. | Write archived clips exclusively (`_write_exclusive`: unique `.part` with `O_CREAT \| O_EXCL \| O_NOFOLLOW` + atomic `os.link` that fails on `EEXIST`), refusing overwrite of existing archived clips. |
| **F2a, F2b (High)** | `_shred_and_unlink` used `open(path, "r+b")` (follows symlinks) and `_write_atomic` used predictable `<name>.part` without `O_EXCL \| O_NOFOLLOW`. | Use `os.lstat` + `S_ISREG` + `os.open(..., O_WRONLY \| O_NOFOLLOW)` with `(st_dev, st_ino)` check in `_shred_and_unlink`; use randomized temp filenames `.{hex}.{name}.part` opened with `O_WRONLY \| O_CREAT \| O_EXCL \| O_NOFOLLOW` in `_write_atomic`. |
| **F2c (High), F2d (Medium)** | Store accepted symlinked or pre-existing non-empty `clips/` and swept arbitrary filenames. | Reject symlinked `root`/`clips`; require store marker `.mrxr_store` or empty `clips/` on first init; restrict startup sweep strictly to regular files matching store-owned patterns (`^[0-9a-f]{32}\.(enc\|key)(\.part)?$` and store `.part` temps). |
| **F3 (Medium)** | First `OSError` during expiry aborted the sweep and broke all subsequent store calls. | Catch per-clip `OSError` during `sweep_expired()`, continue deleting remaining expired clips, and report `deleteFailures` without poisoning other clips. |

### 2.3 Single-Writer Concurrency, Revocation Races & Crash Durability (`ephemeral_store.py`)

| Findings | Root Cause | Concrete Fix |
|---|---|---|
| **X4a (High), X4b–d (Medium)** | No cross-process/instance lock on the staging directory. | Acquire non-blocking BSD `fcntl.flock(LOCK_EX \| LOCK_NB)` on `<root>/.store.lock` (`O_RDWR \| O_CREAT \| O_NOFOLLOW`) in `__init__`; release idempotently in `close()` / `__del__` / context manager. Serialize intra-process operations with `threading.RLock`. |
| **R2 (High)** | Revocation checked only at start of `stage_clip`, before validation/encryption. | Re-check `revokedSubAt` under lock immediately before committing `state.json`; if revoked mid-upload, shred/unlink staged files and raise `RevokedError`. |
| **R3a (High)** | `OfflinePuller.pull_and_ack` left archived `.mrxr` on disk when `ack_delete` returned `410 Gone`. | On `GoneError` from `ack_delete`, immediately shred and unlink the newly written archive file and `fsync` the archive directory before propagating the error. |
| **R3b (High)** | Deletion order contained raw `subHash` while lease/archive carried no subject reference. | Emit salted zero-PII `subRef = HMAC(audit_salt, sub_hash)[:32]` in `lease_next()`, `pull_clip()`, and `pending_archive_revocations.json` (removing raw `subHash` from revocation orders). Update `test_g5_6` accordingly. |
| **R1b (Medium), R1c (Low)** | `revoke()` defaulted `revoked_at` to local clock; `stage_clip` accepted `NaN` `token_iat`. | Require explicit finite `revoked_at` in `revoke()`; reject non-finite `token_iat` in `stage_clip()`. |
| **R4 (Medium)** | `revoke(..., ingest_id=...)` queued deletion order without verifying clip ownership. | Verify clip exists and `subRef` matches caller's `sub_hash` before modifying state or writing `pending_archive_revocations.json`. |
| **X1a (High), X1b (Medium)** | `revoke` wrote archive order last; crashed deletes left clips listed without files or lost receipt idempotency. | Write `pending_archive_revocations.json` before `state.json` in `revoke()`, replay active revocations in `recover_on_startup()`, persist `state="NUKING"` with `pendingReason`/`pendingReceiptHash` before unlinking files in `ack_delete`, and finalize `NUKING` or missing-file entries on startup. |

### 2.4 Full Disk, Truncated State/Log, Time & Queue Resilience (`ephemeral_store.py`)

| Findings | Root Cause | Concrete Fix |
|---|---|---|
| **X2a, X2b (Medium), X2c (Low)** | Failed `_save_state()` left staged clip in memory and on disk; failed `_append_audit()` incremented `_audit_seq` anyway; single `os.write` ignored short writes. | Roll back `self._state["clips"]` and unlink clip files on `_save_state()` / `_append_audit()` failure; advance `_audit_seq` and `_audit_last_hash` only after `os.write` + `os.fsync` succeed; loop all writes via `_write_all()`. |
| **X3 (Medium)** | Truncated `audit.ndjson` or `state.json` prevented startup and left expired clips behind. | Drop incomplete trailing line in `audit.ndjson` on load; if `state.json` is unreadable/truncated JSON, purge all store-owned staged files in `clips/` and recover cleanly. |
| **T2, T3a, T4 (Medium), T3b (Low)** | `NaN` TTL bypassed bounds; clock rollback undetected; no startup sweep; shorter TTL ignored staged clips. | Require finite `0 < ttl_sec <= MAX_TTL_SEC` and `0 < lease_ttl_sec <= 3600`; persist monotonic `lastClockSeen` and nuke all staged/leased clips on rollback (`now < lastClockSeen - 5.0`); enforce `min(rec.expiresAt, rec.stagedAt + self.ttl_sec)`; sweep expired clips inside `__init__()`. |
| **Q1a (Medium), Q1b (Low)** | Single subject could exhaust all staging slots; no free-disk check. | Add `max_clips_per_sub` quota (default `max(1, min(10, max_staged_clips // 4))`) and verify free disk space via `shutil.disk_usage` before staging. |
| **Q2 (Medium)** | Unopenable clip stayed at front of FIFO queue forever. | Track `leaseAttempts` and `lastLeasedAt`, sorting `lease_next()` candidates by `(leaseAttempts, lastLeasedAt, stagedAt)` so failing clips move to the back; finalize clips whose files are missing. |

### 2.5 Keys, Authenticated State, Audit Integrity, `noowners` & Split-Key `K5b` (`ephemeral_store.py`, `README.md`)

| Findings | Root Cause | Concrete Fix |
|---|---|---|
| **K2a, K2b (Medium)** | `state.json` was unauthenticated, allowing subject reassignment or forged clip injection; consent scope unrecorded. | Authenticate `state.json` with `stateMac` (`HMAC-SHA256` keyed via `HKDF(audit_salt, "state-mac")`), failing closed (`STATE_TAMPERED`) on mismatch; record `consentScope` per clip. |
| **K4b (Medium), K4a, K4c (Low)** | Small-order Ed25519 keys accepted; non-canonical base64url sigs accepted; malformed receipt types raised raw errors. | Reject non-canonical and small-order Ed25519 public keys (`8*A == identity`) and low-order X25519 keys at startup and verification; enforce strict canonical base64url for `sig` and strict type/ASCII checks on all receipt fields. |
| **L1, L2 (Medium)** | `audit.ndjson` lacked external tail anchor, keyed MAC, and duplicate-key rejection; missing `audit_salt` broke refs across restarts. | Require `audit_salt` (`>= 16` bytes) at startup; reject duplicate JSON keys in `verify_audit_log()`; add keyed `lineMac` to each audit line and anchor `(auditSeq, auditLastHash)` in authenticated `state.json`, verified via `store.verify_audit()`. |
| **N1 (High)** | Store silently started on macOS `noowners` volumes where `0700` provides no multi-user isolation. | Detect `MNT_IGNORE_OWNERSHIP` (`0x00200000`) via macOS `statfs` before creating files; refuse startup by default (`allow_ignored_ownership: bool = False`) with a clear `ConfigError` explaining the OS isolation gap. |
| **K5b (Medium)** | `.key` + `.enc` copies alone could still be opened after deletion using the puller's long-lived X25519 key. | Implement 2-of-2 split-key DEK derivation (`DEK = HKDF(puller_share \|\| shred_share)`): `puller_share` is wrapped to `puller_x25519_pub` in `<cid>.key` while `shred_share` is AEAD-sealed in `state.json` under `HKDF(audit_salt, "shred-share")` and wiped on nuke (handed over X25519-wrapped during `pull_clip`). Document honestly that while `.key`+`.enc` copies alone become undecryptable after deletion and zero-knowledge staging holds, full-volume snapshots capturing both `state.json` and `clips/` still require Time Machine / snapshot exclusion or per-clip puller key rotation for snapshot-proof forward secrecy. |

---

## 3. Baseline Test Updates Required by Audit Findings

Per [AUDIT_REPORT.md](AUDIT_REPORT.md) Section 7, only `test_ephemeral_store.py` (baseline suite, NOT the adversarial audit suites) requires targeted alignment with the stricter security contract:
1. `_make_env`: pass explicit `audit_salt` (now mandatory per L2), `allow_ignored_ownership=True` (for `/Volumes/bujji1` `noowners` scratch runs), and `addCleanup(store.close)` (for X4 folder lock).
2. `test_g5_6`: assert salted `subRef` (and absence of raw `subHash`) in `pending_archive_revocations.json` (R3b).
3. `test_g5_7`: use canonical 32-hex filenames for simulated orphan `.enc`/`.part` crash debris (F2c/F2d).
