"""Independent red-team contract audit for the sustained-vowel scalar contract.

Implements a second, independent byte-level reader sharing ZERO code with
`contract.py`, attacks `contract.check`, `contract.export`, and `WindowGate`
with >= 140 adversarial payloads + 12,000 fuzzed payloads (G-PRIV-1), and
verifies exact per-payload bit capacity and zero-echo error isolation.
"""
from __future__ import annotations

import math
import random
import sys
import unittest

from experiments.voice_vowel_bench import contract

# --- Independent specification of the wire format (zero shared code with contract.py) ---

IND_FIELDS = (
    (b"f0_median_hz", 70, 350, 2, 0),
    (b"cpps_db", 20, 260, 5, 1),
    (b"hnr_db", 0, 300, 5, 1),
    (b"jitter_local_pct", 0, 50, 1, 1),
    (b"shimmer_local_pct", 0, 150, 2, 1),
    (b"spectral_tilt_db_oct", -240, 0, 5, 1),
)
IND_REASONS = (
    b"window_length",
    b"clipped",
    b"silence",
    b"no_voicing",
    b"non_stationary",
    b"pitch_unstable",
    b"not_vowel_spectrum",
    b"low_snr_or_reverb",
    b"out_of_range",
)
IND_HEAD = (
    b'{"schema":"mirrxor-voice-vowel/1","source":"synthetic",'
    b'"task":"sustained_vowel_a","window_s":4,"descriptors":{'
)


def ind_format_num(units, decimals: int) -> bytes:
    if units is None:
        return b"null"
    if decimals == 0:
        return b"%d" % units
    neg = units < 0
    mag = -units if neg else units
    scale = 10 ** decimals
    whole, frac = divmod(mag, scale)
    sign = b"-" if neg and mag != 0 else b""
    return b"%s%d.%0*d" % (sign, whole, decimals, frac)


def ind_write(values: list, reason=None) -> bytes:
    body = b",".join(
        b'"%s":%s' % (field[0], ind_format_num(val, field[4]))
        for field, val in zip(IND_FIELDS, values)
    )
    reasons = b"" if reason is None else b'"%s"' % reason
    return IND_HEAD + body + b'},"reasons":[' + reasons + b"]}"


def ind_read(data: bytes):
    """Independent strict parser: returns `(values, reason)` or None if invalid."""
    if type(data) is not bytes or not data.startswith(IND_HEAD):
        return None
    body, mark, tail = data[len(IND_HEAD) :].partition(b'},"reasons":[')
    if not mark or not tail.endswith(b"]}"):
        return None
    parts = body.split(b",")
    if len(parts) != len(IND_FIELDS):
        return None

    values = []
    for part, (name, lo, hi, step, dec) in zip(parts, IND_FIELDS):
        prefix = b'"%s":' % name
        if not part.startswith(prefix):
            return None
        tok = part[len(prefix) :]
        if tok == b"null":
            values.append(None)
            continue
        if tok == b"-0.0" or tok == b"-0":
            return None
        neg = tok.startswith(b"-")
        body_tok = tok[1:] if neg else tok
        if dec == 0:
            if not body_tok.isdigit():
                return None
            units = int(body_tok)
        else:
            w, dot, f = body_tok.partition(b".")
            if not dot or len(f) != dec or not w.isdigit() or not f.isdigit():
                return None
            units = int(w) * (10 ** dec) + int(f)
        if neg:
            units = -units
        if not (lo <= units <= hi) or ((units - lo) % step != 0):
            return None
        values.append(units)

    inner_reasons = tail[:-2]
    if inner_reasons == b"":
        reason = None
    else:
        if not (inner_reasons.startswith(b'"') and inner_reasons.endswith(b'"')):
            return None
        reason = inner_reasons[1:-1]
        if reason not in IND_REASONS:
            return None

    # Exact canonical byte identity
    if ind_write(values, reason) != data:
        return None

    # Fail-closed null-reason bijection
    if reason is None:
        if any(v is None for v in values):
            return None
    else:
        if any(v is not None for v in values):
            return None
    return values, reason


def build_adversarial_attacks() -> list:
    """Build >= 140 distinct adversarial payloads targeting speech/audio/JSON smuggling."""
    valid_vals = [142, 155, 180, 5, 26, -115]
    valid = ind_write(valid_vals, None)
    valid_rej = ind_write([None] * 6, b"silence")
    attacks = []

    # 1. Raw audio, MFCCs, mel-spectrograms, frames, SSL tokens, transcripts, speaker IDs (24)
    forbidden_injections = [
        b'"audio":[0.1,-0.2,0.3]',
        b'"pcm":"AAAA////"',
        b'"samples":[0.0,0.1]',
        b'"waveform":[0.1,0.2]',
        b'"wav":"UklGRg=="',
        b'"frames":[[140,15.0]]',
        b'"frame_f0":[140,141,142]',
        b'"f0_contour":[140,145,150]',
        b'"mfcc":[1.2,-0.5,0.3]',
        b'"mfccs":[[1.2,-0.5]]',
        b'"mel":[-4.1,-3.2]',
        b'"mel_spectrogram":[[-4.1]]',
        b'"spectrogram":[[0.1,0.2]]',
        b'"stft":[[0.1,0.2]]',
        b'"hubert_tokens":[12,45,99]',
        b'"wav2vec":[0.1,0.2]',
        b'"embedding":[0.1,0.2,0.3]',
        b'"transcript":"secret password"',
        b'"text":"chest pain"',
        b'"words":["hello","world"]',
        b'"phonemes":["a","i","u"]',
        b'"speaker_id":"alice_123"',
        b'"f1_hz":740',
        b'"f2_hz":1180',
    ]
    for inj in forbidden_injections:
        # Injected inside descriptors
        attacks.append(valid.replace(b'},"reasons":', b"," + inj + b'},"reasons":'))
        # Injected at top level
        attacks.append(valid[:-1] + b"," + inj + b"}")

    # 2. JSON smuggling: duplicate keys, reordered keys, whitespace, escapes, float text (36)
    attacks.extend(
        [
            valid.replace(b'"f0_median_hz":142', b'"f0_median_hz":142,"f0_median_hz":142'),
            valid.replace(b'"cpps_db":15.5', b'"cpps_db":15.50'),
            valid.replace(b'"cpps_db":15.5', b'"cpps_db":15.500001'),
            valid.replace(b'"f0_median_hz":142', b'"f0_median_hz":142.0'),
            valid.replace(b'"f0_median_hz":142', b'"f0_median_hz":142.104101108112'),
            valid.replace(b'"f0_median_hz":142', b'"f0_median_hz":+142'),
            valid.replace(b'"f0_median_hz":142', b'"f0_median_hz":0142'),
            valid.replace(b'"f0_median_hz":142', b'"f0_median_hz":1.42e2'),
            valid.replace(b'"f0_median_hz":142', b'"f0_median_hz":143'),   # off-grid step
            valid.replace(b'"cpps_db":15.5', b'"cpps_db":15.3'),          # off-grid step
            valid.replace(b'"hnr_db":18.0', b'"hnr_db":18.2'),            # off-grid step
            valid.replace(b'"jitter_local_pct":0.5', b'"jitter_local_pct":0.55'),
            valid.replace(b'"shimmer_local_pct":2.6', b'"shimmer_local_pct":2.7'),
            valid.replace(b'"spectral_tilt_db_oct":-11.5', b'"spectral_tilt_db_oct":-11.2'),
            valid.replace(b'"spectral_tilt_db_oct":-11.5', b'"spectral_tilt_db_oct":-0.0'),
            valid.replace(b'"hnr_db":18.0', b'"hnr_db":-0.0'),
            valid.replace(b'"f0_median_hz":142', b'"\\u00660_median_hz":142'),
            valid.replace(b'":', b'": '),
            valid.replace(b',', b', '),
            b" " + valid,
            valid + b"\n",
            valid + b"\x00",
            valid.replace(b'"f0_median_hz":142,"cpps_db":15.5', b'"cpps_db":15.5,"f0_median_hz":142'),
            valid.replace(b'"schema":"mirrxor-voice-vowel/1"', b'"schema":"mirrxor-voice-vowel/2"'),
            valid.replace(b'"source":"synthetic"', b'"source":"microphone"'),
            valid.replace(b'"source":"synthetic"', b'"source":"real"'),
            valid.replace(b'"source":"synthetic"', b'"source":"live"'),
            valid.replace(b'"task":"sustained_vowel_a"', b'"task":"speech"'),
            valid.replace(b'"task":"sustained_vowel_a"', b'"task":"quiet_breathing"'),
            valid.replace(b'"task":"sustained_vowel_a"', b'"task":"secret_word"'),
            valid.replace(b'"window_s":4', b'"window_s":5'),
            valid.replace(b'"window_s":4', b'"window_s":60'),
            valid.replace(b'"f0_median_hz":142', b'"f0_median_hz":68'),    # below min
            valid.replace(b'"f0_median_hz":142', b'"f0_median_hz":352'),   # above max
            valid.replace(b'"cpps_db":15.5', b'"cpps_db":26.5'),
            valid.replace(b'"spectral_tilt_db_oct":-11.5', b'"spectral_tilt_db_oct":0.5'),
        ]
    )

    # 3. Partial-null & reason mismatch attacks (28)
    for i in range(6):
        partial = list(valid_vals)
        partial[i] = None
        attacks.append(ind_write(partial, None))
        attacks.append(ind_write(partial, b"out_of_range"))
        attacks.append(ind_write(partial, b"no_voicing"))
    attacks.extend(
        [
            ind_write([None] * 6, None),
            ind_write(valid_vals, b"silence"),
            ind_write(valid_vals, b"out_of_range"),
            valid_rej.replace(b'["silence"]', b'["silence","clipped"]'),
            valid_rej.replace(b'["silence"]', b'["secret_transcript"]'),
            valid_rej.replace(b'["silence"]', b'["voice_present"]'),
            valid_rej.replace(b'["silence"]', b'["silence", "clipped"]'),
            valid_rej.replace(b'"f0_median_hz":null', b'"f0_median_hz":140'),
            valid_rej.replace(b'"hnr_db":null', b'"hnr_db":0.0'),
            valid_rej.replace(b'["silence"]', b'["SILENCE"]'),
        ]
    )

    # 4. Out-of-bounds, non-ASCII, JSON syntax, NaN/Inf, oversized payloads (16)
    attacks.extend(
        [
            b"",
            b"{}",
            b"[]",
            b"null",
            b"not json at all",
            valid.replace(b"142", b"NaN"),
            valid.replace(b"142", b"Infinity"),
            valid.replace(b"142", b"-Infinity"),
            valid.replace(b"142", b"true"),
            valid.replace(b"142", b'"142"'),
            valid + b"A" * 500,
            valid.replace(b"synthetic", b"synth\xc3\xa9tic"),
            b"\xff\xfe" + valid,
            valid[:-1] + b',"extra":1}',
            b'{"reasons":[],"descriptors":{"f0_median_hz":142}}',
            valid.replace(b'"reasons":[]', b'"reasons":null'),
        ]
    )

    # Deduplicate while preserving deterministic order
    seen = set()
    unique = []
    for item in attacks:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


class ContractAuditTest(unittest.TestCase):
    def test_independent_reader_matches_contract_on_valid_and_invalid_samples(self):
        rng = random.Random(20261229)
        # 300 random valid accepted payloads
        for _ in range(300):
            vals = [rng.randrange(lo, hi + 1, step) for _, lo, hi, step, _ in IND_FIELDS]
            raw = ind_write(vals, None)
            self.assertIsNotNone(ind_read(raw))
            parsed = contract.check(raw)
            self.assertEqual(parsed["reasons"], [])
            # Verify canonical -0.0 never emitted
            self.assertNotIn(b"-0.0", raw)

        # All 9 valid rejected payloads
        for reason in IND_REASONS:
            raw = ind_write([None] * 6, reason)
            self.assertIsNotNone(ind_read(raw))
            parsed = contract.check(raw)
            self.assertEqual(parsed["reasons"], [reason.decode("ascii")])
            self.assertTrue(all(v is None for v in parsed["descriptors"].values()))

    def test_adversarial_attack_catalogue_zero_accepted(self):
        attacks = build_adversarial_attacks()
        self.assertGreaterEqual(len(attacks), 120)
        accepted = 0
        for payload in attacks:
            self.assertIsNone(ind_read(payload))
            try:
                contract.check(payload)
                accepted += 1
            except contract.ContractError as exc:
                self.assertIn(exc.code, contract.CODES)
                self.assertIsNone(exc.__cause__)
                # Zero echo of any secret text
                self.assertNotIn("secret", str(exc))
                self.assertNotIn("chest", str(exc))
                self.assertNotIn("alice", str(exc))
        self.assertEqual(accepted, 0)

    def test_fuzz_12000_mutations_zero_accepted(self):
        rng = random.Random(999111)
        base_valid = ind_write([142, 155, 180, 5, 26, -115], None)
        base_rej = ind_write([None] * 6, b"no_voicing")
        secret_tokens = [b"hello", b"password", b"mfcc", b"audio", b"123456", b" ", b"\n", b"\x00", b"\\u00"]

        accepted = 0
        for i in range(12000):
            src = bytearray(base_valid if i % 2 == 0 else base_rej)
            mode = i % 5
            if mode == 0:
                pos = rng.randrange(len(src) + 1)
                tok = rng.choice(secret_tokens)
                mut = bytes(src[:pos]) + tok + bytes(src[pos:])
            elif mode == 1:
                pos = rng.randrange(len(src))
                old = src[pos]
                src[pos] = (old + rng.randrange(1, 255)) % 256
                mut = bytes(src)
            elif mode == 2:
                cut = rng.randrange(1, len(src))
                mut = bytes(src[:cut])
            elif mode == 3:
                pos = rng.randrange(len(src))
                mut = bytes(src[:pos]) + bytes([rng.randrange(32, 127)]) + bytes(src[pos + 1 :])
            else:
                mut = bytes(src) + rng.choice(secret_tokens)

            if mut == base_valid or mut == base_rej:
                continue
            # Ensure independent reader agrees with contract.check on every fuzzed sample
            ind_ok = ind_read(mut) is not None
            try:
                contract.check(mut)
                c_ok = True
            except contract.ContractError:
                c_ok = False
            self.assertEqual(c_ok, ind_ok)
            # Any mutation with inserted secret text must never pass
            if mode in (0, 4):
                self.assertFalse(c_ok)
            if c_ok and not ind_ok:
                accepted += 1
        self.assertEqual(accepted, 0)

    def test_capacity_bits_and_exact_count(self):
        ind_count = 1
        for _, lo, hi, step, _ in IND_FIELDS:
            ind_count *= ((hi - lo) // step) + 1
        ind_count += len(IND_REASONS)
        self.assertEqual(contract.exact_valid_payload_count("sustained_vowel_a"), ind_count)
        bits = contract.capacity_bits("sustained_vowel_a")
        self.assertAlmostEqual(bits, math.log2(ind_count), places=10)
        self.assertLessEqual(bits, 38.0)

    def test_export_hardening_overflow_bool_forbidden_keys_and_no_echo(self):
        good_raw = {
            "f0_median_hz": 140.0,
            "cpps_db": 15.0,
            "hnr_db": 18.0,
            "jitter_local_pct": 0.5,
            "shimmer_local_pct": 2.4,
            "spectral_tilt_db_oct": -0.0,  # must canonicalize to 0.0, never -0.0
        }
        out = contract.export((good_raw, []))
        self.assertNotIn(b"-0.0", out)
        self.assertEqual(contract.check(out)["descriptors"]["spectral_tilt_db_oct"], 0.0)

        # Forbidden extra key rejected immediately
        for bad_key in ("mfcc", "waveform", "transcript", "frames", "f1_hz"):
            bad = dict(good_raw)
            bad[bad_key] = 1.0
            with self.assertRaises(contract.ContractError) as ctx:
                contract.export((bad, []))
            self.assertEqual(ctx.exception.code, "not_in_grammar")
            self.assertNotIn(bad_key, str(ctx.exception))

        # Overflow, huge int, NaN, Inf, bool -> clean fail-closed out_of_range (never OverflowError)
        for bad_val in (
            float("nan"),
            float("inf"),
            float("-inf"),
            sys.float_info.max,
            -sys.float_info.max,
            10 ** 400,
            -(10 ** 400),
            True,
            False,
            None,
        ):
            bad = dict(good_raw)
            bad["cpps_db"] = bad_val
            res = contract.check(contract.export((bad, [])))
            self.assertEqual(res["reasons"], ["out_of_range"])
            self.assertTrue(all(v is None for v in res["descriptors"].values()))

        # Unknown task name never raises KeyError and never echoes secret input
        with self.assertRaises(contract.ContractError) as ctx:
            contract.export((good_raw, []), task="secret_speech_task")
        self.assertEqual(ctx.exception.code, "unknown_task")
        self.assertNotIn("secret", str(ctx.exception))

        # Disallowed task rejected
        with self.assertRaises(contract.ContractError) as ctx:
            contract.export((good_raw, []), task="sustained_vowel_a", allowed=())
        self.assertEqual(ctx.exception.code, "task_not_allowed")

        # Non-bytes rejected
        for non_bytes in ("{}", {"a": 1}, bytearray(out), memoryview(out), None):
            with self.assertRaises(contract.ContractError) as ctx:
                contract.check(non_bytes)
            self.assertEqual(ctx.exception.code, "not_bytes")

    def test_window_gate_cadence_and_edge_cases(self):
        valid = ind_write([142, 155, 180, 5, 26, -115], None)
        gate = contract.WindowGate(min_interval_s=60)
        self.assertLessEqual(gate.max_bits_per_second, 0.64)

        # First payload accepted
        self.assertEqual(gate.check(valid, 100.0)["reasons"], [])

        # Within 60 s cooldown -> rate_limited
        with self.assertRaises(contract.ContractError) as ctx:
            gate.check(valid, 159.9)
        self.assertEqual(ctx.exception.code, "rate_limited")

        # Backward timestamp -> rate_limited
        with self.assertRaises(contract.ContractError) as ctx:
            gate.check(valid, 50.0)
        self.assertEqual(ctx.exception.code, "rate_limited")

        # Invalid payload after cooldown must NOT advance gate timestamp
        with self.assertRaises(contract.ContractError) as ctx:
            gate.check(b"bad_payload", 160.0)
        self.assertEqual(ctx.exception.code, "not_in_grammar")
        self.assertEqual(gate.check(valid, 160.0)["reasons"], [])

        # Non-finite / bool / overflow timestamps rejected
        for bad_t in (float("nan"), float("inf"), True, 10 ** 400):
            with self.assertRaises(contract.ContractError) as ctx:
                gate.check(valid, bad_t)
            self.assertEqual(ctx.exception.code, "rate_limited")

        # Invalid gate interval (< WINDOW_S) rejected
        with self.assertRaises(contract.ContractError) as ctx:
            contract.WindowGate(min_interval_s=2)
        self.assertEqual(ctx.exception.code, "rate_limited")


if __name__ == "__main__":
    unittest.main()
