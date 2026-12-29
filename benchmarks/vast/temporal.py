"""Read-only by default. Pinned synthetic trainer only."""

import base64
import hashlib
import io
import ipaddress
import json
import os
import re
import secrets
import shlex
import signal
import subprocess as sp
import sys
import tarfile
import tempfile
import time
from pathlib import Path

here = Path(__file__).resolve().parent
base = here.parents[1] / ".private" / "temporal-vast"
prefix = "temporal-"
entrypoint = here / "temporal.py"
source = here.parents[2] / "temporal-blood" / "temporal"
cli = str(Path(sys.executable).with_name("vastai"))
# qxlsz/temporal-blood 0607cbde6b7ccecd231b1ab2ecd8a78736b84a7c
pins = {
    "main.blood": "a975103f2c22724def1423037f47508e0988a05454bc32f772c57106a81ac987",
    "build.sh": "e3a11044f7517c09a1b33aa86883d2c61a6eafdfa022dfa4f755de6db92572b8",
    "run.py": "e543ce9e0fe215289ef4c6d7679bace2e88fcc398ed292a12210930ca4c4d95c",
}
names = ("main.blood", "build.sh", "run.py")


def payload(src):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name in names:
            path = src / name
            if path.is_symlink() or not path.is_file():
                raise ValueError("missing regular file")
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != pins.get(name):
                raise ValueError("unreviewed trainer")
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def checkpoint(folder, output):
    (digest,) = re.findall(rb"^SHA256=([0-9a-f]{64})$", output, re.MULTILINE)
    (encoded,) = re.findall(rb"^CHECKPOINT=(.+)$", output, re.MULTILINE)
    data = base64.b64decode(encoded, validate=True)
    if (
        not 0 < len(data) <= 16777216
        or hashlib.sha256(data).hexdigest() != digest.decode()
    ):
        raise ValueError("invalid checkpoint")
    with (folder / "checkpoint.npz").open("xb") as f:
        f.write(data)
    (folder / "sha256").write_bytes(digest + b"  checkpoint.npz\n")
    print("checkpoint", folder / "checkpoint.npz", digest.decode())


def call(*args):
    p = sp.run(
        [cli, *map(str, args), "--raw", "--retry", "1"],
        check=False,
        capture_output=True,
        timeout=25,
    )
    if p.returncode:
        raise RuntimeError("API failed")
    return json.loads(p.stdout)


def instances():
    a = call("show", "instances")
    assert isinstance(a, list)
    return a


def gate(o):
    return (
        o["gpu_name"] == "RTX 5060 Ti"
        and o["cpu_arch"] == "amd64"
        and o["num_gpus"] == 1
        and o["verification"] == "verified"
        and o["cuda_max_good"] >= 13
        and o["direct_port_count"] >= 1
        and 1800 < o["duration"]
        and o["disk_space"] > 52
        and 0 <= o["dph_total"] <= 0.17
        and 0 <= o["storage_cost"] <= 0.25
        and 0 <= o["inet_down_cost"] <= 0.000014
        and 0 <= o["inet_up_cost"] <= 0.000014
    )


def select():
    user = call("show", "user")
    assert user["credit"] >= 4 and call("show", "env-vars") == {}
    grants = user["rights"]["api"]
    assert grants["instance_read"] == grants["instance_write"] == {}
    assert not instances()
    offers = call(
        "search",
        "offers",
        "num_gpus=1 verified=true gpu_name=RTX_5060_Ti cuda_max_good>=13.0 inet_down_cost<0.000014 inet_up_cost<0.000014",
        "--limit",
        100,
    )
    used = {
        json.loads(p.read_text())["machine_id"]
        for p in base.glob(prefix + "*/offer.json")
    }
    return next(o for o in offers if gate(o) and o["machine_id"] not in used)


def cleanup(folder, machine):
    # Only reconcile the exact random label and machine chosen before creation.
    for n in range(60):
        try:
            rows = instances()
            matches = [
                r
                for r in rows
                if r.get("label") == folder.name and r.get("machine_id") == machine
            ]
            receipt = folder / "contract"
            if len(matches) == 1:
                ident = int(matches[0]["id"])
                if ident > 0 and (
                    not receipt.exists() or receipt.read_text() == str(ident)
                ):
                    sp.run(
                        [
                            cli,
                            "destroy",
                            "instance",
                            str(ident),
                            "--yes",
                            "--retry",
                            "1",
                        ],
                        check=False,
                        capture_output=True,
                        timeout=15,
                    )
            elif not rows and n > 0 and (receipt.exists() or n >= 15):
                (folder / "empty").touch()
                print("verified zero instances", flush=True)
                return
        except Exception:  # noqa: BLE001 - retry even on malformed provider responses
            print("retrying cleanup", flush=True)
        time.sleep(4)
    raise RuntimeError("verify cleanup manually")


def guard(folder, machine, deadline, parent):
    (folder / "ready").touch()
    while time.time() < deadline:
        if (folder / "empty").exists():
            return
        try:
            os.kill(parent, 0)
        except ProcessLookupError:
            break
        time.sleep(1)
    cleanup(folder, machine)


def work(ident, key, end, folder, archive):
    attached = False
    while time.monotonic() < end - 60:
        row = next(o for o in instances() if o["id"] == ident)
        assert row["label"] == folder.name
        state = row["actual_status"]
        if state in ("stopped", "exited", "error", "offline"):
            raise RuntimeError("boot failed " + state)
        if state == "running" and (row.get("ports") or {}).get("22/tcp"):
            ip = ipaddress.ip_address(row["public_ipaddr"])
            assert ip.is_global
            port = int(row["ports"]["22/tcp"][0]["HostPort"])
            ssh = [
                "ssh",
                "-F",
                "/dev/null",
                "-o",
                "IdentitiesOnly=yes",
                "-o",
                "BatchMode=yes",
                "-o",
                "IdentityAgent=none",
                "-o",
                "ForwardAgent=no",
                "-o",
                "StrictHostKeyChecking=accept-new",
                "-o",
                "UserKnownHostsFile=" + str(key.parent / "hosts"),
                "-o",
                "ConnectTimeout=6",
                "-i",
                str(key),
                "-p",
                str(port),
                "root@" + str(ip),
            ]
            ready = sp.run(
                ssh + ["kill -0 $(cat /tmp/armed-rank)"],
                check=False,
                capture_output=True,
                timeout=15,
            )
            if (
                not attached
                and ready.returncode == 255
                and b"Permission denied" in ready.stderr
            ):
                from vastai._base import _APIKEY_SENTINEL, _resolve_api_key
                from vastai.api.client import VastClient
                from vastai.api.keys import attach_ssh

                attached = True
                try:
                    assert attach_ssh(
                        VastClient(api_key=_resolve_api_key(_APIKEY_SENTINEL), retry=1),
                        ident,
                        key.with_suffix(".pub").read_text().strip(),
                    ).get("success")
                except Exception:  # noqa: BLE001 - suppress SDK diagnostics containing private details
                    raise RuntimeError("ephemeral attachment failed") from None
            if ready.returncode == 0:
                print("watchdog armed", flush=True)
                (folder / "submitted").touch(exist_ok=False)
                remote = "timeout 570 bash -c " + shlex.quote(
                    (here / "temporal.sh").read_text()
                )
                p = sp.run(
                    ssh + [remote],
                    input=archive,
                    check=False,
                    capture_output=True,
                    timeout=max(1, end - time.monotonic()),
                )
                for line in p.stdout.splitlines():
                    if re.fullmatch(
                        rb"RUN_STAGE=(python|clang|libraries|source|build|blood)|FAILED_LINE=[0-9]{1,3}",
                        line,
                    ):
                        print(line.decode())
                    if line.startswith(b"{") and len(line) < 65536:
                        (folder / "metrics.json").write_bytes(line)
                if p.returncode:
                    raise RuntimeError("remote failed")
                checkpoint(folder, p.stdout)
                return
        time.sleep(5)
    raise TimeoutError()


def supervise():
    o = select()
    print(
        "eligible hourly, disk monthly/GB, down/up per GB",
        o["dph_total"],
        o["storage_cost"],
        o["inet_down_cost"],
        o["inet_up_cost"],
        flush=True,
    )
    if sys.argv[1:] == []:
        return
    if sys.argv[1:] != ["--once"]:
        raise ValueError("unexpected arguments")
    archive = payload(source)
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    import fcntl

    with (base / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rent(o, archive)


def rent(o, archive):
    previous = list(base.glob(prefix + "*"))
    if len(previous) >= 3 or any(
        not (p / "empty").exists() or (p / "submitted").exists() for p in previous
    ):
        raise RuntimeError("attempt or cleanup gate")
    label = prefix + secrets.token_hex(10)
    folder = base / label
    folder.mkdir(mode=0o700)
    deadline = int(time.time()) + 660
    machine = int(o["machine_id"])
    (folder / "offer.json").write_text(
        json.dumps(
            {
                k: o[k]
                for k in (
                    "machine_id",
                    "id",
                    "dph_total",
                    "storage_cost",
                    "inet_down_cost",
                    "inet_up_cost",
                )
            }
        )
    )
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        key = Path(temp) / "ephemeral"
        sp.run(
            [
                "ssh-keygen",
                "-q",
                "-t",
                "ed25519",
                "-N",
                "",
                "-C",
                "rank",
                "-f",
                str(key),
            ],
            check=True,
            capture_output=True,
        )
        wd = (here / "watchdog.py").read_text()
        start = (
            "set -eu\nmkdir -p /root/.ssh\necho "
            + shlex.quote(key.with_suffix(".pub").read_text().strip())
            + " >> /root/.ssh/authorized_keys\nchmod 600 /root/.ssh/authorized_keys\nnohup env WATCH_END="
            + str(deadline + 120)
            + " python3 -c "
            + shlex.quote(wd)
            + " </dev/null >/dev/null 2>&1 &\n"
        )
        (key.parent / "onstart").write_text(start)
        with (folder / "guard.log").open("xb") as log:
            independent = sp.Popen(
                [
                    "/usr/bin/caffeinate",
                    "-i",
                    sys.executable,
                    str(entrypoint),
                    "--guard",
                    label,
                    str(machine),
                    str(deadline),
                    str(os.getpid()),
                ],
                start_new_session=True,
                stdin=sp.DEVNULL,
                stdout=log,
                stderr=log,
            )
        for _ in range(50):
            if (folder / "ready").exists():
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("cleanup unavailable")
        try:
            assert (
                independent.poll() is None
                and not instances()
                and time.time() < deadline - 600
            )
            r = call(
                "create",
                "instance",
                o["id"],
                "--image",
                "pytorch/pytorch:2.9.1-cuda13.0-cudnn9-devel",
                "--ssh",
                "--direct",
                "--disk",
                "48",
                "--cancel-unavail",
                "--label",
                label,
                "--onstart",
                str(key.parent / "onstart"),
            )
            if (
                not r.get("success")
                or type(r.get("new_contract")) != int
                or r["new_contract"] <= 0
            ):
                raise RuntimeError("create rejected")
            ident = r["new_contract"]
            (folder / "contract").write_text(str(ident))
            print("instance", ident, flush=True)
            work(ident, key, time.monotonic() + deadline - time.time(), folder, archive)
        finally:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            cleanup(folder, machine)


def main():
    if not __debug__:
        raise SystemExit("optimization disabled for safety")
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    if sys.argv[1:2] == ["--guard"]:
        assert re.fullmatch(re.escape(prefix) + "[a-f0-9]{20}", sys.argv[2])
        guard(base / sys.argv[2], *map(int, sys.argv[3:]))
    else:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
        supervise()


if __name__ == "__main__":
    main()
