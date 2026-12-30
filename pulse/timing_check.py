"""Secondary replay-only sensitivity analysis. No labels change."""
from collections import Counter
import json

import av
import numpy as np

from diagnose_peaks import GROUPS, NAMES, ROOT, batches, offsets, verify_all


def timing():
    result = {key: Counter() for key in (*NAMES, 'target_five', 'new_single_avi', 'new_offline_avi')}
    for group, ranks in GROUPS.items():
        for r, c, j, y, x, estimates, *_ in batches(ranks):
            if j == 0 and c == 'avi':
                ppg = np.load(ROOT/f'{r}.npy', allow_pickle=False)
                with av.open(str(ROOT/f'{r}.avi')) as video:
                    rate = float(video.streams.video[0].average_rate)
            for i, bpm in enumerate(estimates):
                if bpm is None or abs(bpm-y) <= 10:
                    continue
                keys = [NAMES[i]]
                if group == 'replay41' and i == 0:
                    keys.append('target_five')
                if i and c == 'avi' and (estimates[0] is None or abs(estimates[0]-y) <= 10):
                    keys.append('new_'+NAMES[i]+'_avi')
                shifted = list(offsets(ppg, j))
                for key in keys:
                    counts = result[key]
                    counts['misses'] += 1
                    counts['reference_changed_over5'] += int(any(abs(y-q) > 5 for q in shifted))
                    counts['still_over10_all_offsets'] += int(all(abs(bpm-q) > 10 for q in shifted))
                    counts['within5_any_offset'] += int(any(abs(bpm-q) <= 5 for q in shifted))
                    # Hypothetical frequency scale only, same sample interval for both streams.
                    counts['within5_common_header_scale'] += int(abs(bpm-y)*rate/29.9 <= 5)
    return result


if __name__ == '__main__':
    verify_all()
    print(json.dumps(timing(), indent=2))
