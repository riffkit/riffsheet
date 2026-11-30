"""The camera `scan` measures: at each shot change, whether the picture after is the picture before pushed in or
pulled out (a crop of it), the same framing at its own size, or another picture; within each shot, the whole picture's
path, its moves and its shake, and whether the background holds still while the whole picture's fit moves.

Two drawn clips of still textures (each in its own colors) seen through a drawn camera (each frame a crop of a
texture scaled to the frame), so every value is known from how it was drawn. The first:

  P1  0-44    texture A, the wide picture panning: the crop moves 1.2 texture pixels right a frame;
  P2  45-89   texture A, the same moving picture pushed in 1.5x (a crop of it, off center), still panning;
  P3  90-134  texture A, the wide picture again, held: a pull out, then a locked camera;
  P4  135-194 texture B (another picture), a smooth push-in from 1.0 to 1.3 over frames 150-170, held around it;
  P5  195-239 texture C, a pan: the crop moves 108 texture pixels right over frames 205-225;
  P6  240-284 texture D, held by a shaking hand: up to 3 texture pixels and 1% of size of random jitter a frame.

The second (states2, subject_box, make_camera2_clip): an eased push-in shown with a frame dropped in every five, a
slow push-in, a slow pan, a locked camera with something large stepping toward it, the same framing with another
subject and brighter light, two other pictures under one caption, and a split screen with a still pane.

The thresholds these clips check (camera.LINE_MIN, SHAKE, MOVE_MIN, PLACE_ROWS, HOLDS_OVER) also hold on real clips:
on a talking-head video cut from one wide take, every punch-in and punch-out lines up 6 to 15 blocks against 0 for the
picture turned upside down, while the cuts between handheld takes of one object line up 3 at most; at a cut to a new
outfit in one framing, or a jump cut, the parts in place line up in 7 to 14 rows of blocks, at cuts to other pictures
(a caption kept over a punch-in among them) in 4 at most; a locked camera with someone moving in front holds still
in 4 times as many cells as move with the whole-picture fit or more, a split screen with a still pane 1.1 to 1.5 times;
locked shots shake under 0.0003 (0.0007 at most where the background holds still while something in front moves) and
hand-held shots 0.0016 to 0.006."""

import json
import math
import os
import random
import sys
import unittest

from tests import clips
from tests.clips import CLIPS, FPS, H, W, ff, index, scan

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
import riffsheet_lib.camera  # noqa: E402
import riffsheet_lib.coverage  # noqa: E402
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


def shot_at(ix, frame):
    return next(sh for sh in ix["shots"] if sh["frames"][0] <= frame <= sh["frames"][1])


def cut_at(ix, frame):
    return next(e for e in ix["events"] if e["kind"] == "cut" and e["frame"] == frame)


def content_shift(f0, f1):
    """How far the picture's content moves from frame f0 to frame f1, as shares of the frame (right, down)."""
    a, b = TRUTH[f0], TRUTH[f1]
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
        self.assertGreaterEqual(rec["lined_up"], riffsheet_lib.camera.LINE_MIN)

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
        steady = [self.cam(f)["shake"]["place"] for f in (100, 160, 215)]
        cam = self.cam(260)
        self.assertEqual(cam["steady"], "handheld", cam)
        self.assertGreaterEqual(cam["shake"]["place"], riffsheet_lib.camera.SHAKE)
        # the drawn crops sit on whole texture pixels: a pan of 5.4 of them a frame wobbles by up to half of one
        self.assertLess(max(steady), riffsheet_lib.camera.SHAKE / 2, steady)

    def test_summary_line(self):
        d = scan("camera")
        with open(os.path.join(d, "summary.txt"), encoding="utf-8") as f:
            shots = [ln for ln in f.read().splitlines() if ln.startswith((" S", "  S"))]
        self.assertIn("camera locked", shots[2])
        self.assertRegex(shots[3], r"camera smooth \(shake [0-9.]+\); push in 1\.[23]\dx toward 0\.[45]\d,0\.[45]\d")
        self.assertRegex(shots[4], r"pan right 0\.[12]\d")
        self.assertIn("camera handheld", shots[5])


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


class Background(unittest.TestCase):
    """A locked camera is its background holding still, whatever moves in front of it; the same framing is the parts
    of the picture that stay in place lining up, however much of the rest changes."""

    @classmethod
    def setUpClass(cls):
        cls.d = scan("camera2")
        cls.ix = index(cls.d)

    def test_locked_with_something_large_moving_in_front(self):
        cam = shot_at(self.ix, 315)["camera"]
        # the whole-picture fit follows what steps toward the camera: its path drifts past the least move ...
        self.assertGreater(cam["drift"], riffsheet_lib.camera.MOVE_MIN, cam)
        # ... while the background holds still where it was
        self.assertEqual(cam["steady"], "locked", cam)
        self.assertEqual(cam["moves"], [])
        bg = cam["background"]
        self.assertTrue(bg["holds"], bg)
        self.assertGreaterEqual(min(bg["held"]), riffsheet_lib.camera.HOLDS_OVER * max(bg["follows"]), bg)
        self.assertIn("locked (background holds still", riffsheet_lib.camera.camera_words(cam))
        names = [name for _, name, *_ in riffsheet_lib.camera.camera_values(cam)]
        self.assertIn("background stays put", names)
        self.assertNotIn("scale (over 1: larger)", names)  # the whole picture's size is not the camera's

    def test_a_moving_camera_does_not_hold_still(self):
        for f in (45, 135, 225):
            bg = shot_at(self.ix, f)["camera"]["background"]
            self.assertFalse(bg["holds"] or bg["unclear"], (f, bg))

    def test_a_split_screen_with_a_still_pane(self):
        # a third of the picture or more holds still where the whole-picture fit moved it, and less than twice as much
        # as moves with the fit: neither a locked camera nor a moving one is measured, and the moves are the whole
        # picture's
        cam = shot_at(self.ix, 540)["camera"]
        self.assertIsNone(cam["steady"], cam)
        bg = cam["background"]
        self.assertTrue(bg["unclear"] and not bg["holds"], bg)
        self.assertGreaterEqual(max(bg["held"]), riffsheet_lib.camera.HOLDS_SHARE, bg)
        self.assertIn("held still", cam["steady_why"])
        self.assertEqual([mv["kind"] for mv in cam["moves"]], ["place"])
        names = [name for _, name, *_ in riffsheet_lib.camera.camera_values(cam)]
        self.assertIn("held still at check 2", names)

    def test_same_framing_where_much_changes(self):
        # another subject in the box and the light 16 levels brighter: the whole-picture fit does not agree, the
        # background in place does
        rec = cut_at(self.ix, 360)["framing"]
        self.assertTrue(rec["same_framing"], rec)
        self.assertEqual(rec["change"], "same size")
        self.assertLess(rec["agreement"], riffsheet_lib.camera.FIT_FLOOR, rec)
        self.assertGreaterEqual(rec["in_place"]["lined_up"], riffsheet_lib.camera.LINE_MIN, rec)
        for v in rec["offset"]:
            self.assertLessEqual(abs(v), BOX, rec)
        with open(os.path.join(self.d, "summary.txt"), encoding="utf-8") as f:
            text = f.read()
        self.assertRegex(text, r"same framing, same size, \d+ blocks in place while much of the picture changed")

    def test_a_caption_over_two_other_pictures(self):
        # the caption's band lines up in place, in a few rows of blocks: not the same framing
        rec = cut_at(self.ix, 480)["framing"]
        self.assertIs(rec["same_framing"], False, rec)
        self.assertGreaterEqual(rec["in_place"]["lined_up"], riffsheet_lib.camera.LINE_MIN, rec)
        self.assertLess(rec["in_place"]["rows"], riffsheet_lib.camera.PLACE_ROWS, rec)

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

    def test_one_way_and_wobble(self):
        C = riffsheet_lib.camera
        # a path that goes out 0.5, back 0.3, then a step out of less than the turn's size: two one-way pieces, each
        # ending at its farthest point
        P = [(v,) for v in (0.0, 0.1, 0.3, 0.5, 0.45, 0.2, 0.25)]
        self.assertEqual(C.one_way(P, 0.1), [(0, 3), (3, 5)])
        self.assertEqual(C.one_way([(v,) for v in (0.0, 0.2, 0.15, 0.4)], 0.1), [(0, 3)])  # a step back under 0.1
        # in two dimensions a turn to the side is no step back: one piece
        self.assertEqual(C.one_way([(0.0, 0.0), (0.2, 0.0), (0.3, 0.1), (0.3, 0.3)], 0.05), [(0, 3)])
        # a frame dropped in every five: steps of 1, 1, 1, 2 along the path leave it no shake ...
        pos = [0.0]
        for k in range(40):
            pos.append(pos[-1] + (0.002 if k % 4 == 3 else 0.001))
        flat = [0.0] * len(pos)
        for m in range(3, len(pos) - 3):
            for got, want in zip(C.wobble((flat, flat, pos), m, 3), (0.0, 0.0, 0.0)):
                self.assertAlmostEqual(got, want, places=9)
        # ... and a hand's jitter across it does: as far as it strays from the smooth course
        jitter = [0.002 * (-1) ** k for k in range(len(pos))]
        devs = [abs(C.wobble((jitter, flat, pos), m, 3)[0]) for m in range(3, len(pos) - 3)]
        self.assertGreater(min(devs), 0.001)
