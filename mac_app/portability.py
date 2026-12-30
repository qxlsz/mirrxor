"""Offline portability checker for MirrXor Pulse v2 arm64 packaging.

Inspects public packaging source and/or a relocated macOS .app bundle using
only the Python standard library. Never accesses cameras, private user data,
signing credentials, or external networks.

Usage:
    python3 -m mac_app.portability --source .
    python3 -m mac_app.portability --bundle /path/to/Pulse.app --relocate
    python3 -m mac_app.portability --source . --bundle /path/to/Pulse.app --relocate --json
"""
from __future__ import annotations

import argparse
import ast
from dataclasses import asdict, dataclass, field
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any, Iterable, Sequence
import xml.etree.ElementTree as ET

# Mach-O magic constants (read big-endian from the first 4 bytes).
_MH_MAGIC_64_LE = 0xCFFAEDFE
_MH_MAGIC_64_BE = 0xFEEDFACF
_MH_MAGIC_32_LE = 0xCEFAEDFE
_MH_MAGIC_32_BE = 0xFEEDFACE
_FAT_MAGIC_32 = 0xCAFEBABE
_FAT_MAGIC_64 = 0xCAFEBABF

_CPU_TYPE_X86 = 7
_CPU_TYPE_X86_64 = 0x01000007
_CPU_TYPE_ARM = 12
_CPU_TYPE_ARM64 = 0x0100000C
_CPU_SUBTYPE_ARM64E = 2

_MH_EXECUTE = 2
_MH_DYLIB = 6
_MH_BUNDLE = 8

_LC_LOAD_DYLIB = 0x0000000C
_LC_ID_DYLIB = 0x0000000D
_LC_VERSION_MIN_MACOSX = 0x00000024
_LC_BUILD_VERSION = 0x00000032
_LC_RPATH = 0x8000001C
_LC_LOAD_WEAK_DYLIB = 0x80000018
_LC_REEXPORT_DYLIB = 0x8000001F
_LC_LAZY_LOAD_DYLIB = 0x00000020
_LC_LOAD_UPWARD_DYLIB = 0x80000023

_DYLIB_LOAD_CMDS = {
    _LC_LOAD_DYLIB: ("LC_LOAD_DYLIB", False),
    _LC_LOAD_WEAK_DYLIB: ("LC_LOAD_WEAK_DYLIB", True),
    _LC_REEXPORT_DYLIB: ("LC_REEXPORT_DYLIB", False),
    _LC_LAZY_LOAD_DYLIB: ("LC_LAZY_LOAD_DYLIB", False),
    _LC_LOAD_UPWARD_DYLIB: ("LC_LOAD_UPWARD_DYLIB", False),
}

_PLATFORM_MACOS = 1

# System absolute prefixes guaranteed on macOS 15+ without host developer installs.
ALLOWED_SYSTEM_PREFIXES = (
    "/System/Library/",
    "/usr/lib/",
)

# Host/Studio absolute path patterns that should never leak into a portable bundle.
STUDIO_PATH_PATTERNS = (
    re.compile(r"(?<![A-Za-z0-9_.-])/Users/[A-Za-z0-9._-]+(?:/[^\s'\"<>)\]}]+)?"),
    re.compile(r"(?<![A-Za-z0-9_.-])/Volumes/[A-Za-z0-9._-]+(?:/[^\s'\"<>)\]}]+)?"),
    re.compile(r"(?<![A-Za-z0-9_.-])/opt/homebrew(?:/[^\s'\"<>)\]}]+)?"),
    re.compile(r"(?<![A-Za-z0-9_.-])/opt/local(?:/[^\s'\"<>)\]}]+)?"),
    re.compile(r"(?<![A-Za-z0-9_.-])/usr/local/(?:Cellar|opt|lib|bin|include|share)(?:/[^\s'\"<>)\]}]+)?"),
    re.compile(r"(?<![A-Za-z0-9_.-])/Library/Frameworks/Python\.framework(?:/[^\s'\"<>)\]}]+)?"),
    re.compile(r"(?<![A-Za-z0-9_.-])/Library/Developer/CommandLineTools(?:/[^\s'\"<>)\]}]+)?"),
    re.compile(r"(?<![A-Za-z0-9_.-])/Applications/Xcode[^/\s'\"]*\.app(?:/[^\s'\"<>)\]}]+)?"),
    re.compile(r"(?<![A-Za-z0-9_.-])/nix/store/[^\s'\"<>)\]}]+"),
    re.compile(r"(?<![A-Za-z0-9_.-])/private/var/folders/[^\s'\"<>)\]}]+"),
)

# File extensions scanned for accidental Studio paths inside a bundle.
_TEXT_SCAN_SUFFIXES = {
    ".plist", ".pth", ".cfg", ".conf", ".ini", ".json", ".sh", ".command",
    ".pc", ".cmake", ".py", ".txt",
}
_TEXT_SCAN_NAMES = {"qt.conf", "pyvenv.cfg"}
_TEXT_SCAN_MAX_BYTES = 2 * 1024 * 1024

# Known third-party metadata files where CPython/pip records build flags passively.
_ADVISORY_TEXT_FILENAMES = {
    "RECORD", "direct_url.json", "INSTALLER",
}

EXPECTED_BUNDLE_ID = "local.mirrxor.pulse"
EXPECTED_MIN_MACOS = "15.0"
EXPECTED_EXECUTABLE = "Pulse"

REQUIRED_MODEL_ASSETS = (
    "macpulse/model.safetensors",
    "macpulse/model.gguf",
)
REQUIRED_RUNTIME_ASSETS = (
    "mlx/lib/mlx.metallib",
    "cv2/data/haarcascade_frontalface_default.xml",
)
REQUIRED_NATIVE_LIBS = (
    "Camera.dylib",
    "mlx/lib/libmlx.dylib",
)

SOURCE_FILES_TO_SCAN = (
    "mac_app/Pulse.spec",
    "mac_app/Build.command",
    "mac_app/Launch.command",
    "mac_app/native.py",
    "mac_app/capture.py",
    "mac_app/face_lock.py",
    "mac_app/short_window_pos.py",
    "mac_app/lag_align_v3.py",
    "mac_app/comparison.py",
    "mac_app/app.py",
    "mac_app/isp_guard_bridge.py",
    "mac_app/vision_roi_bridge.py",
    "mac_app/Camera.swift",
    "mac_app/CameraISPGuard.swift",
    "mac_app/VisionFaceROI.swift",
)


@dataclass
class Finding:
    severity: str  # "error" or "warning"
    code: str
    subject: str
    message: str


@dataclass
class MachODep:
    cmd: str
    path: str
    weak: bool


@dataclass
class MachOSlice:
    arch: str
    filetype: int
    install_name: str | None = None
    dependencies: list[MachODep] = field(default_factory=list)
    rpaths: list[str] = field(default_factory=list)
    min_macos: tuple[int, int, int] | None = None


@dataclass
class MachOInfo:
    path: Path
    slices: list[MachOSlice]

    @property
    def archs(self) -> list[str]:
        return [s.arch for s in self.slices]

    def arm64_slice(self) -> MachOSlice | None:
        for s in self.slices:
            if s.arch == "arm64":
                return s
        return None


@dataclass
class Report:
    scope: str
    target: str
    relocated: bool = False
    findings: list[Finding] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def add(self, severity: str, code: str, subject: str, message: str) -> None:
        self.findings.append(Finding(severity, code, subject, message))

    def to_dict(self) -> dict[str, Any]:
        return {
            "scope": self.scope,
            "target": self.target,
            "relocated": self.relocated,
            "ok": self.ok,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "stats": self.stats,
            "findings": [asdict(f) for f in self.findings],
        }


def parse_version(text: str) -> tuple[int, int, int]:
    parts = [int(p) for p in text.strip().split(".") if p.strip()]
    if not parts or len(parts) > 3:
        raise ValueError(f"Invalid version: {text!r}")
    while len(parts) < 3:
        parts.append(0)
    return (parts[0], parts[1], parts[2])


def format_version(ver: tuple[int, int, int]) -> str:
    return f"{ver[0]}.{ver[1]}" if ver[2] == 0 else f"{ver[0]}.{ver[1]}.{ver[2]}"


def _decode_packed_version(value: int) -> tuple[int, int, int]:
    return ((value >> 16) & 0xFFFF, (value >> 8) & 0xFF, value & 0xFF)


def _cpu_name(cputype: int, cpusubtype: int) -> str:
    sub = cpusubtype & 0x00FFFFFF
    if cputype == _CPU_TYPE_ARM64:
        return "arm64e" if sub == _CPU_SUBTYPE_ARM64E else "arm64"
    if cputype == _CPU_TYPE_X86_64:
        return "x86_64"
    if cputype == _CPU_TYPE_X86:
        return "i386"
    if cputype == _CPU_TYPE_ARM:
        return "arm"
    return f"cpu_0x{cputype:x}"


def _read_cstr(data: bytes, start: int, end: int) -> str:
    if start < 0 or start >= end or end > len(data):
        return ""
    nul = data.find(b"\x00", start, end)
    raw = data[start:nul if nul != -1 else end]
    return raw.decode("utf-8", errors="replace")


def _parse_macho_slice(data: bytes, offset: int, size: int) -> MachOSlice | None:
    if offset < 0 or size < 28 or offset + size > len(data):
        return None
    magic = struct.unpack_from(">I", data, offset)[0]
    if magic == _MH_MAGIC_64_LE:
        endian, is64 = "<", True
    elif magic == _MH_MAGIC_64_BE:
        endian, is64 = ">", True
    elif magic == _MH_MAGIC_32_LE:
        endian, is64 = "<", False
    elif magic == _MH_MAGIC_32_BE:
        endian, is64 = ">", False
    else:
        return None
    header_size = 32 if is64 else 28
    if size < header_size:
        return None
    _, cputype, cpusubtype, filetype, ncmds, sizeofcmds, _ = struct.unpack_from(
        endian + "7I", data, offset
    )
    end_cmds = offset + header_size + sizeofcmds
    if end_cmds > offset + size:
        return None
    sl = MachOSlice(arch=_cpu_name(cputype, cpusubtype), filetype=filetype)
    pos = offset + header_size
    for _ in range(ncmds):
        if pos + 8 > end_cmds:
            break
        cmd, cmdsize = struct.unpack_from(endian + "II", data, pos)
        if cmdsize < 8 or pos + cmdsize > end_cmds:
            break
        if cmd == _LC_ID_DYLIB and cmdsize >= 24:
            name_off = struct.unpack_from(endian + "I", data, pos + 8)[0]
            sl.install_name = _read_cstr(data, pos + name_off, pos + cmdsize)
        elif cmd in _DYLIB_LOAD_CMDS and cmdsize >= 24:
            name_off = struct.unpack_from(endian + "I", data, pos + 8)[0]
            dep_path = _read_cstr(data, pos + name_off, pos + cmdsize)
            cmd_name, weak = _DYLIB_LOAD_CMDS[cmd]
            sl.dependencies.append(MachODep(cmd=cmd_name, path=dep_path, weak=weak))
        elif cmd == _LC_RPATH and cmdsize >= 12:
            path_off = struct.unpack_from(endian + "I", data, pos + 8)[0]
            rpath = _read_cstr(data, pos + path_off, pos + cmdsize)
            if rpath:
                sl.rpaths.append(rpath)
        elif cmd == _LC_BUILD_VERSION and cmdsize >= 24:
            platform, minos, _sdk, _ntools = struct.unpack_from(endian + "4I", data, pos + 8)
            if platform == _PLATFORM_MACOS:
                sl.min_macos = _decode_packed_version(minos)
        elif cmd == _LC_VERSION_MIN_MACOSX and cmdsize >= 16:
            version, _sdk = struct.unpack_from(endian + "2I", data, pos + 8)
            if sl.min_macos is None:
                sl.min_macos = _decode_packed_version(version)
        pos += cmdsize
    return sl


def parse_macho_bytes(data: bytes, path: Path | None = None) -> MachOInfo | None:
    """Parse thin or universal Mach-O bytes. Returns None if not Mach-O."""
    if len(data) < 28:
        return None
    magic = struct.unpack_from(">I", data, 0)[0]
    slices: list[MachOSlice] = []
    if magic in (_MH_MAGIC_64_LE, _MH_MAGIC_64_BE, _MH_MAGIC_32_LE, _MH_MAGIC_32_BE):
        sl = _parse_macho_slice(data, 0, len(data))
        if sl is not None:
            slices.append(sl)
    elif magic == _FAT_MAGIC_32:
        nfat = struct.unpack_from(">I", data, 4)[0]
        # Disambiguate from Java .class files (which share 0xCAFEBABE magic).
        if 1 <= nfat <= 16 and 8 + nfat * 20 <= len(data):
            for i in range(nfat):
                _cpu, _sub, off, sz, _align = struct.unpack_from(">5I", data, 8 + i * 20)
                if off == 0 or off + sz > len(data):
                    return None
                sl = _parse_macho_slice(data, off, sz)
                if sl is None:
                    return None
                slices.append(sl)
    elif magic == _FAT_MAGIC_64:
        nfat = struct.unpack_from(">I", data, 4)[0]
        if 1 <= nfat <= 16 and 8 + nfat * 32 <= len(data):
            for i in range(nfat):
                _cpu, _sub, off, sz, _align, _res = struct.unpack_from(
                    ">IIQQII", data, 8 + i * 32
                )
                if off == 0 or off + sz > len(data):
                    return None
                sl = _parse_macho_slice(data, off, sz)
                if sl is None:
                    return None
                slices.append(sl)
    else:
        return None
    return MachOInfo(path=path or Path("<bytes>"), slices=slices) if slices else None


def parse_macho(path: Path) -> MachOInfo | None:
    """Inspect a regular file on disk and parse Mach-O metadata if applicable."""
    try:
        if path.is_symlink() or not path.is_file():
            return None
        with path.open("rb") as f:
            head = f.read(4)
            if len(head) < 4:
                return None
            magic = struct.unpack(">I", head)[0]
            if magic not in (
                _MH_MAGIC_64_LE, _MH_MAGIC_64_BE,
                _MH_MAGIC_32_LE, _MH_MAGIC_32_BE,
                _FAT_MAGIC_32, _FAT_MAGIC_64,
            ):
                return None
            f.seek(0)
            data = f.read()
    except OSError:
        return None
    return parse_macho_bytes(data, path=path)


def is_allowed_system_path(path_str: str) -> bool:
    return any(path_str.startswith(prefix) for prefix in ALLOWED_SYSTEM_PREFIXES)


def find_studio_paths(text: str) -> list[str]:
    hits: list[str] = []
    seen: set[str] = set()
    for pat in STUDIO_PATH_PATTERNS:
        for match in pat.finditer(text):
            val = match.group(0).rstrip(".,;:")
            if val not in seen:
                seen.add(val)
                hits.append(val)
    return hits


def _is_within(candidate: Path, root: Path) -> bool:
    try:
        candidate.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except ValueError:
        return False


def _rel_label(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _expand_dyld_token(raw: str, executable_dir: Path, loader_dir: Path) -> Path | None:
    if raw == "@executable_path":
        return executable_dir
    if raw.startswith("@executable_path/"):
        return executable_dir / raw[len("@executable_path/"):]
    if raw == "@loader_path":
        return loader_dir
    if raw.startswith("@loader_path/"):
        return loader_dir / raw[len("@loader_path/"):]
    return None


def _resolve_rpath_candidates(
    dep_path: str,
    rpaths: Sequence[str],
    executable_dir: Path,
    loader_dir: Path,
    exec_rpaths: Sequence[str],
) -> list[Path]:
    rel = dep_path[len("@rpath/"):]
    candidates: list[Path] = []
    seen: set[Path] = set()
    # Search loader's own LC_RPATH entries first, then main executable's LC_RPATHs
    # (matching macOS dyld rpath propagation from the main image).
    ordered: list[tuple[str, Path]] = [(rp, loader_dir) for rp in rpaths]
    ordered.extend((rp, executable_dir) for rp in exec_rpaths)
    for rp, base_dir in ordered:
        expanded = _expand_dyld_token(rp, executable_dir, base_dir)
        if expanded is None:
            continue
        cand = expanded / rel
        if cand not in seen:
            seen.add(cand)
            candidates.append(cand)
    return candidates


def _validate_safetensors(path: Path, verify_digest: bool = False) -> tuple[bool, str]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        return False, f"Unreadable safetensors file: {exc}"
    if len(data) < 10:
        return False, "Safetensors file is empty or truncated"
    header_len = struct.unpack_from("<Q", data, 0)[0]
    if header_len == 0 or 8 + header_len > len(data):
        return False, f"Invalid safetensors header length ({header_len} bytes for {len(data)}-byte file)"
    try:
        header = json.loads(data[8:8 + header_len].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return False, f"Malformed safetensors JSON header: {exc}"
    if not isinstance(header, dict) or "ranker" not in header:
        return False, "Safetensors header missing required 'ranker' tensor"
    ranker = header["ranker"]
    if not isinstance(ranker, dict):
        return False, "Safetensors 'ranker' metadata is invalid"
    if ranker.get("dtype") != "F32" or ranker.get("shape") != [35]:
        return False, f"Unexpected 'ranker' spec: dtype={ranker.get('dtype')!r}, shape={ranker.get('shape')!r}"
    offsets = ranker.get("data_offsets")
    if (
        not isinstance(offsets, list)
        or len(offsets) != 2
        or offsets[1] - offsets[0] != 35 * 4
        or 8 + header_len + offsets[1] > len(data)
    ):
        return False, f"Invalid 'ranker' data_offsets {offsets!r}"
    if verify_digest:
        from macpulse.weights import SOURCE_SHA
        if hashlib.sha256(data).hexdigest() != SOURCE_SHA:
            return False, "Safetensors SHA-256 does not match pinned macpulse.weights.SOURCE_SHA"
    return True, "ok"


def _read_gguf_str(data: bytes, pos: int) -> tuple[str, int]:
    if pos + 8 > len(data):
        raise ValueError("Truncated GGUF string length")
    length = struct.unpack_from("<Q", data, pos)[0]
    pos += 8
    if pos + length > len(data):
        raise ValueError("Truncated GGUF string payload")
    return data[pos:pos + length].decode("utf-8", errors="strict"), pos + length


def _validate_gguf(path: Path, verify_digest: bool = False) -> tuple[bool, str]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        return False, f"Unreadable GGUF file: {exc}"
    if len(data) < 24 or data[:4] != b"GGUF":
        return False, "File does not start with GGUF magic header"
    version, tensor_count, kv_count = struct.unpack_from("<IQQ", data, 4)
    if version != 3 or tensor_count != 1 or kv_count < 1 or kv_count > 64:
        return False, f"Unexpected GGUF header (version={version}, tensors={tensor_count}, kv={kv_count})"
    try:
        pos = 24
        metadata: dict[str, Any] = {}
        for _ in range(kv_count):
            key, pos = _read_gguf_str(data, pos)
            if pos + 4 > len(data):
                return False, "Truncated GGUF metadata value type"
            vtype = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            if vtype != 8:  # GGUF_TYPE_STRING used by canonical macpulse schema
                return False, f"Unexpected GGUF metadata type {vtype} for key {key!r}"
            val, pos = _read_gguf_str(data, pos)
            metadata[key] = val
        if metadata.get("general.architecture") != "mirrxor_pulse_v04":
            return False, f"Unexpected GGUF general.architecture {metadata.get('general.architecture')!r}"
        tensor_name, pos = _read_gguf_str(data, pos)
        if pos + 24 > len(data):
            return False, "Truncated GGUF tensor info"
        ndims, dim0, ggml_type, tensor_offset = struct.unpack_from("<IQIQ", data, pos)
        pos += 24
    except (ValueError, UnicodeDecodeError) as exc:
        return False, f"Malformed GGUF header: {exc}"
    if tensor_name != "ranker" or ndims != 1 or dim0 != 35 or ggml_type != 0 or tensor_offset != 0:
        return False, (
            f"Unexpected GGUF tensor spec (name={tensor_name!r}, ndims={ndims}, "
            f"dim0={dim0}, type={ggml_type}, offset={tensor_offset})"
        )
    aligned = pos + (-pos % 32)
    if len(data) != aligned + 140:
        return False, f"Unexpected GGUF payload size ({len(data)} bytes, expected {aligned + 140})"
    if verify_digest:
        from macpulse.weights import RANKER_SHA, _header
        expected_header = _header()
        if not data.startswith(expected_header) or len(data) != len(expected_header) + 140:
            return False, "GGUF header or length does not match canonical macpulse.weights schema"
        payload = data[len(expected_header):]
        if hashlib.sha256(payload).hexdigest() != RANKER_SHA:
            return False, "GGUF ranker payload SHA-256 does not match macpulse.weights.RANKER_SHA"
    return True, "ok"


def _validate_metallib(path: Path) -> tuple[bool, str]:
    try:
        head = path.read_bytes()[:4]
        size = path.stat().st_size
    except OSError as exc:
        return False, f"Unreadable mlx.metallib: {exc}"
    if size < 4:
        return False, "mlx.metallib is empty or truncated"
    if head != b"MTLB":
        return False, f"mlx.metallib missing MTLB header magic (got {head!r})"
    return True, "ok"


def _validate_haar_cascade(path: Path) -> tuple[bool, str]:
    try:
        text = path.read_text(encoding="utf-8", errors="strict")
    except (OSError, UnicodeDecodeError) as exc:
        return False, f"Unreadable Haar cascade XML: {exc}"
    if not text.strip():
        return False, "Haar cascade XML is empty"
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        return False, f"Invalid Haar cascade XML: {exc}"
    if root.tag != "opencv_storage":
        return False, f"Unexpected Haar cascade root tag {root.tag!r}"
    return True, "ok"


def _scan_plist_strings(obj: Any, prefix: str = "") -> Iterable[tuple[str, str]]:
    if isinstance(obj, str):
        yield prefix, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            sub = f"{prefix}.{k}" if prefix else str(k)
            yield from _scan_plist_strings(v, sub)
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            yield from _scan_plist_strings(v, f"{prefix}[{i}]")


def _detect_meipass(bundle_root: Path) -> Path:
    """Resolve PyInstaller 6's sys._MEIPASS directory inside a macOS .app bundle."""
    frameworks = bundle_root / "Contents" / "Frameworks"
    macos = bundle_root / "Contents" / "MacOS"
    if frameworks.is_dir():
        return frameworks
    if macos.is_dir():
        return macos
    return frameworks


def check_bundle(
    bundle_path: str | Path,
    *,
    verify_model_digests: bool = False,
    expected_min_macos: str = EXPECTED_MIN_MACOS,
) -> Report:
    """Audit a macOS .app bundle for v2 arm64 portability."""
    bundle_root = Path(bundle_path)
    report = Report(scope="bundle", target=str(bundle_root))

    if not bundle_root.is_dir():
        report.add("error", "missing_bundle", str(bundle_root), "App bundle directory does not exist")
        return report

    resolved_root = bundle_root.resolve()
    contents = bundle_root / "Contents"
    plist_path = contents / "Info.plist"
    min_macos_limit = parse_version(expected_min_macos)

    # 1. Info.plist and permission strings.
    exec_name = EXPECTED_EXECUTABLE
    if not plist_path.is_file():
        report.add("error", "missing_info_plist", "Contents/Info.plist", "Missing Contents/Info.plist")
    else:
        try:
            with plist_path.open("rb") as f:
                plist = plistlib.load(f)
        except Exception as exc:
            report.add("error", "invalid_info_plist", "Contents/Info.plist", f"Cannot parse Info.plist: {exc}")
            plist = {}

        if isinstance(plist, dict):
            exec_val = plist.get("CFBundleExecutable")
            if not isinstance(exec_val, str) or not exec_val.strip():
                report.add("error", "missing_bundle_executable", "Contents/Info.plist", "CFBundleExecutable missing or empty")
            else:
                exec_name = exec_val.strip()

            bundle_id = plist.get("CFBundleIdentifier")
            if not isinstance(bundle_id, str) or not bundle_id.strip():
                report.add("error", "missing_bundle_identifier", "Contents/Info.plist", "CFBundleIdentifier missing or empty")
            elif bundle_id != EXPECTED_BUNDLE_ID:
                report.add("warning", "unexpected_bundle_identifier", "Contents/Info.plist",
                           f"CFBundleIdentifier is {bundle_id!r}, expected {EXPECTED_BUNDLE_ID!r}")

            pkg_type = plist.get("CFBundlePackageType")
            if pkg_type is not None and pkg_type != "APPL":
                report.add("error", "invalid_package_type", "Contents/Info.plist",
                           f"CFBundlePackageType is {pkg_type!r}, expected 'APPL'")

            cam_desc = plist.get("NSCameraUsageDescription")
            if not isinstance(cam_desc, str) or not cam_desc.strip():
                report.add("error", "missing_camera_permission", "Contents/Info.plist",
                           "Missing or empty NSCameraUsageDescription (macOS TCC will abort on camera access)")

            continuity = plist.get("NSCameraUseContinuityCameraDeviceType")
            if continuity is not True:
                report.add("error", "missing_continuity_camera_key", "Contents/Info.plist",
                           "NSCameraUseContinuityCameraDeviceType must be boolean true for iPhone Continuity Camera")

            lan_desc = plist.get("NSLocalNetworkUsageDescription")
            if not isinstance(lan_desc, str) or not lan_desc.strip():
                report.add("error", "missing_local_network_permission", "Contents/Info.plist",
                           "Missing or empty NSLocalNetworkUsageDescription (needed for optional Watch relay)")

            min_sys = plist.get("LSMinimumSystemVersion")
            if not isinstance(min_sys, str) or not min_sys.strip():
                report.add("error", "missing_min_system_version", "Contents/Info.plist",
                           "Missing LSMinimumSystemVersion in Info.plist")
            else:
                try:
                    min_macos_limit = parse_version(min_sys)
                except ValueError:
                    report.add("error", "invalid_min_system_version", "Contents/Info.plist",
                               f"Invalid LSMinimumSystemVersion {min_sys!r}")

            icon_file = plist.get("CFBundleIconFile")
            if isinstance(icon_file, str) and icon_file.strip():
                icon_name = icon_file.strip()
                candidates = [contents / "Resources" / icon_name]
                if not icon_name.endswith(".icns"):
                    candidates.append(contents / "Resources" / (icon_name + ".icns"))
                if not any(c.is_file() for c in candidates):
                    report.add("error", "missing_icon", f"Contents/Resources/{icon_name}",
                               f"CFBundleIconFile {icon_name!r} not found in Contents/Resources/")

            for key_path, text in _scan_plist_strings(plist):
                for hit in find_studio_paths(text):
                    report.add("error", "studio_absolute_path", f"Contents/Info.plist:{key_path}",
                               f"Info.plist embeds Studio/host path {hit!r}")
                if ".private/" in text or text.endswith(".private"):
                    report.add("error", "studio_absolute_path", f"Contents/Info.plist:{key_path}",
                               f"Info.plist embeds private build path {text!r}")

    # 2. Main executable check.
    exec_dir = contents / "MacOS"
    exec_path = exec_dir / exec_name
    exec_info: MachOInfo | None = None
    exec_rpaths: list[str] = []
    if not exec_path.exists():
        report.add("error", "missing_executable", _rel_label(exec_path, bundle_root),
                   f"Main executable Contents/MacOS/{exec_name} is missing")
    else:
        if not os.access(exec_path, os.X_OK):
            report.add("error", "non_executable_binary", _rel_label(exec_path, bundle_root),
                       f"Main executable Contents/MacOS/{exec_name} lacks execute permission")
        exec_info = parse_macho(exec_path.resolve() if exec_path.is_symlink() else exec_path)
        if exec_info is None:
            report.add("error", "invalid_executable", _rel_label(exec_path, bundle_root),
                       f"Main executable Contents/MacOS/{exec_name} is not a valid Mach-O binary")
        else:
            arm_slice = exec_info.arm64_slice()
            if arm_slice is not None:
                exec_rpaths = list(arm_slice.rpaths)
                if arm_slice.filetype != _MH_EXECUTE:
                    report.add("error", "invalid_executable_type", _rel_label(exec_path, bundle_root),
                               f"Main executable Mach-O filetype is {arm_slice.filetype}, expected MH_EXECUTE (2)")

    # 3. Walk the entire bundle for symlinks, Mach-O binaries, and Studio paths in text configs.
    macho_files: list[MachOInfo] = []
    symlink_count = 0
    text_files_scanned = 0

    for dirpath, dirnames, filenames in os.walk(bundle_root, followlinks=False):
        dp = Path(dirpath)
        # Check directory symlinks too (os.walk puts symlinked dirs in dirnames).
        for entry in list(dirnames) + list(filenames):
            p = dp / entry
            rel = _rel_label(p, bundle_root)
            if p.is_symlink():
                symlink_count += 1
                raw_target = os.readlink(p)
                if os.path.isabs(raw_target):
                    report.add("error", "absolute_symlink", rel,
                               f"Symlink uses absolute path target {raw_target!r}")
                    if find_studio_paths(raw_target) or not is_allowed_system_path(raw_target):
                        report.add("error", "studio_absolute_path", rel,
                                   f"Symlink points to host/Studio absolute path {raw_target!r}")
                    continue
                resolved_target = p.resolve(strict=False)
                if not _is_within(resolved_target, resolved_root):
                    report.add("error", "symlink_escapes_bundle", rel,
                               f"Symlink target {raw_target!r} escapes the .app bundle")
                    continue
                if not resolved_target.exists():
                    report.add("error", "broken_symlink", rel,
                               f"Broken symlink target {raw_target!r} does not exist after relocation")
                continue

            if not p.is_file():
                continue

            info = parse_macho(p)
            if info is not None:
                macho_files.append(info)
                continue

            # Scan text/config/script files for accidental Studio absolute paths.
            if p.suffix.lower() in _TEXT_SCAN_SUFFIXES or p.name in _TEXT_SCAN_NAMES or p.name in _ADVISORY_TEXT_FILENAMES:
                try:
                    if p.stat().st_size > _TEXT_SCAN_MAX_BYTES:
                        continue
                    text = p.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                text_files_scanned += 1
                hits = find_studio_paths(text)
                if hits:
                    advisory = p.name in _ADVISORY_TEXT_FILENAMES or p.name.startswith("_sysconfigdata")
                    sev = "warning" if advisory else "error"
                    report.add(sev, "studio_absolute_path", rel,
                               f"File contains Studio/host absolute path(s): {', '.join(hits[:3])}")

    # 4. Audit every Mach-O binary: arch, deployment target, load commands, RPATHs, and dependency resolution.
    universal_count = 0
    arm64_only_count = 0
    deps_checked = 0

    for info in macho_files:
        rel = _rel_label(info.path, bundle_root)
        archs = info.archs
        arm_slice = info.arm64_slice()
        if arm_slice is None:
            report.add("error", "wrong_arch", rel,
                       f"Mach-O binary lacks an arm64 slice (found: {', '.join(archs)})")
            continue
        if len(archs) > 1:
            universal_count += 1
        else:
            arm64_only_count += 1

        if arm_slice.min_macos is not None and arm_slice.min_macos > min_macos_limit:
            report.add("error", "deployment_target_mismatch", rel,
                       f"Mach-O arm64 minos {format_version(arm_slice.min_macos)} exceeds "
                       f"LSMinimumSystemVersion {format_version(min_macos_limit)}")

        # Check LC_ID_DYLIB.
        if arm_slice.install_name:
            id_name = arm_slice.install_name
            if id_name.startswith("/") and not is_allowed_system_path(id_name):
                report.add("error", "studio_absolute_path", rel,
                           f"LC_ID_DYLIB embeds host/Studio absolute path {id_name!r}")
            elif ".private/" in id_name or id_name.startswith("../"):
                report.add("warning", "build_relative_install_name", rel,
                           f"LC_ID_DYLIB uses build-tree relative path {id_name!r} instead of @rpath/...")

        # Check LC_RPATH entries.
        for rp in arm_slice.rpaths:
            if rp.startswith("/"):
                if not is_allowed_system_path(rp):
                    report.add("error", "studio_absolute_path", rel,
                               f"LC_RPATH embeds non-system host/Studio path {rp!r}")
            elif rp.startswith("@executable_path") or rp.startswith("@loader_path"):
                expanded = _expand_dyld_token(rp, exec_dir, info.path.parent)
                if expanded is not None and not _is_within(expanded, resolved_root):
                    report.add("error", "rpath_escapes_bundle", rel,
                               f"LC_RPATH {rp!r} resolves outside the .app bundle")
            else:
                report.add("error", "relative_rpath", rel,
                           f"LC_RPATH {rp!r} is relative to CWD and breaks after relocation")

        # Check dependencies in the arm64 slice.
        loader_dir = info.path.parent
        for dep in arm_slice.dependencies:
            deps_checked += 1
            dp_str = dep.path
            if dp_str.startswith("/"):
                if not is_allowed_system_path(dp_str):
                    report.add("error", "studio_absolute_path", rel,
                               f"{dep.cmd} references non-system host/Studio path {dp_str!r}")
                continue

            if dp_str.startswith("@executable_path/") or dp_str.startswith("@loader_path/"):
                target = _expand_dyld_token(dp_str, exec_dir, loader_dir)
                assert target is not None
                if not _is_within(target, resolved_root):
                    report.add("error", "dependency_escapes_bundle", rel,
                               f"{dep.cmd} {dp_str!r} resolves outside the .app bundle")
                    continue
                if not target.exists():
                    sev = "warning" if dep.weak else "error"
                    report.add(sev, "missing_native_dependency", rel,
                               f"{dep.cmd} target {dp_str!r} missing after relocation")
                    continue
                dep_info = parse_macho(target.resolve())
                if dep_info is None or dep_info.arm64_slice() is None:
                    found_arches = ", ".join(dep_info.archs) if dep_info else "non-Mach-O"
                    report.add("error", "wrong_arch_dependency", rel,
                               f"{dep.cmd} target {dp_str!r} lacks arm64 slice (found: {found_arches})")
                continue

            if dp_str.startswith("@rpath/"):
                candidates = _resolve_rpath_candidates(
                    dp_str, arm_slice.rpaths, exec_dir, loader_dir, exec_rpaths
                )
                in_bundle_existing = [
                    c for c in candidates if _is_within(c, resolved_root) and c.exists()
                ]
                if not in_bundle_existing:
                    # Also allow system rpaths such as /usr/lib/swift if declared.
                    sys_rpath_hit = any(
                        rp.startswith("/") and is_allowed_system_path(rp)
                        for rp in list(arm_slice.rpaths) + list(exec_rpaths)
                    ) and dep.weak
                    if not sys_rpath_hit:
                        sev = "warning" if dep.weak else "error"
                        report.add(sev, "missing_native_dependency", rel,
                                   f"{dep.cmd} {dp_str!r} could not be resolved inside the bundle via LC_RPATH")
                    continue
                resolved_dep = in_bundle_existing[0].resolve()
                dep_info = parse_macho(resolved_dep)
                if dep_info is None or dep_info.arm64_slice() is None:
                    found_arches = ", ".join(dep_info.archs) if dep_info else "non-Mach-O"
                    report.add("error", "wrong_arch_dependency", rel,
                               f"{dep.cmd} {dp_str!r} resolved to {_rel_label(resolved_dep, resolved_root)} "
                               f"without arm64 slice (found: {found_arches})")
                continue

            # Unanchored relative path (e.g. ".private/Camera.dylib" or "libfoo.dylib").
            report.add("error", "relative_dependency_path", rel,
                       f"{dep.cmd} uses CWD-relative path {dp_str!r} that breaks after relocation")

    # 5. Required v2 runtime native libs, model assets, MLX metallib, and OpenCV Haar cascade.
    meipass = _detect_meipass(bundle_root)
    for rel_lib in REQUIRED_NATIVE_LIBS:
        p = meipass / rel_lib
        rel = _rel_label(p, bundle_root)
        if not p.exists():
            report.add("error", "missing_native_dependency", rel,
                       f"Required v2 native library {rel_lib!r} missing from bundle")
        elif not _is_within(p, resolved_root):
            report.add("error", "dependency_escapes_bundle", rel,
                       f"Required v2 native library {rel_lib!r} resolves outside bundle")
        else:
            info = parse_macho(p.resolve())
            if info is None or info.arm64_slice() is None:
                found = ", ".join(info.archs) if info else "non-Mach-O"
                report.add("error", "wrong_arch", rel,
                           f"Required v2 native library {rel_lib!r} lacks arm64 slice (found: {found})")

    for rel_asset in REQUIRED_MODEL_ASSETS:
        p = meipass / rel_asset
        rel = _rel_label(p, bundle_root)
        if not p.exists():
            report.add("error", "missing_model_asset", rel,
                       f"Required model asset {rel_asset!r} missing after relocation")
            continue
        if not _is_within(p, resolved_root):
            report.add("error", "asset_escapes_bundle", rel,
                       f"Model asset {rel_asset!r} resolves outside bundle")
            continue
        ok, msg = (_validate_safetensors(p.resolve(), verify_digest=verify_model_digests)
                   if rel_asset.endswith(".safetensors")
                   else _validate_gguf(p.resolve(), verify_digest=verify_model_digests))
        if not ok:
            report.add("error", "invalid_model_asset", rel, msg)

    for rel_asset in REQUIRED_RUNTIME_ASSETS:
        p = meipass / rel_asset
        rel = _rel_label(p, bundle_root)
        if not p.exists():
            report.add("error", "missing_runtime_asset", rel,
                       f"Required runtime asset {rel_asset!r} missing after relocation")
            continue
        if not _is_within(p, resolved_root):
            report.add("error", "asset_escapes_bundle", rel,
                       f"Runtime asset {rel_asset!r} resolves outside bundle")
            continue
        ok, msg = (_validate_metallib(p.resolve())
                   if rel_asset.endswith(".metallib")
                   else _validate_haar_cascade(p.resolve()))
        if not ok:
            report.add("error", "invalid_runtime_asset", rel, msg)

    report.stats = {
        "macho_binaries": len(macho_files),
        "arm64_only_binaries": arm64_only_count,
        "universal_binaries": universal_count,
        "macho_dependencies_checked": deps_checked,
        "symlinks_checked": symlink_count,
        "text_files_scanned": text_files_scanned,
        "min_macos_limit": format_version(min_macos_limit),
    }
    return report


def relocate_and_check(
    bundle_path: str | Path,
    *,
    use_ditto: bool = True,
    verify_model_digests: bool = False,
    expected_min_macos: str = EXPECTED_MIN_MACOS,
) -> Report:
    """Relocate a .app bundle into an isolated temporary directory and audit it.

    When ``use_ditto`` is True and ``/usr/bin/ditto`` exists, performs the same
    ``ditto -c -k --keepParent --norsrc`` -> extract round-trip used by
    ``mac_app/Build.command`` before auditing the relocated copy.
    """
    src = Path(bundle_path)
    if not src.is_dir():
        rep = Report(scope="bundle", target=str(src), relocated=True)
        rep.add("error", "missing_bundle", str(src), "App bundle directory does not exist")
        return rep

    with tempfile.TemporaryDirectory(prefix="pulse_relocate_") as tmp:
        tmp_path = Path(tmp)
        dest_dir = tmp_path / "relocated_target"
        dest_dir.mkdir()
        relocated_app = dest_dir / src.name
        ditto = shutil.which("ditto")
        if use_ditto and ditto:
            archive = tmp_path / "transfer.zip"
            subprocess.run(
                [ditto, "-c", "-k", "--keepParent", "--norsrc", str(src), str(archive)],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [ditto, "-x", "-k", str(archive), str(dest_dir)],
                check=True,
                capture_output=True,
            )
            archive.unlink()
        else:
            shutil.copytree(src, relocated_app, symlinks=True)

        rep = check_bundle(
            relocated_app,
            verify_model_digests=verify_model_digests,
            expected_min_macos=expected_min_macos,
        )
        rep.relocated = True
        rep.target = str(src)
        return rep


def _ast_const_dict(node: ast.AST) -> dict[str, Any]:
    if not isinstance(node, ast.Dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in zip(node.keys, node.values):
        if isinstance(k, ast.Constant) and isinstance(k.value, str):
            if isinstance(v, ast.Constant):
                out[k.value] = v.value
    return out


def _collect_string_literals(node: ast.AST) -> set[str]:
    return {
        n.value for n in ast.walk(node)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }


def check_source(repo_root: str | Path) -> Report:
    """Statically audit v2 arm64 packaging source without reading .private/."""
    root = Path(repo_root)
    report = Report(scope="source", target=str(root))

    spec_path = root / "mac_app" / "Pulse.spec"
    build_path = root / "mac_app" / "Build.command"

    if not spec_path.is_file():
        report.add("error", "missing_spec", "mac_app/Pulse.spec", "Missing mac_app/Pulse.spec")
    else:
        spec_text = spec_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(spec_text, filename=str(spec_path))
        except SyntaxError as exc:
            report.add("error", "invalid_spec", "mac_app/Pulse.spec", f"Syntax error in Pulse.spec: {exc}")
            tree = None

        if tree is not None:
            calls = {
                node.func.id: node
                for node in ast.walk(tree)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            exe_call = calls.get("EXE")
            if exe_call is None:
                report.add("error", "missing_exe_spec", "mac_app/Pulse.spec", "Pulse.spec missing EXE(...) declaration")
            else:
                kw = {k.arg: k.value for k in exe_call.keywords if k.arg}
                arch = kw.get("target_arch")
                if not (isinstance(arch, ast.Constant) and arch.value == "arm64"):
                    report.add("error", "wrong_spec_arch", "mac_app/Pulse.spec",
                               "EXE(...) must set target_arch='arm64'")

            bundle_call = calls.get("BUNDLE")
            if bundle_call is None:
                report.add("error", "missing_bundle_spec", "mac_app/Pulse.spec",
                           "Pulse.spec missing BUNDLE(...) declaration")
            else:
                kw = {k.arg: k.value for k in bundle_call.keywords if k.arg}
                info_plist = _ast_const_dict(kw["info_plist"]) if "info_plist" in kw else {}
                cam = info_plist.get("NSCameraUsageDescription")
                if not isinstance(cam, str) or not cam.strip():
                    report.add("error", "missing_camera_permission", "mac_app/Pulse.spec",
                               "BUNDLE info_plist missing non-empty NSCameraUsageDescription")
                if info_plist.get("NSCameraUseContinuityCameraDeviceType") is not True:
                    report.add("error", "missing_continuity_camera_key", "mac_app/Pulse.spec",
                               "BUNDLE info_plist missing NSCameraUseContinuityCameraDeviceType=True")
                lan = info_plist.get("NSLocalNetworkUsageDescription")
                if not isinstance(lan, str) or not lan.strip():
                    report.add("error", "missing_local_network_permission", "mac_app/Pulse.spec",
                               "BUNDLE info_plist missing non-empty NSLocalNetworkUsageDescription")
                min_sys = info_plist.get("LSMinimumSystemVersion")
                if not isinstance(min_sys, str) or not min_sys.strip():
                    report.add("error", "missing_min_system_version", "mac_app/Pulse.spec",
                               "BUNDLE info_plist missing LSMinimumSystemVersion")

            analysis_call = calls.get("Analysis")
            if analysis_call is None:
                report.add("error", "missing_analysis_spec", "mac_app/Pulse.spec",
                           "Pulse.spec missing Analysis(...) declaration")
            else:
                literals = _collect_string_literals(analysis_call)
                required_tokens = (
                    ("Camera.dylib", "missing_native_spec"),
                    ("libmlx.dylib", "missing_native_spec"),
                    ("mlx.metallib", "missing_runtime_spec"),
                    ("haarcascade_frontalface_default.xml", "missing_runtime_spec"),
                    ("model.safetensors", "missing_model_spec"),
                    ("model.gguf", "missing_model_spec"),
                )
                for token, code in required_tokens:
                    if not any(token in lit for lit in literals):
                        report.add("error", code, "mac_app/Pulse.spec",
                                   f"Analysis(...) does not explicitly package {token!r}")

    if not build_path.is_file():
        report.add("error", "missing_build_script", "mac_app/Build.command", "Missing mac_app/Build.command")
    else:
        build_text = build_path.read_text(encoding="utf-8")
        if "uname -m" not in build_text or "arm64" not in build_text:
            report.add("error", "missing_arm64_guard", "mac_app/Build.command",
                       "Build.command should verify native arm64 host before packaging")
        if "-target arm64-apple-macos15.0" not in build_text:
            report.add("error", "missing_swift_target", "mac_app/Build.command",
                       "Build.command swiftc call must target arm64-apple-macos15.0")
        if "-install_name" not in build_text or "@rpath/Camera.dylib" not in build_text:
            report.add("error", "missing_camera_install_name", "mac_app/Build.command",
                       "Build.command swiftc call must set -Xlinker -install_name -Xlinker @rpath/Camera.dylib")
        lines = [line.strip() for line in build_text.splitlines()
                 if line.strip() and not line.strip().startswith("#")]
        port_idx = next((i for i, line in enumerate(lines)
                         if "mac_app.portability" in line and "--relocate" in line), None)
        ditto_idx = next((i for i, line in enumerate(lines) if line.startswith("ditto ")), None)
        if port_idx is None:
            report.add("error", "portability_check_not_wired", "mac_app/Build.command",
                       "Build.command must run mac_app.portability with --relocate before distribution")
        elif ditto_idx is not None and port_idx > ditto_idx:
            report.add("error", "portability_check_after_ditto", "mac_app/Build.command",
                       "Build.command must run mac_app.portability --relocate before ditto creates the ZIP")

    scanned = 0
    for rel_file in SOURCE_FILES_TO_SCAN:
        p = root / rel_file
        if not p.is_file():
            report.add("error", "missing_source_file", rel_file, f"Missing expected packaging source file {rel_file}")
            continue
        scanned += 1
        text = p.read_text(encoding="utf-8", errors="ignore")
        hits = find_studio_paths(text)
        if hits:
            report.add("error", "studio_absolute_path", rel_file,
                       f"Packaging source embeds Studio/host absolute path(s): {', '.join(hits[:3])}")

    report.stats = {
        "source_files_scanned": scanned,
    }
    return report


def _format_report(report: Report) -> str:
    status = "PASS" if report.ok else "FAIL"
    tag = " (relocated)" if report.relocated else ""
    lines = [
        f"[{status}] {report.scope}{tag}: {report.target} "
        f"({len(report.errors)} errors, {len(report.warnings)} warnings)"
    ]
    for f in report.findings:
        lines.append(f"  {f.severity.upper():7s} {f.code} [{f.subject}]: {f.message}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Repository root to audit statically (never reads .private/)")
    parser.add_argument("--bundle", type=Path, help="Path to a .app bundle to audit")
    parser.add_argument("--relocate", action="store_true",
                        help="Copy/ditto-archive --bundle into a fresh temporary directory before auditing")
    parser.add_argument("--no-ditto", action="store_true",
                        help="Use symlink-preserving copy instead of ditto ZIP round-trip with --relocate")
    parser.add_argument("--verify-model-digests", action="store_true",
                        help="Also verify pinned v0.4 SHA-256 digests on model.safetensors and model.gguf")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    args = parser.parse_args(argv)

    if not args.source and not args.bundle:
        args.source = Path(__file__).resolve().parents[1]

    reports: list[Report] = []
    if args.source:
        reports.append(check_source(args.source))
    if args.bundle:
        if args.relocate:
            reports.append(relocate_and_check(
                args.bundle,
                use_ditto=not args.no_ditto,
                verify_model_digests=args.verify_model_digests,
            ))
        else:
            reports.append(check_bundle(
                args.bundle,
                verify_model_digests=args.verify_model_digests,
            ))

    if args.as_json:
        print(json.dumps([r.to_dict() for r in reports], indent=2))
    else:
        for r in reports:
            print(_format_report(r))
    return 0 if all(r.ok for r in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
