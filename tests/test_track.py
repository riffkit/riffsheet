"""`track`: entrances, exits and movements drawn with known values over a moving, textured picture, measured
back, and the camera's push-in and pan measured by `camera` over the same drawn camera. Each clip records where it
drew the element on every frame (its true scale, center and opacity), so every measured value is checked against the
drawing: size within 0.02, place within 0.002 of the frame, length within one frame."""

import json
import os
import random
import sys
import unittest

from tests import clips
from tests.clips import CLIPS, FPS, H, W, cs, ff, index, jpeg_size, ok, refused, scan

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
import riffsheet_lib.constants  # noqa: E402
import riffsheet_lib.coverage  # noqa: E402
import riffsheet_lib.details  # noqa: E402
import riffsheet_lib.ledger  # noqa: E402
import riffsheet_lib.media  # noqa: E402
import riffsheet_lib.sheets  # noqa: E402
import riffsheet_lib.sources  # noqa: E402
import riffsheet_lib.track  # noqa: E402

EW, EH = 160, 80  # the element: a yellow rounded box with dark text
CX, CY = 180, 300  # its center while it holds, in pixels of the 360 x 640 frame
BOX = "0.25,0.40,0.75,0.54"  # a box around it with a margin
LOGO = "0.03,0.03,0.37,0.15"  # a box around a smaller copy that holds through the whole clip
SIZE, PLACE, FRAME = 0.02, 0.002, 1  # the tolerances: of size, of place (fraction of the frame), of length

TRUTH = {}  # clip name -> {frame: drawn state}


def setUpModule():
    clips.setUpModule()
    if "track" not in CLIPS:
        make_track_clips()


def element_png(path):
    font = riffsheet_lib.sheets.font_path()
    fo = f"fontfile={riffsheet_lib.media.fq(font)}:" if font else ""
    rx, ry = EW / 2 - 16, EH / 2 - 16
    ff(
        "-f",
        "lavfi",
        "-i",
        f"color=c=#F5C518:s={EW}x{EH}:d=0.04",
        "-vf",
        f"drawtext={fo}text=NEW:fontsize=44:fontcolor=#202020:x=(w-tw)/2:y=(h-th)/2,format=rgba,"
        f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
        f"a='if(gt(hypot(max(0,abs(X-{(EW - 1) / 2})-{rx}),max(0,abs(Y-{(EH - 1) / 2})-{ry})),16),0,255)'",
        "-frames:v",
        "1",
        path,
    )


def texture_png(path, seed):
    """A busy picture twice the frame's size: blurred cells in two blues."""
    ff(
        "-f",
        "lavfi",
        "-i",
        f"life=s=180x320:ratio=0.45:seed={seed}:mold=0:life_color=#5080E0:death_color=#203040",
        "-vf",
        "trim=end_frame=1,scale=720:1280:flags=bicubic,gblur=sigma=2.5,format=rgb24",
        "-frames:v",
        "1",
        path,
    )


def element_clip(path, el, tex, n, states, still=False):
    """The texture moving 3 px right and 2 px down a frame (or, `still`, standing still) behind the element drawn
    as `states` says (frame -> (scale, dx, dy, opacity) about its held center), and a 100 x 50 copy at x 20, y 30
    on every frame. Returns frame -> the drawn state: scale (mean of the drawn width and height ratios), center
    x, y, opacity. Overlays are drawn in 4:4:4, so an odd place is not rounded to an even one."""
    truth, runs = {}, []
    for f in range(n):
        st = states.get(f)
        if runs and runs[-1][2] == st and runs[-1][1] == f - 1:
            runs[-1][1] = f
        else:
            runs.append([f, f, st])
    move = "x=0:y=0" if still else "x='mod(3*n\\,300)':y='mod(2*n\\,500)'"
    g = [f"[1:v]crop=360:640:{move},setsar=1,format=yuv444p[b0]"]
    k = 0
    for a, b, st in runs:
        if st is None:
            continue
        s, dx, dy, al = st
        w, h = round(EW * s), round(EH * s)
        x, y = round(CX + dx - w / 2), round(CY + dy - h / 2)
        for f in range(a, b + 1):
            truth[f] = {"scale": (w / EW + h / EH) / 2, "x": x + w / 2, "y": y + h / 2, "opacity": al}
        g.append(f"[0:v]scale={w}:{h}:flags=bicubic,format=rgba,colorchannelmixer=aa={al}[e{k}]")
        g.append(f"[b{k}][e{k}]overlay=x={x}:y={y}:format=yuv444:enable='between(n\\,{a}\\,{b})'[b{k + 1}]")
        k += 1
    g.append("[0:v]scale=100:50,format=rgba[lg]")
    g.append(f"[b{k}][lg]overlay=x=20:y=30,format=yuv420p[v]")
    ff(
        "-loop",
        "1",
        "-i",
        el,
        "-loop",
        "1",
        "-framerate",
        str(FPS),
        "-i",
        tex,
        "-filter_complex",
        ";".join(g),
        "-map",
        "[v]",
        "-frames:v",
        str(n),
        "-r",
        str(FPS),
        "-c:v",
        "libx264",
        "-crf",
        "18",
        path,
    )
    return truth


def camera_clip(path, tex, states, tmp, base):
    """The still texture seen through a camera: states[f] = (zoom, x, y offset in texture pixels); each frame
    crops (base * 360 / zoom) x (base * 640 / zoom) about the offset center and scales it to the frame. Returns
    frame -> the drawn zoom and the crop's center in texture pixels, with texture pixels per frame pixel."""
    os.makedirs(tmp)
    uniq = sorted(set(states.values()))

    def crop(st):
        z, ox, oy = st
        cw, ch = round(base * W / z / 2) * 2, round(base * H / z / 2) * 2
        return cw, ch, round((2 * W - cw) / 2 + ox), round((2 * H - ch) / 2 + oy)

    g = [f"[0:v]split={len(uniq)}" + "".join(f"[u{k}]" for k in range(len(uniq)))]
    outs = []
    for k, st in enumerate(uniq):
        cw, ch, x, y = crop(st)
        g.append(f"[u{k}]crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,setsar=1[o{k}]")
        outs += ["-map", f"[o{k}]", "-frames:v", "1", os.path.join(tmp, f"u{k}.png")]
    ff("-i", tex, "-filter_complex", ";".join(g), *outs)
    truth = {}
    for f, st in states.items():
        os.link(os.path.join(tmp, f"u{uniq.index(st)}.png"), os.path.join(tmp, f"f{f:04d}.png"))
        cw, ch, x, y = crop(st)
        truth[f] = {"zoom": (base * W / cw + base * H / ch) / 2, "cx": x + cw / 2, "cy": y + ch / 2, "per": cw / W}
    ff(
        "-framerate",
        str(FPS),
        "-i",
        os.path.join(tmp, "f%04d.png"),
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        path,
    )
    return truth


# Where each movement of the element clip lies, in frames (30 fps): every one starts from nothing on screen
# and settles at scale 1 in its held place.
POP1 = 10  # frame 10 at 0.7, then held from 11 to 29
POP6 = 40  # 0.6 0.85 1.02 1.1 1.06 1.02 on frames 40-45 (an overshoot past 1.1), held from 46 to 59
RISE = 70  # 64 42 25 13 5 2 px below its place on 70-75 (0.1 of the frame's height), held from 76 to 89
SLIDE = 100  # from 108 px left of its place (0.3 of the frame's width) in 8 even steps, held from 108 to 119
FADE0 = 130  # opacity 0, 1/8 ... 7/8 on 130-137 (a fade from nothing), held from 138 to 149
FADE4 = 160  # opacity 0.4 rising evenly to 1 over 160-167, held from 168 to 179, then shrinking:
SHRINK = 180  # 0.88 0.75 0.62 0.5 on 180-183, gone from 184
GROW = 195  # 1/7, 2/7 ... 6/7 of its size on 195-200 (a grow from nothing), held from 201 to 219


def make_track_clips():
    work = os.path.join(clips.WORK, "track")
    os.makedirs(work)
    el, tex, tex2 = (os.path.join(work, f) for f in ("element.png", "texture.png", "texture2.png"))
    element_png(el)
    texture_png(tex, 5)
    texture_png(tex2, 11)
    S = {POP1: (0.7, 0, 0, 1.0)}
    S.update({f: (1.0, 0, 0, 1.0) for f in range(POP1 + 1, 30)})
    S.update({POP6 + i: (s, 0, 0, 1.0) for i, s in enumerate([0.6, 0.85, 1.02, 1.1, 1.06, 1.02])})
    S.update({f: (1.0, 0, 0, 1.0) for f in range(POP6 + 6, 60)})
    S.update({RISE + i: (1.0, 0, dy, 1.0) for i, dy in enumerate([64, 42, 25, 13, 5, 2])})
    S.update({f: (1.0, 0, 0, 1.0) for f in range(RISE + 6, 90)})
    S.update({SLIDE + i: (1.0, round(-108 + 13.5 * i), 0, 1.0) for i in range(8)})
    S.update({f: (1.0, 0, 0, 1.0) for f in range(SLIDE + 8, 120)})
    S.update({FADE0 + i: (1.0, 0, 0, round(i / 8, 3)) for i in range(8)})
    S.update({f: (1.0, 0, 0, 1.0) for f in range(FADE0 + 8, 150)})
    S.update({FADE4 + i: (1.0, 0, 0, round(0.4 + 0.6 * i / 8, 3)) for i in range(8)})
    S.update({f: (1.0, 0, 0, 1.0) for f in range(FADE4 + 8, 180)})
    S.update({SHRINK + i: (s, 0, 0, 1.0) for i, s in enumerate([0.88, 0.75, 0.62, 0.5])})
    S.update({GROW + i: (round((i + 1) / 7, 4), 0, 0, 1.0) for i in range(6)})
    S.update({f: (1.0, 0, 0, 1.0) for f in range(GROW + 6, 220)})
    CLIPS["track"] = os.path.join(work, "element clip.mp4")
    TRUTH["track"] = element_clip(CLIPS["track"], el, tex, 220, S)
    # the 1-frame pop from 0.7 again, over the texture standing still
    still = {POP1: (0.7, 0, 0, 1.0)}
    still.update({f: (1.0, 0, 0, 1.0) for f in range(POP1 + 1, 30)})
    CLIPS["track_still"] = os.path.join(work, "still clip.mp4")
    TRUTH["track_still"] = element_clip(CLIPS["track_still"], el, tex, 40, still, still=True)
    # a push-in from 1.0 to 1.2 in 12 even steps (frames 15-26), held before and after
    Z = {f: (1.0, 0, 0) for f in range(15)}
    Z.update({14 + k: (round(1 + 0.2 * k / 12, 4), 0, 0) for k in range(1, 13)})
    Z.update({f: (1.2, 0, 0) for f in range(27, 45)})
    CLIPS["track_zoom"] = os.path.join(work, "zoom clip.mp4")
    TRUTH["track_zoom"] = camera_clip(CLIPS["track_zoom"], tex2, Z, os.path.join(work, "zoom"), 2)
    # a pan right by 108 px and up by 40 px of the frame in 10 even steps (frames 15-24), held before and after
    P = {f: (1.0, -60, 0) for f in range(15)}
    P.update({14 + k: (1.0, -60 + round(108 * k / 10), round(-40 * k / 10)) for k in range(1, 11)})
    P.update({f: (1.0, 48, -40) for f in range(25, 45)})
    CLIPS["track_pan"] = os.path.join(work, "pan clip.mp4")
    TRUTH["track_pan"] = camera_clip(CLIPS["track_pan"], tex2, P, os.path.join(work, "pan"), 1)
    CLIPS["track_wobble"] = os.path.join(work, "wobble clip.mp4")
    TRUTH["track_wobble"] = camera_clip(CLIPS["track_wobble"], tex2, wobble_states(), os.path.join(work, "wobble"), 1)


def wobble_states():
    """A camera that wobbles, then pans: 4 frames held, then 3 frames moving 4 to 6 px sideways and 2 to 5 px up or
    down (about 0.015 of the frame, each way at random), 12 times over frames 0-83; then a pan of 72 px (0.2 of the
    frame's width) over frames 84-93; held to frame 119."""
    rnd = random.Random(3)
    S, x, y, f = {}, 0, 0, 0
    while f < 84:
        for _ in range(4):
            S[f], f = (1.0, x, y), f + 1
        dx, dy = rnd.choice((-1, 1)) * rnd.randint(4, 6), rnd.choice((-1, 1)) * rnd.randint(2, 5)
        for k in range(1, 4):
            S[f], f = (1.0, round(x + dx * k / 3), round(y + dy * k / 3)), f + 1
        x, y = x + dx, y + dy
    for k in range(1, 11):
        S[f], f = (1.0, x + round(72 * k / 10), y), f + 1
    while f < 120:
        S[f], f = (1.0, x + 72, y), f + 1
    return S


def track(test, clip, name, start, end, *extra):
    d = scan(clip)
    r = cs("track", d, "--from", start, "--to", end, "--name", name, *extra)
    ok(test, r)
    with open(os.path.join(d, "look", name + ".json"), encoding="utf-8") as f:
        return json.load(f), r.stdout, d


class ElementEntrances(unittest.TestCase):
    """The element's entrances and its exit, each in a window from before it comes to after it holds."""

    def measure(self, name, first, last):
        rec, self.out, d = track(self, "track", name, first / FPS - 0.15, last / FPS - 0.05, "--box", BOX)
        return rec

    def check_frames(self, rec):
        """Every frame where the element is found: scale and place against the drawing, relative to the
        reference frame, and opacity where it is drawn at full size (smaller, it reads up to 0.1 faint); and every
        frame it is drawn at full opacity and at least 0.5 of its size is found."""
        truth = TRUTH["track"]
        ref = truth[rec["ref_frame"]]
        errs = {"scale": 0.0, "dx": 0.0, "dy": 0.0, "opacity": 0.0}
        for row in rec["frames"]:
            t = truth.get(row["n"])
            if row["scale"] is None:
                self.assertFalse(t and t["opacity"] == 1.0 and t["scale"] >= 0.5, f"#{row['n']} not found: {t}")
                continue
            self.assertIsNotNone(t, f"found on #{row['n']}, where nothing is drawn")
            errs["scale"] = max(errs["scale"], abs(row["scale"] - t["scale"] / ref["scale"]))
            errs["dx"] = max(errs["dx"], abs(row["dx"] - (t["x"] - ref["x"]) / W))
            errs["dy"] = max(errs["dy"], abs(row["dy"] - (t["y"] - ref["y"]) / H))
            if t["scale"] == 1.0:
                errs["opacity"] = max(errs["opacity"], abs(row["opacity"] - t["opacity"]))
        self.assertLessEqual(errs["scale"], SIZE, errs)
        self.assertLessEqual(max(errs["dx"], errs["dy"]), PLACE, errs)
        self.assertLessEqual(errs["opacity"], 0.05, errs)
        return errs

    def enter(self, rec, first, held):
        """The entrance keys, with their length checked against the drawing: from `first` to `held`."""
        self.assertIn("enter", rec, rec["unresolved"])
        e = rec["enter"]
        self.assertEqual(set(e), {f"enter_{k}" for k in ("style", "dx", "dy", "scale", "opacity", "dur", "ease")}, e)
        self.assertLessEqual(abs(e["enter_dur"] * FPS - (held - first)), FRAME, e)
        self.assertEqual(len(e["enter_ease"]), 4)
        return e

    def test_pop_in_one_frame(self):
        rec = self.measure("pop1", POP1, 30)
        self.check_frames(rec)
        e = self.enter(rec, POP1, POP1 + 1)
        self.assertEqual(e["enter_style"], "pop")
        self.assertLessEqual(abs(e["enter_scale"] - 0.7), SIZE, e)
        self.assertLessEqual(max(abs(e["enter_dx"]), abs(e["enter_dy"])), PLACE, e)
        self.assertGreaterEqual(e["enter_opacity"], 0.9, e)
        self.assertEqual(e["enter_ease"], [0.0, 0.0, 1.0, 1.0], "a 1-frame entrance has no curve")
        self.assertEqual(rec["unresolved"], [])
        kinds = [s["kind"] for s in rec["segments"]]
        self.assertEqual(kinds, ["absent", "enter", "hold"])
        # printed with the units a measured statement writes them with: a scale with x, a time with s
        self.assertIn(f"enter_scale {e['enter_scale']}x, ", self.out)
        self.assertIn(f"enter_dur {e['enter_dur']} s, ", self.out)

    def test_pop_with_overshoot(self):
        rec = self.measure("pop6", POP6, 60)
        self.check_frames(rec)
        e = self.enter(rec, POP6, POP6 + 6)
        self.assertEqual(e["enter_style"], "pop")
        self.assertLessEqual(abs(e["enter_scale"] - 0.6), SIZE, e)
        seg = next(s for s in rec["segments"] if s["kind"] == "enter")
        self.assertLessEqual(abs(seg["overshoot"]["scale"] - 0.1), SIZE, seg)  # it reaches 1.1 on its way to 1
        x1, y1, x2, y2 = e["enter_ease"]
        self.assertTrue(0 <= x1 <= 1 and 0 <= x2 <= 1, e)
        self.assertGreater(max(y1, y2), 1.0, "a curve that overshoots goes past 1")

    def test_rise(self):
        rec = self.measure("rise", RISE, 90)
        self.check_frames(rec)
        e = self.enter(rec, RISE, RISE + 6)
        self.assertEqual(e["enter_style"], "rise")
        self.assertLessEqual(abs(e["enter_dy"] - 64 / H), PLACE, e)  # it starts 0.1 of the height lower
        self.assertLessEqual(abs(e["enter_dx"]), PLACE, e)
        self.assertLessEqual(abs(e["enter_scale"] - 1), SIZE, e)

    def test_slide_from_the_side(self):
        rec = self.measure("slide", SLIDE, 120)
        self.check_frames(rec)
        e = self.enter(rec, SLIDE, SLIDE + 8)
        self.assertEqual(e["enter_style"], "rise")  # a change of place: the style a caption takes for it
        self.assertLessEqual(abs(e["enter_dx"] + 108 / W), PLACE, e)
        self.assertLessEqual(abs(e["enter_dy"]), PLACE, e)
        self.assertEqual(e["enter_ease"], [0.0, 0.0, 1.0, 1.0], "even steps are a straight line")

    def test_fade_from_nothing_is_unresolved(self):
        rec = self.measure("fade0", FADE0, 150)
        self.check_frames(rec)
        self.assertNotIn("enter", rec)
        self.assertTrue(rec["unresolved"], "a fade from nothing begins where nothing can be seen")
        u = rec["unresolved"][0]
        self.assertIn("fade in from nothing", u["why"])
        self.assertLessEqual(FADE0 / FPS - 1e-6, u["to"])
        self.assertLessEqual(u["to"], (FADE0 + 8) / FPS)
        seg = next(s for s in rec["segments"] if s["kind"] == "enter")
        self.assertEqual(round(seg["to"] * FPS), FADE0 + 8, seg)  # where it holds is measured all the same

    def test_fade_from_part_way(self):
        rec = self.measure("fade4", FADE4, 179)
        self.check_frames(rec)
        e = self.enter(rec, FADE4, FADE4 + 8)
        self.assertEqual(e["enter_style"], "fade")
        self.assertLessEqual(abs(e["enter_opacity"] - 0.4), 0.05, e)
        self.assertLessEqual(abs(e["enter_scale"] - 1), SIZE, e)

    def test_shrinking_exit(self):
        rec, out, d = track(self, "track", "shrink", f"{(FADE4 + 10) / FPS - 0.01}", f"{192 / FPS}", "--box", BOX)
        self.check_frames(rec)
        self.assertNotIn("enter", rec)
        x = rec["exit"]
        self.assertEqual(set(x), {f"exit_{k}" for k in ("style", "dx", "dy", "scale", "opacity", "dur", "ease")})
        self.assertEqual(x["exit_style"], "pop")
        self.assertLessEqual(abs(x["exit_scale"] - 0.5), SIZE, x)
        self.assertLessEqual(abs(x["exit_dur"] * FPS - 4), FRAME, x)
        self.assertEqual([s["kind"] for s in rec["segments"]], ["hold", "exit", "absent"])

    def test_grow_from_nothing_is_unresolved(self):
        rec = self.measure("grow", GROW, 220)
        self.check_frames(rec)
        self.assertNotIn("enter", rec)
        self.assertTrue(rec["unresolved"], "a grow from nothing begins smaller than anything that can be found")
        self.assertIn("grow from nothing", rec["unresolved"][0]["why"])

    def test_pop_over_a_still_picture(self):
        """Over a picture that stands still, the region's own pixels are those that differ where it is gone."""
        for name, extra in (("still", ()), ("still_ref", ("--ref", "0.6"))):
            rec, out, d = track(self, "track_still", name, f"{POP1 / FPS - 0.15}", "0.95", "--box", BOX, *extra)
            e = rec["enter"]
            self.assertLessEqual(abs(e["enter_scale"] - 0.7), SIZE, e)
            self.assertLessEqual(abs(e["enter_dur"] * FPS - 1), FRAME, e)
            b = rec["element_box"]  # the card is drawn at x 100-260, y 260-340
            for got, want in zip(b, ((CX - EW / 2) / W, (CY - EH / 2) / H, (CX + EW / 2) / W, (CY + EH / 2) / H)):
                self.assertLessEqual(abs(got - want), 0.02, b)

    def test_no_entrance(self):
        rec, out, d = track(self, "track", "logo", "1.0", "2.5", "--box", LOGO)
        self.assertNotIn("enter", rec)
        self.assertNotIn("exit", rec)
        self.assertEqual([s["kind"] for s in rec["segments"]], ["hold"])
        self.assertEqual(rec["unresolved"], [])
        self.assertTrue(all(row["scale"] is not None for row in rec["frames"]))
        b = rec["element_box"]  # the copy is drawn at x 20-120, y 30-80
        for got, want in zip(b, (20 / W, 30 / H, 120 / W, 80 / H)):
            self.assertLessEqual(abs(got - want), 0.02, b)


class CameraMoves(unittest.TestCase):
    """The camera, which `track` no longer follows: `camera` over a window of a push-in and of a pan over a still
    picture, each in even steps, to the camera tests' place tolerance (a hundredth of the frame: the camera is measured
    on a picture 96 pixels across)."""

    PLACE = 0.01

    def camera(self, clip, name):
        d = scan(clip)
        r = cs("camera", d, "--from", "0.2", "--to", "1.4", "--name", name)
        ok(self, r)
        with open(os.path.join(d, "look", name + ".json"), encoding="utf-8") as f:
            (shot,) = json.load(f)["shots"]
        cam = shot["camera"]
        self.assertEqual(len(cam["moves"]), 1, cam["moves"])
        return cam, cam["moves"][0]

    def test_push_in(self):
        # 1.0 to 1.2 in 12 even steps, frames 14 to 26
        cam, m = self.camera("track_zoom", "push")
        self.assertEqual(cam["unresolved"], [])
        truth = TRUTH["track_zoom"]
        self.assertEqual(m["kind"], "zoom")
        self.assertLessEqual(abs(m["scale"] - truth[26]["zoom"] / truth[14]["zoom"]), SIZE, m)
        self.assertLessEqual(abs(m["to"] - m["from"] - 12 / FPS), 2 * FRAME / FPS, m)

    def test_pan(self):
        # 108 px right and 40 up in 10 even steps from rest (frames 14 to 24): the frame-to-frame fit does not catch
        # a move that starts at full speed, so its first frames are unresolved, with why; the rest is measured as
        # drawn (a limit TOOL.md lists)
        cam, m = self.camera("track_pan", "pan")
        u = cam["unresolved"][0]
        self.assertLessEqual(u["from"], 15 / FPS, cam["unresolved"])
        self.assertIn("does not follow the picture", u["why"])
        truth = TRUTH["track_pan"]
        f0, f1 = round(m["from"] * FPS), round(m["to"] * FPS)
        self.assertGreaterEqual(f0, round(u["to"] * FPS), (u, m))
        # the picture moves against the camera: the camera goes right and up, its content left and down
        want_dx = -(truth[f1]["cx"] - truth[f0]["cx"]) / truth[f0]["per"] / W
        want_dy = -(truth[f1]["cy"] - truth[f0]["cy"]) / truth[f0]["per"] / H
        self.assertEqual((m["kind"], m["axes"]), ("place", "xy"))
        self.assertLessEqual(abs(m["shift"][0] - want_dx), self.PLACE, m)
        self.assertLessEqual(abs(m["shift"][1] - want_dy), self.PLACE, m)


class TrackRecords(unittest.TestCase):
    """What `track` writes besides its measurements: the ledger items, the follow-up record, the evidence."""

    def test_ledger_items_replace_their_own(self):
        rec, out, d = track(self, "track", "ledgered", f"{POP6 / FPS - 0.15}", f"{60 / FPS - 0.05}", "--box", BOX)
        ids = [it["id"] for it in riffsheet_lib.ledger.load(d) if it["id"].startswith("move:ledgered:")]
        self.assertEqual(ids, ["move:ledgered:1"])
        item = riffsheet_lib.ledger.by_id(d)["move:ledgered:1"]
        self.assertEqual(item["kind"], "move")
        self.assertEqual(item["time"], [round(POP6 / FPS, 3), round((POP6 + 6) / FPS, 3)])
        self.assertIn("enter", item["summary"])
        # its numbers, for a statement citing it as measured: the steps, the length, its start and end, its overshoot,
        # its fitted ease and the entrance's keys, the offsets also as amounts named by their direction
        keys = {k: v for k, v in rec["enter"].items() if k not in ("enter_style", "enter_ease")}
        dx, dy = keys["enter_dx"], keys["enter_dy"]
        keys[f"enter: starts {'right of' if dx >= 0 else 'left of'} where it holds"] = abs(dx)
        keys[f"enter: starts {'below' if dy >= 0 else 'above'} where it holds"] = abs(dy)
        seg = next(s for s in rec["segments"] if s.get("id"))
        values = {v["name"]: v["value"] for v in item["values"]}
        self.assertEqual(
            {k: values.get(k) for k in ("frames", "duration", *keys)},
            {"frames": seg["frames"], "duration": round(seg["to"] - seg["from"], 3), **keys},
        )
        self.assertEqual(
            (values["scale at start"], values["scale at end"]), (seg["start"]["scale"], seg["end"]["scale"])
        )
        self.assertEqual(values["overshoot scale"], seg["overshoot"]["scale"])  # it reaches 1.1 on its way to 1
        self.assertEqual([values[f"ease {k}"] for k in ("x1", "y1", "x2", "y2")], seg["ease"])
        self.assertEqual(seg["id"], "move:ledgered:1")
        self.assertIn("move:ledgered:1", out)
        # the same name again: its items are replaced, not added
        track(self, "track", "ledgered", f"{POP6 / FPS - 0.15}", f"{60 / FPS - 0.05}", "--box", BOX)
        ids = [it["id"] for it in riffsheet_lib.ledger.load(d) if it["id"].startswith("move:ledgered:")]
        self.assertEqual(ids, ["move:ledgered:1"])

    def test_every_number_an_item_prints_is_one_of_its_values(self):
        """Each item's summary (the line `track` prints for it), written into a measured statement as printed, agrees
        number by number with the item's values: every entrance and exit by its start and end, also those after the
        first, which carry no enter_* or exit_* keys; an overshoot and a fitted ease by their own values; a run of
        small movements by its count and its largest movement."""
        runs = (("track", "every", "0.2", "7.3", "--box", BOX),
                ("track_wobble", "every_wobble", "0", "3.95", "--box", "0.2,0.2,0.6,0.6"))  # fmt: skip
        seen = []
        for clip, name, start, end, *extra in runs:
            rec, out, d = track(self, clip, name, start, end, *extra)
            items = {it["id"]: it for it in riffsheet_lib.ledger.load(d) if it["id"].startswith(f"move:{name}:")}
            src = riffsheet_lib.sources.Sources(
                d,
                {},
                items,
                lambda it, d=d: riffsheet_lib.coverage.item_values(d, it, None, []),
                {},
                {},
                False,
                1 / FPS,
            )
            for iid, it in items.items():
                words = it["summary"].split(": ", 1)[1]
                self.assertIn(words.split("; partly unresolved")[0], out)  # as printed
                src.take("{" + words + "|measured:" + iid + "}", it["time"], "here", [])
                m = src.marks[-1]
                self.assertEqual(m["checks"]["numbers agree"]["state"], "passed", (it["summary"], m["checks"]))
                seen.append(words)
        kinds = [
            k for k in ("enter", "exit", "move", "small movements", "overshoot", "ease [") if any(k in w for w in seen)
        ]
        self.assertEqual(len(kinds), 6, seen)
        self.assertGreater(sum("enter," in w for w in seen), 1, seen)  # entrances after the first

    def test_record_and_evidence(self):
        rec, out, d = track(self, "track", "evidence", f"{POP1 / FPS - 0.15}", f"{30 / FPS - 0.05}", "--box", BOX)
        self.assertEqual(rec["kind"], "track")
        for k in ("box", "ref_frame", "fps", "frames", "segments", "unresolved"):
            self.assertIn(k, rec)
        self.assertAlmostEqual(rec["fps"], FPS, places=1)
        row = rec["frames"][0]
        self.assertEqual(
            set(row), {"n", "t", "present", "dx", "dy", "scale", "rot", "opacity", "color", "residual"}, row
        )
        held = next(r for r in rec["frames"] if r["n"] == rec["ref_frame"])
        r, g, b = (int(held["color"][i : i + 2], 16) for i in (1, 3, 5))
        self.assertTrue(r > 150 and g > 120 and b < 100, held["color"])  # yellow with dark text
        for s in rec["segments"]:
            self.assertEqual(set(s) - {"id"}, {"kind", "from", "to", "frames", "start", "end", "overshoot", "ease"})
        self.assertEqual(len(rec["images"]), 1)
        w, h = jpeg_size(os.path.join(d, rec["images"][0]["path"]))
        self.assertLessEqual(max(w, h), riffsheet_lib.constants.MAX_SIDE)
        self.assertLessEqual(w * h, riffsheet_lib.constants.MAX_PIXELS)
        f = [x for x in index(d)["followups"] if x["cmd"] == "track" and x["json"] == "look/evidence.json"]
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0]["frames"], [rec["ref_frame"]])
        self.assertIn("look/evidence.jpg", out)
        # the evidence sheet is a view a seen: mark can cite, showing the window; the record is no text region
        self.assertIn("in a mark: {words|seen:evidence}", out)
        idx = index(d)
        with open(os.path.join(d, "frames.json"), encoding="utf-8") as fh:
            pts = json.load(fh)["pts"]
        view = riffsheet_lib.details.confirm_views(idx, pts, d)["evidence"]
        self.assertEqual((view["span"], view["sheet"]), (rec["window"], "track"))
        regions = cs("build", d).stdout.split("TEXT REGIONS read so far (use the name in the judgment file): ")[1]
        self.assertNotIn("evidence", regions.splitlines()[0])

    def test_a_name_another_command_wrote_under_is_refused(self):
        """A name is one command's: `track` under a text region's name would replace the region file `build` reads
        (and `text` under a track's name its record), so each refuses it and writes nothing; the same command
        again under its own name replaces its own files."""
        d = scan("track")
        r = cs("text", d, "--box", LOGO, "--from", "0.5", "--to", "1.5", "--name", "logo_text")
        ok(self, r)
        with open(os.path.join(d, "look", "logo_text.json"), encoding="utf-8") as fh:
            region = fh.read()
        r = cs("track", d, "--box", LOGO, "--from", "0.5", "--to", "1.5", "--name", "logo_text")
        refused(self, r, "--name logo_text: `text` already wrote look/logo_text")
        with open(os.path.join(d, "look", "logo_text.json"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), region)
        self.assertFalse(any(it["id"].startswith("move:logo_text:") for it in riffsheet_lib.ledger.load(d)))
        track(self, "track", "logo_track", "1.0", "1.5", "--box", LOGO)
        for cmd, extra in (("text", ("--box", LOGO)), ("element", ("--box", LOGO, "--at", "1.2"))):
            r = cs(cmd, d, *extra, "--name", "logo_track")
            refused(self, r, "--name logo_track: `track` already wrote look/logo_track")
        refused(self, cs("zoom", d, "--at", "1.0", "--name", "logo_track"), "`track` already wrote")
        refused(self, cs("frames", d, "--from", "1", "--to", "1.2", "--name", "logo_text"), "`text` already wrote")
        track(self, "track", "logo_track", "1.0", "1.5", "--box", LOGO)  # its own name: replaced

    def test_small_movements_in_a_row_are_one_item(self):
        """A wobbling camera: each small movement (under 0.02 of the frame) is in the record, but the run of them is
        one ledger item, printed once; the pan after it is an item of its own."""
        rec, out, d = track(self, "track_wobble", "wobble", "0", "3.95", "--box", "0.2,0.2,0.6,0.6")
        items = [it for it in riffsheet_lib.ledger.load(d) if it["id"].startswith("move:wobble:")]
        self.assertEqual([it["id"] for it in items], ["move:wobble:1", "move:wobble:2"])
        run = [s for s in rec["segments"] if s.get("id") == "move:wobble:1"]
        self.assertGreaterEqual(len(run), riffsheet_lib.track.SMALL_RUN)
        values = {v["name"]: v["value"] for v in items[0]["values"]}
        self.assertEqual(values["movements"], len(run))
        self.assertLess(values["largest movement"], riffsheet_lib.track.SMALL_MOVE)
        self.assertEqual(items[0]["time"], [run[0]["from"], run[-1]["to"]])
        self.assertIn(f"{len(run)} small movements in a row", items[0]["summary"])
        self.assertEqual(out.count("move:wobble:1"), 1)
        pan = next(s for s in rec["segments"] if s.get("id") == "move:wobble:2")  # with the last wobble before it
        self.assertLessEqual(abs(pan["end"]["dx"] - pan["start"]["dx"] + 72 / W), 0.02, pan)
        self.assertLessEqual(len(rec["images"]), riffsheet_lib.track.SHEET_MAX_PAGES)

    def test_the_evidence_sheet_is_capped_with_a_note(self):
        """Over a box, cells are large: the sheet holds SHEET_MAX_PAGES pages at most, and says what it left out."""
        rec, out, d = track(self, "track_wobble", "wobble_box", "0", "3.95", "--box", "0.2,0.2,0.6,0.6")
        self.assertEqual(len(rec["images"]), riffsheet_lib.track.SHEET_MAX_PAGES)
        self.assertRegex(rec["sheet_note"], r"^the sheet shows \d+ of the \d+ frames its 2 movements")
        self.assertIn("SHEET: " + rec["sheet_note"], out)

    def test_the_sheet_note_says_which_ends_it_kept(self):
        """Capped, the sheet thins its frames over the whole window, which can drop some items' end frames: the
        note says of how many items it shows the first and last frames, never "each" when it does not."""
        T = riffsheet_lib.track
        n, k = 120, 6  # six movements of 20 frames each
        rec = {
            "name": "fake",
            "frames": [{"t": round(i / FPS, 3)} for i in range(n)],
            "unresolved": [],
            "segments": [
                {"kind": "move", "id": f"move:fake:{j + 1}", "from": round(20 * j / FPS, 3),
                 "to": round((20 * j + 19) / FPS, 3)}
                for j in range(k)
            ],
        }  # fmt: skip

        class Tr:
            pass

        tr = Tr()
        tr.n, tr.ref = n, 0
        for cap in (13, 7):
            idx, note = T.sheet_frames(rec, tr, cap)
            self.assertLessEqual(len(idx), cap)
            ends = sum(1 for j in range(k) if 20 * j in idx and 20 * j + 19 in idx)
            if ends == k:
                self.assertIn("the first and last of each", note)
            else:
                self.assertNotIn("of each", note)
                self.assertIn(f"the first and last of {ends} of the {k}", note)
        self.assertLess(ends, k)  # cap 7 cannot hold every item's ends

    def test_which_movements_are_items(self):
        """A movement that changes nothing past the record's tolerance is no item; fewer than SMALL_RUN small ones
        in a row stay items each; a change is one."""
        held = {"dx": 0.0, "dy": 0.0, "scale": 1.0, "rot": 0.0, "opacity": 1.0}

        def move(t, dx):
            return {"kind": "move", "from": t, "to": t + 0.1, "frames": 3, "start": held, "end": dict(held, dx=dx)}

        segs = [move(0.0, 0.001), {"kind": "hold", "from": 0.1, "to": 0.3}, move(0.3, 0.01), move(0.4, 0.01),
                {"kind": "absent", "from": 0.5, "to": 0.6}, move(0.6, 0.01), move(0.7, 0.01), move(0.8, 0.01),
                {"kind": "change", "from": 0.9, "to": 1.0}]  # fmt: skip
        groups = riffsheet_lib.track.item_groups(segs)
        self.assertEqual([[s["from"] for s in g] for g in groups], [[0.3], [0.4], [0.6, 0.7, 0.8], [0.9]])

    def test_reference_given(self):
        rec, out, d = track(
            self, "track", "given", f"{POP1 / FPS - 0.15}", f"{30 / FPS - 0.05}", "--box", BOX, "--ref", "0.5"
        )
        self.assertEqual(rec["ref_frame"], 15)
        self.assertIn("given", out)

    def test_refusals(self):
        d = scan("track")
        refused(self, cs("track", d, "--from", "2", "--to", "1", "--box", BOX), "--to must be later than --from")
        refused(self, cs("track", d, "--from", "1", "--to", "1.04", "--box", BOX), "fewer than 3 frames")
        refused(self, cs("track", d, "--from", "1", "--to", "2", "--box", BOX, "--ref", "3"), "--ref")
        refused(self, cs("track", d, "--from", "1", "--to", "2", "--box", BOX, "--name", "a/b"), "--name")
        r = cs("track", d, "--from", "1", "--to", "2")  # the region is required: the camera is `camera`'s
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--box", r.stderr)

    def test_ease_fit(self):
        fit = riffsheet_lib.track.fit_ease
        ts = [k / 10 for k in range(1, 10)]
        self.assertEqual(fit(ts, ts), [0.0, 0.0, 1.0, 1.0])
        y = riffsheet_lib.track.bezier_y
        u = riffsheet_lib.track._bezier_u
        curve = (0.25, 0.1, 0.25, 1.0)  # CSS `ease`
        ps = [y(u(t, curve[0], curve[2]), curve[1], curve[3]) for t in ts]
        got = fit(ts, ps)
        for t in ts:
            self.assertAlmostEqual(y(u(t, got[0], got[2]), got[1], got[3]), y(u(t, 0.25, 0.25), 0.1, 1.0), delta=0.02)


if __name__ == "__main__":
    unittest.main()
