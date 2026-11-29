#!/usr/bin/env bash
# Regenerates the placeholder media in src/platform_api/placeholder/.
# Needs ffmpeg with libx264 and drawtext. Run from services/api:
#   bash scripts/generate_placeholders.sh
# FONT overrides the font file. Keep the counts in src/platform_api/media.py in sync.
set -euo pipefail

cd "$(dirname "$0")/../src/platform_api"
mkdir -p placeholder && cd placeholder

FONT="${FONT:-}"
if [ -z "$FONT" ]; then
  for candidate in /System/Library/Fonts/Supplemental/Arial.ttf /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf; do
    if [ -f "$candidate" ]; then FONT="$candidate"; break; fi
  done
fi
[ -n "$FONT" ] || { echo "No font found; set FONT=/path/to/font.ttf" >&2; exit 1; }

ff() { ffmpeg -v error -y "$@"; }

label() {
  echo "drawtext=fontfile=${FONT}:text='$1':fontcolor=white:fontsize=36:x=(w-text_w)/2:y=(h-text_h)/2"
}

# image <n> <color> <color>
image() {
  ff -f lavfi -i "gradients=size=720x1280:c0=$2:c1=$3:x0=0:y0=0:x1=720:y1=1280:duration=1:rate=1" \
    -vf "$(label 'Placeholder image')" -frames:v 1 -q:v 5 "image-$1.jpg"
  ff -i "image-$1.jpg" -vf "scale=360:-2" -q:v 6 "image-$1-thumb.jpg"
}

# video <n> <color> <color>: 6 s moving gradient, 9:16.
video() {
  ff -f lavfi -i "gradients=size=540x960:c0=$2:c1=$3:speed=0.03:duration=6:rate=24:seed=$1" \
    -vf "$(label 'Placeholder video')" \
    -c:v libx264 -profile:v main -pix_fmt yuv420p -crf 30 -preset slow -movflags +faststart -an \
    "video-$1.mp4"
  ff -i "video-$1.mp4" -frames:v 1 -vf "scale=360:-2" -q:v 6 "video-$1-thumb.jpg"
}

# avatar <n> <color> <color>
avatar() {
  ff -f lavfi -i "gradients=size=256x256:c0=$2:c1=$3:x0=0:y0=0:x1=256:y1=256:duration=1:rate=1" \
    -frames:v 1 -q:v 5 "avatar-$1.jpg"
}

image 1 0x1b4332 0x74c69d
image 2 0x6d2e46 0xd5a18e
image 3 0x03045e 0x00b4d8
video 1 0x3c096c 0xff6d00
video 2 0x003049 0xd62828
avatar 1 0x2e7d32 0xaed581
avatar 2 0x6a1b9a 0xf48fb1
avatar 3 0x0d47a1 0x4dd0e1
avatar 4 0xe65100 0xffd54f
