#!/usr/bin/env bash
# CI only (Ubuntu runners): installs ffmpeg, keeping the downloaded packages in the folder
# given, so that actions/cache can bring them back. Ubuntu's mirror sometimes serves them
# at under 100 kB/s: 15 minutes for 66 MB. Run `apt-get update` first.
set -euo pipefail

[ "$#" -eq 1 ] || { echo "usage: ci-install-ffmpeg.sh <package folder>" >&2; exit 2; }
packages="$1"
mkdir -p "$packages/partial"

# apt takes a package it finds there, after checking it against the index.
sudo apt-get install -y --no-install-recommends \
  -o Dir::Cache::Archives="$packages" \
  -o APT::Keep-Downloaded-Packages=true \
  -o Acquire::Retries=3 \
  ffmpeg
# apt wrote them as root; the cache is saved as the runner's user.
sudo chown -R "$(id -u):$(id -g)" "$packages"
ffmpeg -version | head -n 1
