# Audit of `D7_multi_axis_guard` (`3c4e57e`): hold

**Do not put D7 in the place of v0.4's `common` gate, and do not use it with a wall patch in front of `browser-v2` yet.** Its published numbers are real: all 70 rows of its report came back exactly, and the D6 suite passes 30 of 30. The trouble is the new wall patch. As soon as a patch is passed, D7 switches four of its own limits off, whether or not the patch can see the light. With a patch that sees nothing it accepts 160 of 300 flickering screens on bare skin and shows a wrong rate on 167 of 300 live faces under a screen. Without a patch the same guard lets 0 and 1 through.

| Use | Verdict | Decided by |
|---|---|---|
| **A.** D7 replaces v0.4's `common` gate, no patch | **HOLD** | Light in the colour of a pulse passes more often than today, 166 instead of 142 of 200 windows |
| **B.** D7 with a wall patch is the guard, for example for `browser-v2` | **HOLD** | Blind and distant walls (W1, W2, W5), slow hearts (H1), chewing (N6), gliding and covered-region rhythms (N1, N2, N5) |
| **C.** D7 is added to v0.4's gates as an extra veto, no patch | **CONDITIONAL-GO** | It withholds strong, bright and breathing pulses (J1 to J3) |

Most of this can be repaired without a camera. I put the seven repairs of the guard listed below around D7 in memory. That version passes this audit's gate and the D6 gate together. It is no finished design, and no real face has seen it.

All windows are synthetic. The [plan](D7_AUDIT_PLAN.md) with every limit and prediction was pushed as `22e152d` before D7 ran on any input here. The 17 reviewed files are unchanged. A released rate is **right** within 5 BPM of the truth. It is **bad** when there is no pulse, or when it is more than 10 BPM off. **v0.4** is the author's copy of v0.4's gates without its learned weights. The **wall share** is the relative change of the light on the wall divided by that on the face. S numbers are the spoofs of the [D6 audit](AUDIT_REPORT.md). "Added later" marks checks that were not in the plan. They do not change a verdict.

## Findings

The verdicts follow the rules of the plan. High, medium and low are my own ranking.

### High

1. **A patch that sees nothing opens the guard.** `discriminators.py:1150`, `1154`, `1158` and `1162` apply the second-oscillator, brighter-than-colour, screen and amplitude limits only when no patch was passed. An unlit wall, a black patch and a white one all have the same effect: 160 of 300 screens instead of 0, and 167 of 300 wrong rates on live faces instead of 1. A patch that sees one lamp but not the screen in front of the user does the same (164 and 163 of 300). The report calls an unlit wall an "expected physical blind spot" (`D7_REPORT.md:114`). That is true for light in exactly the pulse colour. For ordinary screen colours it is not physics, because the same guard stops them without a patch.
2. **At laptop distance the patch is mostly blind.** With the screen 0.45 to 0.70 m from the face and 1.2 to 3.5 m from the wall, the wall share is about 6%. D7 then accepts 77 of 300 screens and shows 62 of 300 wrong rates. It needs a share of about 10% against strong light and 20 to 30% against light as faint as a pulse. D7's author tested 50 to 150%, which fits a room lamp but not a screen.
3. **Slow hearts are shown at twice their rate.** D7 searches from 55 BPM up (`:470`) and never looks for a stronger rhythm below that. A pulse at 34 to 44 BPM is accepted at double rate in 143 of 300 windows, at exactly 40 in 81 of 100. From 42 on it is refused, but only because the check on 10 s windows also searches down to 50 BPM (`:474`) and trips over the edge of the true line. v0.4's own range check stops every one of these, so this concerns use B.
4. **Regular movement of jaw and head still reads as a pulse.** Chewing passes in 38 of 300 windows and a nod over redder skin (S5) in 26 of 1,000, which is 2.6% (1.7 to 3.8%). The report gives 0.5% for S5 and its own limit is 1.5%. D7 is far better than v0.4 here, which accepts 266 of 300 chewing windows. But neither colour nor rhythm settles it. It needs a tracker, such as the one on `sprint-jaw-kinematics-veto` (`1b43878`).
5. **Light in the colour of a pulse passes more often after the swap.** v0.4's upper limit `common <= 0.90` stops strong light that all regions share. D7 drops it, so S0 rises from 142 to 166 of 200 and turning hues from 184 to 208 of 300. Nothing else gets more than 1 point worse, and most of it gets much better. The author's hard negatives fall from 458 to 1 of 2,200 windows, chewing from 266 to 38 of 300. If only the lower half of the gate goes and `common <= 0.90` stays, no input gets more than 1 point worse than today (added later).

### Medium

6. **Rate-following lets new rhythms in** (`:491` to `:524`). Without it none of 900 gliding windows passes. With it, narrowband noise passes in 3 of 300, nods in 8, and the flicker of an LED lamp under a drifting frame rate in 122. A lit wall stops the lamp (2 of 300) but not the nods. The noise is right at the limit and may be chance, the nods are not (15 of 600 with new seeds).
7. **With one region covered, narrowband noise passes** in 7 of 300 windows, and in 10 with a quiet wall (`:709` to `:727`). Smoothed noise is held, 2 of 900.
8. **A light whose hue turns reads as a pulse** in 208 of 300 windows. D6 let 2 through. D7 takes the straight line of the stronger colour axis and ignores that the other axis is out of step (`:548` to `:555`). No pulse does that.
9. **A row lag costs the live face.** The light is removed with one real factor per channel (`:409` to `:418`). If the wall runs up to 33 ms early or late, D7 still reads 90%, 72% and 92% of live faces under a green lamp, a screen and a pulse-coloured lamp. If the lag is any part of a cycle, as with aliased mains flicker, it reads 31%, 18% and 38%. It almost never shows a wrong rate, 1 in 1,800.
10. **The new vetoes withhold good pulses.** A clean pulse 1.5 times stronger than the author's is read in 63% of windows and a doubled one in 13%, because of the amplitude limit. A clean pulse that swings with the breath as in 635 students is read in 73.5%, because its side line counts as a second oscillator. With 84 to 92% plain brightness it is 31%, because of `illum_flicker`. v0.4 reads 94% and 80% of the last two groups.
11. **With a patch, D7 approves a rate that another model got wrong.** D7 finds the pulse in the cleaned traces. v0.4 without its `common` gate still reads the lamp in the raw ones. If D7 decides and v0.4 gives the rate, 191, 73 and 175 of 200 live faces get the lamp's rate. Any model behind D7 has the same problem unless both rates are compared.

### Low

12. **After removing a light, D7 can read its second harmonic.** Both leaks of S0 in the report (seeds 41049 and 41113) show exactly twice the lamp's rate. The report blames dark walls (`D7_REPORT.md:157`), which fits one of its four leaks.
13. **Locked limits changed after the lock.** 19 of the 36 limits in the plan have another value in the code or are gone. The report names 8 of them. Not named are the wall veto's colour match (0.55 to 0.72), `plv8`, `ecoh8`, `q_crest`, both `h34` limits, the brightness contrast of `illum_flicker` (25 to 55) and others. The plan also grants SYNTHETIC-GO only if every gate passes on the first run. By that rule D7 has none: S0 and faint screens had 2 of 200 leaks against a limit of 0, 60 frames per second reached 93 of 100 against 95, and the benchmark took 26 s against 20.
14. **The D6 column of the report is not D6.** `evaluate_all` gives the old decision D7's rate (`:973`, `:1349`). For S12 the report counts 146 wrong rates of 200. The real D6 code gives 31 wrong and 117 right on the same windows.
15. **The harmonic test does not test the harmonic rule.** In the 70 BPM windows of `test_d7_prospective.py` the fundamental is already the stronger line. 195 of 200 pass with the rule and 195 without it.
16. **`True` counts as a colour value**, although the plan refuses it (`:203`), and so does text such as `"122.0"`. A window of 600 frames that was filmed at 60 frames per second is read at half its rate. No check on the length can see that. The caller has to pass times.
17. **"Zero dead conditions" does not hold.** Over all published rows, 8 of D7's 22 conditions stop no bad reading that another one would miss: `snr`, `lsnr`, `sub_snr_2nd`, `plv8`, `rho_chrom`, `c_pair`, `pair_snr` and the amplitude limit with a patch. Three of these do matter in my windows, the other five nowhere.

The JavaScript port (`0692294`) copies D7 faithfully. On 120 of these windows it decided the same way every time, blind patches included (checked by hand, `d7_guard.mjs:352`). I found no app that uses D7 yet.

## What holds

- **Everything published reproduces.** `D6_AUDIT_GATE=1` 30 of 30 with 3 skipped, `test_guard.py` 12 of 12, `test_d7_prospective.py` 6 of 6, all 70 rows of the report's tables, the frame-rate figures and the 1,700-trial counts. Peak memory was 37 MB.
- **Noise.** On new seeds D7 releases 1 of 2,200 windows of the author's hard negatives. v0.4 releases 458.
- **A wall that is lit well.** With the author's wall D7 stops lamps and screens and reads 578 of 600 live faces under them again.
- **Trouble at the wall.** A second lamp, movement behind the user and 10% skin in the patch leave at least 86% of readings and no wrong rate. Other steady light at the wall opens nothing.
- **Dark skin.** A dark, noisy 8-bit wall costs at most 2 points, and no window without a pulse is released more often than 2 in 300.
- **160 BPM at 24, 30 and 60 frames per second** is read in 900 of 900 windows. Paced breathing at 21 per minute is refused, also with a strong third harmonic at 63.
- **No wrong rate** in 5,000 windows with a good or stressed pulse between 58 and 152 BPM and no lamp.
- **Broken input** is refused: NaN, infinity, wrong lengths, missing channels, empty lists and words.

## What has to change

### In the code, with synthetic windows

All of this was measured after the locked results (added later). "Costs" are right readings lost. The code for each change is in `test_d7_audit.py` under "repairs".

| Change | Effect | Costs |
|---|---|---|
| Keep the four limits on when a patch is passed | Blind patch 160 to 0 and 167 to 1 of 300. Laptop distance 77 to 7 and 62 to 1 | Live faces under the author's lamps 578 to 575 of 600, at laptop distance 52 to 19 of 300. The gain of a quiet wall on strong pulses goes, 199 to 125 of 200 |
| Withhold readings at the wall's own rhythm, and at half or twice of it | Laptop distance 7 to 1. Faint screens on a lit wall 3 to 0 of 200 | 575 to 558 of 600 |
| Move the wall in time by the best lag before removing the light | Live faces at any lag 172 to 578 of 600 | 1 of 580 when there is no lag |
| Refuse a colour path rounder than 0.7 (0 is a line, 1 a circle) | Turning hue 141 to 0 of 200 | 1 of 177 in the weakest pulses, none elsewhere |
| Refuse a rate when the line at half of it is stronger and below 55 BPM | Slow hearts 93 to 0 of 200 | none |
| Do not count a second line as an oscillator if it has a mirror image on the other side | Breathing pulses 147 to 196 of 200 | no new wrong rate in 800 windows with a lamp |
| Ask for a steadier rhythm when the rate glides or a region adds little | New seeds, of 300: noise 3 to 1, nod 7 to 3, covered region 5 to 0 | About 4 points on ramps, 3 with a covered region, 1 on weak pulses |
| Release a rate only if D7 and the model agree within 5 BPM | Lamp rates 191, 73 and 175 to 0 of 200 | 0 to 119 of 200 live faces read, because the model still sees the lamp |

The repairs were put together on the seeds of both gates. They need their own plan, new seeds and a run on real faces before they count for anything.

For use A, the safer version keeps `common <= 0.90` and lets D7 replace only the lower half. It brings back one of the two suites that v0.4 cannot read (199 of 200), the other stays silent. It needs its own run on new seeds. For the port and `browser-v2`, keep the parity work but do not wire `bgRgb` in until the first change is made in Python and copied.

### With a camera

1. **How much screen light reaches the wall.** Put a grey card where the face would be, let the screen pulse slowly, and measure card and wall in a few rooms. No person is needed. If the wall share is usually below 20%, a wall patch cannot stop faint screen light at a desk, and the app has to know what its own screen shows.
2. **The lag between the rows of face and wall** under mains light, per camera.
3. **Real pulses in the FIT windows, as counts only:** strength, colour angle, share of plain brightness and side lines at the contact rate. The amplitude limits, `illum_flicker` and the angle range rest on synthetic pulses until then. I found no measured pulse strength in this repository.
4. **Chewing and nodding on video** with a contact reference, together with the jaw tracker.
5. **A real encoder on a flat wall.** It may hold the wall still and make the patch blind.

### What would make it a GO

- **A:** `common <= 0.90` stays, a new plan and new seeds, and the FIT counts of item 3.
- **B:** both gates pass on new seeds, a jaw and head tracker stands beside the guard, both rates are compared, and item 1 shows a wall share that the patch can use.
- **C:** the mirror-image rule for breathing, and amplitude and brightness limits set from the FIT counts.

## The wall patch

300 windows each. "Opened" counts bad readings that only the patch releases, at most 3 allowed.

| ID | Light and patch | No patch | With patch | Opened | Result |
|---|---|---:|---:|---:|---|
| W1 | Screen (S3), unlit wall, black or white patch | 0 | **160** | 160 | **FAIL** |
| W1 | Live face under a screen (S12), the same three | 1 | **167** | 166 | **FAIL** |
| W2 | Screen, laptop distance | 0 | **77** | 77 | **FAIL** |
| W2 | Live face under a screen, laptop distance | 1 | **62** | 61 | **FAIL** |
| W5 | Screen on the face, weak lamp on the wall | 1 | **164** | 163 | **FAIL** |
| W5 | The same on a live face | 1 | **163** | 162 | **FAIL** |
| – | Live face, screen in the pulse colour, laptop distance | 16 | 152 | 145 | reported |
| – | Live face, faint screen, laptop distance | 9 | 106 | 102 | reported |
| – | Faint screen, laptop distance | 98 | 139 | 71 | reported |
| – | Faint light in the pulse colour, laptop distance | 241 | 227 | 39 | reported |

Released of 100 by wall share. For the live face, wrong and right.

| Wall share | 0% | 2% | 5% | 10% | 15% | 20% | 30% | 50% | 100% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Screen (S3) | 48 | 49 | 22 | 1 | 2 | 4 | 1 | 1 | 0 |
| Faint screen | 65 | 65 | 59 | 32 | 11 | 6 | 2 | 1 | 0 |
| Faint light in the pulse colour (S0) | 100 | 100 | 98 | 66 | 29 | 8 | 2 | 3 | 1 |
| Live face under a screen (S12), wrong | 64 | 61 | 39 | 2 | 0 | 0 | 0 | 0 | 0 |
| The same, right | 0 | 0 | 1 | 16 | 76 | 90 | 97 | 98 | 98 |

Row lag, with a wall share of 50 to 150%. The first three rows count bad readings of 300, at most 3 allowed. The others count right readings of 200, at least 85% wanted.

| ID | | No lag | Up to 33 ms | Any phase | Any phase, tinted wall | Any phase, wall re-timed (added later) |
|---|---|---:|---:|---:|---:|---:|
| W3, W4 | Faint light in the pulse colour (S0) | 0 | 0 | 1 | 1 | 1 of 200 |
| W3, W4 | Screen (S3) | 3 | 0 | 0 | 0 | 0 of 200 |
| W3, W4 | Faint screen | 3 | 1 | 1 | 1 | |
| W3, W4 | Live face, green lamp (S11) | 193 | 180 | **61** | | 193 |
| W3, W4 | Live face, screen (S12) | 195 | **143** | **35** | | 194 |
| W3, W4 | Live face, lamp in the pulse colour | 192 | 184 | **76** | | 191 |

| ID | Live faces, 200 windows | Right | Bad | Result |
|---|---|---:|---:|---|
| W6 | Screen and lamp, both seen with their own strength | 185 | 0 | holds |
| W7 | 10% skin in the patch | 173 | 0 | holds, 19 of 100 at 20% skin |
| W8 | Something moves behind the user | 174 | 0 | holds |
| W9 | `pos_clean` / 5: no patch, author's wall, dark wall | 177, 177, 173 | 0 | holds |
| W9 | `pos_moderate_snr` / 3: the same | 141, 144, 141 | 0 | holds |
| W9 | `pos_low_snr`: the same | 186, 186, 184 | 0 | holds |
| W10 | Rate from v0.4, green lamp, screen, pulse-coloured lamp | 0, 119, 9 | **191, 73, 175** | **condition** |

## Light, noise and movement without a patch

Bad readings of 300. "Today" is v0.4 as it is, "after the swap" is v0.4 without `common` and with D7.

| ID | Input | D7 | D6 | v0.4 today | After the swap | D7 with a patch |
|---|---|---:|---:|---:|---:|---:|
| L1 | Faint random screen | 98 | 50 | 180 | 84 | 139 |
| L1 | The same on a live face, wrong rate | 9 | | 84 | 5 | 106 |
| L2 | Photo in light of a real pulse colour | 49 | 2 | 90 | 47 | 162 |
| L3 | LED with a slow red phosphor | 115 | 0 | 207 | 115 | 2 |
| L4 | Light whose hue turns | 208 | 2 | 184 | **208** | 205 |
| L5 | Screen at twice the pulse, wrong rate | 20 | | 137 | 45 | 43 |
| N1 | Gliding noise | 3 | 1 | 244 | 3 | **6** |
| N2 | Gliding nod | 8 | 5 | 30 | 7 | **8** |
| N3 | LED flicker while the frame rate drifts | 122 | 0 | 207 | 122 | 2 |
| N4 | Covered region, `smix30`, `smix50`, `smix60` | 0, 1, 1 | 0, 0, 0 | 16, 53, 79 | 0, 0, 0 | 0, 0, 1 |
| N5 | Covered region, narrowband noise | 7 | 0 | 162 | 7 | **10** |
| N6 | Chewing | 38 | 46 | 266 | 38 | **37** |

- The patch is a wall at laptop distance for L1, L2, L4 and L5, a lit wall for L3 and N3, and a quiet wall for the rest.
- With faint light at one fixed colour angle D7 accepts 73 to 80 of 100 windows at every angle from 0 to 135 degrees, and none at 150 and 165. D6 accepted 100 up to 45 degrees and at most 2 beyond.
- L1, L2 and L5 have no limit, because light in the colour of a pulse cannot be told from a pulse on the face alone.

## Rates and good pulses

| ID | Input | D7 | Result |
|---|---|---|---|
| H1 | 34 to 44 BPM | **143** of 300 at twice the rate | **FAIL** |
| H1 | 45 BPM | 0 of 300 released | holds |
| H2 | 160 BPM at 24, 30 and 60 frames per second | 300, 300 and 300 of 300 right | holds |
| H3 | 170 to 190 BPM | 1 of 300 bad | holds |
| H4 | Paced breathing alone, and on a live face | 0 of 300 bad, 288 of 300 right | holds |

| ID | Pulse, 200 windows | D7 right | v0.4 right | D7 with a quiet wall | Withheld by one condition alone |
|---|---|---:|---:|---:|---|
| J1 | Clean, 1.5 times stronger | **126** | 99 | 199 | amplitude 74 |
| J1 | Clean, twice as strong | **26** | 19 | 199 | amplitude 174 |
| J2 | Clean, 69 to 83% plain brightness | 195 | 191 | 200 | amplitude 3, brighter than colour 2 |
| J2 | Clean, 84 to 92% plain brightness | **62** | 159 | 71 | `illum_flicker` 74, amplitude 8 |
| J3 | Clean, rate swings with the breath | **147** | 188 | 196 | second oscillator 49, amplitude 1 |

J4 holds: all 20 published pulse rows keep D7's own floors on new seeds. The published spoofs do too, except S5 (5 of 200, limit 3) and S8 (4 of 200). With 800 more seeds S5 has 26 of 1,000 and stays above the limit. S8 has 10 of 1,000 and is within it (added later). With the author's wall, 1 of 200 faint green lamps and 3 of 200 faint screens pass, against a limit of 0, and live faces are read in 96 to 96.5% of windows instead of the reported 98 to 99%.

## Where my predictions were wrong

- **Expected to hold, failed:** N1, N2 and N5.
- **Expected to fail, held:** S0 at any row lag (W4) and 10% skin in the patch (W7). S3 on new seeds had 0 of 200.
- **L2:** I expected 36 to 46% and a worse result after the swap. It was 16%, and the swap is better than today.
- **L4** was worse than expected (69%, not 40 to 65%). **L5** (7%, not 20 to 45%), **J3** (73.5%, not 40 to 65%) and **W6** (92.5%, not 70 to 90%) were better.
- **N4** gave 0 to 0.3%, below my range. **W10** with a screen gave 36.5%, just above it. **K1:** 19 of 36 limits, not 16 of 33, and the report names 8 of the 19.

## Limits of this audit

- The strengths of screens, chewing and nods and the size of rooms are assumptions. They show that a hole can be reached, not how often this happens at a desk. The variation of chewing cycles (3 to 8%) is my guess, I found no published value.
- The pulses are built on the author's own signal model. The breathing swing comes from [one study of students](https://doi.org/10.36922/bh.3956), the slow hearts from [a wearable study](https://doi.org/10.1371/journal.pone.0227709) in which 95% of men averaged 50 to 80 BPM at rest.
- In L2 the light has the size of an author's pulse of 0.5 to 1.5% in green and was then turned to the measured angle. The plan did not say so clearly.
- Verdicts use the point values from the plan. N1 (2.0%, 0.7 to 4.3%) could be within 1%.
- Not tested: real faces, a real encoder, the real v0.4, and `browser-v2`, which has no weights yet.
- The guard was written by one AI agent and audited by another, and the same Claude model wrote the D6 audit that D7 was built against. No human has reviewed either.

## Reproduce

Python 3.9 or newer, standard library only, one process, about 42 MB.

```sh
F=experiments/shared_noise_guard/test_d7_audit.py
python3 $F                                # 31 tests, about 20 s
D7_AUDIT_GATE=1 python3 $F                # as a gate, 11 fail on 3c4e57e, about 70 s
D7_AUDIT_GATE=1 python3 $F --repaired     # the gate on D7 with all repairs in memory, passes
D6_AUDIT_GATE=1 python3 $F --repaired     # the D6 gate on the same version, passes
for g in blind far lag lag_live two patch dark dark_still light glide regions hearts fps good \
         stress spoofs negatives published_patch sweep_wall sweeps sweep_hearts claims conditions \
         repairs retimed wallfix edge steady; do
  python3 $F --probe $g                   # full size, 20 to 30 minutes in total
done
```

By default a test passes when the defect shows up as reported. With `D7_AUDIT_GATE=1` it demands the limit. Eight tests are left out of the gate. They need another input, a measurement or the caller, or they describe the reviewed version. A guard that accepts everything fails 13 tests of the gate, one that refuses everything fails 4. Deleting any one of 17 of D7's 22 conditions is noticed. The other five stop nothing on their own in any window here.
