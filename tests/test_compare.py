"""`compare`: a remake's scan against a riffsheet, paired item by item, on clips drawn with known times.

One generator draws the original and its remakes: four parts joined by hard cuts (a test pattern, cells of the
game of life, still color bars, cells again), a caption on the bars, a red block on the last part and short
tone bursts over silence, each placed at a frame given to it. So every offset compare reports is known from
how the clips were drawn.
"""

import json
import os
import sys
import unittest

from tests import clips
from tests.clips import FPS, H, W, cs, ok, refused, scan

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
from riffsheet_lib import compare  # noqa: E402


def setUpModule():
    clips.setUpModule()


SOURCES = {
    "pattern": lambda n: f"testsrc2=s={W}x{H}:r={FPS},trim=end_frame={n}",
    "green": lambda n: clips.life(W, H, 4, "#30C050", f",trim=end_frame={n}"),
    "bars": lambda n: f"smptehdbars=s={W}x{H}:r={FPS},trim=end_frame={n}",
    "blue": lambda n: clips.life(W, H, 1, "#3050C0", f",trim=end_frame={n}"),
}
# The original: cuts at frames 30, 60 and 120 (1.0, 2.0 and 4.0 s); HELLO on frames 69-89 and WORLD on
# 90-110 (2.300-3.700 s, on the bars); the red block on 135-164 (4.500-5.500 s); a burst on each cut.
ORIGINAL = {
    "parts": (("pattern", 30), ("green", 30), ("bars", 60), ("blue", 60)),
    "captions": (("HELLO", 69, 89), ("WORLD", 90, 110)),
    "block": (135, 164),
    "bursts": (30, 60, 120),
}
# Moved: the second cut 3 frames later (63) and the third 5 frames later (125); the caption 3 frames later
# with the second cut; the red block on 2 frames earlier; the bursts on the first two cuts move with them, the
# third stays at frame 120, 5 frames before its cut.
MOVED = {
    "parts": (("pattern", 30), ("green", 33), ("bars", 62), ("blue", 55)),
    "captions": (("HELLO", 72, 92), ("WORLD", 93, 113)),
    "block": (133, 164),
    "bursts": (30, 63, 120),
}
# Missing: the cut at frame 30 left out (the test pattern runs on to frame 59); all else as the original.
MISSING = {**ORIGINAL, "parts": (("pattern", 60), ("bars", 60), ("blue", 60))}
CAPTION_BOX = "0.05,0.75,0.95,0.88"


def draw(name, spec):
    """Draw one clip from a spec above; returns its path."""
    path = os.path.join(clips.WORK, f"compare {name}.mov")
    total = sum(n for _, n in spec["parts"])
    args, chain = [], []
    for k, (src, n) in enumerate(spec["parts"]):
        args += ["-f", "lavfi", "-i", SOURCES[src](n)]
        chain.append(f"[{k}:v]setpts=PTS-STARTPTS[p{k}]")
    on = "+".join(f"between(t,{f / FPS:.6f},{f / FPS + 0.2:.6f})" for f in spec["bursts"])
    args += ["-f", "lavfi", "-i", f"aevalsrc=exprs='0.5*sin(2*PI*700*t)*({on})':s=16000:d={total / FPS:.6f}"]
    a, b = spec["block"]
    over = [clips.text_filter(word, first, last, 500) for word, first, last in spec["captions"]]
    over.append(f"drawbox=x=40:y=100:w=80:h=60:color=red:t=fill:enable='between(n,{a},{b})'")
    parts = "".join(f"[p{k}]" for k in range(len(spec["parts"])))
    graph = ";".join(chain) + f";{parts}concat=n={len(spec['parts'])}:v=1:a=0," + ",".join(over) + ",format=yuv420p[v]"
    # the sound as 16-bit PCM: AAC's faint smear after a burst's stop, which differs from one encoder build to another,
    # can make the click the stop rings with a rise (tests/clips.py, beats and train), and one at 4.2 s would land on
    # the moved clip's cut at 4.167 s
    clips.ff(*args, "-filter_complex", graph, "-map", "[v]", "-map", f"{len(spec['parts'])}:a", "-c:v", "libx264",
             "-crf", "18", "-c:a", "pcm_s16le", path)  # fmt: skip
    return path


def state_at(d, t):
    """The id of the `cap` state of scan d whose on time is t."""
    with open(os.path.join(d, "look", "cap.json"), encoding="utf-8") as f:
        return next(s["id"] for s in json.load(f)["states"] if abs(s["on"] - t) < 1e-3)


def scan_with_runs(name, spec):
    """Scan a drawn clip and run `text` on its caption and `element` on its red block."""
    clips.CLIPS["compare " + name] = draw(name, spec)
    d = scan("compare " + name)
    for args in (
        ("text", d, "--box", CAPTION_BOX, "--name", "cap"),
        ("element", d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"),
    ):
        r = cs(*args)
        if r.returncode:
            raise RuntimeError(r.stderr)
    return d


def reading(d, spec, name, words=("HELLO", "WORLD")):
    """A reading file for scan d: its caption states (found by their on times) with these words."""
    read = [[state_at(d, first / FPS), w] for (_, first, _), w in zip(spec["captions"], words)]
    p = os.path.join(clips.WORK, f"compare read {name}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"captions": [{"region": "cap", "read": read}]}, f)
    return p


def riffsheet_for(d, name, enter=None):
    """A riffsheet for the original scan d, as `build` would write the parts compare reads: the scan's cuts
    and length, the caption over the HELLO and WORLD states and the graphic on the red block's times (with
    the entrance keys `enter` on both, when given)."""
    idx = clips.index(d)
    with open(os.path.join(d, "look", "cap.json"), encoding="utf-8") as f:
        states = {s["id"]: s for s in json.load(f)["states"]}
    with open(os.path.join(d, "look", "red.json"), encoding="utf-8") as f:
        red = json.load(f)["states"][0]
    hello, world = states[state_at(d, 2.3)], states[state_at(d, 3.0)]
    out = os.path.join(clips.WORK, "compare result " + name)
    os.makedirs(out, exist_ok=True)
    more = dict(enter or {})
    doc = {
        "format_version": 3,
        "metadata": {"duration_seconds": idx["facts"]["duration_video_s"]},
        "scene_entities": [
            {
                "id": "caption_vs1",
                "kind": "subtitle",
                "time_range": [hello["on"], world["off"]],
                "params": {"text": "HELLO WORLD", **more, **({"enter_style": "pop"} if enter else {})},
                "_src": {"time_range": "measured"},
            },
            {
                "id": "red_box",
                "kind": "graphic",
                "time_range": [red["on"], red["off"]],
                "params": {"description": "a red block", "split": False, **more},
                "_src": {"time_range": "measured"},
            },
        ],
        "_local": {"scan": os.path.relpath(d, out), "cuts": [sh["start"] for sh in idx["shots"][1:]]},
    }
    with open(os.path.join(out, "riffsheet.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f)
    return out


# An entrance as riffsheet.json params and a `track` record write it: 6 frames growing from half size.
ENTER = {"enter_dx": 0.0, "enter_dy": 0.05, "enter_scale": 0.5, "enter_opacity": 0.0, "enter_dur": 0.2,
         "enter_ease": [0, 0, 1, 1]}  # fmt: skip


def track_doc(name, segments, enter=None, exit_=None, unresolved=()):
    """A `track` record in the shape `track` writes, its segments given as (kind, first frame, last frame): a
    movement (enter, move, exit) runs from the frame it starts on to the frame it ends on (an entrance from the
    first frame it is seen to the first it holds, an exit from the last it holds to the last it is seen), its
    `frames` the steps between them; a hold or an absent stretch counts its frames. `unresolved` spans are given in
    frames too. The values compare does not read are filled in as a run writes them."""

    def t(i):
        return round(i / FPS, 3)

    still = {"dx": 0.0, "dy": 0.0, "scale": 1.0, "rot": 0.0, "opacity": 1.0}
    segs, k = [], 0
    for kind, a, b in segments:
        moving = kind in ("enter", "move", "exit")
        seg = {"kind": kind, "from": t(a), "to": t(b), "frames": b - a if moving else b - a + 1,
               "start": None if kind == "absent" else dict(still), "end": None if kind == "absent" else dict(still),
               "overshoot": None, "ease": [0.0, 0.0, 1.0, 1.0] if moving else None}  # fmt: skip
        if moving:
            k += 1
            seg["id"] = f"move:{name}:{k}"
        segs.append(seg)
    rec = {"kind": "track", "name": name, "box": [0.1, 0.15, 0.34, 0.26],
           "window": [t(segments[0][1]), t(segments[-1][2])], "ref_frame": 150, "ref_t": t(150), "fps": float(FPS),
           "anchor": [0.22, 0.2], "element_box": [0.11, 0.16, 0.33, 0.25],
           "tolerance": {"dx": 0.001, "dy": 0.001, "scale": 0.005, "rot": 0.2, "opacity": 0.02}, "frames": [],
           "segments": segs, "unresolved": [{"from": t(a), "to": t(b), "why": why} for a, b, why in unresolved],
           "images": []}  # fmt: skip
    if enter:
        rec["enter"] = {"enter_style": "pop", **enter}
    if exit_:
        rec["exit"] = exit_
    return rec


def track_record(d, name, segments, enter=None, exit_=None, unresolved=()):
    """track_doc written to scan d's look/NAME.json, as a `track` run there writes it."""
    with open(os.path.join(d, "look", name + ".json"), "w", encoding="utf-8") as f:
        json.dump(track_doc(name, segments, enter, exit_, unresolved), f)


def run(test, result, remake, *extra, name):
    out = os.path.join(clips.WORK, "compare out " + name)
    r = cs("compare", result, remake, "--out", out, *extra)
    ok(test, r)
    with open(os.path.join(out, "compare.json"), encoding="utf-8") as f:
        return r, json.load(f)


def frames(g, key="shift"):
    """The offsets of a group's paired items, in order: frames for a change or shot, (on, off) for a span."""
    out = []
    for it in g["items"]:
        if it["status"] == "paired":
            x = it[key]
            out.append(x["frames"] if "frames" in x else (x["on"]["frames"], x["off"]["frames"]))
    return out


class TrackTimes(unittest.TestCase):
    """When a `track` record has its target on screen: from the absent stretches around what it saw."""

    def test_a_run_named_motion_or_track(self):
        """A reading file names the run that measured an entrance as the readings file does, `motion`, or `track`."""
        import tempfile

        d = tempfile.mkdtemp(prefix="riffsheet-compare-")
        os.makedirs(os.path.join(d, "look"))
        with open(os.path.join(d, "look", "t.json"), "w", encoding="utf-8") as f:
            json.dump(track_doc("t", [("absent", 0, 9), ("enter", 10, 16), ("hold", 16, 30)], enter=ENTER), f)
        got = compare.track_entrance(d, {"motion": "t"}, "test")
        self.assertEqual(got["enter_dur"], ENTER["enter_dur"])
        self.assertEqual(compare.track_entrance(d, {"track": "t"}, "test"), got)
        self.assertIsNone(compare.track_entrance(d, {}, "test"))

    def span(self, segments, unresolved=()):
        return compare.track_span(track_doc("t", segments, unresolved=unresolved), "t", "test")

    def test_on_and_off(self):
        # seen on frames 10-19: absent before and after
        sp = self.span([("absent", 0, 9), ("enter", 10, 13), ("hold", 13, 19), ("absent", 20, 59)])
        self.assertEqual((sp["on"], sp["off"], sp["unresolved"]), (round(10 / 30, 3), round(20 / 30, 3), {}))
        # an exit ends on the last frame it is seen: off at the frame after it
        sp = self.span([("absent", 0, 9), ("hold", 10, 16), ("exit", 16, 19), ("absent", 20, 59)])
        self.assertEqual((sp["on"], sp["off"]), (round(10 / 30, 3), round(20 / 30, 3)))

    def test_unmeasured_edges(self):
        # on screen from the window's first frame, or to its last: it may come on earlier, or go off later
        sp = self.span([("hold", 0, 19), ("absent", 20, 59)])
        self.assertEqual((sp["on"], sp["off"]), (None, round(20 / 30, 3)))
        self.assertIn("first frame of the `track` window", sp["unresolved"]["on"])
        sp = self.span([("absent", 0, 49), ("hold", 50, 59)])
        self.assertEqual((sp["on"], sp["off"]), (round(50 / 30, 3), None))
        self.assertIn("last frame of the `track` window", sp["unresolved"]["off"])
        # where it begins is unresolved (a fade in from nothing): the on time is not measured
        sp = self.span(
            [("absent", 0, 9), ("enter", 10, 19), ("hold", 19, 29), ("absent", 30, 59)],
            unresolved=[(9, 10, "it may fade in from nothing: where it begins is not measured")],
        )
        self.assertEqual((sp["on"], sp["off"]), (None, 1.0))
        self.assertIn("fade in from nothing", sp["unresolved"]["on"])


class Pairing(unittest.TestCase):
    def test_in_order_most_pairs_least_offset(self):
        self.assertEqual(compare.pair([1.0, 2.0, 4.0], [1.0, 2.1, 4.17], 0.5), [(0, 0), (1, 1), (2, 2)])
        # one left out in the middle does not shift the pairs after it
        self.assertEqual(compare.pair([1.0, 2.0, 4.0], [2.0, 4.0], 0.5), [(0, None), (1, 0), (2, 1)])
        # each with its nearest
        self.assertEqual(compare.pair([1.0, 2.0], [1.9], 0.5), [(0, None), (1, 0)])
        # beyond the tolerance: one missing, one extra, in time order
        self.assertEqual(compare.pair([1.0], [1.6], 0.5), [(0, None), (None, 0)])
        # two moved a little keep both pairs rather than one exact pair and two left alone
        self.assertEqual(compare.pair([1.0, 1.3], [1.25, 1.6], 0.5), [(0, 0), (1, 1)])
        # a time that was not measured pairs with nothing
        self.assertEqual(compare.pair([None, 2.0], [2.0], 0.5), [(0, None), (1, 0)])
        self.assertEqual(compare.pair([], [], 0.5), [])

    def test_frames_round_half_away_from_zero(self):
        F = compare.Frames(0.04)
        self.assertEqual(F.shift(1.0, 1.06)["frames"], 2)
        self.assertEqual(F.shift(1.06, 1.0)["frames"], -2)
        self.assertEqual(F.shift(1.0, 1.0), {"frames": 0, "s": 0.0})
        self.assertIsNone(F.shift(None, 1.0))


class Compare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = scan_with_runs("original", ORIGINAL)
        cls.moved = scan_with_runs("moved", MOVED)
        cls.missing = scan_with_runs("missing", MISSING)
        cls.result = riffsheet_for(cls.o, "original")

    def test_against_itself_everything_paired_at_0(self):
        r, c = run(self, self.result, self.o, "--read", reading(self.o, ORIGINAL, "self"), name="self")
        self.assertEqual(frames(c["cuts"]), [0, 0, 0])
        self.assertEqual(frames(c["shots"], "length_change"), [0, 0, 0, 0])
        self.assertEqual(frames(c["captions"]), [(0, 0)])
        self.assertEqual(frames(c["graphics"]), [(0, 0)])
        self.assertTrue(c["captions"]["items"][0]["same_words"])
        self.assertEqual(c["totals"]["paired"], 9)
        self.assertEqual(c["totals"]["at_0"], 9)
        self.assertEqual(c["totals"]["missing"] + c["totals"]["extra"], 0)
        self.assertEqual([it.get("on_in") for it in c["sound"]["items"]], ["both"] * 3)
        self.assertIn("TOTALS: 9 items in the original, 9 in the remake: 9 paired (9 at 0 fr), 0 missing", r.stdout)
        self.assertIn(
            "shot changes: 3 of 3 land on a loudness peak or rise in the original, 3 of 3 in the remake", r.stdout
        )

    def test_moved_cuts_off_by_known_frames(self):
        r, c = run(self, self.result, self.moved, "--read", reading(self.moved, MOVED, "moved"), name="moved")
        self.assertEqual(frames(c["cuts"]), [0, 3, 5])
        self.assertEqual(frames(c["shots"], "length_change"), [0, 3, 2, -5])
        self.assertEqual(frames(c["captions"]), [(3, 3)])
        self.assertEqual(frames(c["graphics"]), [(-2, 0)])
        self.assertEqual(c["totals"]["missing"] + c["totals"]["extra"], 0)
        self.assertEqual(c["totals"]["largest_frames"], 5)
        # the bursts on the first two cuts moved with them; the third stayed, five frames before its cut
        self.assertEqual([it["on_in"] for it in c["sound"]["items"]], ["both", "both", "original only"])
        self.assertEqual(c["sound"]["items"][2]["remake"]["sound"]["nearest"]["dt"], -0.17)  # the burst at 4.0
        self.assertIn("paired, +3 fr (+0.100 s)", r.stdout)
        self.assertIn("paired, appears +3 fr (+0.100 s); leaves +3 fr (+0.100 s); same words", r.stdout)
        self.assertIn("only the original's on one", r.stdout)

    def test_missing_cut(self):
        r, c = run(self, self.result, self.missing, "--read", reading(self.missing, MISSING, "missing"), name="miss")
        cuts = c["cuts"]["items"]
        self.assertEqual([it["status"] for it in cuts], ["missing", "paired", "paired"])
        self.assertEqual(cuts[0]["original"]["t"], 1.0)
        self.assertEqual(frames(c["cuts"]), [0, 0])
        shots = c["shots"]["items"]
        self.assertEqual([it["status"] for it in shots], ["missing", "extra", "missing", "paired", "paired"])
        self.assertIn("the change that ends it (1.000) is missing in the remake", shots[0]["why"])
        self.assertIn("the original changes shot inside it at 1.000", shots[1]["why"])
        self.assertEqual(c["cuts"]["totals"], {**c["cuts"]["totals"], "paired": 2, "missing": 1, "extra": 0})
        self.assertEqual(frames(c["captions"]), [(0, 0)])
        self.assertEqual(c["sound"]["items"][0]["status"], "missing")
        self.assertIn("MISSING in the remake", r.stdout)
        self.assertIn("EXTRA in the remake: the original changes shot inside it at 1.000", r.stdout)

    def test_a_withdrawn_change_is_no_change_of_the_original(self):
        # the riffsheet withdraws the original's first shot change (1.000 s, judged false on frames): read without it,
        # the remake that lacks it misses nothing, and the original's first two shots are one
        res = riffsheet_for(self.o, "withdrawn")
        p = os.path.join(res, "riffsheet.json")
        with open(p, encoding="utf-8") as f:
            doc = json.load(f)
        doc["_local"]["withdrawn"] = [{"id": "S2", "event": "E1", "t": 1.0, "kind": "cut", "shot": "S2", "why": "x"}]
        with open(p, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        r, c = run(self, res, self.missing, "--read", reading(self.missing, MISSING, "missing"), name="withdrawn")
        self.assertEqual([it["status"] for it in c["cuts"]["items"]], ["paired", "paired"])
        self.assertEqual([it["status"] for it in c["shots"]["items"]], ["paired"] * 3)
        self.assertEqual(c["shots"]["items"][0]["original"]["end"], c["cuts"]["items"][0]["original"]["t"])
        self.assertEqual(c["cuts"]["totals"]["missing"] + c["cuts"]["totals"]["extra"], 0)

    def test_other_words_are_said_not_judged(self):
        read = reading(self.moved, MOVED, "words", words=("HI", "THERE"))
        r, c = run(self, self.result, self.moved, "--read", read, name="words")
        it = c["captions"]["items"][0]
        self.assertFalse(it["same_words"])
        self.assertEqual(it["remake"]["text"], "HI THERE")
        self.assertEqual(frames(c["captions"]), [(3, 3)])
        self.assertIn("the words differ", r.stdout)

    def test_caption_cut_off_by_the_text_window(self):
        # a `text` run starting inside HELLO (on 2.400 in the moved remake): its first state has no measured on
        r = cs("text", self.moved, "--box", CAPTION_BOX, "--from", "2.6", "--to", "5.0", "--name", "cap_late")
        ok(self, r)
        with open(os.path.join(self.moved, "look", "cap_late.json"), encoding="utf-8") as f:
            states = json.load(f)["states"]
        first = states[0]["id"]
        world = next(s["id"] for s in states if abs(s["on"] - 93 / FPS) < 1e-3)
        read = os.path.join(clips.WORK, "compare read late.json")
        with open(read, "w", encoding="utf-8") as f:
            json.dump({"captions": [{"region": "cap_late", "read": [[first, "HELLO"], [world, "WORLD"]]}]}, f)
        r, c = run(self, self.result, self.moved, "--read", read, name="late")
        it = c["captions"]["items"]
        self.assertEqual([x["status"] for x in it], ["paired"])  # paired by the time it leaves
        self.assertIsNone(it[0]["shift"]["on"])
        self.assertEqual(it[0]["shift"]["off"]["frames"], 3)
        self.assertEqual(c["captions"]["totals"]["not_measured"], 1)
        self.assertIn(f"its on time is not measured: {first} began before the `text` window", r.stdout)

    def test_without_a_reading_captions_are_not_compared(self):
        r, c = run(self, self.result, self.moved, name="noread")
        self.assertFalse(c["captions"]["compared"])
        self.assertIn("--read", c["captions"]["why"])
        self.assertEqual(c["not_compared"], ["captions"])
        self.assertEqual(frames(c["graphics"]), [(-2, 0)])  # the `element` runs stand for the graphics
        self.assertIn("not compared: captions", r.stdout)

    def test_entrances_from_track_runs(self):
        result = riffsheet_for(self.o, "entering", enter=ENTER)
        # the remake's block, tracked: absent to frame 132, entering over 133-137, held over 138-164, then gone;
        # its entrance 5 frames from 0.6 of its size
        track_record(
            self.moved,
            "block_track",
            [("absent", 120, 132), ("enter", 133, 138), ("hold", 138, 164), ("absent", 165, 179)],
            enter={**ENTER, "enter_scale": 0.6, "enter_dur": 5 / 30},
        )
        track_record(self.moved, "caption_track", [("hold", 72, 113)])  # measured no entrance
        read = reading(self.moved, MOVED, "entering")
        with open(read, encoding="utf-8") as f:
            doc = json.load(f)
        doc["captions"][0]["motion"] = "caption_track"  # named as the readings file names it (`track` is read too)
        doc["graphics"] = [{"region": "block_track"}]
        with open(read, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        r, c = run(self, result, self.moved, "--read", read, name="entering")
        g = c["graphics"]["items"][0]
        self.assertEqual(frames(c["graphics"]), [(-2, 0)])  # the same times as the `element` run measured
        self.assertEqual(g["entrance"]["length_change"]["frames"], -1)
        self.assertEqual(g["entrance"]["remake"]["enter_scale"], 0.6)
        cap = c["captions"]["items"][0]
        self.assertEqual(cap["entrance"]["original"]["enter_style"], "pop")
        self.assertEqual(cap["entrance"]["remake"], {"why": "the `track` run caption_track measured no entrance"})
        self.assertIn(
            "entrance: original 6 fr (0.200 s) from dx +0.000, dy +0.050, scale 0.50, opacity 0.00;", r.stdout
        )
        self.assertIn(
            "remake 5 fr (0.167 s, pop) from dx +0.000, dy +0.050, scale 0.60, opacity 0.00: the remake's -1 fr",
            r.stdout,
        )
        self.assertIn("the remake's not measured: the `track` run caption_track measured no entrance", r.stdout)

    def test_a_track_run_times_a_graphic(self):
        """A `track` run over the remake's red block, as `track` writes its record, gives the graphic the times the
        `element` run measured: on at its first frame seen, off at the first frame of the absent stretch after."""
        ok(self, cs("track", self.moved, "--box", "0.05,0.10,0.45,0.32", "--from", "4.2", "--to", "5.8",
                    "--name", "block_real"))  # fmt: skip
        read = os.path.join(clips.WORK, "compare read tracked.json")
        with open(read, "w", encoding="utf-8") as f:
            json.dump({"graphics": [{"region": "block_real"}]}, f)
        r, c = run(self, self.result, self.moved, "--read", read, name="tracked")
        self.assertEqual(frames(c["graphics"]), [(-2, 0)])
        g = c["graphics"]["items"][0]["remake"]
        self.assertEqual((g["on"], g["off"], g["unresolved"]), (round(133 / 30, 3), 5.5, {}))

    def test_refusals(self):
        out = os.path.join(clips.WORK, "compare refused")
        # the scan the riffsheet records is gone: say how to give it
        lost = os.path.join(clips.WORK, "compare lost")
        os.makedirs(lost, exist_ok=True)
        with open(os.path.join(self.result, "riffsheet.json"), encoding="utf-8") as f:
            doc = json.load(f)
        doc["_local"]["scan"] = "../no such scan"
        with open(os.path.join(lost, "riffsheet.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f)
        refused(self, cs("compare", lost, self.o, "--out", out), "--original-scan")
        # a scan that is not the one the riffsheet was built from
        refused(
            self,
            cs("compare", self.result, self.o, "--original-scan", self.missing, "--out", out),
            "is not the one the riffsheet was built from",
        )
        # a reading that names a state the region lacks
        bad = os.path.join(clips.WORK, "compare bad read.json")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"captions": [{"region": "cap", "read": [["T99", "x"]]}]}, f)
        refused(self, cs("compare", self.result, self.o, "--read", bad, "--out", out), "T99")


class CompareBuilt(clips.MainClipCase):
    """On what `build` writes: the main clip's riffsheet against its own scan."""

    def test_against_itself(self):
        r, out = self.build("compare")
        ok(self, r)
        read = os.path.join(clips.WORK, "compare main read.json")
        with open(read, "w", encoding="utf-8") as f:
            json.dump({"captions": [{"region": "cap", "read": [[self.ids[0], "HELLO"], [self.ids[1], "WORLD"]]}]}, f)
        r, c = run(self, out, self.d, "--read", read, name="built")
        self.assertEqual(os.path.realpath(c["original"]["scan"]), os.path.realpath(self.d))
        self.assertEqual(frames(c["cuts"]), [0, 0])
        self.assertEqual(frames(c["captions"]), [(0, 0)])
        self.assertEqual(frames(c["graphics"]), [(0, 0)])
        self.assertEqual(c["totals"]["paired"], c["totals"]["at_0"])
        self.assertEqual(c["totals"]["missing"] + c["totals"]["extra"], 0)

    def test_times_read_on_frames_on_both_sides(self):
        """The original's caption read on frames, and the remake's too: paired by those times, said to be by eye."""

        def edit(R):
            R["captions"][0]["read"] = [[2.3, 3.0, "HELLO"], [3.0, 3.7, "WORLD"]]

        r, out = self.build("compare read times", edit=edit)
        ok(self, r)
        read = os.path.join(clips.WORK, "compare main read times.json")
        with open(read, "w", encoding="utf-8") as f:
            json.dump({"captions": [{"read": [[2.333, 3.0, "HELLO"], [3.0, 3.7, "WORLD"]]}]}, f)
        r, c = run(self, out, self.d, "--read", read, name="built read times")
        self.assertEqual(frames(c["captions"]), [(1, 0)])
        (pair,) = c["captions"]["items"]
        self.assertEqual((pair["original"]["times"], pair["remake"]["times"]), ("seen", "seen"))
        self.assertIn("(by eye)", r.stdout)
        bad = os.path.join(clips.WORK, "compare main read backwards.json")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"captions": [{"read": [[3.0, 2.3, "HELLO"]]}]}, f)
        refused(self, cs("compare", out, self.d, "--read", bad, "--out", os.path.join(clips.WORK, "cmp bad")),
                "ends before it starts")  # fmt: skip


if __name__ == "__main__":
    unittest.main()
