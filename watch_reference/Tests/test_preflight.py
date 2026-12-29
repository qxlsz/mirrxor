"""Offline mutation and SDK-matrix tests for watch_reference/preflight.py.

Uses temporary copies and synthetic probe runners only. Never touches Apple
accounts, signing state, simulators, devices, or the network.
"""

import hashlib
import json
import pathlib
import plistlib
import shutil
import sys
import tempfile
import unittest

WATCH_REF = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WATCH_REF))
import preflight  # noqa: E402

PROJECT_FILES = (
    "WatchReference.swift",
    "Reference.swift",
    "HealthReader.swift",
    "Relay.swift",
    "Pairing.swift",
    "WorkoutWire.swift",
    "PhoneBridge.swift",
    "WatchReference.entitlements",
    "Watch/IndoorWalk.swift",
    "Watch/Info.plist",
    "Watch/IndoorWalk.entitlements",
    "WatchReference.xcodeproj/project.pbxproj",
    "WatchReference.xcodeproj/xcshareddata/xcschemes/WatchReference.xcscheme",
    "WatchReference.xcodeproj/xcshareddata/xcschemes/IndoorWalk.xcscheme",
)


def copy_project(dst):
    for rel in PROJECT_FILES:
        src = WATCH_REF / rel
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)


def swap_file(path, old, new):
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise ValueError(f"Expected 1 occurrence of {old!r} in {path}, found {text.count(old)}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def tree_digest(root):
    digests = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digests[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return digests


class PreflightProjectMutationTests(unittest.TestCase):
    def _with_copy(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root = pathlib.Path(td.name)
        copy_project(root)
        return root

    def test_clean_project_passes_and_is_read_only(self):
        root = self._with_copy()
        before = tree_digest(root)
        res = preflight.check_project(root, run_swift_parse=True)
        after = tree_digest(root)
        self.assertTrue(res["ok"], f"Unexpected issues: {res['issues']}")
        self.assertEqual(res["issues"], [])
        self.assertEqual(before, after, "preflight must not modify any project file")
        self.assertEqual(res["facts"]["ios_sources"], sorted(preflight.EXPECTED_IOS_SOURCES))
        self.assertEqual(res["facts"]["watch_sources"], sorted(preflight.EXPECTED_WATCH_SOURCES))

    def test_swift_syntax_mutation_caught(self):
        root = self._with_copy()
        swift_file = root / "Watch/IndoorWalk.swift"
        swift_file.write_text(swift_file.read_text() + "\nfunc broken( {\n", encoding="utf-8")
        res = preflight.check_project(root, run_swift_parse=True)
        self.assertFalse(res["ok"])
        self.assertTrue(any("swiftc -parse failed" in i for i in res["issues"]), res["issues"])

    def test_project_mutations_all_detected(self):
        def mutate_drop_ios_source(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "A00000000000000000000049, A00000000000000000000050",
                "A00000000000000000000049",
            )

        def mutate_watch_source_in_ios(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "A00000000000000000000050);",
                "A00000000000000000000050, A00000000000000000000059);",
            )

        def mutate_ios_source_in_watch(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "A00000000000000000000058, A00000000000000000000059",
                "A00000000000000000000058, A00000000000000000000059, A00000000000000000000033",
            )

        def mutate_missing_source_on_disk(r):
            (r / "PhoneBridge.swift").unlink()

        def mutate_info_plist_in_resources(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "    A00000000000000000000054 = { isa = PBXResourcesBuildPhase; buildActionMask = 2147483647; files = (); runOnlyForDeploymentPostprocessing = 0; };",
                "    A00000000000000000000054 = { isa = PBXResourcesBuildPhase; buildActionMask = 2147483647; files = (A00000000000000000000061); runOnlyForDeploymentPostprocessing = 0; };\n    A00000000000000000000061 = { isa = PBXBuildFile; fileRef = A00000000000000000000047; };",
            )

        def mutate_drop_watch_dependency(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "dependencies = (A00000000000000000000042);",
                "dependencies = ();",
            )

        def mutate_circular_watch_dependency(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "      dependencies = ();\n      name = IndoorWalk;",
                "      dependencies = (A00000000000000000000042);\n      name = IndoorWalk;",
            )

        def mutate_wrong_embed_path(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                'dstPath = "$(CONTENTS_FOLDER_PATH)/Watch";',
                'dstPath = "$(CONTENTS_FOLDER_PATH)/PlugIns";',
            )

        def mutate_wrong_embed_spec(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "dstSubfolderSpec = 16;",
                "dstSubfolderSpec = 13;",
            )

        def mutate_embed_codesign_on_copy(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "ATTRIBUTES = (RemoveHeadersOnCopy);",
                "ATTRIBUTES = (CodeSignOnCopy, RemoveHeadersOnCopy);",
            )

        def mutate_embed_drop_remove_headers(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "ATTRIBUTES = (RemoveHeadersOnCopy);",
                "ATTRIBUTES = ();",
            )

        def mutate_shared_entitlements(r):
            pbx = r / "WatchReference.xcodeproj/project.pbxproj"
            text = pbx.read_text(encoding="utf-8")
            pbx.write_text(
                text.replace("Watch/IndoorWalk.entitlements", "WatchReference.entitlements"),
                encoding="utf-8",
            )

        def mutate_extra_background_delivery_entitlement(r):
            p = r / "WatchReference.entitlements"
            data = plistlib.loads(p.read_bytes())
            data["com.apple.developer.healthkit.background-delivery"] = True
            p.write_bytes(plistlib.dumps(data))

        def mutate_missing_healthkit_entitlement(r):
            p = r / "Watch/IndoorWalk.entitlements"
            p.write_bytes(plistlib.dumps({}))

        def mutate_hardcoded_team(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "    A00000000000000000000013 = {\n      isa = XCBuildConfiguration;\n      name = Debug;\n      buildSettings = {\n        CODE_SIGN_ENTITLEMENTS = WatchReference.entitlements;\n        CODE_SIGN_STYLE = Automatic;",
                "    A00000000000000000000013 = {\n      isa = XCBuildConfiguration;\n      name = Debug;\n      buildSettings = {\n        CODE_SIGN_ENTITLEMENTS = WatchReference.entitlements;\n        CODE_SIGN_STYLE = Automatic;\n        DEVELOPMENT_TEAM = ABCDE12345;",
            )

        def mutate_watch_bundle_id_prefix(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "    A00000000000000000000056 = {\n      isa = XCBuildConfiguration;\n      name = Debug;\n      buildSettings = {\n        CODE_SIGN_ENTITLEMENTS = Watch/IndoorWalk.entitlements;\n        CODE_SIGN_STYLE = Automatic;\n        CURRENT_PROJECT_VERSION = 1;\n        GENERATE_INFOPLIST_FILE = YES;\n        INFOPLIST_FILE = Watch/Info.plist;\n        INFOPLIST_KEY_CFBundleDisplayName = \"Indoor Walk\";\n        MARKETING_VERSION = 1.0;\n        PRODUCT_BUNDLE_IDENTIFIER = \"$(PHONE_BUNDLE_ID).watchkitapp\";",
                "    A00000000000000000000056 = {\n      isa = XCBuildConfiguration;\n      name = Debug;\n      buildSettings = {\n        CODE_SIGN_ENTITLEMENTS = Watch/IndoorWalk.entitlements;\n        CODE_SIGN_STYLE = Automatic;\n        CURRENT_PROJECT_VERSION = 1;\n        GENERATE_INFOPLIST_FILE = YES;\n        INFOPLIST_FILE = Watch/Info.plist;\n        INFOPLIST_KEY_CFBundleDisplayName = \"Indoor Walk\";\n        MARKETING_VERSION = 1.0;\n        PRODUCT_BUNDLE_IDENTIFIER = \"org.other.IndoorWalk\";",
            )

        def mutate_companion_bundle_id_mismatch(r):
            p = r / "Watch/Info.plist"
            data = plistlib.loads(p.read_bytes())
            data["WKCompanionAppBundleIdentifier"] = "org.other.Phone"
            p.write_bytes(plistlib.dumps(data))

        def mutate_wkapplication_false(r):
            p = r / "Watch/Info.plist"
            data = plistlib.loads(p.read_bytes())
            data["WKApplication"] = False
            p.write_bytes(plistlib.dumps(data))

        def mutate_independent_watch_app(r):
            p = r / "Watch/Info.plist"
            data = plistlib.loads(p.read_bytes())
            data["WKRunsIndependentlyOfCompanionApp"] = True
            p.write_bytes(plistlib.dumps(data))

        def mutate_missing_workout_processing(r):
            p = r / "Watch/Info.plist"
            data = plistlib.loads(p.read_bytes())
            data["WKBackgroundModes"] = []
            p.write_bytes(plistlib.dumps(data))

        def mutate_watch_skip_install_no(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "        SDKROOT = watchos;\n        SKIP_INSTALL = YES;\n        SUPPORTED_PLATFORMS = \"watchos watchsimulator\";\n        TARGETED_DEVICE_FAMILY = 4;\n        WATCHOS_DEPLOYMENT_TARGET = 10.0;\n      };\n    };\n    A00000000000000000000057",
                "        SDKROOT = watchos;\n        SKIP_INSTALL = NO;\n        SUPPORTED_PLATFORMS = \"watchos watchsimulator\";\n        TARGETED_DEVICE_FAMILY = 4;\n        WATCHOS_DEPLOYMENT_TARGET = 10.0;\n      };\n    };\n    A00000000000000000000057",
            )

        def mutate_ios_health_update_description(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "    A00000000000000000000013 = {\n      isa = XCBuildConfiguration;\n      name = Debug;\n      buildSettings = {\n        CODE_SIGN_ENTITLEMENTS = WatchReference.entitlements;\n        CODE_SIGN_STYLE = Automatic;\n        CURRENT_PROJECT_VERSION = 1;\n        GENERATE_INFOPLIST_FILE = YES;\n        INFOPLIST_KEY_CFBundleDisplayName = \"Watch Reference\";\n        INFOPLIST_KEY_NSHealthShareUsageDescription = \"Read heart rate to preview Watch samples and share selected timestamps and BPM with your Mac.\";",
                "    A00000000000000000000013 = {\n      isa = XCBuildConfiguration;\n      name = Debug;\n      buildSettings = {\n        CODE_SIGN_ENTITLEMENTS = WatchReference.entitlements;\n        CODE_SIGN_STYLE = Automatic;\n        CURRENT_PROJECT_VERSION = 1;\n        GENERATE_INFOPLIST_FILE = YES;\n        INFOPLIST_KEY_CFBundleDisplayName = \"Watch Reference\";\n        INFOPLIST_KEY_NSHealthShareUsageDescription = \"Read heart rate to preview Watch samples and share selected timestamps and BPM with your Mac.\";\n        INFOPLIST_KEY_NSHealthUpdateUsageDescription = \"Unexpected write\";",
            )

        def mutate_ios_missing_local_network_description(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                '        INFOPLIST_KEY_NSLocalNetworkUsageDescription = "Connect to your paired Mac to send Watch readings while you share.";\n        INFOPLIST_KEY_UIApplicationSceneManifest_Generation = YES;\n        INFOPLIST_KEY_UILaunchScreen_Generation = YES;\n        MARKETING_VERSION = 1.0;\n        PRODUCT_BUNDLE_IDENTIFIER = "$(PHONE_BUNDLE_ID)";\n        PRODUCT_NAME = "$(TARGET_NAME)";\n        SUPPORTED_PLATFORMS = "iphoneos iphonesimulator";\n        SUPPORTS_MACCATALYST = NO;\n        TARGETED_DEVICE_FAMILY = 1;\n      };\n    };\n    A00000000000000000000012',
                '        INFOPLIST_KEY_UIApplicationSceneManifest_Generation = YES;\n        INFOPLIST_KEY_UILaunchScreen_Generation = YES;\n        MARKETING_VERSION = 1.0;\n        PRODUCT_BUNDLE_IDENTIFIER = "$(PHONE_BUNDLE_ID)";\n        PRODUCT_NAME = "$(TARGET_NAME)";\n        SUPPORTED_PLATFORMS = "iphoneos iphonesimulator";\n        SUPPORTS_MACCATALYST = NO;\n        TARGETED_DEVICE_FAMILY = 1;\n      };\n    };\n    A00000000000000000000012',
            )

        def mutate_ios_background_modes_capability(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "          A00000000000000000000002 = {\n            CreatedOnToolsVersion = 16.0;\n            SystemCapabilities = {\n              com.apple.HealthKit = { enabled = 1; };\n            };",
                "          A00000000000000000000002 = {\n            CreatedOnToolsVersion = 16.0;\n            SystemCapabilities = {\n              com.apple.HealthKit = { enabled = 1; };\n              com.apple.BackgroundModes = { enabled = 1; };\n            };",
            )

        def mutate_watch_deployment_target_too_old(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "        WATCHOS_DEPLOYMENT_TARGET = 10.0;\n      };\n    };\n    A00000000000000000000057",
                "        WATCHOS_DEPLOYMENT_TARGET = 9.0;\n      };\n    };\n    A00000000000000000000057",
            )

        def mutate_missing_shared_scheme(r):
            (r / "WatchReference.xcodeproj/xcshareddata/xcschemes/WatchReference.xcscheme").unlink()

        def mutate_bad_scheme_blueprint_id(r):
            p = r / "WatchReference.xcodeproj/xcshareddata/xcschemes/IndoorWalk.xcscheme"
            text = p.read_text(encoding="utf-8")
            p.write_text(
                text.replace(
                    'BlueprintIdentifier = "A00000000000000000000040"',
                    'BlueprintIdentifier = "FFFFFFFFFFFFFFFFFFFFFFFF"',
                ),
                encoding="utf-8",
            )

        def mutate_debug_release_bundle_drift(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "    A00000000000000000000012 = {\n      isa = XCBuildConfiguration;\n      name = Release;\n      buildSettings = {\n        SDKROOT = iphoneos;\n        PHONE_BUNDLE_ID = org.example.WatchReference;",
                "    A00000000000000000000012 = {\n      isa = XCBuildConfiguration;\n      name = Release;\n      buildSettings = {\n        SDKROOT = iphoneos;\n        PHONE_BUNDLE_ID = org.example.WatchReferenceRelease;",
            )

        def mutate_synthetic_hk_stub_in_ios_sources(r):
            stub = r / "Tests/Desk/HealthKit.swift"
            stub.parent.mkdir(parents=True, exist_ok=True)
            stub.write_text("// stub\n", encoding="utf-8")
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "A00000000000000000000050);",
                "A00000000000000000000050, A00000000000000000000071);",
            )
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "    A00000000000000000000060 = { isa = PBXFileReference; lastKnownFileType = text.plist.entitlements; path = Watch/IndoorWalk.entitlements; sourceTree = \"<group>\"; };",
                "    A00000000000000000000060 = { isa = PBXFileReference; lastKnownFileType = text.plist.entitlements; path = Watch/IndoorWalk.entitlements; sourceTree = \"<group>\"; };\n    A00000000000000000000070 = { isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = Tests/Desk/HealthKit.swift; sourceTree = \"<group>\"; };\n    A00000000000000000000071 = { isa = PBXBuildFile; fileRef = A00000000000000000000070; };",
            )

        def mutate_synthetic_hk_stub_in_watch_sources(r):
            stub = r / "Tests/Desk/HealthKit.swift"
            stub.parent.mkdir(parents=True, exist_ok=True)
            stub.write_text("// stub\n", encoding="utf-8")
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "A00000000000000000000058, A00000000000000000000059",
                "A00000000000000000000058, A00000000000000000000059, A00000000000000000000071",
            )
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "    A00000000000000000000060 = { isa = PBXFileReference; lastKnownFileType = text.plist.entitlements; path = Watch/IndoorWalk.entitlements; sourceTree = \"<group>\"; };",
                "    A00000000000000000000060 = { isa = PBXFileReference; lastKnownFileType = text.plist.entitlements; path = Watch/IndoorWalk.entitlements; sourceTree = \"<group>\"; };\n    A00000000000000000000070 = { isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = Tests/Desk/HealthKit.swift; sourceTree = \"<group>\"; };\n    A00000000000000000000071 = { isa = PBXBuildFile; fileRef = A00000000000000000000070; };",
            )

        def mutate_synthetic_hk_stub_in_resources(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "    A00000000000000000000009 = { isa = PBXResourcesBuildPhase; buildActionMask = 2147483647; files = (); runOnlyForDeploymentPostprocessing = 0; };",
                "    A00000000000000000000009 = { isa = PBXResourcesBuildPhase; buildActionMask = 2147483647; files = (A00000000000000000000071); runOnlyForDeploymentPostprocessing = 0; };\n    A00000000000000000000070 = { isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = Tests/Desk/HealthKit.swift; sourceTree = \"<group>\"; };\n    A00000000000000000000071 = { isa = PBXBuildFile; fileRef = A00000000000000000000070; };",
            )

        def mutate_synthetic_hk_include_path(r):
            swap_file(
                r / "WatchReference.xcodeproj/project.pbxproj",
                "        CODE_SIGN_ENTITLEMENTS = WatchReference.entitlements;\n        CODE_SIGN_STYLE = Automatic;\n        CURRENT_PROJECT_VERSION = 1;\n        GENERATE_INFOPLIST_FILE = YES;\n        INFOPLIST_KEY_CFBundleDisplayName = \"Watch Reference\";\n        INFOPLIST_KEY_NSHealthShareUsageDescription = \"Read heart rate to preview Watch samples and share selected timestamps and BPM with your Mac.\";\n        INFOPLIST_KEY_NSLocalNetworkUsageDescription = \"Connect to your paired Mac to send Watch readings while you share.\";\n        INFOPLIST_KEY_UIApplicationSceneManifest_Generation = YES;\n        INFOPLIST_KEY_UILaunchScreen_Generation = YES;\n        MARKETING_VERSION = 1.0;\n        PRODUCT_BUNDLE_IDENTIFIER = \"$(PHONE_BUNDLE_ID)\";\n        PRODUCT_NAME = \"$(TARGET_NAME)\";\n        SUPPORTED_PLATFORMS = \"iphoneos iphonesimulator\";\n        SUPPORTS_MACCATALYST = NO;\n        TARGETED_DEVICE_FAMILY = 1;\n      };\n    };\n    A00000000000000000000012",
                "        CODE_SIGN_ENTITLEMENTS = WatchReference.entitlements;\n        CODE_SIGN_STYLE = Automatic;\n        CURRENT_PROJECT_VERSION = 1;\n        GENERATE_INFOPLIST_FILE = YES;\n        INFOPLIST_KEY_CFBundleDisplayName = \"Watch Reference\";\n        INFOPLIST_KEY_NSHealthShareUsageDescription = \"Read heart rate to preview Watch samples and share selected timestamps and BPM with your Mac.\";\n        INFOPLIST_KEY_NSLocalNetworkUsageDescription = \"Connect to your paired Mac to send Watch readings while you share.\";\n        INFOPLIST_KEY_UIApplicationSceneManifest_Generation = YES;\n        INFOPLIST_KEY_UILaunchScreen_Generation = YES;\n        MARKETING_VERSION = 1.0;\n        PRODUCT_BUNDLE_IDENTIFIER = \"$(PHONE_BUNDLE_ID)\";\n        PRODUCT_NAME = \"$(TARGET_NAME)\";\n        SUPPORTED_PLATFORMS = \"iphoneos iphonesimulator\";\n        SUPPORTS_MACCATALYST = NO;\n        SWIFT_INCLUDE_PATHS = \"Tests/Desk\";\n        TARGETED_DEVICE_FAMILY = 1;\n      };\n    };\n    A00000000000000000000012",
            )

        mutations = [
            ("drop iOS source", mutate_drop_ios_source, "source membership mismatch"),
            ("watch source in iOS target", mutate_watch_source_in_ios, "source membership mismatch"),
            ("iOS source in watch target", mutate_ios_source_in_watch, "source membership mismatch"),
            ("missing source on disk", mutate_missing_source_on_disk, "missing on disk"),
            ("Info.plist in resources", mutate_info_plist_in_resources, "PBXResourcesBuildPhase"),
            ("drop watch dependency", mutate_drop_watch_dependency, "PBXTargetDependency"),
            ("circular watch dependency", mutate_circular_watch_dependency, "acyclic"),
            ("wrong Embed Watch Content dstPath", mutate_wrong_embed_path, "dstPath"),
            ("wrong Embed Watch Content dstSubfolderSpec", mutate_wrong_embed_spec, "dstSubfolderSpec"),
            ("CodeSignOnCopy on embedded watch app", mutate_embed_codesign_on_copy, "CodeSignOnCopy"),
            ("drop RemoveHeadersOnCopy", mutate_embed_drop_remove_headers, "RemoveHeadersOnCopy"),
            ("shared entitlements between targets", mutate_shared_entitlements, "share the same CODE_SIGN_ENTITLEMENTS"),
            ("unexpected background-delivery entitlement", mutate_extra_background_delivery_entitlement, "must be exactly"),
            ("missing HealthKit entitlement", mutate_missing_healthkit_entitlement, "must be exactly"),
            ("hardcoded DEVELOPMENT_TEAM", mutate_hardcoded_team, "DEVELOPMENT_TEAM"),
            ("watch bundle ID prefix mismatch", mutate_watch_bundle_id_prefix, "must be prefixed"),
            ("WKCompanionAppBundleIdentifier mismatch", mutate_companion_bundle_id_mismatch, "WKCompanionAppBundleIdentifier"),
            ("WKApplication false", mutate_wkapplication_false, "WKApplication"),
            ("WKRunsIndependentlyOfCompanionApp true", mutate_independent_watch_app, "WKRunsIndependentlyOfCompanionApp"),
            ("missing workout-processing mode", mutate_missing_workout_processing, "WKBackgroundModes"),
            ("watch SKIP_INSTALL=NO", mutate_watch_skip_install_no, "SKIP_INSTALL"),
            ("iOS NSHealthUpdateUsageDescription leak", mutate_ios_health_update_description, "NSHealthUpdateUsageDescription"),
            ("iOS missing NSLocalNetworkUsageDescription", mutate_ios_missing_local_network_description, "NSLocalNetworkUsageDescription"),
            ("iOS BackgroundModes enabled", mutate_ios_background_modes_capability, "BackgroundModes"),
            ("watchOS deployment target < 10.0", mutate_watch_deployment_target_too_old, "WATCHOS_DEPLOYMENT_TARGET"),
            ("missing shared WatchReference scheme", mutate_missing_shared_scheme, "Missing shared scheme"),
            ("mismatched IndoorWalk scheme BlueprintIdentifier", mutate_bad_scheme_blueprint_id, "IndoorWalk.xcscheme"),
            ("Debug/Release PHONE_BUNDLE_ID drift", mutate_debug_release_bundle_drift, "Debug and Release resolved bundle IDs differ"),
            ("synthetic HealthKit stub in iOS sources", mutate_synthetic_hk_stub_in_ios_sources, "synthetic stub or test file"),
            ("synthetic HealthKit stub in watchOS sources", mutate_synthetic_hk_stub_in_watch_sources, "synthetic stub or test file"),
            ("synthetic HealthKit stub in resources", mutate_synthetic_hk_stub_in_resources, "synthetic stub or test file"),
            ("synthetic HealthKit stub in SWIFT_INCLUDE_PATHS", mutate_synthetic_hk_include_path, "SWIFT_INCLUDE_PATHS"),
        ]

        for name, fn, expected_substr in mutations:
            with self.subTest(mutation=name):
                root = self._with_copy()
                fn(root)
                res = preflight.check_project(root, run_swift_parse=False)
                self.assertFalse(res["ok"], f"Mutation {name!r} was NOT caught!")
                self.assertTrue(
                    any(expected_substr in issue for issue in res["issues"]),
                    f"Mutation {name!r} failed without {expected_substr!r}: {res['issues']}",
                )


class PreflightMacSDKTests(unittest.TestCase):
    def _fake_runner(self, responses):
        def runner(cmd):
            key = tuple(cmd[:2]) if len(cmd) >= 2 else tuple(cmd)
            if tuple(cmd) in responses:
                return responses[tuple(cmd)]
            if key in responses:
                return responses[key]
            raise AssertionError(f"Unexpected command: {cmd}")
        return runner

    def test_clt_only_no_xcode_installed(self):
        with tempfile.TemporaryDirectory() as apps:
            runner = self._fake_runner({
                ("xcode-select", "-p"): (0, "/Library/Developer/CommandLineTools\n", ""),
                ("swiftc", "--version"): (0, "Apple Swift version 6.4.4\n", ""),
                ("xcodebuild", "-version"): (1, "", "xcode-select: error: tool 'xcodebuild' requires Xcode\n"),
            })
            res = preflight.check_mac_sdk(runner=runner, applications_dir=pathlib.Path(apps))
            self.assertFalse(res["ok"])
            self.assertFalse(res["simulator_build_ready"])
            self.assertFalse(res["device_sdk_ready"])
            self.assertTrue(any("Command Line Tools" in b and "install full Xcode 16+" in b for b in res["blockers"]))

    def test_clt_active_but_xcode_bundle_present(self):
        with tempfile.TemporaryDirectory() as apps:
            (pathlib.Path(apps) / "Xcode.app").mkdir()
            runner = self._fake_runner({
                ("xcode-select", "-p"): (0, "/Library/Developer/CommandLineTools\n", ""),
                ("swiftc", "--version"): (0, "Apple Swift version 6.4.4\n", ""),
                ("xcodebuild", "-version"): (1, "", "xcode-select: error: tool 'xcodebuild' requires Xcode\n"),
            })
            res = preflight.check_mac_sdk(runner=runner, applications_dir=pathlib.Path(apps))
            self.assertFalse(res["ok"])
            self.assertTrue(any("xcode-select -s" in b for b in res["blockers"]), res["blockers"])

    def test_xcode_too_old(self):
        with tempfile.TemporaryDirectory() as apps:
            runner = self._fake_runner({
                ("xcode-select", "-p"): (0, "/Applications/Xcode.app/Contents/Developer\n", ""),
                ("swiftc", "--version"): (0, "Apple Swift version 5.10\n", ""),
                ("xcodebuild", "-version"): (0, "Xcode 15.4\nBuild version 15F31d\n", ""),
                ("xcodebuild", "-showsdks"): (
                    0,
                    "iOS SDKs:\n\tiOS 17.5 -sdk iphoneos17.5\n\tSimulator - iOS 17.5 -sdk iphonesimulator17.5\n"
                    "watchOS SDKs:\n\twatchOS 10.5 -sdk watchos10.5\n\tSimulator - watchOS 10.5 -sdk watchsimulator10.5\n",
                    "",
                ),
                ("xcrun", "simctl", "list", "runtimes", "-j"): (0, json.dumps({"runtimes": []}), ""),
            })
            res = preflight.check_mac_sdk(runner=runner, applications_dir=pathlib.Path(apps))
            self.assertFalse(res["ok"])
            self.assertFalse(res["simulator_build_ready"])
            self.assertTrue(any("older than required Xcode 16.0" in b for b in res["blockers"]))

    def test_xcode16_missing_watchos_sdks(self):
        with tempfile.TemporaryDirectory() as apps:
            runner = self._fake_runner({
                ("xcode-select", "-p"): (0, "/Applications/Xcode.app/Contents/Developer\n", ""),
                ("swiftc", "--version"): (0, "Apple Swift version 6.0\n", ""),
                ("xcodebuild", "-version"): (0, "Xcode 16.2\nBuild version 16C5032a\n", ""),
                ("xcodebuild", "-showsdks"): (
                    0,
                    "iOS SDKs:\n\tiOS 18.2 -sdk iphoneos18.2\n\tSimulator - iOS 18.2 -sdk iphonesimulator18.2\n",
                    "",
                ),
                ("xcrun", "simctl", "list", "runtimes", "-j"): (
                    0,
                    json.dumps({"runtimes": [{"identifier": "com.apple.CoreSimulator.SimRuntime.iOS-18-2", "version": "18.2", "isAvailable": True}]}),
                    "",
                ),
            })
            res = preflight.check_mac_sdk(runner=runner, applications_dir=pathlib.Path(apps))
            self.assertFalse(res["ok"])
            self.assertFalse(res["simulator_build_ready"])
            self.assertFalse(res["device_sdk_ready"])
            self.assertTrue(any("Missing watchos SDK" in b for b in res["blockers"]))
            self.assertTrue(any("Missing watchsimulator SDK" in b for b in res["blockers"]))

    def test_xcode16_full_sdks_without_runtimes(self):
        with tempfile.TemporaryDirectory() as apps:
            runner = self._fake_runner({
                ("xcode-select", "-p"): (0, "/Applications/Xcode.app/Contents/Developer\n", ""),
                ("swiftc", "--version"): (0, "Apple Swift version 6.0\n", ""),
                ("xcodebuild", "-version"): (0, "Xcode 16.2\nBuild version 16C5032a\n", ""),
                ("xcodebuild", "-showsdks"): (
                    0,
                    "iOS SDKs:\n\tiOS 18.2 -sdk iphoneos18.2\n\tSimulator - iOS 18.2 -sdk iphonesimulator18.2\n"
                    "watchOS SDKs:\n\twatchOS 11.2 -sdk watchos11.2\n\tSimulator - watchOS 11.2 -sdk watchsimulator11.2\n",
                    "",
                ),
                ("xcrun", "simctl", "list", "runtimes", "-j"): (0, json.dumps({"runtimes": []}), ""),
            })
            res = preflight.check_mac_sdk(runner=runner, applications_dir=pathlib.Path(apps))
            self.assertTrue(res["ok"], res["blockers"])
            self.assertTrue(res["simulator_build_ready"])
            self.assertTrue(res["device_sdk_ready"])
            self.assertEqual(len(res["notes"]), 2)

    def test_xcode16_fully_ready(self):
        with tempfile.TemporaryDirectory() as apps:
            runner = self._fake_runner({
                ("xcode-select", "-p"): (0, "/Applications/Xcode.app/Contents/Developer\n", ""),
                ("swiftc", "--version"): (0, "Apple Swift version 6.0\n", ""),
                ("xcodebuild", "-version"): (0, "Xcode 16.2\nBuild version 16C5032a\n", ""),
                ("xcodebuild", "-showsdks"): (
                    0,
                    "iOS SDKs:\n\tiOS 18.2 -sdk iphoneos18.2\n\tSimulator - iOS 18.2 -sdk iphonesimulator18.2\n"
                    "watchOS SDKs:\n\twatchOS 11.2 -sdk watchos11.2\n\tSimulator - watchOS 11.2 -sdk watchsimulator11.2\n",
                    "",
                ),
                ("xcrun", "simctl", "list", "runtimes", "-j"): (
                    0,
                    json.dumps({
                        "runtimes": [
                            {"identifier": "com.apple.CoreSimulator.SimRuntime.iOS-18-2", "version": "18.2", "isAvailable": True},
                            {"identifier": "com.apple.CoreSimulator.SimRuntime.watchOS-11-2", "version": "11.2", "isAvailable": True},
                        ]
                    }),
                    "",
                ),
            })
            res = preflight.check_mac_sdk(runner=runner, applications_dir=pathlib.Path(apps))
            self.assertTrue(res["ok"])
            self.assertEqual(res["blockers"], [])
            self.assertEqual(res["notes"], [])

    def test_exit_code_priority(self):
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as apps:
            root = pathlib.Path(td)
            copy_project(root)
            (root / "WatchReference.xcodeproj/xcshareddata/xcschemes/WatchReference.xcscheme").unlink()

            def runner(cmd):
                if cmd[0] == "plutil":
                    return preflight.default_runner(cmd)
                if cmd[:2] == ["xcode-select", "-p"]:
                    return 0, "/Library/Developer/CommandLineTools\n", ""
                if cmd[:2] == ["swiftc", "--version"]:
                    return 0, "Apple Swift version 6.4.4\n", ""
                if cmd[:2] == ["xcodebuild", "-version"]:
                    return 1, "", "requires Xcode"
                raise AssertionError(cmd)

            res = preflight.run_preflight(
                root, mode="all", runner=runner, run_swift_parse=False, applications_dir=pathlib.Path(apps)
            )
            self.assertEqual(res["exit_code"], 1, "Project defect must take precedence over SDK blocker")


if __name__ == "__main__":
    unittest.main()
