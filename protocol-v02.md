# MirrXor 0.2 evaluation plan

Frozen before computing any participant predictions or reference rates.
Use the first recording of each of the first four distinct EMPD Part 1
participants in TAR order. Group by metadata Participants, with one
canonical recording and window [0,20) per participant shared by the original
and libx264 fast CRF 28 and 43 re-encodes. No fitting or threshold selection.
Exclude all of MCD-rPPG, including all five prior subjects. PURE training and UBFC evaluation are separate from EMPD.

Use frame times relative to the first frame and contiguous finger PPG Count
from 0 at 60 Hz. Require at least 20 seconds, strictly increasing timestamps,
maximum gap 50 ms and cumulative video clock difference under 50 ms versus
30 Hz over the window. Require re-encoded aligned frames within 40 ms.
Stop on invalid timing, pairing or flat reference. Use the Hann peak from
1200 contact samples at 60 Hz on a 1 BPM grid from 42 to 180.

Use unchanged mirror.analyze gates for POS. RhythmFormer shares structural
and POS amplitude gates, requires a fixed crop within 210 ms, four nonflat
finite predictions and its own seven-bin spectral fraction >= 0.18.
No post-hoc rescoring. Report accepted counts, failures, coverage, signed
estimate-minus-contact bias, MAE, counts over 10 BPM absolute error and
paired changes on the intersection of accepted windows, including across
encodes. Zero accepted means undefined errors.
