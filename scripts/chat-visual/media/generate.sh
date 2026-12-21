#!/usr/bin/env bash
# Regenerate in a fresh staging directory and review before replacing the fixtures.
set -euo pipefail
tmp=${1:?Provide an empty output directory}
mkdir -p "$tmp"
# Small synthetic media, never real contacts, files or conversations.
ffmpeg -n -loglevel error -f lavfi -i testsrc2=size=240x180 -frames:v 1 "$tmp/pattern.png"
ffmpeg -n -loglevel error -loop 1 -framerate 12 -i "$tmp/pattern.png" -t 3 -c:v libx264 -pix_fmt yuv420p "$tmp/clip.mp4"
# The API 35 emulator uses Goldfish for both H.264 and VP9. Use MPEG-4
# Part 2 for the Android fixture so that decoding can run in software.
# Leave time to expose the controls and pause on a frame while decoding.
ffmpeg -n -loglevel error -loop 1 -framerate 12 -i "$tmp/pattern.png" -t 24 -c:v mpeg4 -q:v 2 -pix_fmt yuv420p "$tmp/android.mp4"
ffmpeg -n -loglevel error -f lavfi -i sine=frequency=440:duration=1 "$tmp/tone.wav"
