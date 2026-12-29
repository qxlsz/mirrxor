"""Build from published summary counts only. Run from repository root."""
import argparse
import ast
import json
import re
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
ENCODES = {"avi": "Original", "28": "CRF 28", "43": "CRF 43"}
MODELS = ("single", "candidate")


def count(n):
    if type(n) is not int or n < 0:
        raise ValueError("Expected a nonnegative count")
    return n


def metrics(n, accepted, good, bad):
    n, accepted, good, bad = map(count, (n, accepted, good, bad))
    if not n or not good + bad <= accepted <= n:
        raise ValueError("Inconsistent aggregate counts")
    return n, accepted, good, bad


def comparison(label, pair):
    def cell(index):
        parts = []
        for row in pair:
            x, n = row[index], row[0]
            value = f"{x}/{n} · {x/n:.1%}" if index != 3 else str(x)
            parts.append(f'<span>{value}</span>')
        return '<td><div class="pair">' + "".join(parts) + '</div></td>'

    bars = ''.join(f'<div><i style="width:{g/n:.3%}"></i></div>' for n, _, g, _ in pair)
    return (f'<tr><th>{label}</th><td class="bars">{bars}</td>'
            + ''.join(cell(i) for i in (2, 1, 3)) + '</tr>')


def controls(run):
    data = (run["baseline_controls"],
            {k: v["candidate"] for k, v in run["controls"]["0"].items()})
    positive = {"60", "90", "120"}
    negative = {"flat", "white", "smooth", "shared", "mix30", "mix50", "mix60", "36", "39", "186"}
    result = []
    for tests in data:
        if tests.keys() != positive | negative:
            raise ValueError("Review changed control set")
        def total(keys, field):
            return sum(count(tests[k][field]) for k in keys)
        result.append((total(negative, "accepted"), total(negative, "total"),
                       total(positive, "total") - total(positive, "failures"),
                       total(positive, "total")))
    return [f"{a:,}/{b:,}" for a, b, _, _ in result] + [f"{c:,}/{d:,}" for _, _, c, d in result]


def external(folder):
    first = (folder / "EMPD-RESULTS.md").read_text()
    second = json.loads((folder / "empd-batch2-results.json").read_text())["results"]
    if ("| CRF 28, single vs POS | 1 |" not in first
            or second["crf28"]["paired"]["n"] != 1):
        raise ValueError("Update the compressed overlap note")
    rows = []
    for batch in (1, 2):
        for key, label in (("source", "Source"), ("crf28", "CRF 28")):
            pair = []
            for model, name in (("single", "Single v0.4"), ("pos", "POS")):
                if batch == 1:
                    prefix = f"| {label} | {name} | "
                    line, = [s for s in first.splitlines() if s.startswith(prefix)]
                    cov, good, bad, abstain = line[len(prefix):].strip(" |").split("|")
                    a, n = map(int, cov.split()[0].split("/"))
                    g, m = map(int, good.split()[0].split("/"))
                    if n != m or a + int(abstain) != n:
                        raise ValueError("Check EMPD denominators")
                    pair.append(metrics(n, a, g, int(bad)))
                else:
                    d = second[key][model]
                    pair.append(metrics(second[key]["eligible"], d["outputs"], d["within5"], d["over10"]))
            rows.append(comparison(f"B{batch} · {label}", pair))
    return "".join(rows)


def build(audit, empd):
    record = json.loads(audit.read_text())
    run = record["runs"]["v07-cpu"]
    if (record["identical_outputs"] is not True or run["scope"] != "v07-development"
            or run["decision"] != "stop" or run["verdict"] != "fail"
            or run["replay_opened"] is not False or run["holdout_eligible"] is not False):
        raise ValueError("Review verdict and scope before updating the narrative")
    groups = run["groups"]["combined"]
    rows = []
    totals = [[0] * 4 for _ in MODELS]
    for key, label in ENCODES.items():
        pair = []
        for i, model in enumerate(MODELS):
            d = groups[key][model]
            row = metrics(d["total"], d["accepted"], d["within5"], d["over10"])
            pair.append(row)
            totals[i] = [a+b for a, b in zip(totals[i], row)]
        if pair[0][0] != pair[1][0]:
            raise ValueError("Unmatched attempts")
        rows.append(comparison(label, pair))
    rows.append(comparison("All encodes", totals))
    people = count(run["freeze"]["folds"]["full"]["fit_participants"])
    video = Path("pulse/video.py").read_text()
    regions = ast.literal_eval(re.search(r"^REGIONS = (.+)$", video, re.M)[1])
    if regions != [(.28, .13, .72, .30), (.15, .55, .41, .72), (.59, .55, .85, .72)]:
        raise ValueError("Review face geometry")
    boxes = "".join(f'<rect x="{x*100:g}" y="{y*100:g}" width="{(u-x)*100:g}" height="{(v-y)*100:g}"/>'
                    for x, y, u, v in regions)
    neg0, neg1, pos0, pos1 = controls(run)
    before, after = totals
    if not (before[2] > after[2] and before[3] < after[3]
            and all(groups[k]["single"]["total"] == 8 * people for k in ENCODES)):
        raise ValueError("Review the headline and window count")
    html = Template((HERE / "template.html").read_text()).substitute(
        boxes=boxes, people=people, rows="".join(rows), external=external(empd),
        neg0=neg0, neg1=neg1, pos0=pos0, pos1=pos1, n=before[0],
        good0=before[2], good1=after[2], bad0=before[3], bad1=after[3])
    (HERE / "pulse.html").write_text(html)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, default=Path("temporal_audit/v07-report.json"))
    parser.add_argument("--empd", type=Path, default=Path("../pulse-external"))
    args = parser.parse_args()
    build(args.audit, args.empd)
