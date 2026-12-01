"""Drawn layers with known answers: captions shown a word at a time over a still picture (with entrance animations, a
word shown for one frame and blank frames between words) and over a moving picture, a caption built up word by word,
a caption that stays over a picture with a moving part or with parts that change in steps, a word that pops in while
another part of the box keeps changing, captions that fade in and out, an element that fades out (at 30 and 60 fps)
and a band that wipes in."""

import json
import os
import random
import sys
import unittest

from tests import clips
from tests.clips import cs, ff, ok
from tests.test_measure import FramesGiven

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
import riffsheet_lib.media  # noqa: E402
import riffsheet_lib.sheets  # noqa: E402
import riffsheet_lib.text  # noqa: E402


def setUpModule():
    clips.setUpModule()


def glyph(code, scale):
    """A character as a set of (x, y) cells: a 5x7 pattern of its own, drawn `scale` times as large."""
    rng = random.Random(code)
    bits = [(x, y) for y in range(7) for x in range(5) if rng.random() < 0.55 or x == 0]
    size = max(1, round(2 * scale))
    return {(x * size + i, y * size + j) for x, y in bits for i in range(size) for j in range(size)}


def word_pixels(codes, scale, cx, cy):
    """A word's fill pixels, centered on (cx, cy): its characters side by side, a cell apart."""
    size = max(1, round(2 * scale))
    cells = [glyph(c, scale) for c in codes]
    width = len(codes) * 6 * size - size
    x0, y0 = round(cx - width / 2), round(cy - 7 * size / 2)
    return {(x0 + k * 6 * size + x, y0 + y) for k, g in enumerate(cells) for x, y in g}


class StillScreen(FramesGiven):
    """A box held over the captions with a margin: a word at its size (12 px a character, 14 px tall) is a small
    part of it, as a caption is of the box an agent gives `text`."""

    AW, AH = 240, 64

    def __init__(self, frames):
        n = len(frames)
        self.frames = frames
        riffsheet_lib.text.RegionStates.__init__(self, None, (0, 0, self.AW, self.AH), list(range(n)), n, None, (), ())


def screen(words, n, moving=None, paint=None):
    """n frames of a still screen (light gray, a few dark rules) with the word words(f) = (codes, scale) or None
    drawn on it: white fill inside a dark outline. `moving` = (x0, y0, x1, y1) of a part of the picture that
    changes on every frame (a hand, water); paint(f, g) draws more of the picture of frame f into g first."""
    aw, ah = StillScreen.AW, StillScreen.AH
    base = bytearray(210 for _ in range(aw * ah))
    for y in (3, 4, 58):
        for x in range(8, aw - 8):
            base[y * aw + x] = 90
    rng = random.Random(7)
    out = []
    for f in range(n):
        g = bytearray(base)
        if moving:
            x0, y0, x1, y1 = moving
            for y in range(y0, y1):
                for x in range(x0, x1):
                    g[y * aw + x] = rng.randrange(60, 200)
        if paint:
            paint(f, g)
        w = words(f)
        if w:
            fill = word_pixels(w[0], w[1], aw / 2, ah / 2)
            ring = {(x + dx, y + dy) for x, y in fill for dx in (-1, 0, 1) for dy in (-1, 0, 1)} - fill
            for x, y in ring:
                if 0 <= x < aw and 0 <= y < ah:
                    g[y * aw + x] = 20
            for x, y in fill:
                if 0 <= x < aw and 0 <= y < ah:
                    g[y * aw + x] = 245
        out.append(bytes(g))
    return out


def popping(timeline):
    """words(f) for a timeline [(first frame, last frame, codes)]: each word's first frame drawn 1.5 times as
    large (a pop-in: 3 px cells for 2), then at its size; None between."""

    def words(f):
        for a, b, codes in timeline:
            if a <= f <= b:
                return codes, (1.5 if f == a else 1.0)
        return None

    return words


class WordsOverAStillPicture(unittest.TestCase):
    """Captions a word at a time over a still screen, as over a screenshot or a screen recording: each word pops
    in (its first frame larger than its size), one is shown for a single frame, and blank frames fall between
    some."""

    TIMELINE = [(10, 21, (1, 2, 3, 4)), (22, 28, (5, 6)), (29, 29, (7,)), (31, 45, (8, 9, 10, 11, 12, 13))]

    def states(self, timeline, n, moving=None):
        return StillScreen(screen(popping(timeline), n, moving)).states()

    @staticmethod
    def words_shown(st, timeline):
        """The states from the first word's first frame to the last word's last, as (first frame, last frame):
        a state's first frame is the first of its arrival."""
        a, b = timeline[0][0], timeline[-1][1]
        return [(s[2][0] if s[2] else s[0], s[1]) for s in st if a <= (s[2][0] if s[2] else s[0]) <= b]

    def test_each_word_is_one_state_from_its_first_frame(self):
        st = self.states(self.TIMELINE, 56)
        # a word's state begins on the frame it first shows, large, and ends where the next one begins: the
        # pop-in is part of it; the one-frame word is a state of its own, marked as shown only between two
        # states; the blank frame after it is a state with no layer
        self.assertEqual(self.words_shown(st, self.TIMELINE), [(10, 21), (22, 28), (29, 29), (30, 30), (31, 45)], st)
        by_first = {s[0]: s for s in st}
        self.assertTrue(by_first[29][6], st)  # between
        self.assertTrue(by_first[30][5], st)  # no layer
        self.assertEqual([s[0] for s in st if s[5] or s[6]], [29, 30], st)

    def test_words_changing_every_three_frames(self):
        timeline = [(a, a + 2, (a, a + 1)) for a in range(6, 42, 3)]
        st = self.states(timeline, 50)
        self.assertEqual(self.words_shown(st, timeline), [(a, a + 2) for a in range(6, 42, 3)], st)

    def test_a_caption_built_up_word_by_word(self):
        # words added one at a time, each holding before the next comes: every display is a state
        codes = (21, 22, 23, 24)

        def words(f):
            k = 0 if f < 8 else 1 if f < 18 else 2 if f < 27 else 3 if f < 40 else 4
            return (codes[:k], 1.0) if k else None

        st = StillScreen(screen(words, 50)).states()
        self.assertEqual([s[0] for s in st if not s[5]][-4:], [8, 18, 27, 40], st)

    def test_a_caption_that_stays_over_a_moving_part_is_one_state(self):
        # the caption stays through all 60 frames; a part of the picture beside it changes on every frame
        st = self.states([(0, 59, (31, 32, 33))], 60, moving=(4, 8, 30, 40))
        self.assertEqual([(s[0], s[1]) for s in st], [(0, 59)], st)

    def test_a_word_that_pops_in_while_another_part_keeps_changing(self):
        # one word from frame 10, the next pops in on frame 30 (drawn 1.5 times as large on that frame); meanwhile a
        # band across the bottom of the box fades a little on every frame from frame 25 on, so the region never
        # holds after the pop: the strokes the first word brought all change on frame 30, and that is the change
        def band(f, g):
            if f >= 25:
                for y in range(48, 54):
                    for x in range(8, StillScreen.AW - 8):
                        g[y * StillScreen.AW + x] = max(0, 200 - 15 * (f - 24))

        def words(f):
            if 10 <= f < 30:
                return (51, 52, 53, 54), 1.0
            return ((55, 56, 57), 1.5 if f == 30 else 1.0) if f >= 30 else None

        st = StillScreen(screen(words, 60, paint=band)).states()
        starts = [s[2][0] if s[2] else s[0] for s in st]
        self.assertIn(10, starts, st)
        self.assertIn(30, starts, st)
        self.assertFalse([s for s in st if 10 <= s[0] <= 59 and s[5]], st)  # nothing there is called NO LAYER

    def test_three_words_in_a_short_stretch_claim_nothing_false(self):
        # twelve frames, three words of four frames each: too short a stretch to be split by its holds. No frame
        # that shows a word is called NO LAYER, and no state begins after its word's first frame: either each word is
        # its own state, or they are one state marked as changing inside, for the agent to read
        tl = [(0, 3, (1, 2, 3)), (4, 7, (4, 5, 6, 7)), (8, 11, (8, 9))]
        st = StillScreen(screen(lambda f: next(((c, 1.0) for a, b, c in tl if a <= f <= b), None), 12)).states()
        self.assertFalse([s for s in st if s[5]], st)
        firsts = {s[2][0] if s[2] else s[0] for s in st}
        if len(st) > 1:
            self.assertEqual(sorted(firsts), [0, 4, 8], st)
        else:
            self.assertTrue(st[0][4], st)  # marked ~


class FadingArrow(unittest.TestCase):
    """A red bar (an arrow's shaft) on a still white card: it appears on frame 30, holds, and fades out from frame 61
    to frame 71 in equal steps (frame 71 still shows about a twelfth of it, frame 72 none); the card cuts away on
    frame 90."""

    def test_on_and_off_where_it_starts_and_stops_being_there(self):
        clip = os.path.join(clips.WORK, "fading arrow.mp4")
        ff(
            "-f", "lavfi", "-i", f"color=c=white:s={clips.W}x{clips.H}:r={clips.FPS}:d=3",
            "-f", "lavfi", "-i", f"color=c=0xD01818:s=120x16:r={clips.FPS}:d=3",
            "-filter_complex",
            "[1:v]format=rgba,fade=t=out:start_frame=60:nb_frames=12:alpha=1[a];"
            "[0:v]drawbox=x=0:y=0:w=iw:h=40:color=0x303030:t=fill[bg];"
            "[bg][a]overlay=x=100:y=300:enable='between(n,30,89)',"
            "drawbox=x=0:y=0:w=iw:h=ih:color=0x2060A0:t=fill:enable='gte(n,90)',format=yuv420p",
            "-c:v", "libx264", "-crf", "16", clip,
        )  # fmt: skip
        d = os.path.join(clips.WORK, "scan fading arrow")
        ok(self, cs("scan", clip, "--out", d))
        ok(self, cs("element", d, "--box", "0.2,0.43,0.7,0.53", "--at", "1.5", "--name", "arrow"))
        with open(os.path.join(d, "look", "arrow.json"), encoding="utf-8") as f:
            m = json.load(f)["measured"]
        self.assertAlmostEqual(m["on"], 30 / 30, delta=0.001, msg=m)
        self.assertAlmostEqual(m["leaving_from"], 61 / 30, delta=0.001, msg=m)
        self.assertAlmostEqual(m["off"], 72 / 30, delta=0.001, msg=m)  # the first frame showing none of it


class WipingHighlight(unittest.TestCase):
    """A highlight band (280 x 24 px) wipes in from the left over a line on a still card, 35 px more on each frame
    from frame 30 (whole on frame 37), and stays to the end of the clip."""

    def test_on_where_the_wipe_starts_box_of_the_whole_band(self):
        clip = os.path.join(clips.WORK, "wiping highlight.mp4")
        ff(
            "-f", "lavfi", "-i", f"color=c=0xF0F0F0:s={clips.W}x{clips.H}:r={clips.FPS}:d=3",
            "-f", "lavfi", "-i", f"color=c=0xD8F040:s=280x24:r={clips.FPS}:d=3",
            "-filter_complex",
            "[1:v]format=rgba,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='if(lt(X,(N-29)*35),255,0)'[hl];"
            "[0:v]drawbox=x=0:y=0:w=iw:h=40:color=0x303030:t=fill[bg];"
            "[bg][hl]overlay=x=40:y=300:enable='gte(n,30)',"
            "drawbox=x=60:y=308:w=200:h=6:color=0x202020:t=fill,format=yuv420p",
            "-c:v", "libx264", "-crf", "16", clip,
        )  # fmt: skip
        d = os.path.join(clips.WORK, "scan wiping highlight")
        ok(self, cs("scan", clip, "--out", d))
        ok(self, cs("element", d, "--box", "0.05,0.44,0.95,0.53", "--at", "2.0", "--name", "band"))
        with open(os.path.join(d, "look", "band.json"), encoding="utf-8") as f:
            m = json.load(f)["measured"]
        self.assertAlmostEqual(m["on"], 30 / 30, delta=0.001, msg=m)
        self.assertAlmostEqual(m["settled"], 37 / 30, delta=0.001, msg=m)
        self.assertTrue(m["until_end"], m)
        for got, want in zip(m["box"], (40 / 360, 300 / 640, 320 / 360, 324 / 640)):
            self.assertAlmostEqual(got, want, delta=0.006, msg=m)


def text_states(name, src, chain, box, fps=clips.FPS):
    """Draw a clip from the lavfi source `src` and the filter chain `chain`, scan it and run `text` on `box`. Returns
    the states as (first frame, last frame, state), the first frame being where it starts to appear."""
    clip = os.path.join(clips.WORK, name + ".mp4")
    enc = ["-c:v", "libx264", "-crf", "18", "-r", str(fps)]
    ff("-f", "lavfi", "-i", src, "-vf", chain + ",format=yuv420p", *enc, clip)
    d = os.path.join(clips.WORK, "scan " + name)
    r = cs("scan", clip, "--out", d)
    assert r.returncode == 0, r.stderr[-2000:]
    r = cs("text", d, "--box", box, "--name", "cap")
    assert r.returncode == 0, r.stderr[-2000:]
    with open(os.path.join(d, "frames.json"), encoding="utf-8") as f:
        pts = json.load(f)["pts"]
    with open(os.path.join(d, "look", "cap.json"), encoding="utf-8") as f:
        sts = json.load(f)["states"]

    def frame(t):
        return min(range(len(pts)), key=lambda i: abs(pts[i] - t))

    out = []
    for st in sts:
        last = len(pts) - 1 if st["off"] > pts[-1] + 1e-6 else frame(st["off"]) - 1
        out.append((frame(st.get("appearing_from", st["on"])), last, st))
    return out


def words_chain(timeline, y=300, alpha=None):
    """drawtext for each (first frame, last frame, word) of a timeline: white with a dark outline; `alpha(a)` gives
    an expression for the word's opacity from its first frame a, or it is opaque."""
    font = riffsheet_lib.sheets.font_path()
    fo = f"fontfile={riffsheet_lib.media.fq(font)}:" if font else ""
    out = []
    for a, b, w in timeline:
        al = f":alpha='{alpha(a)}'" if alpha else ""
        out.append(
            f"drawtext={fo}text={w}:fontsize=40:fontcolor=white:borderw=4:bordercolor=black:x=(w-tw)/2:y={y}"
            f"{al}:enable='between(n,{a},{b})'"
        )
    return ",".join(out)


class WordsOverAMovingPicture(unittest.TestCase):
    """Words a few frames each (3 to 8) over a picture that changes everywhere on every frame (the game of life, as
    under a camera that moves), at 25 fps, with a blank frame after the third and the seventh word: each word is one
    state from its first frame to its last, and no state that shows a word is called NO LAYER."""

    def test_each_word_frame_exact(self):
        durs = [3, 5, 8, 4, 6, 7, 3, 8, 5, 4, 6, 3]
        words = ["THIS", "IS", "EXACTLY", "HOW", "A", "BETTOR", "TURNED", "FIVE", "DOLLAR", "INTO", "OVER", "PCA"]
        tl, f = [], 6
        for k, (n, w) in enumerate(zip(durs, words)):
            tl.append((f, f + n - 1, w))
            f += n + (1 if k in (2, 6) else 0)
        src = (
            f"life=s={clips.W}x{clips.H}:r=25:ratio=0.3:life_color=#40A060:death_color=#202020:mold=0:seed=3,"
            "trim=duration=3.6"
        )
        st = text_states("words over life", src, words_chain(tl), "0.03,0.42,0.97,0.58", fps=25)
        got = {(a, b) for a, b, s in st if not s.get("empty")}
        for a, b, w in tl:
            self.assertIn((a, b), got, f"{w}: {[(x, y, s.get('empty')) for x, y, s in st]}")
        shown = {f for a, b, w in tl for f in range(a, b + 1)}
        self.assertFalse([s for a, b, s in st if s.get("empty") and any(f in shown for f in range(a, b + 1))], st)


class CaptionsOverAStillPicture(unittest.TestCase):
    """A caption that stays over a picture whose small parts move in steps; a caption that fades in and out over a
    still picture; words that fade in, at 60 fps."""

    def test_a_caption_that_stays_while_parts_change_in_steps_is_one_state(self):
        # the color bars of testsrc2 scrolled up 30 px every 5 frames (a screen recording scrolled in steps): the bars
        # run up and down, so only the small squares among them move, a jump every 5 frames, holding between jumps;
        # the caption is on from frame 15 to frame 104 and never changes
        st = text_states(
            "stays over steps",
            f"testsrc2=s={clips.W}x{clips.H * 3}:r=30:d=4,"
            f"crop={clips.W}:{clips.H}:0:'mod(floor(n/5)*30,{clips.H * 2})'",
            words_chain([(15, 104, "STAYS HERE")]),
            "0.03,0.42,0.97,0.58",
        )
        self.assertEqual([(a, b) for a, b, s in st if 15 <= a <= 104 or 15 <= b <= 104], [(15, 104)], st)

    def test_a_caption_that_fades_in_and_out(self):
        # opacity (n-19)/10 on frames 20-29, whole on 30-79, (90-n)/10 on 80-89, none from 90: one state from frame 20
        # to frame 89, with nothing between called NO LAYER or a state of its own
        alpha = "if(lt(n,20),0,if(lt(n,30),(n-19)/10,if(lt(n,80),1,if(lt(n,90),(90-n)/10,0))))"
        src = (
            f"color=c=0x203040:s={clips.W}x{clips.H}:r=30:d=4,drawbox=x=20:y=60:w=320:h=4:color=0xC0C0C0:t=fill,"
            "drawgrid=w=60:h=90:color=0x506070"
        )
        chain = words_chain([(0, 119, "FADING WORDS")], alpha=lambda a: alpha)
        st = text_states("fading caption", src, chain, "0.03,0.42,0.97,0.58")
        inside = [(a, b, s) for a, b, s in st if b >= 20 and a <= 89]
        self.assertEqual([(a, b) for a, b, s in inside], [(20, 89)], st)
        self.assertFalse(inside[0][2].get("empty") or inside[0][2].get("between"), st)

    def test_words_that_fade_in_at_60_fps(self):
        # each word replaces the one before and fades in over 14 frames (0.23 s): one state per word, from its first
        # faint frame, none called NO LAYER
        words = ["FILTER", "BY", "RIGHT", "HANDED", "PITCHER", "AND"]
        tl = [(6 + 38 * k, 6 + 38 * k + 37, w) for k, w in enumerate(words)]
        src = (
            f"color=c=0xE8E8EC:s={clips.W}x{clips.H}:r=60:d=4.2,drawbox=x=20:y=60:w=320:h=4:color=0x404040:t=fill,"
            "drawgrid=w=60:h=90:color=0xB0B0B0"
        )
        chain = words_chain(tl, alpha=lambda a: f"min(1,(n-{a}+1)/14)")
        st = text_states("fading words 60", src, chain, "0.03,0.42,0.97,0.58", fps=60)
        got = {(a, b) for a, b, s in st if not s.get("empty")}
        for a, b, w in tl:
            self.assertIn((a, b), got, f"{w}: {[(x, y) for x, y, s in st]}")
        self.assertFalse([s for a, b, s in st if s.get("empty") and a <= tl[-1][1] and b >= tl[0][0]], st)


class FadingArrowAt60(unittest.TestCase):
    """A red bar on a still white card at 60 fps: on at frame 60, fading out over 30 frames from frame 130 (0.5 s;
    the last of them still holds a thirtieth of it), gone from frame 160."""

    def test_off_where_the_last_trace_goes(self):
        clip = os.path.join(clips.WORK, "fading arrow 60.mp4")
        ff(
            "-f", "lavfi", "-i", f"color=c=white:s={clips.W}x{clips.H}:r=60:d=3.5",
            "-f", "lavfi", "-i", "color=c=0xD01818:s=120x16:r=60:d=3.5",
            "-filter_complex",
            "[1:v]format=rgba,fade=t=out:start_frame=130:nb_frames=30:alpha=1[a];"
            "[0:v]drawbox=x=0:y=0:w=iw:h=40:color=0x303030:t=fill[bg];"
            "[bg][a]overlay=x=100:y=300:enable='gte(n,60)',format=yuv420p",
            "-c:v", "libx264", "-crf", "16", "-r", "60", clip,
        )  # fmt: skip
        d = os.path.join(clips.WORK, "scan fading arrow 60")
        ok(self, cs("scan", clip, "--out", d))
        ok(self, cs("element", d, "--box", "0.2,0.43,0.7,0.53", "--at", "1.6", "--name", "arrow"))
        with open(os.path.join(d, "look", "arrow.json"), encoding="utf-8") as f:
            m = json.load(f)["measured"]
        self.assertEqual((m["on_frame"], m["off_frame"]), (60, 160), m)
        self.assertNotIn("edges_unresolved", m)


class ElementsOfferedAndMeasured(unittest.TestCase):
    """What `scan` offers over a locked picture, and when `element` declines a box that its element fills too little
    of: both sides of each limit."""

    def block_clip(self, name, later):
        """A still card with a red block (100 x 40 px) on frames 20-50; with `later`, a quarter of the block (its left
        25 px) shows again at the same place on frames 70-89."""
        clip = os.path.join(clips.WORK, name + ".mp4")
        again = ",drawbox=x=130:y=300:w=25:h=40:color=0xD01818:t=fill:enable='between(n,70,89)'" if later else ""
        ff(
            "-f", "lavfi", "-i", f"color=c=0xE0E0E0:s={clips.W}x{clips.H}:r=30:d=3.5",
            "-vf", "drawbox=x=0:y=0:w=iw:h=40:color=0x303030:t=fill,"
            "drawbox=x=130:y=300:w=100:h=40:color=0xD01818:t=fill:enable='between(n,20,50)'"
            + again + ",format=yuv420p",
            "-c:v", "libx264", "-crf", "16", clip,
        )  # fmt: skip
        d = os.path.join(clips.WORK, "scan " + name)
        ok(self, cs("scan", clip, "--out", d))
        return d

    def test_a_block_new_to_a_locked_picture_is_offered_one_seen_in_part_elsewhere_is_not(self):
        offered = []
        for later in (False, True):
            d = self.block_clip(f"block {'again' if later else 'once'}", later)
            offered.append([e for e in clips.index(d).get("elements") or [] if abs(e["on"] - 20 / 30) < 0.05])
        self.assertTrue(offered[0], offered)  # nothing of it shows anywhere else: offered
        self.assertFalse(offered[1], offered)  # a quarter of it shows again later at the same place: not offered

    def test_a_box_the_element_fills_too_little_of_is_declined(self):
        # the block over a moving picture (the game of life), frames 20-50: a box around it with a margin measures it;
        # a box it fills under 5% of is declined with the reason (what came and went there is a part of the picture
        # or of another layer, not the element pointed at)
        clip = os.path.join(clips.WORK, "block over life.mp4")
        ff(
            "-f", "lavfi", "-i", clips.life(clips.W, clips.H, 4, "#3050C0", ",trim=duration=3"),
            "-vf", "drawbox=x=130:y=300:w=100:h=40:color=0xD01818:t=fill:enable='between(n,20,50)',format=yuv420p",
            "-c:v", "libx264", "-crf", "16", clip,
        )  # fmt: skip
        d = os.path.join(clips.WORK, "scan block over life")
        ok(self, cs("scan", clip, "--out", d))
        for name, box, measured in (("tight", "0.3,0.44,0.7,0.56", True), ("wide", "0.02,0.2,0.98,0.8", False)):
            ok(self, cs("element", d, "--box", box, "--at", "1.2", "--name", name))
            with open(os.path.join(d, "look", name + ".json"), encoding="utf-8") as f:
                m = json.load(f)["measured"]
            # the block is 4000 px; the tight box 144 x 77 px (36% filled), the wide one 345 x 384 (3% filled)
            self.assertEqual("on" in m, measured, m)
            if measured:
                self.assertEqual((m["on_frame"], m["off_frame"]), (20, 51), m)
