# MRXR v1 security and privacy audit: attack plan and ship gate

**Status:** locked before any probe ran. Only source reading, tool versions and mount flags were checked before this commit.
**Target:** `origin/qxlsz/sprint-mrxr-roi-codec` at `e82eaee`, folder `experiments/mrxr_codec/`.
**Branch:** `qxlsz/sprint-mrxr-security-audit`.
**Who:** the code was written by a Gemini agent (Gemini 4 Neon). A Claude agent (Claude Opus 5.6) attacks it. Two AI agents, no human review.

The question is whether the codec and the auto-nuke store may be wired into `tools/studio_ingest/`, `webapp/` and `mac_app/`. The codec's README currently says "GO".

## 1. Decision record

- **Claim and gap.** The README says that malformed clips fail closed "identically in JS and Python", that deleted clips are crypto-shredded, and that revocation reaches the offline archive. The 28 existing tests mostly try one corruption at a time, in one process, without crashes, links or a second user.
- **Closest rival.** The author's own suite (gates G1 to G5). If it is enough, my probes find nothing beyond it.
- **Value.** A defect found now costs one line. After wiring, it concerns skin video and pulse data of real testers.
- **Decisive evidence.** One reproducible probe per attack below, each with a control that shows the probe can also pass.
- **Bounds.** Audit only. Made-up clips only. No network probes, no real recordings, no change to the reviewed files. Stop when every row has been run once on Python 3.9 and once on a newer Python, or is listed as not tested.

## 2. Ship gate (locked)

One verdict per surface. The overall verdict is the worst of the three.

- **Surface A:** the encoder in `webapp/` and `mac_app/`
- **Surface B:** the decoder and validator as the entrance check in `tools/studio_ingest/`
- **Surface C:** the store and puller contract, to be ported into `tools/studio_ingest/`

| Verdict | Rule |
|---|---|
| **HOLD** | At least one Critical or High finding is open on that surface. |
| **CONDITIONAL-GO** | No Critical or High is open. Every Medium has a named fix and a test that fails today. |
| **GO** | No Critical, High or Medium is open, and every row that must hold does hold. |

| Severity | Rule |
|---|---|
| **Critical** | Someone without a valid upload token can remotely read, replace or destroy a clip, or run code. |
| **High** | (1) A clip outlives its expiry, revocation or deletion after an ordinary fault, restart or race, or is handed on after revocation. (2) A receipt, ID, file name or link destroys, replaces or exposes a clip, or a file outside the staging folder. (3) A pass criterion that the README reports as met (G1 to G5) is false in a way an uploader can trigger. |
| **Medium** | Needs an operator mistake or an unlikely fault, or breaks the audit trail or availability without exposing or keeping a clip. |
| **Low** | Hardening, or a sentence in the docs that the code does not support. |

Only reproduced findings count towards the verdict. Anything known from reading alone is reported as such.

## 3. Attackers

| ID | Who | Can do |
|---|---|---|
| A1 | Uploader with a valid token | Choose every byte of a clip, upload six times a minute, revoke |
| A2 | Another account or process on the same Mac | Read and write the staging folder if the volume ignores ownership |
| A3 | Compromised receiver | Choose everything the puller gets. Knows the public keys only. |
| A4 | Ordinary faults | Crash, power loss, full disk, restart, second process, wrong clock |
| A5 | Later reader | Holds a snapshot, backup or the disk itself |

Out of scope: root, the service user itself, theft of the puller's private keys, Tailscale, Vercel and browser capture. The live receiver is only read, to see whether it shares an assumption.

## 4. Attacks, what must hold, and my predictions

Predictions come from reading the source. "Holds" means that I expect the code to pass.

### 4.1 Container parsers (`mrxr.mjs`, `mrxr.py`)

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| C1 | Decompression bomb of about 1000:1 in one chunk (256 MiB and 1 GiB) against Node's default path, Node's web-stream path and Python | Rejected as a bomb. Peak memory grows by less than 32 MiB. | Holds on all three. In a browser, the standard lets one written chunk expand fully before the reader can cancel, so I expect no bound there. I will report the browser as not tested unless an installed engine fits the memory cap. |
| C2 | Every prefix of a small clip, one extra byte at the end, every single-bit flip | Rejected, or decoded to the same content. Both decoders agree. | Holds. A few unused bits in the last deflate byte can flip unnoticed. |
| C3 | 0, 1, limit, limit + 1, 2³¹ and 2³² − 1 in every integer field, checksums recomputed | Only consistent in-range values pass | Holds. Width, height and tile offsets are not in the file at all, so they cannot overflow. |
| C4 | Extra bytes after the end of a chunk's deflate stream, inside the declared chunk length | Rejected by both decoders | **Fails.** Node ignores the extra bytes, Python rejects them. |
| C5 | Extra bytes inside deflate itself: empty blocks that carry data in padding bits | A chunk larger than any honest encoder output is rejected | **Fails** in both. |
| C6 | Free bits in header, timestamps and compressor output | No wall-clock time or platform mark fits, as the README says | **Fails.** Minutes since 1970 are below the timestamp limit, the frame rate is not compared with the timestamps, and each compressor leaves its own pattern. |
| C7 | Forbidden words inside the clip's content | `scanForbiddenMetadata` reports them | **Fails.** It reads compressed bytes only. By chance it also flags about 1 in 70 honest clips of 10 MiB. |
| C8 | Malformed or full-face rectangles | Rejected by `evaluateRoiHygiene` and by the validators | **Fails.** Empty rectangles become NaN, every comparison is false, and the result is `ok: true`. No validator calls the check. |
| C9 | At least 10,000 mutated containers with recomputed checksums, and 20,000 raw deflate streams | Both decoders agree on accept or reject and on the content | C4 is the only kind of disagreement |
| C10 | Malformed input of any kind | Only `MrxrError` escapes | Holds for the decoders. The Python encoder raises `ZeroDivisionError` for interval 0. |
| C11 | Smallest upload that decodes to a full 60 s clip | Longest block of Node's event loop is reported. Medium above 1 s of CPU, otherwise Low. | The whole check runs without a pause |
| C12 | A valid 24-byte header and nothing else | No large allocation before the first chunk is checked | **Fails** for decode (about 25 MB, bounded), holds for validate |

### 4.2 Encryption, keys and receipts (`ephemeral_store.py`)

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| K1 | Repeated nonces, flipped bits, and reordered, doubled, dropped or foreign chunks | Nonces never repeat, every edit is rejected | Holds |
| K2 | Swap clip, person or consent under a valid ciphertext, or forge a clip with the public key alone | The puller notices each swap | Clip swaps are noticed. **Fails** for the rest: the person is bound to nothing, consent scope is recorded nowhere, and a forged clip is accepted. |
| K3 | Receipt replay on the same clip, another clip, a later lease and after a restart. Fields shifted with a vertical bar. Wrong key or key ID. | A receipt never deletes anything but its own clip | Holds |
| K4 | Re-encoded signature text, weak Ed25519 key in the settings, malformed `ackedAt` | One receipt has one hash, weak keys are refused at start, bad input gives a clean rejection | **Fails** in all three |
| K5 | Search the folders, temp files, output and process memory for the clip key and the plain clip. Use copies of `.key` and `.enc` made before deletion. | Nothing in files or output. Copies are useless after deletion, as "crypto-shredded" says. | First part holds, apart from copies in memory. Second part **fails**, because the puller's long-lived key still opens the copied `.key`. |

### 4.3 File names, links and deletion

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| F1 | Clip IDs used as paths through the API, through `state.json`, and through what a compromised receiver tells the puller | No file outside the folder is touched, no archived clip is replaced | API holds. The other two **fail**. |
| F2 | A link named like a clip or like `state.json.part`, and a `clips` folder that is a link or already holds someone's files | Nothing outside changes, and the sweep removes only what the store created | **Fails.** The sweep writes zeros through links and clears every file in `clips`. |
| F3 | One expired clip that cannot be deleted | All other expired clips still go | **Fails.** The first error ends the sweep and every later call. |

### 4.4 Time

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| T1 | One second before, at and after expiry, also during a lease and after a restart | Gone at expiry, or at the end of the running lease | Holds |
| T2 | NaN, infinity, negative numbers as time limits | Refused at start | **Fails** for NaN: the clip never expires |
| T3 | Clock set back after staging, and a restart with a shorter limit | A clock running backwards is noticed, and the shorter limit applies | **Fails** |
| T4 | Nobody calls the store after a clip expires | The clip goes without a request | **Fails.** Expiry only runs inside other calls. |

### 4.5 Revocation

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| R1 | Token issued before, in the same second as and after a revocation. Revocation without a time while the Mac's clock is behind. NaN. | A token from before the revocation is always refused | **Fails** for the late clock and for NaN |
| R2 | Revocation arrives while an upload is being processed | The clip is not kept | **Fails.** The check runs once, at the start. |
| R3 | Revocation while the puller holds the clip, and after it was archived | No readable copy stays, or the deletion order can be matched to the archived clips | **Fails** both ways |
| R4 | Person B revokes with person A's clip ID | Refused, nothing queued | Staged clip is safe. **Fails** for the archive: an order to delete A's clip is queued. |

### 4.6 Crashes and parallel use

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| X1 | Stop at every single file operation of stage, lease, ack, revoke and sweep, then restart | The store starts, a recorded revocation is completed, no clip is listed without its files, and each deletion is logged | **Fails.** A stopped revocation is forgotten and the clip is handed out later. |
| X2 | Full disk and short writes in clip, state and log files. A stand-in misled an earlier audit here, so a real full disk image is used too. | An upload reported as failed leaves nothing, and later log lines still verify | **Fails** in both |
| X3 | Last line of `audit.ndjson` or `state.json` cut off | Expired files are still deleted | **Fails.** The store does not start. |
| X4 | Two store objects on one folder | The second refuses to start, or both stay consistent | **Fails:** lost revocation, double lease, broken log, and one start deletes the other's new clip |

### 4.7 Audit log

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| L1 | Remove the last lines, delete the file, rewrite and rehash it, hide text in a doubled JSON key | `verify_audit_log` reports each | **Fails** for all four |
| L2 | Restart without a fixed salt | A properly deleted clip is not reported as overdue | **Fails** with a false alarm |
| L3 | Search all files for the person's hash, clip IDs and exact times | None in `audit.ndjson` | Holds there. `state.json` and the revocation queue keep the hash with no end date. |

### 4.8 External volume without ownership (`noowners`)

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| N1 | Start the store on such a volume | It refuses or warns | **Fails**, no check exists |
| N2 | Open a 0700 folder that belongs to another user ID, on a disk image attached with owners on and then off | Closed both times | Closed with owners on, **open** with owners off |
| N3 | Combine N2 with F2, K2 and L3 | A second account can neither read personal data nor cause deletions elsewhere | **Fails** |

### 4.9 Load and blocked queues

| ID | Attack | Must hold | Prediction |
|---|---|---|---|
| Q1 | One person fills all 200 places with minimal clips | Others can still upload, and low disk space is refused before writing | **Fails** in both |
| Q2 | One clip that the puller cannot open | The puller goes on with the next clip | **Fails**, the error ends the run |

## 5. Rules for the evidence

- The author's 28 tests run first, unchanged, as a baseline.
- Each finding gets a test in `test_mrxr_audit.py` or `test_mrxr_audit.mjs`. By default a test passes when the defect shows up as described. With `MRXR_AUDIT_GATE=1` the same test demands the safe behaviour, so a fix branch can use the suite as its gate.
- A test error never counts as a reproduced defect.
- To show that the gate can be met, I run it against a patched copy outside the repository.
- Wrong predictions stay in the report. Attacks added after seeing results are marked "added later".
- One process at a time, one thread, less than 200 MB of memory. All temporary files and disk images go to the scratch folder named in the task. Tests that delete or overwrite only touch files they created there.

## 6. Reviewed files (SHA-256 at `e82eaee`)

These must be unchanged when the audit ends.

| File | SHA-256 |
|---|---|
| `mrxr.mjs` | `347ef0a27a46143d69001fd073545ca85670ee78470463c09bbd3d1839a0a5f2` |
| `mrxr.py` | `fb28d5dce2ea9b9f2abd5f39291e19a4f7411f145e866b31ed591754d86584c2` |
| `ephemeral_store.py` | `f3df8f5b97ed6171d9a11aac15c2276dee1e32d4ee7067db129900d1be9af3ca` |
| `test_cross_language.py` | `cb926f28eba1451b8bba31d51379d476f0187252f7d99b131fa9fb3cbfc07c6b` |
| `test_ephemeral_store.py` | `8f054b9ce724de7407c3d8f569bafae16225f07d8d27ccf4ddea2549f6bd2c3e` |
| `test_mrxr_js.mjs` | `6e0c3a871b0f1ada49158f525353b9ce778ea15cefc3095d61576ff400b758b7` |
| `test_mrxr_py.py` | `336ad1486d630009696709a89149146e5e09e9115c3299efb69386d11ef1a7fc` |
