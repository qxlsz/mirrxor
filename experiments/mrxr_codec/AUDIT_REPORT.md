# MRXR v1 security and privacy audit: results

**Verdict: HOLD.** The store and the Node validator must not go into `tools/studio_ingest/` yet. The "GO" in README section 5.4 holds only for the encoder, once its region check is fixed and used.

| Surface | Verdict | What decides it |
|---|---|---|
| A: encoder in `webapp/` and `mac_app/` | **CONDITIONAL-GO** | Fix and use the region check first (C8a, C8b) |
| B: decoder and validator as entrance check | **HOLD** | C4, a fix of about three lines. After that, C8a remains as a condition. |
| C: store and puller contract | **HOLD** | 12 High findings with three causes: revocation, trusted file names, external volumes |

Ciphers, receipts, size limits and bomb protection held up. The problems are in what surrounds them. No finding lets someone without a valid upload token read, replace or destroy a clip remotely.

- **Target:** `e82eaee`. All reviewed files are unchanged and match the SHA-256 list in [AUDIT_PLAN.md](AUDIT_PLAN.md).
- **Findings:** 0 Critical, 13 High, 24 Medium, 13 Low. Each one is reproduced by a test.
- **Order of work:** attacks, predictions and the verdict rules were pushed in `c7fde8b`, before the first probe.
- **Who:** code by a Gemini agent (Gemini 4 Neon), audit by a Claude agent (Claude Opus 5.6). No human has reviewed either.

IDs such as R3a are rows of the plan, with a letter for each part. Line numbers without a file name refer to `ephemeral_store.py`.

## 1. High findings

### 1.1 Node accepts foreign bytes inside a clip (C4, surface B)

Node's `inflateRawSync` (`mrxr.mjs:395`) stops at the end of the compressed data and ignores whatever follows. A one-frame clip can therefore carry 16.7 MB of anything, such as a full-face MP4, and `validateMrxr` passes it. Python refuses the same file. README line 139 says that both refuse it, but the Node tests never tried.

The damage goes further than one file. The Python puller refuses such a clip, tries it first again every two minutes, and never reaches anyone else's clips (see Q2). One uploader can block the archive this way. A puller written in Node would archive the clip and confirm the deletion, and the Python tools could never open it.

**Fix:** call `inflateRawSync` with `info: true` and refuse the chunk if `engine.bytesWritten` differs from the input length. With this change, 30,000 mutated inputs gave 0 disagreements between the decoders, instead of 4,076.

**Do not use `rejectGarbageAfterEnd` for this.** Node 22.24 ignores the option without an error and still accepts the file. Node 26.13 honours it.

### 1.2 A revocation can miss the clip (surface C)

| ID | When the revocation arrives | What happens | Where |
|---|---|---|---|
| R2 | During an upload | The check runs once, at the start. With two real threads, 19 of 20 uploads were kept and handed out. The planned Node receiver waits between check and save, so it would have the same gap. | 817 |
| R3a | While the puller holds the clip | The store deletes its copy and answers 410. The puller has already written the plain clip to the archive and leaves it there. | 1255, 1262 |
| R3b | After the clip was archived | The deletion order names only the person's hash. Neither the lease nor the archive says whose clip it is, and no code reads the order. | 1002, 1143 |
| X1a | Just before a crash | Of 21 crash points after the revocation was saved, 18 still hand out the clip after a restart. All 21 never tell the archive. | 1125 |
| X4a | While a second process uses the folder | The other process overwrites the revocation with its next save, and the old upload token works again. | 693 |

**Fix:** check again right before the clip is recorded. Write the archive order first, and complete saved revocations at every start. Lock the folder for one process. Give clip, lease and order the same salted reference to the person. The puller deletes its file when the store answers 410.

### 1.3 File names and links are trusted (surface C)

| ID | Attack | Result | Who |
|---|---|---|---|
| F2a | A link in `clips/` | The startup sweep writes zeros into the file it points to, anywhere the service may write (507) | Anyone who can write to the folder |
| F2b | A link named `state.json.part` | The next save overwrites the file it points to (522) | Same |
| F2c | `clips` itself is a link | The startup sweep destroys every file in the linked folder (768) | Same |
| F1b | `../` in an ID in `state.json` | Expiry deletes `.key` and `.enc` files elsewhere (750) | Same |
| F1c | The receiver sends an ID with `../` | The puller writes outside the archive (1254) | A compromised receiver |
| F1d | The receiver repeats an old ID | The puller silently replaces an archived clip (1255) | A compromised receiver |

**Fix:** accept only IDs of 32 hex digits, also from `state.json` and from the receiver. Never follow links (`O_NOFOLLOW`), and create temporary files with `O_EXCL`. Sweep only files named like the store's own. Refuse a `clips` folder that the store did not create. Never overwrite a different clip in the archive.

### 1.4 On a volume without ownership, permissions protect nothing (N1, surface C)

External volumes on macOS are often mounted with `noowners`, including the one used for this audit. Every account then counts as the owner of every file. I showed this with a disk image whose top folder belongs to user 4242 and has mode 0700. With ownership on, my account could not open it. With ownership off, I could list it and write to it.

The store starts there without a warning. Any local account can then plant the links from 1.3, and read person hashes, sizes and exact times in `state.json`. Staged clips stay encrypted. Archived clips are plain files, so an archive on such a volume is readable too.

The live receiver shares this gap (from reading). Its owner check in `tools/studio_ingest/server.mjs:22` compares the owner with the current user, and on such a volume they always match.

**Fix:** refuse to start on such a volume unless a setting allows it. Use the internal disk, or turn ownership on with `diskutil enableOwnership`.

## 2. Medium findings

| ID | What happens | Fix |
|---|---|---|
| **C8a** | Encoder and both validators accept four regions that each cover the whole frame (`mrxr.mjs:187`, `mrxr.py:261`). A full face then passes as a region clip. | Run the region check on every frame, when encoding and at the entrance |
| **C8b** | `evaluateRoiHygiene` answers `ok: true` for empty, NaN or text rectangles (`mrxr.mjs:756`) | Accept only four whole numbers in range |
| **Q2** | A clip that cannot be opened is leased first again (995). With one pull every two minutes, nobody else's clip was pulled in 20 runs. | Move failing clips to the back of the queue |
| **X1b** | A crash during a deletion leaves a clip listed without its files. It then blocks the queue as in Q2. | At start, close entries whose files are missing |
| **X2a** | Disk full: the upload is reported as failed, but the clip stays staged and gets pulled (861 to 881). Seen on real full HFS+ and APFS images. | Undo the entry and delete the files if saving fails |
| **X2b** | After one failed log write, every later line counts as tampering (723) | Raise the counter only after the write |
| **X3** | If the end of `state.json` or `audit.ndjson` is cut off, the store does not start and expired clips stay (685, 703) | Drop the broken log line. If `state.json` is unreadable, delete all staged clips. |
| **X4b, X4c, X4d** | Two stores on one folder lease a clip twice, break the log, and one start deletes the other's new clip | The lock from 1.2 |
| **F2d** | If the chosen folder already contains a `clips` folder, the first start zeroes and deletes every file in it (768) | As in 1.3 |
| **F3** | One file that cannot be deleted stops expiry for all clips, and every later call fails (936) | Go on with the next clip and report the failure |
| **T2** | NaN is accepted as time limit, and clips never expire (652). In JavaScript, `Number("24h")` is NaN. | Check `0 < ttl <= max` |
| **T3a** | If the clock is set back, clips live longer and nobody notices | Save the latest time seen. If the clock is behind it, delete all clips. |
| **T4** | Expiry only runs when someone calls the store. After a restart, a clip that expired 29 days ago was still there. | Sweep in the constructor and once a minute |
| **R1b** | `revoke()` without a time uses the Mac's clock (1118). If that is slow, an older token still works. | Make the time mandatory |
| **R4** | Person B can queue the deletion of person A's archived clip by naming its ID (1143) | Check the owner first |
| **K2a** | A clip is not tied to a person. One edit in `state.json` moves it to someone else, and the owner's revocation misses it. Consent scope is not recorded at all. | Sign `state.json` with a key kept outside the folder, and record the scope |
| **K2b** | A clip made with only the public key and placed in the folder is archived as genuine | The same signature |
| **K4b** | The store starts with a small-order Ed25519 key (656). Receipts can then be forged without the private key. | Refuse invalid and small-order keys at start |
| **K5b** | A deleted clip still opens from a copy of `.key` and `.enc`, for example from a snapshot, because the puller's key lives on. The Time Machine check that the design asks for is missing. | Needs a decision, see section 7 |
| **L1** | `verify_audit_log` says ok if the last lines are removed, the file is deleted, the history is rewritten, or text hides in a doubled key (553) | Sign the lines and keep the last hash outside the log |
| **L2** | Without a fixed salt, a restart makes a properly deleted clip look overdue (673) | Demand the salt |
| **Q1a** | One person can fill all places with clips of 121 bytes (827) | Limit the number per person |

## 3. Low findings

These do not affect the verdict.

- **C5:** 2 MB can hide in empty deflate blocks of a one-frame clip, in both decoders. A size limit per chunk stops most of it, re-encoding at the entrance stops all of it.
- **C6:** Minutes since 1970 fit into a frame's timestamp (`mrxr.py:244`).
- **C7:** The metadata scan reads compressed bytes, so it cannot see forbidden words in the content. By calculation it also flags about 1 in 70 honest clips of 10 MiB. It is no evidence for gate G3.
- **C10:** Keyframe interval 0 raises `ZeroDivisionError` in the Python encoder (`mrxr.py:402`).
- **C11:** An upload of 35 KB blocks Node for about 60 ms.
- **C12:** A 24-byte file makes decode reserve 25 MB. Validate does not.
- **K4a:** A signature can be spelled in several ways. If a respelled one arrives first, the puller's own retry gets 410 instead of its confirmation.
- **K4c:** Malformed receipts raise raw Python errors before the signature check.
- **L3:** A year after a revocation, the person's hash is still in `state.json` and in the deletion queue.
- **Q1b:** Nothing checks the free disk space, although the design asks for it.
- **R1c:** A token time of NaN passes the revocation check. The live token check already demands whole numbers.
- **T3b:** A shorter time limit in the settings does not reach clips that are already staged.
- **X2c:** A short write counts as complete. I could only cause this artificially.

## 4. What held

- **Bombs:** 1 MB that expands to 1 GiB was stopped with at most 3 MiB of extra memory, on both Node paths and in Python.
- **Damaged files:** 234 cuts and 1,872 single-bit flips of a small clip were refused or harmless. Extreme numbers were accepted only where the README allows them. The format has no width, height or offset fields that could overflow.
- **Decoder agreement:** 10,000 mutated containers and 20,000 deflate streams caused no crash and no difference in content. C4 is the only kind of disagreement, on Node 26 and 22.
- **Encryption:** 2,000 nonces without a repeat. Every edited, moved, doubled, missing or foreign chunk was refused, and so was a clip under another clip's ID.
- **Receipts:** replays, other clips, other leases, other keys, edited fields and restarts never deleted anything but the receipt's own clip.
- **Leaks:** no clip key and no plain clip in the staging files or the output. `audit.ndjson` holds no person hash, clip ID or exact time.
- **Limits:** path-like IDs through the API touched nothing. Expiry is exact to the second, as long as someone calls the store. A token from the same second as the revocation is refused.
- **Browser path (added later):** the encoder's browser code, run inside Node, is bit-exact in both directions.

## 5. Where my predictions were wrong

- **Q2:** I expected one failed pull. In fact, one bad clip blocks everyone.
- **C6:** I expected each compressor to leave its own pattern. Python and both Node paths wrote identical bytes for 11 test inputs on this Mac. I did not compare Chrome or Safari.
- **K5:** I expected copies of the clip key in memory. Python 3.9 and 3.15 left none, Python 3.13 left one after 4 of 5 uploads.
- **X2:** I expected full disks to cut files off. Real HFS+ and APFS images refused the whole write instead.

Added after seeing results: the two-minute rhythm in Q2, the archive half of X1a, the threads in R2, Node 22, and the browser path.

## 6. Not tested

- **Chrome and Safari.** By the [Compression standard](https://compression.spec.whatwg.org/), a browser expands a written chunk completely before the reader can cancel, and `mrxr.mjs:313` writes the whole payload at once. The bomb limit may not hold there. This matters only if the web app ever opens clips from elsewhere.
- **The Node version of the store.** It does not exist yet, and it will use AES-256-GCM instead of the cipher tested here. It needs its own audit.
- **Power loss.** On macOS, `fsync` does not empty the drive's cache (`man 2 fsync`). The puller confirms the deletion after a plain `fsync` (525), so a power cut could lose the archived copy.
- **A real second login (N3).** The other user was simulated with a disk image.
- **Real faces.** I did not check whether the region limits fit real people.

## 7. For the fix branch

**Run the gate.** With `MRXR_AUDIT_GATE=1`, the tests demand the safe behaviour. Without it, they confirm the findings.

```sh
MRXR_AUDIT_GATE=1 python3 -m unittest experiments/mrxr_codec/test_mrxr_audit.py
MRXR_AUDIT_GATE=1 UV_THREADPOOL_SIZE=1 node --single-threaded --test --test-isolation=none \
  --test-concurrency=1 experiments/mrxr_codec/test_mrxr_audit.mjs
```

Each suite is one process with one thread, takes 1 to 15 seconds and stays below 200 MB. The Python suite starts Node as a child for the comparisons. `MRXR_AUDIT_FUZZ_BATCHES=20` runs the full 30,000 inputs. Findings are the same on Python 3.9 and 3.15 and on Node 22 and 26.

**The gate can be met.** On `e82eaee` it reports 40 failures in Python and 4 in Node. On a patched copy outside this repository everything passed except K5b. The patch added about 230 lines to the store, 10 to `mrxr.py` and 7 to `mrxr.mjs`. The file format did not change.

**Two of the author's tests have to change.** `test_g5_6` reads the raw person hash from the deletion order (R3b). `test_g5_7` expects the sweep to delete files whose names the store never uses (F2c, F2d).

**K5b needs a decision:**

1. *Recommended for now:* stop calling it crypto-shredding, keep the staging folder out of snapshots and backups, check that at start, and delete the K5b test.
2. Give each clip its own puller key and destroy it after the pull. That makes old copies useless, but needs a way to hand out new keys.

**Suggested order:** C4 and C8 first, because they are small and unblock surfaces A and B. Then the store. Then a separate audit of its Node version.
