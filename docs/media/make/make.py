"""Draw the pictures made from the two examples: README.md in this folder says when and how.

    python3 docs/media/make/make.py WORK

WORK keeps the downloaded videos, their scans and the drawn frames. The results are in WORK/out:
media/ for docs/media, and site/ for riffkit.ai.
"""

import json
import os
import shutil
import subprocess
import sys

import draw
from PIL import Image

ROOT = draw.ROOT
TOOL = os.path.join(ROOT, "skills", "riffsheet", "scripts", "riffsheet.py")
VIDEOS = {
    "red-carpet": "https://riffkit.ai/showcase/hero-center-v2.mp4",
    "outfit-rules": "https://riffkit.ai/showcase/riff-3-v2.mp4",
}
FPS = 24  # of both videos
HERO_AT, SOCIAL_AT, OUTFIT_AT = 9.5, 5.8, 1.92  # the moments the still pictures show, in seconds


def run(*command):
    subprocess.run(command, check=True)


def ffmpeg(*args):
    run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args)


def fresh(*parts):
    folder = os.path.join(*parts)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    return folder


def prepare(name, work):
    """Download the example's video, scan it and save every frame. Returns the example and a function
    that opens the frame shown at a time."""
    folder = fresh(work, name)
    video = os.path.join(folder, f"{name}.mp4")
    run("curl", "-fsS", "-o", video, VIDEOS[name])
    scan = os.path.join(folder, "scan")
    # no transcript: the words drawn are the committed example's, and nothing else drawn depends on one
    run(sys.executable, "-I", TOOL, "scan", video, "--out", scan)
    frames = fresh(folder, "frames")
    # the videos name no color matrix: browsers show an HD video without one as BT.709, ffmpeg reads it as BT.601
    rgb = "scale=in_color_matrix=bt709:in_range=tv,format=rgb24"
    ffmpeg("-i", video, "-vf", rgb, "-fps_mode", "passthrough", "-start_number", "0", os.path.join(frames, "%04d.png"))
    count = len(os.listdir(frames))

    def frame_at(t):
        return Image.open(os.path.join(frames, f"{min(int(t * FPS + 1e-6), count - 1):04d}.png"))

    return draw.Example(os.path.join(ROOT, "examples", name), scan), frame_at, count


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    work = os.path.abspath(sys.argv[1])
    os.makedirs(work, exist_ok=True)
    media, site = fresh(work, "out", "media"), fresh(work, "out", "site")
    with open(os.path.join(ROOT, "skills", "riffsheet", ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
        version = json.load(f)["version"]
    page = os.path.join(site, "riffsheet-red-carpet")

    red, red_at, count = prepare("red-carpet", work)
    still = os.path.join(media, "hero_still.png")
    draw.hero(red, HERO_AT, red_at(HERO_AT)).save(still)
    preview = os.path.join(media, "social_preview.png")
    draw.social(red, SOCIAL_AT, red_at(SOCIAL_AT)).save(preview)
    outfit, outfit_at, _ = prepare("outfit-rules", work)
    draw.outfit_rules(outfit, OUTFIT_AT, outfit_at(OUTFIT_AT)).save(os.path.join(media, "example2_still.png"))

    # the README's GIF: 8 frames a second at three quarters of the size, in 128 colors
    gif = fresh(work, "gif")
    for k in range(count * 8 // FPS):
        draw.hero(red, k / 8, red_at(k / 8), 0.75).save(os.path.join(gif, f"{k:03d}.png"))
    palette = os.path.join(work, "palette.png")
    source = ("-framerate", "8", "-i", os.path.join(gif, "%03d.png"))
    ffmpeg(*source, "-vf", "palettegen=max_colors=128:stats_mode=full", palette)
    dither = "paletteuse=dither=bayer:bayer_scale=4"
    ffmpeg(*source, "-i", palette, "-lavfi", dither, "-loop", "0", os.path.join(media, "hero.gif"))

    # the page's video: every frame, no sound, in BT.709 and saying so, so that its colors are the poster's. One
    # thread, so that the same ffmpeg makes the same file on computers with different numbers of cores
    movie = fresh(work, "movie")
    for k in range(count):
        draw.hero(red, k / FPS, red_at(k / FPS)).save(os.path.join(movie, f"{k:04d}.png"), compress_level=1)
    said = "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
    yuv = f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,{said}"
    encode = f"-vf {yuv} -c:v libx264 -preset slow -crf 20 -threads 1 -movflags +faststart"
    exact = "-fflags +bitexact -flags:v +bitexact -map_metadata -1"
    frames = os.path.join(movie, "%04d.png")
    ffmpeg("-framerate", str(FPS), "-i", frames, *encode.split(), *exact.split(), f"{page}-{version}.mp4")
    run("cwebp", "-quiet", "-q", "85", still, "-o", f"{page}-{version}.webp")
    shutil.copyfile(preview, f"{page}-share-{version}.png")

    print(f"riffsheet {version}, in {os.path.join(work, 'out')}:")
    for folder in (media, site):
        for name in sorted(os.listdir(folder)):
            size = os.path.getsize(os.path.join(folder, name))
            print(f"  {os.path.basename(folder)}/{name}  {size / 1000:,.0f} kB")


if __name__ == "__main__":
    main()
