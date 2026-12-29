"""Render results.json as the Markdown tables used in README.md."""

LATER = ("persistent", "fades", "daily", "setup_change")


def signed(value):
    return ("%+.2f" % (value + 0.0)).replace("-", "−").replace("+0.00", "0.00").replace("−0.00", "0.00")


def percent(share):
    return "%.0f%%" % (100 * share)


def rows(header, body):
    lines = ["| " + " | ".join(header) + " |", "|---" + "|---:" * (len(header) - 1) + "|"]
    return "\n".join(lines + ["| " + " | ".join(line) + " |" for line in body])


def cell(row):
    """Gain in BPM and share of people at least 1 BPM worse."""
    return "%s / %s" % (signed(row["all"][0]), percent(row["harmed"][0]))


def futures(r):
    s = r["scores"]
    body = [["*raw POS error*", ""] + ["*%.2f*" % s["raw"][w]["all"][0] for w in LATER]
            + ["*%.2f / %.2f*" % tuple(s["raw"]["state_bias"][k][0] for k in ("rest", "active")),
               "*%.2f*" % s["raw"]["persistent"]["change"][0]]]
    for name in ("ridge first", "naive first", "robust first", "by_windows first", "shrunk first",
                 "ridge spread", "naive spread", "robust spread", "shrunk spread"):
        same = s.get("same day, " + name)
        own = s[name]["state_bias"]
        body.append([name, signed(same["persistent"]["all"][0]) if same else ""]
                    + [cell(s[name][w]) for w in LATER]
                    + ["%s / %s" % (signed(own["rest"][0]), signed(own["active"][0])),
                       signed(s[name]["persistent"]["change"][0])])
    return rows(["Fit on ten labels", "Same-day split", "Persistent", "Fades", "Daily", "Setup change",
                 "State bias, rest / active", "Pulse change"], body)


def verdict(gate):
    failed = [k for k, v in gate.items() if k != "qualifies" and not v[0]]
    return "**qualifies**" if gate["qualifies"] else "fails " + ", ".join(failed)


def qualification(r):
    body = []
    for name in ("ridge first", "naive first", "shrunk first", "shrunk spread", "refit"):
        line = [name]
        for schedule in ("none", "weekly", "twice weekly", "daily"):
            key = name if schedule == "none" else "%s + rollback, %s" % (name, schedule)
            line.append(verdict(r["gates"][key]) if key in r["gates"] else "no labels to refit")
        body.append(line)
    return rows(["Correction", "No later labels", "Weekly", "Twice weekly", "Daily"], body)


def watched(r):
    s = r["scores"]
    body = []
    for name in ("naive first", "shrunk first", "shrunk spread", "refit"):
        for schedule in ("weekly", "twice weekly", "daily"):
            row = s["%s + rollback, %s" % (name, schedule)]
            body.append([name, schedule] + [cell(row[w]) for w in LATER] + [signed(row["state_bias"]["active"][0])])
    for name in ("naive first", "shrunk first", "shrunk spread"):
        row = s[name + " + rollback, daily at rest"]
        body.append([name, "daily at rest"] + [cell(row[w]) for w in LATER] + [signed(row["state_bias"]["active"][0])])
    body.append(["refit, no rollback", "twice weekly"]
                + [cell(s["refit, twice weekly"][w]) for w in LATER]
                + [signed(s["refit, twice weekly"]["state_bias"]["active"][0])])
    return rows(["With rollback", "Later labels", "Persistent", "Fades", "Daily", "Setup change",
                 "State bias, active"], body)


def weeks(r):
    s = r["scores"]
    keys = ["week%d" % n for n in range(1, 5)]
    body = [[name.split(",")[0], world.replace("_", " ")] + [signed(s[name][world][k][0]) for k in keys]
            for world in ("fades", "setup_change")
            for name in ("naive first", "shrunk spread", "shrunk spread + rollback, twice weekly")]
    return rows(["Gain by week", "World", "Days 4–10", "11–17", "18–24", "25–31"], body)


def leakage(r):
    s, body = r["scores"], []
    for name, note in (("shrunk spread + rollback", "nothing it may not"), ("cheat same day", "that day's own label"),
                       ("cheat future", "all later labels"), ("cheat whole period", "POS of days to come"),
                       ("cheat state tag", "the state tag, no POS")):
        key, moved = name + ", daily", r["leaks"][name]
        failed = [k for k, v in r["gates"][key].items() if k not in ("qualifies", "leakage") and not v[0]]
        body.append([name, note, "%d / %d" % (moved["moved"], moved["checked"]), signed(s[key]["persistent"]["all"][0]),
                     signed(s[key]["daily"]["all"][0]), signed(s[key]["no_pulse"]["over median spread"][0]),
                     ", ".join(failed) or "none"])
    return rows(["Arm, daily labels", "Uses", "Predictions moved", "Persistent", "Daily",
                 "No pulse, over median", "Accuracy gates failed"], body)


def labels(r):
    s, body = r["scores"], []
    for count, name in ((2, "2"), (10, "10"), (40, "40")):
        line = [name]
        for arm in ("naive first", "naive spread", "shrunk first", "shrunk spread"):
            row = s[arm if count == 10 else "%s %d" % (arm, count)]
            line.append("%s / %s" % (signed(row["persistent"]["all"][0]), signed(row["daily"]["all"][0])))
        body.append(line)
    return rows(["Calibration windows", "naive first", "naive spread", "shrunk first", "shrunk spread"], body)


def shares(r):
    """Guaranteed gain, worst loss and worst share of people harmed."""
    g, body = r["shares"], []
    for share in ("x0.2", "x0.3", "x0.4", "x0.5", "x0.6", "x0.8", "x1"):
        line = [share[1:]]
        for name in ("%s first", "%s spread", "%s first + rollback, twice weekly", "%s spread + rollback, twice weekly"):
            row = g[name % share]
            text = "%.2f / %.2f / %.1f%%" % (row["benefit"][1], row["loss"][1], 100 * row["harmed"][1])
            line.append("**%s**" % text if row["qualifies"] else text)
        body.append(line)
    return rows(["Share applied", "One day", "Three days", "One day + rollback", "Three days + rollback"], body)


def rule(r):
    body = []
    for outliers in ("outliers 0.08", "outliers 0"):
        for name in ("ridge first", "ridge spread", "ridge first 60", "robust first", "shrunk spread"):
            row = r["pilot"][outliers][name]
            body.append([name, "8%" if outliers.endswith("8") else "none", signed(row["persistent"]["change"])]
                        + ["%s / %s" % (percent(row[w]["advance"]), percent(row[w]["revised"]))
                           for w in ("persistent", "fades", "daily", "state_bias", "compressed")])
    return rows(["Pilot arm", "POS outliers", "Change gain", "Persistent", "Fades", "Daily", "State bias",
                 "Compressed"], body)


def people(r):
    t = r["persistence"]
    sizes = list(t["persistent"])
    return rows(["Ratio above ½"] + sizes, [
        [world] + [percent(t[world][n]["above_half"]) for n in sizes] for world in ("persistent", "fades", "daily")])


def sensitivity(r):
    names = list(next(iter(r["sensitivity"].values())))
    return rows(["Changed assumption"] + [n.split(",")[0] for n in names], [
        [label] + [verdict(gated[n]) for n in names] for label, gated in r["sensitivity"].items()])


TABLES = dict(futures=futures, qualification=qualification, watched=watched, weeks=weeks, leakage=leakage,
              labels=labels, shares=shares, rule=rule, people=people, sensitivity=sensitivity)


def render(results):
    return "\n\n".join("<!-- %s -->\n%s" % (name, table(results)) for name, table in TABLES.items())
