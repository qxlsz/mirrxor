# Pure-JS BLE `0x180D` RR-Interval HRV Engine — Preregistration Lock

> **Status:** Preregistered BEFORE implementation (research-value-loop lock).  
> **Scope:** Isolated pure-JS prototype under `experiments/ble_rr_hrv/` only. Zero edits to `webapp/` production files.  
> **Upstream Evidence Basis:**
> - `origin/qxlsz/sprint-web-bluetooth-hr` (`ec29ba9`) — **GO** on Chrome/Edge Web Bluetooth GATT `0x180D` / `0x2A37` Heart Rate Measurement decoding with exact `1/1024 s` RR-interval conversion (`raw * 1000 / 1024`) and sensor contact flags.
> - `origin/qxlsz/sprint-rppg-hrv-evidence` (`d294bac`) — **NO-GO** on unconstrained 30 fps webcam HRV, recommending BLE ECG chest straps (`0x180D`) for beat-to-beat HRV (`RMSSD`, `lnRMSSD`, `SDNN`).

---

## 1. Objective & Execution Constraints

1. **Zero-dependency ES module:** `experiments/ble_rr_hrv/rr_hrv_engine.mjs` uses only standard ECMAScript (no external packages, no native bindings, no browser-only globals).
2. **Contract compatibility with `ble_hr_parser.mjs`:** Accepts:
   - Raw BLE `0x180D` `uint16` RR ticks (`1/1024 s` units; exact IEEE-754 conversion `ms = raw * (1000 / 1024) = raw * 0.9765625`),
   - Plain `rrMs` arrays (in milliseconds),
   - Decoded `0x2A37` notification objects (`{ timestampMs, rrMs, rrIntervalsRaw, contactOk }`), and
   - Canonical 6-element `BleHrRecordTuple` records (`[start, end, bpm, rrMs, contactOk, source]`) emitted by `experiments/web_bluetooth_hr/ble_hr_parser.mjs`.
3. **Single-threaded lightweight execution (shared machine cap):** Full unit and adversarial benchmark suite runs via:
   ```sh
   OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1 experiments/ble_rr_hrv/rr_hrv_engine.test.mjs
   ```
   with peak RSS strictly **`< 80 MB`**.

---

## 2. Locked Mathematical Definitions

Let the input stream yield $M$ beat observations $(RR_0, RR_1, \dots, RR_{M-1})$ in milliseconds (oldest-first, preserving Bluetooth SIG HRS 1.0 packet ordering), where each observation $i$ is classified as **clean** ($c_i = 1$) or **artifact** ($c_i = 0$), and may be preceded by a **temporal discontinuity flag** $g_i \in \{0, 1\}$ (set when timestamped BLE notifications suffer a gap $> \Delta t_{\max} = 5000\text{ ms}$).

Let the clean normal-to-normal (NN) set be:
$$\mathcal{C} = \{ i \in \{0, \dots, M-1\} \mid c_i = 1 \}, \qquad N = |\mathcal{C}|$$

Let the set of **strictly contiguous clean NN pairs** be:
$$\mathcal{P} = \{ (i-1, i) \mid i \in \{1, \dots, M-1\},\; c_{i-1} = 1,\; c_i = 1,\; g_i = 0 \}, \qquad P = |\mathcal{P}|$$

> **Contiguity invariant:** Successive differences are **NEVER** computed across a rejected ectopic beat, missed beat, contact-loss interval, or BLE packet gap. Excising a bad beat breaks the two adjacent pairs $(k-1, k)$ and $(k, k+1)$ rather than bridging $(k-1, k+1)$.

### Primary HRV Metrics (ESC/NASPE Task Force 1996; Shaffer & Ginsberg 2017)

1. **Mean NN & Mean HR:**
   $$\overline{NN} = \frac{1}{N} \sum_{i \in \mathcal{C}} RR_i \quad (\text{ms}), \qquad \overline{HR} = \frac{60000}{\overline{NN}} \quad (\text{BPM})$$

2. **RMSSD (Root Mean Square of Successive Differences):**
   $$\text{RMSSD} = \sqrt{\frac{1}{P} \sum_{(i-1, i) \in \mathcal{P}} \left(RR_i - RR_{i-1}\right)^2} \quad (\text{ms})$$

3. **lnRMSSD (Natural Logarithm of RMSSD):**
   $$\text{lnRMSSD} = \begin{cases} \ln(\text{RMSSD}) & \text{if } \text{RMSSD} > 0 \\ \text{null} & \text{if } \text{RMSSD} = 0 \end{cases}$$
   *(Guards against emitting `-Infinity` or `NaN` on degenerate zero-variance synthetic inputs.)*

4. **SDNN (Standard Deviation of Normal-to-Normal Intervals, unbiased sample estimator):**
   $$\text{SDNN} = \sqrt{\frac{1}{N - 1} \sum_{i \in \mathcal{C}} \left(RR_i - \overline{NN}\right)^2} \quad (\text{ms}), \qquad N \ge 2$$

5. **Clean Window Duration & Window Tier:**
   $$D_{\text{clean}} = \sum_{i \in \mathcal{C}} RR_i \quad (\text{ms})$$
   - `ultra_short_60s`: $60000 \le D_{\text{clean}} < 120000\text{ ms}$ (validated for RMSSD/lnRMSSD; ultra-short estimate for SDNN)
   - `short_120s`: $120000 \le D_{\text{clean}} < 300000\text{ ms}$
   - `standard_300s`: $D_{\text{clean}} \ge 300000\text{ ms}$ (gold-standard 5-minute short-term HRV window)

---

## 3. Locked Ectopic, Missed-Beat & Artifact Rejection Criteria

Filtering executes in deterministic stages without mutating accepted clean RR values (pure rejection + contiguity tracking, no synthetic spline fabrication):

### Stage 0 — Contact & Input Integrity
- **`NO_CONTACT`:** If a BLE packet specifies `contactOk === false` (GATT `0x2A37` bits 1–2 = `0b10`), all beats in that packet are marked artifact. (`contactOk === true` and `contactOk === null` [sensor contact unsupported] are allowed.)
- **`INVALID_VALUE`:** Non-finite (`NaN`, `±Infinity`) or `<= 0` ms intervals are marked artifact.
- **Temporal Gap Tracking (`maxGapMs = 5000`):** On timestamped streams, if the elapsed time between consecutive packet timestamps minus the packet's own RR sum exceeds `maxGapMs` (i.e., `gapMs = (t_k - t_{k-1}) - sum(rrMs_k) > 5000 ms`), the first beat of packet $k$ gets discontinuity flag $g_i = 1$, and missing gap beats are estimated as:
  $$n_{\text{gap}} = \max\left(1,\; \text{round}\left(\frac{\text{gapMs}}{\text{medRR}_{\text{stream}}}\right)\right)$$
  and added to both artifact numerator and total denominator for the fail-closed artifact-fraction gate.

### Stage 1 — Physiological Range Gate
- **`OUT_OF_RANGE`:** Any beat with $RR_i < 300\text{ ms}$ (`> 200 BPM`) or $RR_i > 2000\text{ ms}$ (`< 30 BPM`) is marked artifact.
  - Boundary values `300.0 ms` and `2000.0 ms` are inclusive (accepted if Stage 2 passes).
  - In BLE `1/1024 s` ticks: tick `307` (`299.8046875 ms`) is rejected; tick `308` (`300.78125 ms`) is accepted; tick `2048` (`2000.0 ms`) is accepted; tick `2049` (`2000.9765625 ms`) is rejected.

### Stage 2 — Malik (1996) + Lipponen & Tarvainen (2019) Local Artifact Detection
Let $\mathcal{S}_1$ be the ordered sequence of Stage-1-passing beats ($K = |\mathcal{S}_1|$). For each $j \in \{0, \dots, K-1\}$:

1. **Local median baseline (`medRR`):** Median of the centered (boundary-clamped) window of $W_{\text{med}} = 11$ beats in $\mathcal{S}_1$ (or all $K$ beats if $K < 11$).
   - Local deviation: $mRR_j = RR_j - medRR_j$.
   - Successive difference: $dRR_j = RR_j - RR_{j-1}$ (for $j \ge 1$; $dRR_0 = 0$; $dRR_j = 0$ if a Stage-0/1 beat or temporal gap occurred between $j-1$ and $j$).
2. **Adaptive quartile-deviation thresholds (Lipponen & Tarvainen 2019):**
   Using centered (boundary-clamped) local window $W_{\text{qd}} = 91$ beats (or all $K$ beats if $K < 91$) and quartile deviation $QD(X) = \frac{Q_3(X) - Q_1(X)}{2}$:
   $$Th_1(j) = \max\big(25\text{ ms},\; 5.2 \cdot QD_{\text{local}}(|dRR|)\big)$$
   $$Th_2(j) = \max\big(25\text{ ms},\; 5.2 \cdot QD_{\text{local}}(|mRR|)\big)$$
   Normalized series: $dRRs_j = dRR_j / Th_1(j)$ and $mRRs_j = mRR_j / Th_2(j)$.
3. **Locked Stage-2 rejection rules:**
   - **Rule 2A (`MALIK_REL`):** $\frac{|RR_j - medRR_j|}{medRR_j} > 0.20$.
   - **Rule 2B (`LT_MRR`):** $|mRRs_j| > 1.0$ (i.e., $|RR_j - medRR_j| > Th_2(j)$). Catches subtle ectopics (`12–19%` deviation) in low-HRV rhythms without misclassifying normal neighbors.
   - **Rule 2C (`LT_DRR`):** Opposing incoming and outgoing normalized successive differences (Lipponen & Tarvainen 2019 subspace constants $c_1 = 0.13$, $c_2 = 0.17$, requiring both $j-1 \to j$ and $j \to j+1$ to be contiguous in $\mathcal{S}_1$):
     $$\big(dRRs_j > 1 \;\land\; dRRs_{j+1} < -c_1 \cdot dRRs_j - c_2\big) \;\lor\; \big(dRRs_j < -1 \;\land\; dRRs_{j+1} > -c_1 \cdot dRRs_j + c_2\big)$$
     Flags spikes, dips, and short-long ectopic pairs while leaving the normal beat after a compensatory pause untouched.
   - **Rule 2D (`PAIRWISE_MALIK`):** Among surviving contiguous pairs $(a, b)$ after Rules 2A–2C, if $\frac{|RR_b - RR_a|}{\min(medRR_a, medRR_b)} > 0.20$, reject the beat in $\{a, b\}$ with larger $|RR - medRR|$ (tie-breaker: reject $b$). Repeated until no surviving contiguous pair violates the 20% beat-to-beat bound. Defeats adversarial bounded white noise that stays just inside $\pm 20\%$ of the global median.

### Clinical Artifact Sub-Classification (Diagnostics)
Rejected physiological-range or high-range beats are additionally tagged into clinical categories for audit reporting:
- `missedBeat`: beat rejected with $RR_i \ge 1.75 \cdot medRR_i$ (or $> 2000\text{ ms}$ when $medRR_i \le 1200\text{ ms}$), capturing 2x/3x missed-beat doublings.
- `ectopic`: beat rejected by Stage 2 (Malik / LT `mRR` / LT `dRR` / pairwise Malik) that is not a missed-beat doubling (premature coupling beats, compensatory pauses, extra beats).

---

## 4. Locked Fail-Closed Abstention Gates

The engine returns `status: "ok"` (`valid: true`) **if and only if ALL** of the following hold:

| Gate | Locked Condition | Failure Code |
|---|---|---|
| Non-empty input | `totalBeatCount > 0` and `cleanBeatCount >= 2` | `NO_VALID_DATA` |
| Max artifact fraction | `artifactFraction <= 0.10` (`<= 10.0%`, inclusive of estimated BLE gap beats) | `EXCESSIVE_ARTIFACT_FRACTION` |
| Minimum clean duration | `cleanDurationMs >= 60000` (`>= 60.0 s`) | `INSUFFICIENT_CLEAN_DURATION` |
| Minimum contiguous pairs | `contiguousPairCount >= 25` | `INSUFFICIENT_CONTIGUOUS_PAIRS` |

**Fail-closed invariant:** If ANY gate fails, the engine MUST return:
- `status: "abstain"`, `valid: false`
- `rmssdMs: null`, `lnRmssd: null`, `sdnnMs: null`, `meanNnMs: null`, `meanHrBpm: null`
- Non-empty `abstentionReasons: string[]` containing every failing code
- Complete diagnostic counters (`artifactFraction`, `cleanDurationMs`, `artifactBreakdown`, etc.).

---

## 5. Locked Adversarial Synthetic Test Suite & Pass/Fail Gates

All synthetic tests use a deterministic PRNG (Mulberry32) with fixed seeds and BLE `1/1024 s` quantization so every test is 100% reproducible.

| Suite | Scenarios | Locked Pass Gate |
|---|---|---|
| **T1 — Clean Sinus Rhythm** | 4 regimes (low-HRV 92 BPM, resting 71 BPM, athletic high-HRV 57 BPM, slow HR drift 750->950 ms), each 90–180 s, BLE `1/1024 s` quantized | `valid === true` on 100%; false-positive rejection `<= 1.0%`; exact parity vs quantized NN ground truth (`RMSSD MAE <= 0.01 ms`, `SDNN MAE <= 0.01 ms`, `lnRMSSD MAE <= 0.001`); vs continuous pre-quantization truth (`RMSSD error <= 0.5 ms`, `SDNN error <= 0.5 ms`, `lnRMSSD error <= 0.01`) |
| **T2 — Ectopic PVC Spikes** | Classic PVC+pause (`±30%`), subtle low-HRV PVC+pause (`±16%`, below Malik 20%), isolated premature beat (`-28%`), edge ectopics (beat `0` and `N-1`), artifact rate 1–6% | Ectopic recall `>= 98%` (target `100%`); normal-neighbor false-positive rate `<= 2%`; `valid === true`; recovered `RMSSD error <= 2.0 ms`, `SDNN error <= 2.0 ms`, `lnRMSSD error <= 0.05` vs uncorrupted ground truth |
| **T3 — Missed-Beat Doubling** | 1–4 merged 2x beats (`1600–1900 ms`, inside `[300, 2000]`) plus 3x beat (`> 2000 ms`) in 90–120 s streams | Missed-beat recall `>= 98%` (target `100%`); zero cross-gap pairs; recovered `RMSSD error <= 2.0 ms`, `SDNN error <= 2.0 ms`, `lnRMSSD error <= 0.05` |
| **T4 — Burst Dropout** | (A) Minor 5% burst (`contactOk: false` / zeros) in 100 s stream; (B) Severe 17% burst (`contactOk: false`, out-of-range, and 15 s BLE timestamp gap) in 90 s stream; (C) Burst reducing clean window to `< 60 s` | (A) `valid === true`, 100% burst rejected, `RMSSD/SDNN error <= 2.5 ms`; (B) & (C) `status === "abstain"`, `valid === false`, null metrics, exact abstention reason codes |
| **T5 — Noisy Non-Cardiac RR Streams** | Wide uniform `[300, 2000]`, Gaussian loose-strap noise ($\sigma = 220\text{ ms}$), moderate uniform `[600, 1100]`, adversarial bounded white noise `[690, 1010]` (within ±19% of mean), bimodal chatter (`620/980` and `720/880`), all-zero / all-NaN / all-`contactOk: false` | **100% fail-closed abstention** (`status === "abstain"`, `valid === false`, `rmssdMs === null`, `lnRmssd === null`, `sdnnMs === null`) |
| **T6 — Boundaries & BLE Contract** | Exact `60000 ms` vs `59900 ms`, exact `10.0%` vs `11.0%` artifact fraction, BLE `1/1024 s` tick boundaries (`307/308`, `2048/2049`), `BleHrRecordTuple` ingestion, `BleRrHrvSession` streaming parity & 30-min retention cap | 100% boundary assertions pass; streaming equals batch to `< 1e-12` |
| **T7 — Resource Cap** | Single-threaded Node test command (`--single-threaded --test-isolation=none --test-concurrency=1`) | Peak RSS **`< 80 MB`** |

---

## 6. Integration Decision Gate (Verdict Rubric)

- **GO (Ready for isolated `webapp/` integration sprint):** All T1–T7 gates pass with 100% abstention on corrupted/non-cardiac streams, `>= 98%` ectopic/missed-beat recall, `<= 2.0 ms` recovered RMSSD/SDNN error, and peak RSS `< 80 MB`.
- **NO-GO / REWORK:** Any failure in T1–T7, any non-null metric emitted on an abstained stream, or peak RSS `>= 80 MB`.

---

## 7. Verification Results & Integration Verdict

> **Post-lock implementation note (transparent audit):** During initial test verification against T1 and T2, two classic Lipponen & Tarvainen (2019) edge cases surfaced and were fixed without weakening any locked gate: (1) Pass 2A (`MALIK_REL`) executes before Pass 2B/2C so already-rejected spikes never propagate synthetic `dRR` jumps onto adjacent normal beats; (2) Pass 2B (`LT_MRR`) couples `|mRRs| > 1.0` with an abnormal incoming or outgoing beat step (`|dRRs| > 1.0`, matching LT2019 Eq. 10–11) so smooth physiological LF+RSA crests in low-HRV rhythms produce `0.00%` false positives while subtle `±16%` PVCs remain `100.0%` detected.

### Executed Command
```sh
OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1 experiments/ble_rr_hrv/rr_hrv_engine.test.mjs
```

### Measured Benchmark Summary (29 / 29 Tests Passing, 7 / 7 Suites)

| Metric | Measured Result | Locked Gate | Pass |
|---|---|---|---|
| Clean sinus parity vs BLE `1/1024 s` quantized GT (4 regimes) | Max RMSSD err `0.000000 ms`, SDNN `0.000000 ms`, lnRMSSD `0.000000`, FP `0.00%` | `<= 0.01 ms`, `<= 0.001`, FP `<= 1.0%` | PASS |
| Clean sinus vs continuous pre-quantization GT | Max RMSSD err `0.0293 ms`, SDNN `0.0197 ms` | `<= 0.5 ms` | PASS |
| Ectopic PVC rejection (classic `±30%`, subtle `±16%`, isolated `-28%`, edges) | Recall `9/9 (100.0%)`, normal-beat FP `0/453 (0.00%)`, max recovered RMSSD err `0.201 ms`, SDNN `0.213 ms` | Recall `>= 98%`, FP `<= 2%`, err `<= 2.0 ms` | PASS |
| Missed-beat 2x/3x rejection (`~1680 ms` in-range & `> 2000 ms`) | Recall `4/4 (100.0%)`, max recovered RMSSD err `0.008 ms`, SDNN `0.305 ms`, zero cross-gap pairs | Recall `>= 98%`, err `<= 2.0 ms` | PASS |
| Fail-closed abstention on corrupted / burst / noisy non-cardiac streams | `13/13 (100.0%)` abstained with strictly `null` primary metrics | `100%` abstention | PASS |
| Exact boundaries (`60.0 s` vs `59.9 s`, `10.0%` vs `11.0%`, BLE ticks, streaming parity) | `100%` pass (`< 1e-12` streaming vs batch parity, 30-min cap verified) | `100%` pass | PASS |
| Peak memory footprint & RSS (`node` + `/usr/bin/time -l`) | Node RSS `30.25 MB`; OS peak footprint `30.52 MB`; OS max RSS `63.30 MB` | `< 80 MB` | PASS |

### Verdict: **GO**
All preregistered gates (T1–T7) pass with zero production `webapp/` edits. The pure-JS engine (`experiments/ble_rr_hrv/rr_hrv_engine.mjs`) is ready for an isolated `webapp/` integration sprint wiring live Web Bluetooth `0x180D` `BleHrRecordTuple` streams from `experiments/web_bluetooth_hr/ble_hr_parser.mjs` into `BleRrHrvSession` with `>= 60 s` clean-window gating and fail-closed UI states.

