"""Synthetic CSV preview and sharing lifecycle stress. Run on macOS from watch_reference.

Builds the actual Swift CSV/HealthKit source files in a temporary directory against a
synthetic HealthKit module, exercises CoreTransferable DataRepresentation export in an
isolated TMPDIR (no real share sheet, no HealthKit daemon, no device use), and verifies
stop, background, permission loss, date-range changes, delayed post-cancellation results,
cross-session isolation, zero temporary files, randomized schedules, and seeded mutations.
"""

import argparse
import concurrent.futures
import datetime
import json
import os
import pathlib
import platform
import random
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
BASE_EPOCH = 1767323040.0  # 2026-01-02T03:04:00Z


def swap(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected one match for: {old!r} (found {text.count(old)})")
    return text.replace(old, new)


def sdk_flags():
    sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
    support = sdk + "/System/iOSSupport"
    return [
        "-target", f"{platform.machine()}-apple-ios17.0-macabi",
        "-sdk", sdk,
        "-Fsystem", support + "/System/Library/Frameworks",
        "-I", support + "/usr/lib/swift",
        "-L", support + "/usr/lib/swift",
    ]


def build_fake_hk(work):
    mod = work / "hkmod"
    mod.mkdir(exist_ok=True)
    subprocess.run([
        "swiftc", "-swift-version", "5", "-suppress-warnings",
        "-module-name", "HealthKit", "-emit-module", "-emit-library",
        "-parse-as-library", str(HERE / "CSV/HealthKit.swift"),
        "-o", str(mod / "libHealthKit.dylib"),
        "-emit-module-path", str(mod / "HealthKit.swiftmodule"),
        *sdk_flags(),
    ], check=True)
    return mod


def is_legacy_source(source):
    return "class PreviewSession" not in (source / "HealthReader.swift").read_text()


def verify_view_wiring(source):
    """Verify WatchReference.swift wires all PreviewSession lifecycle hooks (or matches 1b9a41d)."""
    view = (source / "WatchReference.swift").read_text()
    if is_legacy_source(source):
        # Confirm our LEGACY_BASELINE adapter matches 1b9a41d's WatchReference.swift verbatim.
        required = [
            "private struct CSVFile: Transferable",
            "DataRepresentation(exportedContentType: .commaSeparatedText) { file in\n            file.data\n        }",
            "if phase == .background {\n                    link = \"\"\n                    if relay.active { relay.stop(\"Stopped in background.\") }\n                }",
            "Button(\"Clear preview\") { self.preview = nil }",
            "private func fetch(_ interval: DateInterval) {\n        loading = true\n        failed = false\n        preview = nil\n        Task {\n            defer { loading = false }\n            do {\n                preview = try await HealthReader.load(interval)\n            } catch {\n                failed = true\n            }\n        }\n    }",
        ]
        missing = [s for s in required if s not in view]
        return not missing, missing
    required = [
        "@StateObject private var previews = PreviewSession()",
        "previews.selectMinutes(",
        "previews.read()",
        "previews.stop()",
        "previews.retry()",
        "previews.clear()",
        "previews.handleBackground()",
        "previews.setRelayActive(",
        "if let file = previews.shareFile",
        "ShareLink(item: file,",
    ]
    missing = [s for s in required if s not in view]
    return not missing, missing


def build_csv(source, work, mod, name="csv", reader_patch=None):
    folder = work / name
    folder.mkdir(exist_ok=True)
    reader_path = source / "HealthReader.swift"
    if reader_patch is not None:
        patched = reader_patch(reader_path.read_text())
        reader_path = folder / "HealthReader.swift"
        reader_path.write_text(patched)
    flags = ["-DLEGACY_BASELINE"] if is_legacy_source(source) else []
    sources = [
        source / "Reference.swift",
        source / "WorkoutWire.swift",
        reader_path,
        HERE / "CSV/main.swift",
    ]
    output = folder / "csv_harness"
    subprocess.run([
        "swiftc", "-swift-version", "5", "-suppress-warnings",
        *flags,
        *map(str, sources),
        "-I", str(mod), "-L", str(mod), "-lHealthKit",
        "-Xlinker", "-rpath", "-Xlinker", str(mod),
        *sdk_flags(),
        "-o", str(output),
    ], check=True)
    return output


def sample(offset=0.0, bpm=72, bundle="com.apple.health.synthetic", product="Watch7,1",
           manual=False, epoch=None, device_nil=False, device_manufacturer=None,
           device_model=None, device_hardware=None, sensor_location=None):
    item = {"bpm": str(bpm), "bundle": bundle, "manual": manual}
    if epoch is not None:
        item["epoch"] = epoch
    else:
        item["offset"] = offset
    if product is None:
        item["product_nil"] = True
    else:
        item["product"] = product
    if device_nil:
        item["device_nil"] = True
    if device_manufacturer is not None:
        item["device_manufacturer"] = device_manufacturer
    if device_model is not None:
        item["device_model"] = device_model
    if device_hardware is not None:
        item["device_hardware"] = device_hardware
    if sensor_location is not None:
        item["sensor_location"] = sensor_location
    return item


def fmt_utc(epoch):
    dt = datetime.datetime.fromtimestamp(epoch, tz=datetime.timezone.utc)
    ms = int(round(dt.microsecond / 1000.0))
    if ms == 1000:
        dt += datetime.timedelta(seconds=1)
        ms = 0
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + f".{ms:03d}Z"


def fmt_bpm(bpm):
    s = str(float(bpm))
    if s.endswith(".0"):
        s = s[:-2]
    return s


def expected_csv(rows):
    if not rows:
        return None
    return "\n".join(["timestamp_utc,bpm", *rows]) + "\n"


class Case:
    def __init__(self, binary):
        self.tmpdir = tempfile.TemporaryDirectory(prefix="csv-stress-tmp-")
        env = os.environ.copy()
        env["TMPDIR"] = self.tmpdir.name
        env["CSV_AUDIT_TMPDIR"] = self.tmpdir.name
        self.process = subprocess.Popen(
            [str(binary)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            env=env,
        )
        self.failures = []

    def cmd(self, op, **kwargs):
        self.process.stdin.write(json.dumps({"op": op, **kwargs}) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError(f"CSV harness exited unexpectedly on {op}")
        res = json.loads(line)
        self.check(f"zero temporary files after {op}", res.get("temp_files") == [])
        return res

    def check(self, claim, passed):
        if not passed:
            self.failures.append(claim)

    def close(self):
        self.process.kill()
        self.process.communicate()
        leftover = sorted(os.listdir(self.tmpdir.name))
        self.tmpdir.cleanup()
        if leftover:
            self.failures.append(f"temporary files left in TMPDIR on close: {leftover}")


# --- Direct HealthReader.load(_:) scenarios ---

def direct_load_undisturbed_filtering(case):
    """HealthReader.load applies strictStartDate and filters non-Watch/manual/invalid/out-of-range."""
    start = BASE_EPOCH
    end = start + 60.0
    case.cmd("config", hold_auth=False, hold_query=False, available=True, base_epoch=start, default_samples=[
        sample(offset=-1.0, bpm=70),                       # before start
        sample(offset=60.0, bpm=70),                       # at end (excluded)
        sample(offset=61.0, bpm=70),                       # after end
        sample(offset=1.0, bpm=70, product=None),          # nil product
        sample(offset=2.0, bpm=70, product="iPhone15,2"),  # iPhone
        sample(offset=3.0, bpm=70, product="Watch App"),   # display name
        sample(offset=4.0, bpm=70, bundle="org.example"),  # non-Apple bundle
        sample(offset=5.0, bpm=70, manual=True),           # manual
        sample(offset=6.0, bpm="nan"),                     # NaN
        sample(offset=7.0, bpm="inf"),                     # Inf
        sample(offset=8.0, bpm=0),                         # <= 0
        sample(offset=9.0, bpm=301),                       # > 300
        sample(offset=49.750, bpm=73),                     # valid #3 (unsorted)
        sample(offset=5.125, bpm=72.5),                    # valid #1
        sample(offset=12.500, bpm=74),                     # valid #2
        sample(offset=12.500, bpm=74),                     # repeated timestamp preserved
    ])
    st = case.cmd("direct_start", start_epoch=start, end_epoch=end, wait_ms=40)
    res = st.get("result") or {}
    q = st["health"]["queries"][-1]
    case.check("direct load uses strictStartDate predicate matching interval",
               q["strict"] and abs(q["start"] - start) < 0.001 and abs(q["end"] - end) < 0.001)
    expected_rows = [
        "2026-01-02T03:04:05.125Z,72.5",
        "2026-01-02T03:04:12.500Z,74",
        "2026-01-02T03:04:12.500Z,74",
        "2026-01-02T03:04:49.750Z,73",
    ]
    case.check("direct load returns exact filtered CSV and counts",
               res.get("outcome") == "ok"
               and res.get("rows") == expected_rows
               and res.get("csv") == expected_csv(expected_rows)
               and res.get("unknown") == 2
               and res.get("excluded") == 7
               and abs(res.get("longest_gap", -1) - 37.25) < 0.001)


def direct_load_pre_cancelled(case):
    """HealthReader.load on an already-cancelled Task must not call auth or query."""
    case.cmd("config", hold_auth=False, hold_query=False, available=True)
    st = case.cmd("direct_start", start_epoch=BASE_EPOCH, end_epoch=BASE_EPOCH + 60,
                  cancel_immediately=True, wait_ms=40)
    res = st.get("result") or {}
    case.check("pre-cancelled direct load throws CancellationError", res.get("outcome") == "cancelled")
    case.check("pre-cancelled direct load makes zero auth calls", st["health"]["auth_calls"] == 0)
    case.check("pre-cancelled direct load makes zero query calls", st["health"]["query_calls"] == 0)


def direct_load_cancel_during_auth(case):
    """Cancelling while requestAuthorization is pending must prevent HKSampleQueryDescriptor from running."""
    case.cmd("config", hold_auth=True, hold_query=False, available=True)
    st = case.cmd("direct_start", start_epoch=BASE_EPOCH, end_epoch=BASE_EPOCH + 60, wait_ms=30)
    tid = st["task_id"]
    auth_id = st["health"]["pending_auths"][-1]
    case.cmd("direct_cancel", task_id=tid, wait_ms=20)
    st = case.cmd("resolve_auth", id=auth_id, ok=True, wait_ms=40)
    st = case.cmd("direct_status", task_id=tid, wait_ms=20)
    res = st.get("result") or {}
    case.check("cancel during auth throws CancellationError", res.get("outcome") == "cancelled")
    case.check("cancel during auth runs zero sample queries", st["health"]["query_calls"] == 0)


def direct_load_delayed_query_after_cancel(case):
    """Non-cooperative HKSampleQueryDescriptor returning samples after cancel must still throw CancellationError."""
    case.cmd("config", hold_auth=False, hold_query=True, cooperative=False, available=True)
    start = BASE_EPOCH
    st = case.cmd("direct_start", start_epoch=start, end_epoch=start + 60, wait_ms=30)
    tid = st["task_id"]
    qid = st["health"]["pending_queries"][-1]
    case.cmd("direct_cancel", task_id=tid, wait_ms=20)
    case.cmd("resolve_query", id=qid, base_epoch=start, samples=[sample(offset=10.0, bpm=75)], wait_ms=40)
    st = case.cmd("direct_status", task_id=tid, wait_ms=20)
    res = st.get("result") or {}
    case.check("delayed query after cancel throws CancellationError instead of returning Preview",
               res.get("outcome") == "cancelled")


# --- Full CSV preview & sharing lifecycle scenarios ---

def undisturbed_preview_and_export(case):
    """Normal read produces exact CSV preview and CoreTransferable DataRepresentation export."""
    now = BASE_EPOCH + 300.0
    case.cmd("config", hold_auth=False, hold_query=False, available=True, base_epoch=BASE_EPOCH, default_samples=[
        sample(offset=5.125, bpm=72.5),
        sample(offset=12.500, bpm=74),
        sample(offset=49.750, bpm=73),
    ])
    st = case.cmd("read", now_epoch=now, wait_ms=40)
    case.check("undisturbed read finishes cleanly with preview and shareFile",
               not st["loading"] and not st["failed"] and st["has_preview"] and st["has_share"])
    expected_rows = [
        "2026-01-02T03:04:05.125Z,72.5",
        "2026-01-02T03:04:12.500Z,74",
        "2026-01-02T03:04:49.750Z,73",
    ]
    exp_csv = expected_csv(expected_rows)
    case.check("preview interval is 5 minutes ending at tap time",
               abs(st["preview"]["start"] - BASE_EPOCH) < 0.001
               and abs(st["preview"]["end"] - now) < 0.001
               and st["preview"]["rows"] == expected_rows)
    cap = case.cmd("capture_share")
    h1 = cap["handle"]
    case.check("share handle captured", h1 is not None)
    exp = case.cmd("export_handle", handle=h1)["export"]
    case.check("Transferable DataRepresentation exports exact UTF-8 CSV bytes",
               exp["ok"] and exp["text"] == exp_csv)


def stop_before_and_during_auth(case):
    """Stopping before auth starts or while auth is pending halts read and ignores late replies."""
    # 1. Stop synchronously before Task begins
    case.cmd("config", hold_auth=False, hold_query=False, available=True)
    st = case.cmd("read_and_stop", now_epoch=BASE_EPOCH + 300, wait_ms=40)
    case.check("stop before Task start prevents requestAuthorization",
               not st["loading"] and not st["has_preview"] and not st["failed"]
               and st["health"]["auth_calls"] == 0 and st["health"]["query_calls"] == 0)

    # 2. Stop while auth is pending, then resolve auth OK
    case.cmd("config", hold_auth=True, hold_query=False, available=True, base_epoch=BASE_EPOCH,
             default_samples=[sample(offset=10.0, bpm=71)])
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    case.check("loading while auth pending", st["loading"] and len(st["health"]["pending_auths"]) == 1)
    auth1 = st["health"]["pending_auths"][-1]
    st = case.cmd("stop", wait_ms=25)
    case.check("stop immediately clears loading", not st["loading"] and not st["has_preview"] and not st["failed"])
    st = case.cmd("resolve_auth", id=auth1, ok=True, wait_ms=40)
    case.check("late auth grant after stop starts zero queries and leaves no preview",
               not st["loading"] and not st["has_preview"] and not st["has_share"]
               and not st["failed"] and st["health"]["query_calls"] == 0)

    # 3. Stop while auth is pending, then resolve auth Error
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    auth2 = st["health"]["pending_auths"][-1]
    case.cmd("stop", wait_ms=20)
    st = case.cmd("resolve_auth", id=auth2, ok=False, wait_ms=40)
    case.check("late auth failure after stop does not set failed banner",
               not st["loading"] and not st["failed"] and not st["has_preview"])


def stop_during_query_cooperative_and_delayed(case):
    """Stop during query handles both cooperative cancel and delayed non-cooperative results/errors."""
    # 1. Cooperative cancel
    case.cmd("config", hold_auth=False, hold_query=True, cooperative=True, available=True)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    qid1 = st["health"]["pending_queries"][-1]
    st = case.cmd("stop", wait_ms=30)
    q1 = [q for q in st["health"]["queries"] if q["id"] == qid1][0]
    case.check("cooperative stop cancels pending query without error banner",
               not st["loading"] and not st["failed"] and not st["has_preview"] and q1["cancelled"])

    # 2. Delayed non-cooperative samples arriving after stop
    case.cmd("config", hold_auth=False, hold_query=True, cooperative=False, available=True)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    qid2 = st["health"]["pending_queries"][-1]
    st = case.cmd("stop", wait_ms=20)
    case.check("non-cooperative stop clears loading immediately", not st["loading"] and not st["has_preview"])
    st = case.cmd("resolve_query", id=qid2, base_epoch=BASE_EPOCH, samples=[sample(offset=15.0, bpm=77)], wait_ms=40)
    case.check("delayed samples after stop cannot populate preview or shareFile",
               not st["loading"] and not st["has_preview"] and not st["has_share"] and not st["failed"])

    # 3. Delayed non-cooperative error arriving after stop
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    qid3 = st["health"]["pending_queries"][-1]
    case.cmd("stop", wait_ms=20)
    st = case.cmd("fail_query", id=qid3, error_code="errorDatabaseInaccessible", wait_ms=40)
    case.check("delayed query error after stop cannot set failed banner",
               not st["loading"] and not st["failed"] and not st["has_preview"])


def background_isolation(case):
    """Backgrounding clears active preview, revokes CSVFile, cancels in-flight loads, and blocks cross-session leaks."""
    # 1. Active preview + captured CSVFile -> background -> revoked
    case.cmd("config", hold_auth=False, hold_query=False, available=True, base_epoch=BASE_EPOCH,
             default_samples=[sample(offset=20.0, bpm=66)])
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=40)
    h1 = case.cmd("capture_share")["handle"]
    case.check("session 1 handle exports before background",
               case.cmd("export_handle", handle=h1)["export"]["ok"])

    st = case.cmd("background", wait_ms=30)
    case.check("background clears active preview and shareFile",
               not st["has_preview"] and not st["has_share"] and not st["loading"] and not st["failed"])
    exp1_after_bg = case.cmd("export_handle", handle=h1)["export"]
    case.check("session 1 CSVFile refuses export after background", not exp1_after_bg["ok"])

    # 2. Foreground Session 2 loads different data; Session 1 handle must STILL refuse export
    case.cmd("config", base_epoch=BASE_EPOCH + 600, default_samples=[sample(offset=30.0, bpm=88)])
    st = case.cmd("read", now_epoch=BASE_EPOCH + 900, wait_ms=40)
    h2 = case.cmd("capture_share")["handle"]
    exp1_in_s2 = case.cmd("export_handle", handle=h1)["export"]
    exp2 = case.cmd("export_handle", handle=h2)["export"]
    case.check("session 1 CSVFile cannot leak session 1 or session 2 data after foreground return",
               not exp1_in_s2["ok"])
    case.check("session 2 CSVFile exports only session 2 data",
               exp2["ok"] and ",88\n" in exp2["text"] and ",66\n" not in exp2["text"])

    # 3. Background during pending auth -> delayed auth resolves -> zero queries
    case.cmd("config", hold_auth=True, hold_query=False, available=True)
    before_q = case.cmd("state")["health"]["query_calls"]
    st = case.cmd("read", now_epoch=BASE_EPOCH + 900, wait_ms=30)
    auth_id = st["health"]["pending_auths"][-1]
    st = case.cmd("background", wait_ms=20)
    st = case.cmd("resolve_auth", id=auth_id, ok=True, wait_ms=40)
    case.check("background during auth prevents delayed query and preview",
               not st["loading"] and not st["has_preview"] and not st["has_share"]
               and st["health"]["query_calls"] == before_q)

    # 4. Background during pending non-cooperative query -> delayed samples arrive after resume
    case.cmd("config", hold_auth=False, hold_query=True, cooperative=False, available=True)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 900, wait_ms=30)
    qid = st["health"]["pending_queries"][-1]
    case.cmd("background", wait_ms=20)
    st = case.cmd("resolve_query", id=qid, base_epoch=BASE_EPOCH + 600,
                  samples=[sample(offset=40.0, bpm=91)], wait_ms=40)
    case.check("delayed query samples after background cannot enter next foreground session",
               not st["loading"] and not st["has_preview"] and not st["has_share"] and not st["failed"])

    # 5. Synchronous read + background before Task executes
    before_auth = st["health"]["auth_calls"]
    case.cmd("config", hold_auth=False, hold_query=False, available=True)
    st = case.cmd("read_and_background", now_epoch=BASE_EPOCH + 900, wait_ms=40)
    case.check("immediate background before Task start makes zero auth calls",
               st["health"]["auth_calls"] == before_auth and not st["has_preview"])


def permission_loss_scenarios(case):
    """Silent denial, auth error, query/locked-DB error, unavailable HealthKit, and delayed races."""
    # 1. Silent HealthKit read revocation (empty result after prior populated session)
    case.cmd("config", hold_auth=False, hold_query=False, available=True, base_epoch=BASE_EPOCH,
             default_samples=[sample(offset=10.0, bpm=70)])
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=40)
    h1 = case.cmd("capture_share")["handle"]
    case.check("session 1 valid before permission loss",
               st["has_share"] and case.cmd("export_handle", handle=h1)["export"]["ok"])

    case.cmd("config", default_samples=[])
    st = case.cmd("retry", wait_ms=40)
    case.check("silent permission loss yields empty preview and no shareFile",
               st["has_preview"] and st["preview"]["rows"] == [] and st["preview"]["csv"] is None
               and not st["has_share"] and not st["failed"])
    case.check("session 1 CSVFile revoked after silent permission loss",
               not case.cmd("export_handle", handle=h1)["export"]["ok"])

    # 2. Explicit auth failure revokes prior shareFile and runs zero queries
    case.cmd("config", hold_auth=False, hold_query=False, available=True, base_epoch=BASE_EPOCH,
             default_samples=[sample(offset=12.0, bpm=72)])
    case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=40)
    h2 = case.cmd("capture_share")["handle"]
    case.cmd("config", hold_auth=True, hold_query=False)
    before_q = case.cmd("state")["health"]["query_calls"]
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    auth_id = st["health"]["pending_auths"][-1]
    st = case.cmd("resolve_auth", id=auth_id, ok=False, error_code="errorAuthorizationDenied", wait_ms=40)
    case.check("auth failure sets failed, clears preview/shareFile, runs zero queries",
               st["failed"] and not st["loading"] and not st["has_preview"] and not st["has_share"]
               and st["health"]["query_calls"] == before_q)
    case.check("prior CSVFile revoked on auth failure",
               not case.cmd("export_handle", handle=h2)["export"]["ok"])

    # 3. Query / locked-database error revokes prior shareFile
    case.cmd("config", hold_auth=False, hold_query=False, available=True, base_epoch=BASE_EPOCH,
             default_samples=[sample(offset=14.0, bpm=74)])
    case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=40)
    h3 = case.cmd("capture_share")["handle"]
    case.cmd("config", hold_auth=False, hold_query=True, cooperative=False)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    qid = st["health"]["pending_queries"][-1]
    st = case.cmd("fail_query", id=qid, error_code="errorDatabaseInaccessible", wait_ms=40)
    case.check("locked-DB query failure sets failed and drops preview/shareFile",
               st["failed"] and not st["loading"] and not st["has_preview"] and not st["has_share"])
    case.check("prior CSVFile revoked on query failure",
               not case.cmd("export_handle", handle=h3)["export"]["ok"])

    # 4. Health data unavailable makes zero auth/query calls and revokes prior shareFile
    case.cmd("config", hold_auth=False, hold_query=False, available=True, base_epoch=BASE_EPOCH,
             default_samples=[sample(offset=16.0, bpm=76)])
    case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=40)
    h4 = case.cmd("capture_share")["handle"]
    before_a = case.cmd("state")["health"]["auth_calls"]
    before_q = case.cmd("state")["health"]["query_calls"]
    case.cmd("config", available=False)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    case.check("unavailable HealthKit fails without auth or query and revokes prior shareFile",
               st["failed"] and not st["loading"] and not st["has_preview"] and not st["has_share"]
               and st["health"]["auth_calls"] == before_a and st["health"]["query_calls"] == before_q
               and not case.cmd("export_handle", handle=h4)["export"]["ok"])

    # 4b. Direct HealthReader.load when Health data is unavailable throws without auth or query
    before_a = st["health"]["auth_calls"]
    before_q = st["health"]["query_calls"]
    st = case.cmd("direct_start", start_epoch=BASE_EPOCH, end_epoch=BASE_EPOCH + 60, wait_ms=40)
    res = st.get("result") or {}
    case.check("direct load fails cleanly when Health data unavailable with zero auth/query calls",
               res.get("outcome") == "error"
               and st["health"]["auth_calls"] == before_a
               and st["health"]["query_calls"] == before_q)

    # 5. Pre-revocation slow read cannot land after revocation
    case.cmd("config", available=True, hold_auth=False, hold_query=True, cooperative=False)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    old_qid = st["health"]["pending_queries"][-1]
    # Permission revoked: new read returns empty
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    new_qid = st["health"]["pending_queries"][-1]
    case.cmd("resolve_query", id=new_qid, base_epoch=BASE_EPOCH, samples=[], wait_ms=30)
    # Now pre-revocation slow query finally delivers old valid samples
    st = case.cmd("resolve_query", id=old_qid, base_epoch=BASE_EPOCH,
                  samples=[sample(offset=18.0, bpm=79)], wait_ms=40)
    case.check("pre-revocation delayed samples cannot overwrite post-revocation empty preview",
               st["has_preview"] and st["preview"]["rows"] == [] and not st["has_share"])

    # 6. Stale delayed error cannot clobber a newer restored session
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    stale_err_qid = st["health"]["pending_queries"][-1]
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    good_qid = st["health"]["pending_queries"][-1]
    st = case.cmd("resolve_query", id=good_qid, base_epoch=BASE_EPOCH,
                  samples=[sample(offset=22.0, bpm=81)], wait_ms=30)
    h5 = case.cmd("capture_share")["handle"]
    st = case.cmd("fail_query", id=stale_err_qid, error_code="errorDatabaseInaccessible", wait_ms=40)
    case.check("stale delayed error cannot set failed or clear restored session preview",
               not st["failed"] and st["has_preview"] and len(st["preview"]["rows"]) == 1
               and case.cmd("export_handle", handle=h5)["export"]["ok"])


def changed_date_range_and_overlaps(case):
    """Changing minutes or overlapping intervals cancels stale loads and preserves latest loading/preview."""
    # 1. Changing minutes clears active preview and revokes shareFile
    case.cmd("config", hold_auth=False, hold_query=False, available=True, base_epoch=BASE_EPOCH,
             default_samples=[sample(offset=10.0, bpm=65)])
    case.cmd("select_minutes", minutes=5)
    case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=40)
    h1 = case.cmd("capture_share")["handle"]
    st = case.cmd("select_minutes", minutes=15)
    case.check("changing minutes clears preview, shareFile and failed",
               st["minutes"] == 15 and not st["has_preview"] and not st["has_share"] and not st["failed"])
    case.check("changing minutes revokes previous CSVFile",
               not case.cmd("export_handle", handle=h1)["export"]["ok"])

    # 2. Synchronous read + immediate range change before Task runs
    before_a = st["health"]["auth_calls"]
    st = case.cmd("read_and_change_minutes", now_epoch=BASE_EPOCH + 900, minutes=1, wait_ms=40)
    case.check("range change before Task start prevents auth call",
               st["minutes"] == 1 and st["health"]["auth_calls"] == before_a and not st["loading"])

    # 3. Changing minutes while query is pending discards delayed samples from old range
    case.cmd("config", hold_auth=False, hold_query=True, cooperative=False, available=True)
    case.cmd("select_minutes", minutes=15)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 900, wait_ms=30)
    old_15m_qid = st["health"]["pending_queries"][-1]
    st = case.cmd("select_minutes", minutes=1)
    case.check("range change during in-flight query clears loading", not st["loading"] and not st["has_preview"])
    st = case.cmd("resolve_query", id=old_15m_qid, base_epoch=BASE_EPOCH,
                  samples=[sample(offset=20.0, bpm=61)], wait_ms=40)
    case.check("delayed 15-min samples cannot appear after switching to 1-min",
               not st["has_preview"] and not st["has_share"] and not st["failed"])

    # 4. Overlapping range switch: 1-min finishes first, then delayed 15-min arrives
    case.cmd("select_minutes", minutes=15)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 900, wait_ms=30)
    q15 = st["health"]["pending_queries"][-1]
    case.cmd("select_minutes", minutes=1)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 900, wait_ms=30)
    q1 = st["health"]["pending_queries"][-1]
    st = case.cmd("resolve_query", id=q1, base_epoch=BASE_EPOCH + 840,
                  samples=[sample(offset=10.0, bpm=84)], wait_ms=30)
    h_1m = case.cmd("capture_share")["handle"]
    st = case.cmd("resolve_query", id=q15, base_epoch=BASE_EPOCH,
                  samples=[sample(offset=10.0, bpm=55)], wait_ms=40)
    case.check("delayed 15-min result cannot overwrite completed 1-min preview",
               st["has_preview"] and abs(st["preview"]["duration"] - 60.0) < 0.001
               and len(st["preview"]["rows"]) == 1 and st["preview"]["rows"][0].endswith(",84"))
    exp = case.cmd("export_handle", handle=h_1m)["export"]
    case.check("1-min CSVFile still exports 1-min CSV only", exp["ok"] and ",84\n" in exp["text"])

    # 5. Overlapping range switch: stale 15-min finishes FIRST while 1-min is STILL pending!
    #    Catches unconditional `defer { loading = false }` bug!
    case.cmd("select_minutes", minutes=15)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 900, wait_ms=30)
    q15b = st["health"]["pending_queries"][-1]
    case.cmd("select_minutes", minutes=1)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 900, wait_ms=30)
    q1b = st["health"]["pending_queries"][-1]
    st = case.cmd("resolve_query", id=q15b, base_epoch=BASE_EPOCH,
                  samples=[sample(offset=15.0, bpm=57)], wait_ms=40)
    case.check("stale 15-min completion does NOT clear loading or install preview while 1-min is pending",
               st["loading"] and not st["has_preview"] and not st["has_share"])
    st = case.cmd("resolve_query", id=q1b, base_epoch=BASE_EPOCH + 840,
                  samples=[sample(offset=20.0, bpm=86)], wait_ms=40)
    case.check("1-min completion then succeeds cleanly",
               not st["loading"] and st["has_preview"] and st["preview"]["rows"][0].endswith(",86"))

    # 6. Stale 15-min FAILS while 1-min is still pending -> loading stays true, failed stays false
    case.cmd("select_minutes", minutes=15)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 900, wait_ms=30)
    q15c = st["health"]["pending_queries"][-1]
    case.cmd("select_minutes", minutes=1)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 900, wait_ms=30)
    q1c = st["health"]["pending_queries"][-1]
    st = case.cmd("fail_query", id=q15c, error_code="errorDatabaseInaccessible", wait_ms=40)
    case.check("stale failure while newer read pending leaves loading=true and failed=false",
               st["loading"] and not st["failed"] and not st["has_preview"])
    st = case.cmd("resolve_query", id=q1c, base_epoch=BASE_EPOCH + 840,
                  samples=[sample(offset=25.0, bpm=87)], wait_ms=40)
    case.check("newer read finishes after stale failure",
               not st["loading"] and not st["failed"] and st["preview"]["rows"][0].endswith(",87"))


def retry_and_clear_semantics(case):
    """Retry preserves exact interval, revokes prior handle, and never resurrects cleared sessions."""
    case.cmd("config", hold_auth=False, hold_query=False, available=True, base_epoch=BASE_EPOCH,
             default_samples=[sample(offset=10.0, bpm=70)])
    case.cmd("select_minutes", minutes=5)
    st1 = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=40)
    h1 = case.cmd("capture_share")["handle"]
    interval1 = (st1["preview"]["start"], st1["preview"]["end"])

    # Late Watch sample syncs for the exact same interval; retry must keep [start, end)
    case.cmd("config", base_epoch=BASE_EPOCH, default_samples=[
        sample(offset=10.0, bpm=70),
        sample(offset=250.0, bpm=75),
    ])
    st2 = case.cmd("retry", wait_ms=40)
    q_retry = st2["health"]["queries"][-1]
    case.check("retry queries exact same interval bounds with strictStartDate",
               q_retry["strict"]
               and abs(q_retry["start"] - interval1[0]) < 0.001
               and abs(q_retry["end"] - interval1[1]) < 0.001
               and len(st2["preview"]["rows"]) == 2)
    h2 = case.cmd("capture_share")["handle"]
    case.check("retry revokes previous CSVFile", not case.cmd("export_handle", handle=h1)["export"]["ok"])
    case.check("new retry CSVFile exports both samples",
               case.cmd("export_handle", handle=h2)["export"]["ok"]
               and ",75\n" in case.cmd("export_handle", handle=h2)["export"]["text"])

    # Clear preview revokes handle and prevents retry from resurrecting interval
    before_a = st2["health"]["auth_calls"]
    st3 = case.cmd("clear")
    case.check("clear removes preview, shareFile and failed",
               not st3["has_preview"] and not st3["has_share"] and not st3["failed"])
    case.check("clear revokes CSVFile", not case.cmd("export_handle", handle=h2)["export"]["ok"])
    st4 = case.cmd("retry", wait_ms=30)
    case.check("retry after clear is a no-op",
               st4["health"]["auth_calls"] == before_a and not st4["has_preview"])


def relay_isolation_and_identical_sessions(case):
    """Live relay activation clears preview/read and revokes CSVFile; identical sessions never share tokens."""
    # 1. Active preview -> relay starts -> cleared and revoked
    case.cmd("config", hold_auth=False, hold_query=False, available=True, base_epoch=BASE_EPOCH,
             default_samples=[sample(offset=10.0, bpm=73)])
    case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=40)
    h1 = case.cmd("capture_share")["handle"]
    st = case.cmd("relay_active", active=True)
    case.check("starting live relay clears active preview and revokes CSVFile",
               not st["has_preview"] and not st["has_share"]
               and not case.cmd("export_handle", handle=h1)["export"]["ok"])

    # 2. Read while relay is active is refused
    before_a = st["health"]["auth_calls"]
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    case.check("read while relay active makes zero auth calls",
               st["health"]["auth_calls"] == before_a and not st["loading"] and not st["has_preview"])

    # 3. Stopping relay does not resurrect old preview or handle
    st = case.cmd("relay_active", active=False)
    case.check("stopping relay does not resurrect old preview or CSVFile",
               not st["has_preview"] and not st["has_share"]
               and not case.cmd("export_handle", handle=h1)["export"]["ok"])

    # 4. In-flight preview read -> relay starts -> delayed result dropped
    case.cmd("config", hold_auth=False, hold_query=True, cooperative=False, available=True)
    st = case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=30)
    qid = st["health"]["pending_queries"][-1]
    st = case.cmd("relay_active", active=True)
    st = case.cmd("resolve_query", id=qid, base_epoch=BASE_EPOCH,
                  samples=[sample(offset=10.0, bpm=73)], wait_ms=40)
    case.check("relay activation cancels in-flight read and drops delayed result",
               not st["loading"] and not st["has_preview"] and not st["has_share"])
    case.cmd("relay_active", active=False)

    # 5. Identical interval and samples across two sessions still isolate CSVFile tokens
    case.cmd("config", hold_auth=False, hold_query=False, available=True, base_epoch=BASE_EPOCH,
             default_samples=[sample(offset=10.0, bpm=73)])
    case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=40)
    ha = case.cmd("capture_share")["handle"]
    case.cmd("read", now_epoch=BASE_EPOCH + 300, wait_ms=40)
    hb = case.cmd("capture_share")["handle"]
    case.check("session A CSVFile fails even when session B has identical interval and BPM",
               not case.cmd("export_handle", handle=ha)["export"]["ok"]
               and case.cmd("export_handle", handle=hb)["export"]["ok"])


def dealloc_revokes_share_file(case):
    """Releasing PreviewSession immediately invalidates any captured CSVFile (no retained CSV Data)."""
    st = case.cmd("dealloc_export_check", start_epoch=BASE_EPOCH, end_epoch=BASE_EPOCH + 60,
                  samples=[sample(offset=10.0, bpm=71)])
    before = st.get("before_dealloc") or {}
    after = st.get("after_dealloc") or {}
    case.check("CSVFile exports while PreviewSession is alive", before.get("ok") is True)
    case.check("CSVFile refuses export once PreviewSession is deallocated", after.get("ok") is False)


def randomized_multisession_stress(case, seed=20261229, steps=120):
    """Randomized multi-session lifecycle fuzz checked against an independent state oracle."""
    rng = random.Random(seed)
    case.cmd("config", hold_auth=True, hold_query=True, cooperative=False, available=True)

    # Independent oracle state
    o_minutes = 5
    o_relay = False
    o_available = True
    o_loading = False
    o_failed = False
    o_preview_rows = None   # None or list[str]
    o_preview_interval = None
    o_active_req = 0        # monotonically increasing request id, 0 = none
    o_active_handle = None
    o_active_csv = None
    req_counter = 0

    # Map HealthKit auth_id / query_id -> (req_id, start, end, samples_for_req)
    auth_owner = {}
    query_owner = {}
    all_handles = []
    seen_auth_ids = set()
    seen_query_ids = set()

    def clear_oracle():
        nonlocal o_loading, o_failed, o_preview_rows, o_preview_interval, o_active_req, o_active_handle, o_active_csv
        o_loading = False
        o_failed = False
        o_preview_rows = None
        o_preview_interval = None
        o_active_req = 0
        o_active_handle = None
        o_active_csv = None

    def register_new_ids(st, req_id, interval):
        for aid in st["health"]["pending_auths"]:
            if aid not in seen_auth_ids:
                seen_auth_ids.add(aid)
                auth_owner[aid] = (req_id, interval)
        for qid in st["health"]["pending_queries"]:
            if qid not in seen_query_ids:
                seen_query_ids.add(qid)
                query_owner[qid] = (req_id, interval)

    def assert_matches_oracle(label, st):
        case.check(f"fuzz[{label}] minutes", st["minutes"] == o_minutes)
        case.check(f"fuzz[{label}] loading", st["loading"] == o_loading)
        case.check(f"fuzz[{label}] failed", st["failed"] == o_failed)
        case.check(f"fuzz[{label}] has_preview", st["has_preview"] == (o_preview_rows is not None))
        expected_share = o_preview_rows is not None and len(o_preview_rows) > 0
        case.check(f"fuzz[{label}] has_share", st["has_share"] == expected_share)
        if o_preview_rows is not None:
            case.check(f"fuzz[{label}] rows exact", st["preview"]["rows"] == o_preview_rows)
        case.check(f"fuzz[{label}] zero cancelled auth entries", st["health"]["auth_cancelled_entries"] == 0)
        case.check(f"fuzz[{label}] zero cancelled query entries", st["health"]["query_cancelled_entries"] == 0)

    current_epoch = BASE_EPOCH + 1000.0
    for step in range(steps):
        current_epoch += rng.choice([1.0, 5.0, 30.0])
        st_now = case.cmd("state")
        pending_auths = st_now["health"]["pending_auths"]
        pending_queries = st_now["health"]["pending_queries"]

        choices = ["read", "stop", "clear", "background", "select_minutes", "relay", "toggle_avail", "retry"]
        if pending_auths:
            choices += ["resolve_auth_ok", "resolve_auth_ok", "resolve_auth_fail"]
        if pending_queries:
            choices += ["resolve_query_valid", "resolve_query_valid", "resolve_query_empty", "fail_query"]
        if all_handles:
            choices += ["check_handles"]

        action = rng.choice(choices)
        label = f"{step}:{action}"

        if action == "read":
            clear_oracle()
            now_e = current_epoch
            start_e = now_e - 60.0 * o_minutes
            if not o_relay:
                if not o_available:
                    o_failed = True
                else:
                    req_counter += 1
                    o_active_req = req_counter
                    o_loading = True
            st = case.cmd("read", now_epoch=now_e, wait_ms=20)
            if o_active_req:
                register_new_ids(st, o_active_req, (start_e, now_e))
            assert_matches_oracle(label, st)

        elif action == "retry":
            prev_interval = o_preview_interval
            st = case.cmd("retry", wait_ms=20)
            if prev_interval is not None:
                clear_oracle()
                if not o_relay:
                    if not o_available:
                        o_failed = True
                    else:
                        req_counter += 1
                        o_active_req = req_counter
                        o_loading = True
                        register_new_ids(st, o_active_req, prev_interval)
            assert_matches_oracle(label, st)

        elif action == "stop":
            clear_oracle()
            st = case.cmd("stop", wait_ms=20)
            assert_matches_oracle(label, st)

        elif action == "clear":
            clear_oracle()
            st = case.cmd("clear", wait_ms=15)
            assert_matches_oracle(label, st)

        elif action == "background":
            clear_oracle()
            st = case.cmd("background", wait_ms=20)
            assert_matches_oracle(label, st)

        elif action == "select_minutes":
            new_m = rng.choice([1, 5, 10, 15])
            if new_m != o_minutes:
                o_minutes = new_m
                clear_oracle()
            st = case.cmd("select_minutes", minutes=new_m, wait_ms=15)
            assert_matches_oracle(label, st)

        elif action == "relay":
            o_relay = not o_relay
            if o_relay:
                clear_oracle()
            st = case.cmd("relay_active", active=o_relay, wait_ms=15)
            assert_matches_oracle(label, st)

        elif action == "toggle_avail":
            o_available = not o_available
            st = case.cmd("config", available=o_available)
            assert_matches_oracle(label, st)

        elif action in ("resolve_auth_ok", "resolve_auth_fail"):
            aid = rng.choice(pending_auths)
            req_id, interval = auth_owner.pop(aid)
            ok = (action == "resolve_auth_ok")
            st = case.cmd("resolve_auth", id=aid, ok=ok, wait_ms=25)
            if req_id == o_active_req:
                if ok:
                    register_new_ids(st, req_id, interval)
                else:
                    o_loading = False
                    o_active_req = 0
                    o_failed = True
            assert_matches_oracle(label, st)

        elif action in ("resolve_query_valid", "resolve_query_empty", "fail_query"):
            qid = rng.choice(pending_queries)
            req_id, interval = query_owner.pop(qid)
            if action == "fail_query":
                st = case.cmd("fail_query", id=qid, wait_ms=25)
                if req_id == o_active_req:
                    o_loading = False
                    o_active_req = 0
                    o_failed = True
                assert_matches_oracle(label, st)
            else:
                if action == "resolve_query_empty":
                    samples = []
                    exp_rows = []
                else:
                    bpm = rng.randint(55, 130)
                    t_sample = interval[0] + 5.0
                    samples = [
                        sample(epoch=t_sample, bpm=bpm),
                        sample(epoch=t_sample + 1.0, bpm=bpm, manual=True),  # excluded
                        sample(epoch=interval[1], bpm=bpm),                  # boundary excluded
                    ]
                    exp_rows = [f"{fmt_utc(t_sample)},{fmt_bpm(bpm)}"]
                st = case.cmd("resolve_query", id=qid, base_epoch=interval[0], samples=samples, wait_ms=25)
                if req_id == o_active_req:
                    o_loading = False
                    o_active_req = 0
                    o_failed = False
                    o_preview_rows = exp_rows
                    o_preview_interval = interval
                    o_active_csv = expected_csv(exp_rows)
                    if o_active_csv is not None:
                        cap = case.cmd("capture_share")
                        o_active_handle = cap["handle"]
                        all_handles.append(o_active_handle)
                    else:
                        o_active_handle = None
                assert_matches_oracle(label, st)

        elif action == "check_handles":
            # Verify active handle (if any) exports exact CSV and a sample of stale handles all fail
            if o_active_handle is not None:
                exp = case.cmd("export_handle", handle=o_active_handle)["export"]
                case.check(f"fuzz[{label}] active handle exports exact CSV",
                           exp["ok"] and exp["text"] == o_active_csv)
            stale = [h for h in all_handles if h != o_active_handle]
            for h in rng.sample(stale, min(len(stale), 4)):
                exp = case.cmd("export_handle", handle=h)["export"]
                case.check(f"fuzz[{label}] stale handle {h} refuses export", not exp["ok"])

        if case.failures:
            break

    # Final exhaustive stale-handle sweep
    if not case.failures:
        for h in all_handles:
            exp = case.cmd("export_handle", handle=h)["export"]
            if h == o_active_handle:
                case.check(f"final active handle {h} exports exact CSV",
                           exp["ok"] and exp["text"] == o_active_csv)
            else:
                case.check(f"final stale handle {h} refuses export", not exp["ok"])


def cancelled_and_invalidated_previews_hide_old_data_and_exclusions(case):
    """Cancelled or invalidated previews cannot share old CSV bytes or retain old exclusion counts."""
    start = BASE_EPOCH
    end = start + 60.0
    mixed_samples = [
        sample(offset=10.0, bpm=72),  # eligible Watch HR
        sample(offset=12.0, bpm=73, manual=True),  # excluded: manualEntry
        sample(offset=14.0, bpm=74, bundle="com.huawei.health"),  # excluded: nonWatchSource
        sample(offset=16.0, bpm=75, device_manufacturer="Polar Electro Oy",
               device_model="Polar H10", device_hardware="3.1", sensor_location=1),  # excluded: otherDeviceOrSensor
        sample(offset=18.0, bpm=76, device_nil=True),  # unknown: missingOrPartialDevice
        sample(offset=20.0, bpm=77, product=None, device_nil=True),  # unknown: missingSourceOrProduct
        sample(offset=22.0, bpm=78, bundle="com.apple.HeartRate"),  # unknown: unverifiedAppleSource
    ]
    expected_mixed_csv = expected_csv([f"{fmt_utc(start + 10.0)},72"])

    def load_mixed():
        case.cmd("config", hold_auth=False, hold_query=False, available=True,
                 base_epoch=start, default_samples=mixed_samples)
        st = case.cmd("load_interval", start_epoch=start, end_epoch=end, wait_ms=40)
        p = st.get("preview") or {}
        ex = p.get("exclusions") or {}
        case.check("mixed preview exports only eligible Watch reading",
                   p.get("csv") == expected_mixed_csv
                   and ex.get("excluded") == 3
                   and ex.get("unknown") == 3
                   and ex.get("total") == 6)
        for line in ex.get("lines") or []:
            case.check("aggregate exclusion line hides identifying metadata",
                       "Polar" not in line and "huawei" not in line and "com.apple." not in line)
        cap = case.cmd("capture_share")
        h = cap["handle"]
        exp = case.cmd("export_handle", handle=h)["export"]
        case.check("active mixed handle exports exact CSV", exp["ok"] and exp["text"] == expected_mixed_csv)
        return h

    # 1. Clear, background, interval change, and relay activation all drop preview + exclusions + share handle
    for op_name, kwargs in (
        ("clear", {}),
        ("background", {}),
        ("select_minutes", {"minutes": 10}),
        ("relay_active", {"active": True}),
    ):
        if op_name == "select_minutes":
            case.cmd("select_minutes", minutes=5)
        if op_name == "relay_active":
            case.cmd("relay_active", active=False)
        h = load_mixed()
        st = case.cmd(op_name, **kwargs)
        case.check(f"{op_name} clears preview and exclusion counts",
                   not st["has_preview"] and "preview" not in st and not st["has_share"])
        exp = case.cmd("export_handle", handle=h)["export"]
        case.check(f"{op_name} revokes previous CSVFile handle", not exp["ok"])
    case.cmd("relay_active", active=False)

    # 2. Stop during pending query + delayed arrival of mixed exclusions must not populate preview or exclusions
    case.cmd("config", hold_auth=False, hold_query=True, cooperative=False, available=True)
    st = case.cmd("load_interval", start_epoch=start, end_epoch=end, wait_ms=30)
    qid = st["health"]["queries"][-1]["id"]
    st = case.cmd("stop")
    case.check("stop clears loading and preview immediately", not st["loading"] and not st["has_preview"])
    st = case.cmd("resolve_query", id=qid, base_epoch=start, samples=mixed_samples, wait_ms=40)
    case.check("delayed mixed batch after stop leaves no preview, share, or exclusion counts",
               not st["has_preview"] and "preview" not in st and not st["has_share"])

    # 3. Superseded slow mixed request resolving after a clean Watch-only request must not overwrite exclusions
    case.cmd("config", hold_auth=False, hold_query=True, cooperative=False, available=True)
    st_a = case.cmd("load_interval", start_epoch=start, end_epoch=end, wait_ms=30)
    qid_a = st_a["health"]["queries"][-1]["id"]
    st_b = case.cmd("load_interval", start_epoch=start + 120.0, end_epoch=end + 120.0, wait_ms=30)
    qid_b = st_b["health"]["queries"][-1]["id"]
    clean_b = [sample(offset=15.0, bpm=65)]
    expected_b_csv = expected_csv([f"{fmt_utc(start + 135.0)},65"])
    st_b_done = case.cmd("resolve_query", id=qid_b, base_epoch=start + 120.0, samples=clean_b, wait_ms=40)
    h_b = case.cmd("capture_share")["handle"]
    case.check("newer clean preview has zero exclusions",
               (st_b_done.get("preview") or {}).get("exclusions", {}).get("total") == 0)
    # Now resolve superseded slow request A with 6 excluded/unknown samples
    st_after_a = case.cmd("resolve_query", id=qid_a, base_epoch=start, samples=mixed_samples, wait_ms=40)
    p_after = st_after_a.get("preview") or {}
    case.check("superseded slow mixed batch cannot bleed exclusion counts or CSV into active preview",
               p_after.get("csv") == expected_b_csv
               and p_after.get("exclusions", {}).get("total") == 0
               and p_after.get("exclusions", {}).get("lines") == [])
    exp_b = case.cmd("export_handle", handle=h_b)["export"]
    case.check("active clean handle still exports exact newer CSV", exp_b["ok"] and exp_b["text"] == expected_b_csv)

    # 4. Permission loss (empty query result) clears prior preview exclusions and revokes old handle
    h_old = load_mixed()
    case.cmd("config", hold_auth=False, hold_query=False, available=True, base_epoch=start, default_samples=[])
    st_empty = case.cmd("load_interval", start_epoch=start, end_epoch=end, wait_ms=40)
    p_empty = st_empty.get("preview") or {}
    case.check("empty permission-loss preview has zero rows, zero exclusions, and no share handle",
               p_empty.get("rows") == []
               and p_empty.get("exclusions", {}).get("total") == 0
               and not st_empty["has_share"])
    exp_old = case.cmd("export_handle", handle=h_old)["export"]
    case.check("permission-loss empty preview revokes prior CSVFile handle", not exp_old["ok"])


CASES = [
    ("direct_load_undisturbed_filtering", direct_load_undisturbed_filtering),
    ("direct_load_pre_cancelled", direct_load_pre_cancelled),
    ("direct_load_cancel_during_auth", direct_load_cancel_during_auth),
    ("direct_load_delayed_query_after_cancel", direct_load_delayed_query_after_cancel),
    ("undisturbed_preview_and_export", undisturbed_preview_and_export),
    ("stop_before_and_during_auth", stop_before_and_during_auth),
    ("stop_during_query_cooperative_and_delayed", stop_during_query_cooperative_and_delayed),
    ("background_isolation", background_isolation),
    ("permission_loss_scenarios", permission_loss_scenarios),
    ("changed_date_range_and_overlaps", changed_date_range_and_overlaps),
    ("retry_and_clear_semantics", retry_and_clear_semantics),
    ("relay_isolation_and_identical_sessions", relay_isolation_and_identical_sessions),
    ("dealloc_revokes_share_file", dealloc_revokes_share_file),
    ("cancelled_and_invalidated_previews_hide_old_data_and_exclusions",
     cancelled_and_invalidated_previews_hide_old_data_and_exclusions),
    ("randomized_multisession_stress", randomized_multisession_stress),
]


# Seeded broken mutations of fixed HealthReader.swift — the harness must catch every single one.
SEEDED_BROKEN = [
    (
        "skip pre-auth Task.checkCancellation in HealthReader.load",
        lambda s: swap(s, "try Task.checkCancellation()\n        guard HKHealthStore.isHealthDataAvailable()",
                       "guard HKHealthStore.isHealthDataAvailable()"),
        ["direct_load_pre_cancelled"],
    ),
    (
        "skip post-auth Task.checkCancellation in HealthReader.load",
        lambda s: swap(s, "try await store.requestAuthorization(toShare: [], read: [type])\n        try Task.checkCancellation()",
                       "try await store.requestAuthorization(toShare: [], read: [type])"),
        ["direct_load_cancel_during_auth"],
    ),
    (
        "skip post-query Task.checkCancellation in HealthReader.load",
        lambda s: swap(s, "let samples = try await query.result(for: store)\n        try Task.checkCancellation()",
                       "let samples = try await query.result(for: store)"),
        ["direct_load_delayed_query_after_cancel"],
    ),
    (
        "skip isHealthDataAvailable check in HealthReader.load",
        lambda s: swap(s, "guard HKHealthStore.isHealthDataAvailable() else {\n            throw HealthReaderError.unavailable\n        }",
                       ""),
        ["permission_loss_scenarios"],
    ),
    (
        "drop strictStartDate predicate option",
        lambda s: swap(s, "options: .strictStartDate", "options: []"),
        ["direct_load_undisturbed_filtering"],
    ),
    (
        "clear forgets to cancel in-flight task",
        lambda s: swap(s, "func clear() {\n        task?.cancel()",
                       "func clear() {\n        // missing cancel"),
        ["stop_before_and_during_auth", "stop_during_query_cooperative_and_delayed"],
    ),
    (
        "drop activeRequestID guard on success without task cancel",
        lambda s: swap(
            swap(
                swap(s, "func clear() {\n        task?.cancel()", "func clear() {"),
                "guard let self, !Task.isCancelled, self.activeRequestID == requestID else { return }\n                self.finish(",
                "guard let self else { return }\n                self.finish(",
            ),
            "guard activeRequestID == requestID else { return }",
            "",
        ),
        ["changed_date_range_and_overlaps", "permission_loss_scenarios"],
    ),
    (
        "drop activeRequestID guard on error",
        lambda s: swap(s, "guard let self, !Task.isCancelled, self.activeRequestID == requestID else { return }\n                self.activeRequestID = nil\n                self.task = nil\n                self.loading = false\n                self.failed = true",
                       "guard let self else { return }\n                self.loading = false\n                self.failed = true"),
        ["changed_date_range_and_overlaps", "permission_loss_scenarios"],
    ),
    (
        "unconditional loading=false on cancellation (old defer bug)",
        lambda s: swap(s, "catch is CancellationError {\n                guard let self, self.activeRequestID == requestID else { return }",
                       "catch is CancellationError {\n                guard let self else { return }"),
        ["changed_date_range_and_overlaps"],
    ),
    (
        "background forgets to clear active preview",
        lambda s: swap(s, "func handleBackground() {\n        clear()\n    }",
                       "func handleBackground() {\n        task?.cancel()\n        task = nil\n        activeRequestID = nil\n        loading = false\n    }"),
        ["background_isolation"],
    ),
    (
        "selectMinutes forgets to cancel in-flight load",
        lambda s: swap(s, "func selectMinutes(_ value: Int) {\n        guard value != minutes else { return }\n        minutes = value\n        clear()\n    }",
                       "func selectMinutes(_ value: Int) {\n        guard value != minutes else { return }\n        minutes = value\n        preview = nil\n        shareFile = nil\n        activePreviewID = nil\n        failed = false\n    }"),
        ["changed_date_range_and_overlaps"],
    ),
    (
        "relay activation forgets to clear preview",
        lambda s: swap(s, "func setRelayActive(_ active: Bool) {\n        relayActive = active\n        if active { clear() }\n    }",
                       "func setRelayActive(_ active: Bool) {\n        relayActive = active\n    }"),
        ["relay_isolation_and_identical_sessions"],
    ),
    (
        "CSVFile ignores activePreviewID revocation on export",
        lambda s: swap(s, "guard id == activePreviewID, !loading, !relayActive, let data = preview?.csv else {",
                       "guard let data = preview?.csv else {"),
        ["relay_isolation_and_identical_sessions", "background_isolation"],
    ),
]


def run_case(binary, fn):
    case = Case(binary)
    try:
        fn(case)
    finally:
        case.close()
    return case.failures


def run_seeded(source, work, mod):
    case_map = dict(CASES)
    results = []

    def check_one(item):
        label, patch_fn, target_cases = item
        safe = "".join(c if c.isalnum() else "_" for c in label)[:40]
        binary = build_csv(source, work, mod, name=f"broken_{safe}", reader_patch=patch_fn)
        total_failures = 0
        for cname in target_cases:
            total_failures += len(run_case(binary, case_map[cname]))
        return label, total_failures

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for res in pool.map(check_one, SEEDED_BROKEN):
            results.append(res)
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=pathlib.Path, default=HERE.parent)
    parser.add_argument("--no-seeded", action="store_true")
    parser.add_argument("--seed", type=int, default=20261229)
    parser.add_argument("--steps", type=int, default=120)
    args = parser.parse_args()

    source = args.source.resolve()
    wiring_ok, wiring_missing = verify_view_wiring(source)
    legacy = is_legacy_source(source)

    with tempfile.TemporaryDirectory(prefix="csv-stress-") as td:
        work = pathlib.Path(td)
        mod = build_fake_hk(work)
        binary = build_csv(source, work, mod, name="main")

        report = {
            "source": str(source),
            "mode": "legacy_baseline" if legacy else "production_preview_session",
            "view_wiring_ok": wiring_ok,
            "view_wiring_missing": wiring_missing,
            "cases": {},
            "seeded_broken": {},
        }

        all_ok = wiring_ok
        for name, fn in CASES:
            if name == "randomized_multisession_stress":
                failures = run_case(binary, lambda c: fn(c, seed=args.seed, steps=args.steps))
            else:
                failures = run_case(binary, fn)
            report["cases"][name] = {"passed": not failures, "failures": failures}
            if failures:
                all_ok = False

        if not args.no_seeded and not legacy:
            for label, count in run_seeded(source, work, mod):
                report["seeded_broken"][label] = {"caught": count > 0, "failures": count}
                if count == 0:
                    all_ok = False

    print(json.dumps(report, indent=2))
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
