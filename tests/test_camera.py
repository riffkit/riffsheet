"""The camera `scan` measures: at each shot change, whether the picture after is the picture before pushed in or
pulled out (a crop of it), the same framing at its own size, or another picture; within each shot, the whole picture's
path, its moves and its shakes, and the shares of the picture that hold still, move with the fit or do neither; and
the camera of a shot measured by `camera` with what is not background left out.

Three drawn clips of still textures (each in its own colors) seen through a drawn camera (each frame a crop of a
texture scaled to the frame), so every value is known from how it was drawn. The first:

  P1  0-44    texture A, the wide picture panning: the crop moves 1.2 texture pixels right a frame;
  P2  45-89   texture A, the same moving picture pushed in 1.5x (a crop of it, off center), still panning;
  P3  90-134  texture A, the wide picture again, held: a pull out, then a locked camera;
  P4  135-194 texture B (another picture), a smooth push-in from 1.0 to 1.3 over frames 150-170, held around it;
  P5  195-239 texture C, a pan: the crop moves 108 texture pixels right over frames 205-225;
  P6  240-284 texture D, held by a shaking hand: up to 3 texture pixels and 1% of size of random jitter a frame.

The second (states2, subject_box, make_camera2_clip): an eased push-in shown with a frame dropped in every five, a
slow push-in, a slow pan, a locked camera with something large stepping toward it, the same framing with another
subject and brighter light, two other pictures under one caption, and a split screen with a still pane. The third
(states3, make_camera3_clip): a pan under a band of held words, a pan behind a still rectangle drawn on the screen
(all along, and for its first second only), and a held picture with a flat band over its top.

The thresholds these clips check (framing.LINE_MIN, PLACE_ROWS, camera.SHAKE, MOVE_MIN) also hold on real clips: on a
talking-head video cut from one wide take, every punch-in and punch-out lines up 6 to 15 blocks against 0 for the
picture turned upside down, while the cuts between handheld takes of one object line up 3 at most; at a cut to a new
outfit in one framing, or a jump cut, the parts in place line up in 13 to 28 rows of 16 x 28 blocks, at cuts to other
pictures (caption lines held over both among them) in 8 at most; locked shots shake under 0.0005 in both components and
hand-held shots 0.0013 to 0.007 in the larger one. On 15 real clips, the whole picture's moves on shots from a still
camera (a tripod shot with someone walking in front, a laptop lowered toward a propped camera, a person leaning back)
had 0.00 to 0.11 of the picture moving with the fit, and the camera moves checked on frames 0.10 to 0.61, the lowest
under captions held over an arc."""

import itertools
import json
import math
import os
import random
import sys
import unittest
import unittest.mock

from tests import clips
from tests.clips import CLIPS, FPS, H, W, cs, ff, index, ok, refused, scan

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
import riffsheet_lib.camera  # noqa: E402
import riffsheet_lib.camfit  # noqa: E402
import riffsheet_lib.campath  # noqa: E402
import riffsheet_lib.camshake  # noqa: E402
import riffsheet_lib.coverage  # noqa: E402
import riffsheet_lib.details  # noqa: E402
import riffsheet_lib.framing  # noqa: E402
import riffsheet_lib.ledger  # noqa: E402
import riffsheet_lib.sources  # noqa: E402

BASE = 1.4  # at zoom 1 a frame shows 1.4 x 360 by 1.4 x 640 texture pixels: the texture is twice the frame
TRUTH = {}  # frame -> the drawn crop: center (texture pixels), width and height
SCALE, BOX, PLACE, SECONDS = 0.02, 0.01, 0.01, 0.15  # tolerances: scale, crop box, shift (shares), times


def setUpModule():
    clips.setUpModule()
    if "camera" not in CLIPS:
        make_camera_clip()
    if "camera2" not in CLIPS:
        make_camera2_clip()
    if "camera3" not in CLIPS:
        make_camera3_clip()


COLORS = (("#5080E0", "#203040"), ("#E08050", "#402010"), ("#60C060", "#103010"), ("#D0D040", "#303010"))


def texture_png(path, seed, colors):
    """A busy picture twice the frame's size: blurred cells in two colors, a cell about 4% of the frame across
    (detail the camera's small analysis pictures still show)."""
    life, dead = colors
    ff(
        "-f",
        "lavfi",
        "-i",
        f"life=s=36x64:ratio=0.45:seed={seed}:mold=0:life_color={life}:death_color={dead}",
        "-vf",
        "trim=end_frame=1,scale=720:1280:flags=bicubic,gblur=sigma=6,format=rgb24",
        "-frames:v",
        "1",
        path,
    )


def crop_of(zoom, ox, oy):
    cw, ch = round(BASE * W / zoom / 2) * 2, round(BASE * H / zoom / 2) * 2
    return cw, ch, round((2 * W - cw) / 2 + ox), round((2 * H - ch) / 2 + oy)


def smoothstep(u):
    return u * u * (3 - 2 * u)


def states():
    """frame -> (texture, zoom, x offset, y offset) as the module docstring lays them out."""
    S = {}
    for f in range(0, 45):
        S[f] = (0, 1.0, -60 + 1.2 * f, 0)
    for f in range(45, 90):
        S[f] = (0, 1.5, -60 + 1.2 * f + 50, -50)
    for f in range(90, 135):
        S[f] = (0, 1.0, -60 + 1.2 * 90, 0)
    for f in range(135, 195):
        u = min(1.0, max(0.0, (f - 150) / 20))
        S[f] = (1, 1.0 + 0.3 * smoothstep(u), 0, 0)
    for f in range(195, 240):
        u = min(1.0, max(0.0, (f - 205) / 20))
        S[f] = (2, 1.0, -54 + 108 * u, 0)
    rnd = random.Random(7)
    for f in range(240, 285):
        S[f] = (3, 1.0 + rnd.uniform(-0.01, 0.01), rnd.uniform(-3, 3), rnd.uniform(-3, 3))
    return S


def make_camera_clip():
    work = os.path.join(clips.WORK, "camera")
    os.makedirs(work)
    texs = []
    for k, seed in enumerate((5, 11, 23, 31)):
        texs.append(os.path.join(work, f"texture{k}.png"))
        texture_png(texs[-1], seed, COLORS[k])
    S = states()
    for k, tex in enumerate(texs):
        frames = sorted(f for f, st in S.items() if st[0] == k)
        g = [f"[0:v]split={len(frames)}" + "".join(f"[u{j}]" for j in range(len(frames)))]
        outs = []
        for j, f in enumerate(frames):
            cw, ch, x, y = crop_of(*S[f][1:])
            TRUTH[f] = {"cx": x + cw / 2, "cy": y + ch / 2, "cw": cw, "ch": ch}
            g.append(f"[u{j}]crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,setsar=1[o{j}]")
            outs += ["-map", f"[o{j}]", "-frames:v", "1", os.path.join(work, f"f{f:04d}.png")]
        ff("-i", tex, "-filter_complex", ";".join(g), *outs)
    CLIPS["camera"] = os.path.join(work, "camera clip.mp4")
    ff(
        "-framerate",
        str(FPS),
        "-i",
        os.path.join(work, "f%04d.png"),
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        CLIPS["camera"],
    )


TRUTH2 = {}  # frame -> the second clip's drawn crop (its camera parts): center, width and height in texture pixels
SUBJECT = (60, 190, 180, 330)  # the box (x, y, width, height, frame pixels) something stands in, in front of a still
# picture, in the second clip's P10 and P11


def states2():
    """frame -> (texture, zoom, x offset, y offset) of the second clip's parts seen through a drawn camera:

    P7   0-89     texture 0, an eased push-in from 1.0 to 2.0, shown with a frame dropped in every five (a 30-fps
                  picture shown at 24 fps and back): the picture moves on by one step, one, one, then two;
    P8   90-179   texture 1, a slow push-in, 1.0 to 1.08 at an even pace over 3 s (0.026 a second, as a log);
    P9   180-269  texture 2, a slow pan: the crop moves half a texture pixel a frame (0.03 of the frame a second);
    P12  450-479  texture 6, held;
    P13  480-509  texture 7, held.
    (P10, P11 and P14 are drawn by make_camera2_clip.)"""
    S = {}
    last = 89 * 5 // 4
    for f in range(0, 90):
        S[f] = (0, 1.0 + smoothstep((f * 5 // 4) / last), 0, 0)
    for f in range(90, 180):
        S[f] = (1, 1.08 ** ((f - 90) / 89), 0, 0)
    for f in range(180, 270):
        S[f] = (2, 1.0, -22 + 0.5 * (f - 180), 0)
    for f in range(450, 510):
        S[f] = (6 if f < 480 else 7, 1.0, 0, 0)
    return S


def subject_box(f):
    """Where the second clip's subject stands at frame f (x, y, width, height): in P10 (270-359) it steps toward the
    camera on an eased course, growing 1.4 times up and to the right from its left foot, which moves 30 pixels right
    (each edge moves one way only); in P11 (360-449) another one stands still in the first box."""
    if f >= 360:
        return SUBJECT
    u = smoothstep((f - 270) / 89)
    x, y, w, h = SUBJECT
    g = 1 + 0.4 * u
    w2, h2 = round(w * g / 2) * 2, round(h * g / 2) * 2
    return x + round(30 * u), y + h - h2, w2, h2


def make_camera2_clip():
    """The second camera clip, 19 s: the parts of states2, and a locked camera on a picture (texture 3) with
    something large in front of it (texture 4) stepping toward the camera (P10, 270-359), then at 360 the same framing
    with the light 16 levels brighter and another subject (texture 5) in the first box (P11, 360-449). Two lines of
    words on a white band (y 50-170) stand over P12 and P13, so the cut at 480 joins two other pictures under one
    caption. P14 (510-569) is a split screen: its top 256 rows a still picture (texture 1), the rest a picture
    (texture 2) whose crop moves 2 texture pixels left a frame."""
    work = os.path.join(clips.WORK, "camera2")
    os.makedirs(work)
    texs = []
    for k, seed in enumerate((41, 43, 47, 53, 59, 61, 67, 71)):
        texs.append(os.path.join(work, f"texture{k}.png"))
        texture_png(texs[-1], seed, COLORS[(k + k // 4) % 4])
    S = states2()
    for k in sorted({st[0] for st in S.values()}):
        frames = sorted(f for f, st in S.items() if st[0] == k)
        g = [f"[0:v]split={len(frames)}" + "".join(f"[u{j}]" for j in range(len(frames)))]
        outs = []
        for j, f in enumerate(frames):
            cw, ch, x, y = crop_of(*S[f][1:])
            TRUTH2[f] = {"cx": x + cw / 2, "cy": y + ch / 2, "cw": cw, "ch": ch}
            g.append(f"[u{j}]crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,setsar=1[o{j}]")
            outs += ["-map", f"[o{j}]", "-frames:v", "1", os.path.join(work, f"f{f:04d}.png")]
        ff("-i", texs[k], "-filter_complex", ";".join(g), *outs)
    cw, ch, x, y = crop_of(1.0, 0, 0)
    for frames, subj, light in ((range(270, 360), texs[4], ""), (range(360, 450), texs[5], ",eq=brightness=0.0627")):
        n = len(frames)
        g = [
            f"[0:v]crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,setsar=1{light},split={n}"
            + "".join(f"[b{j}]" for j in range(n)),
            f"[1:v]crop={W}:{H}:{W // 2}:{H // 2},split={n}" + "".join(f"[s{j}]" for j in range(n)),
        ]
        outs = []
        for j, f in enumerate(frames):
            bx, by, bw, bh = subject_box(f)
            g.append(f"[s{j}]scale={bw}:{bh}:flags=lanczos[t{j}];[b{j}][t{j}]overlay={bx}:{by},format=rgb24[o{j}]")
            outs += ["-map", f"[o{j}]", "-frames:v", "1", os.path.join(work, f"f{f:04d}.png")]
        ff("-i", texs[3], "-i", subj, "-filter_complex", ";".join(g), *outs)
    frames = range(510, 570)
    g = [
        f"[0:v]crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,setsar=1,crop={W}:256:0:0,split={len(frames)}"
        + "".join(f"[a{j}]" for j in range(len(frames))),
        f"[1:v]split={len(frames)}" + "".join(f"[u{j}]" for j in range(len(frames))),
    ]
    outs = []
    for j, f in enumerate(frames):
        cw2, ch2, x2, y2 = crop_of(1.0, 60 - 2 * (f - 510), 0)
        g.append(
            f"[u{j}]crop={cw2}:{ch2}:{x2}:{y2},scale={W}:{H}:flags=lanczos,setsar=1,crop={W}:{H - 256}:0:256[d{j}];"
            f"[a{j}][d{j}]vstack,format=rgb24[o{j}]"
        )
        outs += ["-map", f"[o{j}]", "-frames:v", "1", os.path.join(work, f"f{f:04d}.png")]
    ff("-i", texs[1], "-i", texs[2], "-filter_complex", ";".join(g), *outs)
    CLIPS["camera2"] = os.path.join(work, "camera clip 2.mp4")
    ff(
        "-framerate",
        str(FPS),
        "-i",
        os.path.join(work, "f%04d.png"),
        "-vf",
        "drawbox=x=0:y=50:w=iw:h=120:color=white:t=fill:enable='between(n,450,509)',"
        + clips.text_filter("SAME WORDS", 450, 509, 60)
        + ","
        + clips.text_filter("OVER BOTH", 450, 509, 116),
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        CLIPS["camera2"],
    )


TRUTH3 = {}  # frame -> the third clip's drawn crop: center, width and height in texture pixels
BAND = (64, 141)  # the caption band over the third clip's first shot: its rows (0.10 to 0.22 of the frame)
RECT = (72, 192, 216, 448)  # the still rectangle in front of its second and third shots: x, y, width, height
GRAY_ROWS = 128  # the uniform band over the top of its fourth shot (0.2 of the frame)
LINES = (61, 290, 519)  # the top rows of the three caption lines held over C5 to C7: words on a white box 60 rows
# tall from x 40 to 320
MARK = (250, 596, 356, 636)  # the corner mark held over C5 to C7: x0, y0, x1, y1
SUBJ5, SUBJ6 = (90, 220, 150, 250), (150, 240, 150, 250)  # what stands in front in C5 and in C6: x, y, w, h
SEAM = 400  # C8 and C9 are a split screen: rows above SEAM one picture (another one in C9), below it the same
PANE_SUBJ8, PANE_SUBJ9 = (0, 470, 360, 70), (0, 480, 360, 70)  # what stands in the lower pane in C8 and C9
JITTER = 18  # C10: the crop jumps this many texture pixels right, then left, every frame (3.4 pixels of the
# 96-pixel picture the camera is measured on: an editor's shake)
CAP11 = (50, 170)  # C11: the rows of the caption band held over a push-in with a frame dropped in every five


def states3():
    """frame -> (texture, zoom, x offset, y offset) of the third clip (make_camera3_clip):

    C1  0-44     texture 0 panning: the crop moves 1.2 texture pixels right a frame, under a caption band;
    C2  45-89    texture 1 still, then panning 108 texture pixels right over its frames 10-30, eased, behind a still
                 rectangle drawn on the screen (as a face held at arm's length stays in place);
    C3  90-134   the same with texture 2, the rectangle drawn only for the shot's first second;
    C4  135-164  texture 3 held, its top a uniform gray band;
    C5  165-194  texture 5 held, something (texture 6) standing in front, under three caption lines and a corner mark;
    C6  195-224  the same framing of texture 5, the light 16 levels brighter, something else (texture 7) in front
                 elsewhere: a jump cut, under the same captions and mark;
    C7  225-254  texture 8 (another picture) under the same captions and mark;
    C8  255-284  a split screen: above SEAM texture 9, below it texture 10 with something (texture 11) in front;
    C9  285-314  above SEAM texture 12 (the upper pane turns its page), below it the same framing of texture 10 with
                 something else (texture 13) in front elsewhere: a jump cut in the lower pane;
    C10 315-362  texture 14 held by a shaking hand: the crop JITTER texture pixels right, then left, every frame;
    C11 363-452  texture 15, an eased push-in from 1.0 to 2.0 shown with a frame dropped in every five (as the second
                 clip's P7), under a caption band (CAP11) held all along.
    (The parts of C5 to C9 that do not move are drawn by make_camera3_clip.)"""
    S = {}
    for f in range(0, 45):
        S[f] = (0, 1.0, -27 + 1.2 * f, 0)
    for k, first in ((1, 45), (2, 90)):
        for f in range(first, first + 45):
            u = min(1.0, max(0.0, (f - first - 10) / 20))
            S[f] = (k, 1.0, -54 + 108 * smoothstep(u), 0)
    for f in range(135, 165):
        S[f] = (3, 1.0, 0, 0)
    for f in range(315, 363):
        S[f] = (14, 1.0, JITTER * (f % 2) - JITTER / 2, 0)
    last = 89 * 5 // 4
    for f in range(363, 453):
        S[f] = (15, 1.0 + smoothstep(((f - 363) * 5 // 4) / last), 0, 0)
    return S


def make_camera3_clip():
    """The third camera clip, 15.1 s: the shots of states3, a white band (BAND) with two words over the first, a
    rectangle of texture 4 (RECT) over the second and over the third's first second, a gray band over the top
    GRAY_ROWS rows of the fourth; three caption lines (LINES) and a corner mark (MARK) over the fifth to the seventh,
    over a still picture with something in front (SUBJ5, SUBJ6) and then another picture; a split screen (SEAM) in
    the eighth and ninth; a white band (CAP11) with two words over the eleventh."""
    work = os.path.join(clips.WORK, "camera3")
    os.makedirs(work)
    texs = []
    for k, seed in enumerate((79, 83, 89, 97, 101, 103, 107, 109, 113, 127, 131, 137, 139, 149, 151, 157)):
        texs.append(os.path.join(work, f"texture{k}.png"))
        texture_png(texs[-1], seed, COLORS[k % 4])
    S = states3()
    for k in sorted({st[0] for st in S.values()}):
        frames = sorted(f for f, st in S.items() if st[0] == k)
        g = [f"[0:v]split={len(frames)}" + "".join(f"[u{j}]" for j in range(len(frames)))]
        outs = []
        for j, f in enumerate(frames):
            cw, ch, x, y = crop_of(*S[f][1:])
            TRUTH3[f] = {"cx": x + cw / 2, "cy": y + ch / 2, "cw": cw, "ch": ch}
            g.append(f"[u{j}]crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,setsar=1[o{j}]")
            outs += ["-map", f"[o{j}]", "-frames:v", "1", os.path.join(work, f"f{f:04d}.png")]
        ff("-i", texs[k], "-filter_complex", ";".join(g), *outs)
    cw, ch, x, y = crop_of(1.0, 0, 0)
    whole = f"crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,setsar=1"
    # C5 to C7: a still picture with something in front, the same framing with something else, another picture
    for frames, back, front, box, light in (
        (range(165, 195), 5, 6, SUBJ5, ""),
        (range(195, 225), 5, 7, SUBJ6, ",eq=brightness=0.0627"),
        (range(225, 255), 8, None, None, ""),
    ):
        n = len(frames)
        g = [f"[0:v]{whole}{light},split={n}" + "".join(f"[b{j}]" for j in range(n))]
        if front is not None:
            g.append(f"[1:v]crop={box[2]}:{box[3]}:{W // 2}:{H // 2},split={n}" + "".join(f"[s{j}]" for j in range(n)))
        outs = []
        for j, f in enumerate(frames):
            if front is None:
                g.append(f"[b{j}]format=rgb24[o{j}]")
            else:
                g.append(f"[b{j}][s{j}]overlay={box[0]}:{box[1]},format=rgb24[o{j}]")
            outs += ["-map", f"[o{j}]", "-frames:v", "1", os.path.join(work, f"f{f:04d}.png")]
        ins = ["-i", texs[back]] + (["-i", texs[front]] if front is not None else [])
        ff(*ins, "-filter_complex", ";".join(g), *outs)
    # C8, C9: a split screen, the upper pane turning its page while the lower one jumps within one framing
    for frames, top, front, box in ((range(255, 285), 9, 11, PANE_SUBJ8), (range(285, 315), 12, 13, PANE_SUBJ9)):
        n = len(frames)
        g = [
            f"[0:v]{whole},crop={W}:{SEAM}:0:0,split={n}" + "".join(f"[a{j}]" for j in range(n)),
            f"[1:v]{whole},crop={W}:{H - SEAM}:0:{SEAM},split={n}" + "".join(f"[d{j}]" for j in range(n)),
            f"[2:v]crop={box[2]}:{box[3]}:{W // 2}:{H // 2},split={n}" + "".join(f"[s{j}]" for j in range(n)),
        ]
        outs = []
        for j, f in enumerate(frames):
            g.append(f"[a{j}][d{j}]vstack[v{j}];[v{j}][s{j}]overlay={box[0]}:{box[1]},format=rgb24[o{j}]")
            outs += ["-map", f"[o{j}]", "-frames:v", "1", os.path.join(work, f"f{f:04d}.png")]
        ff("-i", texs[top], "-i", texs[10], "-i", texs[front], "-filter_complex", ";".join(g), *outs)
    rect = os.path.join(work, "rect.png")
    x, y, w, h = RECT
    ff("-i", texs[4], "-vf", f"crop={w}:{h}:200:300", "-frames:v", "1", rect)
    CLIPS["camera3"] = os.path.join(work, "camera clip 3.mp4")
    font = riffsheet_lib.sheets.font_path()
    fo = f"fontfile={riffsheet_lib.media.fq(font)}:" if font else ""
    mark = (
        f"drawbox=x={MARK[0]}:y={MARK[1]}:w={MARK[2] - MARK[0]}:h={MARK[3] - MARK[1]}:color=white:t=fill:"
        f"enable='between(n,165,254)',drawtext={fo}text=@MARK:fontsize=28:fontcolor=black:x={MARK[0] + 6}:"
        f"y={MARK[1] + 6}:enable='between(n,165,254)'"
    )
    g = (
        f"[0:v][1:v]overlay={x}:{y}:shortest=1:enable='between(n,45,119)',"
        f"drawbox=x=0:y={BAND[0]}:w=iw:h={BAND[1] - BAND[0]}:color=white:t=fill:enable='between(n,0,44)',"
        + clips.text_filter("HELD WORDS", 0, 44, BAND[0] + 16)
        + f",drawbox=x=0:y=0:w=iw:h={GRAY_ROWS}:color=gray:t=fill:enable='between(n,135,164)',"
        + ",".join(
            f"drawbox=x=40:y={y}:w=280:h=60:color=white:t=fill:enable='between(n,165,254)',"
            + clips.text_filter(t, 165, 254, y + 8)
            for t, y in zip(("THREE HELD", "CAPTION", "LINES"), LINES)
        )
        + f",{mark},"
        + f"drawbox=x=0:y={CAP11[0]}:w=iw:h={CAP11[1] - CAP11[0]}:color=white:t=fill:enable='between(n,363,452)',"
        + clips.text_filter("SAME WORDS", 363, 452, CAP11[0] + 10)
        + ","
        + clips.text_filter("ALL ALONG", 363, 452, CAP11[0] + 66)
    )
    ff(
        "-framerate",
        str(FPS),
        "-i",
        os.path.join(work, "f%04d.png"),
        "-loop",
        "1",
        "-i",
        rect,
        "-filter_complex",
        g,
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        CLIPS["camera3"],
    )


def shot_at(ix, frame):
    return next(sh for sh in ix["shots"] if sh["frames"][0] <= frame <= sh["frames"][1])


def cut_at(ix, frame):
    return next(e for e in ix["events"] if e["kind"] == "cut" and e["frame"] == frame)


def content_shift(f0, f1, truth=TRUTH):
    """How far the picture's content moves from frame f0 to frame f1, as shares of the frame (right, down)."""
    a, b = truth[f0], truth[f1]
    return -(b["cx"] - a["cx"]) / a["cw"], -(b["cy"] - a["cy"]) / a["ch"]


class Framing(unittest.TestCase):
    """At each shot change: the same framing pushed in or pulled out, with its box, or another picture."""

    @classmethod
    def setUpClass(cls):
        cls.ix = index(scan("camera"))

    def test_the_cuts_are_found(self):
        self.assertEqual([e["frame"] for e in self.ix["events"] if e["kind"] == "cut"], [45, 90, 135, 195, 240])

    def box(self, tight, wide):
        """The tighter frame's crop as a box in the wider frame (shares)."""
        t, w = TRUTH[tight], TRUTH[wide]
        x0 = (t["cx"] - t["cw"] / 2 - (w["cx"] - w["cw"] / 2)) / w["cw"]
        y0 = (t["cy"] - t["ch"] / 2 - (w["cy"] - w["ch"] / 2)) / w["ch"]
        return [x0, y0, x0 + t["cw"] / w["cw"], y0 + t["ch"] / w["ch"]]

    def test_pushed_in(self):
        rec = cut_at(self.ix, 45)["framing"]
        self.assertTrue(rec["same_framing"], rec)
        self.assertEqual(rec["change"], "pushed in")
        self.assertLessEqual(abs(rec["scale"] - TRUTH[44]["cw"] / TRUTH[45]["cw"]), SCALE, rec)
        for got, want in zip(rec["crop"], self.box(45, 44)):
            self.assertLessEqual(abs(got - want), BOX, rec)
        self.assertGreaterEqual(rec["lined_up"], riffsheet_lib.framing.LINE_MIN)

    def test_pulled_out(self):
        rec = cut_at(self.ix, 90)["framing"]
        self.assertTrue(rec["same_framing"], rec)
        self.assertEqual(rec["change"], "pulled out")
        self.assertLessEqual(abs(rec["scale"] - TRUTH[89]["cw"] / TRUTH[90]["cw"]), SCALE, rec)
        for got, want in zip(rec["crop"], self.box(89, 90)):
            self.assertLessEqual(abs(got - want), BOX, rec)

    def test_another_picture(self):
        for f in (135, 195, 240):
            rec = cut_at(self.ix, f)["framing"]
            self.assertIs(rec["same_framing"], False, (f, rec))
            self.assertTrue(rec["why"], rec)

    def test_the_same_picture_turned_at_its_own_size(self):
        # the same picture turned 3 degrees about its middle, as a handheld camera rolls across a jump cut, alone and
        # with it moved 6 pixels left (3 of the 192-pixel picture the cut is fitted on): the same framing at its own
        # size both ways, its blocks in place under the fitted turn, which the record keeps. 02a37d8 lined the blocks
        # up under no motion when the fit found no shift, where a 3 degree turn moves the far ones 10 pixels: `another
        # picture` unshifted (on a real frame, 15 blocks in place in 8 rows), the same framing shifted
        work = os.path.join(clips.WORK, "turned")
        os.makedirs(work, exist_ok=True)
        tex = os.path.join(work, "texture.png")
        texture_png(tex, 41, COLORS[1])
        for shift in (0, 6):
            frames = []
            for k, (deg, dx) in enumerate(((0, 0), (3, shift))):
                frames.append(os.path.join(work, f"s{shift}_{k}.png"))
                cw, ch, x, y = crop_of(1.0, round(dx * BASE), 0)
                ff("-i", tex, "-vf", f"rotate={deg}*PI/180,crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos",
                   "-frames:v", "1", frames[-1])  # fmt: skip
            clip = os.path.join(work, f"s{shift}.mp4")
            ff("-framerate", "1", "-i", os.path.join(work, f"s{shift}_%d.png"), "-c:v", "libx264", "-crf", "16",
               "-pix_fmt", "yuv420p", clip)  # fmt: skip
            F = riffsheet_lib.camfit.decode(clip, {"width": W, "height": H}, 2, [0, 1], work)
            rec = riffsheet_lib.framing.framing(F.cut[0], F.cut[1], F.csizes)
            self.assertEqual((rec["same_framing"], rec["change"]), (True, "same size"), (shift, rec))
            self.assertLessEqual(abs(rec["turn"] + 3), 0.15, (shift, rec))  # the frame after's points to the before's
            self.assertLessEqual(abs(rec["offset"][0] + shift / W), BOX, (shift, rec))  # the picture moved left
            self.assertGreaterEqual(rec["in_place"]["rows"], riffsheet_lib.framing.PLACE_ROWS, (shift, rec))
            self.assertTrue(riffsheet_lib.framing.framing_words(rec).startswith("same framing, same size, "), rec)
            # the fitted similarity is read, not taken out of the fitted record; one under which no more blocks line up
            # than where they were does not replace no motion: the frame against itself reads the same under a fitted
            # state 0.4 pixels off as under none
            fit = riffsheet_lib.framing.fitted_framing(F.cut[0], F.cut[1], F.csizes)
            self.assertIn("state", fit)
            riffsheet_lib.framing.in_place(F.cut[0], F.cut[1], F.csizes, fit)
            self.assertIn("state", fit)
            ax, ay = riffsheet_lib.camfit.center(F.csizes[0])
            same = (F.cut[0], F.cut[0], F.csizes)
            none = riffsheet_lib.framing.in_place(*same, {k: v for k, v in fit.items() if k != "state"})
            self.assertEqual(riffsheet_lib.framing.in_place(*same, dict(fit, state=(1.0, 0.0, ax + 0.4, ay))), none)

    def test_a_shift_under_a_pixel_lines_up_under_the_likelier_state(self):
        # a sharp picture moved 1 and 2 texture pixels at a cut (0.4 and 0.76 of a pixel of the 192-pixel picture the
        # cut is fitted on): no motion and the fit's own shift are both hypotheses for it, and the blocks in place are
        # those of the one more of them line up under, no fewer than under either alone. ee61bc7 took no motion wherever
        # the fit moved no corner of the frame a pixel: here 310 and 340 blocks where the fit lines up 349 and 354 (on
        # real frames moved 1-3 pixels, 99 to 177 where the fit lined up 144 to 221)
        work = os.path.join(clips.WORK, "shifted")
        os.makedirs(work, exist_ok=True)
        tex = os.path.join(work, "texture.png")
        life = "life=s=144x256:ratio=0.45:seed=47:mold=0:life_color=#D0D040:death_color=#303010"
        sharp = "trim=end_frame=1,scale=720:1280:flags=bicubic,gblur=sigma=1,format=rgb24"  # cells of 5 texture pixels
        ff("-f", "lavfi", "-i", life, "-vf", sharp, "-frames:v", "1", tex)
        Fr, fit_ = riffsheet_lib.framing, riffsheet_lib.camfit
        for shift in (1, 2):
            for k, dx in enumerate((0, shift)):
                cw, ch, x, y = crop_of(1.0, dx, 0)
                ff("-i", tex, "-vf", f"crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos", "-frames:v", "1",
                   os.path.join(work, f"s{shift}_{k}.png"))  # fmt: skip
            clip = os.path.join(work, f"s{shift}.mp4")
            ff("-framerate", "1", "-i", os.path.join(work, f"s{shift}_%d.png"), "-c:v", "libx264", "-crf", "16",
               "-pix_fmt", "yuv420p", clip)  # fmt: skip
            F = fit_.decode(clip, {"width": W, "height": H}, 2, [0, 1], work)
            rec = Fr.framing(F.cut[0], F.cut[1], F.csizes)
            self.assertEqual((rec["same_framing"], rec["change"]), (True, "same size"), (shift, rec))
            self.assertLessEqual(abs(rec["offset"][0] + shift / BASE / W), BOX / 4, (shift, rec))
            (w0, h0), anchor = F.csizes[0], fit_.center(F.csizes[0])
            PH = fit_.spread_points(F.cut[1][:1], F.csizes[:1], anchor, fit_.CUT_SPREAD_STEP, None, Fr.PLACE_BLOCKS)
            state = Fr.fitted_framing(F.cut[0], F.cut[1], F.csizes)["state"]
            under = [len(Fr.lined_up(F.cut[0][0], w0, h0, PH, s)[0]) for s in ((1.0, 0.0) + anchor, state)]
            self.assertLess(under[0], under[1], (shift, under))  # the shift is there: the fit lines up more
            self.assertEqual(rec["in_place"]["lined_up"], max(under), (shift, under))

    def test_a_crop_s_change_and_turn_from_one_state(self):
        # the frame after the frame before's picture shown 1.33x larger (pushed in) or smaller (pulled out) and turned
        # 3 degrees: the change, the scale and the turn read from one state, the frame after's points to the frame
        # before's, so the turn is -3 as at its own size. 474761b took them from whichever of the two fits won: the
        # turn +3 pulled out and -3 pushed in, and a push in drawn this way read `pulled out 1.33x` with a scale of
        # 1.333 (the frame before fitted as a crop of the frame after past scale 1)
        work = os.path.join(clips.WORK, "cropturn")
        os.makedirs(work, exist_ok=True)
        tex = os.path.join(work, "texture.png")
        texture_png(tex, 43, COLORS[2])
        for change, zooms in (("pushed in", (1.0, 4 / 3)), ("pulled out", (4 / 3, 1.0))):
            for k, (zoom, deg) in enumerate(zip(zooms, (0, 3))):
                cw, ch, x, y = crop_of(zoom, 0, 0)
                ff("-i", tex, "-vf", f"rotate={deg}*PI/180,crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos",
                   "-frames:v", "1", os.path.join(work, f"{change[-2:]}_{k}.png"))  # fmt: skip
            clip = os.path.join(work, f"{change[-2:]}.mp4")
            ff("-framerate", "1", "-i", os.path.join(work, f"{change[-2:]}_%d.png"), "-c:v", "libx264", "-crf", "16",
               "-pix_fmt", "yuv420p", clip)  # fmt: skip
            F = riffsheet_lib.camfit.decode(clip, {"width": W, "height": H}, 2, [0, 1], work)
            rec = riffsheet_lib.framing.framing(F.cut[0], F.cut[1], F.csizes)
            self.assertEqual((rec["same_framing"], rec["change"]), (True, change), rec)
            self.assertLessEqual(abs(rec["scale"] - zooms[1] / zooms[0]), SCALE, rec)
            self.assertLessEqual(abs(rec["turn"] + 3), 0.15, rec)
            self.assertRegex(riffsheet_lib.framing.framing_words(rec), rf"^same framing {change} 1\.3\dx$")

    def test_summary_and_ledger(self):
        d = scan("camera")
        with open(os.path.join(d, "summary.txt"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("in by cut", text)
        self.assertRegex(text, r"same framing pushed in 1\.[45]\dx \(box ")
        self.assertRegex(text, r"same framing pulled out 1\.[45]\dx \(box ")
        self.assertIn("another picture", text)
        with open(os.path.join(d, "ledger.json"), encoding="utf-8") as f:
            items = {it["id"]: it for it in json.load(f)}
        cut1 = items["cut:1"]
        self.assertIn("same framing pushed in", cut1["summary"])
        values = {v["name"]: (v["kind"], v["value"]) for v in cut1["values"]}
        self.assertEqual(values["same framing"], ("count", 1))
        scale = cut_at(self.ix, 45)["framing"]["scale"]
        self.assertEqual(values["scale (the picture after against before; over 1: pushed in)"], ("scale", scale))
        self.assertEqual(values["pushed in"], ("scale", round(max(scale, 1 / scale), 3)))
        self.assertNotIn("pulled out", values)
        self.assertEqual(items["cut:3"]["values"], [{"name": "same framing", "kind": "count", "value": 0}])
        # a camera item for each shot, the cuts kept as cuts
        self.assertEqual(sorted(i for i in items if i.startswith("camera:")), [f"camera:S{k}" for k in range(1, 7)])
        self.assertEqual(sum(1 for i in items if i.startswith("cut:")), 5)


class Moves(unittest.TestCase):
    """Within each shot: locked, smooth or handheld, and the moves."""

    @classmethod
    def setUpClass(cls):
        cls.ix = index(scan("camera"))

    def cam(self, frame):
        return shot_at(self.ix, frame)["camera"]

    def test_locked(self):
        cam = self.cam(100)
        self.assertEqual(cam["steady"], "locked", cam)
        self.assertEqual(cam["moves"], [])
        self.assertEqual(cam["unresolved"], [])

    def test_push_in(self):
        cam = self.cam(160)
        self.assertEqual(cam["steady"], "smooth", cam)
        zooms = [mv for mv in cam["moves"] if mv["kind"] == "zoom"]
        self.assertEqual(len(zooms), 1, cam["moves"])
        mv = zooms[0]
        self.assertLessEqual(abs(mv["scale"] - TRUTH[150]["cw"] / TRUTH[170]["cw"]), SCALE, mv)
        self.assertLessEqual(abs(mv["from"] - 150 / FPS), SECONDS, mv)
        self.assertLessEqual(abs(mv["to"] - 170 / FPS), SECONDS, mv)
        self.assertNotIn("about", mv)  # about the frame's center: measured there, no point said
        self.assertEqual([m for m in cam["moves"] if m["kind"] == "place"], [])  # its shift is the zoom's own

    def test_pan(self):
        cam = self.cam(215)
        self.assertEqual(cam["steady"], "smooth", cam)
        self.assertEqual(len(cam["moves"]), 1, cam["moves"])
        mv = cam["moves"][0]
        self.assertEqual(mv["kind"], "place")
        want = content_shift(205, 225)
        self.assertLessEqual(abs(mv["shift"][0] - want[0]), PLACE, mv)
        self.assertLessEqual(abs(mv["shift"][1]), PLACE, mv)
        self.assertLessEqual(abs(mv["from"] - 205 / FPS), SECONDS, mv)
        self.assertLessEqual(abs(mv["to"] - 225 / FPS), SECONDS, mv)
        self.assertIn("pan right", riffsheet_lib.camera.move_words(mv))

    def test_panning_wide_shot(self):
        cam = self.cam(20)
        (mv,) = cam["moves"]
        want = content_shift(round(mv["from"] * FPS), round(mv["to"] * FPS))
        self.assertLessEqual(abs(mv["shift"][0] - want[0]), PLACE, cam)
        self.assertLessEqual(abs(cam["scale"] - 1), SCALE, cam)

    def test_handheld(self):
        # both shakes, the place's and the size's, measured and printed; the hand's jitter reaches both
        cam = self.cam(260)
        self.assertEqual(cam["steady"], "handheld", cam)
        self.assertGreaterEqual(min(cam["shake"].values()), riffsheet_lib.camera.SHAKE, cam["shake"])
        words = riffsheet_lib.camera.camera_words(cam)
        self.assertIn(f"shake {cam['shake']['place']:.4f} place, {cam['shake']['scale']:.4f} size", words)
        # the drawn crops sit on whole texture pixels: a pan of 5.4 of them a frame wobbles by up to half of one
        for f in (100, 160, 215):
            self.assertLess(max(self.cam(f)["shake"].values()), riffsheet_lib.camera.SHAKE / 2, (f, self.cam(f)))

    def test_summary_line(self):
        d = scan("camera")
        with open(os.path.join(d, "summary.txt"), encoding="utf-8") as f:
            text = f.read()
        shots = [ln for ln in text.splitlines() if ln.startswith((" S", "  S"))]
        self.assertIn("camera (whole picture) locked (shake 0.0000 place, 0.0000 size)", shots[2])
        self.assertRegex(
            shots[3],
            r"camera \(whole picture\) smooth \(shake [0-9.]+ place, [0-9.]+ size\); push in 1\.[23]\dx "
            r"[0-9.]+-[0-9.]+ s \(with the fit 0\.\d\d, held 0\.\d\d\); picture held 0\.\d\d",
        )
        self.assertRegex(shots[4], r"pan right 0\.[12]\d")
        self.assertIn("camera (whole picture) handheld", shots[5])
        # the locked shot's path never moves the frame's corners 2 pixels: no check, no picture shares
        self.assertNotIn("picture held", shots[2])
        cam = self.cam(100)
        self.assertIsNone(cam["picture"])
        self.assertEqual(cam["picture_why"], riffsheet_lib.campath.NO_CHECK)
        self.assertIn("camera = the whole picture fitted from frame to frame (not necessarily the camera", text)
        self.assertIn("picture = over the shot, the shares that hold still where they were", text)


def scale2(f0, f1):
    """How much larger the second clip's picture is shown at frame f1 than at frame f0."""
    return TRUTH2[f0]["cw"] / TRUTH2[f1]["cw"]


class AnySpeed(unittest.TestCase):
    """A move is a steady change one way, whatever its speed: an eased push-in is one move however unevenly its
    frames come, and a slow push-in or pan is a move."""

    ENDS = 0.2  # s: an eased move's first and last frames move it by less than the path's own noise

    @classmethod
    def setUpClass(cls):
        cls.ix = index(scan("camera2"))

    def cam(self, frame):
        return shot_at(self.ix, frame)["camera"]

    def test_eased_push_in_with_dropped_frames(self):
        # the picture moves on 1, 1, 1, then 2 steps a frame: uneven, but always on its path, so no shake; one move
        # from the first frames to the last
        cam = self.cam(45)
        self.assertEqual(cam["steady"], "smooth", cam)
        self.assertLess(max(cam["shake"]["place"], cam["shake"]["scale"]), riffsheet_lib.camera.SHAKE, cam["shake"])
        # the cadence is measured, and taken out of the shake: a step about twice as long every 4 frames
        cad = cam["cadence"]
        self.assertLessEqual(abs(cad["period"] - 4), 0.05, cad)
        self.assertTrue(1.5 <= cad["ratio"] <= 2.5, cad)  # measured 1.74: the fit takes in a little of the long step
        self.assertLessEqual(cad["chance"], riffsheet_lib.camshake.CADENCE_CHANCE, cad)
        self.assertIn(
            f"frame-rate cadence: every {cad['period_s']:.3f} s a step {cad['ratio']:.2f}x the others",
            riffsheet_lib.camera.camera_words(cam),
        )
        self.assertEqual(len(cam["moves"]), 1, cam["moves"])
        mv = cam["moves"][0]
        self.assertEqual(mv["kind"], "zoom")
        self.assertLessEqual(abs(mv["scale"] - scale2(0, 89)), SCALE, mv)
        self.assertLessEqual(mv["from"], self.ENDS, mv)
        self.assertGreaterEqual(mv["to"], 89 / FPS - self.ENDS, mv)

    def test_slow_push_in(self):
        # 0.026 a second (as a log of the scale): under a tenth of the frame a second, at an even pace
        cam = self.cam(135)
        self.assertEqual(cam["steady"], "smooth", cam)
        self.assertEqual(len(cam["moves"]), 1, cam["moves"])
        mv = cam["moves"][0]
        self.assertEqual(mv["kind"], "zoom")
        self.assertLessEqual(abs(mv["scale"] - scale2(90, 179)), SCALE, mv)
        self.assertLessEqual(abs(mv["from"] - 90 / FPS), self.ENDS, mv)
        self.assertLessEqual(abs(mv["to"] - 179 / FPS), self.ENDS, mv)
        self.assertIn("push in 1.08x", riffsheet_lib.camera.move_words(mv))

    def test_slow_pan(self):
        cam = self.cam(225)
        self.assertEqual(cam["steady"], "smooth", cam)
        self.assertEqual(len(cam["moves"]), 1, cam["moves"])
        mv = cam["moves"][0]
        self.assertEqual(mv["kind"], "place")
        want = -(TRUTH2[269]["cx"] - TRUTH2[180]["cx"]) / TRUTH2[180]["cw"]
        self.assertLessEqual(abs(mv["shift"][0] - want), PLACE, mv)
        self.assertLessEqual(abs(mv["shift"][1]), PLACE, mv)
        self.assertLessEqual(abs(mv["from"] - 180 / FPS), self.ENDS, mv)
        self.assertLessEqual(abs(mv["to"] - 269 / FPS), self.ENDS, mv)
        self.assertIn("pan right", riffsheet_lib.camera.move_words(mv))


def box_near(test, got, want, tol, what):
    test.assertIsNotNone(got, what)
    for g, w in zip(got, want):
        test.assertLessEqual(abs(g - w), tol, (what, got, want))


class Evidence(unittest.TestCase):
    """The scan's camera is the whole picture's motion, with evidence: along the path, the shares of the picture's
    detail that hold still, move with the fit and do neither, and where each lies; no label is made from them and no
    move is left out for them. The same framing is the parts of the picture that stay in place lining up, however
    much of the rest changes."""

    @classmethod
    def setUpClass(cls):
        cls.d = scan("camera2")
        cls.ix = index(cls.d)

    def test_something_large_moving_in_front_of_a_still_camera(self):
        cam = shot_at(self.ix, 315)["camera"]
        # the whole-picture fit follows what steps toward the camera: its path drifts past the least move, and the
        # words say so, the shot neither locked nor any move left out ...
        far = [riffsheet_lib.camera.move_size(mv) for mv in cam["moves"]] + list(cam["outside"].values())
        self.assertGreater(max(far), riffsheet_lib.camera.MOVE_MIN, cam)
        self.assertNotEqual(cam["steady"], "locked", cam)
        self.assertTrue(cam["moves"], cam)
        # ... while the evidence shows it: almost nothing moves with the fit, a large part holds still, and what does
        # neither lies where the subject grows
        pic = cam["picture"]
        self.assertLessEqual(pic["with"], 0.05, pic)
        self.assertGreaterEqual(pic["held"], 0.25, pic)
        x, y, w, h = subject_box(359)
        box_near(self, pic["box"]["neither"], (x / W, y / H, (x + w) / W, (y + h) / H), 0.1, "neither")
        for mv in cam["moves"]:
            self.assertLessEqual(mv["picture"]["with"], 0.05, mv)
            self.assertGreaterEqual(mv["picture"]["held"], 0.15, mv)
        names = [name for _, name, *_ in riffsheet_lib.camera.camera_values(cam)]
        for name in ("move 1 with the fit", "move 1 held", "held", "held box x0", "neither box y1"):
            self.assertIn(name, names)
        self.assertIn("scale (over 1: larger)", names)  # the whole picture's own values stay

    def test_a_moving_camera(self):
        # nothing holds still under a camera that moves over a still picture, and most of it moves with the fit
        for f in (45, 135, 225):
            pic = shot_at(self.ix, f)["camera"]["picture"]
            self.assertLessEqual(pic["held"], 0.03, (f, pic))
            self.assertGreaterEqual(pic["with"], 0.3, (f, pic))
        ix = index(scan("camera"))
        for f in (20, 215):  # pans: the shot and its move
            cam = shot_at(ix, f)["camera"]
            for pic in (cam["picture"], cam["moves"][0]["picture"]):
                self.assertLessEqual(pic["held"], 0.03, (f, pic))
                self.assertGreaterEqual(pic["with"], 0.7, (f, pic))

    def test_a_split_screen_with_a_still_pane(self):
        # the top 256 of 640 rows hold still, the rest pans: the whole picture's fit lies between the two, and the
        # evidence shows where each part is
        cam = shot_at(self.ix, 540)["camera"]
        self.assertEqual([mv["kind"] for mv in cam["moves"]], ["place"])
        pic = cam["picture"]
        box_near(self, pic["box"]["held"], (0.0, 0.0, 1.0, 256 / H), 0.05, "held")
        self.assertGreaterEqual(pic["held"], 0.2, pic)
        self.assertGreaterEqual(pic["box"]["with"][1], 256 / H - 0.05, pic)  # the moving pane, below the seam
        self.assertGreaterEqual(pic["with"], 0.3, pic)
        self.assertIsNotNone(cam["steady"], cam)
        line = riffsheet_lib.camera.camera_words(cam)
        self.assertIn(f"held {pic['held']:.2f} (0.00,0.00,1.00,", line)

    def test_same_framing_where_much_changes(self):
        # another subject in the box and the light 16 levels brighter: the whole-picture fit does not agree, the
        # background in place does
        rec = cut_at(self.ix, 360)["framing"]
        self.assertTrue(rec["same_framing"], rec)
        self.assertEqual(rec["change"], "same size")
        self.assertLess(rec["agreement"], riffsheet_lib.framing.FIT_FLOOR, rec)
        self.assertGreaterEqual(rec["in_place"]["lined_up"], riffsheet_lib.framing.LINE_MIN, rec)
        for v in rec["offset"]:
            self.assertLessEqual(abs(v), BOX, rec)
        with open(os.path.join(self.d, "summary.txt"), encoding="utf-8") as f:
            text = f.read()
        self.assertRegex(
            text,
            r"same framing, same size, \d+ blocks in place in \d+ rows of blocks, at [0-9.,; ]+",
        )

    def test_a_caption_over_two_other_pictures(self):
        # the caption's band lines up in place, in a few rows of blocks: not the same framing
        rec = cut_at(self.ix, 480)["framing"]
        self.assertIs(rec["same_framing"], False, rec)
        self.assertGreaterEqual(rec["in_place"]["lined_up"], riffsheet_lib.framing.LINE_MIN, rec)
        self.assertLess(rec["in_place"]["rows"], riffsheet_lib.framing.PLACE_ROWS, rec)

    def test_other_pictures_stay_other(self):
        for f in (90, 180, 270, 450, 510):
            rec = cut_at(self.ix, f)["framing"]
            self.assertIs(rec["same_framing"], False, (f, rec))


class Cited(unittest.TestCase):
    """A statement citing a shot change or a shot's camera as measured is checked against the numbers as the words
    give them."""

    def test_numbers_in_the_words_agree(self):
        d = scan("camera")
        ix = index(d)
        with open(os.path.join(d, "ledger.json"), encoding="utf-8") as f:
            items = {it["id"]: it for it in json.load(f)}
        with open(os.path.join(d, "frames.json"), encoding="utf-8") as f:
            pts = json.load(f)["pts"]
        cam = shot_at(ix, 215)["camera"]
        pan = riffsheet_lib.camera.move_words(cam["moves"][0]).split()[2]  # "pan right 0.21 ..."
        cases = [
            ("cut:1", f"pushed in {cut_at(ix, 45)['framing']['scale']:.2f}x", True),
            ("cut:1", "pushed in 2.20x", False),
            ("cut:2", f"pulled out {1 / cut_at(ix, 90)['framing']['scale']:.2f}x", True),
            ("camera:S5", f"the camera pans right {pan}", True),
            ("camera:S5", "the camera pans right 0.45", False),
        ]
        for iid, words, agree in cases:
            values = riffsheet_lib.coverage.item_values(d, items[iid], None, pts)
            got = [riffsheet_lib.sources.agrees(n, values, 1 / FPS) for n in riffsheet_lib.sources.numbers(words)]
            self.assertTrue(got, (iid, words))  # the number is read: a zoom written 1.56x as the scan prints it
            self.assertEqual(all(got), agree, (iid, words, got))
        # the pan's amount given the wrong way agrees with a value whose name says the way the camera went, which the
        # verifier is given with the statement
        values = riffsheet_lib.coverage.item_values(d, items["camera:S5"], None, pts)
        (n,) = riffsheet_lib.sources.numbers(f"the camera pans left {pan}")
        self.assertTrue(riffsheet_lib.sources.agrees(n, values, 1 / FPS).endswith("pan right"))
        # a pull-out given as a push-in: its amount agrees with the value named for the way it went
        (n,) = riffsheet_lib.sources.numbers(f"pushed in {1 / cut_at(ix, 90)['framing']['scale']:.2f}x")
        cut2 = riffsheet_lib.coverage.item_values(d, items["cut:2"], None, pts)
        self.assertEqual(riffsheet_lib.sources.agrees(n, cut2, 1 / FPS), "pulled out")

    def test_every_number_an_item_prints_is_one_of_its_values(self):
        """Each camera and shot change item's summary, cited as measured as it is printed, agrees number by number:
        both shakes, a cadence's counts, the picture's shares and boxes, each move's shares and times, the
        unresolved stretches; for the scans of the three drawn camera clips and the `camera` runs over them."""
        followups(scan("camera3"))
        for clip in ("camera", "camera2", "camera3"):
            d = scan(clip)
            checked = number_checks(self, d)
            self.assertTrue(any(i.startswith("camera:S") for i in checked), (clip, checked))
        self.assertIn("camera:selfie:S2", checked)
        self.assertIn("camera:caption:S1", checked)
        for k in range(1, 12):  # one run over the whole clip: an item for each shot, and for each shot change
            self.assertIn(f"camera:all:S{k}", checked)

    def test_a_shot_mostly_unresolved(self):
        cam = {
            "measured": True, "steady": None, "unresolved_share": 0.62, "scale": 1.0,
            "outside": {"x": 0.01, "y": 0.0, "size": 0.0}, "shake": {"place": 0.0004, "scale": 0.0003},
            "cadence": None, "moves": [], "picture": None, "unresolved": [{"from": 0.5, "to": 1.6, "why": "..."}],
        }  # fmt: skip
        words = riffsheet_lib.camera.camera_words(cam)
        self.assertIn("steadiness not measured (0.62 of the shot is unresolved)", words)
        it = riffsheet_lib.ledger.item(
            "camera:S1", "camera", (0.0, 2.0), words, riffsheet_lib.camera.camera_values(cam)
        )
        values = riffsheet_lib.coverage.item_values("", it, None, [])
        for n in riffsheet_lib.sources.numbers(words):
            self.assertTrue(riffsheet_lib.sources.agrees(n, values, 1 / FPS), (n, words))


def number_checks(test, d):
    """Cite each camera and shot change item of scan folder d whose summary holds a number as measured with its own
    summary's words, and check that the numbers agree; returns the ids checked."""
    items = {it["id"]: it for it in riffsheet_lib.ledger.load(d)}
    src = riffsheet_lib.sources.Sources(
        d, {}, items, lambda it: riffsheet_lib.coverage.item_values(d, it, None, []), {}, {}, False, 1 / FPS
    )
    checked = []
    for iid, it in items.items():
        if not iid.startswith(("camera:", "cut:")):
            continue
        words = it["summary"].split(": ", 1)[1] if iid.startswith("camera:") else it["summary"]
        if not riffsheet_lib.sources.numbers(words):
            continue  # nothing to compare: no number check
        src.take("{" + words + "|measured:" + iid + "}", it["time"], "here", [])
        test.assertEqual(src.marks[-1]["checks"]["numbers agree"]["state"], "passed", (iid, words))
        checked.append(iid)
    return checked


class Unresolved(unittest.TestCase):
    """Where the whole picture's content changes everywhere, the fit says nothing: the stretch is unresolved."""

    def test_changing_picture_is_unresolved(self):
        # the game of life: every cell changes every frame, no motion of the whole picture explains it (the scan the
        # judgment tests use, with its transcript: one scan of the clip for both)
        d = scan(*clips.main_key())
        cam = index(d)["shots"][2]["camera"]
        self.assertTrue(cam["unresolved"] or not cam.get("measured"), cam)
        for u in cam["unresolved"]:
            self.assertIn("does not follow the picture", u["why"])

    def test_path_math(self):
        # compose: a 2x zoom about the center keeps the center; a shift moves it
        p = riffsheet_lib.campath.compose((1.0, 0.0, 0.0, 0.0), {"s": 2.0, "turn": 0.0, "dx": 0.0, "dy": 0.0}, 0.5)
        self.assertEqual(p, (2.0, 0.0, 0.0, 0.0))
        p = riffsheet_lib.campath.compose(p, {"s": 1.0, "turn": 0.0, "dx": 0.1, "dy": -0.05}, 0.5)
        self.assertAlmostEqual(p[2], 0.1)
        self.assertAlmostEqual(p[3], -0.05)
        # the channels: the frame-to-frame shifts of what is at the frame's center, added up; a zoom and a turn
        # about the center move nothing there however far the first frame's center has gone
        path = [(1.0, 0.0, 0.0, 0.0), (2.0, 0.0, -0.5, 0.0), (2.2, 0.3, -0.5, 0.0)]
        ch = riffsheet_lib.campath.channels([path[0], path[1]], 0.5)
        self.assertAlmostEqual(ch["x"][1], -0.5)
        step = riffsheet_lib.campath.relative(path[1], riffsheet_lib.campath.compose(
            path[1], {"s": 1.1, "turn": 0.3, "dx": 0.0, "dy": 0.0}, 0.5), 0.5)  # fmt: skip
        self.assertAlmostEqual(step[2], 0.0)
        self.assertAlmostEqual(step[3], 0.0)


def eased(t, t0, t1, amount):
    """A change of `amount` from t0 to t1 s, eased (smoothstep): its value at t."""
    return amount * smoothstep(min(1.0, max(0.0, (t - t0) / (t1 - t0))))


def framed_path(seconds, z=None, x=None, y=None, turn=None, about=(0.5, 0.5), fps=24, aspect=9 / 16):
    """A path drawn as the frame sees it, frame by frame (compose): its size (`z`, the scale's log) and turn
    (degrees) about `about` (a point, or a function of time giving one), and the pan of its content (`x`, `y`, shares
    of the frame), each a function of time: each frame's points are scaled and turned about that point, then shifted
    by the pan."""
    path = [(1.0, 0.0, 0.0, 0.0)]
    for row in drawn_rows(seconds, z, x, y, turn, about, fps, aspect):
        path.append(riffsheet_lib.campath.compose(path[-1], row, aspect))
    return path


def drawn_rows(seconds, z=None, x=None, y=None, turn=None, about=(0.5, 0.5), fps=24, aspect=9 / 16):
    """framed_path's steps, each as compose takes it: where the frame's center goes under the scale and turn about
    the point, plus the pan."""
    z, x, y, turn = (f or (lambda t: 0.0) for f in (z, x, y, turn))
    where = about if callable(about) else (lambda t: about)
    rows = []
    for k in range(1, int(round(seconds * fps)) + 1):
        t0, t1 = (k - 1) / fps, k / fps
        s, r = math.exp(z(t1) - z(t0)), math.radians(turn(t1) - turn(t0))
        px, py = where(t1)
        u, v = (0.5 - px) * aspect, 0.5 - py
        cx, cy = px * aspect + s * (math.cos(r) * u - math.sin(r) * v), py + s * (math.sin(r) * u + math.cos(r) * v)
        rows.append({"s": s, "turn": r, "dx": cx / aspect - 0.5 + x(t1) - x(t0), "dy": cy - 0.5 + y(t1) - y(t0)})
    return rows


def drawn_motion(t0, t1, point, fps=24, aspect=9 / 16, **kw):
    """The known answer for a drawn path: where the content at `point` (shares of the frame) at t0 sits at t1, from
    the point, each frame's points scaled and turned about the drawn point and shifted by the pan, as drawn."""
    px, py = point
    for k, row in enumerate(drawn_rows(t1 + 1 / fps, fps=fps, aspect=aspect, **kw), 1):
        if t0 + 0.5 / fps < k / fps < t1 + 0.5 / fps:  # the step into frame k, from frame k - 1 (times to the ms)
            s, r = row["s"], row["turn"]
            u, v = (px - 0.5) * aspect, py - 0.5
            px = 0.5 + (s * (math.cos(r) * u - math.sin(r) * v)) / aspect + row["dx"]
            py = 0.5 + s * (math.sin(r) * u + math.cos(r) * v) + row["dy"]
    return px - point[0], py - point[1]


def framed_moves(seconds, fps=24, **kw):
    path = framed_path(seconds, fps=fps, **kw)
    pts = [i / fps for i in range(len(path))]
    return riffsheet_lib.camera.moves(path, ["step"] * (len(path) - 1), pts, 0, 1 / fps, 9 / 16)


def measured_at_center(test, mvs, drawn, tol, case):
    """A push given no point is measured at the frame's center: no move says `toward`, and each pan or tilt it prints
    is the content's motion at the center over the piece's own times (no point where one exists is vague, not wrong)."""
    for m in mvs:
        test.assertNotIn("toward", m, case)
        for c in m.get("axes", ""):
            want = drawn_motion(*m["times"][c], (0.5, 0.5), **drawn)["xy".index(c)]
            test.assertLessEqual(abs(m["shift"]["xy".index(c)] - want), tol, (case, c, want))


def only_moves(mvs):
    """A shot's camera record holding these moves (for the words and values)."""
    return {"measured": True, "steady": "smooth", "unresolved_share": 0.0, "scale": 1.0,
            "outside": {"x": 0.0, "y": 0.0, "size": 0.0}, "shake": {"place": 0.0001, "scale": 0.0001},
            "cadence": None, "moves": mvs, "picture": None, "unresolved": []}  # fmt: skip


def drawn_path(parts, fps=24):
    """A path drawn part by part, each (frames, change of the scale's log, of X, of Y) over that many frames,
    eased (smoothstep)."""
    path = [(1.0, 0.0, 0.0, 0.0)]
    for n, dz, dx, dy in parts:
        S0, _, X0, Y0 = path[-1]
        for i in range(1, n + 1):
            u = smoothstep(i / n)
            path.append((S0 * math.exp(dz * u), 0.0, X0 + dx * u, Y0 + dy * u))
    return path


def moves_of(parts, fps=24):
    path = drawn_path(parts, fps)
    pts = [i / fps for i in range(len(path))]
    return riffsheet_lib.camera.moves(path, ["step"] * (len(path) - 1), pts, 0, 1 / fps, 9 / 16)


def shake_of(path, known, dt):
    """The shake and cadence of a path's channels, its steps `known` as shake_of takes them."""
    return riffsheet_lib.camshake.shake_of(riffsheet_lib.campath.channels(path, 9 / 16), known, dt)


def stepped(steps, unit=0.004):
    """A push-in path whose frames move on by these steps (the scale's log, unit a step)."""
    path = [(1.0, 0.0, 0.0, 0.0)]
    for st in steps:
        path.append((path[-1][0] * math.exp(unit * st), 0.0, 0.0, 0.0))
    return path


class Flat:
    """Frames for shot_camera with no detail anywhere: the picture's checks find no cell to tell."""

    def __init__(self, n):
        self.msizes = [(16, 16), (8, 8)]
        self.motion = [[bytes(256)] * n, [bytes(64)] * n]


def camera_of(path, fps=24):
    """shot_camera over a drawn path, its rows the steps between the path's frames."""
    C = riffsheet_lib.camera
    rows = []
    for p, q in zip(path, path[1:]):
        s, r, x, y = riffsheet_lib.campath.relative(p, q, 9 / 16)
        rows.append({"s": s, "turn": r, "dx": x, "dy": y, "agreement": 1.0, "blocks": 24})
    pts = [i / fps for i in range(len(path))]
    return C.shot_camera(rows, 0, len(path) - 1, pts, {"width": 360, "height": 640}, Flat(len(path)))[0]


def noisy_moves(path, noise, seed, fps=24):
    """moves() over a drawn path whose states after the first are each off by the fit's noise (sd `noise` on the
    scale's log, the turn and the place alike)."""
    rnd = random.Random(seed)
    path = [path[0]] + [(s * math.exp(rnd.gauss(0, noise)), r + rnd.gauss(0, noise), x + rnd.gauss(0, noise),
                         y + rnd.gauss(0, noise)) for s, r, x, y in path[1:]]  # fmt: skip
    pts = [i / fps for i in range(len(path))]
    return riffsheet_lib.camera.moves(path, ["step"] * (len(path) - 1), pts, 0, 1 / fps, 9 / 16)


class PathMath(unittest.TestCase):
    """The path's own definitions on drawn paths: a move is a steady change one way at any speed, ended by a hold
    or a turn back, across, down and in size each on its own; the shake is the path straying from its course, with a
    frame-rate cadence measured and taken out and no other allowance."""

    def words(self, parts):
        return [riffsheet_lib.camera.move_words(mv) for mv in moves_of(parts)]

    def test_holds_end_moves(self):
        mv = moves_of([(24, 0, -0.1, 0), (72, 0, 0, 0), (24, 0, -0.1, 0)])
        self.assertEqual([(m["kind"], m["axes"]) for m in mv], [("place", "x")] * 2, mv)
        self.assertEqual([round(-m["shift"][0], 2) for m in mv], [0.1, 0.1])
        self.assertGreater(mv[1]["from"], 4.0)
        mv = moves_of([(24, math.log(1.1), 0, 0), (72, 0, 0, 0), (24, math.log(1.1), 0, 0)])
        self.assertEqual([(m["kind"], round(m["scale"], 2)) for m in mv], [("zoom", 1.1)] * 2, mv)
        # a hold shorter than HOLD_S is no hold: one move
        mv = moves_of([(24, 0, -0.1, 0), (6, 0, 0, 0), (24, 0, -0.1, 0)])
        self.assertEqual(len(mv), 1, mv)
        self.assertLessEqual(abs(-mv[0]["shift"][0] - 0.2), 0.01, mv)

    def test_each_axis_on_its_own(self):
        w = self.words([(48, 0, -0.3, 0), (48, 0, 0, -0.3)])
        self.assertEqual(len(w), 2, w)
        self.assertRegex(w[0], r"^pan right 0\.(29|30) [0-9.]+-1\.\d+ s$")
        self.assertRegex(w[1], r"^tilt down 0\.(29|30) 2\.\d+-[0-9.]+ s$")
        mv = moves_of([(48, 0, -0.3, 0), (48, 0, 0, 0), (48, 0, 0, -0.3)])
        self.assertEqual([m["axes"] for m in mv], ["x", "y"], mv)
        self.assertGreater(mv[1]["from"], 4.0)
        self.assertEqual(len(self.words([(48, 0, -0.3, 0), (48, 0, 0.3, 0)])), 2)  # a turn back
        (mv,) = moves_of([(48, 0, -0.3, -0.2)])  # both at once: one move
        self.assertEqual(mv["axes"], "xy")
        self.assertLessEqual(abs(-mv["shift"][0] - 0.3), 0.01, mv)
        self.assertLessEqual(abs(-mv["shift"][1] - 0.2), 0.01, mv)
        self.assertIn("and tilt down", riffsheet_lib.camera.move_words(mv))
        (mv,) = moves_of([(72, 0, -0.09, 0)])  # slow: 0.03 of the frame a second
        self.assertEqual(mv["axes"], "x")
        # a tilt in the first half of a pan: two moves, the pan's words and values without the tilt
        mv = moves_of([(24, 0, -0.15, -0.1), (24, 0, -0.15, 0)])
        self.assertEqual(sorted(m["axes"] for m in mv), ["x", "y"], mv)
        pan = next(m for m in mv if m["axes"] == "x")
        self.assertNotIn("tilt", riffsheet_lib.camera.move_words(pan))
        cam = {"measured": True, "scale": 1.0, "outside": {"x": 0.3, "y": 0, "size": 0},
               "cadence": None,
               "picture": None, "shake": {"place": 0.0, "scale": 0.0}, "moves": [pan], "unresolved": [],
               "unresolved_share": 0.0}  # fmt: skip
        names = [name for _, name, *_ in riffsheet_lib.camera.camera_values(cam)]
        self.assertIn("move 1 pan right", names)
        self.assertFalse([n for n in names if n.startswith("move 1") and ("tilt" in n or " y " in n)], names)

    def test_cadence(self):
        C = riffsheet_lib.camera
        # a frame left out every 4 (30 shown at 24), a frame shown twice every 5 (24 at 30), a frame left out at a
        # broken period (3.87 frames, two rates in no whole ratio: the steps come every 4 frames, now and then 3),
        # and a held layer pulling the small steps toward none (the long step then measures 3.2 times the others)
        broken = {int(k * 3.87) for k in range(40)}
        for steps, period, ratio, count in (
            ([1, 1, 1, 2] * 40, 4, 2.0, 40),
            ([1, 1, 1, 1, 0] * 30, 5, 0.0, 30),
            ([2 if i in broken else 1 for i in range(150)], 3.87, 2.0, 39),
            ([0.5, 0.5, 0.5, 1.6] * 30, 4, 3.2, 30),
        ):
            path = stepped(steps)
            shake, cad = shake_of(path, ["step"] * len(steps), 1 / 24)
            self.assertLessEqual(abs(cad["period"] - period), 0.05, (steps[:8], cad))
            self.assertLessEqual(abs(cad["ratio"] - ratio), 0.01, cad)
            self.assertLessEqual(abs(cad["steps"] - count), 1, cad)
            self.assertLessEqual(cad["chance"], riffsheet_lib.camshake.CADENCE_CHANCE, cad)
            self.assertAlmostEqual(cad["period_s"], round(cad["period"] / 24, 3))
            self.assertLessEqual(max(shake.values()), 1e-6, shake)
        rnd = random.Random(5)
        steps = [rnd.uniform(0.5, 1.5) for _ in range(120)]
        self.assertIsNone(shake_of(stepped(steps), ["step"] * 120, 1 / 24)[1])
        # steps too small to measure: no cadence, and the unevenness is shake (no allowance)
        shake, cad = shake_of(stepped([1, 1, 1, 2] * 40, 0.0002), ["step"] * 160, 1 / 24)
        self.assertIsNone(cad)
        self.assertGreater(shake["scale"], 0)
        # without a measured cadence a frame shown early or late is shake: 1, 1, 1, 2 steps at random
        uneven = [1, 1, 1, 2, 1, 1, 2, 1, 1, 1, 1, 1, 2, 1, 2, 1, 1, 1, 1, 1] * 3
        shake, cad = shake_of(stepped(uneven, 0.01), ["step"] * len(uneven), 1 / 24)
        self.assertIsNone(cad)
        self.assertGreater(shake["scale"], 0.001)
        # a frame shown twice every 5 frames is said so: its step does not move the picture at all
        cad = {"period": 5.0, "period_s": 0.208, "ratio": 0.0, "steps": 30, "measured": 150}
        cam = dict(only_moves([]), cadence=cad)
        self.assertIn("frame-rate cadence: every 0.208 s a frame shown twice, 30 of 150 steps", C.camera_words(cam))

    def test_no_cadence_from_a_jittering_picture(self):
        # a pan whose picture jitters about its course, independently each frame, makes each step pull against the
        # next (the steps are negatively correlated): no cadence at more than the stated chance. On these 160 drawn
        # pans 29ea55f, taking the steps as independent, found one on 10, each at a printed chance under 0.001
        found = []
        for speed, jit in ((0.003, 0.0005), (0.003, 0.001), (0.003, 0.002), (0.006, 0.002)):
            for seed in range(40):
                rnd = random.Random(seed)
                x = [-speed * k + rnd.gauss(0, jit) for k in range(301)]
                y = [rnd.gauss(0, jit) for _ in range(301)]
                z = [rnd.gauss(0, jit / 3) for _ in range(301)]
                cad = riffsheet_lib.camshake.shake_of({"x": x, "y": y, "z": z}, ["step"] * 300, 1 / 30)[1]
                if cad:
                    found.append((speed, jit, seed, cad))
        self.assertEqual(found, [])

    def test_no_cadence_from_smooth_jitter(self):
        # a pan whose picture jitters smoothly (each frame's jitter the mean of the last 4, 5 or 8 frames', as a hand
        # moves): steps a few frames apart move together, which a cadence's test that allows for only the next two
        # steps takes for a cadence. On these 1,200 drawn pans of 300 steps the chance printed is 0.001 or under on
        # none and 0.01 or under on 9 (7df6d2c: 3 and 18)
        found = []
        for lp in (4, 5, 8):
            for seed in range(400):
                rnd = random.Random(seed)
                buf, x, y, z = [], [], [], []
                for k in range(301):
                    buf = (buf + [rnd.gauss(0, 0.002)])[-lp:]
                    x.append(-0.003 * k + sum(buf) / len(buf) * math.sqrt(lp))
                    y.append(rnd.gauss(0, 0.002))
                    z.append(rnd.gauss(0, 0.002 / 3))
                with unittest.mock.patch.object(riffsheet_lib.camshake, "CADENCE_CHANCE", 1.0):
                    cad = riffsheet_lib.camshake.shake_of({"x": x, "y": y, "z": z}, ["step"] * 300, 1 / 30)[1]
                if cad and cad["chance"] <= 0.01:
                    found.append((lp, seed, cad["chance"]))
        self.assertLessEqual(len([f for f in found if f[2] <= 0.001]), 1, found)
        self.assertLessEqual(len(found), 12, found)

    def test_the_cadence_chance_on_short_shots_and_slow_sway(self):
        # the chance is not a bound everywhere: on 16,000 drawn pans for each condition (two sets of seeds; TOOL.md
        # gives every one), 150 steps of independent jitter gave 0.01 or under on 1.1%, jitter smoothed over 12 frames
        # at 150 steps on 1.6%, over 16 frames at 300 steps on 1.0%. These 1,800 pans (600 of each) expect 22.6 at 0.01
        # or under and got 22; a tree whose rate doubles (45 expected) passes 32 with a chance of about 3%, and one
        # whose chance is printed at half (the count at 0.02: 33 here) does not pass at all
        found = []
        for lp, n in ((1, 150), (12, 150), (16, 300)):
            for seed in range(600):
                rnd = random.Random(seed)
                buf, x, y, z = [], [], [], []
                for k in range(n + 1):
                    buf = (buf + [rnd.gauss(0, 0.002)])[-lp:]
                    x.append(-0.003 * k + sum(buf) / len(buf) * math.sqrt(len(buf)))
                    y.append(rnd.gauss(0, 0.002))
                    z.append(rnd.gauss(0, 0.002 / 3))
                with unittest.mock.patch.object(riffsheet_lib.camshake, "CADENCE_CHANCE", 1.0):
                    cad = riffsheet_lib.camshake.shake_of({"x": x, "y": y, "z": z}, ["step"] * n, 1 / 30)[1]
                if cad and cad["chance"] <= 0.01:
                    found.append((lp, n, seed, cad["chance"]))
        self.assertLessEqual(len(found), 32, found)
        self.assertLessEqual(sum(c <= 0.001 for *_, c in found), 6, found)

    def test_a_cadence_late_in_a_long_take(self):
        # a 3,600-step pan with a frame left out every 4 frames all through it, its first 500 steps hidden in strong
        # jitter: the periods are looked for over all the steps, so the cadence is found (7df6d2c looked over the
        # first 360 measured steps only and found none on these seeds)
        for seed in (0, 1):
            rnd = random.Random(seed)
            x, path = 0.0, []
            for k in range(3601):
                path.append((1.0, 0.0, x + rnd.gauss(0, 0.004 if k < 500 else 0.0002), 0.0))
                x -= 0.002 * (1.8 if k % 4 == 0 else 1.0)
            cad = shake_of(path, ["step"] * 3600, 1 / 30)[1]
            self.assertIsNotNone(cad, seed)
            self.assertLessEqual(abs(cad["period"] - 4), 0.01, cad)
            self.assertLessEqual(cad["chance"], riffsheet_lib.camshake.CADENCE_CHANCE, cad)

    def test_a_cadence_s_period_is_the_one_its_steps_repeat_over(self):
        # steps every 4 frames 0.88, 1.14, 0.90, 1.57 the typical step (as on a real walking shot): a period of 4,
        # whichever steps stand apart most as the fit measures them (29ea55f read a period of 2 on the whole picture,
        # 4 with a box left out); steps alternating 1 and 1.6: a period of 2
        for seed in range(4):
            rnd = random.Random(seed)
            steps = [v * (1 + rnd.gauss(0, 0.12)) for v in (0.88, 1.14, 0.9, 1.57) * 30]
            path = stepped(steps)
            cad = shake_of(path, ["step"] * len(steps), 1 / 24)[1]
            self.assertLessEqual(abs(cad["period"] - 4), 0.05, (seed, cad))
            self.assertGreater(cad["ratio"], 1.25, cad)  # the 1.57 against the median of the others
            steps = [v * (1 + rnd.gauss(0, 0.12)) for v in (1.0, 1.6) * 60]
            cad = shake_of(stepped(steps), ["step"] * len(steps), 1 / 24)[1]
            self.assertLessEqual(abs(cad["period"] - 2), 0.05, (seed, cad))

    def test_a_single_step_measured_across_is_a_measured_step(self):
        # a picture jumping back and forth every frame (4.6 pixels of the 96-pixel picture): every other step does
        # not follow from no motion and is measured across, from the frame before to the frame after, which measures
        # that step; the shake counts it (29ea55f held such steps out of the shake: steadiness not measured)
        C = riffsheet_lib.camera
        rows = []
        for i in range(47):
            dx = 0.05 * (1 if i % 2 else -1)
            r = {"s": 1.0, "turn": 0.0, "dx": dx, "dy": 0.0, "agreement": 0.95, "blocks": 24}
            if i % 2:  # the frame-to-frame fit lost it; measured across that one step
                r = dict(r, bridged=[i, i + 1], steps=[dict(r, agreement=0.2)])
            rows.append(r)
        pts = [i / 24 for i in range(48)]
        cam = C.shot_camera(rows, 0, 47, pts, {"width": 360, "height": 640}, Flat(48))[0]
        self.assertEqual(cam["steady"], "handheld", cam)
        self.assertGreater(cam["shake"]["place"], 10 * C.SHAKE, cam)
        self.assertEqual(cam["unresolved"], [], cam)

    def test_a_pan_during_part_of_a_push_in(self):
        # a 1.5x push-in about a point over 4 s with a pan right of 0.2 at 1-2 s: two moves, the pan with its time. The
        # pan makes all its change while the push goes on, the push a quarter of its own while the pan does: not one
        # move. The push grows about its point, wherever it lies (7df6d2c, for a point off the center, cut the zoom's
        # own drift into pans the other way and printed the center: `toward 0.49,0.50; pan left 0.03; pan right 0.17;
        # pan left 0.06`), and the pan is how far the content at that point moves from the pan's first frame to its
        # last, as drawn (0.21: the push going on while it pans enlarges what it moved first)
        for px in (0.5, 0.2, 0.7, 0.9):
            drawn = {"z": lambda t: math.log(1.5) * t / 4, "x": lambda t: -eased(t, 1.0, 2.0, 0.2), "about": (px, 0.5)}
            mvs = framed_moves(4.0, **drawn)
            self.assertEqual(sorted(m["kind"] for m in mvs), ["place", "zoom"], (px, mvs))
            pan = next(m for m in mvs if m["kind"] == "place")
            self.assertEqual(pan["axes"], "x")
            want = drawn_motion(pan["from"], pan["to"], (px, 0.5), **drawn)
            self.assertLessEqual(abs(pan["shift"][0] - want[0]), PLACE / 2, (px, pan, want))
            self.assertLessEqual(abs(pan["from"] - 1.0), SECONDS, pan)
            self.assertLessEqual(abs(pan["to"] - 2.0), SECONDS, pan)
            self.assertRegex(
                riffsheet_lib.camera.move_words(pan), r"^pan right 0\.2[01] (0\.9|1\.)\d+-(1\.9|2\.0)\d+ s$"
            )
            zoom = next(m for m in mvs if m["kind"] == "zoom")
            self.assertLessEqual(abs(zoom["scale"] - 1.5), SCALE, zoom)
            # a point at the center is no point told apart from it: the zoom is measured there, with no `toward`
            toward = rf"toward {px:.2f},0\.50 " if px != 0.5 else ""
            self.assertRegex(riffsheet_lib.camera.move_words(zoom), rf"^push in 1\.50x {toward}")

    def test_an_off_center_push_with_a_turn_about_its_point(self):
        # a push-in toward a point off the center while the picture also turns about that point (as the teapot's fit
        # does): the point holds, and no pan or tilt is printed (7df6d2c ignored the turn: `toward 0.41,0.26` at 12
        # degrees, and `pan right 0.07` beside a 3.8x push turning 9 degrees about (0.5, 0.25))
        for z, about, deg, sec in (
            (2.0, (0.3, 0.3), 12, 2.5),
            (3.2, (0.42, 0.39), 12, 1.2),
            (3.8, (0.5, 0.25), 9, 5.0),
        ):
            mvs = framed_moves(
                sec,
                z=lambda t, z=z, sec=sec: eased(t, 0, sec - 0.3, math.log(z)),
                turn=lambda t, deg=deg, sec=sec: eased(t, 0, sec - 0.3, deg),
                about=about,
            )
            self.assertEqual([m["kind"] for m in mvs], ["zoom"], mvs)
            self.assertNotIn("axes", mvs[0])
            self.assertRegex(riffsheet_lib.camera.move_words(mvs[0]), rf"toward {about[0]:.2f},{about[1]:.2f} ")

    def test_a_turn_reads_alike_with_or_without_a_weak_zoom(self):
        # a 12 degree turn about a point 0.3 of the frame above the center moves the center's content 0.11 of the
        # width: a pan right, alone and with a 1.03x zoom about the same point (1a80c97 let the turn choose the zoom's
        # point and printed `push in 1.03x toward 0.50,0.20` and no pan): a zoom's point comes from its scale alone,
        # and this zoom's scale does not tell its point from the center
        pans = []
        for push in (1.0, 1.03):
            drawn = {"turn": lambda t: eased(t, 0, 2, 12), "z": lambda t, push=push: eased(t, 0, 2, math.log(push)),
                     "about": (0.5, 0.2)}  # fmt: skip
            mvs = framed_moves(2.0, **drawn)
            self.assertFalse([m for m in mvs if m.get("toward")], mvs)
            (pan,) = [m for m in mvs if "x" in m.get("axes", "")]
            want = drawn_motion(*pan["times"]["x"], (0.5, 0.5), **drawn)
            self.assertLessEqual(abs(pan["shift"][0] - want[0]), PLACE, (pan, want))
            self.assertLess(want[0], -0.1, want)
            pans.append(pan["shift"][0])
        self.assertLessEqual(abs(pans[0] - pans[1]), PLACE, pans)

    def test_a_weak_roll_does_not_shorten_a_tracking_pan(self):
        # a tracking pan right of 0.28 over 4 s, and near its end a pull-out of 1.04x while the picture rolls 7 degrees
        # (as on a real walking shot, where the fit's roll is parallax): the pan is one move as drawn, and the pull-out
        # has no point (1a80c97 weighed the roll in the zoom's point, which took the pan's tail: `pan right 0.16` and
        # `pull out 1.04x toward 0.09,0.80` on the real shot)
        drawn = {
            "x": lambda t: -0.28 * min(1.0, max(0.0, (t - 0.3) / 4.3)),
            "z": lambda t: -eased(t, 3.6, 4.4, math.log(1.04)),
            "turn": lambda t: -eased(t, 3.6, 4.4, 7),
        }
        mvs = framed_moves(4.9, **drawn)
        self.assertFalse([m for m in mvs if m.get("toward")], mvs)
        (pan,) = [m for m in mvs if "x" in m.get("axes", "")]
        want = drawn_motion(*pan["times"]["x"], (0.5, 0.5), **drawn)
        self.assertLessEqual(abs(pan["shift"][0] - want[0]), PLACE, (pan, want))
        self.assertLess(want[0], -0.25, want)

    def test_a_pan_over_half_a_push_or_more_is_one_pan(self):
        # a 1.5x push over 4 s toward a point, a pan right of 0.2 over the middle half or three quarters of it, both
        # steady: the steps' fixed points split into the push's own and the pan's, and the median of them breaks down
        # (1a80c97: `toward 0.99,0.50` with pans both ways around the drawn one at half; at three quarters toward 0.30,
        # `toward 0.96,0.50` and two pans left, the drawn pan gone). The push's own drift where the median puts it,
        # before and after the pan, explains the frames as closely as the push about the drawn point with its pan does,
        # so the two readings tell the points apart nowhere and the push has no point (the owner's rule, 2026-12-02;
        # ee61bc7 took the drawn point): it is measured at the center, the pan one pan there
        for px, way in ((0.5, 1), (0.3, 1), (0.7, 1), (0.3, -1)):
            for share in (0.5, 0.75):
                t0, t1 = 2 - 2 * share, 2 + 2 * share
                pan = lambda t, a=t0, b=t1, w=way: -0.2 * w * min(1.0, max(0.0, (t - a) / (b - a)))  # noqa: E731
                drawn = {"z": lambda t: math.log(1.5) * t / 4, "about": (px, 0.5), "x": pan}
                mvs = framed_moves(4.0, **drawn)
                pans = [m for m in mvs if "x" in m.get("axes", "")]
                self.assertEqual(len(pans), 1, (px, way, share, mvs))
                (zoom,) = [m for m in mvs if m["kind"] == "zoom"]
                self.assertRegex(riffsheet_lib.camera.move_words(zoom), r"^push in 1\.50x \d", (px, way, share))
                measured_at_center(self, mvs, drawn, PLACE, (px, way, share, mvs))

    def test_a_push_s_point_through_the_fit_s_noise(self):
        # a 1.5x push over 4 s toward a point off the center, a pan of 0.2 over a quarter or half of it toward the
        # point's side or away from it, every path state off by the fit's noise (0.0002 to 0.0005 of the frame, its
        # scale's log and its turn alike, as the review's grids drew it), three draws of it: one step's fixed point
        # moves by a tenth of the frame at that noise, and 02a37d8, taking the median of them, read the point up to 0.11
        # off with the pan on the point's side, or no point and one pan over the whole push (0.75 and a pan right over
        # half: wrong on 6 of 6 seeds). The push's own stretches, each end to end, keep its point within 0.02, the pan
        # within 0.025 of the content's motion there over the drawn times, and its start within 0.35 s of the drawn one.
        # With a pan over a quarter of it the point is always said; over half, where the reading at the median and the
        # one at the push's own point both explain the frames, no point is (21 of the 36 draws) and the push is measured
        # at the center
        for px, way, share, noise, seed in itertools.product((0.25, 0.65, 0.75), (1, -1), (0.25, 0.5), (0.0002, 0.0005),
                                                               (0, 1, 2)):  # fmt: skip
            t0, t1 = 2 - 2 * share, 2 + 2 * share
            drawn = {"z": lambda t: math.log(1.5) * t / 4, "about": (px, 0.5),
                     "x": lambda t, t0=t0, t1=t1, way=way: -0.2 * way * eased(t, t0, t1, 1.0)}  # fmt: skip
            mvs = noisy_moves(framed_path(4.0, **drawn), noise, seed)
            case = (px, way, share, noise, seed, mvs)
            (zoom,) = [m for m in mvs if m["kind"] == "zoom"]
            if "about" not in zoom and share > 0.25:
                measured_at_center(self, mvs, drawn, 0.025, case)
                continue
            self.assertLessEqual(abs(zoom["about"][0] - px), 0.02, case)
            self.assertLessEqual(abs(zoom["about"][1] - 0.5), 0.02, case)
            pans = [m for m in mvs if m.get("axes")]
            self.assertEqual([m["axes"] for m in pans], ["x"], case)
            want = drawn_motion(t0, t1, (px, 0.5), **drawn)
            self.assertLessEqual(abs(pans[0]["shift"][0] - want[0]), 0.025, (case, want))
            self.assertLessEqual(abs(pans[0]["times"]["x"][0] - t0), 0.35, case)

    def test_two_pans_in_one_push(self):
        # a 1.5x push over 4 s, linear or eased, toward a point, and two pans of 0.12 at different times: one way then
        # the other, both the same way, or a pan and then a tilt, with no noise and with the fit's noise (0.0005).
        # 474761b took the first pan's own point as the push's (2.05, 0.50 for a push toward 0.75, outside the frame:
        # its reading holds one pan fewer), lost the point there and printed `pan right 0.23 0.333-2.583 s` over the
        # first pan and the pause; and with the noise its median, pulled by a pan on each axis, read a center push
        # `toward 0.59,0.59` with a drift `pan left 0.03`. Each pan is the content's motion at the point over its own
        # time, within 0.025, its start and end within 0.35 s of the drawn ones; the point within 0.03 (none said for
        # the center)
        points, kinds = ((0.75, 0.5), (0.35, 0.3), (0.5, 0.5)), ("x+x-", "x+x+", "x+y+", "x-y-")
        for lin, (px, py), kind, noise in itertools.product((True, False), points, kinds, (0.0, 0.0005)):
            s1, s2, ax2 = 1 if kind[1] == "+" else -1, 1 if kind[3] == "+" else -1, kind[2]
            first = lambda t, s1=s1: -s1 * eased(t, 0.4, 1.4, 0.12)  # noqa: E731
            second = lambda t, s2=s2: -s2 * eased(t, 2.6, 3.6, 0.12)  # noqa: E731
            z = (lambda t: math.log(1.5) * t / 4) if lin else (lambda t: eased(t, 0, 4, math.log(1.5)))
            drawn = {"z": z, "about": (px, py), "x": first, "y": second}
            if ax2 == "x":
                drawn = {"z": z, "about": (px, py), "x": lambda t, f=first, g=second: f(t) + g(t)}
            mvs = noisy_moves(framed_path(4.0, **drawn), noise, 7)
            case = (lin, px, py, kind, noise, mvs)
            (zoom,) = [m for m in mvs if m["kind"] == "zoom"]
            if (px, py) == (0.5, 0.5):
                self.assertNotIn("toward", zoom, case)
            elif "about" not in zoom:  # two readings explain the frames: no point, measured at the center
                measured_at_center(self, mvs, drawn, 0.025, case)
                continue
            else:
                self.assertLessEqual(max(abs(zoom["about"][0] - px), abs(zoom["about"][1] - py)), 0.03, case)
            pieces = sorted((t0, c, m["shift"]["xy".index(c)], t1) for m in mvs for c, (t0, t1) in m["times"].items()
                            if c != "z" and abs(m["shift"]["xy".index(c)]) >= 0.03)  # fmt: skip
            self.assertEqual([p[1] for p in pieces], ["x", ax2], case)
            for (t0, c, v, t1), (d0, d1) in zip(pieces, ((0.4, 1.4), (2.6, 3.6))):
                want = drawn_motion(d0, d1, (px, py), **drawn)["xy".index(c)]
                self.assertLessEqual(abs(v - want), 0.025, (case, c, want))
                self.assertLessEqual(max(abs(t0 - d0), abs(t1 - d1)), 0.35, case)

    def test_an_eased_push_with_a_pan_over_half_of_it(self):
        # an eased 1.5x push over 4 s toward a point, an eased pan or tilt of 0.2 over its middle half, the fit's noise
        # 0.0002 (the common real shape: both ease in and out together). The push's drift before and after the pan
        # explains the frames at the median as closely as the drawn point and pan do, so the push has no point in all
        # twelve (before the owner's rule of 2026-12-02 the point was read within 0.035): it is measured at the center,
        # each pan or tilt there within 0.03 of the content's motion at the center
        for (px, py), ax, way in itertools.product(((0.3, 0.35), (0.7, 0.65), (0.2, 0.5)), "xy", (1, -1)):
            shift = lambda t, way=way: -0.2 * way * eased(t, 1, 3, 1.0)  # noqa: E731
            drawn = {"z": lambda t: eased(t, 0, 4, math.log(1.5)), "about": (px, py), ax: shift}
            mvs = noisy_moves(framed_path(4.0, **drawn), 0.0002, 11)
            case = (px, py, ax, way, mvs)
            (zoom,) = [m for m in mvs if m["kind"] == "zoom"]
            self.assertNotIn("about", zoom, case)
            self.assertTrue([m for m in mvs if ax in m.get("axes", "")], case)
            measured_at_center(self, mvs, drawn, 0.03, case)

    def test_two_readings_that_explain_the_frames_give_no_point(self):
        # Where the zoom read at the median of its steps' fixed points and the zoom read at the point a pan's stretch
        # gives (fewer pieces of the axis) both leave under the least move, 0.02, of the zoom's path outside their
        # moves, the frames do not tell the two points apart: the tool picks neither, the push has no point and is
        # measured at the center (the owner's rule, 2026-12-02). A linear 1.5x push toward (0.3, 0.5) with a steady
        # pan right of 0.2 over its middle half reads so: `push in 1.50x` and the pan at the center, 0.17 where the
        # content at the point moves 0.22. With the pan over its middle quarter the median is the push's point, no
        # second reading is tried, and the point is said
        for share, told in ((0.25, True), (0.5, False)):
            t0, t1 = 2 - 2 * share, 2 + 2 * share
            pan = lambda t, a=t0, b=t1: -0.2 * min(1.0, max(0.0, (t - a) / (b - a)))  # noqa: E731
            drawn = {"z": lambda t: math.log(1.5) * t / 4, "about": (0.3, 0.5), "x": pan}
            mvs = framed_moves(4.0, **drawn)
            (zoom,) = [m for m in mvs if m["kind"] == "zoom"]
            (p,) = [m for m in mvs if "x" in m.get("axes", "")]
            if told:
                self.assertLessEqual(abs(zoom["about"][0] - 0.3), 0.02, mvs)
                want = drawn_motion(*p["times"]["x"], (0.3, 0.5), **drawn)[0]
                self.assertLessEqual(abs(p["shift"][0] - want), PLACE, (mvs, want))
            else:
                self.assertNotIn("about", zoom, mvs)
                measured_at_center(self, mvs, drawn, PLACE, mvs)
        # Two opposite pans of 0.08 in an eased 2x push about the center: before the rule the second pan's own point
        # was taken, reading the first pan, the pause and the time up to the second as one (`push in 1.99x toward
        # 0.89,0.50 0.125-3.875 s and pan left 0.41 0.208-3.083 s`); now no point, and both pans as drawn
        for s1 in (1, -1):
            f = lambda t, s1=s1: -s1 * eased(t, 0.2, 1.0, 0.08) + s1 * eased(t, 2.0, 4.0, 0.08)  # noqa: E731
            drawn = {"z": lambda t: eased(t, 0, 4, math.log(2.0)), "x": f}
            mvs = framed_moves(4.0, **drawn)
            measured_at_center(self, mvs, drawn, PLACE, (s1, mvs))
            pans = sorted(m["times"]["x"] + [m["shift"][0]] for m in mvs if "x" in m.get("axes", ""))
            self.assertEqual(len(pans), 2, (s1, mvs))
            for (a, b, v), (d0, d1) in zip(pans, ((0.2, 1.0), (2.0, 4.0))):
                self.assertLessEqual(max(abs(a - d0), abs(b - d1)), 0.35, (s1, mvs))
                self.assertLessEqual(abs(v - drawn_motion(d0, d1, (0.5, 0.5), **drawn)[0]), 0.025, (s1, mvs))

    def test_a_pan_across_two_zooms_is_measured_at_the_center(self):
        # a push of 1.5x toward (0.25, 0.5), then one toward (0.75, 0.5), and a pan right of 0.2 from the first into the
        # second: each push keeps its point, and the pan, going on during zooms about two points, is the content's
        # motion at the frame's center (1a80c97 measured it at the point of the zoom it overlapped most: 0.25 where the
        # center's content moves 0.22)
        drawn = {
            "z": lambda t: eased(t, 0, 1.5, math.log(1.5)) + eased(t, 2, 3.5, math.log(1.5)),
            "x": lambda t: -eased(t, 1.0, 2.5, 0.2),
            "about": lambda t: (0.25, 0.5) if t <= 1.75 else (0.75, 0.5),
        }
        mvs = framed_moves(3.5, **drawn)
        zooms = [m for m in mvs if m["kind"] == "zoom"]
        self.assertEqual([[round(v, 2) for v in m["about"]] for m in zooms], [[0.25, 0.5], [0.75, 0.5]], zooms)
        (pan,) = [m for m in mvs if "x" in m.get("axes", "")]
        want = drawn_motion(*pan["times"]["x"], (0.5, 0.5), **drawn)
        self.assertLessEqual(abs(pan["shift"][0] - want[0]), PLACE, (pan, want))

    def test_a_pan_during_a_large_zoom_is_the_content_s_motion(self):
        # after a 3x push-in, a 1.5x push with a tilt up of 0.2 drawn inside it: the tilt's amount is where the content
        # at the push's point in the tilt's first frame sits in its last (0.23: the push enlarges it as it goes),
        # which an agent comparing those two frames finds; the frame-to-frame shifts added up would give 0.20
        drawn = {"z": lambda t: eased(t, 0, 1.5, math.log(3)) + eased(t, 2, 3.5, math.log(1.5)),
                 "y": lambda t: eased(t, 2.2, 3.2, 0.2)}  # fmt: skip
        mvs = framed_moves(4.0, **drawn)
        tilt = next(m for m in mvs if "y" in m.get("axes", ""))
        t0, t1 = tilt["times"]["y"]
        want = drawn_motion(t0, t1, (0.5, 0.5), **drawn)
        self.assertLessEqual(abs(tilt["shift"][1] - want[1]), PLACE / 2, (tilt, want))
        self.assertGreater(want[1], 0.21, want)
        self.assertIn(f"tilt up {tilt['shift'][1]:.2f} ", riffsheet_lib.camera.move_words(tilt))

    def test_an_arc_is_a_pan_not_a_turn_about_a_far_point(self):
        # an arc: the background slides 1.5 of the frame while the picture turns 6 degrees (and with a push of 1.1x):
        # a turn about a point many widths away would explain it, but the frames show no such point; it reads as the
        # pan, measured at the frame's center
        for push in (1.0, 1.1):
            drawn = {"x": lambda t: -eased(t, 0.2, 4.2, 1.5), "turn": lambda t: eased(t, 0.2, 4.2, 6),
                     "z": lambda t, push=push: eased(t, 0.2, 4.2, math.log(push))}  # fmt: skip
            mvs = framed_moves(4.5, **drawn)
            pan = next(m for m in mvs if "x" in m.get("axes", ""))
            t0, t1 = pan["times"]["x"]
            want = drawn_motion(t0, t1, (0.5, 0.5), **drawn)
            self.assertLessEqual(abs(pan["shift"][0] - want[0]), PLACE, (pan, want))
            self.assertLess(want[0], -1.45, want)
            self.assertFalse([m for m in mvs if m.get("toward")], mvs)

    def test_an_off_center_push_in_is_one_push_toward_its_point(self):
        # a push-in toward a point right of the middle moves the frame's center along: that shift goes on all
        # through the push-in, one move, the point it grows about in its words, the shift in its values (the teapot)
        for px, py in ((0.9, 0.5), (0.3, 0.2)):
            (mv,) = framed_moves(4.0, z=lambda t: math.log(1.5) * eased(t, 0, 4, 1), about=(px, py))
            self.assertEqual(mv["kind"], "zoom", mv)
            self.assertTrue(mv["toward"], mv)
            self.assertRegex(riffsheet_lib.camera.move_words(mv), rf"^push in 1\.50x toward {px:.2f},{py:.2f} ")
            values = dict((name, v) for _, name, v, *_ in riffsheet_lib.camera.camera_values(only_moves([mv])))
            self.assertAlmostEqual(values["move 1 toward x"], px, delta=0.01)

    def test_amounts_measured_on_the_frame_not_on_the_first_picture(self):
        # a 3x push-in toward a point near the right edge leaves the shot's first frame's center far off the frame
        # (29ea55f cut the place on where that point went, and measured each move's shift as its motion: a lever)
        push = lambda t: math.log(3) * eased(t, 0, 1.5, 1)  # noqa: E731
        # then the picture turns 10 degrees about the center and pulls out 1.1x about it: nothing at the frame's
        # center moves, so no pan or tilt (29ea55f: a pan or tilt of tenths of the frame from the lever)
        mvs = framed_moves(
            5.0,
            z=lambda t: push(t) - math.log(1.1) * eased(t, 3.5, 4.5, 1),
            turn=lambda t: eased(t, 2.0, 3.0, 10.0),
            about=lambda t: (0.85, 0.5) if t < 1.6 else (0.5, 0.5),
        )
        self.assertEqual([m["kind"] for m in mvs], ["zoom", "zoom"], mvs)
        self.assertTrue(mvs[0]["toward"], mvs)  # the first push's own shift is said by its point
        self.assertRegex(riffsheet_lib.camera.move_words(mvs[0]), r"^push in 3\.00x toward 0\.8\d,0\.50 ")
        self.assertNotIn("axes", mvs[1])
        self.assertNotIn("about", mvs[1])  # about the center: measured there, with no point said
        self.assertRegex(riffsheet_lib.camera.move_words(mvs[1]), r"^pull out 1\.(09|10)x \d")
        # then, zoomed in, a pan of 0.1 of the frame while the picture turns 5 degrees: the pan as the frame's
        # content moves, 0.10
        mvs = framed_moves(
            5.0,
            z=push,
            x=lambda t: -eased(t, 2.5, 3.5, 0.1),
            turn=lambda t: eased(t, 2.5, 3.5, 5.0),
            about=lambda t: (0.85, 0.5) if t < 1.6 else (0.5, 0.5),
        )
        pan = next(m for m in mvs if m["kind"] == "place")
        self.assertLessEqual(abs(pan["shift"][0] + 0.1), PLACE, pan)
        self.assertIn("pan right 0.10 ", riffsheet_lib.camera.move_words(pan))

    def test_each_change_counted_once(self):
        # a push-in 1.5x at 0-1.2 s joined to a pan of 0.3 at 0.2-2.6 s (0.22 of it in the first second), and a
        # push-in 1.3x at 1.9-2.6 s on its own: each axis's amount from its own piece over its own time, so the
        # second push-in is not counted again in the first (29ea55f: `push in 1.91x toward 0.83,0.50` and `push in
        # 1.29x`, the pan in neither). The first push has no point in the frame (the pan going on through most of it
        # would put it outside), so its pan is the content at the center, from the pan's first frame to its last; the
        # second push grows about the point the pan's tail through it leaves still (a steady pan during a push is a
        # push about another point: the same frames)
        drawn = {"z": lambda t: eased(t, 0, 1.2, math.log(1.5)) + eased(t, 1.9, 2.6, math.log(1.3)),
                 "x": lambda t: -eased(t, 0.2, 1.2, 0.22) - eased(t, 1.2, 2.6, 0.08)}  # fmt: skip
        mvs = framed_moves(3.3, **drawn)
        zooms = [m for m in mvs if m["kind"] == "zoom"]
        self.assertEqual(len(zooms), 2, mvs)
        for mv, drawn_scale in zip(zooms, (1.5, 1.3)):
            self.assertLessEqual(abs(mv["scale"] - drawn_scale), SCALE, mv)
        first = zooms[0]
        self.assertEqual(first["axes"], "x", first)
        self.assertNotIn("about", first)
        want = drawn_motion(*first["times"]["x"], (0.5, 0.5), **drawn)
        self.assertLessEqual(abs(first["shift"][0] - want[0]), PLACE / 2, (first, want))
        words = riffsheet_lib.camera.move_words(first)
        self.assertRegex(words, r"^push in 1\.(49|50|51)x 0\.\d+-1\.\d+ s and pan right 0\.3\d 0\.\d+-2\.\d+ s$")
        names = [name for _, name, *_ in riffsheet_lib.camera.camera_values(only_moves([first]))]
        for name in ("move 1 push in from", "move 1 push in to", "move 1 pan right from", "move 1 pan right to"):
            self.assertIn(name, names)
        # the words' numbers are the item's values
        it = riffsheet_lib.ledger.item("camera:S1", "camera", (0, 3.3), words, riffsheet_lib.camera.camera_values(
            only_moves([first])))  # fmt: skip
        values = riffsheet_lib.coverage.item_values("", it, None, [])
        for n in riffsheet_lib.sources.numbers(words):
            self.assertTrue(riffsheet_lib.sources.agrees(n, values, 1 / 24), (n, words))

    def test_the_largest_moves_by_how_far_the_content_moves(self):
        # the SHOTS line's largest moves are ranked by how far each moves the frame's content, pans, tilts and zooms
        # alike: a push-in of 1.10x with a pan of 0.45 outranks a tilt of 0.26 (29ea55f ranked a zoom by its scale)
        C = riffsheet_lib.camera
        tilt = {"kind": "place", "axes": "y", "from": 0.0, "to": 1.0, "scale": 1.0, "shift": [0.0, 0.26]}
        both = {"kind": "zoom", "axes": "x", "from": 1.0, "to": 2.0, "scale": 1.1, "shift": [-0.45, 0.0],
                "times": {"z": [1.0, 1.5], "x": [1.0, 2.0]}}  # fmt: skip
        words = C.camera_words(only_moves([tilt, both]), most=1)
        self.assertIn("push in 1.10x 1.000-1.500 s and pan right 0.45 1.000-2.000 s", words)
        self.assertNotIn("tilt up", words)

    def test_a_tilt_under_a_running_bounce(self):
        # a runner's selfie at 30 fps: the picture bounces 0.01 up and down every 10 frames, tilts up 0.22 from 0.3 to
        # 1.5 s, and is pushed in 1.3x from 0.8 to 2.0 s, the push starting while the tilt goes on: both are listed
        # (1fd10b4 left the tilt out as the push-in's own shift: it lay mostly inside the push)
        path = []
        for i in range(78):
            u = smoothstep(min(1.0, max(0.0, (i / 30 - 0.3) / 1.2)))
            v = smoothstep(min(1.0, max(0.0, (i / 30 - 0.8) / 1.2)))
            path.append((math.exp(math.log(1.3) * v), 0.0, 0.0, 0.22 * u + 0.01 * math.sin(2 * math.pi * i / 10)))
        pts = [i / 30 for i in range(78)]
        mvs = riffsheet_lib.camera.moves(path, ["step"] * 77, pts, 0, 1 / 30, 9 / 16)
        tilt = next(m for m in mvs if m.get("axes") == "y")
        self.assertEqual(tilt["kind"], "place")
        # the push here grows about a point that moves with the tilt, and the tilt goes on through more than half of
        # it: the push's point takes in part of the tilt (the same frames), so the tilt listed is the rest of it
        self.assertGreaterEqual(tilt["shift"][1], 0.1, tilt)
        self.assertTrue(0.3 <= tilt["from"] and tilt["to"] <= 1.5, tilt)
        self.assertIn("tilt up", riffsheet_lib.camera.move_words(tilt))
        zoom = next(m for m in mvs if m["kind"] == "zoom")
        self.assertLessEqual(abs(zoom["scale"] - 1.3), SCALE, zoom)
        # a bounce of 0.02 every 8 frames hides a tilt of 0.15 over 1.5 s from the moves (each stride's piece goes
        # less than the least move): the path's change outside the moves shows it
        path = []
        for i in range(75):
            u = min(1.0, max(0.0, (i - 15) / 45))
            path.append((1.0, 0.0, 0.0, 0.15 * u + 0.02 * math.sin(2 * math.pi * i / 8)))
        cam = camera_of(path, fps=30)
        self.assertFalse([m for m in cam["moves"] if "y" in m.get("axes", "")], cam["moves"])
        self.assertGreaterEqual(cam["outside"]["y"], 0.15, cam["outside"])
        self.assertIn(
            f"outside the moves the path ranges y {cam['outside']['y']:.4f}", riffsheet_lib.camera.camera_words(cam)
        )

    def test_words_and_the_legend_agree_on_a_still_path(self):
        # locked: no move and the path within MOVE_MIN on each axis outside the moves; past it the words print how far
        # to the hundredth of a hundredth, so 0.0219 does not read as 0.02
        C = riffsheet_lib.camera
        for size, steady in ((0.0199, "locked"), (0.0219, "smooth")):
            cam = {"measured": True, "steady": steady, "unresolved_share": 0.0, "scale": 1.0,
                   "outside": {"x": 0.004, "y": 0.003, "size": size}, "shake": {"place": 0.0001, "scale": 0.0002},
                   "cadence": None, "moves": [], "picture": None, "unresolved": []}  # fmt: skip
            words = C.camera_words(cam)
            self.assertEqual("outside the moves" in words, steady == "smooth", words)
            values = riffsheet_lib.coverage.item_values(
                "", riffsheet_lib.ledger.item("camera:S1", "camera", (0, 2), words, C.camera_values(cam)), None, []
            )
            for n in riffsheet_lib.sources.numbers(words):
                self.assertTrue(riffsheet_lib.sources.agrees(n, values, 1 / FPS), (n, words))
        self.assertIn("smooth (shake 0.0001 place, 0.0002 size); outside the moves the path ranges size 0.0219", words)

    def test_shake_components(self):
        # the place held, the size wobbling 0.004 either way: handheld by the size alone, both printed
        path = [(math.exp(0.004 * (-1) ** i), 0.0, 0.0, 0.0) for i in range(48)]
        cam = camera_of(path)
        self.assertEqual(cam["steady"], "handheld", cam)
        self.assertLess(cam["shake"]["place"], riffsheet_lib.camera.SHAKE, cam)
        self.assertGreaterEqual(cam["shake"]["scale"], riffsheet_lib.camera.SHAKE, cam)
        self.assertIn(
            f"handheld (shake {cam['shake']['place']:.4f} place, {cam['shake']['scale']:.4f} size)",
            riffsheet_lib.camera.camera_words(cam),
        )
        # held: locked, with no check (the path never moves the frame's corners) and no picture shares
        cam = camera_of([(1.0, 0.0, 0.0, 0.0)] * 30)
        self.assertEqual((cam["steady"], cam["picture"]), ("locked", None), cam)

    def test_a_fit_that_cannot_steer_from_the_step_before_measures_nothing(self):
        # that start is set aside and the step is fitted from no motion: over a flat picture that measures nothing,
        # and the step before's zoom is not carried on
        C = riffsheet_lib.camera
        F = Flat(2)
        home = (1.0, 0.0) + C.center(F.msizes[0])
        st, ag, nb = C.step(F, 0, (1.05,) + home[1:])  # the step before: a push in
        self.assertEqual(st, home)
        self.assertEqual((ag, nb), (0.0, 0))
        self.assertFalse(C.follows(C._row(st, ag, nb, C.center(F.msizes[0]), 16, 16)))


GRID = [[x, y] for y in (0.1, 0.3, 0.5, 0.7, 0.9) for x in (0.1, 0.3, 0.5, 0.7, 0.9)]  # the marked points
FOLLOWUPS = {}  # name -> (record, printout) of the `camera` runs over the third clip


ALL_OUT = [  # the third clip's parts that are not background, as one run over the whole clip leaves them out, each
    # for the shots' spans as SHOTS prints them (from a shot's start up to the next one's)
    "0,0.09,1,0.23@0-1.5",  # C1's caption band
    "0.2,0.3,0.8,1@1.5-4.0",  # the rectangle in front of C2 and C3's first second
    "0.1,0.09,0.9,0.2@5.5-8.5",  # C5 to C7: the three caption lines and the corner mark
    "0.1,0.45,0.9,0.56@5.5-8.5",
    "0.1,0.81,0.9,0.91@5.5-8.5",
    "0.69,0.93,1,1@5.5-8.5",
    "0,0,1,0.63@8.5-10.5",  # C8 and C9: the upper pane
    "0,0.07,1,0.28@12.1-15.1",  # C11's caption band
]


def followups(d):
    """The `camera` runs over the third clip, made once: the caption band left out of C1; the rectangle left out of
    C2, and of C3 for the first second, while it is there; all but the gray band left out of C4; one run over the
    whole clip with every part that is not background left out where it is (ALL_OUT); and one with only a corner of
    3% of the frame left out."""
    runs = {
        "caption": ["--shot", "S1", "--leave-out", "0,0.09,1,0.23"],
        "selfie": ["--shot", "S2", "--leave-out", "0.2,0.3,0.8,1"],
        "selfie_then": ["--shot", "S3", "--leave-out", f"0.2,0.3,0.8,1@{90 / FPS:.2f}-{119 / FPS:.2f}"],
        "flat": ["--shot", "S4", "--leave-out", "0,0.2,1,1"],
        "all": [x for box in ALL_OUT for x in ("--leave-out", box)],
        "corner": ["--leave-out", "0,0,0.03,0.03"],
    }
    for name, args in runs.items():
        if name not in FOLLOWUPS:
            r = cs("camera", d, *args, "--name", name)
            if r.returncode:
                raise RuntimeError(f"camera {name} failed:\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
            with open(os.path.join(d, "look", name + ".json"), encoding="utf-8") as f:
                FOLLOWUPS[name] = (json.load(f), r.stdout)
    return FOLLOWUPS


def only(rec):
    """The camera of a run's one shot."""
    (sh,) = rec["shots"]
    return sh["camera"]


class LeftOut(unittest.TestCase):
    """What is not background, left out: words held on a band over a pan, a still rectangle in front of one (as a
    face held at arm's length), all of a picture but a flat band. The scan's evidence shows where the held parts lie;
    `camera` with them left out measures the pan as drawn."""

    @classmethod
    def setUpClass(cls):
        cls.d = scan("camera3")
        cls.ix = index(cls.d)
        cls.runs = followups(cls.d)

    def test_the_scan_shows_the_held_band(self):
        cam = self.ix["shots"][0]["camera"]
        self.assertNotEqual(cam["steady"], "locked", cam)
        self.assertEqual([mv["kind"] for mv in cam["moves"]], ["place"], cam)
        pic = cam["picture"]
        # the band's flat white has no detail: what holds is the words on it and its edge
        b = pic["box"]["held"]
        self.assertGreaterEqual(b[1], BAND[0] / H - 0.03, pic)
        self.assertLessEqual(b[3], BAND[1] / H + 0.03, pic)
        self.assertGreaterEqual(b[2] - b[0], 0.5, pic)
        self.assertGreaterEqual(pic["held"], 0.05, pic)
        self.assertGreaterEqual(pic["with"], 0.7, pic)

    def test_the_pan_measured_with_the_band_left_out(self):
        rec, out = self.runs["caption"]
        (mv,) = only(rec)["moves"]
        self.assertEqual((mv["kind"], mv["axes"]), ("place", "x"))
        self.assertLessEqual(abs(mv["shift"][0] - content_shift(0, 44, TRUTH3)[0]), PLACE, mv)
        self.assertGreaterEqual(mv["picture"]["with"], 0.7, mv)
        self.assertEqual(rec["left_out"], [{"box": [0.0, 0.09, 1.0, 0.23], "from": None, "to": None}])
        item = riffsheet_lib.ledger.by_id(self.d)["camera:caption:S1"]
        self.assertEqual(item["kind"], "camera")
        values = {v["name"]: v["value"] for v in item["values"]}
        self.assertEqual(values["move 1 pan right"], abs(mv["shift"][0]))
        self.assertNotIn("0.09", item["summary"])  # the boxes are on the printout's first line, not in the item
        self.assertIn("left out 0.00,0.09,1.00,0.23 (all the run)", out)
        self.assertIn("camera (picture outside the boxes) ", out)

    def test_the_scan_shows_the_still_rectangle(self):
        x, y, w, h = RECT
        for k in (1, 2):
            pic = self.ix["shots"][k]["camera"]["picture"]
            self.assertGreaterEqual(pic["held"], 0.25, pic)
            box_near(self, pic["box"]["held"], (x / W, y / H, (x + w) / W, (y + h) / H), 0.05, "held")

    def test_the_pan_measured_with_the_rectangle_left_out(self):
        for name, first in (("selfie", 45), ("selfie_then", 90)):
            rec, _ = self.runs[name]
            (mv,) = only(rec)["moves"]
            want = content_shift(first + 10, first + 30, TRUTH3)
            self.assertLessEqual(abs(mv["shift"][0] - want[0]), PLACE, (name, mv))
            self.assertLessEqual(abs(mv["from"] - (first + 10) / FPS), SECONDS, (name, mv))
            self.assertLessEqual(abs(mv["to"] - (first + 30) / FPS), SECONDS, (name, mv))
            # the marks: the shot's first frame's grid, and after the pan where the background's points went
            marks = rec["shots"][0]["marks"]
            self.assertEqual(marks[0]["points"], GRID)
            for (px, py), (gx, gy) in zip(marks[-1]["points"], GRID):
                self.assertLessEqual(abs(px - (gx + want[0])), 0.01, (name, marks[-1]))
                self.assertLessEqual(abs(py - gy), 0.01, (name, marks[-1]))
        self.assertEqual(self.runs["selfie_then"][0]["left_out"][0]["to"], round(119 / FPS, 2))

    def test_a_flat_band_alone_measures_nothing(self):
        # the fit started from a step before cannot steer over a flat band, so no zoom is carried frame after frame
        cam = only(self.runs["flat"][0])
        if cam.get("measured"):
            self.assertEqual(cam["moves"], [], cam)
            self.assertLessEqual(abs(cam["scale"] - 1), 0.001, cam)
        else:
            self.assertIn("follows the picture nowhere", cam["why"])

    def test_the_record_the_sheet_and_the_ledger(self):
        rec, out = self.runs["caption"]
        self.assertEqual(rec["kind"], "camera")
        # the run's window is the frames it shows; its shot's span runs up to the next shot's first frame, as SHOTS
        # prints it and as a box's @S-E covers frames
        self.assertEqual(([sh["id"] for sh in rec["shots"]], rec["window"]), (["S1"], [0.0, round(44 / FPS, 3)]))
        self.assertEqual(rec["shots"][0]["window"], [0.0, round(45 / FPS, 3)])
        self.assertIn(f"0.000-{45 / FPS:.3f} s (45 frames", out)
        self.assertEqual(rec["changes"], [])
        self.assertEqual(rec["images"][0]["path"], "look/caption.jpg")
        self.assertTrue(os.path.exists(os.path.join(self.d, "look", "caption.jpg")))
        self.assertIn("in a mark: {words|seen:caption}", out)
        with open(os.path.join(self.d, "frames.json"), encoding="utf-8") as fh:
            pts = json.load(fh)["pts"]
        view = riffsheet_lib.details.confirm_views(index(self.d), pts, self.d)["caption"]
        self.assertEqual((view["span"], view["sheet"]), (rec["window"], "camera"))
        regions = cs("build", self.d).stdout.split("TEXT REGIONS read so far (use the name in the judgment file): ")[1]
        self.assertNotIn("caption", regions.splitlines()[0])
        # again under its name: its items are replaced
        ok(self, cs("camera", self.d, "--shot", "S1", "--leave-out", "0,0.09,1,0.23", "--name", "caption"))
        ids = [it["id"] for it in riffsheet_lib.ledger.load(self.d) if it["id"].startswith("camera:caption:")]
        self.assertEqual(ids, ["camera:caption:S1"])

    def test_a_box_s_time_holds_the_frames_its_printed_times_name(self):
        # @S-E holds the frames from S up to E as the scan prints their times, not the frame at E: a shot's span or a
        # split layout's copied as it is (12.267-16.167, the next shot starting at 16.167) leaves the next shot's
        # first frame alone (29ea55f also covered it: a shot of 30 frames at 30 fps ending at 16.1333 s)
        import riffsheet_lib.camerafollow as CF

        box = CF.leave_out("0,0,1,0.5@12.267-16.167")
        for t, want in ((12.266667, True), (16.133333, True), (16.166667, False), (12.233333, False)):
            self.assertEqual(CF.covers(box, t), want, t)
        refused(self, cs("camera", self.d, "--shot", "S1", "--leave-out", "0,0,1,0.5@1-1"), "S earlier than E")

    def test_refusals(self):
        r = cs("track", self.d, "--from", "0.2", "--to", "1.4")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--box", r.stderr)
        refused(self, cs("camera", self.d, "--from", "1.0"), "--from and --to together")
        refused(self, cs("camera", self.d, "--shot", "S1", "--from", "1.0", "--to", "2.0"), "not both")
        refused(self, cs("camera", self.d, "--shot", "S12"), "--shot S12")
        refused(self, cs("camera", self.d, "--shot", "S1", "--leave-out", "0,0.5,1"), "--leave-out must be")
        refused(self, cs("camera", self.d, "--shot", "S1", "--leave-out", "0,0,1,0.5@2-1"), "@")


class Layers(unittest.TestCase):
    """Drawn layers, panes and the frames themselves, on the third clip's last shots: three caption lines and a
    corner mark held over a jump cut and over a cut to another picture (C5 to C7); a jump cut in the lower pane of a
    split screen while the upper pane turns its page (C8, C9); a shaking hand (C10); a push-in shown with a frame
    dropped in every five under a caption band (C11). The scan shows where the blocks in place lie; one `camera` run
    over the whole clip with those parts left out measures every shot and every shot change on what is left."""

    @classmethod
    def setUpClass(cls):
        cls.d = scan("camera3")
        cls.ix = index(cls.d)
        cls.all, cls.out = followups(cls.d)["all"]
        cls.shots = {sh["id"]: sh for sh in cls.all["shots"]}
        cls.changes = {ch["id"]: ch for ch in cls.all["changes"]}

    def test_held_captions_line_up_in_place(self):
        # C6 to C7, another picture under the same captions and mark: the whole picture's blocks in place are the
        # captions', and the scan says where they lie, every band on a caption line or on the mark; on blocks of 16 by
        # 28 they fill too few rows to read the same framing (29ea55f, on 8 by 14, read the same framing: 21 blocks
        # in 7 rows)
        rec = cut_at(self.ix, 225)["framing"]
        self.assertIs(rec["same_framing"], False, rec)
        self.assertGreaterEqual(rec["in_place"]["lined_up"], riffsheet_lib.framing.LINE_MIN, rec)
        self.assertLess(rec["in_place"]["rows"], riffsheet_lib.framing.PLACE_ROWS, rec)
        for b in rec["in_place"]["bands"]:
            on = any(b[1] < (y + 60) / H + 0.01 and b[3] > y / H - 0.01 for y in LINES) or b[3] > MARK[1] / H
            self.assertTrue(on, (b, rec["in_place"]["bands"]))
        with open(os.path.join(self.d, "summary.txt"), encoding="utf-8") as f:
            line = next(ln for ln in f if ln.startswith("  S7 "))
        self.assertIn(riffsheet_lib.framing.in_place_words(rec["in_place"]), line)

    def test_left_out_the_captions_the_framing_is_the_picture_s(self):
        # with the captions and the mark left out: the jump cut stays the same framing, the cut to another picture
        # is another picture
        self.assertEqual(self.changes["cut:5"]["framing"]["change"], "same size")
        self.assertIs(self.changes["cut:6"]["framing"]["same_framing"], False, self.changes["cut:6"])
        for c in ("cut:5", "cut:6"):
            self.assertTrue(self.changes[c]["left_out"], c)

    def test_two_held_bands_are_no_framing(self):
        # a run that leaves out the middle of C6 and C7 (as an agent leaves out a person) and the top left corner, but
        # not the first caption line's right part above them nor the corner mark below, held over both: they line up in
        # place, 13 blocks in 4 rows, and read another picture however little is left in (7df6d2c asked for rows in
        # proportion to what was left in, here 3, and read the same framing)
        rec, out = self.band_run()
        (ch,) = rec["changes"]
        ip = ch["framing"].get("in_place") or {}
        self.assertIs(ch["framing"]["same_framing"], False, ch)
        self.assertGreaterEqual(ip.get("lined_up", 0), riffsheet_lib.framing.LINE_MIN, ch)
        self.assertLess(ip["rows"], riffsheet_lib.framing.LINE_MIN, ch)
        self.assertIn("another picture", out)

    def test_one_rule_for_the_same_framing_at_its_own_size(self):
        # a person-sized box over the middle of C6 and C7, two other pictures under the same caption lines and mark: the
        # whole picture's fit lands at its own size in place, on the drawn layers left in, and the parts in place decide
        # (29ea55f to 1a80c97 read `same framing, same size` from the fit alone, no block named). They line up in enough
        # rows of what is left, a known limit: the words name every band, each on a caption line or the mark, which is
        # what tells the agent the reading is the drawn layers' (leave them out too)
        r = cs("camera", self.d, "--from", "7.0", "--to", "8.0", "--leave-out", "0.1,0.2,0.9,0.8", "--name", "person")
        ok(self, r)
        with open(os.path.join(self.d, "look", "person.json"), encoding="utf-8") as f:
            (ch,) = json.load(f)["changes"]
        ip = ch["framing"].get("in_place")
        self.assertIsNotNone(ip, ch)
        self.assertIn(riffsheet_lib.framing.in_place_words(ip), ch["words"])
        for b in ip["bands"]:
            on = any(b[1] < (y + 60) / H + 0.01 and b[3] > y / H - 0.01 for y in LINES) or b[3] > MARK[1] / H
            self.assertTrue(on, (b, ip["bands"]))

    @classmethod
    def band_run(cls):
        if "bands" not in FOLLOWUPS:
            r = cs("camera", cls.d, "--from", "7.0", "--to", "8.0", "--leave-out", "0,0.2,1,0.92", "--leave-out",
                   "0,0,0.3,0.2", "--name", "bands")  # fmt: skip
            if r.returncode:
                raise RuntimeError(r.stdout[-1500:] + r.stderr[-1500:])
            with open(os.path.join(cls.d, "look", "bands.json"), encoding="utf-8") as f:
                FOLLOWUPS["bands"] = (json.load(f), r.stdout)
        return FOLLOWUPS["bands"]

    def test_a_jump_cut_in_one_pane(self):
        # the lower pane holds its framing while the upper one turns its page: too few rows in place over the whole
        # picture; with the upper pane left out, the same framing at the same size
        rec = cut_at(self.ix, 285)["framing"]
        self.assertIs(rec["same_framing"], False, rec)
        ch = self.changes["cut:8"]["framing"]
        self.assertEqual((ch["same_framing"], ch["change"]), (True, "same size"), ch)
        for v in ch["offset"]:
            self.assertLessEqual(abs(v), BOX, ch)

    def test_a_shaking_hand(self):
        # the picture jumps 3.4 pixels of the camera's 96-pixel picture back and forth every frame: each step is
        # fitted from no motion where the step before cannot steer, and the shot reads handheld
        cam = shot_at(self.ix, 340)["camera"]
        self.assertEqual(cam["steady"], "handheld", cam)
        self.assertGreaterEqual(cam["shake"]["place"], 10 * riffsheet_lib.camera.SHAKE, cam["shake"])
        self.assertEqual(cam["unresolved"], [], cam)

    def test_a_cadence_under_a_caption_band(self):
        # a frame dropped in every five, under a band held all along: the cadence is the frames', found with the
        # band in the picture and with it left out, and the shot reads smooth either way
        truth = TRUTH3[363]["cw"] / TRUTH3[452]["cw"]
        for cam in (shot_at(self.ix, 400)["camera"], self.shots["S11"]["camera"]):
            cad = cam["cadence"]
            self.assertLessEqual(abs(cad["period"] - 4), 0.1, cad)
            self.assertEqual(cam["steady"], "smooth", cam)
        (mv,) = self.shots["S11"]["camera"]["moves"]  # with the band left out, the push-in as drawn
        self.assertLessEqual(abs(mv["scale"] - truth), 2 * SCALE, mv)

    def test_one_run_every_shot_and_every_shot_change(self):
        self.assertEqual(sorted(self.shots, key=lambda x: int(x[1:])), [f"S{k}" for k in range(1, 12)])
        self.assertEqual(sorted(self.changes, key=lambda x: int(x.split(":")[1])), [f"cut:{k}" for k in range(1, 11)])
        items = riffsheet_lib.ledger.by_id(self.d)
        for k in range(1, 12):
            it = items[f"camera:all:S{k}"]
            self.assertEqual((it["kind"], it["time"]), ("camera", self.shots[f"S{k}"]["window"]))
        for k in range(1, 11):
            it = items[f"camera:all:cut:{k}"]
            self.assertEqual(it["kind"], "framing")
            self.assertTrue(it["values"], it)
        # where a shot's boxes are those of a run over that shot alone, its values are that run's
        self.assertEqual(items["camera:all:S1"]["values"], items["camera:caption:S1"]["values"])
        # a shot where nothing is left out is measured as the scan measures it
        self.assertFalse(self.shots["S4"]["left_out"])
        self.assertEqual(items["camera:all:S4"]["values"], items["camera:S4"]["values"])
        # one sheet: its pages in time order, each a view spanning its own frames
        with open(os.path.join(self.d, "frames.json"), encoding="utf-8") as fh:
            pts = json.load(fh)["pts"]
        views = riffsheet_lib.details.confirm_views(index(self.d), pts, self.d)
        spans = [views[riffsheet_lib.details.view_name(im["path"])]["span"] for im in self.all["images"]]
        self.assertEqual(spans, [im["span"] for im in self.all["images"]])
        self.assertEqual((spans[0][0], spans[-1][1]), (self.all["window"][0], self.all["window"][1]))
        # each shot's span runs up to the next shot's first frame (the last one's, to the video's end), as SHOTS prints,
        # but where the next shot comes in by a gradual change with a switch frame inside it: the change's own frames
        # are measured by neither shot, so C10's span ends where the change begins (frame 351, 11.700 s), and C11, drawn
        # from frame 363, starts at the switch (12.100 s; at ee61bc7 the shot started at the change's first frame)
        ends = [sh["end"] for sh in self.ix["shots"]]
        self.assertEqual((ends[9], cut_at(self.ix, 363)["switch"]["frame"]), (12.1, 363))
        self.assertEqual([sh["window"][1] for sh in self.all["shots"]], ends[:9] + [11.7] + ends[10:])
        self.assertIn("camera:all:cut:6 at 7.500 s: another picture", self.out)


class SmallBoxLeftOut(unittest.TestCase):
    """A box changes only what it covers: a run with a corner of 3% of the frame left out (nothing there but the
    textures' corners) reads every shot and every shot change as the scan does (29ea55f switched to other blocks
    whenever any box was active, and two real shot changes and five shots read otherwise)."""

    def test_the_same_as_the_scan(self):
        d = scan("camera3")
        rec, _ = followups(d)["corner"]
        ix = index(d)
        C = riffsheet_lib.camera
        for sh in rec["shots"]:
            self.assertTrue(sh["left_out"], sh["id"])
            got, want = sh["camera"], next(x for x in ix["shots"] if x["id"] == sh["id"])["camera"]
            self.assertEqual(got.get("steady"), want.get("steady"), sh["id"])
            self.assertEqual(bool(got.get("cadence")), bool(want.get("cadence")), sh["id"])
            # the same moves, each to the last digit: the few pixels the box takes out of a corner block move a point
            # or an amount by a hundredth at most
            gm, wm = got.get("moves") or [], want.get("moves") or []
            self.assertEqual([(m["kind"], m.get("axes"), "about" in m) for m in gm],
                             [(m["kind"], m.get("axes"), "about" in m) for m in wm], sh["id"])  # fmt: skip
            for g, w in zip(gm, wm):
                close = [abs(g["scale"] / w["scale"] - 1) <= SCALE, abs(g["from"] - w["from"]) <= 1.5 / FPS,
                         abs(g["to"] - w["to"]) <= 1.5 / FPS] + [abs(a - b) <= 0.011 for a, b in zip(
                             g["shift"] + g.get("about", []), w["shift"] + w.get("about", []))]  # fmt: skip
                self.assertTrue(all(close), (sh["id"], C.move_words(g), C.move_words(w)))
        cuts = {iid: e for e, iid in riffsheet_lib.coverage.change_ids(ix["events"])}
        for ch in rec["changes"]:
            want = cuts[ch["id"]]["framing"]
            self.assertEqual(
                (ch["framing"].get("same_framing"), ch["framing"].get("change")),
                (want.get("same_framing"), want.get("change")),
                ch["id"],
            )


class NothingLeftOut(unittest.TestCase):
    """`camera` with nothing left out measures what the scan measures: the same values, the same words."""

    def test_the_same_as_the_scan(self):
        d = scan("camera")
        r = cs("camera", d, "--shot", "S5", "--name", "whole5")
        ok(self, r)
        self.assertIn("nothing left out", r.stdout)
        items = riffsheet_lib.ledger.by_id(d)
        self.assertEqual(items["camera:whole5:S5"]["values"], items["camera:S5"]["values"])
        with open(os.path.join(d, "look", "whole5.json"), encoding="utf-8") as f:
            rec = json.load(f)
        C = riffsheet_lib.camera
        self.assertEqual(C.camera_words(only(rec)), C.camera_words(shot_at(index(d), 215)["camera"]))
