#!/bin/sh
# Draws the 289 frames and joins them, with the original video's sound, into town.mp4 (README.md, one folder up).
# Needs macOS with Google Chrome, Node and ffmpeg; downloads three.js and the original video.
set -e
cd "$(dirname "$0")"
npm install --no-package-lock --no-audit --no-fund
node server.mjs frames 'w=1080&n=96'
curl -fsS -o original.mp4 https://riffkit.ai/showcase/in-this-town-opening.mp4
ffmpeg -v error -y -framerate 24 -i frames/f%04d.png -i original.mp4 -map 0:v -map 1:a \
  -c:v libx264 -crf 16 -preset slow -pix_fmt yuv420p -c:a copy -movflags +faststart town.mp4
