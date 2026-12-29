"""Write the synthetic regression fixture. No person or recording is involved.

Run from the project root with python -m bench.fixtures.make_synthetic.
Every value comes from the seeded generator below, using uniform draws and
plain arithmetic so the file reproduces exactly on any platform.
"""
import json
from pathlib import Path
import random

PATH = Path(__file__).with_name("synthetic_windows.jsonl")
CONDITIONS = ("original", "crf28", "crf43")
BUDGETS = (60, 300)


def build(seed=7):
    rng = random.Random(seed)

    def noise(scale):
        return (rng.random() - .5) * 2 * scale

    def bpm(value):
        return float(min(180, max(42, round(value))))

    rows = []
    for index in range(1, 13):
        person = "S%02d" % index
        developed = index <= 4          # windows used to fit the shared model
        calibrated = 5 <= index <= 10   # held-out people with personal calibration
        offset = noise(4)               # stable personal bias of the model
        groups = dict(tone="tone_a" if index % 2 else "tone_b",
                      light="dim" if index % 3 == 0 else "bright")
        resting = 62 + 3 * index

        def window(day, slot, role, estimates=None):
            reference = bpm(resting + 6 * (day % 3) + noise(5))
            if role == "test" and index == 8 and day == 5 and slot == 11:
                reference = None        # failed contact reference
            base = dict(person_id=person, day=day, start_s=20.0 * slot,
                        window_id="%s-d%d-w%d" % (person, day, slot), role=role,
                        reference_bpm=reference, subgroups=groups)
            if role != "test":
                rows.append(dict(base, condition="original", estimates=[]))
                return
            truth = resting if reference is None else reference
            for condition in CONDITIONS:
                rows.append(dict(base, condition=condition,
                                 estimates=estimates(day, truth, condition)))

        def estimates(day, truth, condition):
            if condition == "crf43":    # bitrate gate rejects everything
                out = [dict(method=m, bpm=None, reasons=["compression"],
                            latency_s=round(.02 + noise(.005), 4)) for m in ("pos", "model")]
                if calibrated:
                    out += [dict(method="model", calibration_s=s, bpm=None,
                                 reasons=["compression"]) for s in BUDGETS]
                return out
            if index == 12:             # one person never passes face coverage
                return [dict(method=m, bpm=None, reasons=["insufficient_face"],
                             latency_s=round(.03 + noise(.005), 4)) for m in ("pos", "model")]
            harsh = condition == "crf28"
            spread = 9 if harsh else 2
            dim = groups["light"] == "dim"
            pos = truth + noise(spread + (3 if dim else 0))
            if rng.random() < (.35 if harsh else .08):
                pos = truth / 2 + noise(2)          # subharmonic lock
            model = truth + offset + noise(spread * .6 + (4 if dim else 0))
            out = [dict(method="pos", bpm=bpm(pos), latency_s=round(.08 + noise(.02), 4))]
            weak = rng.random() < (.3 if harsh else .1)
            out.append(dict(method="model", bpm=None if weak else bpm(model),
                            reasons=["insufficient_signal"] if weak else [],
                            latency_s=round(3.2 + noise(.4), 4)))
            if calibrated:
                for seconds in BUDGETS:
                    kept = offset * (.6 if seconds == 60 else .15)
                    out.append(dict(
                        method="model", calibration_s=seconds,
                        bpm=None if weak else bpm(truth + kept + noise(spread * .6)),
                        reasons=["insufficient_signal"] if weak else [],
                        latency_s=round(3.2 + noise(.4), 4)))
            return out

        if developed:
            for slot in range(4):
                window(0, slot, "fit")
            days = (0, 2, 3)            # day 0 test windows are in sample
        elif calibrated:
            for slot in range(15):      # 300 s across two days
                window(slot // 8, slot % 8, "calibration")
            days = (3, 5)
        else:
            days = (0,)
        for day in days:
            for slot in range(2):
                window(day, 10 + slot, "test", estimates)
    return rows


def main():
    with open(PATH, "w", encoding="utf-8") as out:
        for row in build():
            out.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
    print("%s written" % PATH.name)


if __name__ == "__main__":
    main()
