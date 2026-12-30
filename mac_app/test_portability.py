"""Offline synthetic portability tests for v2 arm64 packaging.

Uses only public source files and synthetic temporary bundles. Never accesses
.private/, real builds, real model weights, cameras, signing, or the network.

Run with:
    python3 -m unittest mac_app.test_portability
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from mac_app import portability as p

REPO_ROOT = Path(__file__).resolve().parents[1]


def _pack_cstr_cmd(cmd: int, fixed_prefix: bytes, text: str) -> bytes:
    raw = text.encode("utf-8") + b"\x00"
    payload = fixed_prefix + raw
    total = 8 + len(payload)
    pad = (-total) % 8
    return struct.pack("<II", cmd, total + pad) + payload + bytes(pad)


def make_synthetic_macho(
    *,
    cputype: int = p._CPU_TYPE_ARM64,
    cpusubtype: int = 0,
    filetype: int = p._MH_DYLIB,
    install_name: str | None = None,
    deps: list[tuple[int, str]] | None = None,
    rpaths: list[str] | None = None,
    min_macos: tuple[int, int, int] | None = (15, 0, 0),
    use_legacy_min_version: bool = False,
    is64: bool = True,
) -> bytes:
    """Synthesize a minimal valid Mach-O binary image in memory."""
    cmds: list[bytes] = []
    if install_name is not None:
        cmds.append(_pack_cstr_cmd(p._LC_ID_DYLIB, struct.pack("<IIII", 24, 0, 0, 0), install_name))
    for cmd_id, dep_path in (deps or []):
        cmds.append(_pack_cstr_cmd(cmd_id, struct.pack("<IIII", 24, 0, 0, 0), dep_path))
    for rp in (rpaths or []):
        cmds.append(_pack_cstr_cmd(p._LC_RPATH, struct.pack("<I", 12), rp))
    if min_macos is not None:
        packed = (min_macos[0] << 16) | (min_macos[1] << 8) | min_macos[2]
        if use_legacy_min_version:
            cmds.append(struct.pack("<IIII", p._LC_VERSION_MIN_MACOSX, 16, packed, packed))
        else:
            cmds.append(struct.pack("<IIIIII", p._LC_BUILD_VERSION, 24, 1, packed, packed, 0))
    cmd_blob = b"".join(cmds)
    if is64:
        header = struct.pack(
            "<IIIIIIII",
            0xFEEDFACF, cputype, cpusubtype, filetype, len(cmds), len(cmd_blob), 0, 0,
        )
    else:
        header = struct.pack(
            "<IIIIIII",
            0xFEEDFACE, cputype, cpusubtype, filetype, len(cmds), len(cmd_blob), 0,
        )
    return header + cmd_blob


def make_synthetic_fat(slices: list[tuple[int, int, bytes]], fat64: bool = False) -> bytes:
    """Wrap multiple synthetic Mach-O slices into a FAT32 or FAT64 universal binary."""
    magic = p._FAT_MAGIC_64 if fat64 else p._FAT_MAGIC_32
    entry_size = 32 if fat64 else 20
    offset = 8 + len(slices) * entry_size
    offset += (-offset) % 16
    entries = bytearray(struct.pack(">II", magic, len(slices)))
    body = bytearray(bytes(offset - 8 - len(slices) * entry_size))
    cur = offset
    for cputype, cpusubtype, blob in slices:
        if fat64:
            entries.extend(struct.pack(">IIQQII", cputype, cpusubtype, cur, len(blob), 4, 0))
        else:
            entries.extend(struct.pack(">IIIII", cputype, cpusubtype, cur, len(blob), 4))
        body.extend(blob)
        pad = (-len(blob)) % 16
        body.extend(bytes(pad))
        cur += len(blob) + pad
    return bytes(entries) + bytes(body)


def make_synthetic_safetensors() -> bytes:
    """Build a structurally valid synthetic safetensors file with a 35-element F32 ranker."""
    header = json.dumps(
        {"ranker": {"dtype": "F32", "shape": [35], "data_offsets": [0, 140]}},
        separators=(",", ":"),
    ).encode("utf-8")
    payload = struct.pack("<35f", *[0.0] * 35)
    return struct.pack("<Q", len(header)) + header + payload


def make_synthetic_gguf() -> bytes:
    """Build a structurally valid synthetic GGUF v3 file matching macpulse.weights layout."""
    def _gstr(s: str) -> bytes:
        b = s.encode("utf-8")
        return struct.pack("<Q", len(b)) + b

    meta = {
        "general.architecture": "mirrxor_pulse_v04",
        "mirrxor_pulse_v04.source_sha256": "0" * 64,
    }
    hdr = bytearray(struct.pack("<4sIQQ", b"GGUF", 3, 1, len(meta)))
    for k, v in meta.items():
        hdr.extend(_gstr(k) + struct.pack("<I", 8) + _gstr(v))
    hdr.extend(_gstr("ranker") + struct.pack("<IQIQ", 1, 35, 0, 0))
    hdr.extend(bytes(-len(hdr) % 32))
    hdr.extend(struct.pack("<35f", *[0.0] * 35))
    return bytes(hdr)


def make_synthetic_metallib() -> bytes:
    return b"MTLB" + bytes(60)


def make_synthetic_haar_xml() -> bytes:
    return b'<?xml version="1.0"?>\n<opencv_storage><cascade/></opencv_storage>\n'


def _clang_compile_dylib(
    dest: Path,
    arch: str = "arm64",
    install_name: str = "@rpath/libstub.dylib",
    min_macos: str = "15.0",
    extra_flags: list[str] | None = None,
) -> None:
    src = dest.parent / f"_{dest.stem}_{arch}.c"
    src.write_text("int pulse_stub(void) { return 7; }\n", encoding="utf-8")
    try:
        cmd = [
            "clang", "-arch", arch, "-dynamiclib",
            f"-mmacosx-version-min={min_macos}",
            "-install_name", install_name,
            *(extra_flags or []),
            str(src), "-o", str(dest),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
    finally:
        src.unlink(missing_ok=True)


def _clang_compile_exec(
    dest: Path,
    arch: str = "arm64",
    min_macos: str = "15.0",
    link_dylib: Path | None = None,
    rpaths: list[str] | None = None,
) -> None:
    src = dest.parent / f"_{dest.stem}_{arch}.c"
    if link_dylib is not None:
        src.write_text("extern int pulse_stub(void); int main(void) { return pulse_stub() - 7; }\n", encoding="utf-8")
    else:
        src.write_text("int main(void) { return 0; }\n", encoding="utf-8")
    try:
        cmd = [
            "clang", "-arch", arch,
            f"-mmacosx-version-min={min_macos}",
            str(src),
        ]
        if link_dylib is not None:
            cmd.append(str(link_dylib))
        for rp in (rpaths or []):
            cmd.extend(["-Wl,-rpath," + rp])
        cmd.extend(["-o", str(dest)])
        subprocess.run(cmd, check=True, capture_output=True)
    finally:
        src.unlink(missing_ok=True)


def build_synthetic_bundle(root: Path, *, use_clang: bool = True) -> Path:
    """Create a clean, portable synthetic v2 arm64 Pulse.app bundle under ``root``."""
    app = root / "Pulse.app"
    contents = app / "Contents"
    macos = contents / "MacOS"
    fw = contents / "Frameworks"
    res = contents / "Resources"
    mlx_lib = fw / "mlx" / "lib"
    cv2_data = fw / "cv2" / "data"
    macpulse = fw / "macpulse"
    for d in (macos, fw, res, mlx_lib, cv2_data, macpulse):
        d.mkdir(parents=True, exist_ok=True)

    plist = {
        "CFBundleExecutable": "Pulse",
        "CFBundleIdentifier": "local.mirrxor.pulse",
        "CFBundleName": "Pulse",
        "CFBundlePackageType": "APPL",
        "CFBundleIconFile": "Pulse.icns",
        "LSMinimumSystemVersion": "15.0",
        "NSHighResolutionCapable": True,
        "NSCameraUsageDescription": "Measure a research pulse estimate locally after you press Start. No recording.",
        "NSCameraUseContinuityCameraDeviceType": True,
        "NSLocalNetworkUsageDescription": "Optional private Watch Reference pairing, only when you choose Link iPhone.",
    }
    with (contents / "Info.plist").open("wb") as f:
        plistlib.dump(plist, f)

    (res / "Pulse.icns").write_bytes(b"icns" + bytes(16))

    libmlx_path = mlx_lib / "libmlx.dylib"
    camera_path = fw / "Camera.dylib"
    exec_path = macos / "Pulse"

    if use_clang and shutil.which("clang"):
        _clang_compile_dylib(libmlx_path, arch="arm64", install_name="@rpath/libmlx.dylib")
        _clang_compile_dylib(camera_path, arch="arm64", install_name="@rpath/Camera.dylib")
        _clang_compile_exec(
            exec_path,
            arch="arm64",
            link_dylib=libmlx_path,
            rpaths=["@executable_path/../Frameworks", "@executable_path/../Frameworks/mlx/lib"],
        )
    else:
        libmlx_path.write_bytes(make_synthetic_macho(
            filetype=p._MH_DYLIB,
            install_name="@rpath/libmlx.dylib",
            deps=[(p._LC_LOAD_DYLIB, "/usr/lib/libSystem.B.dylib")],
        ))
        camera_path.write_bytes(make_synthetic_macho(
            filetype=p._MH_DYLIB,
            install_name="@rpath/Camera.dylib",
            deps=[
                (p._LC_LOAD_DYLIB, "/usr/lib/libSystem.B.dylib"),
                (p._LC_LOAD_DYLIB, "/System/Library/Frameworks/AVFoundation.framework/Versions/A/AVFoundation"),
            ],
            rpaths=["/usr/lib/swift"],
        ))
        exec_path.write_bytes(make_synthetic_macho(
            filetype=p._MH_EXECUTE,
            deps=[
                (p._LC_LOAD_DYLIB, "/usr/lib/libSystem.B.dylib"),
                (p._LC_LOAD_DYLIB, "@rpath/libmlx.dylib"),
            ],
            rpaths=["@executable_path/../Frameworks", "@executable_path/../Frameworks/mlx/lib"],
        ))
        exec_path.chmod(0o755)

    (mlx_lib / "mlx.metallib").write_bytes(make_synthetic_metallib())
    (cv2_data / "haarcascade_frontalface_default.xml").write_bytes(make_synthetic_haar_xml())
    (macpulse / "model.safetensors").write_bytes(make_synthetic_safetensors())
    (macpulse / "model.gguf").write_bytes(make_synthetic_gguf())
    return app


def _relocate_and_destroy_origin(origin_dir: Path, app_path: Path, dest_parent: Path) -> Path:
    """Archive via ditto like Build.command, extract to dest_parent, then delete origin_dir."""
    archive = dest_parent / "Pulse-v2-Mac-arm64.zip"
    ditto = shutil.which("ditto")
    if ditto:
        subprocess.run(
            [ditto, "-c", "-k", "--keepParent", "--norsrc", str(app_path), str(archive)],
            check=True,
            capture_output=True,
        )
        shutil.rmtree(origin_dir)
        subprocess.run([ditto, "-x", "-k", str(archive), str(dest_parent)], check=True, capture_output=True)
        archive.unlink()
    else:
        shutil.copytree(app_path, dest_parent / app_path.name, symlinks=True)
        shutil.rmtree(origin_dir)
    return dest_parent / app_path.name


class MachOParserTests(unittest.TestCase):
    def test_synthetic_thin_and_fat_variants(self):
        arm = make_synthetic_macho(
            cputype=p._CPU_TYPE_ARM64,
            filetype=p._MH_DYLIB,
            install_name="@rpath/liba.dylib",
            deps=[
                (p._LC_LOAD_DYLIB, "/usr/lib/libSystem.B.dylib"),
                (p._LC_LOAD_WEAK_DYLIB, "/usr/lib/swift/libswiftMetal.dylib"),
                (p._LC_REEXPORT_DYLIB, "@loader_path/libsub.dylib"),
                (p._LC_LOAD_UPWARD_DYLIB, "@rpath/libup.dylib"),
            ],
            rpaths=["@loader_path", "/usr/lib/swift"],
            min_macos=(15, 2, 0),
        )
        info = p.parse_macho_bytes(arm)
        self.assertIsNotNone(info)
        self.assertEqual(info.archs, ["arm64"])
        sl = info.arm64_slice()
        self.assertEqual(sl.install_name, "@rpath/liba.dylib")
        self.assertEqual(sl.min_macos, (15, 2, 0))
        self.assertEqual(sl.rpaths, ["@loader_path", "/usr/lib/swift"])
        self.assertEqual(
            [(d.cmd, d.path, d.weak) for d in sl.dependencies],
            [
                ("LC_LOAD_DYLIB", "/usr/lib/libSystem.B.dylib", False),
                ("LC_LOAD_WEAK_DYLIB", "/usr/lib/swift/libswiftMetal.dylib", True),
                ("LC_REEXPORT_DYLIB", "@loader_path/libsub.dylib", False),
                ("LC_LOAD_UPWARD_DYLIB", "@rpath/libup.dylib", False),
            ],
        )

        x64 = make_synthetic_macho(
            cputype=p._CPU_TYPE_X86_64,
            min_macos=(14, 0, 0),
            use_legacy_min_version=True,
        )
        for fat64 in (False, True):
            fat = make_synthetic_fat([(p._CPU_TYPE_ARM64, 0, arm), (p._CPU_TYPE_X86_64, 0, x64)], fat64=fat64)
            finfo = p.parse_macho_bytes(fat)
            self.assertIsNotNone(finfo)
            self.assertEqual(finfo.archs, ["arm64", "x86_64"])
            self.assertEqual(finfo.slices[1].min_macos, (14, 0, 0))

        # 32-bit i386 and arm64e must not satisfy standard userland arm64.
        i386 = make_synthetic_macho(cputype=p._CPU_TYPE_X86, is64=False)
        self.assertEqual(p.parse_macho_bytes(i386).archs, ["i386"])
        self.assertIsNone(p.parse_macho_bytes(i386).arm64_slice())

        arm64e = make_synthetic_macho(cputype=p._CPU_TYPE_ARM64, cpusubtype=p._CPU_SUBTYPE_ARM64E)
        self.assertEqual(p.parse_macho_bytes(arm64e).archs, ["arm64e"])
        self.assertIsNone(p.parse_macho_bytes(arm64e).arm64_slice())

    def test_java_class_not_misclassified_as_fat_macho(self):
        # Java .class files start with 0xCAFEBABE followed by minor=0, major=65 (Java 21).
        fake_class = struct.pack(">IHH", 0xCAFEBABE, 0, 65) + bytes(64)
        self.assertIsNone(p.parse_macho_bytes(fake_class))

    @unittest.skipUnless(shutil.which("clang") and shutil.which("lipo") and shutil.which("otool"),
                         "Requires macOS clang/lipo/otool")
    def test_parity_with_otool_and_lipo_on_compiled_stubs(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            a = d / "liba_arm64.dylib"
            x = d / "liba_x86_64.dylib"
            u = d / "liba_univ.dylib"
            _clang_compile_dylib(a, arch="arm64", install_name="@rpath/liba.dylib", min_macos="15.0")
            _clang_compile_dylib(x, arch="x86_64", install_name="@rpath/liba.dylib", min_macos="15.0")
            subprocess.run(["lipo", "-create", str(a), str(x), "-output", str(u)], check=True)

            for path in (a, x, u):
                parsed = p.parse_macho(path)
                self.assertIsNotNone(parsed)
                expected_archs = subprocess.check_output(["lipo", "-archs", str(path)], text=True).split()
                self.assertEqual(parsed.archs, expected_archs)
                for sl in parsed.slices:
                    otool_lines = subprocess.check_output(
                        ["otool", "-arch", sl.arch, "-L", str(path)], text=True
                    ).splitlines()[1:]
                    expected_deps = [line.strip().split(" (", 1)[0] for line in otool_lines if line.strip()]
                    actual_all = ([sl.install_name] if sl.install_name else []) + [dep.path for dep in sl.dependencies]
                    self.assertEqual(actual_all, expected_deps)

    @unittest.skipUnless(shutil.which("swiftc") and shutil.which("lipo"), "Requires swiftc and lipo")
    def test_real_camera_swift_compile_and_install_name_advisory(self):
        camera_srcs = [
            str(REPO_ROOT / "mac_app" / "Camera.swift"),
            str(REPO_ROOT / "mac_app" / "CameraISPGuard.swift"),
            str(REPO_ROOT / "mac_app" / "VisionFaceROI.swift"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / ".private").mkdir()
            # Reproduce Build.command's exact swiftc invocation in an isolated temp dir.
            subprocess.run(
                ["swiftc", "-O", "-emit-library", "-target", "arm64-apple-macos15.0",
                 "-o", ".private/Camera.dylib", *camera_srcs],
                cwd=d, check=True, capture_output=True,
            )
            built = d / ".private" / "Camera.dylib"
            info = p.parse_macho(built)
            self.assertIsNotNone(info)
            self.assertEqual(info.archs, ["arm64"])
            sl = info.arm64_slice()
            self.assertEqual(sl.min_macos, (15, 0, 0))
            self.assertEqual(sl.install_name, ".private/Camera.dylib")
            self.assertTrue(all(p.is_allowed_system_path(dep.path) for dep in sl.dependencies))
            self.assertTrue(all(p.is_allowed_system_path(rp) for rp in sl.rpaths))

            # Placing that dylib into a synthetic bundle passes with 0 errors and emits the
            # expected build_relative_install_name warning; setting @rpath/Camera.dylib clears it.
            app = build_synthetic_bundle(d / "b1", use_clang=False)
            shutil.copy2(built, app / "Contents" / "Frameworks" / "Camera.dylib")
            rep = p.check_bundle(app)
            self.assertTrue(rep.ok, rep.findings)
            self.assertIn("build_relative_install_name", {w.code for w in rep.warnings})

            clean_dylib = d / "Camera_clean.dylib"
            subprocess.run(
                ["swiftc", "-O", "-emit-library", "-target", "arm64-apple-macos15.0",
                 "-Xlinker", "-install_name", "-Xlinker", "@rpath/Camera.dylib",
                 "-o", str(clean_dylib), *camera_srcs],
                cwd=d, check=True, capture_output=True,
            )
            shutil.copy2(clean_dylib, app / "Contents" / "Frameworks" / "Camera.dylib")
            rep_clean = p.check_bundle(app)
            self.assertTrue(rep_clean.ok, rep_clean.findings)
            self.assertEqual(rep_clean.warnings, [])


class SourceAuditTests(unittest.TestCase):
    def test_repo_source_passes_cleanly(self):
        rep = p.check_source(REPO_ROOT)
        self.assertTrue(rep.ok, rep.findings)
        self.assertEqual(rep.warnings, [], rep.warnings)
        self.assertEqual(rep.stats["source_files_scanned"], len(p.SOURCE_FILES_TO_SCAN))

    def test_source_mutations_caught_before_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy_root = Path(tmp) / "repo"
            (copy_root / "mac_app").mkdir(parents=True)
            for rel in p.SOURCE_FILES_TO_SCAN:
                src = REPO_ROOT / rel
                dst = copy_root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

            # 1. Wrong target_arch in Pulse.spec
            spec = copy_root / "mac_app" / "Pulse.spec"
            orig_spec = spec.read_text(encoding="utf-8")
            spec.write_text(orig_spec.replace('target_arch="arm64"', 'target_arch="x86_64"'), encoding="utf-8")
            self.assertIn("wrong_spec_arch", {e.code for e in p.check_source(copy_root).errors})

            # 2. Missing camera usage description
            spec.write_text(orig_spec.replace("NSCameraUsageDescription", "NSOtherKey"), encoding="utf-8")
            self.assertIn("missing_camera_permission", {e.code for e in p.check_source(copy_root).errors})

            # 3. Continuity camera disabled
            spec.write_text(
                orig_spec.replace('"NSCameraUseContinuityCameraDeviceType": True',
                                  '"NSCameraUseContinuityCameraDeviceType": False'),
                encoding="utf-8",
            )
            self.assertIn("missing_continuity_camera_key", {e.code for e in p.check_source(copy_root).errors})

            # 4. Missing model.gguf in Pulse.spec
            spec.write_text(orig_spec.replace('"model.gguf"', '"other.bin"'), encoding="utf-8")
            self.assertIn("missing_model_spec", {e.code for e in p.check_source(copy_root).errors})

            # 5. Studio absolute path leaked into Pulse.spec
            spec.write_text(orig_spec + '\n# /Users/studio/mirror/.private\n', encoding="utf-8")
            self.assertIn("studio_absolute_path", {e.code for e in p.check_source(copy_root).errors})
            spec.write_text(orig_spec, encoding="utf-8")

            # 6. Build.command swiftc target dropped
            build = copy_root / "mac_app" / "Build.command"
            orig_build = build.read_text(encoding="utf-8")
            build.write_text(orig_build.replace("-target arm64-apple-macos15.0", ""), encoding="utf-8")
            self.assertIn("missing_swift_target", {e.code for e in p.check_source(copy_root).errors})

            # 7. Build.command install_name dropped
            build.write_text(
                orig_build.replace("-Xlinker -install_name -Xlinker @rpath/Camera.dylib ", ""),
                encoding="utf-8",
            )
            self.assertIn("missing_camera_install_name", {e.code for e in p.check_source(copy_root).errors})

            # 8. Build.command portability --relocate dropped
            build.write_text(orig_build.replace("--relocate", ""), encoding="utf-8")
            self.assertIn("portability_check_not_wired", {e.code for e in p.check_source(copy_root).errors})

            # 9. Build.command portability check moved after ditto
            lines = orig_build.splitlines()
            port_line = next(l for l in lines if "mac_app.portability" in l)
            reordered = [l for l in lines if l != port_line]
            ditto_idx = next(i for i, l in enumerate(reordered) if l.strip().startswith("ditto "))
            reordered.insert(ditto_idx + 1, port_line)
            build.write_text("\n".join(reordered) + "\n", encoding="utf-8")
            self.assertIn("portability_check_after_ditto", {e.code for e in p.check_source(copy_root).errors})


class BuildCommandWiringTests(unittest.TestCase):
    """Exercise the exact swiftc and portability gate lines wired into mac_app/Build.command."""

    def _build_lines(self) -> list[str]:
        return (REPO_ROOT / "mac_app" / "Build.command").read_text(encoding="utf-8").splitlines()

    @unittest.skipUnless(shutil.which("zsh"), "Requires zsh")
    def test_build_command_zsh_syntax(self):
        r = subprocess.run(
            ["zsh", "-n", str(REPO_ROOT / "mac_app" / "Build.command")],
            capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    @unittest.skipUnless(shutil.which("zsh"), "Requires zsh")
    def test_build_command_stops_at_the_first_failed_step(self):
        """Run the whole script with a stand-in for every tool. Nothing is installed, built, signed or packaged."""
        steps = [
            "-m pip install",
            "mac_app.test_loop",
            "sandbox-exec -D PRIVATE=",
            # The caller's settings below try to make this optional and point it elsewhere.
            "mac_app.test_real_model_parity [1 .private/macpulse]",
            "swiftc", "mac_app/icon.py", "iconutil", "-m PyInstaller", "-m mac_app.portability",
            "codesign --verify", "Pulse --check", "ditto",
        ]
        stand_in = """#!/bin/sh
call="${0##*/} $*"
case "$call" in
  uname*) echo arm64; exit;;
  *test_real_model_parity*) call="$call [$MIRRXOR_REQUIRE_REAL_MODELS $MIRRXOR_REAL_MODEL_DIR]";;
esac
echo "$call" >> "$CALLS"
case "$call" in *"$FAIL"*) exit 1;; esac
"""

        def build(fail="no step", weights=True):
            with tempfile.TemporaryDirectory(prefix="pulse_build_") as tmp:
                root = Path(tmp)
                for tool in ("tools/uname", "tools/sandbox-exec", "tools/swiftc", "tools/iconutil",
                             "tools/codesign", "tools/ditto", ".private/package/bin/python",
                             ".private/v2/dist/Pulse.app/Contents/MacOS/Pulse"):
                    path = root / tool
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(stand_in, encoding="utf-8")
                    path.chmod(0o755)
                (root / "mac_app").mkdir()
                shutil.copy2(REPO_ROOT / "mac_app" / "Build.command", root / "mac_app")
                shutil.copy2(REPO_ROOT / "mac_app" / "offline.sb", root / "mac_app")
                (root / ".private" / "macpulse").mkdir()
                for name in ("model.safetensors", "model.gguf") if weights else ():
                    (root / ".private" / "macpulse" / name).touch()
                calls = root / "calls"
                calls.touch()
                proc = subprocess.run(
                    [shutil.which("zsh"), "-f", "mac_app/Build.command"], cwd=root, capture_output=True, text=True,
                    # No other tool is on PATH, so the script could not reach a real one.
                    env=dict(PATH=str(root / "tools"), HOME=tmp, CALLS=str(calls), FAIL=fail,
                             MIRRXOR_REQUIRE_REAL_MODELS="0", MIRRXOR_REAL_MODEL_DIR="/elsewhere"),
                )
                root_real = str(root.resolve())
                recorded = [line.replace(root_real, "<ROOT>") for line in calls.read_text(encoding="utf-8").splitlines()]
                return proc.returncode, recorded, proc.stderr

        code, calls, err = build()
        self.assertEqual((code, err, len(calls)), (0, "", len(steps)), calls)
        for step, call in zip(steps, calls):
            self.assertIn(step, call)
        soak_call = calls[2]
        self.assertIn("-f mac_app/offline.sb", soak_call)
        self.assertIn(".private/macpulse", soak_call)
        self.assertIn("-m unittest mac_app.test_soak", soak_call)
        for i, step in enumerate(steps):
            with self.subTest(failed=step):
                code, stopped, _ = build(fail=step)
                self.assertNotEqual(code, 0)
                self.assertEqual(stopped, calls[:i + 1])  # Nothing after the failed step ran.
        self.assertEqual(build(weights=False)[:2], (1, []))
        for module in (
            "mac_app.test_mlx_guardrails",
            "mac_app.test_awb_guard",
            "mac_app.test_camera_isp_guard",
            "mac_app.test_face_lock",
            "mac_app.test_short_window_pos",
            "mac_app.test_lag_align_v3",
            "mac_app.test_vision_roi_integration",
            "mac_app.test_loop",
            "mac_app.test_close",
            "mac_app.test_comparison",
            "mac_app.test_lan",
            "mac_app.test_session_quality",
            "mac_app.test_v4_interactions",
        ):  # All required on the main unit suite line.
            self.assertEqual(build(fail=module)[1], calls[:2])
        # Simulated failure in mac_app.test_soak stops the build cleanly before parity, swiftc, PyInstaller, and ditto.
        soak_code, soak_stopped, _ = build(fail="mac_app.test_soak")
        self.assertNotEqual(soak_code, 0)
        self.assertEqual(soak_stopped, calls[:3])

    @unittest.skipUnless(shutil.which("zsh") and shutil.which("sandbox-exec"), "Requires zsh and sandbox-exec")
    def test_build_command_soak_line_runs_under_real_offline_sandbox_and_halts_on_failure(self):
        """Execute the exact sandbox-exec soak line from Build.command against a staged .private/package python."""
        import ctypes
        if ctypes.CDLL(None).sandbox_check(os.getpid(), None, 0):
            self.skipTest("already in a sandbox, which cannot start another")
        soak_line = next(l.strip() for l in self._build_lines() if "mac_app.test_soak" in l)
        self.assertIn("sandbox-exec", soak_line)
        self.assertIn("mac_app/offline.sb", soak_line)

        def run_soak_gate(should_fail: bool) -> tuple[int, bool, str]:
            with tempfile.TemporaryDirectory(prefix="pulse_soak_gate_") as tmp:
                root = Path(tmp).resolve()
                (root / ".private" / "macpulse").mkdir(parents=True)
                (root / ".private" / "macpulse" / "model.gguf").write_bytes(b"SECRET")
                pkg_bin = root / ".private" / "package" / "bin"
                pkg_bin.mkdir(parents=True)
                py_wrap = pkg_bin / "python"
                py_wrap.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} \"$@\"\n", encoding="utf-8")
                py_wrap.chmod(0o755)
                (root / "mac_app").mkdir()
                shutil.copy2(REPO_ROOT / "mac_app" / "offline.sb", root / "mac_app")
                (root / "mac_app" / "__init__.py").write_text("", encoding="utf-8")
                # Synthetic mac_app.test_soak verifying .private/macpulse is denied under offline.sb.
                body = (
                    "import unittest\n"
                    "class SyntheticSoak(unittest.TestCase):\n"
                    "    def test_private_weights_denied_under_offline_sb(self):\n"
                    "        with self.assertRaises(PermissionError):\n"
                    "            open('.private/macpulse/model.gguf', 'rb').read()\n"
                    + ("        self.fail('simulated soak failure')\n" if should_fail else "")
                )
                (root / "mac_app" / "test_soak.py").write_text(body, encoding="utf-8")
                marker = root / "after_soak_ran"
                script = "\n".join([
                    "set -eu",
                    'py=".private/package/bin/python"',
                    soak_line,
                    f"touch {shlex.quote(str(marker))}",
                ])
                proc = subprocess.run(
                    [shutil.which("zsh"), "-f", "-c", script],
                    cwd=root, capture_output=True, text=True,
                )
                return proc.returncode, marker.exists(), proc.stderr

        pass_code, pass_after, pass_err = run_soak_gate(should_fail=False)
        self.assertEqual(pass_code, 0, pass_err)
        self.assertTrue(pass_after)

        fail_code, fail_after, _ = run_soak_gate(should_fail=True)
        self.assertNotEqual(fail_code, 0)
        self.assertFalse(fail_after)

    @unittest.skipUnless(shutil.which("swiftc") and shutil.which("otool") and shutil.which("lipo"),
                         "Requires swiftc, otool, and lipo")
    def test_build_command_swiftc_line_compiles_expected_metadata(self):
        swiftc_line = next(
            l.strip() for l in self._build_lines() if l.strip().startswith("swiftc ")
        )
        tokens = shlex.split(swiftc_line)
        self.assertIn("@rpath/Camera.dylib", tokens)
        with tempfile.TemporaryDirectory(prefix="pulse_swiftc_") as tmp:
            d = Path(tmp)
            (d / ".private").mkdir()
            (d / "mac_app").mkdir()
            for tok in tokens:
                if tok.endswith(".swift"):
                    src = REPO_ROOT / tok
                    dst = d / tok
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
            subprocess.run(tokens, cwd=d, check=True, capture_output=True, text=True)

            built = d / ".private" / "Camera.dylib"
            self.assertTrue(built.is_file())
            archs = subprocess.check_output(["lipo", "-archs", str(built)], text=True).split()
            self.assertEqual(archs, ["arm64"])
            otool_id = subprocess.check_output(["otool", "-D", str(built)], text=True).splitlines()[1].strip()
            self.assertEqual(otool_id, "@rpath/Camera.dylib")

            info = p.parse_macho(built)
            self.assertIsNotNone(info)
            self.assertEqual(info.archs, ["arm64"])
            sl = info.arm64_slice()
            self.assertEqual(sl.install_name, "@rpath/Camera.dylib")
            self.assertEqual(sl.min_macos, (15, 0, 0))
            self.assertTrue(all(p.is_allowed_system_path(dep.path) for dep in sl.dependencies))
            self.assertTrue(all(p.is_allowed_system_path(rp) for rp in sl.rpaths))

            app = build_synthetic_bundle(d / "bundle", use_clang=False)
            shutil.copy2(built, app / "Contents" / "Frameworks" / "Camera.dylib")
            rep = p.relocate_and_check(app)
            self.assertTrue(rep.ok, rep.findings)
            self.assertEqual(rep.warnings, [])

    @unittest.skipUnless(shutil.which("zsh"), "Requires zsh")
    def test_build_command_relocation_gate_pass_and_fail_before_ditto(self):
        lines = [l.strip() for l in self._build_lines()]
        port_line = next(l for l in lines if "mac_app.portability" in l)
        ditto_line = next(l for l in lines if l.startswith("ditto "))
        self.assertLess(lines.index(port_line), lines.index(ditto_line))

        def run_gate(mutate_fn=None) -> tuple[subprocess.CompletedProcess, bool]:
            with tempfile.TemporaryDirectory(prefix="pulse_gate_") as tmp:
                stage = Path(tmp)
                # Copy only public packaging source files into the temporary staging tree.
                for rel in p.SOURCE_FILES_TO_SCAN:
                    dst = stage / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(REPO_ROOT / rel, dst)
                v2_dist = stage / ".private" / "v2" / "dist"
                v2_dist.mkdir(parents=True)
                app = build_synthetic_bundle(v2_dist, use_clang=True)
                if mutate_fn is not None:
                    mutate_fn(app)

                # Execute the exact wired portability line and ditto line under zsh -eu.
                script = "\n".join([
                    "set -eu",
                    f"py={shlex.quote(sys.executable)}",
                    port_line,
                    "cd .private/v2",
                    ditto_line,
                ])
                env = dict(os.environ)
                env["PYTHONPATH"] = str(REPO_ROOT) + (
                    os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
                )
                proc = subprocess.run(
                    ["zsh", "-c", script],
                    cwd=stage, env=env, capture_output=True, text=True,
                )
                zip_created = (stage / ".private" / "v2" / "Pulse-v2-Mac-arm64.zip").is_file()
                return proc, zip_created

        # Success path: clean synthetic arm64 bundle passes gate and produces the ZIP.
        ok_proc, ok_zip = run_gate()
        self.assertEqual(ok_proc.returncode, 0, ok_proc.stdout + ok_proc.stderr)
        self.assertIn("[PASS] bundle (relocated)", ok_proc.stdout)
        self.assertTrue(ok_zip)

        # Failing paths: gate aborts before ditto so no ZIP is produced.
        def bad_studio_path(app: Path):
            (app / "Contents/Frameworks/qt.conf").write_text(
                "[Paths]\nPrefix = /opt/homebrew/share/qt\n", encoding="utf-8"
            )

        def bad_x86_camera(app: Path):
            (app / "Contents/Frameworks/Camera.dylib").write_bytes(
                make_synthetic_macho(cputype=p._CPU_TYPE_X86_64, install_name="@rpath/Camera.dylib")
            )

        def bad_missing_camera_plist(app: Path):
            pl = app / "Contents/Info.plist"
            data = plistlib.loads(pl.read_bytes())
            del data["NSCameraUsageDescription"]
            pl.write_bytes(plistlib.dumps(data))

        def bad_missing_model(app: Path):
            (app / "Contents/Frameworks/macpulse/model.gguf").unlink()

        for expected_code, mutator in (
            ("studio_absolute_path", bad_studio_path),
            ("wrong_arch", bad_x86_camera),
            ("missing_camera_permission", bad_missing_camera_plist),
            ("missing_model_asset", bad_missing_model),
        ):
            fail_proc, fail_zip = run_gate(mutator)
            self.assertNotEqual(fail_proc.returncode, 0, f"Expected failure for {expected_code}")
            self.assertIn(expected_code, fail_proc.stdout)
            self.assertFalse(fail_zip, f"ditto ZIP must not be created when {expected_code} fails")


class RelocatedBundleMutationMatrixTests(unittest.TestCase):
    """Decisive test: clean relocated arm64 bundle passes; every single-defect mutation fails."""

    def _run_case(self, mutate_fn=None, *, use_clang: bool = True) -> p.Report:
        with tempfile.TemporaryDirectory(prefix="pulse_matrix_") as tmp:
            base = Path(tmp)
            origin = base / "studio_origin"
            target = base / "clean_mac_target"
            origin.mkdir()
            target.mkdir()
            app = build_synthetic_bundle(origin, use_clang=use_clang)
            if mutate_fn is not None:
                mutate_fn(app, origin)
            relocated = _relocate_and_destroy_origin(origin, app, target)
            self.assertFalse(origin.exists())
            rep = p.check_bundle(relocated)
            rep.relocated = True
            return rep

    def test_clean_relocated_bundle_passes(self):
        rep = self._run_case(use_clang=True)
        self.assertTrue(rep.ok, rep.findings)
        self.assertEqual(rep.warnings, [])
        self.assertGreaterEqual(rep.stats["macho_binaries"], 3)
        self.assertEqual(rep.stats["min_macos_limit"], "15.0")

    def test_studio_absolute_paths_detected_in_macho_plist_configs_and_symlinks(self):
        # M1: LC_LOAD_DYLIB pointing to /opt/homebrew/...
        def m_homebrew_dep(app: Path, _origin: Path):
            (app / "Contents/Frameworks/Camera.dylib").write_bytes(make_synthetic_macho(
                filetype=p._MH_DYLIB,
                install_name="@rpath/Camera.dylib",
                deps=[
                    (p._LC_LOAD_DYLIB, "/usr/lib/libSystem.B.dylib"),
                    (p._LC_LOAD_DYLIB, "/opt/homebrew/opt/opencv/lib/libopencv_core.dylib"),
                ],
            ))
        rep = self._run_case(m_homebrew_dep)
        self.assertIn("studio_absolute_path", {e.code for e in rep.errors})

        # M2: LC_LOAD_DYLIB pointing to /Users/studio/...
        def m_users_dep(app: Path, _origin: Path):
            (app / "Contents/Frameworks/mlx/lib/libmlx.dylib").write_bytes(make_synthetic_macho(
                filetype=p._MH_DYLIB,
                install_name="@rpath/libmlx.dylib",
                deps=[(p._LC_LOAD_DYLIB, "/Users/studio/.local/lib/libpython3.13.dylib")],
            ))
        rep = self._run_case(m_users_dep)
        self.assertIn("studio_absolute_path", {e.code for e in rep.errors})

        # M3: LC_RPATH pointing to /Volumes/StudioBuild/...
        def m_studio_rpath(app: Path, _origin: Path):
            (app / "Contents/Frameworks/Camera.dylib").write_bytes(make_synthetic_macho(
                filetype=p._MH_DYLIB,
                install_name="@rpath/Camera.dylib",
                deps=[(p._LC_LOAD_DYLIB, "/usr/lib/libSystem.B.dylib")],
                rpaths=["/Volumes/StudioBuild/.private"],
            ))
        rep = self._run_case(m_studio_rpath)
        self.assertIn("studio_absolute_path", {e.code for e in rep.errors})

        # M4: LC_ID_DYLIB pointing to /Users/studio/...
        def m_studio_id(app: Path, _origin: Path):
            (app / "Contents/Frameworks/Camera.dylib").write_bytes(make_synthetic_macho(
                filetype=p._MH_DYLIB,
                install_name="/Users/studio/mirror/.private/Camera.dylib",
                deps=[(p._LC_LOAD_DYLIB, "/usr/lib/libSystem.B.dylib")],
            ))
        rep = self._run_case(m_studio_id)
        self.assertIn("studio_absolute_path", {e.code for e in rep.errors})

        # M5: Studio path inside Info.plist
        def m_plist_path(app: Path, _origin: Path):
            pl = app / "Contents/Info.plist"
            data = plistlib.loads(pl.read_bytes())
            data["PulseBuildHostPath"] = "/Users/studio/mirror/.private/package"
            pl.write_bytes(plistlib.dumps(data))
        rep = self._run_case(m_plist_path)
        self.assertIn("studio_absolute_path", {e.code for e in rep.errors})

        # M6: Studio path inside qt.conf
        def m_qt_conf(app: Path, _origin: Path):
            (app / "Contents/Frameworks/qt.conf").write_text(
                "[Paths]\nPrefix = /opt/homebrew/share/qt\n", encoding="utf-8"
            )
        rep = self._run_case(m_qt_conf)
        self.assertIn("studio_absolute_path", {e.code for e in rep.errors})

        # M7: Absolute symlink to origin build dir (works before relocation, breaks after!)
        def m_abs_symlink(app: Path, origin: Path):
            ext = origin / "external_model.gguf"
            ext.write_bytes(make_synthetic_gguf())
            target = app / "Contents/Frameworks/macpulse/model.gguf"
            target.unlink()
            os.symlink(str(ext), target)
        rep = self._run_case(m_abs_symlink)
        codes = {e.code for e in rep.errors}
        self.assertIn("absolute_symlink", codes)
        self.assertIn("studio_absolute_path", codes)
        self.assertIn("missing_model_asset", codes)

        # M8: Relative symlink escaping bundle
        def m_rel_escape_symlink(app: Path, origin: Path):
            ext = origin / "outside_Camera.dylib"
            shutil.copy2(app / "Contents/Frameworks/Camera.dylib", ext)
            cam = app / "Contents/Frameworks/Camera.dylib"
            cam.unlink()
            os.symlink("../../../outside_Camera.dylib", cam)
        rep = self._run_case(m_rel_escape_symlink)
        self.assertIn("symlink_escapes_bundle", {e.code for e in rep.errors})

        # M8b: Valid in-bundle relative symlinks (PyInstaller Resources + framework Current) pass;
        # broken in-bundle relative symlink fails.
        def m_valid_internal_symlinks(app: Path, _origin: Path):
            os.symlink("../Frameworks/macpulse/model.gguf", app / "Contents/Resources/model.gguf")
            fw_ver = app / "Contents/Frameworks/Stub.framework/Versions/A"
            fw_ver.mkdir(parents=True)
            (fw_ver / "Stub.txt").write_text("ok", encoding="utf-8")
            os.symlink("A", app / "Contents/Frameworks/Stub.framework/Versions/Current")
        rep_ok = self._run_case(m_valid_internal_symlinks)
        self.assertTrue(rep_ok.ok, rep_ok.findings)
        self.assertEqual(rep_ok.stats["symlinks_checked"], 2)

        def m_broken_internal_symlink(app: Path, _origin: Path):
            os.symlink("../Frameworks/does_not_exist.dat", app / "Contents/Resources/dangling.dat")
        rep_broken = self._run_case(m_broken_internal_symlink)
        self.assertIn("broken_symlink", {e.code for e in rep_broken.errors})

    def test_missing_or_wrong_arch_native_dependencies_and_deployment_target(self):
        # M9: Unresolved @rpath dependency
        def m_missing_rpath(app: Path, _origin: Path):
            (app / "Contents/Frameworks/Camera.dylib").write_bytes(make_synthetic_macho(
                filetype=p._MH_DYLIB,
                install_name="@rpath/Camera.dylib",
                deps=[
                    (p._LC_LOAD_DYLIB, "/usr/lib/libSystem.B.dylib"),
                    (p._LC_LOAD_DYLIB, "@rpath/libmissing_dep.dylib"),
                ],
                rpaths=["@loader_path"],
            ))
        rep = self._run_case(m_missing_rpath)
        self.assertIn("missing_native_dependency", {e.code for e in rep.errors})

        # M10: Missing Camera.dylib
        def m_missing_camera(app: Path, _origin: Path):
            (app / "Contents/Frameworks/Camera.dylib").unlink()
        rep = self._run_case(m_missing_camera)
        self.assertIn("missing_native_dependency", {e.code for e in rep.errors})

        # M11: Wrong-arch x86_64 Camera.dylib (compiled with clang when available)
        def m_x86_camera(app: Path, _origin: Path):
            cam = app / "Contents/Frameworks/Camera.dylib"
            if shutil.which("clang"):
                _clang_compile_dylib(cam, arch="x86_64", install_name="@rpath/Camera.dylib")
            else:
                cam.write_bytes(make_synthetic_macho(cputype=p._CPU_TYPE_X86_64))
        rep = self._run_case(m_x86_camera)
        self.assertIn("wrong_arch", {e.code for e in rep.errors})

        # M12: Wrong-arch x86_64 main executable
        def m_x86_exec(app: Path, _origin: Path):
            exe = app / "Contents/MacOS/Pulse"
            if shutil.which("clang"):
                _clang_compile_exec(exe, arch="x86_64")
            else:
                exe.write_bytes(make_synthetic_macho(cputype=p._CPU_TYPE_X86_64, filetype=p._MH_EXECUTE))
                exe.chmod(0o755)
        rep = self._run_case(m_x86_exec)
        self.assertIn("wrong_arch", {e.code for e in rep.errors})

        # M13: Universal arm64 + x86_64 dylib passes cleanly
        def m_universal_camera(app: Path, origin: Path):
            cam = app / "Contents/Frameworks/Camera.dylib"
            if shutil.which("clang") and shutil.which("lipo"):
                a = origin / "cam_arm64.dylib"
                x = origin / "cam_x86_64.dylib"
                _clang_compile_dylib(a, arch="arm64", install_name="@rpath/Camera.dylib")
                _clang_compile_dylib(x, arch="x86_64", install_name="@rpath/Camera.dylib")
                subprocess.run(["lipo", "-create", str(a), str(x), "-output", str(cam)], check=True)
            else:
                cam.write_bytes(make_synthetic_fat([
                    (p._CPU_TYPE_ARM64, 0, make_synthetic_macho(cputype=p._CPU_TYPE_ARM64, install_name="@rpath/Camera.dylib")),
                    (p._CPU_TYPE_X86_64, 0, make_synthetic_macho(cputype=p._CPU_TYPE_X86_64, install_name="@rpath/Camera.dylib")),
                ]))
        rep = self._run_case(m_universal_camera)
        self.assertTrue(rep.ok, rep.findings)
        self.assertEqual(rep.stats["universal_binaries"], 1)

        # M14: Mach-O minos > LSMinimumSystemVersion (15.0)
        def m_minos_too_new(app: Path, _origin: Path):
            (app / "Contents/Frameworks/Camera.dylib").write_bytes(make_synthetic_macho(
                filetype=p._MH_DYLIB,
                install_name="@rpath/Camera.dylib",
                deps=[(p._LC_LOAD_DYLIB, "/usr/lib/libSystem.B.dylib")],
                min_macos=(16, 0, 0),
            ))
        rep = self._run_case(m_minos_too_new)
        self.assertIn("deployment_target_mismatch", {e.code for e in rep.errors})

        # M14b: arm64 executable referencing an x86_64-only bundled dependency via @rpath
        def m_wrong_arch_dep(app: Path, _origin: Path):
            (app / "Contents/Frameworks/mlx/lib/libmlx.dylib").write_bytes(make_synthetic_macho(
                cputype=p._CPU_TYPE_X86_64,
                filetype=p._MH_DYLIB,
                install_name="@rpath/libmlx.dylib",
            ))
        rep = self._run_case(m_wrong_arch_dep)
        codes = {e.code for e in rep.errors}
        self.assertIn("wrong_arch", codes)
        self.assertIn("wrong_arch_dependency", codes)

        # M14c: CWD-relative dependency path and bundle-escaping LC_RPATH
        def m_relative_dep_and_escaping_rpath(app: Path, _origin: Path):
            (app / "Contents/Frameworks/Camera.dylib").write_bytes(make_synthetic_macho(
                filetype=p._MH_DYLIB,
                install_name="@rpath/Camera.dylib",
                deps=[(p._LC_LOAD_DYLIB, ".private/libhelper.dylib")],
                rpaths=["@executable_path/../../../.."],
            ))
        rep = self._run_case(m_relative_dep_and_escaping_rpath)
        codes = {e.code for e in rep.errors}
        self.assertIn("relative_dependency_path", codes)
        self.assertIn("rpath_escapes_bundle", codes)

    def test_missing_camera_and_local_network_permission_strings(self):
        # M15: Missing NSCameraUsageDescription
        def m_no_cam_desc(app: Path, _origin: Path):
            pl = app / "Contents/Info.plist"
            data = plistlib.loads(pl.read_bytes())
            del data["NSCameraUsageDescription"]
            pl.write_bytes(plistlib.dumps(data))
        rep = self._run_case(m_no_cam_desc)
        self.assertIn("missing_camera_permission", {e.code for e in rep.errors})

        # M16: Continuity camera key False or omitted
        for mode in ("false", "delete"):
            def m_continuity(app: Path, _origin: Path, _mode=mode):
                pl = app / "Contents/Info.plist"
                data = plistlib.loads(pl.read_bytes())
                if _mode == "false":
                    data["NSCameraUseContinuityCameraDeviceType"] = False
                else:
                    del data["NSCameraUseContinuityCameraDeviceType"]
                pl.write_bytes(plistlib.dumps(data))
            rep = self._run_case(m_continuity)
            self.assertIn("missing_continuity_camera_key", {e.code for e in rep.errors})

        # M17: Blank NSLocalNetworkUsageDescription
        def m_blank_lan(app: Path, _origin: Path):
            pl = app / "Contents/Info.plist"
            data = plistlib.loads(pl.read_bytes())
            data["NSLocalNetworkUsageDescription"] = "   "
            pl.write_bytes(plistlib.dumps(data))
        rep = self._run_case(m_blank_lan)
        self.assertIn("missing_local_network_permission", {e.code for e in rep.errors})

    def test_missing_or_corrupt_model_and_runtime_assets_after_relocation(self):
        # M18: Missing model.safetensors
        rep = self._run_case(lambda app, _: (app / "Contents/Frameworks/macpulse/model.safetensors").unlink())
        self.assertIn("missing_model_asset", {e.code for e in rep.errors})

        # M19: Missing model.gguf
        rep = self._run_case(lambda app, _: (app / "Contents/Frameworks/macpulse/model.gguf").unlink())
        self.assertIn("missing_model_asset", {e.code for e in rep.errors})

        # M20: Corrupt safetensors and corrupt GGUF
        rep = self._run_case(lambda app, _: (app / "Contents/Frameworks/macpulse/model.safetensors").write_bytes(b"bad"))
        self.assertIn("invalid_model_asset", {e.code for e in rep.errors})
        rep = self._run_case(lambda app, _: (app / "Contents/Frameworks/macpulse/model.gguf").write_bytes(b"GGUF\x03\x00\x00\x00" + bytes(20)))
        self.assertIn("invalid_model_asset", {e.code for e in rep.errors})

        # M21: Missing and corrupt mlx.metallib
        rep = self._run_case(lambda app, _: (app / "Contents/Frameworks/mlx/lib/mlx.metallib").unlink())
        self.assertIn("missing_runtime_asset", {e.code for e in rep.errors})
        rep = self._run_case(lambda app, _: (app / "Contents/Frameworks/mlx/lib/mlx.metallib").write_bytes(b"NOPE1234"))
        self.assertIn("invalid_runtime_asset", {e.code for e in rep.errors})

        # M22: Missing and corrupt Haar cascade XML
        rep = self._run_case(lambda app, _: (app / "Contents/Frameworks/cv2/data/haarcascade_frontalface_default.xml").unlink())
        self.assertIn("missing_runtime_asset", {e.code for e in rep.errors})
        rep = self._run_case(lambda app, _: (app / "Contents/Frameworks/cv2/data/haarcascade_frontalface_default.xml").write_text("<not_closed", encoding="utf-8"))
        self.assertIn("invalid_runtime_asset", {e.code for e in rep.errors})

    def test_relocate_and_check_cli_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = build_synthetic_bundle(Path(tmp), use_clang=False)
            buf = io.StringIO()
            with patch("sys.stdout", buf):
                rc = p.main(["--source", str(REPO_ROOT), "--bundle", str(app), "--relocate", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(len(payload), 2)
            self.assertTrue(payload[0]["ok"])
            self.assertTrue(payload[1]["ok"])
            self.assertTrue(payload[1]["relocated"])

            # Mutate bundle and confirm CLI returns non-zero.
            (app / "Contents/Frameworks/macpulse/model.gguf").unlink()
            buf2 = io.StringIO()
            with patch("sys.stdout", buf2):
                rc_fail = p.main(["--bundle", str(app), "--relocate", "--json"])
            self.assertEqual(rc_fail, 1)
            fail_payload = json.loads(buf2.getvalue())
            self.assertFalse(fail_payload[0]["ok"])
            self.assertIn("missing_model_asset", {f["code"] for f in fail_payload[0]["findings"]})


if __name__ == "__main__":
    unittest.main()
