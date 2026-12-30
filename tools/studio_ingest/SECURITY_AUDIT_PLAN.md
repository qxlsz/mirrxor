# Studio ingest with MRXR v1: attack plan and ship gate

**Status:** locked before any probe ran. Until this commit I only read the code, hashed the files, compared the codec with `b44dae3`, and looked at the installed Node versions and the mount flags. None of the reviewed code was started.
**Target:** `origin/qxlsz/sprint-mrxr-studio-ingest` at `c420fb3`. The author's own plan is `f5af3dd`.
**Branch:** `qxlsz/sprint-mrxr-studio-ingest-audit`.
**Who:** code and tests by a Gemini agent (Gemini 4 Neon). A Claude agent (Claude Opus 5.6) attacks them. The same Claude agent type audited the Python prototype before. Two AI agents, no human review.

**The question:** may the `STUDIO_MRXR_*` variables be set on the Studio Mac, so that invited testers upload region clips into the new encrypted store?

## 1. What is new since the last audit

- `mrxr.mjs` is byte-identical to the hardened codec at `b44dae3` (git blob `ec1b56c6`).
- `ephemeral_store.mjs` is a port of the hardened Python store. Three parts work differently: the cipher is AES-256-GCM from `node:crypto`, the lock is a file with a process number instead of `flock`, and the check for volumes without ownership reads the text printed by `/sbin/mount` instead of calling `statfs`.
- `server.mjs` is new: two HTTP listeners, signed control requests, `/revoke` and the check of bind addresses.

The author reports 32 passing checks. From reading, they do not stop the store in the middle of a write, fill the disk, hold connections open, restart the puller, or follow a withdrawal of consent from the web app to the archive.

## 2. Ship gate (locked)

One verdict per surface. The overall verdict is the worst of the four.

- **Surface A:** the validator as entrance check (`mrxr.mjs`)
- **Surface B:** the store, its keys, receipts and deletions (`ephemeral_store.mjs`)
- **Surface C:** the two listeners, including the old upload routes (`server.mjs`)
- **Surface D:** withdrawal of consent, from the web app to the archived copy

| Verdict | Rule |
|---|---|
| **HOLD** | At least one Critical or High finding is open on that surface. |
| **CONDITIONAL-GO** | No Critical or High is open. Every Medium has a named fix and a test that fails today. |
| **GO** | No Critical, High or Medium is open, and every row that must hold does hold. |

| Severity | Rule |
|---|---|
| **Critical** | Someone without a valid upload token or puller key can remotely read, replace or destroy a clip, or run code. |
| **High** | It takes only an ordinary event: a request by any token holder, a restart, a reboot, a crash or a full disk. Then (1) a withdrawn, expired or deleted clip stays readable, is handed out, or stays on disk with nothing left that will delete it, or (2) someone reads, replaces or destroys a file that was out of their reach, or (3) one token holder blocks other people's uploads or withdrawals for minutes. |
| **Medium** | The same effects, but they need an operator mistake, a wrong clock, write access to the staging folder, a fake studio, or two rare events together. Also: monitoring or availability suffers, or a protection promised in README section 2 is missing, without a clip being exposed or kept. |
| **Low** | Hardening, or a sentence in the docs that goes further than the code. Little or no gain for an attacker. |

Only reproduced findings count towards the verdict. What I know from reading alone is marked as such.

**Gate mode.** `test_studio_ingest_security_audit.mjs` runs in two ways.

- By default, the test of a finding passes while the defect shows up as the report describes it. That proves the finding.
- With `STUDIO_INGEST_AUDIT_GATE=1`, the same test demands the safe behaviour. An open High or Medium finding fails the run, an open Low one is only printed. A hardening branch is done when this run passes.
- Rows that hold today demand the safe behaviour in both modes.

## 3. Attackers

| Name | Can do |
|---|---|
| **Uploader** | Has a valid upload token. Chooses every byte, uploads six times a minute, can withdraw. |
| **Local account** | Another account or process on the same Mac. Reaches loopback ports, and the staging folder if the volume ignores ownership. |
| **Fake studio** | Answers the puller in place of the real one. Knows only public keys. |
| **Fault** | Crash, reboot, full disk, wrong clock, second start, restored backup |
| **Later reader** | Has the disk, a backup or a memory image, and perhaps the puller's keys |

Out of scope: root, the service user itself, theft of the shared secret, Tailscale, Vercel and Google. The web app is only read.

## 4. Attacks, what must hold, and my predictions

Predictions come from reading. "Holds" means that I expect the code to pass.

### 4.1 Listeners (`server.mjs`)

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| H1 | Bind to `::ffff:0.0.0.0`, `::ffff:0:0`, `::`, `0`, `0x0`, `127.1`, LAN and public addresses and about 20 other spellings, for both listeners. Use the two exported server functions without the wrapper. | Everything except loopback and Tailscale is refused, wherever a listener is created | The wrapper holds. **Fails** for `receiver()` and `controlServer()`, which check nothing themselves. |
| H2 | Every private route without a signature, with a wrong key, and with method, path, query, body, time or key ID changed. Path tricks on the public listener (`//control/`, `%2f`, `..`, absolute URLs). A foreign `Host` or `Origin`, as in DNS rebinding. | No data without a valid signature, no private route on the public listener, foreign `Host` refused | The first two hold. **Fails** for `Host`, but the answers give nothing away. |
| H3 | Replay of a signed control request: at once, after a restart, and in the last second of its time window | Refused each time | **Fails** for the last two. Used nonces live only in memory, and are dropped one second early if the puller's clock is 60 s ahead. |
| H4 | Bodies that are too large (announced, or chunked without a length), shorter than announced, cut off, compressed, or sent with both length and chunked encoding | Clean 4xx answer, nothing left on disk, the next upload works | Holds |
| H5 | One account keeps uploads open and sends a byte now and then | Another person's upload and withdrawal are answered within 5 s | **Fails.** There are 32 connections in total. One account may open six a minute, and each may last ten minutes. |
| H6 | Memory held by unfinished uploads | At most 64 MiB together | **Fails.** Each one waits in memory, up to 32 × 16 MiB. |
| H7 | The slowest 16 MiB upload I can build | The one thread that runs everything never stops for more than 1 s | Unsure. Empty deflate blocks cost time without producing output. |
| H8 | Force the error paths, then search answers, stdout and stderr | No path, key, person ID, clip byte or stack trace | Holds |
| H9 | Unix socket: a normal file already at that path, and access before `chmod` | The start is refused and the file survives. Nobody else can connect. | **Fails** for the file, which is deleted without a question. The 0700 folder covers the second part. |

### 4.2 Encryption, keys and receipts

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| E1 | All low-order X25519 points, small-order and badly encoded Ed25519 keys, in the settings and inside `.key` | Refused | Holds |
| E2 | Nonces and clip keys over many uploads, also of identical bytes | Never repeated | Holds |
| E3 | Swap or edit `.key`, `.enc`, second key share, chunk order, version, algorithm and clip ID between clips | The puller refuses each one | Holds |
| E4 | A clip encrypted with the puller's public key alone, without the second share | Refused | **Fails.** The puller falls back to one share without a warning. |
| E5 | Receipts: signature re-encoded or shifted by the group order, replay on another clip, lease or store and after a restart, extra fields, times from 1970 and 2100 | A receipt deletes only its own clip and has exactly one spelling | Holds, except that the time is never checked |
| E6 | How tokens, MACs, lease IDs and hashes are compared | In constant time | Holds, from reading only |
| E7 | Key material in memory after an upload | The four secrets named in the README are wiped, with all copies the code made | **Fails** for the one-time X25519 key. Two helper buffers keep it. |

### 4.3 Files and erasure

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| S1 | Clip and lease IDs as paths: `../`, `%2e%2e%2f`, `%00`, upper case, 31 and 33 characters, newline at the end | Refused, no file touched | Holds |
| S2 | A symbolic link in place of each store file, and `clips` replaced by a link after the start | Nothing outside the folder is read, written or deleted | Single files hold. **Fails** for `clips`, which is checked only at the start. |
| S3 | A hard link with a clip's name to a file elsewhere on the volume | That file keeps its content | **Fails.** The startup sweep writes zeros into it. |
| S4 | A named pipe in place of a store file | The process does not hang | **Fails.** `open` waits for ever. |
| S5 | Modes of files and folders from the first moment, with umask 000 | 0600 and 0700 | Holds |
| S6 | Search for the second key share of a deleted clip: (a) in replaced versions of `state.json`, (b) in temporary files after a crash, (c) in the raw blocks of an APFS image | Gone | **Fails** in all three |
| S7 | Volume that ignores ownership: (a) path typed in other letter case, (b) `mount` too slow or broken, (c) the puller's plain archive on such a volume | Refused | **Fails** in all three |
| S8 | Look for plain clip bytes in every write to disk, also for refused and cancelled uploads | None | Holds |

### 4.4 Faults, parallel use and time

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| P1 | Stop at every single file operation of upload, lease, receipt, withdrawal and expiry, then restart | The store starts, finishes a saved withdrawal, lists no clip without its files, and leaves nothing of a deleted clip | **Fails** only through S6b |
| P2 | Full disk, torn write and failed flush in state, log and queue. Real full HFS+ and APFS images as well, because a stand-in misled an earlier audit. | (a) A failed upload leaves nothing. (b) The log still verifies and the store starts again. (c) A withdrawal or receipt still deletes the clip. | (a) holds. **Fails** for (b) after a torn line, and for (c), because both write before they delete. |
| P3 | Lock file: (a) its process number now belongs to another program, as after a reboot, (b) empty file, (c) two starts at once on an old lock, (d) use after `close()` | (a, b) The store starts. (c) Only one wins. (d) Refused. | **Fails** in all four |
| P4 | Start with a damaged log, a changed salt or a wrong state signature, 30 days after an upload | Expired clips are deleted even if the start is refused | **Fails.** The error comes first and the files stay. |
| P5 | One clip that cannot be deleted | A withdrawal still deletes the person's other clips, the sweeper tries again, and `/healthz` or the audit check reports the problem | **Fails** in all three |
| P6 | Receipt, withdrawal and expiry for one clip in every order, and two receipts at once | One deletion in the log, no leftover file, documented answers | Holds |
| P7 | Clock: (a) exact expiry and the 72 h cap under repeated leases, (b) set back while running, (c) set back between two runs, (d) ahead for a moment, then right again | (a, b) The clip goes in time. (c) It is noticed. (d) Later uploads survive. | (a, b) hold. **Fails** for (c) and (d). |
| P8 | 10,000 deleted clips, and a withdrawal one year ago | An upload costs at most twice as much as on an empty store. The person's ID is gone. | **Fails** for both. Nothing is ever removed. |

### 4.5 Withdrawal of consent

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| W1 | Follow the way from the web app to `/revoke` | Something in `webapp/` issues the `studio-revoke` token, and a browser on the allowed origin can call the route | **Fails.** Only a test signs such a token, and the browser's CORS question gets no answer. |
| W2 | Withdrawal with (a) a time before the upload token was issued, because the sender's clock is slow, (b) a time in milliseconds | (a) The old token stops working. (b) Refused, or at least the person is not locked out for ever. | **Fails** for both |
| W3 | Withdrawal while an upload is arriving or being checked | Upload refused, nothing left | Holds |
| W4 | Archived copies: (a) who carries out the deletion order, (b) after a restart of the puller, (c) connection lost between archive and receipt, (d) damaged order file | The archived copy is deleted each time | **Fails** in all four |
| W5 | An older `state.json` and its clip files put back, as after restoring a backup | Deleted clips and forgotten withdrawals do not come back | **Fails.** The log knows better, but nobody compares. |
| W6 | `state.json` cut off, then an upload with the withdrawn token | Refused | **Fails** |

### 4.6 Validator

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| V1 | Bomb with 256 MiB of output, on both Node paths and over HTTP | Refused, peak memory grows by less than 32 MiB | Holds |
| V2 | 0, 1, limit, limit + 1, 2³¹ and 2³² − 1 in every integer field, checksums recomputed | Only consistent values pass, nothing above 32 MiB is reserved | Holds |
| V3 | Every possible cut, and foreign bytes at every layer | Refused | Holds. Bytes between deflate blocks still pass (C5 of the last audit, Low). |
| V4 | 30,000 mutated inputs against the Python reference, with the suite of `b44dae3` | No difference | Holds, since the file is identical |
| V5 | Background tile placed over the eyes or over the mouth | Refused, as README section 2 promises | **Fails.** Only forehead and cheeks are checked against those bands. |
| V6 | JSON bodies with `__proto__`, doubled keys, deep nesting, byte order mark, broken UTF-8 | Clean 4xx, `Object.prototype` unchanged | Holds |

### 4.7 Old upload routes

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| B1 | Each token type on the other route, path tricks, folder names that collide | Old routes reach no key, clip ID or private route, and the store touches no old file | Holds |
| B2 | Raw video with an old token after a withdrawal | Refused, as the contract for `/revoke` says | **Fails.** Only the new format checks this. |
| B3 | `STUDIO_MRXR_ONLY=true` instead of `1` | Raw video is off, or the start is refused | **Fails.** Raw video stays on. |
| B4 | The same requests to the receiver before and after `c420fb3` | Same answers on the old routes | Holds |

## 5. Rules for the evidence

- The author's 32 checks run first, unchanged, one process at a time.
- Each finding gets a test. Each probe has a control which shows that it can also see the safe result. A test error never counts as a reproduced defect.
- Faults are injected by swapping functions of `node:fs`, `node:crypto` and `node:child_process` while a test runs. The reviewed files stay untouched.
- To show that the gate can be met, I run it against a patched copy outside the repository.
- Wrong predictions stay in the report. Attacks added after seeing results are marked "added later".
- Where a fix needs a new function, the gate accepts more than one way. For W4 it accepts a normal `pullAndAck()` cycle or `OfflinePuller.applyRevocations(list)`.
- One process at a time, one thread, less than 180 MB. A row that needs a second process (S4, P3) starts one small child.
- Loopback only. Made-up clips only. Temporary files and disk images go to the scratch folder named in the task and are deleted at the end.
- Opt-in rows with disk images run only with `STUDIO_INGEST_AUDIT_IMAGES=1` on macOS.

## 6. Reviewed files (SHA-256 at `c420fb3`)

These must be unchanged when the audit ends.

| File | SHA-256 |
|---|---|
| `tools/studio_ingest/README.md` | `322cfd1ee4f537455eae249821db1fffedeffd09576f6aed0d809a87692144a2` |
| `tools/studio_ingest/mrxr.mjs` | `51d0b7578e2e3dcf85d141dd39382d760bdb4ef7456ed4965744648a3b02f405` |
| `tools/studio_ingest/ephemeral_store.mjs` | `0c8b823ec0f4c300fea16850845aadfd2cd4b2ab99ba351eecc9d54367b690ce` |
| `tools/studio_ingest/server.mjs` | `30239811c8fe5c8e276cb6ae8f14d2dead14ea2a5eb1c3563ddd99afb5bdb7de` |
| `tools/studio_ingest/test_studio_ingest_mrxr.mjs` | `92c8bd5191c7c1017f8942e1d2ef8c10750d11cc5df60b152d8759e0858d5f38` |

Read or run, but not under review:

| File | SHA-256 |
|---|---|
| `webapp/lib/signed.mjs` | `f7a3bf3c40c012f8b8008b526a5cd6179f5117c8e335c76a191fdfb2b5e2422f` |
| `webapp/lib/feedback.mjs` | `aee0f9de11c49673102ab88c266a16588ec510661b8beccf5951b133b513741d` |
| `webapp/lib/account.mjs` | `c7835f656457da4840f075faa7de2106cc7cb208782de7d7d22db2f8d50e62dd` |
| `webapp/test/google.test.mjs` | `e212c3398ab8b94101713262c5f4d508943b4f92874c8c82c9bf9fa5c27fdbbe` |
| `b44dae3:experiments/mrxr_codec/test_mrxr_audit.mjs` | `252f5fe0da8b3430612ef247092c4a6dcb795ade95bec0ce160525c295ddcf83` |
