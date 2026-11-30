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
outfit in one framing, or a jump cut, the parts in place line up in 7 to 14 rows of blocks, at cuts to other pictures
(a caption kept over a punch-in among them) in 4 at most; locked shots shake under 0.0005 in both components and
hand-held shots 0.0013 to 0.007 in the larger one. On 15 real clips, the whole picture's moves on shots from a still
camera (a tripod shot with someone walking in front, a laptop lowered toward a propped camera, a person leaning back)
had 0.00 to 0.11 of the picture moving with the fit, and the camera moves checked on frames 0.10 to 0.61, the lowest
under captions held over an arc."""

import json
import math
import os
import random
import sys
import unittest

from tests import clips
from tests.clips import CLIPS, FPS, H, W, cs, ff, index, ok, refused, scan

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
import riffsheet_lib.camera  # noqa: E402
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


def states3():
    """frame -> (texture, zoom, x offset, y offset) of the third clip (make_camera3_clip):

    C1  0-44     texture 0 panning: the crop moves 1.2 texture pixels right a frame, under a caption band;
    C2  45-89    texture 1 still, then panning 108 texture pixels right over its frames 10-30, eased, behind a still
                 rectangle drawn on the screen (as a face held at arm's length stays in place);
    C3  90-134   the same with texture 2, the rectangle drawn only for the shot's first second;
    C4  135-164  texture 3 held, its top a uniform gray band."""
    S = {}
    for f in range(0, 45):
        S[f] = (0, 1.0, -27 + 1.2 * f, 0)
    for k, first in ((1, 45), (2, 90)):
        for f in range(first, first + 45):
            u = min(1.0, max(0.0, (f - first - 10) / 20))
            S[f] = (k, 1.0, -54 + 108 * smoothstep(u), 0)
    for f in range(135, 165):
        S[f] = (3, 1.0, 0, 0)
    return S


def make_camera3_clip():
    """The third camera clip, 5.5 s: the shots of states3, a white band (BAND) with two words over the first, a
    rectangle of texture 4 (RECT) over the second and over the third's first second, a gray band over the top
    GRAY_ROWS rows of the fourth."""
    work = os.path.join(clips.WORK, "camera3")
    os.makedirs(work)
    texs = []
    for k, seed in enumerate((79, 83, 89, 97, 101)):
        texs.append(os.path.join(work, f"texture{k}.png"))
        texture_png(texs[-1], seed, COLORS[k % 4])
    S = states3()
    for k in range(4):
        frames = sorted(f for f, st in S.items() if st[0] == k)
        g = [f"[0:v]split={len(frames)}" + "".join(f"[u{j}]" for j in range(len(frames)))]
        outs = []
        for j, f in enumerate(frames):
            cw, ch, x, y = crop_of(*S[f][1:])
            TRUTH3[f] = {"cx": x + cw / 2, "cy": y + ch / 2, "cw": cw, "ch": ch}
            g.append(f"[u{j}]crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,setsar=1[o{j}]")
            outs += ["-map", f"[o{j}]", "-frames:v", "1", os.path.join(work, f"f{f:04d}.png")]
        ff("-i", texs[k], "-filter_complex", ";".join(g), *outs)
    rect = os.path.join(work, "rect.png")
    x, y, w, h = RECT
    ff("-i", texs[4], "-vf", f"crop={w}:{h}:200:300", "-frames:v", "1", rect)
    CLIPS["camera3"] = os.path.join(work, "camera clip 3.mp4")
    g = (
        f"[0:v][1:v]overlay={x}:{y}:shortest=1:enable='between(n,45,119)',"
        f"drawbox=x=0:y={BAND[0]}:w=iw:h={BAND[1] - BAND[0]}:color=white:t=fill:enable='between(n,0,44)',"
        + clips.text_filter("HELD WORDS", 0, 44, BAND[0] + 16)
        + f",drawbox=x=0:y=0:w=iw:h={GRAY_ROWS}:color=gray:t=fill:enable='between(n,135,164)'"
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
        for v in mv["about"]:  # about the frame's center
            self.assertLessEqual(abs(v - 0.5), PLACE, mv)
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
        want = content_shift(0, 44)
        self.assertLessEqual(abs(cam["shift"][0] - want[0]), PLACE, cam)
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
            r"camera \(whole picture\) smooth \(shake [0-9.]+ place, [0-9.]+ size\); push in 1\.[23]\dx toward "
            r"0\.[45]\d,0\.[45]\d [0-9.]+-[0-9.]+ s \(with the fit 0\.\d\d, held 0\.\d\d\); picture held 0\.\d\d",
        )
        self.assertRegex(shots[4], r"pan right 0\.[12]\d")
        self.assertIn("camera (whole picture) handheld", shots[5])
        # the locked shot's path never moves the frame's corners 2 pixels: no check, no picture shares
        self.assertNotIn("picture held", shots[2])
        cam = self.cam(100)
        self.assertIsNone(cam["picture"])
        self.assertEqual(cam["picture_why"], riffsheet_lib.camera.NO_CHECK)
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
        # the cadence is measured, and taken out of the shake: a step twice as long every 4 frames
        self.assertEqual((cam["cadence"]["kind"], cam["cadence"]["every"]), ("long", 4), cam["cadence"])
        self.assertIn("frame-rate cadence: a step twice as long every 4 frames", riffsheet_lib.camera.camera_words(cam))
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
        self.assertGreater(cam["drift"], riffsheet_lib.camera.MOVE_MIN, cam)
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
        self.assertRegex(text, r"same framing, same size, \d+ blocks in place while much of the picture changed")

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
        self.assertIn("camera:selfie", checked)
        self.assertIn("camera:caption", checked)

    def test_a_shot_mostly_unresolved(self):
        cam = {
            "measured": True, "steady": None, "unresolved_share": 0.62, "scale": 1.0, "shift": [0.0, 0.0],
            "drift": 0.01, "shake": {"place": 0.0004, "scale": 0.0003}, "cadence": None, "moves": [],
            "picture": None, "unresolved": [{"from": 0.5, "to": 1.6, "why": "..."}],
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
        p = riffsheet_lib.camera.compose((1.0, 0.0, 0.0, 0.0), {"s": 2.0, "turn": 0.0, "dx": 0.0, "dy": 0.0}, 0.5)
        self.assertEqual(p, (2.0, 0.0, 0.0, 0.0))
        p = riffsheet_lib.camera.compose(p, {"s": 1.0, "turn": 0.0, "dx": 0.1, "dy": -0.05}, 0.5)
        self.assertAlmostEqual(p[2], 0.1)
        self.assertAlmostEqual(p[3], -0.05)
        # the point a zoom keeps in place: 2x about the right edge's middle
        mv = riffsheet_lib.camera.change((1.0, 0.0, 0.0, 0.0), (2.0, 0.0, -0.5, 0.0), 0.5)
        self.assertAlmostEqual(mv["about"][0], 1.0)
        self.assertAlmostEqual(mv["about"][1], 0.5)
        self.assertTrue(math.isclose(mv["scale"], 2.0))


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
        s, r, x, y = C.relative(p, q, 9 / 16)
        rows.append({"s": s, "turn": r, "dx": x, "dy": y, "agreement": 1.0, "blocks": 24})
    pts = [i / fps for i in range(len(path))]
    return C.shot_camera(rows, 0, len(path) - 1, pts, {"width": 360, "height": 640}, Flat(len(path)))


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
        cam = {"measured": True, "scale": 1.0, "shift": [0.0, 0.0], "drift": 0.3, "cadence": None,
               "picture": None, "shake": {"place": 0.0, "scale": 0.0}, "moves": [pan], "unresolved": [],
               "unresolved_share": 0.0}  # fmt: skip
        names = [name for _, name, *_ in riffsheet_lib.camera.camera_values(cam)]
        self.assertIn("move 1 pan right", names)
        self.assertFalse([n for n in names if n.startswith("move 1") and ("tilt" in n or " y " in n)], names)

    def test_cadence(self):
        C = riffsheet_lib.camera
        for steps, kind, every, count in (
            ([1, 1, 1, 2] * 40, "long", 4, 40),
            ([1, 1, 1, 1, 0] * 30, "repeated", 5, 30),
        ):
            path = stepped(steps)
            shake, cad = C.shake_of(path, ["step"] * len(steps), 1 / 24)
            self.assertEqual((cad["kind"], cad["every"]), (kind, every), cad)
            self.assertLessEqual(abs(cad["steps"] - count), 1, cad)
            self.assertLessEqual(max(shake.values()), 1e-6, shake)
        rnd = random.Random(5)
        steps = [rnd.uniform(0.5, 1.5) for _ in range(120)]
        self.assertIsNone(C.shake_of(stepped(steps), ["step"] * 120, 1 / 24)[1])
        # steps too small to measure: no cadence, and the unevenness is shake (no allowance)
        shake, cad = C.shake_of(stepped([1, 1, 1, 2] * 40, 0.0002), ["step"] * 160, 1 / 24)
        self.assertIsNone(cad)
        self.assertGreater(shake["scale"], 0)
        # without a measured cadence a frame shown early or late is shake: 1, 1, 1, 2 steps at random
        uneven = [1, 1, 1, 2, 1, 1, 2, 1, 1, 1, 1, 1, 2, 1, 2, 1, 1, 1, 1, 1] * 3
        shake, cad = C.shake_of(stepped(uneven, 0.01), ["step"] * len(uneven), 1 / 24)
        self.assertIsNone(cad)
        self.assertGreater(shake["scale"], 0.001)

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
        C = riffsheet_lib.camera
        F = Flat(2)
        start = (1.05, 0.0) + C.center(F.msizes[0])  # the step before: a push in
        st, ag, nb, stuck = C.step(F, 0, start)
        self.assertTrue(stuck)
        self.assertEqual(ag, 0.0)
        self.assertFalse(C.follows(C._row(st, ag, nb, C.center(F.msizes[0]), 16, 16)))


GRID = [[x, y] for y in (0.1, 0.3, 0.5, 0.7, 0.9) for x in (0.1, 0.3, 0.5, 0.7, 0.9)]  # the marked points
FOLLOWUPS = {}  # name -> (record, printout) of the `camera` runs over the third clip


def followups(d):
    """The `camera` runs over the third clip's shots, made once: the caption band left out of C1; the rectangle left
    out of C2, and of C3 for the first second, while it is there; all but the gray band left out of C4."""
    runs = {
        "caption": ("S1", "0,0.09,1,0.23"),
        "selfie": ("S2", "0.2,0.3,0.8,1"),
        "selfie_then": ("S3", f"0.2,0.3,0.8,1@{90 / FPS:.2f}-{119 / FPS:.2f}"),
        "flat": ("S4", "0,0.2,1,1"),
    }
    for name, (shot, box) in runs.items():
        if name not in FOLLOWUPS:
            r = cs("camera", d, "--shot", shot, "--leave-out", box, "--name", name)
            if r.returncode:
                raise RuntimeError(f"camera {name} failed:\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
            with open(os.path.join(d, "look", name + ".json"), encoding="utf-8") as f:
                FOLLOWUPS[name] = (json.load(f), r.stdout)
    return FOLLOWUPS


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
        (mv,) = rec["camera"]["moves"]
        self.assertEqual((mv["kind"], mv["axes"]), ("place", "x"))
        self.assertLessEqual(abs(mv["shift"][0] - content_shift(0, 44, TRUTH3)[0]), PLACE, mv)
        self.assertGreaterEqual(mv["picture"]["with"], 0.7, mv)
        self.assertEqual(rec["left_out"], [{"box": [0.0, 0.09, 1.0, 0.23], "from": None, "to": None}])
        item = riffsheet_lib.ledger.by_id(self.d)["camera:caption"]
        self.assertEqual(item["kind"], "camera")
        values = {v["name"]: v["value"] for v in item["values"]}
        self.assertEqual(values["move 1 pan right"], abs(mv["shift"][0]))
        self.assertNotIn("0.09", item["summary"])  # the boxes are on the printout's first line, not in the item
        self.assertIn("left out 0.00,0.09,1.00,0.23 (all window)", out)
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
            (mv,) = rec["camera"]["moves"]
            want = content_shift(first + 10, first + 30, TRUTH3)
            self.assertLessEqual(abs(mv["shift"][0] - want[0]), PLACE, (name, mv))
            self.assertLessEqual(abs(mv["from"] - (first + 10) / FPS), SECONDS, (name, mv))
            self.assertLessEqual(abs(mv["to"] - (first + 30) / FPS), SECONDS, (name, mv))
            # the marks: the window's first frame's grid, and after the pan where the background's points went
            self.assertEqual(rec["marks"][0]["points"], GRID)
            for (px, py), (gx, gy) in zip(rec["marks"][-1]["points"], GRID):
                self.assertLessEqual(abs(px - (gx + want[0])), 0.01, (name, rec["marks"][-1]))
                self.assertLessEqual(abs(py - gy), 0.01, (name, rec["marks"][-1]))
        self.assertEqual(self.runs["selfie_then"][0]["left_out"][0]["to"], round(119 / FPS, 2))

    def test_a_flat_band_alone_measures_nothing(self):
        # the fit started from a step before cannot steer over a flat band, so no zoom is carried frame after frame
        cam = self.runs["flat"][0]["camera"]
        if cam.get("measured"):
            self.assertEqual(cam["moves"], [], cam)
            self.assertLessEqual(abs(cam["scale"] - 1), 0.001, cam)
        else:
            self.assertIn("follows the picture nowhere", cam["why"])

    def test_the_record_the_sheet_and_the_ledger(self):
        rec, out = self.runs["caption"]
        self.assertEqual(rec["kind"], "camera")
        self.assertEqual((rec["shot"], rec["window"]), ("S1", [0.0, round(44 / FPS, 3)]))
        self.assertEqual(rec["images"][0]["path"], "look/caption.jpg")
        self.assertTrue(os.path.exists(os.path.join(self.d, "look", "caption.jpg")))
        self.assertIn("in a mark: {words|seen:caption}", out)
        with open(os.path.join(self.d, "frames.json"), encoding="utf-8") as fh:
            pts = json.load(fh)["pts"]
        view = riffsheet_lib.details.confirm_views(index(self.d), pts, self.d)["caption"]
        self.assertEqual((view["span"], view["sheet"]), (rec["window"], "camera"))
        regions = cs("build", self.d).stdout.split("TEXT REGIONS read so far (use the name in the judgment file): ")[1]
        self.assertNotIn("caption", regions.splitlines()[0])
        # again under its name: its one item is replaced
        ok(self, cs("camera", self.d, "--shot", "S1", "--leave-out", "0,0.09,1,0.23", "--name", "caption"))
        ids = [it["id"] for it in riffsheet_lib.ledger.load(self.d) if it["id"] == "camera:caption"]
        self.assertEqual(ids, ["camera:caption"])

    def test_refusals(self):
        r = cs("track", self.d, "--from", "0.2", "--to", "1.4")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--box", r.stderr)
        refused(self, cs("camera", self.d, "--from", "1.0", "--to", "2.0"), "crosses the shot change at 1.500 s")
        refused(self, cs("camera", self.d, "--shot", "S1", "--name", "S2"), "--name S2")
        refused(self, cs("camera", self.d, "--shot", "S9"), "--shot S9")
        refused(self, cs("camera", self.d, "--shot", "S1", "--leave-out", "0,0.5,1"), "--leave-out must be")
        refused(self, cs("camera", self.d, "--shot", "S1", "--leave-out", "0,0,1,0.5@2-1"), "@")


class NothingLeftOut(unittest.TestCase):
    """`camera` with nothing left out measures what the scan measures: the same values, the same words."""

    def test_the_same_as_the_scan(self):
        d = scan("camera")
        r = cs("camera", d, "--shot", "S5", "--name", "whole5")
        ok(self, r)
        self.assertIn("nothing left out", r.stdout)
        items = riffsheet_lib.ledger.by_id(d)
        self.assertEqual(items["camera:whole5"]["values"], items["camera:S5"]["values"])
        with open(os.path.join(d, "look", "whole5.json"), encoding="utf-8") as f:
            rec = json.load(f)
        C = riffsheet_lib.camera
        self.assertEqual(C.camera_words(rec["camera"]), C.camera_words(shot_at(index(d), 215)["camera"]))
