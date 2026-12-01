"""Drawn layers with known answers: captions shown a word at a time over a still picture (with entrance animations, a
word shown for one frame and blank frames between words), a caption built up word by word, a caption that stays
over a picture with a moving part, an element that fades out and a band that wipes in."""

import json
import os
import random
import sys
import unittest

from tests import clips
from tests.clips import cs, ff, ok
from tests.test_measure import FramesGiven

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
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


def screen(words, n, moving=None):
    """n frames of a still screen (light gray, a few dark rules) with the word words(f) = (codes, scale) or None
    drawn on it: white fill inside a dark outline. `moving` = (x0, y0, x1, y1) of a part of the picture that
    changes on every frame (a hand, water)."""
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
