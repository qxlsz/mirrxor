#!/bin/sh
# Run only after reviewing MCD-rPPG terms and arranging private storage.
set -eu
umask 077
dest=.private
if [ "${1:-}" = transfer ]; then dest=.private/transfer; fi
mkdir -p "$dest"
cd "$dest"
base=https://huggingface.co/datasets/kyegorov/mcd_rppg/resolve/bf59b3cd1414c2a510d83c3125f16bb87d469ebb
fetch() {
    if [ ! -f "$2" ]; then
        curl -fsSL --retry 2 "$base/$1" -o "$2.part"
        mv "$2.part" "$2"
    fi
}
revision=${base##*/}
curl -fsSL "https://huggingface.co/api/datasets/kyegorov/mcd_rppg/revision/$revision" -o inventory.json
ids=$(python -c 'import json,re
files = json.load(open("inventory.json"))["siblings"]
ids = sorted(m[1] for f in files if (m := re.fullmatch(r"video/([0-9]+)_FullHDwebcam_after\.avi", f["rfilename"])))
assert len(ids) == len(set(ids)) == 600
print(" ".join(ids[:5]))')
set -- $ids
for name in a b rest d c e; do
    case $name in
        a) id=$1 ;;
        b|rest) id=$2 ;;
        c) id=$3 ;;
        d) id=$4 ;;
        e) id=$5 ;;
    esac
    state=after
    if [ "$name" = rest ]; then
        state=before
    fi
    fetch "ppg_sync_npy/mcd__${id}__${state}_front.npy" "$name.npy"
    fetch "video/${id}_FullHDwebcam_${state}.avi" "$name.avi"
done
for id in c e; do
    for crf in 28 43; do
        suffix=mid.mp4
        if [ "$crf" = 43 ]; then suffix=mp4; fi
        ffmpeg -nostdin -y -loglevel error -i "$id.avi" -an -t 160 -c:v libx264 -crf "$crf" -preset fast "$id.$suffix"
    done
done
ffmpeg -nostdin -y -loglevel error -i c.avi -t 20 -an -c:v libx264 -crf 16 demo.mp4
ffmpeg -nostdin -y -loglevel error -f lavfi -i color=gray:s=320x240:r=30 -t 20 -c:v libvpx-vp9 blank.webm
