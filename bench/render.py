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


def compression_check(report):
    out = ["# MirrXor Bench · 0.015 bppf compression preflight", ""]
    if report.get("mode") == "vectors":
        summary = report["summary"]
        out.append(
            "Evaluated %d vectors: %d pass, %d warn, %d reject."
            % (summary["total"], summary["pass"], summary["warn"], summary["reject"])
        )
        out.append("")
        rows = []
        for vec_id, res in report["results"].items():
            bppf = res.get("bppf")
            rows.append([
                vec_id,
                res.get("verdict", ""),
                res.get("codec", ""),
                res.get("band") or res.get("tier") or "–",
                "–" if bppf is None else "%.4f" % bppf,
                ", ".join(res.get("warnings", ())) or "–",
                ", ".join(res.get("rejections", ())) or "–",
            ])
        out.append(table(["ID", "Verdict", "Codec", "Band / Tier", "bppf", "Warnings", "Rejections"], rows))
        return "\n".join(out) + "\n"
    if report.get("mode") == "batch":
        summary = report["summary"]
        out.append(
            "Evaluated %d items: %d pass, %d warn, %d reject."
            % (summary["total"], summary["pass"], summary["warn"], summary["reject"])
        )
        out.append("")
        rows = []
        for idx, res in enumerate(report["results"], 1):
            bppf = res.get("bppf")
            rows.append([
                idx,
                res.get("verdict", ""),
                res.get("codec", ""),
                res.get("band") or res.get("tier") or "–",
                "–" if bppf is None else "%.4f" % bppf,
                ", ".join(res.get("warnings", ())) or "–",
                ", ".join(res.get("rejections", ())) or "–",
            ])
        out.append(table(["#", "Verdict", "Codec", "Band / Tier", "bppf", "Warnings", "Rejections"], rows))
        return "\n".join(out) + "\n"
    bppf = report.get("bppf")
    rows = [[
        report.get("verdict", ""),
        report.get("codec", ""),
        report.get("band") or report.get("tier") or "–",
        "–" if bppf is None else "%.4f" % bppf,
        ", ".join(report.get("warnings", ())) or "–",
        ", ".join(report.get("rejections", ())) or "–",
    ]]
    out.append(table(["Verdict", "Codec", "Band / Tier", "bppf", "Warnings", "Rejections"], rows))
    return "\n".join(out) + "\n"
