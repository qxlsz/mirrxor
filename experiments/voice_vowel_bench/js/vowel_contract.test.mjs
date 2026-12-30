import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  SCHEMA,
  SOURCE,
  RATE,
  WINDOW_S,
  N_SAMPLES,
  MIN_COOLDOWN_S,
  DESCRIPTORS,
  CLEARED,
  REJECTED,
  CODES,
  MAX_BYTES,
  ContractError,
  exactValidPayloadCount,
  capacityBits,
  checkPayload,
  check,
  exportPayload,
  WindowGate,
  describeVowel,
  extractPayload,
  fitPersonalBaseline,
  scoreVocalLoad,
} from "./vowel_contract.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const CORE_PATH = path.join(__dirname, "vowel_contract.mjs");
const toBytes = (s) => Uint8Array.from(s, (c) => c.charCodeAt(0));

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function synthOfflineVowelF32({
  seed = 101,
  f0Hz = 120,
  f1Hz = 700,
  f2Hz = 1150,
  f3Hz = 2500,
  breath = 0.025,
  jitterSd = 0.0025,
  shimmerSd = 0.012,
  tilt = 0.58,
  nSamples = N_SAMPLES,
} = {}) {
  const rand = mulberry32(seed);
  const gauss = () => {
    const u1 = Math.max(1e-12, rand());
    const u2 = rand();
    return Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
  };
  const biquad = (freq, bw) => {
    const r = Math.exp((-Math.PI * bw) / RATE);
    const a1 = -2 * r * Math.cos((2 * Math.PI * freq) / RATE);
    const a2 = r * r;
    const b0 = (1 - r) * Math.sqrt(Math.max(1e-6, 1 - 2 * r * Math.cos((4 * Math.PI * freq) / RATE) + r * r));
    return [b0, a1, a2];
  };
  const [b01, a11, a21] = biquad(f1Hz, 85);
  const [b02, a12, a22] = biquad(f2Hz, 115);
  const [b03, a13, a23] = biquad(f3Hz, 180);
  const hpfK = Math.exp((-2 * Math.PI * 100) / RATE);
  const t0Nom = RATE / f0Hz;

  let lp1 = 0, lp2 = 0, f11 = 0, f12 = 0, f21 = 0, f22 = 0, f31 = 0, f32 = 0, px = 0, py = 0;
  let phase = 0;
  let tCyc = t0Nom * (1 + Math.max(-0.08, Math.min(0.08, gauss() * jitterSd)));
  let invT = 1 / tCyc;
  let amp = Math.max(0.7, Math.min(1.3, 1 + gauss() * shimmerSd));

  const out = new Float64Array(nSamples);
  for (let i = 0; i < nSamples; i++) {
    let g = 0;
    if (phase < 0.42) {
      const u = phase / 0.42;
      g = amp * 4.8 * u * (1 - u);
    } else if (phase < 0.6) {
      const u = (phase - 0.42) / 0.18;
      g = -amp * 9.6 * u * (1 - u);
    }
    const x = g + breath * (phase < 0.62 ? 1.25 : 0.45) * gauss();
    lp1 = (1 - tilt) * x + tilt * lp1;
    lp2 = (1 - tilt) * lp1 + tilt * lp2;
    const y1 = b01 * lp2 - a11 * f11 - a21 * f12;
    f12 = f11; f11 = y1;
    const y2 = b02 * y1 - a12 * f21 - a22 * f22;
    f22 = f21; f21 = y2;
    const y3 = b03 * y2 - a13 * f31 - a23 * f32;
    f32 = f31; f31 = y3;
    const yh = y3 - px + hpfK * py;
    px = y3; py = yh;
    out[i] = yh;

    phase += invT;
    if (phase >= 1) {
      phase -= 1;
      tCyc = t0Nom * (1 + Math.max(-0.08, Math.min(0.08, gauss() * jitterSd)));
      invT = 1 / tCyc;
      amp = Math.max(0.7, Math.min(1.3, 1 + gauss() * shimmerSd));
    }
  }
  const fade = Math.min(Math.trunc(0.12 * RATE), nSamples);
  for (let i = 0; i < fade; i++) {
    const w = 0.5 - 0.5 * Math.cos((Math.PI * i) / fade);
    out[i] *= w;
    out[nSamples - 1 - i] *= w;
  }
  let sq = 0;
  for (let i = 0; i < nSamples; i++) sq += out[i] * out[i];
  let gain = 0.16 / Math.sqrt(sq / nSamples);
  let peak = 0;
  for (let i = 0; i < nSamples; i++) peak = Math.max(peak, Math.abs(out[i]) * gain);
  if (peak > 0.85) gain *= 0.85 / peak;
  const outF32 = new Float32Array(nSamples);
  for (let i = 0; i < nSamples; i++) outF32[i] = out[i] * gain;
  return outF32;
}

test("P3/P4: browser-pure zero-dep isolation and < 20 KB size", () => {
  const src = fs.readFileSync(CORE_PATH, "utf8");
  const sizeBytes = fs.statSync(CORE_PATH).size;
  assert.ok(sizeBytes < 20000, `vowel_contract.mjs must be < 20,000 bytes, got ${sizeBytes}`);

  const forbiddenPatterns = [
    /\bimport\s+.*from\s+["']/,
    /\bnode:/,
    /\brequire\s*\(/,
    /\bprocess\b/,
    /\bBuffer\b/,
    /\bgetUserMedia\b/,
    /\bmediaDevices\b/,
    /\bAudioContext\b/,
    /\bwebkitAudioContext\b/,
    /\bfetch\s*\(/,
    /\bXMLHttpRequest\b/,
    /\bWebSocket\b/,
    /\bSpeechRecognition\b/i,
  ];
  for (const re of forbiddenPatterns) {
    assert.equal(re.test(src), false, `Forbidden browser/privacy symbol matched: ${re}`);
  }

  const forbiddenFields = new Set([
    "audio", "pcm", "waveform", "frames", "mfcc", "mel", "transcript", "words", "f1_hz", "f2_hz",
  ]);
  for (const k of Object.keys(DESCRIPTORS)) {
    assert.equal(forbiddenFields.has(k), false);
  }
  assert.equal(Object.keys(DESCRIPTORS).length, 6);
});

test("Contract bit-budget, grammar round-trip, and export hardening", () => {
  assert.equal(SCHEMA, "mirrxor-voice-vowel/1");
  assert.equal(SOURCE, "synthetic");
  assert.equal(RATE, 8000);
  assert.equal(WINDOW_S, 4);
  assert.equal(N_SAMPLES, 32000);
  assert.equal(MIN_COOLDOWN_S, 60);
  assert.equal(exactValidPayloadCount("sustained_vowel_a"), 80043279885);
  assert.ok(Math.abs(capacityBits("sustained_vowel_a") - Math.log2(80043279885)) < 1e-12);
  assert.ok(capacityBits("sustained_vowel_a") <= 38.0);
  assert.equal(check, checkPayload);

  const goodRaw = {
    f0_median_hz: 140.0,
    cpps_db: 15.0,
    hnr_db: 18.0,
    jitter_local_pct: 0.5,
    shimmer_local_pct: 2.4,
    spectral_tilt_db_oct: -0.0,
  };
  const encoded = exportPayload([goodRaw, []]);
  assert.ok(encoded instanceof Uint8Array);
  assert.ok(encoded.length <= MAX_BYTES);
  const text = String.fromCharCode(...encoded);
  assert.equal(text.includes("-0.0"), false);
  const parsed = checkPayload(encoded);
  assert.deepEqual(parsed.reasons, []);
  assert.equal(parsed.descriptors.spectral_tilt_db_oct, 0.0);

  // All 9 closed rejection codes round-trip as all-null
  for (const reason of REJECTED) {
    const rejBytes = exportPayload([{}, [reason]]);
    const rej = checkPayload(rejBytes);
    assert.deepEqual(rej.reasons, [reason]);
    for (const v of Object.values(rej.descriptors)) assert.equal(v, null);
  }

  // Forbidden keys fail closed with zero echo
  for (const badKey of ["mfcc", "waveform", "transcript", "frames", "f1_hz"]) {
    assert.throws(
      () => exportPayload([{ ...goodRaw, [badKey]: 1.0 }, []]),
      (e) => e instanceof ContractError && e.code === "not_in_grammar" && !e.message.includes(badKey),
    );
  }

  // Non-finite, overflow, bool, null -> clean out_of_range fail-closed payload
  for (const badVal of [NaN, Infinity, -Infinity, Number.MAX_VALUE, -Number.MAX_VALUE, true, false, null, undefined, "15.0"]) {
    const out = checkPayload(exportPayload([{ ...goodRaw, cpps_db: badVal }, []]));
    assert.deepEqual(out.reasons, ["out_of_range"]);
    for (const v of Object.values(out.descriptors)) assert.equal(v, null);
  }

  // Unknown task never echoes secret text
  assert.throws(
    () => exportPayload([goodRaw, []], "secret_speech_task"),
    (e) => e instanceof ContractError && e.code === "unknown_task" && !e.message.includes("secret"),
  );
  assert.throws(
    () => exportPayload([goodRaw, []], "sustained_vowel_a", []),
    (e) => e instanceof ContractError && e.code === "task_not_allowed",
  );

  // Non-Uint8Array rejected with not_bytes
  for (const bad of ["{}", { a: 1 }, [1, 2], new ArrayBuffer(8), new Float32Array(4), null, undefined]) {
    assert.throws(
      () => checkPayload(bad),
      (e) => e instanceof ContractError && e.code === "not_bytes",
    );
  }

  // Trailing newline, non-ASCII, duplicate keys, whitespace rejected
  for (const badBytes of [
    toBytes(text + "\n"),
    toBytes(" " + text),
    toBytes(text.replace('"f0_median_hz":140', '"f0_median_hz":140,"f0_median_hz":140')),
    toBytes(text.replace('"cpps_db":15.0', '"cpps_db":15.00')),
    new Uint8Array([...encoded, 0xff]),
  ]) {
    assert.throws(
      () => checkPayload(badBytes),
      (e) => e instanceof ContractError && CODES.includes(e.code),
    );
  }
});

test("WindowGate 60 s cadence limit and non-advancing error handling", () => {
  const valid = exportPayload([
    { f0_median_hz: 142, cpps_db: 15.5, hnr_db: 18.0, jitter_local_pct: 0.5, shimmer_local_pct: 2.6, spectral_tilt_db_oct: -11.5 },
    [],
  ]);
  const gate = new WindowGate({ allowed: CLEARED, minIntervalS: 60 });
  assert.ok(gate.maxBitsPerSecond <= 0.64);

  assert.deepEqual(gate.check(valid, 100.0).reasons, []);
  assert.throws(() => gate.check(valid, 159.9), (e) => e instanceof ContractError && e.code === "rate_limited");
  assert.throws(() => gate.check(valid, 50.0), (e) => e instanceof ContractError && e.code === "rate_limited");

  // Invalid payload after cooldown must NOT advance gate timestamp
  assert.throws(() => gate.check(toBytes("bad_payload"), 160.0), (e) => e instanceof ContractError && e.code === "not_in_grammar");
  assert.deepEqual(gate.check(valid, 160.0).reasons, []);

  for (const badT of [NaN, Infinity, -Infinity, true, null, "160"]) {
    assert.throws(() => gate.check(valid, badT), (e) => e instanceof ContractError && e.code === "rate_limited");
  }
  assert.throws(() => new WindowGate({ minIntervalS: 2 }), (e) => e instanceof ContractError && e.code === "rate_limited");
});

test("Offline Float32Array extractor recovers F0, vocal-load shifts, and rejects decoys fail-closed", () => {
  const baseMale = synthOfflineVowelF32({ seed: 101, f0Hz: 120, breath: 0.025, jitterSd: 0.0025, shimmerSd: 0.012, tilt: 0.58 });
  const loadMale = synthOfflineVowelF32({ seed: 102, f0Hz: 120, breath: 0.11, jitterSd: 0.0095, shimmerSd: 0.036, tilt: 0.72 });
  const baseFemale = synthOfflineVowelF32({ seed: 103, f0Hz: 220, f1Hz: 800, f2Hz: 1300, f3Hz: 2750, breath: 0.025, jitterSd: 0.0025, shimmerSd: 0.012, tilt: 0.58 });

  const pBm = checkPayload(extractPayload(baseMale));
  const pLm = checkPayload(extractPayload(loadMale));
  const pBf = checkPayload(extractPayload(baseFemale));
  assert.deepEqual(pBm.reasons, []);
  assert.deepEqual(pLm.reasons, []);
  assert.deepEqual(pBf.reasons, []);
  assert.ok(Math.abs(pBm.descriptors.f0_median_hz - 120) <= 4);
  assert.ok(Math.abs(pBf.descriptors.f0_median_hz - 220) <= 4);
  assert.ok(pLm.descriptors.cpps_db < pBm.descriptors.cpps_db);
  assert.ok(pLm.descriptors.hnr_db < pBm.descriptors.hnr_db);
  assert.ok(pLm.descriptors.jitter_local_pct > pBm.descriptors.jitter_local_pct);
  assert.ok(pLm.descriptors.shimmer_local_pct > pBm.descriptors.shimmer_local_pct);

  // Offline Float32Array decoys must fail closed
  const shortWave = new Float32Array(RATE * 2);
  assert.deepEqual(checkPayload(extractPayload(shortWave)).reasons, ["window_length"]);

  const nanWave = new Float32Array(N_SAMPLES);
  nanWave[100] = NaN;
  assert.deepEqual(checkPayload(extractPayload(nanWave)).reasons, ["out_of_range"]);

  const silenceWave = new Float32Array(N_SAMPLES);
  assert.deepEqual(checkPayload(extractPayload(silenceWave)).reasons, ["silence"]);

  const clippedWave = new Float32Array(N_SAMPLES);
  clippedWave.fill(0.995);
  assert.deepEqual(checkPayload(extractPayload(clippedWave)).reasons, ["clipped"]);

  const sineWave = Float32Array.from({ length: N_SAMPLES }, (_, i) => 0.2 * Math.sin((2 * Math.PI * 180 * i) / RATE));
  assert.deepEqual(checkPayload(extractPayload(sineWave)).reasons, ["not_vowel_spectrum"]);

  const rand = mulberry32(77);
  const noiseWave = Float32Array.from({ length: N_SAMPLES }, () => (rand() * 2 - 1) * 0.2);
  assert.deepEqual(checkPayload(extractPayload(noiseWave)).reasons, ["no_voicing"]);

  const [raw] = describeVowel(baseMale);
  assert.equal(Object.keys(raw).length, 6);
});

test("Within-person baseline normalizer strictly requires personal calibration and rejects uncalibrated use", () => {
  const cal1 = extractPayload(synthOfflineVowelF32({ seed: 201, f0Hz: 135, breath: 0.03, jitterSd: 0.003, shimmerSd: 0.015, tilt: 0.6 }));
  const cal2 = extractPayload(synthOfflineVowelF32({ seed: 202, f0Hz: 134, breath: 0.032, jitterSd: 0.0032, shimmerSd: 0.016, tilt: 0.61 }));
  const cal3 = extractPayload(synthOfflineVowelF32({ seed: 203, f0Hz: 136, breath: 0.028, jitterSd: 0.0028, shimmerSd: 0.014, tilt: 0.59 }));
  const rej = extractPayload(new Float32Array(N_SAMPLES));

  const baseline = fitPersonalBaseline([cal1, rej, cal2, cal3]);
  assert.equal(baseline.nCal, 3);

  const evalBase = extractPayload(synthOfflineVowelF32({ seed: 204, f0Hz: 135, breath: 0.031, jitterSd: 0.003, shimmerSd: 0.015, tilt: 0.6 }));
  const evalLoad = extractPayload(synthOfflineVowelF32({ seed: 205, f0Hz: 138, breath: 0.12, jitterSd: 0.01, shimmerSd: 0.04, tilt: 0.72 }));

  const sBase = scoreVocalLoad(evalBase, baseline);
  const sLoad = scoreVocalLoad(evalLoad, baseline);
  const sRej = scoreVocalLoad(rej, baseline);

  assert.equal(sBase.accepted, true);
  assert.equal(sBase.loadedFull, false);
  assert.equal(sLoad.accepted, true);
  assert.ok(sLoad.zFull > sBase.zFull + 1.5);
  assert.equal(sLoad.loadedFull, true);
  assert.equal(sRej.accepted, false);
  assert.equal(sRej.zFull, null);
  assert.deepEqual(sRej.reasons, ["silence"]);

  // Refuses uncalibrated scoring (no cross-person diagnostic labels)
  assert.throws(() => scoreVocalLoad(evalLoad, null), (e) => e instanceof ContractError && e.code === "not_in_grammar");
  assert.throws(() => scoreVocalLoad(evalLoad, { nCal: 0, stats: {} }), (e) => e instanceof ContractError && e.code === "not_in_grammar");
  assert.throws(() => fitPersonalBaseline([rej]), (e) => e instanceof ContractError && e.code === "not_in_grammar");

  // Rejects off-grid tampered object payload
  const tampered = checkPayload(evalBase);
  tampered.descriptors.cpps_db += 0.13;
  assert.throws(() => scoreVocalLoad(tampered, baseline), (e) => e instanceof ContractError && e.code === "not_in_grammar");
});
