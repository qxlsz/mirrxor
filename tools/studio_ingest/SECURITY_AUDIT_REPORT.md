# Studio ingest with MRXR v1: security audit results

**Verdict: HOLD.** Do not set the `STUDIO_MRXR_*` variables on the Studio Mac yet.

The encryption, receipts, path checks and validator held. The problems are around them. A withdrawal of consent does not reach every copy of a clip, a reboot can keep the store from starting, and one uploader can block the listener for everyone.

| Surface | Verdict | What decides it |
|---|---|---|
| A: validator (`mrxr.mjs`) | **CONDITIONAL-GO** | One Medium. The background tile may show the eyes or the mouth (V5). |
| B: store (`ephemeral_store.mjs`) | **HOLD** | After a reboot the store may refuse to start, and nothing expires any more (P3a). |
| C: listeners (`server.mjs`) | **HOLD** | One account can block all uploads and withdrawals (H5). Raw video is still accepted after a withdrawal (B2). |
| D: withdrawal of consent | **HOLD** | The web app never tells the studio, and archived copies are never deleted (W1a, W4a, W4b, W4c). |

- **Target:** `c420fb3`. All reviewed files are unchanged and match the SHA-256 list in [SECURITY_AUDIT_PLAN.md](SECURITY_AUDIT_PLAN.md).
- **Findings:** 0 Critical, 7 High, 26 Medium, 13 Low. Each one is reproduced by a test.
- **Remote access:** no finding lets someone without a valid token or key read, replace or destroy a clip over the network.
- **Order of work:** attacks, predictions and the verdict rules were pushed in `db8b685`, before the first probe.
- **Who:** code by a Gemini agent (Gemini 4 Neon), audit by a Claude agent (Claude Opus 5.6). No human has reviewed either.

IDs are rows of the plan, with a letter for each part.

## 1. High findings

### 1.1 A withdrawal of consent does not reach every copy (surfaces C and D)

| ID | When the person withdraws | What happens | Where |
|---|---|---|---|
| W1a | In the web app | Nothing in `webapp/` issues a `studio-revoke` token or calls `/revoke`. Staged clips stay until they are pulled or expire. | `webapp/lib/account.mjs:229` issues only upload tokens |
| W4a | After the clip was pulled | The store writes a deletion order and offers it to the puller. No code carries it out. The plain clip stays in the archive. | `ephemeral_store.mjs:2296`, `ephemeral_store.mjs:3266` |
| W4b | After the puller was restarted | Only the puller's memory knows whose clip it is. After a restart, no order can be matched to a clip. | `ephemeral_store.mjs:3178`, `ephemeral_store.mjs:3306` |
| B2 | While an upload token is still valid | `/revoke` answers 200. The same token then gets 403 for a region clip but 201 for a raw video, which is stored unencrypted and without a time limit. | `server.mjs:471` |
| W4c | After a receipt got lost | The clip is already in the archive, but the store still offers it. Every later pull ends because the file exists, so the clip can never be confirmed. After the withdrawal the log says "deleted", while the plain copy stays. | `ephemeral_store.mjs:3285`, `ephemeral_store.mjs:3294` |

W1a is a missing piece, not a bug in the reviewed files. The web app is honest about it today: "Clips already sent to Studio remain there" (`webapp/public/account.mjs:198`).

**Fix:** the web app sends a signed withdrawal and repeats it until the studio has confirmed. The puller saves whose clip it is before it writes the clip, carries out all orders at every run, and accepts a file that it already has. The old upload formats check withdrawals too.

### 1.2 A reboot can keep the store from starting (P3a, surface B)

The receiver has no shutdown code (`server.mjs:802`), so every normal stop leaves `.store.lock` with its process number. The next start only asks whether a process with that number exists (`ephemeral_store.mjs:1379`). If another program has it by then, the start fails with `STORE_LOCKED`, and so does every later start until that program ends or someone deletes the file. Uploads, withdrawals and expiry all stop. In the test, clips with a limit of 24 hours were still there after 30 days.

How likely is that? On this Mac, six days after boot, 1 in 10 of the numbers up to 1000 and 1 in 20 of those up to 2000 were in use. Right after a reboot I expect more. In a Linux container the receiver often gets the same number every time. It then finds its own number in the old lock and refuses every start.

**Fix:** treat a lock as old if it was written before the last boot, or if it holds the receiver's own number.

### 1.3 One uploader can block everyone (H5, surface C)

The public listener has 32 places (`server.mjs:483`). One account may start six uploads a minute (`server.mjs:315`), and each may last ten minutes (`server.mjs:329`) as long as a byte arrives every 30 seconds. The ten minutes are the setting. I watched one connection for one minute only. Within six minutes, one token held all 32 places. Another person's upload and withdrawal, and the health check, were then cut off without an answer.

The old receiver already had these limits. What is new is that withdrawals need the same 32 places.

**Fix:** at most two uploads at a time per person, a much shorter limit for 16 MiB uploads, and places that are kept free for `/revoke`.

## 2. Medium findings

| ID | What happens | Where | Fix |
|---|---|---|---|
| **W2a** | The time of a withdrawal comes from the request body. If the sender's clock is slow, the old upload token keeps working, although the answer is 200. The browser client prototype (`186777d`) sends the time of the user's device. | `server.mjs:392` | Use at least the signed time of the withdrawal token |
| **W2b** | A time in milliseconds is accepted. It locks the person out for good. | `server.mjs:381` | Refuse times in the future |
| **W4d** | A damaged order file counts as empty. Orders for single clips are lost without an error. | `ephemeral_store.mjs:2274`, `ephemeral_store.mjs:2303` | Report it and keep the damaged file |
| **W5** | `state.json` and `clips/` from a backup bring back deleted clips and withdrawn consent. The log still lists the deletions, but nothing compares. | `ephemeral_store.mjs:1878` | At start, compare with the log and the order file |
| **W6** | If `state.json` is cut off, withdrawals are forgotten and the old token works again | `ephemeral_store.mjs:1969` | Read them back from the order file |
| **S6a** | `.enc` and `.key` are overwritten before deletion, old versions of `state.json` are not. They keep the second key share. See section 6. | `ephemeral_store.mjs:1240`, `ephemeral_store.mjs:2053` | Overwrite the replaced version |
| **S6b** | A crash while saving leaves a temporary state file with key shares and person IDs. The start cleans only `clips/`. 24 of 88 stops left such a file. | `ephemeral_store.mjs:2435` | Clean the root folder too |
| **P2d** | On a full disk, neither a withdrawal nor a receipt deletes the clip, because both save a file first. Confirmed on really full APFS and HFS+ volumes. | `ephemeral_store.mjs:3101`, `ephemeral_store.mjs:3056` | If saving fails, delete anyway. That makes room. |
| **P3b** | A start on a full APFS volume fails and leaves an empty lock file. Even with space again, the store says `STORE_LOCKED`. | `ephemeral_store.mjs:1360` | Write the lock under another name, then link it into place |
| **P3c** | Two starts at the same moment on an old lock both win and write the same folder | `ephemeral_store.mjs:1396` | After moving the old lock away, check that it is the one that was judged |
| **P4** | If the start is refused because the salt changed or the log or state is damaged, expired clips stay. After 30 days all of them were still there. | `ephemeral_store.mjs:1887` | Delete clip files older than 72 hours before giving up |
| **P5a** | One clip that cannot be deleted stops a withdrawal. The person's other clips are still handed out. | `ephemeral_store.mjs:3124` | Go on with the next clip, report the error at the end |
| **P5b** | If the deletion after a receipt fails once, the clip stays in state `NUKING`. The sweeper and later withdrawals skip it. | `ephemeral_store.mjs:2728`, `ephemeral_store.mjs:3119` | Try again at every sweep |
| **P5c** | Nobody learns of a clip that outlives its limit. The sweeper's errors are ignored, `/healthz` says ok, and the audit route does not pass the time that its overdue check needs. | `server.mjs:320`, `server.mjs:655` | Pass the time, let `/healthz` fail |
| **P2b, P2c** | If a log line is cut off or its flush fails, the next line does not fit. The log check then fails for good, and so does the next start. | `ephemeral_store.mjs:2203` | On an error, cut the file back to its old length |
| **P7c** | The sweeper does not save the latest time it has seen. If the clock is set back while the store is off, nobody notices. A clip with a limit of 24 hours was still there after 46. | `ephemeral_store.mjs:2260`, `ephemeral_store.mjs:2774` | Save it once a minute |
| **P7d** | After the clock was ahead once, every later upload is confirmed and then deleted as `CLOCK_ROLLBACK`, until real time catches up | `ephemeral_store.mjs:2242` | After deleting everything, start again from the current time |
| **S7a** | The check for volumes without ownership compares the path as text. The same folder typed in capitals passes. Confirmed with the real server start on this Mac. | `ephemeral_store.mjs:413` | `realpathSync.native` |
| **S7b** | If `mount` fails or needs more than two seconds, the volume counts as safe | `ephemeral_store.mjs:443` | Refuse the start |
| **S7c** | The puller writes plain clips to such a volume without any check | `ephemeral_store.mjs:3154` | The same check for the archive |
| **E4** | The puller accepts a clip without the second key share | `ephemeral_store.mjs:3248` | Refuse it |
| **E4b** | The puller cannot tell a fake studio from the real one. By default the private listener is a port, which another account on the Mac can take while the receiver is off. *Added later.* | `ephemeral_store.mjs:3266`, `server.mjs:720` | Use the Unix socket by default |
| **H6** | Unfinished uploads wait in memory. With all 32 places in use that would be 512 MiB. | `server.mjs:443` | At most four region uploads at a time |
| **B3** | `STUDIO_MRXR_ONLY=true`, `yes` or `on` is ignored, and raw video stays on | `server.mjs:307` | Refuse to start on anything but 0 and 1 |
| **V5** | The background tile may lie over the eyes or the mouth. README section 2 promises that these regions are excluded, but only the other three tiles are checked. | `mrxr.mjs:817` | Refuse a background tile in the middle of the face |

## 3. Low findings

These do not affect the verdict.

- **W1b:** a browser cannot call `/revoke`, because the route does not answer its CORS question (`server.mjs:348`). The browser client prototype needs that.
- **P8a:** deleted clips stay listed for ever. After 10,000 of them `state.json` has 3 MiB, and an upload costs 58 ms of CPU time instead of 2 (`ephemeral_store.mjs:2341`).
- **P8b:** a year after a withdrawal, `state.json` still holds the person's ID (`ephemeral_store.mjs:3110`).
- **V3b:** 2 MiB of foreign data fit between the deflate blocks of a one-frame clip (`mrxr.mjs:670`). This is C5 of the last audit. A size limit per chunk stops it for short clips only: a patched validator still took a 60-second clip with 16 MiB of padding. Encoding the clip again at the entrance stops it for all.
- **E5b:** the time in a receipt is never checked, and unsigned extra fields pass (`ephemeral_store.mjs:2938`).
- **E7:** two helper copies of the one-time X25519 key stay in memory, although the README says it is wiped (`ephemeral_store.mjs:456`, `ephemeral_store.mjs:480`).
- **H3:** a signed control request works a second time after a restart, and in the last second if the puller's clock is 60 s ahead (`server.mjs:506`, `ephemeral_store.mjs:1119`).
- **H2b:** both listeners answer for a foreign `Host` name. Without the signature there is still no data (`server.mjs:330`, `server.mjs:510`).
- **H1b:** only `createStudioIngest()` checks addresses. `receiver()` and `controlServer()` would listen anywhere (`server.mjs:293`, `server.mjs:502`).
- **H9:** a normal file at the path in `STUDIO_CONTROL_SOCKET` is deleted without a question (`server.mjs:761`).
- **P3d:** an upload that is still being checked when the store closes is saved after the lock is gone (`ephemeral_store.mjs:2543`).
- **S3:** the startup sweep writes zeros into a file that someone hard-linked into `clips/` (`ephemeral_store.mjs:1215`).
- **S4:** a named pipe in place of a store file makes the start wait for ever (`ephemeral_store.mjs:1158`).

## 4. What held

- **Addresses:** the check that both listeners use refused 49 wildcard, mapped, LAN, public and malformed addresses.
- **Private routes:** unsigned, wrongly signed and altered requests got no data on any of the six routes. The public listener answered 404 to 13 spellings of private paths, even with a valid signature.
- **Bodies:** oversized, cut off, compressed and contradictory uploads left nothing on disk.
- **Encryption:** 14 weak X25519 and 14 weak Ed25519 keys were refused. No key and nonce pair was used twice, also for identical clips. The puller refused 24 ways to mix or edit two clips.
- **Receipts:** other spellings, clips, leases, stores and restarts never deleted anything but the receipt's own clip.
- **Crashes:** I stopped the store at each of the 88 file changes in upload, lease, pull, withdrawal and expiry. It always started again, finished saved withdrawals and listed no clip without its files.
- **Order of events:** receipt, withdrawal and expiry in all 27 orders deleted once and logged once. A withdrawal during an upload wins.
- **Expiry:** exact to the second, and leases never extend the 72 hours, as long as the process runs.
- **Plain text:** no plain clip byte was written to disk by the new route. Answers and output contained no path, key or ID.
- **Validator:** the file is identical to the one audited before. 30,000 mutated inputs gave no difference to the Python reference. A bomb of 256 MiB added less than 32 MiB of memory.
- **Old routes:** 32 requests to the receiver before and after `c420fb3` gave identical answers and files. Old routes reach no key, clip ID or private route.
- **Slowest upload (H7):** a hand-made 16 MiB upload stops the only thread for 0.7 s. The worst block in a random search would take 0.9 s. That is inside the limit of 1 s on this M5 Ultra, but probably not on a slower Mac. A size limit per chunk does not help, since a long clip may be that large anyway. Checking uploads in a worker thread would.

## 5. Where my predictions were wrong

- **S2:** I expected uploads to follow a `clips` folder that was replaced by a link after the start. They are refused, because flushing the folder does not follow links.
- **S6c:** I expected ciphertext and key file to survive in the raw blocks of an APFS image. Overwriting them worked. A file that was only unlinked was still there, so the probe can see the difference.
- **P2:** I expected a full disk to cut log lines off. Two really full volumes did not. P2b and P2c come from injected faults only.
- **V6:** a byte order mark before a valid JSON body is accepted. That is harmless.

Added after seeing results: E4b, and in P3a the case of the receiver's own old number.

## 6. What deletion can and cannot promise

- **Overwriting is not erasure.** It worked on an APFS image without snapshots. It does not reach snapshots, clones, backups or Time Machine, and an SSD may keep old flash pages that no software can address. I could not test the flash.
- **Real erasure means destroying a key.** Then every copy of the ciphertext is useless, wherever it is. The split key aims at this but does not get there yet. The second share is saved in `state.json`, sealed with a key that comes from `STUDIO_MRXR_AUDIT_SALT_HEX` and never changes. In the raw APFS image, this share was the only part left after the deletion (S6c).
- **What that means:** someone with an old `state.json`, a copy of `clips/`, the salt and the puller's private key can open a deleted clip. I did exactly that in S6a. README line 126 ("immediately wiped on nuke") goes too far.
- **Two ways to make it real.** *Recommended:* one-time puller keys. The puller makes a stock of key pairs, the receiver uses each public key once, and the puller destroys the private key after the pull. *Simpler:* keep the second share in memory only. A restart then deletes all staged clips.
- **The time limit needs a running process.** A Mac that is off deletes nothing until the receiver starts again.
- **Time Machine:** the design document (`9bbd38c`, `docs/replay-video-privacy-design.md:202`) asks the receiver to check at start that the folder is excluded. That check does not exist (from reading).
- **The receiver sees every plain clip** in memory while it checks the upload. "Zero knowledge" begins after that.
- **The validator checks where the tiles claim to be,** not what their pixels show. A changed client can send any picture.

## 7. Not tested

- **Tailscale** Serve or Funnel in front of the listener. It might cut held uploads earlier (H5).
- **A real reboot.** P3a uses a lock file dated before the last boot and process 1.
- **Power loss, Time Machine snapshots and a second login account.**
- **Linux and Node 22,** which the README names. I used macOS with Node 26.13 and 24.22, with the same findings on both.
- **Timing of comparisons (E6).** From reading, tokens, MACs, lease IDs and hashes are compared with `timingSafeEqual`.
- **Real faces.** I did not check whether the region limits fit real people.

`origin/main` moved to `ff7b5dc` during the audit. That changes nothing in `tools/studio_ingest` or `webapp/lib`, so the results still hold.

## 8. From HOLD to GO

Steps 1 to 3 close the seven High findings. That is enough for **CONDITIONAL-GO**, because every Medium already has a named fix and a failing test. **GO** needs all steps.

1. [ ] **Withdrawal from end to end** (W1a, W4a, W4b, W4c, B2, then W2a, W2b, W4d). As described in 1.1. The gate only searches `webapp/` for the token's name, so W1a also needs its own test that follows a withdrawal from the web app to the archive.
2. [ ] **Lock** (P3a, P3b, P3c). Compare with the boot time and the own number, and never leave an unfinished lock file.
3. [ ] **Listener** (H5, H6). Limits per person and in total, a shorter time for 16 MiB uploads, reserved places for `/revoke`.
4. [ ] **Deletion that always happens** (P2b, P2c, P2d, P4, P5a, P5b, P5c, W5, W6). Delete even if saving fails, try again, compare with the log at start, and tell someone.
5. [ ] **Clock** (P7c, P7d). Save the latest time once a minute, and start afresh after a rollback.
6. [ ] **Erasure** (S6a, S6b). Overwrite old state files, clean the root folder, correct README line 126, and decide about one-time puller keys.
7. [ ] **Volumes** (S7a, S7b, S7c), and the missing Time Machine check.
8. [ ] **Puller** (E4, E4b). Two shares are compulsory, and the socket is the default.
9. [ ] **Settings and regions** (B3, V5).
10. [ ] **Gate passes** with image rows, and so do the author's 32 checks.
11. [ ] **Before the first real clip:** an encrypted volume with ownership, excluded from Time Machine, and `STUDIO_MRXR_ONLY=1`.

## 9. Running the gate

```sh
STUDIO_INGEST_AUDIT_GATE=1 STUDIO_INGEST_AUDIT_IMAGES=1 UV_THREADPOOL_SIZE=1 \
  node --single-threaded --test --test-isolation=none --test-concurrency=1 \
  tools/studio_ingest/test_studio_ingest_security_audit.mjs
```

Without the first variable, the tests confirm the findings instead. `STUDIO_INGEST_AUDIT_IMAGES=1` adds three rows with real disk images on macOS (S6c, P2e, P2f). They confirm S6a, P2d and P3b, and are not counted as findings of their own.

**The gate can be met.** On a patched copy outside this repository, all 73 tests passed. The patch added 193 lines to four files. It only proves that the gate is fair. It is not reviewed and not included here.

**The author's tests need two changes** once the fixes are in. Pullers in test folders on an external volume need the opt-in (S7c). The C4 test expects another error code if chunks get a size limit (V3b).

All runs used one process and one thread at a time on Node 26.13, unless noted:

| Run | Result | Time | Peak memory |
|---|---|---|---|
| Author's suite | 16 of 16 | 2.7 s | 116 MiB |
| Old receiver tests in `webapp/` | 6 of 6 | 0.3 s | 90 MiB |
| Codec gate of `b44dae3` | 10 of 10 | 1.2 s | 141 MiB |
| Python reference with 30,000 mutated inputs | 54 tests, 49 pass, 5 skip for known Low rows | 23 s | 92 MiB |
| This suite, default | 70 of 70, all 46 findings reproduced | 16 s | 131 MiB |
| This suite, default, Node 24.22 | the same 46 findings | 16 s | 137 MiB |
| This suite, three image rows | 3 of 3 | 6 s | 90 MiB |
| This suite as gate on `c420fb3` | 37 pass, 33 fail (7 High, 26 Medium) | 16 s | 127 MiB |
| This suite as gate on the patched copy, with images | 73 of 73 | 28 s | 148 MiB |
