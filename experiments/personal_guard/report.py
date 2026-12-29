"""Render results.json as the Markdown tables used in experiments/drift/README.md."""
from rivals import MAIN, PARTS
from trajectories import SCENARIOS

NAMES = {"over2": "harm over 2", "over5": "harm over 5", "harmed": "people harmed", "within10": "pairs to stop",
         "within25": "pairs to stop", "false_rollback": "false rollback", "false_start": "false start",
         "kept": "gain lost to bursts"}
LABEL_FAULTS = ("clock", "watch offset", "external", "reuse", "early bursts")


def signed(value):
    return ("%+.2f" % (value + 0.0)).replace("-", "−").replace("+0.00", "0.00").replace("−0.00", "0.00")


def percent(x):
    return "%.1f%%" % (100 * x)


def rows(header, body):
    lines = ["| " + " | ".join(header) + " |", "|---" + "|---:" * (len(header) - 1) + "|"]
    return "\n".join(lines + ["| " + " | ".join(line) + " |" for line in body])


def verdict(gate):
    failed = list(dict.fromkeys(NAMES.get(k, k) for k, v in gate.items() if k != "passes" and not v[0]))
    return "**passes**" if gate["passes"] else ", ".join(failed)


def half(cell, metric):
    """The worse of the two halves."""
    return max(cell[metric + "_1"][0], cell[metric + "_2"][0])


def top(cells, metric):
    """The worst gated scenario, by its mean."""
    where = max((s for s in cells if s != "wrong Watch"), key=lambda s: half(cells[s], metric))
    return "%s, %s" % (percent(half(cells[where], metric)), where) if half(cells[where], metric) else "0.0%"


def stops(cell):
    """Median and 90th percentile of the pairs delivered before a bad offset was withdrawn."""
    if "pairs" not in cell:
        return "none shown"
    return " / ".join("never" if v is None else str(v) for v in cell["pairs"])


def summary(r, names):
    body = []
    for name in names:
        c = r["scores"][name]
        back = c["clean"]["alarm"]
        body.append([name, signed(c["clean"]["gain"][0]), percent(c["clean"]["ever"][0]),
                     percent(back[0]) if back[3] else "none shown", top(c, "over2"), top(c, "over5"),
                     stops(c["swap"]), stops(c["new setup"]), verdict(r["gates"][name])])
    return rows(["Policy", "Clean gain, BPM", "People corrected", "False rollback", "Worst harm over 2 BPM",
                 "Worst harm over 5 BPM", "Pairs to stop, swap", "Pairs to stop, new setup", "Gates failed"], body)


def policies(r):
    return summary(r, list(MAIN))


def parts(r):
    return summary(r, ["guard"] + list(PARTS))


def harm(r, metric="over2"):
    names = [n for n in MAIN if n != "frozen v0.4"]
    return rows(["Scenario"] + names, [[s] + [percent(half(r["scores"][n][s], metric)) for n in names]
                                       for s in SCENARIOS])


def harm5(r):
    return harm(r, "over5")


def gain(r):
    names = [n for n in MAIN if n != "frozen v0.4"]
    return rows(["Gain on days 31 to 60"] + names, [[s] + [signed(r["scores"][n][s]["gain_2"][0]) for n in names]
                                                   for s in SCENARIOS])


def kept(r):
    """What label faults cost: gain on days 31 to 60 for the guard and for the guard without its gates."""
    names = ["guard", "no gates", "online"]
    return rows(["Gain on days 31 to 60"] + names, [[s] + [signed(r["scores"][n][s]["gain_2"][0]) for n in names]
                                                   for s in ("clean",) + LABEL_FAULTS])


def twins(r):
    return rows(["Policy", "The camera moved", "The Watch moved"], [
        [n] + ["%s / %s" % (signed(t[w]["gain"]), percent(t[w]["over2"])) for w in ("camera", "Watch")]
        for n, t in r["twins"].items()])


def sensitivity(r):
    base = dict(gates=r["gates"]["guard"], gain=r["scores"]["guard"]["clean"]["gain"],
                ever=r["scores"]["guard"]["clean"]["ever"])
    return rows(["Changed assumption", "Clean gain, BPM", "People corrected", "Worst harm over 2 BPM", "False rollback",
                 "Gates failed"],
                [[name, signed(v["gain"][0]), percent(v["ever"][0]), percent(v["gates"]["over2"][1]),
                  percent(v["gates"]["false_rollback"][1]), verdict(v["gates"])]
                 for name, v in {"none": base, **r["sensitivity"]}.items()])


def earlier(r):
    body = []
    for schedule, v in r["drift"].items():
        g = v["gates"]
        failed = [k for k, x in g.items() if k != "qualifies" and not x[0]]
        body.append([schedule] + [signed(v["gain"][w]) for w in ("persistent", "fades", "daily", "setup_change")]
                    + ["**qualifies**" if g["qualifies"] else ", ".join(failed)])
    return rows(["Later labels in the drift trial", "Persistent", "Fades", "Daily", "Setup change", "Gates failed"], body)


def limits(r, name="guard"):
    """Every gate for one policy, at the end of the interval that counts against it."""
    share, bpm = percent, lambda v: "%.2f BPM" % v
    form = dict(benefit=("Gain on `clean`", "at least", bpm), over2=("Readings over 2 BPM worse", "at most", share),
                over5=("Readings over 5 BPM worse", "at most", share), loss=("Average loss", "at most", bpm),
                harmed=("People 1 BPM or more worse", "at most", share),
                within10=("Bad offsets gone within 10 pairs", "at least", share),
                within25=("Bad offsets gone within 25 pairs", "at least", share),
                false_rollback=("Good corrections rolled back", "at most", share),
                false_start=("People corrected for a bias that changes daily", "at most", share),
                kept=("Later gain left after bursts of bad labels", "at least", share))
    body = []
    for key, (title, side, show) in form.items():
        good, value, where = r["gates"][name][key]
        body.append([title, "%s %s" % (side, show(r["limits"][key])), show(max(0.0, value)),
                     where if value > 0 else "", "passes" if good else "**fails**"])
    seen, broken = r["invariants"]["seen"], sum(r["invariants"]["broken"].values())
    body.append(["Broken promises", "0", "%d in %s events" % (broken, format(seen["events"], ",")), "abuse",
                 "**fails**" if broken else "passes"])
    return rows(["Gate", "Limit", "Guard, least favourable end", "Set by", "Result"], body)


def facts(r):
    """Numbers quoted in the text that no other table shows."""
    s = r["scores"]
    share = lambda name, where: percent(s[name][where]["gain_2"][0] / s[name]["clean"]["gain_2"][0])
    faults = lambda name: percent(max(half(s[name][w], "over2") for w in LABEL_FAULTS))
    body = [["later gain left, %s, %s" % (n, w), share(n, w)]
            for n in ("guard", "no gates") for w in ("external", "reuse", "early bursts")]
    body += [["worst harm over 2 BPM when only labels are wrong, %s" % n, faults(n)] for n in ("guard", "no gates")]
    body += [["people corrected on daily, %s" % n, percent(s[n]["daily"]["ever"][0])] for n in ("guard", "no shadow")]
    body += [["harm over 2 BPM, %s, %s" % (w, n), percent(half(s[n][w], "over2"))]
             for w, n in (("silence", "no lease"), ("watch offset", "retry"), ("exercise", "threshold"))]
    body += [["bad offsets gone within 25 pairs, %s" % w, percent(s["guard"][w]["within25"][0])]
             for w in ("swap", "new setup")]
    body += [["readings changed on clean, days 31 to 60", percent(s["guard"]["clean"]["changed_2"][0])],
             ["clean gain, guard over online", percent(s["guard"]["clean"]["gain"][0] / s["online"]["clean"]["gain"][0])]]
    return rows(["Quoted in the text", "Value"], body)


def invariants(r):
    seen, broken = r["invariants"]["seen"], r["invariants"]["broken"]
    return rows(["Promise", "Broken"], [[k, str(v)] for k, v in broken.items()]) + "\n\n" + ", ".join(
        "%s %s" % (format(v, ","), k) for k, v in seen.items())


TABLES = dict(limits=limits, policies=policies, parts=parts, harm=harm, harm5=harm5, gain=gain, kept=kept,
              twins=twins, sensitivity=sensitivity, earlier=earlier, invariants=invariants, facts=facts)


def render(results):
    return "\n\n".join("<!-- %s -->\n%s" % (name, table(results)) for name, table in TABLES.items())
