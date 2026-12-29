# Paired compression diagnostic lock

Local MCD research under [dataset restrictions](../pulse/README.md).
After the [trace regression](WAVEFORM-RESULTS.md), use just the 28
[development participants](../pulse/V04.md), eight aligned 598-frame
intervals each at 29.9 Hz. No replay or test. No new training recipe.
Reproduce grouped v0.4 by rank modulo four, fitting only on independent
tracks outside the scoring fold. Require exact published acceptance,
within-five and over-ten counts. Keep structural failures in coverage.

Compare original, CRF 28 and CRF 43 with independent v0.4 tracks.
Repeat both encodes with frame-identical original boxes and original
tracking flags. Record box overlap and face availability. Compare all
five on common usable intervals and separately count structural changes.
Original boxes and contact labels are diagnostic only.

Measure pooled POS normalized power in the reference ±3 BPM within
42–180 BPM. Compare mean mass and top-1/3/5 hits within five against
all nonidentity cyclic shifts of participant labels at the same interval
on the full schedule. Rank v0.4 local maxima including endpoints with
greedy exclusion within 10 BPM. Count top-one misses with a top-five
hit, accepted within-five and over-ten, and accurate top-one abstentions.
Publish counts only for groups with fewer than ten people.

Recovery using source tracks suggests tracking sensitivity. Persistent
loss versus original on shared boxes suggests weaker observable signal.
Excess candidate hits over shifts with top-one errors suggests selection
headroom. These mechanisms can coexist. None proves irrecoverability.

If CRF 28 has at least five more common top-one hits using source boxes,
test one inference-only variant with stronger box smoothing (new box
weight .06 instead of .12). Otherwise if CRF 28 common independent
top-five beats shifts and rescues at least five top-one errors, test
one rerank by multiplying scores by 1 plus pooled POS ±3 mass, retaining
the original acceptance mask. No second attempt. Compare paired gains,
losses, coverage and large misses per encode against frozen v0.4. Require
no lower coverage or accurate yield, no extra large misses per encode,
and a strict pooled accuracy gain to justify further development.
Reused FIT results are descriptive only.

## Reproduction and fields

Use a fresh checkout, local CPU, pinned pulse dependencies and ffmpeg.
Read the [dataset terms](../pulse/README.md) and obtain authorization
before running. Preparation reads only the pinned FIT pairs and inventory.
Keep the generated directory private and remove it after checking outputs.

```sh
umask 077
export PYTHONPATH=pulse:temporal VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
mkdir .private
python -m unittest temporal.test_signal_fit
python temporal/prepare_fit.py > .private/log 2>&1
python temporal/regions_fit.py --consent
python temporal/signal_fit.py --consent > .private/aggregate.json
```

Use CPython with assertions enabled. The diagnostic reads the suspended
frozen frame generator to recover exact frame pixels and floating boxes.
It checks LFS digests, packet counts, frame shape and time, every baseline
crop and flag union against the independent caches, and original crop
parity. Shared boxes carry source missing frames and flags through
resampling, including source quality flags. Color jumps are assessed on
the actual sampled colors. Thus coverage changes include flag effects.
The grouped fits use the frozen recipe. Only the digest check fits all
development participants together. Inference uses the excluded fold.

In the aggregate, `fixed` denotes shared source tracks. `full` keeps the
entire schedule. `common` requires successful resampling in every arm.
Hits and mass are computed before acceptance on usable windows only.
The shifted vectors give mass, then counts at k = 1, 3, 5, averaged
or maximized across 27 shifts. Controls reuse the same scored windows
and rotate labels from all FIT participants. Shift maxima are descriptive,
not significance tests. Hits at higher k include the lower ranks.
Rescues count top-one errors with a top-five hit, including rejected
windows unless marked accepted. Paired gains and losses compare the
first arm to the second in order of usable, top-one hit, top-five hit,
accepted, accurate accepted, and accepted over ten. Lower and higher
count participants by direction of mean reference mass change on common
intervals. Tracking overlap is mean intersection over union on frames
where both detectors supply a box.
