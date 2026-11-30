"""The camera `scan` measures: at each shot change, whether the picture after is the picture before pushed in or
pulled out (a crop of it) or another picture; within each shot, the whole picture's path, its moves and its shake.

One drawn clip, six parts of still textures (four, each in its own colors) seen through a drawn camera (each frame
a crop of a texture scaled to the frame), so every value is known from how it was drawn:

  P1  0-44    texture A, the wide picture panning: the crop moves 1.2 texture pixels right a frame;
  P2  45-89   texture A, the same moving picture pushed in 1.5x (a crop of it, off center), still panning;
  P3  90-134  texture A, the wide picture again, held: a pull out, then a locked camera;
  P4  135-194 texture B (another picture), a smooth push-in from 1.0 to 1.3 over frames 150-170, held around it;
  P5  195-239 texture C, a pan: the crop moves 108 texture pixels right over frames 205-225;
  P6  240-284 texture D, held by a shaking hand: up to 3 texture pixels and 1% of size of random jitter a frame.

The thresholds these clips check (camera.LINE_MIN, SHAKE, MOVE_SPEED, MOVE_MIN) also hold on real clips: on a
talking-head video cut from one wide take, every punch-in and punch-out lines up 6 to 15 blocks against 0 for the
picture turned upside down, while the cuts between handheld takes of one object line up 3 at most; locked shots
shake under 0.0003 and hand-held running or walking shots 0.0015 to 0.007."""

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
