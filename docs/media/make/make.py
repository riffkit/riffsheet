"""Draw the pictures in docs/media made from the examples and from videos made with Riffkit: README.md in
this folder says when and how.

    python3 docs/media/make/make.py WORK [FRAMES]

WORK keeps the downloaded videos, their scans and the drawn frames. The results are in WORK/out:
media/ for docs/media, and site/ for riffkit.ai. FRAMES is the folder of frames that
examples/in-this-town/code drew; without it, code_town.jpg is not drawn.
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
# The pictures of videos made with Riffkit: frames of its comparison videos on riffkit.ai, by number from 0.
# swap_anime: in each of red-carpet's 3 shots, where the divider moving across that video is near the middle
# (1.03, 5.03 and 9.03 s at 30 frames a second). swap_background: about the middle of outfit-rules' first,
# second and last shot (1.21, 3.25 and 7.13 s at 24). more_swaps: two more videos at 0.5 s.
SWAPS = {
    "swap_anime.jpg": [("swap-anime-compare", n) for n in (31, 151, 271)],
    "swap_background.jpg": [("swap-background-compare", n) for n in (29, 78, 171)],
    "more_swaps.jpg": [("swap-outfit-compare-v4", 12), ("outfit-place-swap-compare", 12)],
}
# code_town.jpg: these frames of in-this-town, one from each shot, over the same frames of its version in code
TOWN, TOWN_FRAMES = "in-this-town-opening", (50, 106, 192, 270)
# the videos name no color matrix: browsers show an HD video without one as BT.709, ffmpeg reads it as BT.601
RGB = "scale=in_color_matrix=bt709:in_range=tv,format=rgb24"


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
    ffmpeg("-i", video, "-vf", RGB, "-fps_mode", "passthrough", "-start_number", "0", os.path.join(frames, "%04d.png"))
    count = len(os.listdir(frames))

    def frame_at(t):
        return Image.open(os.path.join(frames, f"{min(int(t * FPS + 1e-6), count - 1):04d}.png"))

    return draw.Example(os.path.join(ROOT, "examples", name), scan), frame_at, count


def showcase_frame(folder, video, n):
    """Frame `n` of a video on riffkit.ai, which `folder` keeps."""
    path = os.path.join(folder, f"{video}.mp4")
    if not os.path.exists(path):
        run("curl", "-fsS", "-o", path, f"https://riffkit.ai/showcase/{video}.mp4")
    frame = os.path.join(folder, f"{video}-{n}.png")
    ffmpeg("-i", path, "-vf", f"select=eq(n\\,{n}),{RGB}", "-frames:v", "1", frame)
    return Image.open(frame)


def code_town(work, media, drawn):
    """Draw the frames of in-this-town that TOWN_FRAMES names over those of its version in code, in `drawn`."""
    folder = fresh(work, "code_town")
    originals = [showcase_frame(folder, TOWN, n) for n in TOWN_FRAMES]
    remakes = [Image.open(os.path.join(drawn, f"f{n:04d}.png")) for n in TOWN_FRAMES]
    picture = draw.code_version(originals, remakes)
    picture.save(os.path.join(media, "code_town.jpg"), quality=86, optimize=True, progressive=True)


def swaps(work, media):
    """Draw the pictures of videos made with Riffkit, from the frames SWAPS names."""
    folder = fresh(work, "swaps")
    for name, shown in SWAPS.items():
        frames = [showcase_frame(folder, video, n) for video, n in shown]
        picture = draw.swaps(frames, wipe=name == "swap_anime.jpg")
        picture.save(os.path.join(media, name), quality=86, optimize=True, progressive=True)


def main():
    if len(sys.argv) not in (2, 3):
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
    swaps(work, media)
    if len(sys.argv) == 3:
        code_town(work, media, sys.argv[2])
    else:
        print("code_town.jpg: not drawn (no FRAMES given)")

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
