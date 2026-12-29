"""Local EMPD transfer check. Print aggregate results only."""
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

from prepare_v02 import header, advance

ROOT = Path(__file__).resolve().parent
ARCHIVES = [('18765701', 46350755840), ('18766031', 46173265920)]
EXTENDED = ARCHIVES + [
    ('18767005', 41584793600), ('18794932', 44539719680),
    ('18774420', 47704842240), ('18794936', 47434772480),
    ('18794938', 47011686400),
]
META = 'b633e5505da203dc69f1c3b357cb17ada604dbaa572d9b2fc4eb175a51b811e5'


def fetch(part, offset, size):
    record, total = EXTENDED[part-1]
    url = f'https://zenodo.org/records/{record}/files/EPMD_Part_{part:02}.tar'
    end = offset + size - 1
    with tempfile.TemporaryFile() as dest:
        response = subprocess.check_output([
            'curl', '-fsSL', '--retry', '3', '--max-time', '120',
            '--range', f'{offset}-{end}', '--max-filesize', str(size),
            '-o', f'/dev/fd/{dest.fileno()}', '-w', '%{http_code} %header{content-range}',
            url], pass_fds=(dest.fileno(),))
        dest.seek(0)
        data = dest.read()
    if response.decode().strip() != f'206 bytes {offset}-{end}/{total}' or len(data) != size:
        raise ValueError('Invalid archive range')
    return data


def inventory(metadata, archives=ARCHIVES):
    if hashlib.sha256(metadata.read_bytes()).hexdigest() != META:
        raise ValueError('Unexpected metadata')
    with metadata.open() as stream:
        subjects = {r['Filename']: r['Participants'] for r in csv.DictReader(stream)}
    for part, (_, total) in enumerate(archives, 1):
        offset = 0
        while offset + 512 <= total:
            packet = fetch(part, offset, 512)
            if not any(packet[:512]):
                break
            label = header(packet)
            key = Path(label.name).stem
            event = header(fetch(part, offset + advance(label.size), 512))
            video_at = offset + advance(label.size) + advance(event.size)
            video = header(fetch(part, video_at, 512))
            if (not label.name.endswith('.csv') or label.size > 64000
                    or Path(event.name).name != key+'.raw'
                    or Path(video.name).name != key+'.avi'
                    or video_at + advance(video.size) > total):
                raise ValueError('Unpaired archive members')
            yield subjects[key], (part, offset, label.size, video_at+512, video.size)
            offset = video_at + advance(video.size)


def select(records):
    seen = set()
    sample = []
    for person, location in records:
        if person in seen:
            continue
        seen.add(person)
        if len(seen) <= 4:
            continue
        sample.append(location)
        if len(sample) == 12:
            break
    if not sample:
        raise ValueError('No new participants')
    return sample


def download(location, folder):
    part, offset, size, start, length = location
    contact = fetch(part, offset+512, size)
    block = 16 * 1024**2
    limit = min(length, 16*block)
    prefix = folder/'prefix.avi'
    with ThreadPoolExecutor(6) as pool, prefix.open('wb') as stream:
        def chunk(i):
            return fetch(part, start+i, min(block, limit-i))
        for data in pool.map(chunk, range(0, limit, block)):
            stream.write(data)
    return contact, prefix


def reference(contact):
    from io import BytesIO
    import numpy as np

    if not contact or contact.splitlines()[0] != b'Count,PPG':
        return None
    rows = np.loadtxt(BytesIO(contact), delimiter=',', skiprows=1)
    if (rows.shape != (4080, 2) or not np.isfinite(rows).all()
            or not np.array_equal(rows[:, 0], np.arange(4080))):
        return None

    def peak(signal):
        wave = (signal - signal.mean()) * np.hanning(len(signal))
        band = abs(np.fft.rfft(wave, 3600)[42:181])**2
        k = int(band.argmax())
        return k+42, band.sum() > 0 and band[max(0,k-3):k+4].sum() >= .2*band.sum()

    signal = rows[:1200, 1]
    bpm, clear = peak(signal)
    if clear and all(np.ptp(half) and abs(peak(half)[0]-bpm) <= 10
                     for half in np.split(signal, 2)):
        return bpm
    return None


def aligned(clocks):
    import numpy as np
    for times in clocks:
        if (len(times) != 601 or not np.isfinite(times).all()
                or times[599] >= 20 or times[600] < 20
                or np.diff(times).min() <= 0 or np.diff(times).max() > .05
                or abs(times - np.arange(601)/30).max() >= .05):
            return False
    return np.ptp(clocks, axis=0).max() <= .04


def clock(path):
    from itertools import islice
    import av
    import numpy as np
    with av.open(str(path), options={'protocol_whitelist': 'file'}) as video:
        times = np.array([f.time for f in islice(video.decode(video=0), 601)], float)
    return times - times[:1]


def prepare(prefix):
    from itertools import islice
    import av
    # A byte-limited prefix can end inside a packet. Never discard damage
    # in the measurement window or its boundary frame.
    with av.open(str(prefix), options={'protocol_whitelist': 'file'}) as video:
        if any(p.is_corrupt for p in islice(video.demux(video=0), 601)):
            return None
    source = prefix.with_name('source.avi')
    crf = prefix.with_name('crf28.mp4')
    command = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-protocol_whitelist', 'file', '-i']
    subprocess.run(command[:-1] + ['-fflags', '+discardcorrupt', '-i', str(prefix),
                                  '-t', '21', '-an', '-c:v', 'copy', str(source)], check=True)
    subprocess.run(command + [str(source), '-an', '-c:v', 'libx264', '-preset', 'fast',
                              '-crf', '28', '-fps_mode', 'passthrough', '-enc_time_base',
                              'demux', str(crf)], check=True)
    if aligned([clock(p) for p in (prefix, source, crf)]):
        return source, crf


def verify(folder):
    sys.path.insert(0, str(ROOT/'pulse'))
    if hashlib.sha256((ROOT/'pulse/v04.sha256').read_bytes()).hexdigest() != (
            '6c5195137508f09addab3763e69819ac798249f35797470951d7deec3b9ff158'):
        raise ValueError('Manifest digest mismatch')
    for name in ('v04.sha256', 'expanded.sha256'):
        for line in (ROOT/'pulse'/name).read_text().splitlines():
            digest, file = line.split()
            if file in ('v04.py', 'candidate.py', 'pulse.py', 'video.py', 'expanded.sha256'):
                path = ROOT/'pulse'/file
            elif file.startswith('.private/v04/checkpoint/'):
                path = folder/Path(file).name
            else:
                continue
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError('Frozen digest mismatch')
    if hashlib.sha256((ROOT/'mirror.py').read_bytes()).hexdigest() != (
            '1d184e513ef9f347b13624f91a64d3b76f0c33725a0fa9ccdaa1599d176c36e5'):
        raise ValueError('POS digest mismatch')
    import v04
    return v04.load_model(folder)


def errors(path, weights, target, with_reasons=False):
    import mirror
    import v04
    row = next(v04.predict(path, weights))
    start, end, batch = next(mirror.windows(path))
    if (row['start_s'], row['end_s'], start, end) != (0, 20, 0, 20):
        raise ValueError('Unexpected window')
    features, _, flags = mirror.analyze(start, end, batch)
    pos = None if flags else int(mirror.BPM[features[:, 0].argmax()])
    pair = tuple(None if v is None else abs(v-target) for v in (row['bpm'], pos))
    return (pair, (row['reasons'], flags)) if with_reasons else pair


def paired(rows, keys):
    both = [pair for pair in rows if None not in pair]
    return dict(n=len(both), mae={key: round(sum(r[i] for r in both)/len(both), 2)
                                 if len(both) >= 3 else None for i, key in enumerate(keys)})


def summarize(rows):
    methods = ('single', 'pos')
    codecs = ('source', 'crf28')
    result = {}
    for i, codec in enumerate(codecs):
        pairs = [entry[i] for entry in rows]
        group = dict(eligible=len(pairs), paired=paired(pairs, methods))
        for j, name in enumerate(methods):
            accepted = [p[j] for p in pairs if p[j] is not None]
            group[name] = dict(outputs=len(accepted), within5=sum(e <= 5 for e in accepted),
                               over10=sum(e > 10 for e in accepted))
        result[codec] = group
    result['across_encodes'] = {
        key: paired([(a[i], b[i]) for a, b in rows], codecs)
        for i, key in enumerate(methods)}
    return result


def evaluate(sample, folder, workers=1):
    from collections import Counter
    if hashlib.sha256(json.dumps(sample).encode()).hexdigest() != LOCK:
        raise ValueError('Sample lock mismatch')
    weights = verify(folder)
    excluded = Counter()
    rows = []
    def measure(location):
        with tempfile.TemporaryDirectory() as work:
            contact, prefix = download(location, Path(work))
            target = reference(contact)
            if target is None:
                return 'reference'
            paths = prepare(prefix)
            if paths is None:
                return 'timing'
            return tuple(errors(p, weights, target) for p in paths)

    with ThreadPoolExecutor(workers) as pool:
        for result in pool.map(measure, sample):
            if isinstance(result, str):
                excluded[result] += 1
            else:
                rows.append(result)
    return dict(selected=len(sample), excluded=excluded, results=summarize(rows))


LOCK = '916401e1f9b2cd84813b766a016039b523d4376e841243fb6acca9e0bfe2e2f5'


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('metadata', type=Path)
    parser.add_argument('checkpoint', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(evaluate(select(inventory(args.metadata)), args.checkpoint),
                     indent=2, allow_nan=False))
