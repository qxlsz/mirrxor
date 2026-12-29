#!/bin/sh
# Only run with an authorized local benchmark fixture, from the repository root.
set -eu
umask 077
set -C
.private/env/bin/python -c 'from benchmark_v02 import ROOT, reference; print(reference(ROOT / "sample1.csv"))' > .private/webtest.bpm
cd .private
ffmpeg -loglevel error -n -i sample1.avi -an -pix_fmt yuv420p -crf 12 -preset fast webtest.mp4
ffmpeg -loglevel error -n -i webtest.mp4 -an -pix_fmt yuv420p -r 30 webtest.y4m
ffmpeg -loglevel error -n -i webtest.mp4 -t 2 -filter_complex '[0:v]split=2[a][b];[a][b]hstack' -an -crf 12 two.mp4
ffmpeg -loglevel error -n -f lavfi -i color=gray:s=640x480:r=30 -t 2 -c:v libx264 -b:v 500k -minrate 500k -maxrate 500k -bufsize 500k -x264-params nal-hrd=cbr empty.mp4
