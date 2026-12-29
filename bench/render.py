"""Markdown summaries of bench reports."""


def num(value, digits=2):
    if value is None:
        return "undefined"
    if isinstance(value, float):
        return ("%." + str(digits) + "f") % value
    return str(value)


def pct(value):
    return "undefined" if value is None else "%.1f%%" % (100 * value)


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |",
             "|" + "|".join("---" if i == 0 else "---:" for i in range(len(header))) + "|"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def ci(value):
    return "n/a" if value is None else "%s to %s" % (num(value[0]), num(value[1]))


def scored(report):
    out = ["# MirrXor Bench", "",
           "Baseline `%s`, baseline condition `%s`. MAE in BPM on accepted windows. "
           "Negative Δ favours the arm." % (report["baseline_method"], report["baseline_condition"])]
    for name, split in report["splits"].items():
        out += ["", "## " + name.replace("_", " ").capitalize()]
        if split is None:
            out += ["", "Not evaluated."]
            continue
        out += ["", "%d people, %d windows, %d with a valid reference."
                % (split["people"], split["windows"], split["reference_valid"]), ""]
        rows = []
        for condition, entry in split["conditions"].items():
            for arm, s in entry["arms"].items():
                v = entry["versus_baseline"].get(arm)
                rows.append([condition, arm, "%d/%d" % (s["n"], s["scheduled"]),
                             pct(s["coverage"]), num(s["mae"]), num(s["bias"]),
                             "–" if v is None else v["shared_windows"],
                             "–" if v is None else num(v["delta_mae"]),
                             "–" if v is None else ci(v["delta_mae_ci95"]),
                             num(s["latency"]["median_s"], 3)])
        out.append(table(["Condition", "Arm", "Accepted", "Coverage", "MAE", "Bias",
                          "Shared", "Δ MAE shared", "95% interval", "Median s"], rows))
        rows = [[condition, arm, s["matched_windows"], num(s["delta_mae"]),
                 entry["versus_baseline"].get(arm, {}).get("jointly_matched_windows", "–"),
                 num(entry["versus_baseline"].get(arm, {}).get("difference"))
                 if arm in entry["versus_baseline"] else "–"]
                for condition, entry in split["compression"].items()
                for arm, s in entry["arms"].items()]
        if rows:
            out += ["", "Compression, change from the baseline condition on matched windows.", "",
                    table(["Condition", "Arm", "Arm matched", "Arm Δ MAE", "Joint matched", "Joint Δ versus baseline"], rows)]
        for key, entry in split["subgroups"].items():
            rows = []
            for group, g in entry["groups"].items():
                if g.get("suppressed"):
                    rows.append([group, "suppressed", "", "", ""])
                    continue
                for arm, s in g["arms"].items():
                    rows.append([group, arm, g["people"], pct(s["coverage"]), num(s["mae"])])
            out += ["", "Subgroup `%s`." % key, "",
                    table(["Group", "Arm", "People", "Coverage", "MAE"], rows)]
    for method, entry in report["calibration"].items():
        rows = [[num(b["calibration_s"], 0), pct(b["coverage"]), num(b["common_mae"]),
                 num(b["delta_mae_versus_baseline"]), ci(b["delta_mae_ci95"]),
                 num(b["delta_mae_versus_constant"])] for b in entry["budgets"]]
        out += ["", "## Calibration duration, `%s` on future days" % method, "",
                "%d common windows from %d people. Baseline MAE %s."
                % (entry["common_windows"], entry["common_people"],
                   num(entry["baseline_common_mae"])), "",
                table(["Seconds", "Coverage", "MAE common", "Δ versus baseline",
                       "95% interval", "Δ versus constant"], rows)]
    if report["not_evaluated"]:
        out += ["", "## Not evaluated", ""]
        out += ["- %s: %s" % (k.replace("_", " "), v) for k, v in report["not_evaluated"].items()]
    return "\n".join(out) + "\n"


def aggregates(report):
    out = ["# MirrXor Bench · published aggregates", "",
           "Read from existing aggregate files. Dimensions marked invalid are shown for "
           "context and must not be used as comparisons."]
    for source in report["sources"].values():
        out += ["", "## %s · `%s` against `%s`" % (source["release"], source["arm"], source["baseline"]), ""]
        rows = [[condition, d["shared_windows"], num(d["baseline_mae"]), num(d["arm_mae"]),
                 num(d["delta_mae"])]
                for condition, d in source["dimensions"]["shared_windows"]["data"].items()]
        out += [table(["Condition", "Shared", "Baseline MAE", "Arm MAE", "Δ MAE"], rows), ""]
        for name, d in source["dimensions"].items():
            status = "valid" if d["valid"] else "not evaluated" if d["data"] is None else "not valid"
            out.append("- %s: %s. %s" % (name.replace("_", " "), status, d["note"]))
    return "\n".join(out) + "\n"


def change_gates(report):
    if report.get("kind") == "pulse_change_gates_study":
        out = [
            "# MirrXor Bench · within-person pulse-change gates study",
            "",
            "%d cohorts × %d people (%s). Synthetic generator results only."
            % (report["cohorts"], report["people_per_cohort"],
               ", ".join(report["conditions"])),
        ]
        for regime, models in report["regimes"].items():
            out += ["", "## " + regime.replace("_", " ").capitalize(), ""]
            rows = [
                [
                    name,
                    "%d/%d" % (m["passed_all"], m["cohorts"]),
                    "%d" % m["g2_passed"],
                    "%d" % m["g3_passed"],
                    "%d" % m["g4_passed"],
                    num(m["mean_overall_slope"]),
                    num(m["mean_overall_r"]),
                    num(m["mean_change_mae"]),
                    num(m["mean_skill_vs_rest"]),
                    num(m["mean_skill_vs_maneuver"]),
                ]
                for name, m in models.items()
            ]
            out.append(table(
                ["Model", "Pass all", "G2", "G3", "G4", "Slope", "r",
                 "Δ MAE", "Skill rest", "Skill man."],
                rows,
            ))
        return "\n".join(out) + "\n"

    out = [
        "# MirrXor Bench · within-person pulse-change gates",
        "",
        "Baseline condition `%s`, state key `%s`, subgroup key `%s`."
        % (report["baseline_condition"], report["state_key"], report["subgroup_key"]),
        "",
    ]
    rows = []
    for arm, entry in report["arms"].items():
        g2, g3, g4 = entry["G2"], entry["G3"], entry["G4"]
        rows.append([
            arm,
            "PASS" if entry["passed"] else "FAIL",
            "pass" if entry["evaluable"]["passed"] else "fail",
            "pass" if g2["passed"] else "fail",
            "pass" if g3["passed"] else "fail",
            "pass" if g4["passed"] else "fail",
            num(g2.get("overall_slope")),
            num(g2.get("overall_r")),
            num(g3.get("change_mae")),
            num(g3.get("skill_vs_rest")),
            num(g3.get("skill_vs_maneuver")),
            ", ".join(entry["failed"]) if entry["failed"] else "–",
        ])
    out.append(table(
        ["Arm", "Verdict", "Eval", "G2", "G3", "G4", "Slope", "r",
         "Δ MAE", "Skill rest", "Skill man.", "Failed"],
        rows,
    ))
    return "\n".join(out) + "\n"
