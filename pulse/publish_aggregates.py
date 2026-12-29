"""Read local comparison JSON from stdin and suppress singleton error summaries."""
import json
import sys

data = json.load(sys.stdin)
for split in ('fresh', 'replay'):
    for results in data[split].values():
        for key in ('prior', 'candidate'):
            row = results[key]
            if row['accepted'] == 1:
                row['mae'] = None
        if results['matched'] == 1:
            results['matched_mae'] = dict(prior=None, candidate=None)
print(json.dumps(data, indent=2, allow_nan=False))
