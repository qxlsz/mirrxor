"""Fetch only the first four distinct EMPD subjects' paired excerpts from Zenodo."""
import csv
import hashlib
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parent / ".private"
BASE = "https://zenodo.org/records/18765701/files/"
BLOCK = 16 * 1024**2


def fetch(name, start=None, size=None):
    dest = ROOT / name
    if not dest.exists():
        tmp = dest.with_suffix(dest.suffix + ".part")
        cmd = ["curl", "-fsSL", "--retry", "3", "--max-time", "240", "-o", str(tmp)]
        if start is None:
            cmd.append(BASE + "EPMD_metadata.csv")
        else:
            cmd.extend(["--range", f"{start}-{start+size-1}", "--max-filesize", str(size),
                        BASE + "EPMD_Part_01.tar"])
        subprocess.run(cmd, check=True)
        if size and tmp.stat().st_size != size:
            raise ValueError("Short range response")
        tmp.replace(dest)
    return dest


def header(data):
    return tarfile.TarInfo.frombuf(data[:512], "utf8", "strict")


def advance(size):
    return 512 + ((size + 511) // 512) * 512


def ranges():
    meta = fetch("empd.csv")
    if hashlib.sha256(meta.read_bytes()).hexdigest() != "b633e5505da203dc69f1c3b357cb17ada604dbaa572d9b2fc4eb175a51b811e5":
        raise ValueError("Unexpected metadata revision")
    with meta.open() as f:
        subjects = {r["Filename"]: r["Participants"] for r in csv.DictReader(f)}
    if len(subjects) != 193 or len(set(subjects.values())) != 83 or not all(subjects.values()):
        raise ValueError("Unexpected participant inventory")
    seen = set()
    offset = 0
    while len(seen) < 4:
        packet = fetch(f"{offset}.hdr", offset, 65536).read_bytes()
        label = header(packet)
        key = Path(label.name).stem
        if not label.name.endswith(".csv") or label.size > 64000:
            raise ValueError("Unexpected EMPD label")
        event = header(packet[advance(label.size):])
        if not event.name.endswith(key + ".raw"):
            raise ValueError("Unexpected event header")
        offset += advance(label.size) + advance(event.size)
        video = header(fetch(f"{offset}.hdr", offset, 512).read_bytes())
        if not video.name.endswith(key + ".avi"):
            raise ValueError("Unpaired video")
        if subjects[key] not in seen:
            seen.add(subjects[key])
            n = len(seen)
            (ROOT / f"sample{n}.csv").write_bytes(packet[512:512+label.size])
            print(n, offset+512, video.size, flush=True)
            yield n, offset+512, video.size
        offset += advance(video.size)


def prepare():
    os.umask(0o077)
    ROOT.mkdir(exist_ok=True)
    if all((ROOT / f"sample{n}.{suffix}").is_file()
           for n in range(1, 5) for suffix in ("avi", "csv")) and (ROOT / "empd.csv").exists():
        print("Using existing excerpts. The benchmark verifies the ordered sample digest.")
        return
    with ThreadPoolExecutor(8) as pool:
        jobs = {}
        for n, start, size in ranges():
            # A prefix only. Remux complete frames to rebuild the AVI index.
            jobs[n] = [pool.submit(fetch, f"{start+i}.bin", start+i, min(BLOCK, size-i))
                       for i in range(0, min(14*BLOCK, size), BLOCK)]
        for n, parts in jobs.items():
            prefix = ROOT / f"prefix{n}.avi"
            with prefix.open("wb") as f:
                for part in parts:
                    f.write(part.result().read_bytes())
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(prefix), "-an",
                            "-t", "21", "-c:v", "copy", str(ROOT / f"sample{n}.avi")], check=True)
            prefix.unlink()
            for part in parts:
                part.result().unlink()
            print("Prepared", n, flush=True)


if __name__ == "__main__":
    prepare()
