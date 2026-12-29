# US sensor kits for Mirror

**Choose the $166.72 kit for the pulse calibration pilot.** The Polar H10 gives an electrical reference for beat timing alongside a finger optical waveform. The extra $299 in the largest kit buys respiratory effort and a separate lung function test. Neither improves the ECG reference.

Prices checked December 28, 2026 in USD for one adult with an existing BLE phone. These are independent carts before tax and shipping. Use the linked model and size, check delivery to your ZIP and reprice at checkout. The smallest cart has just $0.32 of headroom. Totals use regular Polar and Berry prices even when a sale appears.

## Shopping list and coverage

| Ceiling | Buy one of each | Hardware | Required subscriptions per year | Coverage |
|---|---|---:|---:|---:|
| $100 | H9 $69.90 + BM1000C $23.99 + thermometer $5.79 | $99.68 | $0 | 4/7 |
| $200 | H10 $104.95 + BM1000C $23.99 + thermometer $5.79 + cuff $31.99 | $166.72 | $0 | 5/7 |
| $500 | Entire $200 cart + belt $149 + Smart One $150 | $465.72 | $0 | 7/7 with limited spirometry |

Each column counts once. **Stream** means a continuous source available during a session, subject to integration. **Manual** means a timestamped display reading. **Test** means a separate maneuver with an app result. No cart provides automatically synchronized recordings out of the box.

| Cart | Heart rate | Beat intervals | Respiratory rate | SpO₂ | Oral temperature | Blood pressure | Spirometry |
|---|---|---|---|---|---|---|---|
| $100 | Stream | ECG R–R stream | — | Stream | Manual | — | — |
| $200 | Stream | ECG R–R stream | — | Stream | Manual | Manual cuff | — |
| $500 | Stream | ECG R–R stream | Belt stream | Stream | Manual | Manual cuff | Test, FEV₁ and PEF |

The maximum is four continuous measures. Only six of seven categories in the largest cart qualify if spirometry requires forced vital capacity (FVC). Finger pulse rate duplicates the heart rate category. Optical pulse intervals cannot replace electrical R–R intervals for this comparison. No points for respiratory rate inferred from ECG or PPG, cuffless pressure estimates, or SpO₂ inferred from video.

## Purchase links and data access

| US order | What reaches Mirror |
|---|---|
| [Polar H9 chest strap, $69.90](https://www.polar.com/us-en/sensors/h9-heart-rate-sensor) | [Polar H9 data types](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/products/PolarH9.md) include heart rate and R–R in milliseconds over BLE. No accessible ECG waveform listed. |
| [Polar H10 chest strap, $104.95](https://www.polar.com/us-en/sensors/h10-heart-rate-sensor) | [Polar H10 data types](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/products/PolarH10.md) include 130 Hz ECG in µV and acceleration alongside 1 Hz heart rate reports with R–R intervals. Preserve every interval in each report. Use the [Polar mobile SDK](https://github.com/polarofficial/polar-ble-sdk) for live ECG. |
| [BerryMed BM1000C Bluetooth, $23.99, seen at $20.99](https://www.pepultech.com/products/bm1000c) · [US shipping](https://www.pepultech.com/pages/shipping-policy) | [Working BLE reader](https://github.com/atick-faisal/berry-oximeter) documents the BM1000C and [five-byte BCI packets](https://raw.githubusercontent.com/atick-faisal/berry-oximeter/main/docs/assets/BCI_protocol_v_1.2.pdf). Check for BerryMed advertising and compatible packets during the return window. Decode pleth waveform, pulse and computed SpO₂. Separate raw red and infrared samples are unverified. Short awake sessions only. |
| [Target up&up Fever Flash, $5.79](https://www.target.com/p/-/A-88449658) | Enter oral reading, unit, site and completion time. Keep underarm readings separate. |
| [Target up&up upper-arm monitor, $31.99](https://www.target.com/p/-/A-89133156) | Check arm circumference 8.66–16.54 inches. Enter systolic and diastolic mmHg per inflation. No public stream or independent validation verified here. Take separately from finger recordings to avoid cuff interference. |
| [Vernier Go Direct Respiration Belt GDX-RB, $149](https://www.vernier.com/product/go-direct-respiration-belt/) | BLE or USB chest force waveform. Derive breaths/min from cycles or use Graphical Analysis. Force measures effort, not air volume. [Vernier code](https://github.com/VernierST/godirect-js) and setup for [Android](https://www.vernier.com/til/get-started/go-direct/android) or [iOS](https://www.vernier.com/til/get-started/go-direct/ios). **Educational use only** per Vernier. Exclude for commercial or clinical work. |
| [MIR Smart One 911102, single unit $150](https://mfimedical.com/products/mir-smart-one-spirometer?variant=28379144093773) | [MIR specifications](https://shopusa.spirometry.com/product/smart-one/) list Bluetooth, iOS/Android, reusable turbine and mouthpiece. Transcribe forced expiratory volume in one second (FEV₁) and peak expiratory flow (PEF) per test. Public raw flow access unverified. |

### Synchronization and limits

Plan to use the vendor apps separately on a compatible phone. The Berry Python and Vernier JavaScript examples establish protocol access. A combined mobile recorder still needs development and testing. Before treating streams as synchronized, put camera frame times and BLE arrivals on one monotonic clock, preserve sensor timestamps and counters where available, flag gaps and measure offset and drift at both ends of a session. BLE delivery can batch samples. ECG and peripheral pulse peaks also differ physiologically. Keep manual readings and test results as events, never copied across frames.

No device, firmware revision, concurrent BLE connections, app export or checkout was tested. If the Berry decoder fails, downgrade SpO₂ to manual and drop the finger waveform. Treat readings as engineering comparisons. The [FDA describes oximeter limitations](https://www.fda.gov/consumers/consumer-updates/pulse-oximeter-basics) including circulation and skin pigmentation.

## Recurring and upgrade costs

No paid cloud service is required for the described local workflow. For a concrete annual reserve, allow one [8-pack of AAA cells, $9.69 regular](https://www.target.com/p/-/A-13738107), one [CR2025 pack, $3.99](https://www.target.com/c/batteries-household-essentials/cr2025/-/N-5xsyzZ17kao) for [H9](https://support.polar.com/e_manuals/h9-heart-rate-sensor/polar-h9-user-manual-english/batteries.htm) or [H10](https://support.polar.com/e_manuals/h10-heart-rate-sensor/polar-h10-user-manual-english/batteries.htm) and one [CR1632, $7.19 regular](https://www.target.com/c/batteries-household-essentials/cr1632/-/N-5xsyzZfmk7x) for the thermometer. That is **$20.87 per kit per year** under this assumption, or **$120.55 / $187.59 / $486.59** including hardware in year one. Actual replacement frequency depends on use. Verify the supplied Berry cells. The belt recharges. Cleaning, wear, development time and replacement parts are extra. MIR lists a $50 replacement turbine and Vernier an $11 battery.

- For full spirometry, substituting [MIR Spirobank Smart, $190 sale](https://shopusa.spirometry.com/product/spirobank-smart/) brings the large cart to **$505.72**. Check [parameters](https://spirometry.com/media/spirometry-wp-content/uploads/2021/05/SpirobankSmart_EN_REV.2.7_V.pdf) and SDK terms before budgeting integration. Keeping the H9 instead brings that combination to $470.67 and loses the ECG trace.
- For optical and motion research, [Polar Verity Sense, $104.95](https://www.polar.com/us-en/products/accessories/polar-verity-sense/) adds [PPG, pulse intervals and inertial sensors](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/products/PolarVeritySense.md). No SpO₂ credit. For a second documented finger BLE option, [Wellue FS20F](https://getwellue.com/pages/fs20f-bluetooth-finger-oximeter) has a [waveform and SpO₂ decoder](https://github.com/roger-/FS20F), but Wellue marks it EU-only.
