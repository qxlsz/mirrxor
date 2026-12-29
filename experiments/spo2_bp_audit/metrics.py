"""Scores for paired predictions and references, with closed forms for normal errors."""
import math

BHS = (("A", (.60, .85, .95)), ("B", (.50, .75, .90)), ("C", (.40, .65, .85)))
LIMITS = (5, 10, 15)


def mean(values):
    values = list(values)
    return math.fsum(values) / len(values) if values else None


def summary(errors):
    """Mean absolute error, bias, sample SD and root-mean-square of signed errors."""
    errors = list(errors)
    if not errors:
        return dict(n=0, mae=None, bias=None, sd=None, rms=None)
    bias = mean(errors)
    sd = math.sqrt(math.fsum((e - bias) ** 2 for e in errors) / (len(errors) - 1)) if len(errors) > 1 else None
    return dict(n=len(errors), mae=mean(abs(e) for e in errors), bias=bias, sd=sd,
                rms=math.sqrt(mean(e * e for e in errors)))


def grade(shares):
    """British Hypertension Society letter from the shares of errors within 5, 10 and 15 mmHg."""
    for letter, needed in BHS:
        if all(got >= want for got, want in zip(shares, needed)):
            return letter
    return "D"


def bhs(errors):
    errors = [abs(e) for e in errors]
    return grade([sum(e <= limit for e in errors) / len(errors) for limit in LIMITS]) if errors else None


def within_5_8(errors):
    """Mean error within 5 mmHg and SD within 8 mmHg, the first ISO 81060-2 accuracy criterion."""
    s = summary(errors)
    return s["sd"] is not None and abs(s["bias"]) <= 5 and s["sd"] <= 8


def slope(x, y):
    """Least-squares slope of y on x, or None without spread in x."""
    if len(x) < 2:
        return None
    a, b = mean(x), mean(y)
    spread = math.fsum((u - a) ** 2 for u in x)
    return math.fsum((u - a) * (v - b) for u, v in zip(x, y)) / spread if spread > 1e-9 else None


def normal_scores(sd):
    """What unbiased normal errors of a given SD score, with no simulation."""
    shares = [math.erf(limit / (sd * math.sqrt(2))) for limit in LIMITS]
    return dict(mae=sd * math.sqrt(2 / math.pi), shares=shares, grade=grade(shares))


def widest_sd(letter):
    """Largest SD of unbiased normal errors that still earns a letter. Solved by bisection."""
    low, high = .1, 60.
    for _ in range(60):
        middle = (low + high) / 2
        if normal_scores(middle)["grade"] <= letter:
            low = middle
        else:
            high = middle
    return low
