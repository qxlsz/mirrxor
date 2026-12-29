# Word-free acoustic summary, checked on generated sound

This harness turns one minute of sound into a few numbers and checks that words, samples and contours cannot leave with them. **Every sound is generated.** Nothing here reads an audio file or has been tested on a person. The evidence behind the choices is in [voice-acoustic-evidence.md](../../docs/voice-acoustic-evidence.md).

Python 3.9 or later, standard library only. From the project root:

```sh
python3 -m unittest discover -s experiments/voice_acoustic -t .
python3 -m experiments.voice_acoustic.verify            # print every gate
python3 -m experiments.voice_acoustic.verify --write    # also replace results.json
```

## Gates

The rules were fixed in commit `b4c0a7b`, before any code existed. Measured values are in [results.json](results.json).

| Gate | Result | Detail |
|---|---|---|
| G1 Same bytes in fresh processes | Pass | Two hash seeds, Python 3.9, 3.12 and 3.15 |
| G2 Accuracy on known signals | **Fails for shimmer and formants** | Shimmer misses in 3 of 12 cases, F1 in 4 of 18, F2 in 2 of 18. Pitch, pitch spread, jitter, noise ratio, tilt, loudness cycles and pauses pass every case |
| G3 Order blindness | **Partial** | Five shuffles of 124 syllables give one payload. A rising and a falling glide match in 9 of 12 pairs. The other three differ by one step in one pitch field |
| G4 Refusal | Pass | 0 of 128 attack payloads accepted |
| G5 No echo | Pass | Errors hold one fixed code and no chained parser error |
| G6 Fuzzing | Pass | 0 of 20,000 payloads with inserted text accepted |
| G7 Capacity | Pass | At most 33.5 bits per minute for breathing, 52.7 for voice |
| G8 Null behavior | Pass | Silence, clipping, steady noise and short input give nulls and a reason |
| G9 Imports | Pass | Standard library only, no file, network or audio access in the extractor |

**Only the breathing profile is cleared.** The voice profile stays experimental until a pitch field stops separating rising from falling glides.

## What leaves

```json
{"schema":"mirrxor-voice-acoustic/1","source":"synthetic","task":"quiet_breathing","window_s":60,"descriptors":{"unvoiced_fraction":0.60,"pause_count":23,"pause_median_s":1.0,"slow_cycles_per_min":12.0,"slow_regularity":1.0},"reasons":[]}
```

`source` can only be `synthetic`. Real sound needs a new schema version and a review.

| Field | Profile | Meaning | Step |
|---|---|---|---:|
| `unvoiced_fraction` | both | Share of the minute with sound and no pitch | 0.05 |
| `pause_count` | both | Silent gaps of 0.3 s or longer | 1 |
| `pause_median_s` | both | Median length of those gaps | 0.1 |
| `slow_cycles_per_min` | both | Shortest strong repeat of the loudness curve, 4–40 | 0.5 |
| `slow_regularity` | both | How closely the curve repeats, 0–1 | 0.1 |
| `voiced_fraction` | voice | Share of the minute with pitch | 0.05 |
| `pitch_median_hz` | voice | Median over voice cycles | 10 |
| `pitch_spread_st` | voice | 5th to 95th percentile in semitones | 1 |
| `fast_cycles_hz` | voice | Strongest loudness cycle, 1–12 Hz | 0.5 |

These are measured and tested but never exported:

| Withheld | Reason |
|---|---|
| `shimmer_pct`, `f1_hz`, `f2_hz` | Failed the accuracy gate. Formant tracks can also carry words |
| `fast_depth` | Changed with syllable order in the first run |
| `jitter_pct` | Accurate here. Phone brands differ by more than a published patient group |
| `hnr_db`, `tilt_db_per_octave` | Accurate here. Both shift with room and microphone |

A breathing window that contains voice is rejected whole, with every value null.

## Why bytes are checked and not a parsed object

The contract is a finite grammar: fixed names, closed lists, and each number written one way on a fixed grid. No rule accepts free text. The same 128 attacks against two common alternatives:

| Check | Attacks accepted |
|---|---:|
| Forbidden field names | 96 |
| Parse, then require known keys and finite numbers | 10 |
| Finite grammar on the bytes | **0** |

The ten that survive parsing hide a message in places such as a repeated key, an escape, extra digits, spacing or field order. For example `130.104101108112` is a valid number that spells "help".

## Independent audit

[test_contract_audit.py](test_contract_audit.py) attacks the contract with a second reader of the format that shares no code with it. **No bypass was found**, and 0 of 128 and 0 of 20,000 repeat. `contract.py` is unchanged, so these gaps are open. Details and fixes are in [section 11 of the brief](../../docs/voice-acoustic-evidence.md#11-independent-audit).

- **The bits above are per payload, not per minute.** Nothing in the format or in `check` limits how often a payload is sent.
- **`check` accepts all three profiles.** Refuse anything but `quiet_breathing` yourself. One accepted voice payload can spell "chest pain" in its numbers.
- **`export` can fail outside `ContractError`.** The largest floats overflow. An unknown task name is repeated in a `KeyError`.
- **A reason need not fit its null**, and 150 pauses of 20 s in one minute pass.
- **Store the bytes.** Parsing a payload and writing it again turns 0.60 into 0.6, which is refused.
- **115 of the 128 attacks prove less than intended.** They also carry that number spelling, which is refused on its own. Rebuilt on valid bytes, all 115 are still refused.

## What it gets wrong

| Generated minute | True breaths | `slow_cycles_per_min` | `pause_count` |
|---|---:|---:|---:|
| Inhalation and exhalation equally loud | 12 | 24.0 | 23 |
| Rate changes from 10 to 20 per minute | 15 | 10.0 at regularity 0.91 | 29 |
| Speech where half of the pauses hold no breath | 10 | 23.1 | 19 |

So no field is called a breathing rate. The second row is a confident wrong answer, and a [Chinese airflow study](https://zgylqxzz.xml-journal.net/article/doi/10.3969/j.issn.1671-7104.2018.06.001) reported the same weakness.

## Limits

- Accuracy on generated signals says nothing about people, rooms or microphones.
- A hostile extractor can still hide up to 33.5 bits per minute in valid numbers, less than one second of speech at [39 bits per second](https://doi.org/10.1126/sciadv.aaw2594). Recomputing from the sound exposes a changed number, but only for someone who holds the sound.
- The contract limits what leaves. It does not anonymize, and sound still exists in memory before it is summarized.
