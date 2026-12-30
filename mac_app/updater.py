"""Opt-in release checks and verified disk images. No UI or startup side effects."""
from contextlib import contextmanager
import ctypes
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler

VERSION = "0.4.1"
MANIFEST = "https://mirrxor.com/api/mac-release"
HOSTS = {"mirrxor.com", "github.com", "objects.githubusercontent.com"}


def offline():
    if os.environ.get("MIRRXOR_OFFLINE") == "1":
        return True
    if sys.platform == "darwin":
        try:
            return bool(ctypes.CDLL(None).sandbox_check(os.getpid(), None, 0))
        except AttributeError:
            return True
    return False


def version(value):
    # Stable releases only. Never promote a prerelease or guess a malformed tag.
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", value):
        raise ValueError("Invalid stable version")
    return tuple(map(int, value.split(".")))


def validate_url(url):
    if not isinstance(url, str) or any(ord(c) <= 32 for c in url) or "\\" in url:
        raise ValueError("Invalid URL")
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc.lower() not in HOSTS or parts.fragment:
        raise ValueError("Untrusted release URL")
    return url


class Redirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.full_url == MANIFEST:
            raise ValueError("Unexpected manifest redirect")
        return super().redirect_request(req, fp, code, msg, headers, validate_url(newurl))


@contextmanager
def fetch(url):
    if offline():
        raise OSError("Offline")
    opener = build_opener(ProxyHandler({}), Redirects())
    with opener.open(validate_url(url), timeout=15) as response:
        if response.status != 200:
            raise ValueError("Incomplete response")
        yield response


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    sha256: str

    def __post_init__(self):
        validate_url(self.url)
        if version(self.version) <= version(VERSION):
            raise ValueError("Not a newer release")
        if not isinstance(self.sha256, str) or not re.fullmatch("[a-fA-F0-9]{64}", self.sha256):
            raise ValueError("Missing or invalid SHA-256")


def check(*, automatic=False, manual=False):
    if not (automatic or manual) or offline():
        return None
    with fetch(MANIFEST) as response:
        data = response.read(65537)
    if len(data) > 65536:
        raise ValueError("Oversized manifest")
    info = json.loads(data)
    if not isinstance(info, dict):
        raise ValueError("Invalid manifest")
    if version(info.get("version")) <= version(VERSION):
        return None
    return Release(info["version"], info.get("url") or info.get("download_url") or
                   info.get("downloadUrl"), info.get("sha256"))


def download(release):
    if offline():
        raise OSError("Offline")
    directory = Path(tempfile.mkdtemp(prefix="MirrXor-"))
    path = directory / "MirrXor-arm64.dmg"
    try:
        with fetch(release.url) as response, path.open("xb") as output:
            while chunk := response.read(1024 * 1024):
                if output.tell() + len(chunk) > 1024**3 or output.write(chunk) != len(chunk):
                    raise OSError("Invalid download size or incomplete write")
            if not output.tell():
                raise ValueError("Empty disk image")
            output.flush()
            os.fsync(output.fileno())
        with path.open("rb") as saved:
            if hashlib.file_digest(saved, "sha256").hexdigest() != release.sha256.lower():
                raise ValueError("SHA-256 mismatch")
        return path
    except BaseException:
        shutil.rmtree(directory)
        raise
