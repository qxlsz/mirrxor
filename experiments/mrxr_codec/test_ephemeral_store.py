"""Single-threaded unit tests for EphemeralStagingStore & Auto-Nuke (Gate G5)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ephemeral_store import (
    DEFAULT_TTL_SEC,
    MAX_TTL_SEC,
    ConfigError,
    CryptoError,
    EphemeralStagingStore,
    EphemeralStoreError,
    GoneError,
    InvalidClipError,
    LeaseError,
    OfflinePuller,
    ReceiptVerificationError,
    RevokedError,
    StorageQuotaError,
    aead_open,
    aead_seal,
    decrypt_envelope_chunks,
    ed25519_public_key,
    ed25519_sign,
    ed25519_verify,
    encrypt_envelope_chunks,
    unwrap_dek_x25519,
    verify_audit_log,
    wrap_dek_x25519,
    x25519_keygen,
    x25519_raw,
    x25519_shared,
)
from mrxr import FLAG_SRGB, encode_mrxr, synthesize_roi_clip


class FakeClock:
    def __init__(self, start: float = 1_798_591_200.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestEphemeralStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tel, pix = synthesize_roi_clip(profile=2, frame_count=15, bpm=72.0, noise_sigma=1.5, seed=55)
        cls.sample_mrxr = encode_mrxr(tel, pix, profile=2, flags=FLAG_SRGB, keyframe_interval=15)

    def _make_env(self, tmpdir: str, *, ttl_sec: int = DEFAULT_TTL_SEC, max_staged_clips: int = 200):
        clock = FakeClock()
        puller = OfflinePuller(Path(tmpdir) / "archive", clock=clock)
        store = EphemeralStagingStore(
            Path(tmpdir) / "staging",
            puller_x25519_pub=puller.x25519_pub,
            puller_ed25519_pub=puller.ed25519_pub,
            audit_salt=b"t" * 32,
            ttl_sec=ttl_sec,
            max_staged_clips=max_staged_clips,
            allow_ignored_ownership=True,
            clock=clock,
        )
        self.addCleanup(store.close)
        return clock, puller, store

    def test_rfc7748_x25519_vector_and_low_order_rejection(self) -> None:
        # RFC 7748 Section 6.1 test vector 1
        scalar = bytes.fromhex("a546e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449ac4")
        u_in = bytes.fromhex("e6db6867583030db3594c1a424b15f7c726624ec26b3353b10a903a6d0ab1c4c")
        expected = bytes.fromhex("c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552")
        self.assertEqual(x25519_raw(scalar, u_in), expected)

        # Low-order all-zero point must be rejected fail-closed
        priv, _ = x25519_keygen()
        with self.assertRaises(CryptoError):
            x25519_shared(priv, bytes(32))

    def test_rfc8032_ed25519_vectors_and_malleability_rejection(self) -> None:
        # RFC 8032 Section 7.1 TEST 1 (empty message)
        sk1 = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
        pk1 = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        sig1 = bytes.fromhex(
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
            "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
        )
        self.assertEqual(ed25519_public_key(sk1), pk1)
        self.assertEqual(ed25519_sign(sk1, b""), sig1)
        self.assertTrue(ed25519_verify(pk1, b"", sig1))
        self.assertFalse(ed25519_verify(pk1, b"x", sig1))

        # RFC 8032 Section 7.1 TEST 2 (message = 0x72)
        sk2 = bytes.fromhex("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb")
        pk2 = bytes.fromhex("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c")
        sig2 = bytes.fromhex(
            "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
            "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"
        )
        self.assertEqual(ed25519_public_key(sk2), pk2)
        self.assertEqual(ed25519_sign(sk2, b"\x72"), sig2)
        self.assertTrue(ed25519_verify(pk2, b"\x72", sig2))

        # Non-canonical S >= L must fail closed
        L = (1 << 252) + 27742317777372353535851937790883648493
        s_val = int.from_bytes(sig1[32:], "little")
        bad_sig = sig1[:32] + (s_val + L).to_bytes(32, "little")
        self.assertFalse(ed25519_verify(pk1, b"", bad_sig))

    def test_chunked_envelope_tamper_and_truncation_rejected(self) -> None:
        dek = hashlib.sha256(b"test-dek").digest()
        payload = self.sample_mrxr * 4  # spans multiple 64 KiB chunks
        enc = encrypt_envelope_chunks(dek, "clip1", payload)
        self.assertEqual(decrypt_envelope_chunks(dek, "clip1", enc), payload)

        # Wrong ingestId AAD
        with self.assertRaises(CryptoError):
            decrypt_envelope_chunks(dek, "clip2", enc)
        # Bit flip in ciphertext
        tampered = bytearray(enc)
        tampered[40] ^= 0x01
        with self.assertRaises(CryptoError):
            decrypt_envelope_chunks(dek, "clip1", bytes(tampered))
        # Truncated EOF sentinel
        with self.assertRaises(CryptoError):
            decrypt_envelope_chunks(dek, "clip1", enc[:-52])

    def test_startup_rejects_ttl_above_72h_hard_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            puller = OfflinePuller(Path(tmp) / "archive")
            with self.assertRaises(ConfigError):
                EphemeralStagingStore(
                    Path(tmp) / "staging",
                    puller_x25519_pub=puller.x25519_pub,
                    puller_ed25519_pub=puller.ed25519_pub,
                    ttl_sec=MAX_TTL_SEC + 1,
                )
            with self.assertRaises(ConfigError):
                EphemeralStagingStore(
                    Path(tmp) / "staging",
                    puller_x25519_pub=puller.x25519_pub,
                    puller_ed25519_pub=puller.ed25519_pub,
                    ttl_sec=0,
                )

    def test_g5_1_full_cycle_crypto_shredding_and_zero_knowledge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock, puller, store = self._make_env(tmp)
            raw_sub = "sub_hash_deadbeef_01"
            staged = store.stage_clip(self.sample_mrxr, sub_hash=raw_sub, token_iat=clock.now)
            cid = staged["ingestId"]

            enc_path, key_path = store._clip_paths(cid)
            self.assertTrue(enc_path.exists())
            self.assertTrue(key_path.exists())

            # Snapshot ciphertext & key before nuke to test crypto-shredding & wrong-key rejection
            saved_enc = enc_path.read_bytes()
            saved_key = key_path.read_bytes()
            self.assertNotIn(b"MRXR", saved_enc)

            # Wrong puller private key CANNOT unwrap DEK (zero-knowledge staging proof)
            wrong_priv, _ = x25519_keygen()
            with self.assertRaises(CryptoError):
                unwrap_dek_x25519(saved_key, wrong_priv, cid)

            # Full atomic pull-verify-ack-delete
            result = puller.pull_and_ack(store)
            self.assertIsNotNone(result)
            self.assertEqual(result["ingestId"], cid)
            self.assertEqual(result["ack"]["state"], "NUKED")
            self.assertEqual(result["ack"]["idempotent"], False)
            self.assertEqual(Path(result["archivePath"]).read_bytes(), self.sample_mrxr)

            # Both .key and .enc MUST be unlinked
            self.assertFalse(key_path.exists())
            self.assertFalse(enc_path.exists())

            # Without .key, saved ciphertext cannot be decrypted (even with a random DEK)
            with self.assertRaises(CryptoError):
                decrypt_envelope_chunks(hashlib.sha256(b"guess").digest(), cid, saved_enc)

            # State row retains tombstone only and strips subHash
            state_row = store.get_clip_state(cid)
            self.assertEqual(state_row["state"], "NUKED")
            self.assertEqual(state_row["reason"], "PULLED_VERIFIED")
            self.assertNotIn("subHash", state_row)

            # Audit log passes strict zero-PII and hash-chain verification
            audit_res = verify_audit_log(
                store.audit_path,
                now=clock.now,
                forbidden_raw_tokens=[raw_sub, cid],
            )
            self.assertTrue(audit_res["ok"])
            self.assertEqual(audit_res["openStaged"], 0)
            self.assertEqual(audit_res["nukedCount"], 1)

    def test_g5_2_mid_pull_crash_lease_reverts_to_staged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock, puller, store = self._make_env(tmp)
            staged = store.stage_clip(self.sample_mrxr, sub_hash="sub_crash", token_iat=clock.now)
            cid = staged["ingestId"]

            lease1 = store.lease_next()
            self.assertEqual(lease1["ingestId"], cid)
            self.assertEqual(store.get_clip_state(cid)["state"], "LEASED")
            # Second concurrent lease gets None
            self.assertIsNone(store.lease_next())

            # Simulate puller crash -> advance clock past 120s lease TTL
            clock.advance(121)
            sweep = store.sweep_expired()
            self.assertEqual(sweep["leasesReverted"], 1)
            self.assertEqual(store.get_clip_state(cid)["state"], "STAGED")

            # Subsequent pull succeeds cleanly
            res = puller.pull_and_ack(store)
            self.assertEqual(res["ack"]["state"], "NUKED")

    def test_g5_3_post_nuke_idempotent_retry_and_gone_on_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock, puller, store = self._make_env(tmp)
            store.stage_clip(self.sample_mrxr, sub_hash="sub_idem", token_iat=clock.now)
            res = puller.pull_and_ack(store)
            receipt = res["receipt"]

            # Simulate dropped HTTP 200: retry exact same signed receipt -> idempotent success
            retry = store.ack_delete(receipt)
            self.assertTrue(retry["ok"])
            self.assertTrue(retry["idempotent"])
            self.assertEqual(retry["receiptHash"], res["ack"]["receiptHash"])
            self.assertEqual(retry["tombstoneChainHash"], res["ack"]["tombstoneChainHash"])

            # A different receipt for the same nuked clip -> 410 Gone
            other_receipt = puller.build_signed_receipt(
                ingest_id=receipt["ingestId"],
                lease_id=receipt["leaseId"],
                ciphertext_sha256=receipt["ciphertextSha256"],
                plaintext_sha256=receipt["plaintextSha256"],
                acked_at=receipt["ackedAt"] + 1,
            )
            with self.assertRaises(GoneError) as ctx:
                store.ack_delete(other_receipt)
            self.assertEqual(ctx.exception.status, 410)

    def test_g5_4_forged_mismatched_and_replayed_receipts_rejected_without_deleting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock, puller, store = self._make_env(tmp)
            staged = store.stage_clip(self.sample_mrxr, sub_hash="sub_forged", token_iat=clock.now)
            cid = staged["ingestId"]
            lease = store.lease_next()
            enc_path, key_path = store._clip_paths(cid)

            # 1. Forged signature from attacker key
            attacker = OfflinePuller(Path(tmp) / "attacker", clock=clock)
            forged = attacker.build_signed_receipt(
                ingest_id=cid,
                lease_id=lease["leaseId"],
                ciphertext_sha256=lease["ciphertextSha256"],
                plaintext_sha256=lease["plaintextSha256"],
            )
            with self.assertRaises(ReceiptVerificationError) as ctx:
                store.ack_delete(forged)
            self.assertEqual(ctx.exception.status, 403)

            # 2. Valid signature but mismatched plaintextSha256
            bad_hash = puller.build_signed_receipt(
                ingest_id=cid,
                lease_id=lease["leaseId"],
                ciphertext_sha256=lease["ciphertextSha256"],
                plaintext_sha256="0" * 64,
            )
            with self.assertRaises(ReceiptVerificationError):
                store.ack_delete(bad_hash)

            # 3. Valid signature but wrong leaseId
            bad_lease = puller.build_signed_receipt(
                ingest_id=cid,
                lease_id="f" * 32,
                ciphertext_sha256=lease["ciphertextSha256"],
                plaintext_sha256=lease["plaintextSha256"],
            )
            with self.assertRaises(ReceiptVerificationError):
                store.ack_delete(bad_lease)

            # Clip MUST remain intact and LEASED after all rejected attempts
            self.assertEqual(store.get_clip_state(cid)["state"], "LEASED")
            self.assertTrue(enc_path.exists())
            self.assertTrue(key_path.exists())

    def test_g5_5_ttl_auto_expiry_nukes_and_writes_tombstone(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock, _, store = self._make_env(tmp, ttl_sec=DEFAULT_TTL_SEC)
            staged = store.stage_clip(self.sample_mrxr, sub_hash="sub_ttl", token_iat=clock.now)
            cid = staged["ingestId"]
            enc_path, key_path = store._clip_paths(cid)

            clock.advance(DEFAULT_TTL_SEC + 1)
            sweep = store.sweep_expired()
            self.assertEqual(sweep["expiredNuked"], 1)
            self.assertFalse(enc_path.exists())
            self.assertFalse(key_path.exists())
            self.assertEqual(store.get_clip_state(cid)["reason"], "TTL_EXPIRED")

            audit_res = verify_audit_log(store.audit_path, now=clock.now)
            self.assertEqual(audit_res["openStaged"], 0)

    def test_g5_6_revocation_nukes_staged_and_leased_and_blocks_inflight_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock, puller, store = self._make_env(tmp)
            sub_a = "sub_revoke_a"
            sub_b = "sub_keep_b"
            c1 = store.stage_clip(self.sample_mrxr, sub_hash=sub_a, token_iat=clock.now)["ingestId"]
            c2 = store.stage_clip(self.sample_mrxr, sub_hash=sub_a, token_iat=clock.now)["ingestId"]
            c3 = store.stage_clip(self.sample_mrxr, sub_hash=sub_b, token_iat=clock.now)["ingestId"]

            # Lease c1 so we test revoking BOTH STAGED (c2) and LEASED (c1)
            lease_c1 = store.lease_next(ingest_id=c1)
            self.assertIsNotNone(lease_c1)

            revoke_ts = clock.now + 5
            clock.advance(5)
            rev = store.revoke(sub_hash=sub_a, revoked_at=revoke_ts)
            self.assertEqual(rev["nukedCount"], 2)
            self.assertEqual(set(rev["nukedIngestIds"]), {c1, c2})
            self.assertEqual(store.get_clip_state(c1)["reason"], "USER_REVOKED")
            self.assertEqual(store.get_clip_state(c2)["reason"], "USER_REVOKED")
            # Unrelated user c3 remains STAGED
            self.assertEqual(store.get_clip_state(c3)["state"], "STAGED")

            # Pull on previously leased revoked clip fails with 410 Gone
            with self.assertRaises(GoneError):
                store.pull_clip(c1, lease_c1["leaseId"])

            # In-flight upload token issued <= revoked_at is blocked (403)
            with self.assertRaises(RevokedError) as ctx:
                store.stage_clip(self.sample_mrxr, sub_hash=sub_a, token_iat=revoke_ts)
            self.assertEqual(ctx.exception.status, 403)

            # Fresh re-consented token issued AFTER revoked_at is permitted
            c4 = store.stage_clip(self.sample_mrxr, sub_hash=sub_a, token_iat=revoke_ts + 1)
            self.assertEqual(c4["state"], "STAGED")

            # Revocation directive queued for offline Pull CLI (salted subRef only, zero raw subHash)
            pending = json.loads(store.revocations_path.read_text(encoding="utf-8"))
            self.assertEqual(len(pending), 1)
            self.assertNotIn("subHash", pending[0])
            self.assertEqual(pending[0]["subRef"], store._salted_ref(sub_a))
            self.assertEqual(pending[0]["ingestId"], "*")

            # Pull remaining clips and verify audit chain
            while puller.pull_and_ack(store) is not None:
                pass
            audit_res = verify_audit_log(store.audit_path, now=clock.now, forbidden_raw_tokens=[sub_a, sub_b])
            self.assertEqual(audit_res["openStaged"], 0)
            self.assertEqual(audit_res["nukedCount"], 4)

    def test_g5_7_startup_orphan_sweep_quota_and_invalid_clip_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock, _, store = self._make_env(tmp, max_staged_clips=1)
            # Plant stray store-owned .part and unindexed .enc files (32-hex canonical IDs) simulating SIGKILL crash
            orphan_part = store.clips_dir / ("deadbeef" * 4 + ".enc.part")
            orphan_enc = store.clips_dir / ("0123456789abcdef" * 2 + ".enc")
            orphan_part.write_bytes(b"partial")
            orphan_enc.write_bytes(b"stray")

            rec = store.recover_on_startup()
            self.assertEqual(rec["orphansCleaned"], 2)
            self.assertFalse(orphan_part.exists())
            self.assertFalse(orphan_enc.exists())

            # Spoofed MP4 rejected fail-closed with 415 and zero files created
            with self.assertRaises(InvalidClipError) as ctx:
                store.stage_clip(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64, sub_hash="sub_mp4", token_iat=clock.now)
            self.assertEqual(ctx.exception.status, 415)
            self.assertEqual(list(store.clips_dir.iterdir()), [])

            # Stage 1 clip -> fills max_staged_clips=1 -> 2nd clip rejected with 507
            store.stage_clip(self.sample_mrxr, sub_hash="sub_q1", token_iat=clock.now)
            with self.assertRaises(StorageQuotaError) as ctx2:
                store.stage_clip(self.sample_mrxr, sub_hash="sub_q2", token_iat=clock.now)
            self.assertEqual(ctx2.exception.status, 507)

    def test_g5_8_audit_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock, puller, store = self._make_env(tmp)
            store.stage_clip(self.sample_mrxr, sub_hash="sub_audit", token_iat=clock.now)
            puller.pull_and_ack(store)
            self.assertTrue(verify_audit_log(store.audit_path, now=clock.now)["ok"])

            # Tamper a single character in audit.ndjson -> verify_audit_log MUST fail closed
            raw = store.audit_path.read_text(encoding="utf-8")
            tampered = raw.replace('"PULLED_VERIFIED"', '"TTL_EXPIRED____"', 1)
            store.audit_path.write_text(tampered, encoding="utf-8")
            with self.assertRaises(EphemeralStoreError) as ctx:
                verify_audit_log(store.audit_path, now=clock.now)
            self.assertEqual(ctx.exception.code, "AUDIT_CHAIN_BROKEN")


if __name__ == "__main__":
    unittest.main()
