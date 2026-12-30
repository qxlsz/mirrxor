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

    settings = report.get("settings", {})
    meta_parts = [
        "Baseline condition `%s`, state key `%s`, subgroup key `%s`."
        % (report["baseline_condition"], report["state_key"], report["subgroup_key"]),
        "min people `%d`, min group people `%d`."
        % (settings.get("min_people", 10), settings.get("min_group_people", 10)),
    ]
    excluded = report.get("test_windows_excluded_in_sample", 0)
    if excluded:
        meta_parts.append("In-sample test windows excluded: %d." % excluded)
    without_ref = report.get("test_windows_without_reference", 0)
    if without_ref:
        meta_parts.append("Test windows without reference: %d." % without_ref)
    out = [
        "# MirrXor Bench · within-person pulse-change gates",
        "",
        " ".join(meta_parts),
        "",
    ]
    rows = []
    for arm, entry in report["arms"].items():
        g2, g3, g4 = entry["G2"], entry["G3"], entry["G4"]
        axes_parts = []
        sub = g4.get("subgroup") or {}
        if sub.get("evaluated"):
            g_bits = []
            for gname, ginfo in sub.get("groups", {}).items():
                if ginfo.get("suppressed"):
                    g_bits.append("%s (suppressed)" % gname)
                else:
                    g_bits.append("%s (%d)" % (gname, ginfo.get("people", 0)))
            if g_bits:
                axes_parts.append("groups: " + ", ".join(g_bits))
        enc = g4.get("encode") or {}
        if enc.get("evaluated"):
            e_bits = [
                "%s (%d)" % (cname, cinfo.get("people", 0))
                for cname, cinfo in enc.get("conditions", {}).items()
            ]
            if e_bits:
                axes_parts.append("encodes: " + ", ".join(e_bits))
        rows.append([
            arm,
            "PASS" if entry["passed"] else "FAIL",
            "pass" if entry["evaluable"]["passed"] else "fail",
            pct(entry["evaluable"].get("coverage")),
            "pass" if g2["passed"] else "fail",
            "pass" if g3["passed"] else "fail",
            "pass" if g4["passed"] else "fail",
            num(g2.get("overall_slope")),
            num(g2.get("overall_r")),
            num(g3.get("change_mae")),
            num(g3.get("skill_vs_rest")),
            num(g3.get("skill_vs_maneuver")),
            "; ".join(axes_parts) if axes_parts else "–",
            str(entry["evaluable"].get("people_not_scored", 0)),
            ", ".join(entry["failed"]) if entry["failed"] else "–",
        ])
    out.append(table(
        ["Arm", "Verdict", "Eval", "Cov", "G2", "G3", "G4", "Slope", "r",
         "Δ MAE", "Skill rest", "Skill man.", "Axes", "People not scored", "Failed"],
        rows,
    ))
    return "\n".join(out) + "\n"


def _fairness_stratum_counts(sc):
    win_parts = []
    without_total = 0
    any_suppressed = False
    for s in ("L", "M", "D"):
        info = sc["strata"].get(s, {})
        if info.get("suppressed"):
            win_parts.append("%s:suppressed" % s)
            any_suppressed = True
        else:
            win_parts.append("%s:%d" % (s, info.get("n_ref_valid_windows", 0)))
            without_total += info.get("people_without_estimates", 0)
    without_str = "suppressed" if any_suppressed else str(without_total)
    return "/".join(win_parts), without_str


def _fairness_arm_row(arm, label, sc):
    gates = sc["gates"]
    win_str, without_str = _fairness_stratum_counts(sc)
    return [
        arm if label is None else "%s (%s)" % (arm, label),
        "PASS" if sc["release_pass"] else "FAIL",
        sc["failure_mode"],
        "pass" if gates["G1"]["passed"] else "fail",
        "pass" if gates["G2"]["passed"] else "fail",
        "pass" if gates["G3"]["passed"] else "fail",
        "pass" if gates["G4"]["passed"] else "fail",
        "pass" if gates["G5"]["passed"] else "fail",
        "pass" if gates["G6"]["passed"] else "fail",
        num(gates["G1"]["value"]),
        pct(gates["G3"]["value"]),
        num(gates["G5"]["value"]),
        win_str,
        without_str,
        str(sc.get("people_without_calibration", 0)),
        ", ".join(sc["disparate_impact_gate_defects"]) if sc["disparate_impact_gate_defects"] else "–",
    ]


def fairness_gates(report):
    if report.get("kind") == "fairness_gates_study":
        cohorts = report["cohorts"]
        out = [
            "# MirrXor Bench · dual-metric skin-tone fairness gates study",
            "",
            "%d cohorts × %d people/stratum (%d windows/person/tier, seed %d). "
            "Synthetic generator results only."
            % (cohorts, report["people_per_stratum"], report["windows_per_person"], report["seed"]),
            "",
        ]
        rows = []
        for profile, m in report["profiles"].items():
            rows.append([
                profile,
                "%d/%d" % (m["tier1_pass_count"], cohorts),
                "%d/%d" % (m["tier2_pass_count"], cohorts),
                "%d/%d" % (m["joint_pass_count"], cohorts),
                "%d/%d" % (m["tier1_naive_g1_g2_pass_count"], cohorts),
                pct(m["tier1_mean_stratum_d_coverage"]),
                num(m["tier1_mean_stratum_d_mae_bpm"]),
                num(m["tier1_mean_aurc_ratio"]),
            ])
        out.append(table(
            ["Profile", "T1 pass", "T2 pass", "Joint", "T1 G1∧G2", "D cov", "D MAE", "AURC ratio"],
            rows,
        ))
        return "\n".join(out) + "\n"

    header = [
        "Tier `%s`, condition `%s`%s, stratum key `%s`, min people/stratum `%d`."
        % (
            report["tier"],
            report["condition"],
            "" if not report.get("tier2_condition") else " + `%s`" % report["tier2_condition"],
            report["stratum_key"],
            report["min_people_per_stratum"],
        ),
    ]
    smap = report.get("stratum_map")
    if smap:
        header.append("Stratum map: %s." % ", ".join("%s=%s" % item for item in sorted(smap.items())))
    excluded = report.get("test_windows_excluded_in_sample", 0)
    if excluded:
        header.append("In-sample test windows excluded: %d." % excluded)
    out = [
        "# MirrXor Bench · dual-metric skin-tone fairness gates",
        "",
        " ".join(header),
        "",
    ]
    rows = []
    for arm, entry in report["arms"].items():
        if report.get("mode") == "multi_tier":
            rows.append(_fairness_arm_row(arm, "tier1", entry["tier1"]))
            rows.append(_fairness_arm_row(arm, "tier2", entry["tier2"]))
        else:
            rows.append(_fairness_arm_row(arm, None, entry))
    out.append(table(
        ["Arm", "Verdict", "Failure mode", "G1", "G2", "G3", "G4", "G5", "G6",
         "Worst MAE", "Min cov", "AURC ratio", "Windows (L/M/D)", "People without estimates",
         "People without calibration", "Gate defects"],
        rows,
    ))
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
