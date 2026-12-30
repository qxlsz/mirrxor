# Pulse 0.3 evaluation plan

Before fitting or gate development, fix MCD frontal after-exercise pairs ordered
lexically as in v0.1, one-based ranks 1–32. Use 1,2,4,6–22 for fitting and
development only. Reserve 23–32 for new evaluation and 3,5 for separate pilot
replay. Missing or invalid pairs excluded with counts, no substitutions.
Eight adjacent 20 s windows from zero per recording. Assume 29.9 Hz capture
for both frame indices and synchronized contact samples. Compare original,
H.264 fast CRF 28 and 43, no audio. Report pooled accepted MAE, RMSE, signed
estimate minus reference, errors over 10 BPM, coverage, same-window pooled
POS, intersections across codecs and new passes after compression. Reference
is strongest Hann peak 42–180 BPM of contact signal. Freeze code and fitted
weights before evaluation. No test tuning.

Hold out synthetic seeds 9000–9099 for each of white and smoothed RGB noise,
flat trace, 36/39/186 BPM interference, and 60/90/120 BPM positive controls.
Test feature gates independently from detector. Check missing bitrate and
re-encoding. Report false passes and control coverage. Synthetic acceptance
cannot establish physiological accuracy.
