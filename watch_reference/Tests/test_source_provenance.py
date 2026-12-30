#!/usr/bin/env python3
"""Synthetic Watch source provenance and three-way conservative filter tests.

Compiles production Swift files (Reference.swift, HealthReader.swift, Relay.swift,
WorkoutWire.swift, PhoneBridge.swift, plus a loopback-enabled temporary copy of
Pairing.swift) against an isolated synthetic HealthKit module in a unique temporary
directory. Uses Python 3 standard library + swiftc + macOS openssl only.

No real devices, HealthKit stores, participant files, external transfers, signing,
or paid services are accessed. Every temporary directory is unique and cleaned up
by its owner.
"""

import argparse
import hashlib
import json
import pathlib
import platform
import re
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
PHONE = ("Reference", "HealthReader", "Relay", "WorkoutWire", "PhoneBridge", "WebRelay")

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
    """Return the 42 baseline synthetic Swift metadata fixtures across English and Chinese locales."""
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


def build_false_exclusion_fixtures():
    """Return 20 NEW synthetic fixtures quantifying false exclusions vs veto-only leaks."""
    items = [
        # --- A. Complete genuine Watch HR controls (4 fixtures) ---
        _fx(
            "ctrl_watch_en_series10",
            "complete_watch_control",
            "complete_watch_control",
            "apple_sdk_documented",
            1000,
            "Jordan's Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,8",
            bpm="67.5",
            device=_watch_dev("Watch7,8", "Apple Watch", "11.2"),
            sensor_location=2,
        ),
        _fx(
            "ctrl_watch_zh_ultra2",
            "complete_watch_control",
            "complete_watch_control",
            "apple_sdk_documented",
            2000,
            "王芳的 Apple Watch Ultra 2",
            WATCH_BUNDLE_ZH,
            "Watch7,5",
            bpm="63",
            device=_watch_dev("Watch7,5", "王芳的手表", "11.2"),
        ),
        _fx(
            "ctrl_watch_zh_hant_se2",
            "complete_watch_control",
            "complete_watch_control",
            "apple_sdk_documented",
            3000,
            "陳先生的錶",
            WATCH_BUNDLE_TW,
            "Watch6,10",
            bpm="74",
            device=_watch_dev("Watch6,10", "陳先生的錶", "10.6"),
            user_entered="bool_false",
        ),
        _fx(
            "ctrl_watch_min_bpm_edge",
            "complete_watch_control",
            "complete_watch_control",
            "apple_sdk_documented",
            4000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="0.5",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
        ),
        # --- B. Plausible incomplete / alternate-bundle Watch HR cases (11 fixtures) ---
        _fx(
            "fe_watch_native_heartrate_app_en",
            "plausible_watch_incomplete",
            "plausible_watch_incomplete",
            "observed_convention_unverified",
            10000,
            "Heart Rate",
            "com.apple.HeartRate",
            "Watch7,1",
            bpm="70",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
        ),
        _fx(
            "fe_watch_native_heartrate_app_zh",
            "plausible_watch_incomplete",
            "plausible_watch_incomplete",
            "observed_convention_unverified",
            11000,
            "心率",
            "com.apple.HeartRate",
            "Watch7,5",
            bpm="71",
            device=_watch_dev("Watch7,5", "我的手表", "11.1"),
        ),
        _fx(
            "fe_watch_workout_app_sessiontracker",
            "plausible_watch_incomplete",
            "plausible_watch_incomplete",
            "observed_convention_unverified",
            12000,
            "体能训练",
            "com.apple.SessionTrackerApp",
            "Watch7,4",
            bpm="112",
            device=_watch_dev("Watch7,4", "Apple Watch", "11.0"),
            motion_context=2,
        ),
        _fx(
            "fe_watch_mindfulness_breathe_app",
            "plausible_watch_incomplete",
            "plausible_watch_incomplete",
            "observed_convention_unverified",
            13000,
            "正念",
            "com.apple.DeepBreathing",
            "Watch7,1",
            bpm="62",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
        ),
        _fx(
            "fe_watch_background_missing_device",
            "plausible_watch_incomplete",
            "plausible_watch_incomplete",
            "apple_sdk_documented",
            14000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="69",
        ),
        _fx(
            "fe_watch_partial_device_missing_manufacturer",
            "plausible_watch_incomplete",
            "plausible_watch_incomplete",
            "apple_sdk_documented",
            15000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="70.5",
            device=_dev("Apple Watch", None, "Watch", "Watch7,1"),
        ),
        _fx(
            "fe_watch_partial_device_missing_hw_version",
            "plausible_watch_incomplete",
            "plausible_watch_incomplete",
            "apple_sdk_documented",
            16000,
            "张伟的 Apple Watch",
            WATCH_BUNDLE_ZH,
            "Watch7,5",
            bpm="71.5",
            device=_dev("我的手表", "Apple Inc.", "Watch", None),
        ),
        _fx(
            "fe_watch_sensor_location_other",
            "plausible_watch_incomplete",
            "plausible_watch_incomplete",
            "apple_sdk_documented",
            17000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="72",
            device=_watch_dev("Watch7,1", "Apple Watch", "11.0"),
            sensor_location=0,
        ),
        _fx(
            "fe_watch_migrated_older_nil_product",
            "plausible_watch_incomplete",
            "plausible_watch_incomplete",
            "apple_sdk_documented",
            18000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            None,
            bpm="73",
            device=_watch_dev("Watch5,1", "Apple Watch", "7.0"),
        ),
        _fx(
            "fe_watch_lowercase_product_prose",
            "plausible_watch_incomplete",
            "plausible_watch_incomplete",
            "apple_sdk_documented",
            19000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "watch2,4",
            bpm="74",
            device=_watch_dev("Watch2,4", "Apple Watch", "8.0"),
        ),
        _fx(
            "fe_watch_hw_upgrade_mismatch",
            "plausible_watch_incomplete",
            "plausible_watch_incomplete",
            "observed_convention_unverified",
            20000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="75",
            device=_watch_dev("Watch6,1", "Apple Watch", "11.0"),
        ),
        # --- C. Sparse / unverified Apple-origin non-Watch leak fixtures (5 fixtures) ---
        _fx(
            "leak_apple_unknown_app_on_watch_no_device",
            "veto_leak_risk",
            "veto_leak_risk",
            "apple_sdk_documented",
            30000,
            "Internal Tool",
            "com.apple.SomeInternalTool",
            "Watch7,1",
            bpm="80",
        ),
        _fx(
            "leak_apple_health_daemon_ble_missing_device",
            "veto_leak_risk",
            "veto_leak_risk",
            "apple_sdk_documented",
            31000,
            "Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="81",
        ),
        _fx(
            "leak_apple_fitness_watch_product_no_device",
            "veto_leak_risk",
            "veto_leak_risk",
            "apple_sdk_documented",
            32000,
            "健身",
            "com.apple.Fitness",
            "Watch7,1",
            bpm="82",
        ),
        _fx(
            "leak_apple_workflow_shortcuts_legacy_bundle",
            "veto_leak_risk",
            "veto_leak_risk",
            "observed_convention_unverified",
            33000,
            "快捷指令",
            "com.apple.WorkflowUI",
            "Watch7,1",
            bpm="83",
        ),
        _fx(
            "leak_apple_partial_device_ble_name_only",
            "veto_leak_risk",
            "veto_leak_risk",
            "apple_sdk_documented",
            34000,
            "Alex's Apple Watch",
            WATCH_BUNDLE_EN,
            "Watch7,1",
            bpm="84",
            device=_dev("Polar H10", None, None, None, local_id="CB-UUID-9999"),
        ),
    ]
    assert len(items) == 20, f"Expected 20 false-exclusion fixtures, got {len(items)}"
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


def build_fake_hk_module(work_dir, stub_path=None, mod_name="hkmod"):
    mod = work_dir / mod_name
    mod.mkdir(exist_ok=True)
    stub_path = stub_path or (SOURCE_DIR / "HealthKit.swift")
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
            str(stub_path),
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
    """Compile production Swift files (or temp patched copies for mutation checks)."""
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


def run_desk(binary, fixtures_path, work_dir, locale="en_US", wrong_pin=False):
    receiver = StdlibLoopbackReceiver(work_dir)
    try:
        cmd = [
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
        ]
        if wrong_pin:
            cmd.append("--wrong-pin")
        proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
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
        cls._tmp = tempfile.TemporaryDirectory(prefix="watch_source_threeway_")
        cls.work = pathlib.Path(cls._tmp.name)
        cls.fixtures = build_fixtures()
        cls.fixtures_path = cls.work / "fixtures.json"
        cls.fixtures_path.write_text(json.dumps(cls.fixtures, ensure_ascii=False, indent=2))
        cls.fe_fixtures = build_false_exclusion_fixtures()
        cls.fe_fixtures_path = cls.work / "false_exclusion_fixtures.json"
        cls.fe_fixtures_path.write_text(json.dumps(cls.fe_fixtures, ensure_ascii=False, indent=2))
        cls.hk_mod = build_fake_hk_module(cls.work)
        cls.binary = build_source_binary(cls.work, cls.hk_mod, name="prod")
        cls.en_eval = run_eval(cls.binary, cls.fixtures_path, locale="en_US")
        cls.fe_eval = run_eval(cls.binary, cls.fe_fixtures_path, locale="en_US")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _by_id(self, report=None):
        report = report or self.en_eval
        return {item["id"]: item for item in report["fixtures"]}

    def test_production_three_way_desk_and_csv_parity_42_fixtures(self):
        """Production Desk and CSV both enforce the three-way rule and keep unknown/excluded out."""
        desk = run_desk(self.binary, self.fixtures_path, self.work, locale="en_US")
        by_id = self._by_id()

        expected_watch_ids = [
            f["id"] for f in self.fixtures if f["ground_truth"] == "verified_watch"
        ]
        csv_accepted_ids = [f["id"] for f in self.en_eval["fixtures"] if f["csv_accepted"]]
        frame_accepted_ids = [f["id"] for f in self.en_eval["fixtures"] if f["desk_frame_accepted"]]
        desk_received_ids = [
            desk["stamp_to_id"][frame["timestamp_utc"]] for frame in desk["received_frames"]
        ]

        # Only the 6 eligible Watch-attributed readings enter CSV or Desk exports
        self.assertEqual(csv_accepted_ids, expected_watch_ids)
        self.assertEqual(frame_accepted_ids, expected_watch_ids)
        self.assertEqual(desk_received_ids, expected_watch_ids)

        # Desk skips the 36 non-eligible in-window fixtures + 1 pre-start Watch sample
        self.assertEqual(desk["sent"], 6)
        self.assertEqual(desk["skipped"], 37)
        self.assertEqual(desk["post_stop_sent"], 6)
        self.assertFalse(desk["post_stop_active"])

        # CSV and Desk aggregate exclusion summaries match identically (26 excluded, 10 unknown)
        csv_ex = self.en_eval["batch_csv_exclusions"]
        desk_ex = desk["exclusions"]
        self.assertEqual(csv_ex, desk_ex)
        self.assertEqual(csv_ex["excluded"], 26)
        self.assertEqual(csv_ex["unknown"], 10)
        self.assertEqual(csv_ex["total"], 36)
        self.assertEqual(self.en_eval["batch_csv_rows"], 6)

        # Unknown and excluded readings must not shrink CSV longestGap (only timestamps 1s..6s in 120s window)
        self.assertAlmostEqual(self.en_eval["batch_csv_longest_gap"], 114.0, places=3)

        # Verify every ground-truth category matches expected three-way verdict
        negative_gts = {"manual_entry", "apple_non_sensor_app", "third_party_app", "other_device", "invalid_bpm"}
        for f in self.en_eval["fixtures"]:
            gt = f["ground_truth"]
            prod = f["production"]
            if gt == "verified_watch":
                self.assertEqual(prod["verdict"], "accept", f["id"])
                self.assertTrue(f["csv_accepted"], f["id"])
                self.assertTrue(f["desk_frame_accepted"], f["id"])
            elif gt in negative_gts:
                self.assertEqual(prod["verdict"], "reject", f["id"])
                self.assertFalse(f["csv_accepted"], f["id"])
                self.assertFalse(f["desk_frame_accepted"], f["id"])
            elif gt == "missing_or_ambiguous":
                self.assertEqual(prod["verdict"], "ambiguous", f["id"])
                self.assertFalse(f["csv_accepted"], f["id"])
                self.assertFalse(f["desk_frame_accepted"], f["id"])

        # Verify CSV strips trailing ".0" while Desk JSON preserves Double
        self.assertEqual(
            by_id["watch_upper_bpm_boundary_300"]["csv_row"],
            "2026-01-02T03:04:06.000Z,300",
        )
        self.assertEqual(
            by_id["watch_upper_bpm_boundary_300"]["desk_frame"],
            '{"timestamp_utc":"2026-01-02T03:04:06.000Z","bpm":300.0}\n',
        )

    def test_aggregate_exclusion_reasons_non_identifying_and_non_certain(self):
        """Aggregate exclusion labels contain no identifying metadata and make no sensor-certainty claim."""
        desk = run_desk(self.binary, self.fixtures_path, self.work, locale="en_US")
        fe_desk = run_desk(self.binary, self.fe_fixtures_path, self.work, locale="en_US")

        all_lines = (
            self.en_eval["batch_csv_exclusions"]["lines"]
            + desk["exclusions"]["lines"]
            + self.fe_eval["batch_csv_exclusions"]["lines"]
            + fe_desk["exclusions"]["lines"]
        )
        self.assertTrue(all_lines)

        # Collect identifying tokens from every synthetic fixture
        identifying_tokens = set()
        for fx in self.fixtures + self.fe_fixtures:
            for val in (fx["source_name"], fx["bundle_id"], fx["product_type"]):
                if val and len(val) >= 3 and val.lower() not in ("watch", "apple", "apple watch"):
                    identifying_tokens.add(val)
            if fx["device"]:
                for k in ("name", "manufacturer", "hardware_version", "local_identifier"):
                    val = fx["device"].get(k)
                    if val and len(val) >= 3 and val.lower() not in ("watch", "apple", "apple watch"):
                        identifying_tokens.add(val)

        certainty_terms = ("guaranteed", "proven", "certainty", "verified optical", "confirmed watch sensor")
        for line in all_lines:
            self.assertRegex(line, r"^[A-Za-z][A-Za-z -]+: [1-9][0-9]*$")
            low = line.lower()
            for term in certainty_terms:
                self.assertNotIn(term, low, f"Certainty claim in line: {line!r}")
            for token in identifying_tokens:
                self.assertNotIn(token, line, f"Identifying token {token!r} leaked in {line!r}")
            self.assertNotIn("com.apple.", line)
            self.assertNotIn("2026-", line)

        # Also check WatchReference.swift UI copy avoids claiming sensor certainty
        ui_text = (ROOT / "WatchReference.swift").read_text()
        self.assertIn("do not guarantee", ui_text)
        self.assertIn("eligible Watch-attributed", ui_text)
        self.assertNotIn("verified optical", ui_text.lower())

    def test_false_exclusion_comparison_vs_veto_only_20_new_fixtures(self):
        """Quantify false exclusions of three-way conservative vs leakage of veto-only on 20 new fixtures."""
        fe_desk = run_desk(self.binary, self.fe_fixtures_path, self.work, locale="en_US")
        by_id = self._by_id(self.fe_eval)

        controls = [f for f in self.fe_eval["fixtures"] if f["ground_truth"] == "complete_watch_control"]
        incomplete = [f for f in self.fe_eval["fixtures"] if f["ground_truth"] == "plausible_watch_incomplete"]
        leaks = [f for f in self.fe_eval["fixtures"] if f["ground_truth"] == "veto_leak_risk"]

        # 1. Complete genuine Watch controls: 0/4 false exclusions in both three-way and veto-only
        self.assertEqual(len(controls), 4)
        self.assertEqual(sum(1 for f in controls if f["production"]["verdict"] == "accept"), 4)
        self.assertEqual(sum(1 for f in controls if f["veto_only"]["verdict"] == "accept"), 4)
        desk_ids = [fe_desk["stamp_to_id"][r["timestamp_utc"]] for r in fe_desk["received_frames"]]
        self.assertEqual(desk_ids, [f["id"] for f in controls])

        # 2. Plausible incomplete / alternate-bundle Watch HR (11 fixtures): quantify false-exclusion delta
        self.assertEqual(len(incomplete), 11)
        threeway_excluded_as_unknown = [f for f in incomplete if f["production"]["verdict"] == "ambiguous"]
        veto_accepted_incomplete = [f for f in incomplete if f["veto_only"]["verdict"] == "accept"]
        veto_rejected_incomplete = [f for f in incomplete if f["veto_only"]["verdict"] == "reject"]

        self.assertEqual(len(threeway_excluded_as_unknown), 11)
        self.assertEqual(len(veto_accepted_incomplete), 9)
        self.assertEqual(len(veto_rejected_incomplete), 2)  # nil productType & lowercase watch2,4

        # Verify breakdown by aggregate unknown reason on the 11 plausible incomplete cases
        reason_counts = {}
        for f in threeway_excluded_as_unknown:
            r = f["production"]["reason"]
            reason_counts[r] = reason_counts.get(r, 0) + 1
        self.assertEqual(
            reason_counts,
            {
                "unverifiedAppleSource": 4,
                "missingOrPartialDevice": 3,
                "uncertainMetadata": 3,
                "missingSourceOrProduct": 1,
            },
        )

        # 3. Sparse / unverified Apple-origin non-Watch leak fixtures (5 fixtures)
        self.assertEqual(len(leaks), 5)
        threeway_leaked = [f for f in leaks if f["production"]["verdict"] == "accept"]
        veto_leaked = [f for f in leaks if f["veto_only"]["verdict"] == "accept"]
        self.assertEqual(len(threeway_leaked), 0)
        self.assertEqual(len(veto_leaked), 5)
        self.assertEqual(
            by_id["leak_apple_partial_device_ble_name_only"]["production"],
            {"verdict": "ambiguous", "reason": "missingOrPartialDevice"},
        )
        self.assertEqual(
            by_id["leak_apple_partial_device_ble_name_only"]["veto_only"]["verdict"],
            "accept",
        )

        # Desk and CSV exclusion summaries match on the 20-fixture set (0 excluded, 16 unknown)
        self.assertEqual(self.fe_eval["batch_csv_exclusions"], fe_desk["exclusions"])
        self.assertEqual(fe_desk["exclusions"]["excluded"], 0)
        self.assertEqual(fe_desk["exclusions"]["unknown"], 16)

    def test_locale_invariance_english_and_chinese(self):
        """CSV bytes, Desk JSON frames, and aggregate exclusion reasons stay identical across 8 locales."""
        baseline_csv = self.en_eval["batch_csv_text"]
        baseline_ex = self.en_eval["batch_csv_exclusions"]
        baseline_verdicts = {
            f["id"]: (
                f["csv_accepted"],
                f["csv_row"],
                f["desk_frame"],
                f["production"],
                f["veto_only"],
            )
            for f in self.en_eval["fixtures"]
        }

        observed_calendars = {}
        for locale in LOCALES:
            rep = run_eval(self.binary, self.fixtures_path, locale=locale)
            observed_calendars[locale] = rep["calendar"]
            self.assertEqual(rep["batch_csv_text"], baseline_csv, f"CSV drift in {locale}")
            self.assertEqual(rep["batch_csv_exclusions"], baseline_ex, f"Exclusions drift in {locale}")
            for f in rep["fixtures"]:
                cur = (
                    f["csv_accepted"],
                    f["csv_row"],
                    f["desk_frame"],
                    f["production"],
                    f["veto_only"],
                )
                self.assertEqual(cur, baseline_verdicts[f["id"]], f"Drift on {f['id']} in {locale}")

        self.assertEqual(observed_calendars["zh_Hant_TW@calendar=roc"], "roc")
        self.assertEqual(observed_calendars["zh_Hans_CN@calendar=chinese"], "chinese")

        en_desk = run_desk(self.binary, self.fixtures_path, self.work, locale="en_US")
        en_ids = [en_desk["stamp_to_id"][r["timestamp_utc"]] for r in en_desk["received_frames"]]
        for zh_loc in ("zh_Hans_CN", "zh_Hant_TW@calendar=roc"):
            zh_desk = run_desk(self.binary, self.fixtures_path, self.work, locale=zh_loc)
            zh_ids = [zh_desk["stamp_to_id"][r["timestamp_utc"]] for r in zh_desk["received_frames"]]
            self.assertEqual(zh_ids, en_ids, f"Desk relay mismatch in {zh_loc}")
            self.assertEqual(zh_desk["exclusions"], en_desk["exclusions"])
            for raw in zh_desk["raw_frames"]:
                self.assertTrue(raw.isascii(), f"Non-ASCII Desk JSON in {zh_loc}: {raw!r}")

        # Control: NaiveLocalizedName breaks on renamed Traditional Chinese Watch & Chinese spoof app
        by_id = self._by_id()
        self.assertEqual(by_id["watch_zh_hant_custom_name"]["naive_localized_name"]["verdict"], "reject")
        self.assertEqual(by_id["app_spoof_name_and_device_zh"]["naive_localized_name"]["verdict"], "accept")

    def test_offline_relay_wrong_pin_and_harness_compatibility(self):
        """Offline relay checks: wrong TLS pin rejected, Desk/Phone/Gate harnesses build and pass."""
        # 1. Wrong TLS pin must fail handshake and never open HealthKit stream
        wrong = run_desk(self.binary, self.fixtures_path, self.work, locale="en_US", wrong_pin=True)
        self.assertFalse(wrong["active"])
        self.assertEqual(wrong["sent"], 0)
        self.assertFalse(wrong["stream_opened"])
        self.assertEqual(wrong["received_frames"], [])

        # 2. Tests/Desk/HealthKit.swift + Tests/Desk/main.swift compile cleanly with current production files
        desk_hk_mod = build_fake_hk_module(
            self.work, stub_path=HERE / "Desk/HealthKit.swift", mod_name="desk_hkmod"
        )
        desk_folder = self.work / "desk_compat"
        desk_folder.mkdir(exist_ok=True)
        pairing = swap_once(
            (ROOT / "Pairing.swift").read_text(),
            "octets[0] == 10 ||",
            'host == "127.0.0.1" || octets[0] == 10 ||',
        )
        (desk_folder / "Pairing.swift").write_text(pairing)
        subprocess.run(
            [
                "swiftc",
                "-swift-version",
                "5",
                "-suppress-warnings",
                *(str(ROOT / f"{n}.swift") for n in PHONE),
                str(desk_folder / "Pairing.swift"),
                str(HERE / "Desk/main.swift"),
                "-I",
                str(desk_hk_mod),
                "-L",
                str(desk_hk_mod),
                "-lHealthKit",
                "-Xlinker",
                "-rpath",
                "-Xlinker",
                str(desk_hk_mod),
                *sdk_flags(),
                "-o",
                str(desk_folder / "desk_bin"),
            ],
            check=True,
        )

        # 3. Verify all 9 SEEDED patch patterns in Tests/desk.py still match Relay.swift exactly once
        relay_text = (ROOT / "Relay.swift").read_text()
        desk_py_text = (HERE / "desk.py").read_text()
        seeded_targets = [
            "guard !Task.isCancelled else { return }\n            let store = HKHealthStore()",
            "guard !Task.isCancelled, connection === client else { return }\n            do {",
            'guard web != nil || now.timeIntervalSince(lastResponse) < 20 else {\n                        stop("Connection timed out. Pair again."); return\n                    }',
            "guard !Task.isCancelled, connection === client else { return }\n                    let now = Date()",
            "guard reading.start >= start, reading.start <= now,",
            'guard now < deadline else { stop("15-minute session ended."); return }',
            "connection?.forceCancel()",
            'if !Task.isCancelled, connection === client { stop("Health stream unavailable.") }',
        ]
        for pattern in seeded_targets:
            self.assertEqual(relay_text.count(pattern), 1, f"desk.py SEEDED mismatch: {pattern!r}")
        self.assertIn("SEEDED =", desk_py_text)

        # 4. Real Mac Catalyst SDK build of Phone harness (Reference + HealthReader + Relay + WorkoutWire + PhoneBridge)
        phone_bin = desk_folder / "phone_catalyst"
        subprocess.run(
            [
                "swiftc",
                "-swift-version",
                "5",
                "-suppress-warnings",
                *(str(ROOT / f"{n}.swift") for n in PHONE),
                str(desk_folder / "Pairing.swift"),
                str(HERE / "Phone/main.swift"),
                *sdk_flags(),
                "-o",
                str(phone_bin),
            ],
            check=True,
        )

        # 5. Walk WorkoutGate stress (200 seeds offline, zero defects)
        gate_bin = desk_folder / "gate_bin"
        subprocess.run(
            [
                "swiftc",
                "-swift-version",
                "5",
                "-O",
                str(ROOT / "WorkoutWire.swift"),
                str(HERE / "Gate/main.swift"),
                "-o",
                str(gate_bin),
            ],
            check=True,
        )
        gate_out = json.loads(subprocess.check_output([str(gate_bin), "0", "200"], text=True))
        total_defects = sum(sum(arm["defects"].values()) for arm in gate_out.values())
        self.assertEqual(total_defects, 0, f"WorkoutGate stress defects: {gate_out}")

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

        for k in ("bool_true", "nsnumber_true", "nsnumber_1"):
            self.assertTrue(cases[k]["direct"]["as_bool_true"], k)
            self.assertTrue(cases[k]["xpc_roundtrip"]["as_bool_true"], k)
            self.assertTrue(cases[k]["direct"]["as_nsnumber_bool_true"], k)
            self.assertTrue(cases[k]["xpc_roundtrip"]["as_nsnumber_bool_true"], k)

        self.assertFalse(cases["nsnumber_2"]["direct"]["as_bool_true"])
        self.assertFalse(cases["nsnumber_2"]["xpc_roundtrip"]["as_bool_true"])
        self.assertTrue(cases["nsnumber_2"]["direct"]["as_nsnumber_bool_true"])
        self.assertTrue(cases["nsnumber_2"]["xpc_roundtrip"]["as_nsnumber_bool_true"])

        self.assertFalse(cases["swift_int_1"]["direct"]["as_bool_true"])
        self.assertTrue(cases["swift_int_1"]["xpc_roundtrip"]["as_bool_true"])
        self.assertTrue(cases["swift_int_1"]["direct"]["as_nsnumber_bool_true"])

        for k in ("bool_false", "nsnumber_0", "swift_int_0", "absent"):
            self.assertFalse(cases[k]["direct"]["as_bool_true"], k)
            self.assertFalse(cases[k]["xpc_roundtrip"]["as_nsnumber_bool_true"], k)

        self.assertEqual(data["watch_device"]["name"], "张伟的 Apple Watch")
        self.assertEqual(data["watch_device"]["manufacturer"], "Apple Inc.")
        self.assertEqual(data["ble_device"]["name"], "迈金心率臂带")
        self.assertEqual(data["ble_device"]["local_identifier"], "CB-UUID-0002")

    def test_seeded_production_mutations_are_caught(self):
        """Verify 6 seeded regressions in temporary production file copies are caught."""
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
        self.assertNotEqual(en_m1["batch_csv_text"], roc_m1["batch_csv_text"])

        # 2. Drop HKDevice contradiction & completeness checks in Reference.swift -> BLE armband leaks into CSV
        m2_bin = build_source_binary(
            self.work,
            self.hk_mod,
            name="mut_drop_device",
            patches={
                "Reference": lambda t: swap_once(
                    swap_once(
                        t,
                        '        if let device {\n'
                        '            if let mfg = device.manufacturer, mfg != "Apple Inc." {\n'
                        '                return .excluded(.otherDeviceOrSensor)\n'
                        '            }\n'
                        '            if let model = device.model, model != "Watch" {\n'
                        '                return .excluded(.otherDeviceOrSensor)\n'
                        '            }\n'
                        '            if let hardware = device.hardware, !Self.matchesWatchModel(hardware) {\n'
                        '                return .excluded(.otherDeviceOrSensor)\n'
                        '            }\n'
                        '        }',
                        "        // mutated: skipped device contradiction veto",
                    ),
                    '        guard let device,\n'
                    '              device.manufacturer == "Apple Inc.",\n'
                    '              device.model == "Watch",\n'
                    '              let hardware = device.hardware,\n'
                    '              Self.matchesWatchModel(hardware)\n'
                    '        else {\n'
                    '            return .unknown(.missingOrPartialDevice)\n'
                    '        }\n\n'
                    '        if hardware != product { return .unknown(.uncertainMetadata) }',
                    "        // mutated: skipped device requirement",
                )
            },
        )
        m2_by_id = self._by_id(run_eval(m2_bin, self.fixtures_path, locale="en_US"))
        self.assertTrue(m2_by_id["ble_armband_paired_to_watch_zh"]["csv_accepted"])

        # 3. Drop sensorLocation check in Reference.swift -> chest-only sample no longer excluded
        m3_bin = build_source_binary(
            self.work,
            self.hk_mod,
            name="mut_drop_sensor_loc",
            patches={
                "Reference": lambda t: swap_once(
                    t,
                    "        if let loc = sensorLocation, loc != 2 && loc != 0 {\n"
                    "            return .excluded(.otherDeviceOrSensor)\n"
                    "        }",
                    "        // mutated: skipped sensor location veto",
                )
            },
        )
        m3_by_id = self._by_id(run_eval(m3_bin, self.fixtures_path, locale="en_US"))
        self.assertNotEqual(
            m3_by_id["ble_chest_strap_no_device_only_sensor_loc"]["production"]["verdict"],
            "reject",
        )

        # 4. Downgrade NSNumber.boolValue to as? Bool in HealthReader.swift -> Int(1) escapes excluded
        m4_bin = build_source_binary(
            self.work,
            self.hk_mod,
            name="mut_as_bool",
            patches={
                "HealthReader": lambda t: swap_once(
                    t,
                    "        let rawManual = sample.metadata?[HKMetadataKeyWasUserEntered]\n"
                    "        let manual = (rawManual as? NSNumber)?.boolValue ?? (rawManual as? Bool) ?? false",
                    "        let manual = sample.metadata?[HKMetadataKeyWasUserEntered] as? Bool == true",
                )
            },
        )
        m4_by_id = self._by_id(run_eval(m4_bin, self.fixtures_path, locale="en_US"))
        self.assertNotEqual(
            m4_by_id["manual_watch_swift_int_1"]["production"]["verdict"],
            "reject",
        )

        # 5. Drop non-sensor Apple bundle check in Reference.swift -> Shortcuts escapes excluded
        m5_bin = build_source_binary(
            self.work,
            self.hk_mod,
            name="mut_drop_apple_bundle",
            patches={
                "Reference": lambda t: swap_once(
                    t,
                    "        if Self.isNonSensorAppleBundle(bundle) { return .excluded(.nonWatchSource) }",
                    "        // mutated: skipped non-sensor Apple bundle veto",
                )
            },
        )
        m5_by_id = self._by_id(run_eval(m5_bin, self.fixtures_path, locale="en_US"))
        self.assertNotEqual(
            m5_by_id["shortcuts_watch_zh_unflagged"]["production"]["verdict"],
            "reject",
        )

        # 6. Collapse unknown(.missingOrPartialDevice) into .eligible in Reference.swift -> sparse BLE leaks
        m6_bin = build_source_binary(
            self.work,
            self.hk_mod,
            name="mut_collapse_unknown",
            patches={
                "Reference": lambda t: swap_once(
                    t,
                    "            return .unknown(.missingOrPartialDevice)",
                    "            return .eligible",
                )
            },
        )
        m6_fe = self._by_id(run_eval(m6_bin, self.fe_fixtures_path, locale="en_US"))
        self.assertTrue(m6_fe["leak_apple_partial_device_ble_name_only"]["csv_accepted"])


def print_report():
    fixtures = build_fixtures()
    fe_fixtures = build_false_exclusion_fixtures()
    with tempfile.TemporaryDirectory(prefix="watch_source_report_") as td:
        work = pathlib.Path(td)
        fpath = work / "fixtures.json"
        fe_path = work / "fe_fixtures.json"
        fpath.write_text(json.dumps(fixtures, ensure_ascii=False, indent=2))
        fe_path.write_text(json.dumps(fe_fixtures, ensure_ascii=False, indent=2))
        mod = build_fake_hk_module(work)
        binary = build_source_binary(work, mod, name="report")
        rep = run_eval(binary, fpath, locale="en_US")
        fe_rep = run_eval(binary, fe_path, locale="en_US")

    classifiers = [
        ("production", "Production (Three-Way)"),
        ("veto_only", "Veto-Only"),
        ("legacy_v1", "Legacy v1 (1b9a41d)"),
        ("closest_alternative", "ClosestAlt (HKDevice)"),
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
    print("### 42-fixture baseline comparison")
    print("| Ground-truth category | " + " | ".join(label for _, label in classifiers) + " |")
    print("|---|" + "|".join("---" for _ in classifiers) + "|")
    for gt, title in groups:
        subset = [f for f in rep["fixtures"] if f["ground_truth"] == gt]
        cells = []
        for key, _ in classifiers:
            acc = sum(1 for f in subset if f[key]["verdict"] == "accept")
            amb = sum(1 for f in subset if f[key]["verdict"] == "ambiguous")
            rej = sum(1 for f in subset if f[key]["verdict"] == "reject")
            cells.append(f"{acc} acc / {amb} unk / {rej} rej" if amb else f"{acc} acc / {rej} rej")
        print(f"| {title} | " + " | ".join(cells) + " |")

    print("\n### 20-fixture false-exclusion vs veto-only comparison")
    fe_groups = [
        ("complete_watch_control", "Complete Watch HR controls (4)"),
        ("plausible_watch_incomplete", "Plausible incomplete/alt-bundle Watch HR (11)"),
        ("veto_leak_risk", "Sparse/unverified Apple-origin leak cases (5)"),
    ]
    print("| New fixture category | Production (Three-Way) | Veto-Only | Delta (Three-Way vs Veto-Only) |")
    print("|---|---|---|---|")
    for gt, title in fe_groups:
        subset = [f for f in fe_rep["fixtures"] if f["ground_truth"] == gt]
        p_acc = sum(1 for f in subset if f["production"]["verdict"] == "accept")
        p_unk = sum(1 for f in subset if f["production"]["verdict"] == "ambiguous")
        p_rej = sum(1 for f in subset if f["production"]["verdict"] == "reject")
        v_acc = sum(1 for f in subset if f["veto_only"]["verdict"] == "accept")
        v_rej = sum(1 for f in subset if f["veto_only"]["verdict"] == "reject")
        delta = v_acc - p_acc
        print(
            f"| {title} | {p_acc} acc / {p_unk} unk / {p_rej} rej | {v_acc} acc / {v_rej} rej | {delta:+d} accepted by Veto-Only |"
        )

    print("\n### Aggregate non-identifying exclusion lines (42-fixture batch)")
    for line in rep["batch_csv_exclusions"]["lines"]:
        print(f"- {line}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--report", action="store_true")
    known, remaining = parser.parse_known_args()
    if known.report:
        print_report()
        sys.exit(0)
    unittest.main(argv=[sys.argv[0], *remaining])
