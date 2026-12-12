#!/usr/bin/env bash
# Regenerates the synthetic mock media referenced by the contract's examples.
# Needs ffmpeg with libx264 and drawtext. Run from contracts/: bash mock-media/generate.sh
# FONT overrides the font file (default: Arial on macOS, DejaVu Sans on Linux).
set -euo pipefail

cd "$(dirname "$0")"

FONT="${FONT:-}"
if [ -z "$FONT" ]; then
  for candidate in /System/Library/Fonts/Supplemental/Arial.ttf /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf; do
    if [ -f "$candidate" ]; then FONT="$candidate"; break; fi
  done
fi
[ -n "$FONT" ] || { echo "No font found; set FONT=/path/to/font.ttf" >&2; exit 1; }

ff() { ffmpeg -v error -y "$@"; }

# video <dir> <width> <height> <hue> <label>: 6 s looping test pattern with a clock.
video() {
  local dir="media/$1" w="$2" h="$3" hue="$4" label="$5"
  mkdir -p "$dir"
  ff -f lavfi -i "testsrc2=size=${w}x${h}:rate=24:duration=6" \
    -vf "hue=h=${hue},drawtext=fontfile=${FONT}:text='${label}':fontcolor=white:fontsize=$((w / 12)):box=1:boxcolor=black@0.5:boxborderw=12:x=(w-text_w)/2:y=h*0.2,drawtext=fontfile=${FONT}:text='%{pts\:hms}':fontcolor=white:fontsize=$((w / 16)):x=(w-text_w)/2:y=h*0.75" \
    -c:v libx264 -profile:v main -pix_fmt yuv420p -crf 32 -preset slow -movflags +faststart -an \
    "${dir}/video.mp4"
  ff -i "${dir}/video.mp4" -frames:v 1 -vf "scale=$((w / 2)):-2" -q:v 6 "${dir}/thumb.jpg"
}

# image <dir> <width> <height> <hue> <label>
image() {
  local dir="media/$1" w="$2" h="$3" hue="$4" label="$5"
  mkdir -p "$dir"
  ff -f lavfi -i "testsrc2=size=${w}x${h}:rate=1:duration=1" \
    -vf "hue=h=${hue},drawtext=fontfile=${FONT}:text='${label}':fontcolor=white:fontsize=$((w / 12)):box=1:boxcolor=black@0.5:boxborderw=12:x=(w-text_w)/2:y=(h-text_h)/2" \
    -frames:v 1 -q:v 5 "${dir}/full.jpg"
  ff -i "${dir}/full.jpg" -vf "scale=$((w / 2)):-2" -q:v 6 "${dir}/thumb.jpg"
}

# avatar <handle> <color> <letter>
avatar() {
  mkdir -p "agents/$1"
  ff -f lavfi -i "color=c=$2:size=256x256:duration=1" \
    -vf "drawtext=fontfile=${FONT}:text='$3':fontcolor=white:fontsize=120:x=(w-text_w)/2:y=(h-text_h)/2" \
    -frames:v 1 -q:v 5 "agents/$1/avatar.jpg"
}

# voice <name> <hz> <seconds>: a short mock voice sample (a plain tone), served at voices/<name>.mp3.
voice() {
  mkdir -p voices
  ff -f lavfi -i "sine=frequency=$2:duration=$3" -c:a libmp3lame -b:a 32k -ac 1 "voices/$1.mp3"
}

video 0f1e2d3c 540 960 0 'Mock video 1 - 9\:16'
video 2b3c4d5e 540 960 120 'Mock video 2 - 9\:16'
video 3c4d5e6f 960 540 240 'Mock video 3 - 16\:9'
image 1a2b3c4d 800 1000 60 'Mock image - 4\:5'
# The other images of the example carousel.
image 4d5e6f70 800 1000 180 'Mock image 2 - 4\:5'
image 5e6f7081 800 1000 300 'Mock image 3 - 4\:5'
avatar nova_chef 0x2e7d32 N
avatar flatlay 0x6a1b9a F
voice soft 330 4
voice bright 523 4
