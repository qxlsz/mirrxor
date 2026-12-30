"""Build from published summary counts only. Run from repository root."""
import argparse
import ast
import hashlib
import json
import re
import subprocess
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
ENCODES = {"avi": "Original", "28": "CRF 28", "43": "CRF 43"}
BASE_LEDGER = "657ffef4210ce79bab00732a2bb13932f85eac49"
V11_HEAD = "2a5b8cec555f18f002feb45ef54906f644b21b5616e626815118d2133e6614c0"
V11_AUDIT = "bc161fcba27ba92dad5aa6a975807ae9fdfbb0ad"
V12_HEAD = "5ea6f5529afd9ab4047cf7f925cb47809b1ea0f3681e38d084d972efcf311dba"
V12_AUDIT = "825e88ab8c54b7070b283d94d7770901a1229d48"
V12_TRAINER = "0b5ccb7ad23b6f13fe1d6fb3b7fa5186d5ef005e"
V13_HEAD = "736819872ce04cef5f15d4c5e9e9edfa59b5f27ce7617716eaf174d3b6dec6a9"
V13_AUDIT = "39c55f55d33373e4078f87856c96c6281121fcb2"
V13_TRAINER = "522c71d83f67b31128195a66c7727868b9d7a0c2"
V13_REPORT_SHA256 = "0b123590b13974d1613decf83bacb3054fe9913aef3dd4b92ce3631ab5618193"
V14_HEAD = "38e1a76e5a354d6894d56a06d715d40c65a30e63c41e855a6232de58c4382a7f"
V14_AUDIT = "a716b6eb20d852e33b80ee413fef0a38fc06b2ff"
V14_TRAINER = "b276673a461032810853c6eeec66e8ddebae6aab"
V14_REPORT_SHA256 = "33641d3cf1a9fd1b70f5ecfc45284812798f1862c67bd2022464774901ce2b48"
SNAPSHOT = "ae6d7c3740ca5b457f0add0ff91d1547cd9bdf4be075578afb0fde5ac71f3b34"
AUDIT = "c7c81271e6478b98e6465448d078cceb3dc5c4d3"
TRAINER = "4926ed51ec7ff7acede883ac93945d02de89710e"
REPORT_SHA256 = "dc837aa7bd73cbd7d848f319268c46c88fcf33e4c5ad2b90ca97784e044a6951"
SUPPLEMENT = "b2ed5817598cd10f56ac6e158993fe37505adb67"


def aggregate(revision, name):
    return subprocess.check_output(["git", "show", f"{revision}:{name}"])


def continuation_ledger(revision, entry_path):
    base = aggregate(BASE_LEDGER, "ratchet/ledger.jsonl").decode().splitlines()
    entry = json.loads(aggregate(revision, entry_path))
    line = json.dumps(entry, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return "\n".join(base + [line])


def default_ledger():
    return continuation_ledger(TRAINER, "v15_blood/evidence/ledger-entry.json")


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


def external(folder):
    def read(name):
        if folder is not None:
            return (folder / name).read_text()
        revision = "c5b5d191d6813c1028f5279fe022b9dc68c7e676"
        return aggregate(revision, name).decode()

    first = read("EMPD-RESULTS.md")
    second = json.loads(read("empd-batch2-results.json"))["results"]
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


def checked(d, n):
    row = metrics(d["total"], d["accepted"], d["within5"], d["over10"])
    if row[0] != n or count(d["abstained"]) + row[1] != n:
        raise ValueError("Unexpected denominator")
    return row


def trials(ledger, report):
    # Sibling audits (v0.11, v0.12, v0.13, v0.14, v0.15) share v0.10. Validate each chain independently and combine display rows only.
    prefix = ledger.splitlines()[:8]
    siblings = []
    sibling_ledgers = (
        (aggregate(V11_AUDIT, "ratchet/ledger.jsonl").decode(), V11_HEAD),
        (aggregate(V12_AUDIT, "ratchet/ledger.jsonl").decode(), V12_HEAD),
        (continuation_ledger(V13_TRAINER, "v13_blood/evidence/ledger-entry.json"), V13_HEAD),
        (continuation_ledger(V14_TRAINER, "v14_blood/evidence/ledger-entry.json"), V14_HEAD),
    )
    for sibling, head in sibling_ledgers:
        if sibling.splitlines()[:8] != prefix:
            raise ValueError("Unexpected shared history")
        siblings.append(branch(sibling, report, head))
    result = branch(ledger, report, SNAPSHOT)
    for key in ("summary", "detail"):
        result[key][7:7] = [prior[key][-1] for prior in siblings]
        result[key] = "".join(result[key])
    return result


def branch(ledger, report, pinned):
    # Pin the supplemental table and the historical narrative to the reviewed snapshots.
    if hashlib.sha256(report).hexdigest() != "88d344dc93f678d42205b115ceff89f217bd85639d3ce909a15b3030fcf51c0a":
        raise ValueError("Review changed supplemental report")
    names = ["v0.4", "v0.8-clean", "v0.8-robust", "v0.8"]
    fresh = dict(zip(names, map(int, re.search(rb"(?m)^\| Fresh supplemental \| (.+) \|$", report)[1].split(b"|"))))
    previous = "0" * 64
    summary, detail, seen = [], [], set()
    for seq, line in enumerate(ledger.splitlines()):
        entry = json.loads(line)
        digest = entry.pop("hash")
        body = json.dumps(entry, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        if (entry["prev"] != previous or entry["seq"] != seq or entry["schema"] != "ratchet-entry/1"
                or hashlib.sha256(body).hexdigest() != digest or seq == 8 and digest != pinned):
            raise ValueError("Unexpected ledger history")
        previous = digest
        if seq == 0:
            genesis = entry
            continue
        if (entry["kind"] != "outcome" or entry["baseline"] != "v0.4" or entry["advances"] is not False
                or entry["audit_lock"] != genesis["audit_lock"] or entry["ratchet_lock"] != genesis["ratchet_lock"]
                or entry["opens"] != genesis["opens"] or entry["verdict"] not in ("reproduced", "rejected", "eligible")):
            raise ValueError("Review changed scope or baseline")
        name = entry["trial"]["id"]
        if name in seen or not re.fullmatch(r"v\d+\.\d+[-a-z0-9.]{0,22}", name):
            raise ValueError("Unsupported trial identifier")
        seen.add(name)
        failed = set(entry["failed"])
        gates = {g["gate"]: g["status"] for g in entry["gates"]}
        if (any(gates.get(k) != "pass" for k in ("identical_attempts", "baseline_reproduced", "boundaries"))
                or {k for k, v in gates.items() if v == "fail"} != failed - {"run"}
                or bool(failed) != (entry["verdict"] == "rejected")):
            raise ValueError("Incompatible gate evidence")
        card = entry["scorecard"]
        by_encode = []
        for key in ENCODES:
            data = card["encodes"][key]
            if data["baseline"] != genesis["baseline"]["counts"][key]:
                raise ValueError("Baseline drift")
            by_encode.append(checked(data["candidate"], 224))
        pooled = checked(card["pooled"]["candidate"], 672)
        if tuple(map(sum, zip(*by_encode))) != pooled or checked(card["pooled"]["baseline"], 672) != (672, 158, 145, 6):
            raise ValueError("Pooled counts disagree")
        neg, pos = (card["controls"][k] for k in ("negative", "positive"))
        false = count(neg["candidate_accepted"])
        exact = 300 - count(pos["candidate_failures"])
        if neg["candidate_total"] != 1000 or pos["candidate_total"] != 300 or false > 1000 or exact < 0:
            raise ValueError("Invalid controls")
        n, accepted, good, bad = pooled
        verdict = entry["verdict"]
        summary.append(f'<tr><th>{name}</th><td>{verdict}</td><td>{good} · {good/n:.1%}</td>'
                       f'<td>{accepted} · {accepted/n:.1%}</td><td>{bad}</td><td>{false}</td>'
                       f'<td>{fresh.get(name, "—")}</td><td>{exact}</td></tr>')
        cells = "".join(f"<td>{a} / {g} / {b}</td>" for _, a, g, b in by_encode)
        detail.append(f"<tr><th>{name}</th>{cells}</tr>")
    if len(summary) < 8:
        raise ValueError("Incomplete history")
    return dict(summary=summary, detail=detail, name=name, verdict=verdict,
                good=good, accepted=accepted, bad=bad, false=false, head=previous[:12])


def build(ledger, report, empd, verified_head):
    history = ledger.read_text() if ledger else default_ledger()
    if json.loads(history.splitlines()[-1])["hash"] != verified_head:
        raise ValueError("Ledger differs from the independently reviewed head")
    if ledger is None:
        audit_counts = json.loads(aggregate(AUDIT, "v15_audit/counts.json"))
        audit_report = aggregate(AUDIT, "v15_audit/AUDIT_REPORT.md").decode()
        report_digest = hashlib.sha256(aggregate(TRAINER, "v15_blood/evidence/v0.15.json")).hexdigest()
        if ("Verdict: REJECTED CONFIRMED. CLEANUP CLEARED." not in audit_report
                or not audit_counts["held_folder"]["unchanged"]
                or audit_counts["J"]["J3"]["sha256"] != REPORT_SHA256
                or not audit_counts["J"]["J3"]["identical"]
                or audit_counts["J"]["J4"]["head"] != SNAPSHOT
                or not audit_counts["J"]["J4"]["head_as_published"]
                or audit_counts["R"]["R1_R2"]["differences"] != 0
                or audit_counts["T"]["T1"]["windows"] != 61868
                or audit_counts["T"]["T1"]["differ_from_held"]
                or audit_counts["T"]["T1"]["differ_from_published"]
                or report_digest != REPORT_SHA256):
            raise ValueError("v0.15 audit verification mismatch")
    result = trials(history, report.read_bytes() if report else aggregate(SUPPLEMENT, "v08/README.md"))
    status = "rejected confirmed" if result["name"] == "v0.15" else result["verdict"]
    video = Path("pulse/video.py").read_text()
    regions = ast.literal_eval(re.search(r"^REGIONS = (.+)$", video, re.M)[1])
    if regions != [(.28, .13, .72, .30), (.15, .55, .41, .72), (.59, .55, .85, .72)]:
        raise ValueError("Review face geometry")
    boxes = "".join(f'<rect x="{x*100:g}" y="{y*100:g}" width="{(u-x)*100:g}" height="{(v-y)*100:g}"/>'
                    for x, y, u, v in regions)
    html = Template((HERE / "template.html").read_text()).substitute(
        boxes=boxes, status=status, report_sha256=REPORT_SHA256, external=external(empd), **result)
    (HERE / "pulse.html").write_text(html)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--empd", type=Path, help="Override the pinned EMPD aggregate files")
    parser.add_argument("--verified-head", default=SNAPSHOT, help="Independently verified ledger head hash")
    args = parser.parse_args()
    build(args.ledger, args.report, args.empd, args.verified_head)
