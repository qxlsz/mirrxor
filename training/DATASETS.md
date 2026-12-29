# Pulse training eligibility manifest

Require paired facial RGB and independent contact pulse with a common clock, participant grouping, local research access and permission for this use. Include every usable prepared pair from the two pinned experiments. No attempt to infer identities, align unrelated people or redistribute inputs or weights.

| Domain and source | Disposition | Reason |
|---|---|---|
| [MCD-rPPG](../README.md) | Include six frontal pairs, five people | Synchronized contact vectors, approximate frame clock. Use both states of one participant for training. Other views, sessions and subjects outside the prepared subset. |
| [EMPD](../MODEL-v02.md) | Include four Part 1 pairs, four people | One complete 20 s excerpt per distinct participant with 60 Hz PPG. Other recordings and event streams outside the fixture. |
| [PhyRec](../docs/china-signal-data.md), [RECOLA, StressID, K-EmoCon, LADH and VitalVideos](../docs/paired-data.md) | Defer | No approved local paired release for this run. Access agreements, missing channels or timing need review. |
| [PURE, UBFC](../MODEL-v02.md) | Exclude | External model development or evaluation sources. No authorized local participant fixtures. |
| [MPEblink, HUST-LEBW](../docs/china-signal-data.md), [ACNE04 and other face images](../docs/china-image-data.md) | Exclude | Blink labels and static skin images lack aligned pulse references. |
| [TonguExpert, BioHit, Chengdu, FDU-TCMSU, BTBU](../docs/china-image-data.md) | Exclude | TCM tongue images, masks and clinical outcomes cannot provide facial video pulse supervision. |
| [Chinese Academy pulse catalogue, Su et al., TCM-Ladder](../docs/china-signal-data.md) | Exclude | Reviewed access, unverified raw facial video alignment or educational material only. |
| [Emilia-NV, Nonspeech7k, SPRSound](../docs/china-signal-data.md), [Columbia ICSL, asthma speech, EmoWork](../docs/paired-data.md) | Exclude | Speech, breathing, heart rate or derived features without verified accessible synchronized raw face and PPG. |
| [Polar, Apple Watch, Oura](../docs/wearables.md), [sensor kits](../docs/sensor-kits.md) | Defer | Reference hardware options. No paired consented pilot data available. |
| [Clinical papers](../docs/china-papers.md), [checkpoints](../docs/china-checkpoints.md) | Exclude | Publications and pretrained models do not supply paired participant records. |

The two included sources are marked CC BY 4.0. See linked model cards for attribution, changes and use limits. No collection, access applications or participant uploads are part of this experiment.
