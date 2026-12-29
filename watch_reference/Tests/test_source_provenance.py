#!/usr/bin/env python3
"""Isolated synthetic Watch source provenance audit for Desk mode and CSV.

Compiles unmodified production Swift files (Reference.swift, HealthReader.swift,
Relay.swift, WorkoutWire.swift, PhoneBridge.swift, plus a loopback-enabled copy
of Pairing.swift) against an isolated synthetic HealthKit module in a temporary
directory. Uses Python 3 standard library + swiftc + macOS openssl only.

No production Swift or Xcode project files are modified. No real HealthKit
queries, accounts, cameras, or participant files are accessed.
"""

import argparse
import hashlib
import json
import pathlib
import platform
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE_DIR = HERE / "Source"
PHONE = ("Reference", "HealthReader", "Relay", "WorkoutWire", "PhoneBridge")

LOCALES = (
    "en_US",
    "en_GB",
    "zh_Hans_CN",
    "zh_Hant_TW",
    "zh_Hant_HK",
    "zh_Hant_TW@calendar=roc",
    "zh_Hans_CN@calendar=chinese",
    "zh_Hans_CN@numbers=hanidec",
)

WATCH_BUNDLE_EN = "com.apple.health.11111111-2222-3333-4444-555555555555"
WATCH_BUNDLE_ZH = "com.apple.health.aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
WATCH_BUNDLE_TW = "com.apple.health.99999999-8888-7777-6666-555555555555"


def _dev(name=None, manufacturer=None, model=None, hw=None, fw=None, sw=None, local_id=None):
    return {
        "name": name,
        "manufacturer": manufacturer,
        "model": model,
        "hardware_version": hw,
        "firmware_version": fw,
        "software_version": sw,
        "local_identifier": local_id,
        "udi_device_identifier": None,
    }


def _watch_dev(hw="Watch7,1", name="Apple Watch", sw="11.0"):
    return _dev(name=name, manufacturer="Apple Inc.", model="Watch", hw=hw, sw=sw)


def _fx(
    fid,
    group,
    ground_truth,
    basis,
    offset_ms,
    source_name,
    bundle_id,
    product_type,
    bpm="72.5",
    device=None,
    user_entered=None,
    sensor_location=None,
    motion_context=None,
):
    return {
        "id": fid,
        "group": group,
        "ground_truth": ground_truth,
        "basis": basis,
        "offset_ms": offset_ms,
        "bpm": str(bpm),
        "source_name": source_name,
        "bundle_id": bundle_id,
        "product_type": product_type,
        "source_version": "11.0",
        "os_major": 11,
        "device": device,
        "user_entered_encoding": user_entered,
        "sensor_location": sensor_location,
        "motion_context": motion_context,
    }


def build_fixtures():
    """Return the 42 synthetic Swift metadata fixtures across English and Chinese locales."""
    items = [
        # --- Group 1: Verified Watch HR (6 fixtures, English & Chinese localized names) ---
        _fx(
            "watch_en_standard",
            "watch_hr",
            "verified_watch",
            "apple_sdk_documented",
            1000,
            "Alex's Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="72.5",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
            motion_context=1,
        ),
        _fx(
            "watch_zh_hans_renamed",
            "watch_hr",
            "verified_watch",
            "apple_sdk_documented",
            2000,
            "张伟的 Apple Watch",
            WATCH_BUNDLE_ZH,
            "Watch7,5",
            bpm="68",
            device=_watch_dev("Watch7,5", "我的手表", "11.1"),
            sensor_location=2,
            motion_context=1,
        ),
        _fx(
            "watch_zh_hant_custom_name",
            "watch_hr",
            "verified_watch",
            "apple_sdk_documented",
            3000,
            "小明的錶",
            WATCH_BUNDLE_TW,
            "Watch6,18",
            bpm="75.25",
            device=_watch_dev("Watch6,18", "小明的錶", "10.6"),
        ),
        _fx(
            "watch_double_digit_model",
            "watch_hr",
            "verified_watch",
            "apple_sdk_documented",
            4000,
            "Apple Watch",
            "com.apple.health.12345678-1234-1234-1234-1234567890ab",
            "Watch10,12",
            bpm="64",
            device=_watch_dev("Watch10,12", "Apple Watch", "12.0"),
            user_entered="bool_false",
        ),
        _fx(
            "watch_active_workout_sample",
            "watch_hr",
            "verified_watch",
            "apple_sdk_documented",
            5000,
            "Apple Watch",
            "com.apple.health.12345678-0000-0000-0000-000000000001",
            "Watch7,4",
            bpm="118.5",
            device=_watch_dev("Watch7,4", "Apple Watch", "11.0"),
            motion_context=2,
        ),
        _fx(
            "watch_upper_bpm_boundary_300",
            "watch_hr",
            "verified_watch",
            "apple_sdk_documented",
            6000,
            "我的 Apple Watch",
            WATCH_BUNDLE_ZH,
            "Watch7,1",
            bpm="300.0",
            device=_watch_dev("Watch7,1", "我的 Apple Watch", "11.0"),
        ),
        # --- Group 2: Manual entries and Apple non-sensor apps (10 fixtures) ---
        _fx(
            "manual_health_en_iphone",
            "manual_entry",
            "manual_entry",
            "apple_sdk_documented",
            10000,
            "Health",
            "com.apple.Health",
            "iPhone16,2",
            bpm="70",
            user_entered="bool_true",
        ),
        _fx(
            "manual_health_zh_hans_iphone",
            "manual_entry",
            "manual_entry",
            "apple_sdk_documented",
            11000,
            "健康",
            "com.apple.Health",
            "iPhone17,1",
            bpm="71",
            user_entered="bool_true",
        ),
        _fx(
            "manual_health_zh_hant_iphone_nsnum1",
            "manual_entry",
            "manual_entry",
            "apple_sdk_documented",
            12000,
            "健康",
            "com.apple.Health",
            "iPhone16,1",
            bpm="72",
            user_entered="nsnumber_1",
        ),
        _fx(
            "manual_watch_bool_true",
            "manual_entry",
            "manual_entry",
            "apple_sdk_documented",
            13000,
            "健康",
            "com.apple.Health",
            "Watch7,1",
            bpm="73",
            user_entered="bool_true",
        ),
        _fx(
            "manual_watch_nsnumber_1",
            "manual_entry",
            "manual_entry",
            "apple_sdk_documented",
            14000,
            "Health",
            "com.apple.Health",
            "Watch7,1",
            bpm="74",
            user_entered="nsnumber_1",
        ),
        _fx(
            "manual_watch_nsnumber_2",
            "manual_entry",
            "manual_entry",
            "apple_sdk_documented",
            15000,
            "Health",
            "com.apple.Health",
            "Watch7,1",
            bpm="75",
            user_entered="nsnumber_2",
        ),
        _fx(
            "manual_watch_swift_int_1",
            "manual_entry",
            "manual_entry",
            "apple_sdk_documented",
            16000,
            "健康",
            "com.apple.health.synthetic",
            "Watch7,1",
            bpm="76",
            user_entered="swift_int_1",
        ),
        _fx(
            "manual_health_watch_missing_flag",
            "manual_entry",
            "apple_non_sensor_app",
            "observed_convention_unverified",
            17000,
            "健康",
            "com.apple.Health",
            "Watch7,1",
            bpm="77",
        ),
        _fx(
            "shortcuts_watch_zh_unflagged",
            "manual_entry",
            "apple_non_sensor_app",
            "apple_sdk_documented",
            18000,
            "快捷指令",
            "com.apple.shortcuts",
            "Watch7,1",
            bpm="78",
        ),
        _fx(
            "shortcuts_en_iphone",
            "manual_entry",
            "apple_non_sensor_app",
            "apple_sdk_documented",
            19000,
            "Shortcuts",
            "com.apple.shortcuts",
            "iPhone16,2",
            bpm="79",
        ),
        # --- Group 3: Third-party iPhone and watchOS apps (7 fixtures) ---
        _fx(
            "app_iphone_en_polar_flow",
            "third_party_app",
            "third_party_app",
            "apple_sdk_documented",
            20000,
            "Polar Flow",
            "fi.polar.PolarFlow",
            "iPhone16,2",
            bpm="80",
            device=_dev("Polar H10", "Polar Electro Oy", "H10", "3.1"),
        ),
        _fx(
            "app_iphone_zh_huawei_health",
            "third_party_app",
            "third_party_app",
            "apple_sdk_documented",
            21000,
            "华为运动健康",
            "com.huawei.health",
            "iPhone16,2",
            bpm="81",
            device=_dev("HUAWEI WATCH GT 5", "Huawei", "Watch", "GT5"),
        ),
        _fx(
            "app_iphone_zh_keep",
            "third_party_app",
            "third_party_app",
            "apple_sdk_documented",
            22000,
            "Keep",
            "com.gotokeep.keep",
            "iPhone17,2",
            bpm="82",
        ),
        _fx(
            "app_watchos_third_party_en",
            "third_party_app",
            "third_party_app",
            "apple_sdk_documented",
            23000,
            "Strava",
            "com.strava.stravaride.watchkitapp",
            "Watch7,1",
            bpm="83",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
        ),
        _fx(
            "app_watchos_third_party_zh",
            "third_party_app",
            "third_party_app",
            "apple_sdk_documented",
            24000,
            "悦跑圈",
            "com.thejoyrun.running.watchkitapp",
            "Watch7,1",
            bpm="84",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
        ),
        _fx(
            "app_spoof_name_and_device_zh",
            "third_party_app",
            "third_party_app",
            "adversarial_spoof",
            25000,
            "Apple Watch 心率助手",
            "cn.example.watchhr",
            "iPhone16,2",
            bpm="85",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
        ),
        _fx(
            "app_fake_bundle_prefix_no_dot",
            "third_party_app",
            "third_party_app",
            "adversarial_spoof",
            26000,
            "Apple Watch",
            "com.applefake.hr",
            "Watch7,1",
            bpm="86",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
        ),
        # --- Group 4: Other hardware devices (7 fixtures) ---
        _fx(
            "ble_chest_strap_paired_to_watch_en",
            "other_device",
            "other_device",
            "apple_sdk_documented",
            30000,
            "Alex's Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="87",
            device=_dev(
                "Polar H10 9A1B2C3D",
                "Polar Electro Oy",
                "Polar H10",
                "3.1.1",
                local_id="CB-UUID-0001",
            ),
            sensor_location=1,
        ),
        _fx(
            "ble_armband_paired_to_watch_zh",
            "other_device",
            "other_device",
            "apple_sdk_documented",
            31000,
            "张伟的 Apple Watch",
            WATCH_BUNDLE_ZH,
            "Watch7,5",
            bpm="88",
            device=_dev(
                "迈金心率臂带",
                "Magene",
                "H603",
                "1.2",
                local_id="CB-UUID-0002",
            ),
        ),
        _fx(
            "ble_chest_strap_no_device_only_sensor_loc",
            "other_device",
            "other_device",
            "apple_sdk_documented",
            32000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="89",
            sensor_location=1,
        ),
        _fx(
            "powerbeats_pro2_on_watch",
            "other_device",
            "other_device",
            "apple_sdk_documented",
            33000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="90",
            device=_dev(
                "Powerbeats Pro 2",
                "Apple Inc.",
                "Powerbeats Pro 2",
                "Beats2,1",
                local_id="CB-UUID-0003",
            ),
            sensor_location=5,
        ),
        _fx(
            "powerbeats_pro2_on_iphone",
            "other_device",
            "other_device",
            "apple_sdk_documented",
            34000,
            "Powerbeats Pro 2",
            "com.apple.health.22222222-3333-4444-5555-666666666666",
            "iPhone16,2",
            bpm="91",
            device=_dev("Powerbeats Pro 2", "Apple Inc.", "Powerbeats Pro 2", "Beats2,1"),
            sensor_location=5,
        ),
        _fx(
            "iphone_apple_source_zh",
            "other_device",
            "other_device",
            "apple_sdk_documented",
            35000,
            "我的 iPhone",
            "com.apple.health.33333333-4444-5555-6666-777777777777",
            "iPhone16,2",
            bpm="92",
            device=_dev("iPhone", "Apple Inc.", "iPhone", "iPhone16,2"),
        ),
        _fx(
            "ipad_apple_source_en",
            "other_device",
            "other_device",
            "apple_sdk_documented",
            36000,
            "iPad",
            "com.apple.health.44444444-5555-6666-7777-888888888888",
            "iPad14,3",
            bpm="93",
            device=_dev("iPad", "Apple Inc.", "iPad", "iPad14,3"),
        ),
        # --- Group 5: Missing source info and explicitly modeled ambiguous cases (10 fixtures) ---
        _fx(
            "ambig_missing_product_type_nil",
            "missing_or_ambiguous",
            "missing_or_ambiguous",
            "apple_sdk_documented",
            40000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            None,
            bpm="94",
        ),
        _fx(
            "ambig_missing_product_type_with_watch_device",
            "missing_or_ambiguous",
            "missing_or_ambiguous",
            "apple_sdk_documented",
            41000,
            "张伟的 Apple Watch",
            WATCH_BUNDLE_ZH,
            None,
            bpm="95",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
        ),
        _fx(
            "ambig_missing_device_on_watch_source",
            "missing_or_ambiguous",
            "missing_or_ambiguous",
            "apple_sdk_documented",
            42000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="96",
        ),
        _fx(
            "ambig_partial_device_no_hw_version",
            "missing_or_ambiguous",
            "missing_or_ambiguous",
            "apple_sdk_documented",
            43000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="97",
            device=_dev("Apple Watch", "Apple Inc.", "Watch", None),
        ),
        _fx(
            "ambig_lowercase_product_type",
            "missing_or_ambiguous",
            "missing_or_ambiguous",
            "apple_sdk_documented",
            44000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "watch2,4",
            bpm="98",
            device=_watch_dev("Watch2,4", "Apple Watch", "8.0"),
        ),
        _fx(
            "ambig_fullwidth_digits_product_type",
            "missing_or_ambiguous",
            "missing_or_ambiguous",
            "adversarial_spoof",
            45000,
            "手表",
            WATCH_BUNDLE_ZH,
            "Watch７,１",
            bpm="99",
        ),
        _fx(
            "ambig_apple_other_bundle_on_watch",
            "missing_or_ambiguous",
            "missing_or_ambiguous",
            "observed_convention_unverified",
            46000,
            "心率",
            "com.apple.HeartRate",
            "Watch7,1",
            bpm="100",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
        ),
        _fx(
            "ambig_sensor_location_other",
            "missing_or_ambiguous",
            "missing_or_ambiguous",
            "apple_sdk_documented",
            47000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="101",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
            sensor_location=0,
        ),
        _fx(
            "ambig_empty_bundle_and_product",
            "missing_or_ambiguous",
            "missing_or_ambiguous",
            "apple_sdk_documented",
            48000,
            "",
            "",
            "",
            bpm="102",
        ),
        _fx(
            "ambig_device_hw_mismatch_watch_models",
            "missing_or_ambiguous",
            "missing_or_ambiguous",
            "observed_convention_unverified",
            49000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="103",
            device=_watch_dev("Watch6,1", "Apple Watch", "11.0"),
        ),
        # --- Group 6: Invalid BPM boundaries (2 fixtures) ---
        _fx(
            "invalid_bpm_zero",
            "invalid_bpm",
            "invalid_bpm",
            "apple_sdk_documented",
            50000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="0",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
        ),
        _fx(
            "invalid_bpm_over_300",
            "invalid_bpm",
            "invalid_bpm",
            "apple_sdk_documented",
            51000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="300.1",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
        ),
    ]
    assert len(items) == 42, f"Expected 42 fixtures, got {len(items)}"
    return items


def sdk_flags():
    sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
    support = sdk + "/System/iOSSupport"
    return [
        "-target",
        f"{platform.machine()}-apple-ios17.0-macabi",
        "-sdk",
        sdk,
        "-Fsystem",
        support + "/System/Library/Frameworks",
        "-I",
        support + "/usr/lib/swift",
        "-L",
        support + "/usr/lib/swift",
    ]


def swap_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected 1 occurrence of {old!r}, found {text.count(old)}")
    return text.replace(old, new)


def build_fake_hk_module(work_dir):
    mod = work_dir / "hkmod"
    mod.mkdir(exist_ok=True)
    subprocess.run(
        [
            "swiftc",
            "-swift-version",
            "5",
            "-suppress-warnings",
            "-module-name",
            "HealthKit",
            "-emit-module",
            "-emit-library",
            "-parse-as-library",
            str(SOURCE_DIR / "HealthKit.swift"),
            "-o",
            str(mod / "libHealthKit.dylib"),
            "-emit-module-path",
            str(mod / "HealthKit.swiftmodule"),
            *sdk_flags(),
        ],
        check=True,
    )
    return mod


def build_source_binary(work_dir, mod_dir, name="audit", patches=None):
    """Compile unmodified production Swift files (or temp patched copies for mutation checks)."""
    folder = work_dir / name
    folder.mkdir(exist_ok=True)
    patches = patches or {}

    pairing = swap_once(
        (ROOT / "Pairing.swift").read_text(),
        "octets[0] == 10 ||",
        'host == "127.0.0.1" || octets[0] == 10 ||',
    )
    (folder / "Pairing.swift").write_text(pairing)

    swift_inputs = []
    for mod_name in PHONE:
        src = ROOT / f"{mod_name}.swift"
        if mod_name in patches:
            patched = folder / f"{mod_name}.swift"
            patched.write_text(patches[mod_name](src.read_text()))
            swift_inputs.append(patched)
        else:
            swift_inputs.append(src)

    main_src = SOURCE_DIR / "main.swift"
    if "main" in patches:
        patched_main = folder / "main.swift"
        patched_main.write_text(patches["main"](main_src.read_text()))
        swift_inputs.append(patched_main)
    else:
        swift_inputs.append(main_src)

    swift_inputs.append(folder / "Pairing.swift")
    output = folder / "source_audit"
    subprocess.run(
        [
            "swiftc",
            "-swift-version",
            "5",
            "-suppress-warnings",
            *map(str, swift_inputs),
            "-I",
            str(mod_dir),
            "-L",
            str(mod_dir),
            "-lHealthKit",
            "-Xlinker",
            "-rpath",
            "-Xlinker",
            str(mod_dir),
            *sdk_flags(),
            "-o",
            str(output),
        ],
        check=True,
    )
    return output


class StdlibLoopbackReceiver:
    """Minimal stdlib-only pinned TLS loopback receiver matching watch_relay.py wire format."""

    def __init__(self, work_dir):
        self._dir = pathlib.Path(tempfile.mkdtemp(dir=work_dir, prefix="tls_"))
        key = self._dir / "key.pem"
        cert = self._dir / "cert.pem"
        der = self._dir / "cert.der"
        subprocess.run(
            ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(key)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            [
                "openssl",
                "req",
                "-new",
                "-x509",
                "-key",
                str(key),
                "-out",
                str(cert),
                "-days",
                "1",
                "-subj",
                "/CN=127.0.0.1",
            ],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["openssl", "x509", "-in", str(cert), "-outform", "DER", "-out", str(der)],
            check=True,
            capture_output=True,
        )
        self.pin = hashlib.sha256(der.read_bytes()).hexdigest()
        self.token = secrets.token_hex(16)
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        self.context.load_cert_chain(str(cert), str(key))

        self.listener = socket.socket()
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.listener.settimeout(10)
        port = self.listener.getsockname()[1]
        self.pairing = f"watchref://127.0.0.1:{port}/{self.pin}/{self.token}"

        self.raw_frames = []
        self.parsed_frames = []
        self.done = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        try:
            with self.listener:
                raw, _ = self.listener.accept()
                with raw, self.context.wrap_socket(raw, server_side=True) as conn:
                    conn.settimeout(5)
                    buf = b""
                    authed = False
                    while True:
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        buf += chunk
                        while b"\n" in buf:
                            line, buf = buf.split(b"\n", 1)
                            text = line.decode("utf-8")
                            if not authed:
                                if text != self.token:
                                    return
                                authed = True
                                conn.sendall(b"OK\n")
                                continue
                            if text == "PING":
                                conn.sendall(b"PONG\n")
                                continue
                            self.raw_frames.append(text + "\n")
                            self.parsed_frames.append(json.loads(text))
        except OSError:
            pass
        finally:
            self.done.set()

    def close(self):
        try:
            self.listener.close()
        except OSError:
            pass
        self.done.wait(3)


def run_eval(binary, fixtures_path, locale="en_US"):
    proc = subprocess.run(
        [
            str(binary),
            "--mode",
            "evaluate",
            "--fixtures",
            str(fixtures_path),
            "-AppleLocale",
            locale,
            "-AppleLanguages",
            f"({locale})",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(proc.stdout)


def run_desk(binary, fixtures_path, work_dir, locale="en_US"):
    receiver = StdlibLoopbackReceiver(work_dir)
    try:
        proc = subprocess.run(
            [
                str(binary),
                "--mode",
                "desk-relay",
                "--fixtures",
                str(fixtures_path),
                "--link",
                receiver.pairing,
                "-AppleLocale",
                locale,
                "-AppleLanguages",
                f"({locale})",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        receiver.done.wait(5)
        result = json.loads(proc.stdout)
        result["received_frames"] = list(receiver.parsed_frames)
        result["raw_frames"] = list(receiver.raw_frames)
        return result
    finally:
        receiver.close()


class WatchSourceProvenanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="watch_source_audit_")
        cls.work = pathlib.Path(cls._tmp.name)
        cls.fixtures = build_fixtures()
        cls.fixtures_path = cls.work / "fixtures.json"
        cls.fixtures_path.write_text(json.dumps(cls.fixtures, ensure_ascii=False, indent=2))
        cls.hk_mod = build_fake_hk_module(cls.work)
        cls.binary = build_source_binary(cls.work, cls.hk_mod, name="prod")
        cls.en_eval = run_eval(cls.binary, cls.fixtures_path, locale="en_US")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _by_id(self, report=None):
        report = report or self.en_eval
        return {item["id"]: item for item in report["fixtures"]}

    def test_csv_and_desk_parity_across_all_42_fixtures(self):
        """Unmodified CSV (HealthReader.load) and Desk mode (Relay over pinned TLS) match exactly."""
        desk = run_desk(self.binary, self.fixtures_path, self.work, locale="en_US")
        by_id = self._by_id()

        csv_accepted_ids = [f["id"] for f in self.en_eval["fixtures"] if f["csv_accepted"]]
        frame_accepted_ids = [f["id"] for f in self.en_eval["fixtures"] if f["desk_frame_accepted"]]
        desk_received_ids = [
            desk["stamp_to_id"][frame["timestamp_utc"]] for frame in desk["received_frames"]
        ]

        self.assertEqual(csv_accepted_ids, frame_accepted_ids)
        self.assertEqual(desk_received_ids, csv_accepted_ids)
        self.assertEqual(desk["sent"], len(csv_accepted_ids))
        self.assertEqual(desk["skipped"], len(self.fixtures) - len(csv_accepted_ids))

        # Verify documented counter split vs merged Desk skipped count
        self.assertEqual(
            self.en_eval["batch_csv_excluded"] + self.en_eval["batch_csv_unverified"],
            desk["skipped"],
        )
        self.assertEqual(self.en_eval["batch_csv_rows"], len(csv_accepted_ids))
        # Verify CSV strips trailing ".0" while Desk JSON keeps Double representation
        self.assertEqual(
            by_id["watch_upper_bpm_boundary_300"]["csv_row"],
            "2026-01-02T03:04:06.000Z,300",
        )
        self.assertEqual(
            by_id["watch_upper_bpm_boundary_300"]["desk_frame"],
            '{"timestamp_utc":"2026-01-02T03:04:06.000Z","bpm":300.0}\n',
        )

    def test_locale_invariance_english_and_chinese(self):
        """CSV bytes, Desk JSON frames, and all 4 non-name filters are identical across 8 locales."""
        baseline_csv = self.en_eval["batch_csv_text"]
        baseline_verdicts = {
            f["id"]: (
                f["csv_accepted"],
                f["csv_row"],
                f["desk_frame"],
                f["current"],
                f["closest_alternative"],
                f["conservative_veto"],
                f["conservative_strict"],
            )
            for f in self.en_eval["fixtures"]
        }

        observed_calendars = {}
        for locale in LOCALES:
            rep = run_eval(self.binary, self.fixtures_path, locale=locale)
            observed_calendars[locale] = rep["calendar"]
            self.assertEqual(rep["batch_csv_text"], baseline_csv, f"CSV drift in locale {locale}")
            for f in rep["fixtures"]:
                cur = (
                    f["csv_accepted"],
                    f["csv_row"],
                    f["desk_frame"],
                    f["current"],
                    f["closest_alternative"],
                    f["conservative_veto"],
                    f["conservative_strict"],
                )
                self.assertEqual(cur, baseline_verdicts[f["id"]], f"Drift on {f['id']} in {locale}")

        # Confirm non-Gregorian Chinese calendars actually activated in Foundation
        self.assertEqual(observed_calendars["zh_Hant_TW@calendar=roc"], "roc")
        self.assertEqual(observed_calendars["zh_Hans_CN@calendar=chinese"], "chinese")

        # Also verify live Desk mode over pinned TLS in Simplified & Traditional ROC Chinese locales
        en_desk = run_desk(self.binary, self.fixtures_path, self.work, locale="en_US")
        en_ids = [en_desk["stamp_to_id"][r["timestamp_utc"]] for r in en_desk["received_frames"]]
        for zh_loc in ("zh_Hans_CN", "zh_Hant_TW@calendar=roc"):
            zh_desk = run_desk(self.binary, self.fixtures_path, self.work, locale=zh_loc)
            zh_ids = [zh_desk["stamp_to_id"][r["timestamp_utc"]] for r in zh_desk["received_frames"]]
            self.assertEqual(zh_ids, en_ids, f"Desk relay mismatch in {zh_loc}")
            self.assertEqual(
                [r["bpm"] for r in zh_desk["received_frames"]],
                [r["bpm"] for r in en_desk["received_frames"]],
            )
            for raw in zh_desk["raw_frames"]:
                self.assertTrue(raw.isascii(), f"Non-ASCII Desk JSON in {zh_loc}: {raw!r}")

        # Confirm NaiveLocalizedName control fails on renamed Chinese Watch and spoofed app names
        by_id = self._by_id()
        self.assertEqual(by_id["watch_zh_hant_custom_name"]["naive_localized_name"]["verdict"], "reject")
        self.assertEqual(by_id["app_spoof_name_and_device_zh"]["naive_localized_name"]["verdict"], "accept")
        self.assertEqual(by_id["ble_chest_strap_paired_to_watch_en"]["naive_localized_name"]["verdict"], "accept")

    def test_current_filter_observed_false_accepts(self):
        """Record the exact false-accept classes in unmodified Current (HealthReader + Reference)."""
        by_id = self._by_id()

        # Genuine Watch HR: Current accepts all 6
        watch_ids = [f["id"] for f in self.fixtures if f["ground_truth"] == "verified_watch"]
        self.assertEqual(len(watch_ids), 6)
        for fid in watch_ids:
            self.assertEqual(by_id[fid]["current"]["verdict"], "accept", fid)

        # Confirmed negative fixtures falsely accepted by Current (8 confirmed negatives)
        expected_false_accepts = {
            # External / non-Watch devices paired to Watch (sample.device & sensorLocation ignored)
            "ble_chest_strap_paired_to_watch_en",
            "ble_armband_paired_to_watch_zh",
            "ble_chest_strap_no_device_only_sensor_loc",
            "powerbeats_pro2_on_watch",
            # Apple non-sensor bundles on Watch (com.apple.* too broad)
            "manual_health_watch_missing_flag",
            "shortcuts_watch_zh_unflagged",
            # Non-Bool truthy NSNumber / unbridged Swift Int for HKMetadataKeyWasUserEntered
            "manual_watch_nsnumber_2",
            "manual_watch_swift_int_1",
        }
        negative_gts = {"manual_entry", "apple_non_sensor_app", "third_party_app", "other_device", "invalid_bpm"}
        actual_false_accepts = {
            f["id"]
            for f in self.en_eval["fixtures"]
            if f["ground_truth"] in negative_gts and f["current"]["verdict"] == "accept"
        }
        self.assertEqual(actual_false_accepts, expected_false_accepts)

        # Ambiguous fixtures silently accepted by Current (5 of 10)
        ambig_accepted = {
            f["id"]
            for f in self.en_eval["fixtures"]
            if f["ground_truth"] == "missing_or_ambiguous" and f["current"]["verdict"] == "accept"
        }
        self.assertEqual(
            ambig_accepted,
            {
                "ambig_missing_device_on_watch_source",
                "ambig_partial_device_no_hw_version",
                "ambig_apple_other_bundle_on_watch",
                "ambig_sensor_location_other",
                "ambig_device_hw_mismatch_watch_models",
            },
        )

    def test_closest_alternative_hkdevice_only_failures(self):
        """Apple HKDevice-only predicate rejects BLE/Powerbeats but accepts spoofing/watchOS apps."""
        negative_gts = {"manual_entry", "apple_non_sensor_app", "third_party_app", "other_device", "invalid_bpm"}
        alt_false_accepts = {
            f["id"]
            for f in self.en_eval["fixtures"]
            if f["ground_truth"] in negative_gts and f["closest_alternative"]["verdict"] == "accept"
        }
        self.assertEqual(
            alt_false_accepts,
            {
                "app_watchos_third_party_en",
                "app_watchos_third_party_zh",
                "app_spoof_name_and_device_zh",
                "app_fake_bundle_prefix_no_dot",
            },
        )
        # Also silently accepts nil productType and lowercase watch2,4 when HKDevice claims Watch
        alt_ambig_accepts = {
            f["id"]
            for f in self.en_eval["fixtures"]
            if f["ground_truth"] == "missing_or_ambiguous"
            and f["closest_alternative"]["verdict"] == "accept"
        }
        self.assertIn("ambig_missing_product_type_with_watch_device", alt_ambig_accepts)
        self.assertIn("ambig_lowercase_product_type", alt_ambig_accepts)
        self.assertNotIn("ambig_missing_device_on_watch_source", alt_ambig_accepts)

    def test_conservative_models_and_explicit_ambiguity(self):
        """Conservative-Veto eliminates all confirmed false accepts; Conservative-Strict models ambiguity explicitly."""
        negative_gts = {"manual_entry", "apple_non_sensor_app", "third_party_app", "other_device", "invalid_bpm"}

        for f in self.en_eval["fixtures"]:
            gt = f["ground_truth"]
            veto = f["conservative_veto"]
            strict = f["conservative_strict"]
            if gt == "verified_watch":
                self.assertEqual(veto["verdict"], "accept", f["id"])
                self.assertEqual(strict["verdict"], "accept", f["id"])
            elif gt in negative_gts:
                self.assertEqual(veto["verdict"], "reject", f"Veto false accept on {f['id']}")
                self.assertEqual(strict["verdict"], "reject", f"Strict false accept on {f['id']}")
            elif gt == "missing_or_ambiguous":
                self.assertEqual(
                    strict["verdict"],
                    "ambiguous",
                    f"Strict failed to label {f['id']} ambiguous: {strict}",
                )
                self.assertNotEqual(strict["verdict"], "accept", f["id"])

        # Verify Conservative-Veto explicitly flags missing-device caveat on Watch source
        by_id = self._by_id()
        self.assertEqual(
            by_id["ambig_missing_device_on_watch_source"]["conservative_veto"],
            {"verdict": "accept", "reason": "watch_source_missing_device_caveat"},
        )
        self.assertEqual(
            by_id["ambig_missing_device_on_watch_source"]["conservative_strict"],
            {"verdict": "ambiguous", "reason": "missing_device"},
        )
        self.assertEqual(
            by_id["ambig_apple_other_bundle_on_watch"]["conservative_strict"],
            {"verdict": "ambiguous", "reason": "unverified_apple_bundle"},
        )
        self.assertEqual(
            by_id["ambig_missing_product_type_nil"]["conservative_strict"],
            {"verdict": "ambiguous", "reason": "missing_product_type"},
        )

    def test_real_healthkit_framework_metadata_and_device_bridging(self):
        """Compile and run in-memory probe against real macOS HealthKit.framework (no HKHealthStore)."""
        probe_bin = self.work / "real_hk_probe"
        subprocess.run(
            [
                "swiftc",
                "-swift-version",
                "5",
                str(SOURCE_DIR / "RealHKBridge.swift"),
                "-o",
                str(probe_bin),
            ],
            check=True,
        )
        proc = subprocess.run([str(probe_bin)], check=True, capture_output=True, text=True)
        data = json.loads(proc.stdout)
        cases = {row["case"]: row for row in data["bridging"]}

        # Standard Bool and NSNumber(1) work with both as? Bool and (as? NSNumber)?.boolValue
        for k in ("bool_true", "nsnumber_true", "nsnumber_1"):
            self.assertTrue(cases[k]["direct"]["as_bool_true"], k)
            self.assertTrue(cases[k]["xpc_roundtrip"]["as_bool_true"], k)
            self.assertTrue(cases[k]["direct"]["as_nsnumber_bool_true"], k)
            self.assertTrue(cases[k]["xpc_roundtrip"]["as_nsnumber_bool_true"], k)

        # NSNumber(2) fails as? Bool even AFTER XPC NSSecureCoding round-trip, while NSNumber.boolValue catches it
        self.assertFalse(cases["nsnumber_2"]["direct"]["as_bool_true"])
        self.assertFalse(cases["nsnumber_2"]["xpc_roundtrip"]["as_bool_true"])
        self.assertTrue(cases["nsnumber_2"]["direct"]["as_nsnumber_bool_true"])
        self.assertTrue(cases["nsnumber_2"]["xpc_roundtrip"]["as_nsnumber_bool_true"])

        # Direct Swift Int(1) fails as? Bool in memory (passes after XPC round-trip); NSNumber catches both
        self.assertFalse(cases["swift_int_1"]["direct"]["as_bool_true"])
        self.assertTrue(cases["swift_int_1"]["xpc_roundtrip"]["as_bool_true"])
        self.assertTrue(cases["swift_int_1"]["direct"]["as_nsnumber_bool_true"])

        # False and absent stay false everywhere
        for k in ("bool_false", "nsnumber_0", "swift_int_0", "absent"):
            self.assertFalse(cases[k]["direct"]["as_bool_true"], k)
            self.assertFalse(cases[k]["xpc_roundtrip"]["as_nsnumber_bool_true"], k)

        # HKDevice preserves Chinese & English strings and sensor location metadata intact
        self.assertEqual(data["watch_device"]["name"], "张伟的 Apple Watch")
        self.assertEqual(data["watch_device"]["manufacturer"], "Apple Inc.")
        self.assertEqual(data["watch_device"]["model"], "Watch")
        self.assertEqual(data["watch_device"]["hardware_version"], "Watch7,5")
        self.assertEqual(data["watch_device"]["sensor_location"], 2)
        self.assertEqual(data["ble_device"]["name"], "迈金心率臂带")
        self.assertEqual(data["ble_device"]["manufacturer"], "Magene")
        self.assertEqual(data["ble_device"]["local_identifier"], "CB-UUID-0002")
        self.assertEqual(data["ble_device"]["sensor_location"], 1)
        self.assertEqual(data["local_device_manufacturer"], "Apple Inc.")
        self.assertTrue(data["local_device_has_model"])
        self.assertTrue(data["local_device_has_hardware_version"])

    def test_seeded_mutations_are_caught(self):
        """Verify the harness catches 6 seeded regressions in temporary copies only."""
        # 1. Locale-sensitive DateFormatter mutation in WorkoutWire.swift breaks zh_Hant_TW@calendar=roc
        m1_bin = build_source_binary(
            self.work,
            self.hk_mod,
            name="mut_locale_date",
            patches={
                "WorkoutWire": lambda t: swap_once(
                    t,
                    'let utc = ISO8601DateFormatter()\n    utc.formatOptions = [.withInternetDateTime, .withFractionalSeconds]\n    return utc.string(from: date)',
                    'let f = DateFormatter()\n    f.timeZone = TimeZone(secondsFromGMT: 0)\n    f.dateFormat = "yyyy-MM-dd\'T\'HH:mm:ss.SSS\'Z\'"\n    return f.string(from: date)',
                )
            },
        )
        en_m1 = run_eval(m1_bin, self.fixtures_path, locale="en_US")
        roc_m1 = run_eval(m1_bin, self.fixtures_path, locale="zh_Hant_TW@calendar=roc")
        self.assertNotEqual(
            en_m1["batch_csv_text"],
            roc_m1["batch_csv_text"],
            "Locale-sensitive DateFormatter mutation was not caught under ROC calendar",
        )

        # 2. Drop HKDevice check from Conservative-Strict -> BLE chest strap leaks
        m2_bin = build_source_binary(
            self.work,
            self.hk_mod,
            name="mut_drop_device",
            patches={
                "main": lambda t: swap_once(
                    t,
                    "        if let device = sample.device {\n"
                    '            if let mfg = device.manufacturer, mfg != "Apple Inc." {\n'
                    '                return ClassifierResult(verdict: .reject, reason: "non_apple_device_manufacturer")\n'
                    "            }\n"
                    '            if let model = device.model, model != "Watch" {\n'
                    '                return ClassifierResult(verdict: .reject, reason: "non_watch_device_model")\n'
                    "            }\n"
                    "            if let hw = device.hardwareVersion, !matchesASCIIWatchModel(hw) {\n"
                    '                return ClassifierResult(verdict: .reject, reason: "non_watch_device_hardware")\n'
                    "            }\n"
                    "        }",
                    "        // mutated: skipped device contradiction veto",
                ).replace(
                    '        guard device.manufacturer == "Apple Inc.",\n'
                    '              device.model == "Watch",\n'
                    "              let hw = device.hardwareVersion,\n"
                    "              matchesASCIIWatchModel(hw)\n"
                    "        else {\n"
                    '            return ClassifierResult(verdict: .ambiguous, reason: "incomplete_device")\n'
                    "        }\n\n"
                    "        // 8. Hardware version mismatch between sourceRevision and HKDevice -> ambiguous\n"
                    "        if hw != product {\n"
                    '            return ClassifierResult(verdict: .ambiguous, reason: "watch_hardware_mismatch")\n'
                    "        }",
                    "        // mutated: skipped device completeness check",
                )
            },
        )
        m2_by_id = self._by_id(run_eval(m2_bin, self.fixtures_path, locale="en_US"))
        self.assertEqual(
            m2_by_id["ble_armband_paired_to_watch_zh"]["conservative_strict"]["verdict"],
            "accept",
        )

        # 3. Drop sensor location veto from Conservative-Strict -> chest-only sample leaks into ambiguous instead of reject
        m3_bin = build_source_binary(
            self.work,
            self.hk_mod,
            name="mut_drop_sensor_loc",
            patches={
                "main": lambda t: swap_once(
                    t,
                    "        // 4. Explicit sensor location contradiction -> reject; .other -> ambiguous\n"
                    "        if let loc = sensorLocation(sample) {\n"
                    "            if loc != .wrist && loc != .other {\n"
                    '                return ClassifierResult(verdict: .reject, reason: "non_wrist_sensor_location")\n'
                    "            }\n"
                    "        }",
                    "        // mutated: skipped sensor location veto",
                )
            },
        )
        m3_by_id = self._by_id(run_eval(m3_bin, self.fixtures_path, locale="en_US"))
        self.assertNotEqual(
            m3_by_id["ble_chest_strap_no_device_only_sensor_loc"]["conservative_strict"]["verdict"],
            "reject",
        )

        # 4. Downgrade NSNumber.boolValue to as? Bool in Conservative-Strict -> NSNumber(2) & Int(1) escape reject
        m4_bin = build_source_binary(
            self.work,
            self.hk_mod,
            name="mut_as_bool",
            patches={
                "main": lambda t: swap_once(
                    t,
                    "    static func isUserEnteredNSNumber(_ sample: HKQuantitySample) -> Bool {\n"
                    "        guard let raw = sample.metadata?[HKMetadataKeyWasUserEntered] else { return false }\n"
                    "        if let num = raw as? NSNumber { return num.boolValue }\n"
                    "        if let flag = raw as? Bool { return flag }\n"
                    "        return false\n"
                    "    }",
                    "    static func isUserEnteredNSNumber(_ sample: HKQuantitySample) -> Bool {\n"
                    "        sample.metadata?[HKMetadataKeyWasUserEntered] as? Bool == true\n"
                    "    }",
                )
            },
        )
        m4_by_id = self._by_id(run_eval(m4_bin, self.fixtures_path, locale="en_US"))
        self.assertNotEqual(
            m4_by_id["manual_watch_swift_int_1"]["conservative_strict"]["verdict"],
            "reject",
        )

        # 5. Drop non-sensor Apple bundle check -> Shortcuts on Watch escapes reject into ambiguous
        m5_bin = build_source_binary(
            self.work,
            self.hk_mod,
            name="mut_drop_apple_bundle",
            patches={
                "main": lambda t: swap_once(
                    t,
                    "        // 3. Known Apple manual / automation bundle -> reject\n"
                    "        if isNonSensorAppleBundle(bundle) {\n"
                    '            return ClassifierResult(verdict: .reject, reason: "apple_non_sensor_bundle")\n'
                    "        }",
                    "        // mutated: skipped non-sensor Apple bundle veto",
                )
            },
        )
        m5_by_id = self._by_id(run_eval(m5_bin, self.fixtures_path, locale="en_US"))
        self.assertNotEqual(
            m5_by_id["shortcuts_watch_zh_unflagged"]["conservative_strict"]["verdict"],
            "reject",
        )

        # 6. Collapse missing_device ambiguous case into accept -> caught by ambiguity check
        m6_bin = build_source_binary(
            self.work,
            self.hk_mod,
            name="mut_collapse_ambig",
            patches={
                "main": lambda t: swap_once(
                    t,
                    '            return ClassifierResult(verdict: .ambiguous, reason: "missing_device")',
                    '            return ClassifierResult(verdict: .accept, reason: "fabricated_watch")',
                )
            },
        )
        m6_by_id = self._by_id(run_eval(m6_bin, self.fixtures_path, locale="en_US"))
        self.assertEqual(
            m6_by_id["ambig_missing_device_on_watch_source"]["conservative_strict"]["verdict"],
            "accept",
        )


def print_report():
    fixtures = build_fixtures()
    with tempfile.TemporaryDirectory(prefix="watch_source_report_") as td:
        work = pathlib.Path(td)
        fpath = work / "fixtures.json"
        fpath.write_text(json.dumps(fixtures, ensure_ascii=False, indent=2))
        mod = build_fake_hk_module(work)
        binary = build_source_binary(work, mod, name="report")
        rep = run_eval(binary, fpath, locale="en_US")

    classifiers = [
        ("current", "Current"),
        ("closest_alternative", "ClosestAlt (HKDevice)"),
        ("conservative_veto", "Conservative-Veto"),
        ("conservative_strict", "Conservative-Strict"),
        ("naive_localized_name", "NaiveName (Control)"),
    ]
    groups = [
        ("verified_watch", "Verified Watch HR (6)"),
        ("manual_entry", "Manual entries (7)"),
        ("apple_non_sensor_app", "Apple non-sensor apps (3)"),
        ("third_party_app", "Third-party apps (7)"),
        ("other_device", "Other devices (7)"),
        ("missing_or_ambiguous", "Missing / ambiguous (10)"),
        ("invalid_bpm", "Invalid BPM (2)"),
    ]
    print("| Ground-truth category | " + " | ".join(label for _, label in classifiers) + " |")
    print("|---|" + "|".join("---" for _ in classifiers) + "|")
    for gt, title in groups:
        subset = [f for f in rep["fixtures"] if f["ground_truth"] == gt]
        cells = []
        for key, _ in classifiers:
            acc = sum(1 for f in subset if f[key]["verdict"] == "accept")
            amb = sum(1 for f in subset if f[key]["verdict"] == "ambiguous")
            rej = sum(1 for f in subset if f[key]["verdict"] == "reject")
            if amb:
                cells.append(f"{acc} acc / {amb} amb / {rej} rej")
            else:
                cells.append(f"{acc} acc / {rej} rej")
        print(f"| {title} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--report", action="store_true")
    known, remaining = parser.parse_known_args()
    if known.report:
        print_report()
        sys.exit(0)
    unittest.main(argv=[sys.argv[0], *remaining])
