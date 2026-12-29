"""Invented people with resting, perturbed and later-day readings. Nothing here is measured.

Blood pressure (BP) is systolic, in mmHg. Oxygen saturation (SpO2) is in percent.
The spreads below are assumptions chosen to be plausible for seated adults.
"""
TONES = ("I-II", "III-IV", "V-VI")
VISITS = (0, 7, 14, 28)
CALIBRATION, LIBRARY, REST = 3, 4, 4      # day 0 resting windows by purpose
FOLLOW_UP = 4                             # resting windows at each later visit

# Mean change in BP and in heart rate, with the between-person SD of the heart rate change.
# The between-person SD of the BP change is an argument, because the audit depends on it.
MANEUVERS = {"handgrip": (25, 12, 4), "cold_hand": (22, 3, 3), "squat_to_stand": (-25, 20, 5)}

DAY_SD, WINDOW_SD, REFERENCE_SD = 5, 3, 2
PULSE_NOISE, FACE_NOISE = 4, .15

PLATEAUS = (97, 94, 91, 88, 85, 82, 79, 76, 73, 71)


def bp_cohort(count, rng, healthy=True, response_sd=8, drift_per_day=.35):
    """People and windows. `healthy` keeps resting BP in a narrow, young, normotensive band."""
    people, windows = [], []
    for index in range(count):
        age = rng.uniform(20, 40) if healthy else rng.uniform(20, 75)
        male, bmi = rng.random() < .5, rng.gauss(23, 2.5) if healthy else rng.gauss(27, 4.5)
        rest = (114 + .25 * (age - 30) + 5 * male + .6 * (bmi - 23) + rng.gauss(0, 6) if healthy else
                122 + .5 * (age - 47) + 5 * male + .9 * (bmi - 27) + rng.gauss(0, 12))
        person = dict(tone=TONES[index % 3], age=age, male=float(male), bmi=bmi, rest=rest,
                      pulse=rng.gauss(68, 8), gain=rng.gauss(1, .1),
                      drift=rng.gauss(0, drift_per_day), face=[rng.gauss(0, 1) for _ in range(6)])
        people.append(person)

        def window(state, visit=0, day=0, change=0, beats=0):
            true = rest + day + change + rng.gauss(0, WINDOW_SD)
            windows.append(dict(
                person=index, state=state, visit=visit, reference=true + rng.gauss(0, REFERENCE_SD),
                heart=person["pulse"] + beats + rng.gauss(0, 2),
                optical=person["gain"] * (true - rest), noise=rng.gauss(0, PULSE_NOISE),
                face=[f + rng.gauss(0, FACE_NOISE) for f in person["face"]]))

        purposes = ["library"] * LIBRARY + ["rest"] * REST
        rng.shuffle(purposes)
        for state in ["calibration"] * CALIBRATION + purposes:
            window(state)
        for name, (mean, beats, beats_sd) in MANEUVERS.items():
            change, extra = rng.gauss(mean, response_sd), rng.gauss(beats, beats_sd)
            for _ in range(2):
                window(name, change=change, beats=extra)
        for visit in VISITS[1:]:
            day = rng.gauss(0, DAY_SD)
            for _ in range(FOLLOW_UP):
                window("follow_up", visit=visit, day=day)
    return people, windows


def spo2_cohort(count, rng, desaturate=True):
    """Room-air windows, then optional plateaus from 97 down to 71 percent."""
    people, windows = [], []
    for index in range(count):
        rest = min(99.5, rng.gauss(97.5, .8))
        people.append(dict(tone=TONES[index % 3], offset=rng.gauss(0, .8)))
        levels = [("calibration", rest)] * 2 + [("rest", rest)] * (3 if desaturate else 6)
        levels += [("plateau", level + rng.gauss(0, 1)) for level in PLATEAUS] if desaturate else []
        for state, level in levels:
            true = min(100, level + (rng.gauss(0, .6) if state != "plateau" else 0))
            windows.append(dict(person=index, state=state, true=true, noise=rng.gauss(0, 2),
                                reference=min(100, true + rng.gauss(0, .5))))
    return people, windows
