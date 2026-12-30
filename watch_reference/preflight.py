#!/usr/bin/env python3
"""Read-only offline preflight for WatchReference Xcode project and MacBook SDKs.

Checks:
1. Project consistency (target membership, single-target watchOS structure,
   bundle ID and companion pairing, minimal HealthKit entitlements, Info.plist
   usage descriptions and background modes, embedded Watch copy phase and target
   dependency, shared schemes, and Swift syntax).
2. Local MacBook toolchain and SDK availability (active developer directory,
   Xcode version, iOS/watchOS device and simulator SDKs, simulator runtimes).

Never modifies files, accounts, Xcode settings, simulators, or connected devices,
and makes no network requests.
"""

import argparse
import json
import pathlib
import plistlib
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

EXPECTED_IOS_SOURCES = {
    "WatchReference.swift",
    "Reference.swift",
    "HealthReader.swift",
    "Relay.swift",
    "Pairing.swift",
    "WorkoutWire.swift",
    "PhoneBridge.swift",
    "WebRelay.swift",
}
EXPECTED_WATCH_SOURCES = {
    "WorkoutWire.swift",
    "Watch/IndoorWalk.swift",
}
REQUIRED_CONFIGS = ("Debug", "Release")
PLACEHOLDER_BUNDLE_ID = "org.example.WatchReference"
MIN_XCODE = (16, 0)
MIN_IOS = (17, 0)
MIN_WATCHOS = (10, 0)
BUNDLE_ID_RE = re.compile(r"^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
VAR_RE = re.compile(r"\$\(([A-Za-z0-9_]+)\)")


def default_runner(cmd):
    """Run a read-only local command and return (returncode, stdout, stderr)."""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError:
        return 127, "", f"command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"timed out: {' '.join(cmd)}"


def _parse_version(text):
    parts = [int(p) for p in re.findall(r"\d+", str(text or ""))[:2]]
    if not parts:
        return None
    return (parts[0], parts[1] if len(parts) > 1 else 0)


def _expand(value, settings):
    if not isinstance(value, str):
        return value
    current = value
    for _ in range(5):
        updated = VAR_RE.sub(lambda m: str(settings.get(m.group(1), m.group(0))), current)
        if updated == current:
            break
        current = updated
    return current


def _read_pbxproj(pbxproj_path, runner):
    rc, out, err = runner(["plutil", "-convert", "json", "-o", "-", str(pbxproj_path)])
    if rc != 0:
        raise ValueError(f"plutil failed on {pbxproj_path.name}: {(err or out).strip()}")
    return json.loads(out)


def _read_plist(path):
    with path.open("rb") as fh:
        return plistlib.load(fh)


def _config_map(objects, config_list_id):
    config_list = objects.get(config_list_id)
    if not config_list or config_list.get("isa") != "XCConfigurationList":
        return {}
    result = {}
    for cfg_id in config_list.get("buildConfigurations", []):
        cfg = objects.get(cfg_id)
        if cfg and cfg.get("isa") == "XCBuildConfiguration" and "name" in cfg:
            result[cfg["name"]] = cfg.get("buildSettings", {})
    return result


def _phase_files(objects, phase, issues, label):
    paths = []
    seen = set()
    for build_file_id in phase.get("files", []):
        bf = objects.get(build_file_id)
        if not bf or bf.get("isa") != "PBXBuildFile":
            issues.append(f"{label}: missing PBXBuildFile {build_file_id}")
            continue
        file_ref_id = bf.get("fileRef")
        fr = objects.get(file_ref_id)
        if not fr or fr.get("isa") != "PBXFileReference":
            issues.append(f"{label}: missing PBXFileReference {file_ref_id}")
            continue
        path = fr.get("path")
        if not path:
            issues.append(f"{label}: PBXFileReference {file_ref_id} has no path")
            continue
        if path in seen:
            issues.append(f"{label}: duplicate build file {path}")
        seen.add(path)
        paths.append((path, bf, fr, file_ref_id))
    return paths


def _check_entitlements_file(root, rel_path, target_name, cfg_name, issues):
    if not rel_path:
        issues.append(f"{target_name} ({cfg_name}): missing CODE_SIGN_ENTITLEMENTS")
        return None
    full_path = root / rel_path
    if not full_path.is_file():
        issues.append(f"{target_name} ({cfg_name}): entitlements file missing on disk: {rel_path}")
        return None
    try:
        data = _read_plist(full_path)
    except Exception as exc:
        issues.append(f"{target_name} ({cfg_name}): invalid entitlements plist {rel_path}: {exc}")
        return None
    if not isinstance(data, dict):
        issues.append(f"{target_name} ({cfg_name}): entitlements root must be a dict: {rel_path}")
        return None
    expected = {"com.apple.developer.healthkit": True}
    if data != expected:
        issues.append(
            f"{target_name} ({cfg_name}): entitlements {rel_path} must be exactly "
            f"{expected}, found {data}"
        )
    return full_path.resolve()


def _check_scheme(scheme_path, expected_id, expected_product, expected_name, issues):
    if not scheme_path.is_file():
        issues.append(f"Missing shared scheme: {scheme_path.name}")
        return
    try:
        tree = ET.parse(scheme_path)
        xml_root = tree.getroot()
    except ET.ParseError as exc:
        issues.append(f"Invalid XML in {scheme_path.name}: {exc}")
        return
    if xml_root.tag != "Scheme":
        issues.append(f"{scheme_path.name}: root element must be <Scheme>")
        return

    build_refs = xml_root.findall("./BuildAction/BuildActionEntries/BuildActionEntry/BuildableReference")
    matched_build = [
        ref for ref in build_refs
        if ref.attrib.get("BlueprintIdentifier") == expected_id
        and ref.attrib.get("BuildableName") == expected_product
        and ref.attrib.get("BlueprintName") == expected_name
        and ref.attrib.get("ReferencedContainer") == "container:WatchReference.xcodeproj"
    ]
    if not matched_build:
        issues.append(
            f"{scheme_path.name}: BuildAction missing BuildableReference for "
            f"{expected_name} ({expected_id}, {expected_product})"
        )

    launch_runnable = xml_root.find("./LaunchAction/BuildableProductRunnable/BuildableReference")
    if launch_runnable is None:
        issues.append(f"{scheme_path.name}: LaunchAction missing BuildableProductRunnable/BuildableReference")
    else:
        if (
            launch_runnable.attrib.get("BlueprintIdentifier") != expected_id
            or launch_runnable.attrib.get("BuildableName") != expected_product
            or launch_runnable.attrib.get("BlueprintName") != expected_name
            or launch_runnable.attrib.get("ReferencedContainer") != "container:WatchReference.xcodeproj"
        ):
            issues.append(
                f"{scheme_path.name}: LaunchAction BuildableReference mismatch for {expected_name}"
            )


def check_project(root, runner=default_runner, run_swift_parse=True):
    """Validate WatchReference.xcodeproj and companion watchOS configuration."""
    root = pathlib.Path(root)
    issues = []
    warnings = []
    facts = {}

    xcodeproj = root / "WatchReference.xcodeproj"
    pbxproj_path = xcodeproj / "project.pbxproj"
    if not pbxproj_path.is_file():
        issues.append(f"Missing project file: {pbxproj_path}")
        return {"ok": False, "issues": issues, "warnings": warnings, "facts": facts}

    try:
        pbx = _read_pbxproj(pbxproj_path, runner)
    except Exception as exc:
        issues.append(str(exc))
        return {"ok": False, "issues": issues, "warnings": warnings, "facts": facts}

    objects = pbx.get("objects", {})
    root_id = pbx.get("rootObject")
    project = objects.get(root_id)
    if not project or project.get("isa") != "PBXProject":
        issues.append("rootObject does not reference a valid PBXProject")
        return {"ok": False, "issues": issues, "warnings": warnings, "facts": facts}

    targets_by_name = {}
    target_ids_by_name = {}
    for tid in project.get("targets", []):
        target = objects.get(tid)
        if not target or target.get("isa") != "PBXNativeTarget":
            issues.append(f"Project target {tid} is not a valid PBXNativeTarget")
            continue
        name = target.get("name")
        if name in targets_by_name:
            issues.append(f"Duplicate target name: {name}")
        targets_by_name[name] = target
        target_ids_by_name[name] = tid

    if set(targets_by_name.keys()) != {"WatchReference", "IndoorWalk"}:
        issues.append(
            f"Expected targets WatchReference and IndoorWalk, found {sorted(targets_by_name.keys())}"
        )
        return {"ok": False, "issues": issues, "warnings": warnings, "facts": facts}

    ios_target = targets_by_name["WatchReference"]
    watch_target = targets_by_name["IndoorWalk"]
    ios_id = target_ids_by_name["WatchReference"]
    watch_id = target_ids_by_name["IndoorWalk"]

    for name, target in (("WatchReference", ios_target), ("IndoorWalk", watch_target)):
        if target.get("productType") != "com.apple.product-type.application":
            issues.append(
                f"{name}: expected single-target application productType "
                f"com.apple.product-type.application, found {target.get('productType')}"
            )

    # 1. Target membership & resource hygiene
    def _is_test_or_stub_path(rel_path):
        norm = str(rel_path or "").replace("\\", "/").lstrip("./")
        parts = [p for p in norm.split("/") if p]
        if not parts:
            return False
        if parts[0] == "Tests" or "Tests" in parts:
            return True
        base = parts[-1]
        if base in ("HealthKit.swift", "libHealthKit.dylib", "HealthKit.swiftmodule"):
            return True
        return False

    def inspect_target_phases(name, target, expected_sources):
        source_phases = []
        resource_phases = []
        copy_phases = []
        framework_phases = []
        for pid in target.get("buildPhases", []):
            phase = objects.get(pid)
            if not phase:
                issues.append(f"{name}: missing build phase {pid}")
                continue
            isa = phase.get("isa")
            if isa == "PBXSourcesBuildPhase":
                source_phases.append(phase)
            elif isa == "PBXResourcesBuildPhase":
                resource_phases.append(phase)
            elif isa == "PBXCopyFilesBuildPhase":
                copy_phases.append(phase)
            elif isa == "PBXFrameworksBuildPhase":
                framework_phases.append(phase)

        if len(source_phases) != 1:
            issues.append(f"{name}: expected 1 PBXSourcesBuildPhase, found {len(source_phases)}")
            actual_sources = []
        else:
            entries = _phase_files(objects, source_phases[0], issues, f"{name} sources")
            actual_sources = [p for p, _, _, _ in entries]
            if set(actual_sources) != expected_sources:
                missing = sorted(expected_sources - set(actual_sources))
                extra = sorted(set(actual_sources) - expected_sources)
                issues.append(
                    f"{name}: source membership mismatch (missing={missing}, extra={extra})"
                )
            for rel in actual_sources:
                if _is_test_or_stub_path(rel):
                    issues.append(
                        f"{name}: synthetic stub or test file {rel} must be excluded from production target"
                    )
                if not (root / rel).is_file():
                    issues.append(f"{name}: source file missing on disk: {rel}")

        for rp in resource_phases:
            for rel, _, _, _ in _phase_files(objects, rp, issues, f"{name} resources"):
                if rel.endswith("Info.plist") or rel.endswith(".entitlements"):
                    issues.append(f"{name}: {rel} must not be copied in PBXResourcesBuildPhase")
                if _is_test_or_stub_path(rel):
                    issues.append(
                        f"{name}: synthetic stub or test file {rel} must be excluded from PBXResourcesBuildPhase"
                    )

        for fp in framework_phases:
            for rel, _, _, _ in _phase_files(objects, fp, issues, f"{name} frameworks"):
                if _is_test_or_stub_path(rel):
                    issues.append(
                        f"{name}: synthetic stub or test binary {rel} must be excluded from PBXFrameworksBuildPhase"
                    )

        return actual_sources, copy_phases

    ios_sources, ios_copy_phases = inspect_target_phases(
        "WatchReference", ios_target, EXPECTED_IOS_SOURCES
    )
    watch_sources, _ = inspect_target_phases(
        "IndoorWalk", watch_target, EXPECTED_WATCH_SOURCES
    )
    facts["ios_sources"] = sorted(ios_sources)
    facts["watch_sources"] = sorted(watch_sources)

    for obj_id, obj in objects.items():
        if obj.get("isa") == "PBXFileReference":
            ref_path = obj.get("path", "")
            if _is_test_or_stub_path(ref_path):
                issues.append(
                    f"PBXFileReference {obj_id}: synthetic stub or test path {ref_path} must be excluded from production Xcode project"
                )

    # 2. Target dependencies and Embed Watch Content
    ios_deps = []
    for dep_id in ios_target.get("dependencies", []):
        dep = objects.get(dep_id)
        if not dep or dep.get("isa") != "PBXTargetDependency":
            issues.append(f"WatchReference: invalid dependency object {dep_id}")
            continue
        dep_target = dep.get("target")
        proxy = objects.get(dep.get("targetProxy"))
        if not proxy or proxy.get("isa") != "PBXContainerItemProxy":
            issues.append(f"WatchReference: dependency {dep_id} missing PBXContainerItemProxy")
        elif proxy.get("remoteGlobalIDString") != dep_target:
            issues.append(
                f"WatchReference: dependency proxy remoteGlobalIDString "
                f"{proxy.get('remoteGlobalIDString')} != target {dep_target}"
            )
        ios_deps.append(dep_target)

    if watch_id not in ios_deps:
        issues.append("WatchReference: missing PBXTargetDependency on IndoorWalk")
    if watch_target.get("dependencies"):
        issues.append("IndoorWalk: expected no target dependencies (must be acyclic)")

    embed_phases = [p for p in ios_copy_phases if p.get("name") == "Embed Watch Content"]
    if len(embed_phases) != 1:
        issues.append(f"WatchReference: expected 1 'Embed Watch Content' phase, found {len(embed_phases)}")
    else:
        embed = embed_phases[0]
        if str(embed.get("dstSubfolderSpec")) != "16":
            issues.append(
                f"Embed Watch Content: expected dstSubfolderSpec 16 (Products Directory), "
                f"found {embed.get('dstSubfolderSpec')}"
            )
        if embed.get("dstPath") != "$(CONTENTS_FOLDER_PATH)/Watch":
            issues.append(
                f"Embed Watch Content: expected dstPath '$(CONTENTS_FOLDER_PATH)/Watch', "
                f"found {embed.get('dstPath')}"
            )
        embed_entries = _phase_files(objects, embed, issues, "Embed Watch Content")
        watch_prod_ref = watch_target.get("productReference")
        if len(embed_entries) != 1 or embed_entries[0][3] != watch_prod_ref:
            issues.append("Embed Watch Content: must embed exactly IndoorWalk's productReference")
        else:
            attrs = embed_entries[0][1].get("settings", {}).get("ATTRIBUTES", [])
            if "RemoveHeadersOnCopy" not in attrs:
                issues.append("Embed Watch Content: expected RemoveHeadersOnCopy attribute")
            if "CodeSignOnCopy" in attrs:
                issues.append(
                    "Embed Watch Content: must not set CodeSignOnCopy on embedded Watch app "
                    "(IndoorWalk signs itself with its own watchOS profile and entitlements)"
                )

    # 3. Build configurations, bundle IDs, usage descriptions, entitlements
    proj_cfgs = _config_map(objects, project.get("buildConfigurationList"))
    ios_cfgs = _config_map(objects, ios_target.get("buildConfigurationList"))
    watch_cfgs = _config_map(objects, watch_target.get("buildConfigurationList"))

    for label, cfgs in (
        ("Project", proj_cfgs),
        ("WatchReference", ios_cfgs),
        ("IndoorWalk", watch_cfgs),
    ):
        for cfg_name in REQUIRED_CONFIGS:
            if cfg_name not in cfgs:
                issues.append(f"{label}: missing {cfg_name} build configuration")

    watch_info_plist_cache = {}
    resolved_bundle_ids = {}
    entitlement_files_ios = set()
    entitlement_files_watch = set()

    for cfg_name in REQUIRED_CONFIGS:
        if cfg_name not in proj_cfgs or cfg_name not in ios_cfgs or cfg_name not in watch_cfgs:
            continue
        p_set = proj_cfgs[cfg_name]
        i_set = {**p_set, **ios_cfgs[cfg_name]}
        w_set = {**p_set, **watch_cfgs[cfg_name]}

        if p_set.get("SDKROOT") != "iphoneos":
            issues.append(f"Project ({cfg_name}): expected SDKROOT=iphoneos, found {p_set.get('SDKROOT')}")
        ios_min = _parse_version(i_set.get("IPHONEOS_DEPLOYMENT_TARGET"))
        if not ios_min or ios_min < MIN_IOS:
            issues.append(
                f"WatchReference ({cfg_name}): IPHONEOS_DEPLOYMENT_TARGET must be >= 17.0, "
                f"found {i_set.get('IPHONEOS_DEPLOYMENT_TARGET')}"
            )
        if str(p_set.get("SWIFT_VERSION")) != "5.0":
            issues.append(f"Project ({cfg_name}): expected SWIFT_VERSION=5.0, found {p_set.get('SWIFT_VERSION')}")

        # Signing style & no hardcoded team in repo; exclude synthetic test/stub search paths
        for name, cfg_set in (("Project", p_set), ("WatchReference", i_set), ("IndoorWalk", w_set)):
            for setting_key in (
                "SWIFT_INCLUDE_PATHS",
                "FRAMEWORK_SEARCH_PATHS",
                "LIBRARY_SEARCH_PATHS",
                "HEADER_SEARCH_PATHS",
                "OTHER_SWIFT_FLAGS",
                "OTHER_LDFLAGS",
            ):
                raw_val = cfg_set.get(setting_key)
                if raw_val:
                    joined = " ".join(raw_val) if isinstance(raw_val, list) else str(raw_val)
                    if any(tok in joined for tok in ("Tests/Desk", "Tests/", "hkmod", "HealthKit.swift", "libHealthKit")):
                        issues.append(
                            f"{name} ({cfg_name}): {setting_key} must not reference synthetic HealthKit stubs or Tests ({joined!r})"
                        )

        for name, cfg_set in (("WatchReference", i_set), ("IndoorWalk", w_set)):
            if cfg_set.get("CODE_SIGN_STYLE") != "Automatic":
                issues.append(f"{name} ({cfg_name}): expected CODE_SIGN_STYLE=Automatic")
            if cfg_set.get("DEVELOPMENT_TEAM"):
                issues.append(
                    f"{name} ({cfg_name}): hardcoded DEVELOPMENT_TEAM must not be committed"
                )
            if cfg_set.get("PROVISIONING_PROFILE_SPECIFIER"):
                issues.append(
                    f"{name} ({cfg_name}): hardcoded PROVISIONING_PROFILE_SPECIFIER must not be committed"
                )

        # iOS target build settings
        ios_platforms = set(str(i_set.get("SUPPORTED_PLATFORMS", "")).split())
        if not {"iphoneos", "iphonesimulator"}.issubset(ios_platforms):
            issues.append(f"WatchReference ({cfg_name}): SUPPORTED_PLATFORMS must include iphoneos and iphonesimulator")
        if str(i_set.get("SUPPORTS_MACCATALYST")) != "NO":
            issues.append(f"WatchReference ({cfg_name}): expected SUPPORTS_MACCATALYST=NO")
        if str(i_set.get("TARGETED_DEVICE_FAMILY")) != "1":
            issues.append(f"WatchReference ({cfg_name}): expected TARGETED_DEVICE_FAMILY=1 (iPhone)")
        if str(i_set.get("GENERATE_INFOPLIST_FILE")) != "YES":
            issues.append(f"WatchReference ({cfg_name}): expected GENERATE_INFOPLIST_FILE=YES")
        if not str(i_set.get("INFOPLIST_KEY_NSHealthShareUsageDescription", "")).strip():
            issues.append(f"WatchReference ({cfg_name}): missing INFOPLIST_KEY_NSHealthShareUsageDescription")
        if "INFOPLIST_KEY_NSHealthUpdateUsageDescription" in i_set:
            issues.append(
                f"WatchReference ({cfg_name}): read-only iPhone target must not declare "
                f"INFOPLIST_KEY_NSHealthUpdateUsageDescription"
            )
        if not str(i_set.get("INFOPLIST_KEY_NSCameraUsageDescription", "")).strip():
            issues.append(f"WatchReference ({cfg_name}): missing camera purpose")
        if i_set.get("INFOPLIST_FILE") != "PhoneInfo.plist" or not (root / "PhoneInfo.plist").is_file():
            issues.append(f"WatchReference ({cfg_name}): missing PhoneInfo.plist")
        if not str(i_set.get("INFOPLIST_KEY_NSLocalNetworkUsageDescription", "")).strip():
            issues.append(f"WatchReference ({cfg_name}): missing INFOPLIST_KEY_NSLocalNetworkUsageDescription")
        if "INFOPLIST_KEY_UIBackgroundModes" in i_set or "UIBackgroundModes" in i_set:
            issues.append(f"WatchReference ({cfg_name}): foreground-only iPhone target must not declare UIBackgroundModes")
        if str(i_set.get("INFOPLIST_KEY_UIApplicationSceneManifest_Generation")) != "YES":
            issues.append(f"WatchReference ({cfg_name}): expected INFOPLIST_KEY_UIApplicationSceneManifest_Generation=YES")
        if str(i_set.get("INFOPLIST_KEY_UILaunchScreen_Generation")) != "YES":
            issues.append(f"WatchReference ({cfg_name}): expected INFOPLIST_KEY_UILaunchScreen_Generation=YES")

        # watchOS target build settings
        if w_set.get("SDKROOT") != "watchos":
            issues.append(f"IndoorWalk ({cfg_name}): expected SDKROOT=watchos, found {w_set.get('SDKROOT')}")
        watch_platforms = set(str(w_set.get("SUPPORTED_PLATFORMS", "")).split())
        if not {"watchos", "watchsimulator"}.issubset(watch_platforms):
            issues.append(f"IndoorWalk ({cfg_name}): SUPPORTED_PLATFORMS must include watchos and watchsimulator")
        if str(w_set.get("TARGETED_DEVICE_FAMILY")) != "4":
            issues.append(f"IndoorWalk ({cfg_name}): expected TARGETED_DEVICE_FAMILY=4 (Apple Watch)")
        watch_min = _parse_version(w_set.get("WATCHOS_DEPLOYMENT_TARGET"))
        if not watch_min or watch_min < MIN_WATCHOS:
            issues.append(
                f"IndoorWalk ({cfg_name}): WATCHOS_DEPLOYMENT_TARGET must be >= 10.0, "
                f"found {w_set.get('WATCHOS_DEPLOYMENT_TARGET')}"
            )
        if str(w_set.get("SKIP_INSTALL")) != "YES":
            issues.append(f"IndoorWalk ({cfg_name}): embedded Watch app must set SKIP_INSTALL=YES")
        if str(w_set.get("GENERATE_INFOPLIST_FILE")) != "YES":
            issues.append(f"IndoorWalk ({cfg_name}): expected GENERATE_INFOPLIST_FILE=YES")

        # Bundle ID hierarchy and companion binding
        ios_bid = _expand(i_set.get("PRODUCT_BUNDLE_IDENTIFIER", ""), i_set)
        watch_bid = _expand(w_set.get("PRODUCT_BUNDLE_IDENTIFIER", ""), w_set)
        if not BUNDLE_ID_RE.match(ios_bid or ""):
            issues.append(f"WatchReference ({cfg_name}): invalid resolved PRODUCT_BUNDLE_IDENTIFIER: {ios_bid!r}")
        if not BUNDLE_ID_RE.match(watch_bid or ""):
            issues.append(f"IndoorWalk ({cfg_name}): invalid resolved PRODUCT_BUNDLE_IDENTIFIER: {watch_bid!r}")
        if ios_bid and watch_bid and not watch_bid.startswith(ios_bid + "."):
            issues.append(
                f"IndoorWalk ({cfg_name}): bundle ID {watch_bid!r} must be prefixed by "
                f"WatchReference bundle ID {ios_bid!r}."
            )
        if ios_bid == PLACEHOLDER_BUNDLE_ID:
            msg = (
                f"{cfg_name}: PHONE_BUNDLE_ID is still placeholder {PLACEHOLDER_BUNDLE_ID!r}; "
                f"change it in Project Build Settings before device signing"
            )
            if msg not in warnings:
                warnings.append(msg)
        resolved_bundle_ids[cfg_name] = {"ios": ios_bid, "watch": watch_bid}

        # Watch Info.plist
        info_rel = w_set.get("INFOPLIST_FILE")
        if not info_rel:
            issues.append(f"IndoorWalk ({cfg_name}): missing INFOPLIST_FILE")
        else:
            info_path = root / info_rel
            if info_path not in watch_info_plist_cache:
                if not info_path.is_file():
                    issues.append(f"IndoorWalk ({cfg_name}): INFOPLIST_FILE missing on disk: {info_rel}")
                    watch_info_plist_cache[info_path] = None
                else:
                    try:
                        watch_info_plist_cache[info_path] = _read_plist(info_path)
                    except Exception as exc:
                        issues.append(f"IndoorWalk ({cfg_name}): invalid plist {info_rel}: {exc}")
                        watch_info_plist_cache[info_path] = None
            info_data = watch_info_plist_cache[info_path]
            if isinstance(info_data, dict):
                if info_data.get("WKApplication") is not True:
                    issues.append(f"{info_rel}: WKApplication must be true for single-target watchOS app")
                if info_data.get("WKWatchOnly") is True:
                    issues.append(f"{info_rel}: WKWatchOnly must not be true for companion watchOS app")
                if info_data.get("WKRunsIndependentlyOfCompanionApp") is True:
                    issues.append(
                        f"{info_rel}: WKRunsIndependentlyOfCompanionApp must not be true "
                        f"(IndoorWalk requires paired iPhone relay)"
                    )
                companion = _expand(info_data.get("WKCompanionAppBundleIdentifier", ""), w_set)
                if companion != ios_bid:
                    issues.append(
                        f"{info_rel} ({cfg_name}): WKCompanionAppBundleIdentifier resolves to "
                        f"{companion!r}, expected {ios_bid!r}"
                    )
                if info_data.get("WKBackgroundModes") != ["workout-processing"]:
                    issues.append(
                        f"{info_rel}: WKBackgroundModes must be ['workout-processing'], "
                        f"found {info_data.get('WKBackgroundModes')!r}"
                    )
                if not str(info_data.get("NSHealthShareUsageDescription", "")).strip():
                    issues.append(f"{info_rel}: missing NSHealthShareUsageDescription")
                if not str(info_data.get("NSHealthUpdateUsageDescription", "")).strip():
                    issues.append(f"{info_rel}: missing NSHealthUpdateUsageDescription")

        # Entitlements
        ios_ent = _check_entitlements_file(
            root, i_set.get("CODE_SIGN_ENTITLEMENTS"), "WatchReference", cfg_name, issues
        )
        watch_ent = _check_entitlements_file(
            root, w_set.get("CODE_SIGN_ENTITLEMENTS"), "IndoorWalk", cfg_name, issues
        )
        if ios_ent:
            entitlement_files_ios.add(ios_ent)
        if watch_ent:
            entitlement_files_watch.add(watch_ent)

    if entitlement_files_ios and entitlement_files_watch and entitlement_files_ios == entitlement_files_watch:
        issues.append(
            "WatchReference and IndoorWalk share the same CODE_SIGN_ENTITLEMENTS file; "
            "use separate per-target entitlements files so Xcode capability edits stay isolated"
        )

    if resolved_bundle_ids.get("Debug") and resolved_bundle_ids.get("Release"):
        if resolved_bundle_ids["Debug"] != resolved_bundle_ids["Release"]:
            issues.append(
                f"Debug and Release resolved bundle IDs differ: "
                f"{resolved_bundle_ids['Debug']} vs {resolved_bundle_ids['Release']}"
            )
    facts["bundle_ids"] = resolved_bundle_ids

    # 4. SystemCapabilities in PBXProject TargetAttributes
    target_attrs = project.get("attributes", {}).get("TargetAttributes", {})
    ios_caps = target_attrs.get(ios_id, {}).get("SystemCapabilities", {})
    watch_caps = target_attrs.get(watch_id, {}).get("SystemCapabilities", {})
    if str(ios_caps.get("com.apple.HealthKit", {}).get("enabled")) != "1":
        issues.append("TargetAttributes: WatchReference must enable com.apple.HealthKit")
    if str(ios_caps.get("com.apple.BackgroundModes", {}).get("enabled")) == "1":
        issues.append("TargetAttributes: WatchReference must not enable com.apple.BackgroundModes")
    if str(watch_caps.get("com.apple.HealthKit", {}).get("enabled")) != "1":
        issues.append("TargetAttributes: IndoorWalk must enable com.apple.HealthKit")
    if str(watch_caps.get("com.apple.BackgroundModes", {}).get("enabled")) != "1":
        issues.append("TargetAttributes: IndoorWalk must enable com.apple.BackgroundModes")

    # 5. Shared Xcode schemes
    schemes_dir = xcodeproj / "xcshareddata" / "xcschemes"
    _check_scheme(
        schemes_dir / "WatchReference.xcscheme",
        ios_id,
        "WatchReference.app",
        "WatchReference",
        issues,
    )
    _check_scheme(
        schemes_dir / "IndoorWalk.xcscheme",
        watch_id,
        "IndoorWalk.app",
        "IndoorWalk",
        issues,
    )

    # 6. Offline Swift syntax check across both targets
    if run_swift_parse:
        all_swift = sorted(set(ios_sources) | set(watch_sources))
        existing_swift = [str(root / rel) for rel in all_swift if (root / rel).is_file()]
        if existing_swift:
            rc, out, err = runner(["swiftc", "-parse", "-swift-version", "5", *existing_swift])
            if rc != 0:
                issues.append(f"swiftc -parse failed: {(err or out).strip()}")

    warnings.append(
        "Device signing requires selecting the same team in Xcode Signing & Capabilities for both targets "
        "(free Personal Teams support com.apple.developer.healthkit on your own devices with 7-day signing, "
        "a 3-app-per-device limit, and no CloudKit/Push/TestFlight; a paid Apple Developer Program team "
        "is required for longer-lived installs or distribution)"
    )

    return {
        "ok": not issues,
        "issues": issues,
        "warnings": warnings,
        "facts": facts,
    }


def check_mac_sdk(runner=default_runner, applications_dir=pathlib.Path("/Applications")):
    """Inspect local macOS Xcode toolchain and iOS/watchOS SDK availability (read-only)."""
    blockers = []
    notes = []
    info = {}

    xcode_bundles = []
    if applications_dir and pathlib.Path(applications_dir).is_dir():
        xcode_bundles = sorted(
            str(p) for p in pathlib.Path(applications_dir).glob("Xcode*.app") if p.is_dir()
        )
    info["xcode_bundles"] = xcode_bundles

    rc, out, err = runner(["xcode-select", "-p"])
    dev_dir = out.strip() if rc == 0 else ""
    info["developer_dir"] = dev_dir or None
    if rc != 0 or not dev_dir:
        blockers.append(f"xcode-select -p failed: {(err or out).strip() or 'no active developer directory'}")
    elif "CommandLineTools" in dev_dir:
        if xcode_bundles:
            blockers.append(
                f"Active developer directory is Command Line Tools ({dev_dir}), but found "
                f"{xcode_bundles[0]}; switch with sudo xcode-select -s {xcode_bundles[0]}/Contents/Developer"
            )
        else:
            blockers.append(
                f"Active developer directory is Command Line Tools ({dev_dir}) and no Xcode*.app "
                f"was found in {applications_dir}; install full Xcode {MIN_XCODE[0]}+ for iOS and watchOS builds"
            )

    rc, out, err = runner(["swiftc", "--version"])
    info["swiftc_version"] = out.splitlines()[0].strip() if rc == 0 and out.strip() else None
    if rc != 0:
        blockers.append(f"swiftc unavailable: {(err or out).strip()}")

    rc, out, err = runner(["xcodebuild", "-version"])
    xcode_ver = None
    if rc != 0:
        blockers.append(f"xcodebuild unavailable: {(err or out).strip().splitlines()[0] if (err or out).strip() else 'failed'}")
    else:
        m = re.search(r"Xcode\s+(\d+)\.(\d+)", out)
        if m:
            xcode_ver = (int(m.group(1)), int(m.group(2)))
            info["xcode_version"] = f"{xcode_ver[0]}.{xcode_ver[1]}"
            if xcode_ver < MIN_XCODE:
                blockers.append(f"Xcode {xcode_ver[0]}.{xcode_ver[1]} is older than required Xcode {MIN_XCODE[0]}.{MIN_XCODE[1]}")
        else:
            blockers.append(f"Could not parse Xcode version from: {out.strip()!r}")

    sdks = []
    if xcode_ver is not None:
        rc, out, err = runner(["xcodebuild", "-showsdks"])
        if rc != 0:
            blockers.append(f"xcodebuild -showsdks failed: {(err or out).strip()}")
        else:
            sdks = re.findall(r"-sdk\s+([a-z]+[0-9.]*)", out)
    info["sdks"] = sdks

    def has_sdk(prefix):
        return any(s.startswith(prefix) for s in sdks)

    sdk_presence = {
        "iphoneos": has_sdk("iphoneos"),
        "iphonesimulator": has_sdk("iphonesimulator"),
        "watchos": has_sdk("watchos"),
        "watchsimulator": has_sdk("watchsimulator"),
        "macosx": has_sdk("macosx"),
    }
    info["sdk_presence"] = sdk_presence

    if xcode_ver is not None:
        for req in ("iphoneos", "iphonesimulator", "watchos", "watchsimulator"):
            if not sdk_presence[req]:
                blockers.append(f"Missing {req} SDK in active Xcode")

    # Simulator runtimes (read-only)
    runtimes = {"ios": [], "watchos": []}
    if xcode_ver is not None:
        rc, out, err = runner(["xcrun", "simctl", "list", "runtimes", "-j"])
        if rc != 0:
            notes.append(f"xcrun simctl list runtimes unavailable: {(err or out).strip()}")
        else:
            try:
                parsed = json.loads(out)
                for rt in parsed.get("runtimes", []):
                    if not rt.get("isAvailable"):
                        continue
                    ident = rt.get("identifier", "")
                    ver = rt.get("version", "")
                    if "iOS" in ident:
                        runtimes["ios"].append(ver)
                    elif "watchOS" in ident:
                        runtimes["watchos"].append(ver)
            except json.JSONDecodeError as exc:
                notes.append(f"Could not parse simctl runtimes JSON: {exc}")
    info["simulator_runtimes"] = runtimes

    simulator_build_ready = (
        xcode_ver is not None
        and xcode_ver >= MIN_XCODE
        and sdk_presence["iphonesimulator"]
        and sdk_presence["watchsimulator"]
    )
    device_sdk_ready = (
        xcode_ver is not None
        and xcode_ver >= MIN_XCODE
        and sdk_presence["iphoneos"]
        and sdk_presence["watchos"]
    )

    if simulator_build_ready and not any(
        (_parse_version(v) or (0, 0)) >= MIN_IOS for v in runtimes["ios"]
    ):
        notes.append("No available iOS 17+ Simulator runtime found (generic simulator compile still works; launching Simulator needs an iOS runtime)")
    if simulator_build_ready and not any(
        (_parse_version(v) or (0, 0)) >= MIN_WATCHOS for v in runtimes["watchos"]
    ):
        notes.append("No available watchOS 10+ Simulator runtime found (generic simulator compile still works; launching Watch Simulator needs a watchOS runtime)")

    return {
        "ok": not blockers,
        "simulator_build_ready": simulator_build_ready,
        "device_sdk_ready": device_sdk_ready,
        "blockers": blockers,
        "notes": notes,
        "info": info,
    }


def run_preflight(
    root,
    mode="all",
    runner=default_runner,
    run_swift_parse=True,
    applications_dir=pathlib.Path("/Applications"),
):
    result = {"mode": mode}
    if mode in ("all", "project"):
        result["project"] = check_project(root, runner=runner, run_swift_parse=run_swift_parse)
    if mode in ("all", "sdk"):
        result["mac_sdk"] = check_mac_sdk(runner=runner, applications_dir=applications_dir)

    project_ok = result.get("project", {"ok": True})["ok"]
    sdk_ok = result.get("mac_sdk", {"ok": True})["ok"]
    if not project_ok:
        exit_code = 1
    elif not sdk_ok:
        exit_code = 2
    else:
        exit_code = 0
    result["exit_code"] = exit_code
    return result


def format_report(result):
    lines = []
    if "project" in result:
        proj = result["project"]
        lines.append(f"Project consistency: {'PASS' if proj['ok'] else 'FAIL'}")
        for issue in proj["issues"]:
            lines.append(f"  [FAIL] {issue}")
        for warning in proj["warnings"]:
            lines.append(f"  [NOTE] {warning}")
    if "mac_sdk" in result:
        sdk = result["mac_sdk"]
        status = "READY" if sdk["ok"] else "BLOCKED"
        lines.append(f"MacBook Xcode & SDKs: {status}")
        info = sdk["info"]
        if info.get("developer_dir"):
            lines.append(f"  Developer dir: {info['developer_dir']}")
        if info.get("xcode_version"):
            lines.append(f"  Xcode: {info['xcode_version']}")
        if info.get("swiftc_version"):
            lines.append(f"  Swift: {info['swiftc_version']}")
        if info.get("sdks"):
            lines.append(f"  SDKs: {', '.join(info['sdks'])}")
        for blocker in sdk["blockers"]:
            lines.append(f"  [BLOCKED] {blocker}")
        for note in sdk["notes"]:
            lines.append(f"  [NOTE] {note}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Read-only offline preflight for WatchReference project and MacBook SDKs."
    )
    parser.add_argument(
        "--root",
        default=str(pathlib.Path(__file__).resolve().parent),
        help="Path to watch_reference directory (default: directory containing this script)",
    )
    parser.add_argument(
        "--mode",
        choices=("all", "project", "sdk"),
        default="all",
        help="Check project consistency, MacBook SDKs, or both (default: all)",
    )
    parser.add_argument(
        "--skip-swift-parse",
        action="store_true",
        help="Skip swiftc -parse syntax check",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output",
    )
    args = parser.parse_args(argv)
    result = run_preflight(
        pathlib.Path(args.root),
        mode=args.mode,
        run_swift_parse=not args.skip_swift_parse,
    )
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(format_report(result))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
