"""The ledger and source marks on hand-made records (no video, no ffmpeg): the items scan, text and element
add, how a mark is read and checked, how a written number is compared with a measurement, and how a judgment
accounts for each item."""

import os
import sys
import tempfile
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "riffsheet", "scripts")
)
from riffsheet_lib import build, coverage, ledger, sound, sources, track, verify  # noqa: E402

FRAME = 1 / 30


def scan_index(ran=True):
    """A scan's index with a cut, a fade, a flash, a jump cut, two transcriber's lines, three loudness events
    (one under a word) and a split layout."""
    return {
        "facts": {"duration_video_s": 8.0},
        "shots": [
            {"id": "S1", "start": 0.0, "end": 2.0, "frames": [0, 59]},
            {"id": "S2", "start": 2.0, "end": 4.0, "frames": [60, 119], "in_by": "cut"},
            {"id": "S3", "start": 4.0, "end": 6.0, "frames": [120, 179], "in_by": "fade"},
            {"id": "S4", "start": 6.0, "end": 8.0, "frames": [180, 239], "in_by": "cut"},
        ],
        "events": [
            {"id": "E1", "kind": "cut", "transition": "cut", "t": 2.0, "frame": 60, "span": [2.0, 2.0]},
            {"id": "E2", "kind": "band", "t": 2.5, "frame": 75, "span": [2.5, 2.5]},
            {"id": "E3", "kind": "flash", "t": 3.0, "frame": 90, "span": [3.0, 3.033], "between": [{"t": 3.0}]},
            {"id": "E4", "kind": "cut", "transition": "fade", "t": 4.0, "frame": 120, "span": [3.967, 4.033]},
            {
                "id": "E5",
                "kind": "cut",
                "transition": "cut",
                "t": 6.0,
                "frame": 180,
                "span": [6.0, 6.0],
                "jump_cut": {"same_colors": 0.95},
            },
        ],
        "stages": {"speech_recognition": {"state": "ran", "by": "x"} if ran else {"state": "not_run", "why": "x"}},
        "transcript_meta": {"language": "en", "lines": [{"i": 0}, {"i": 1}]},
        "_words": [
            {"start": 0.5, "end": 0.8, "word": "One", "seg": 0},
            {"start": 0.9, "end": 1.4, "word": "two.", "seg": 0},
            {"start": 5.0, "end": 5.4, "word": "Three", "seg": 1},
        ],
        "audio": {
            "events": [
                {"t": 1.0, "onset_t": 0.98, "type": "peak", "db": -12.4, "delta_db": 8.0, "during_speech": True},
                {
                    "t": 3.0,
                    "onset_t": 2.99,
                    "type": "cliff_rise",
                    "db": -20.0,
                    "delta_db": 16.0,
                    "during_speech": False,
                    "until_t": 3.05,
                    "bands": {"full": [16.0, -20.5], "sub": [18.0, -31.0]},
                },
                {"t": 7.0, "onset_t": None, "type": "peak", "db": -18.0, "delta_db": 9.0, "during_speech": False},
                {"t": 7.5, "onset_t": 7.5, "type": "cliff_drop", "db": -60.0, "delta_db": -30, "during_speech": False},
            ]
        },
        "panes": [{"id": "P1", "axis": "top/bottom", "seam": 0.5, "on": 6.0, "off": 8.0, "panes": [[0, 0, 1, 0.5]]}],
        "elements": [],
    }


class Items(unittest.TestCase):
    def test_scan_items(self):
        items = [it for it, _ in coverage.scan_items(scan_index())]
        self.assertEqual(
            [(it["id"], it["time"], it["summary"]) for it in items],
            [
                ("cut:1", [2.0, 2.0], "cut into S2"),
                ("flash:1", [3.0, 3.0], "flash over one framing (starts no shot)"),
                ("fade:1", [3.967, 4.033], "fade into S3"),
                ("cut:2", [6.0, 6.0], "jump cut into S4"),
                ("line:L0", [0.5, 1.4], "transcriber's line L0 “One two.”"),
                ("line:L1", [5.0, 5.4], "transcriber's line L1 “Three”"),
                ("loud:1", [2.99, 2.99], "loudness rise, -20 dB"),  # the peak under a word is not listed
                ("loud:2", [7.0, 7.0], "loudness peak, -18 dB"),  # no onset found: placed at its time
                ("split:1", [6.0, 8.0], "split layout top/bottom, seam at 0.500"),
            ],
        )
        # with the words not known, every peak and rise is listed; a drop (a sound stopping) never is
        loud = [it["id"] for it, _ in coverage.scan_items(scan_index(ran=False)) if it["kind"] == "loud"]
        self.assertEqual(loud, ["loud:1", "loud:2", "loud:3"])

    def test_a_rise_carries_each_band_it_climbs_in(self):
        """A loudness rise's values hold what SOUND prints of it: its onset, level and step, each band's change and
        level, and where its climb ends, so a statement quoting the sub band's climb agrees with it."""
        (it, src) = [(it, src) for it, src in coverage.scan_items(scan_index()) if it["id"] == "loud:1"][0]
        vals = coverage.item_values("", it, src, [])
        for v in (("db", "sub change", 18.0), ("db", "full change", 16.0), ("db", "sub level", -31.0)):
            self.assertIn(v, vals)
        self.assertIn(("time", "climbing until", 3.05), vals)

    def test_text_items_leave_out_states_showing_no_layer(self):
        states = [
            {"id": "T1", "on": 0.0, "off": 1.0, "frames": 30},
            {"id": "T2", "on": 1.0, "off": 1.5, "frames": 15, "empty": {"new_held": 0}},
            {"id": "T3", "on": 1.6, "off": 2.0, "frames": 12, "appearing_from": 1.5, "off_clipped": True},
        ]
        self.assertEqual(
            [(it["id"], it["time"], it["summary"]) for it in coverage.text_items("cap", states)],
            [
                ("state:cap:T1", [0.0, 1.0], "text state T1 of cap (30 fr)"),
                ("state:cap:T3", [1.5, 2.0], "text state T3 of cap (12 fr), runs past the window"),
            ],
        )

    def test_add_put_and_replace(self):
        d = tempfile.mkdtemp(prefix="riffsheet-ledger-")
        ledger.replace(d, [ledger.item("cut:1", "cut", (2, 2), "cut")])
        ledger.add(d, [ledger.item("state:cap:T1", "state", (0, 1), "a")], prefix="state:cap:")
        ledger.add(d, [ledger.item("state:cap:T2", "state", (1, 2), "b")], prefix="state:cap:")
        ledger.put(d, [ledger.item("graphic:card", "graphic", (1, 3), "c")])
        ledger.put(d, [ledger.item("graphic:card2", "graphic", (1, 3), "d")])
        ledger.put(d, [ledger.item("graphic:card", "graphic", (2, 3), "e")])
        self.assertEqual(
            [(it["id"], it["summary"]) for it in ledger.load(d)],
            [("cut:1", "cut"), ("state:cap:T2", "b"), ("graphic:card2", "d"), ("graphic:card", "e")],
        )
        ledger.put(d, [], ids=["graphic:card"])  # measured nothing this time
        self.assertEqual([it["id"] for it in ledger.load(d)], ["cut:1", "state:cap:T2", "graphic:card2"])
        self.assertFalse(os.path.exists(ledger.ledger_path(d) + ".lock"))

    def test_a_range_of_states(self):
        items = {i: {} for i in ("cut:1", "state:cap:T1", "state:cap:T3", "state:cap:T4", "state:cap2:T2")}
        self.assertEqual(coverage.expand("cut:1", items), ["cut:1"])
        self.assertEqual(coverage.expand("state:cap:T2-T4", items), ["state:cap:T3", "state:cap:T4"])
        self.assertEqual(coverage.expand("state:cap:T5-T9", items), [])
        self.assertEqual(coverage.expand("cut:2", items), [])
        loud = {f"loud:{k}": {} for k in range(1, 12)}
        self.assertEqual(coverage.expand("loud:9-11", loud), ["loud:9", "loud:10", "loud:11"])
        self.assertEqual(coverage.expand("loud:1-1", loud), ["loud:1"])


class MeasuredValues(unittest.TestCase):
    """A sound window's and a movement's numbers ride on their ledger items, so a statement citing one as measured
    is checked against them."""

    def test_sound_and_move_items_carry_their_numbers(self):
        w = {"id": "sound:2", "kind": "pause", "from": 2.63, "to": 2.97, "bed_db": -21.2, "continuous": True,
             "pitch_stability": 1.0, "harmonic_ratio": None, "transient": [{"t": 2.8, "rise_db": 18.5}],
             "unresolved": {"harmonic_ratio": "too short"}}  # fmt: skip
        values = sound.window_values(w)
        self.assertEqual(
            [
                (v["kind"], v["name"], v["value"])
                for v in ledger.item("sound:2", "sound", (2.63, 2.97), "", values)["values"]
            ],
            [
                ("db", "bed_db", -21.2),
                ("share", "pitch_stability", 1.0),
                ("count", "sharp hits", 1),
                ("time", "hit 1 at", 2.8),
                ("db", "hit 1 rise_db", 18.5),
            ],
        )  # the harmonic ratio was not measured: no value; each value with its kind
        rec = {
            "segments": [
                {"kind": "absent", "from": 0.2, "to": 0.3, "frames": 4},
                {"kind": "enter", "from": 0.333, "to": 0.533, "frames": 6, "id": "move:pop:1"},
                {"kind": "hold", "from": 0.533, "to": 1.0, "frames": 15},
                {"kind": "exit", "from": 1.0, "to": 1.1, "frames": 3, "id": "move:pop:2"},
            ],
            "enter": {"enter_style": "pop", "enter_dx": 0.0, "enter_dy": 0.05, "enter_scale": 0.5,
                      "enter_opacity": 1.0, "enter_dur": 0.2, "enter_ease": [0.3, 0.0, 0.2, 1.0]},
        }  # fmt: skip
        enter = ledger.item("move:pop:1", "move", (0.333, 0.533), "pop", track.move_values(rec, rec["segments"][1]))
        self.assertEqual(
            {v["name"]: (v["kind"], v["value"]) for v in enter["values"]},
            {"frames": ("count", 6), "duration": ("time", 0.2), "enter_dx": ("share", 0.0),
             "enter_dy": ("share", 0.05), "enter_scale": ("scale", 0.5), "enter_opacity": ("share", 1.0),
             "enter_dur": ("time", 0.2), "enter: starts right of where it holds": ("share", 0.0),
             "enter: starts below where it holds": ("share", 0.05)},
        )  # fmt: skip
        self.assertEqual(  # no exit keys
            track.move_values(rec, rec["segments"][3]), [("count", "frames", 3), ("time", "duration", 0.1)]
        )
        sw = ledger.item("sound:2", "sound", (2.63, 2.97), "pause", values)
        items = {it["id"]: it for it in (sw, enter)}
        src = sources.Sources("", {}, items, lambda it: coverage.item_values("", it, None, []), {}, {}, False, FRAME)

        def numbers_check(text, window=(0.0, 4.0)):
            src.take(text, list(window), "here", [])
            return src.marks[-1]["checks"]["numbers agree"]["state"]

        self.assertEqual(numbers_check("{the bed stays at -21 dB|measured:sound:2}"), "passed")
        self.assertEqual(numbers_check("{the bed stays at -30 dB|measured:sound:2}"), "failed")
        self.assertEqual(numbers_check("{a sharp hit at 2.8 s|measured:sound:2}"), "passed")
        self.assertEqual(numbers_check("{it pops in from 0.5x over 6 frames|measured:move:pop:1}"), "passed")
        self.assertEqual(numbers_check("{it pops in from 0.7x|measured:move:pop:1}"), "failed")
        # METHOD.md's example, on an entrance measured at 0.7x over 1 frame
        rec["enter"]["enter_scale"], rec["segments"][1]["frames"] = 0.7, 1
        items[enter["id"]] = ledger.item(
            "move:pop:1", "move", (0.333, 0.533), "", track.move_values(rec, rec["segments"][1])
        )
        self.assertEqual(numbers_check("{pops in over 1 frame from 0.7x|measured:move:pop:1}"), "passed")
        self.assertEqual(numbers_check("{it grows over 8 frames|measured:move:pop:1}"), "failed")


class MoveValues(unittest.TestCase):
    """A movement inside a `track` window (not an entrance or exit) carries its start, end and change, each amount
    with its direction, so an amount written for it can agree."""

    START = {"dx": 0.0, "dy": 0.02, "scale": 1.0, "rot": 0.0, "opacity": 1.0}
    END = {"dx": 0.12, "dy": 0.02, "scale": 1.25, "rot": -12.0, "opacity": 0.4}

    def check(self, text, seg=None):
        """The number check of `text` citing a movement (`seg`, by default a move with START and END) that follows a
        first exit, which holds the exit_* keys."""
        seg = seg or {"kind": "move", "from": 1.0, "to": 1.5, "frames": 15, "start": self.START, "end": self.END}
        rec = {"segments": [
            {"kind": "exit", "from": 0.2, "to": 0.3, "frames": 3, "start": self.START, "end": self.START,
             "id": "move:card:1"}, dict(seg, id="move:card:2")],
            "exit": {"exit_style": "pop", "exit_dx": 0.0, "exit_dy": 0.0, "exit_scale": 1.0}}  # fmt: skip
        it = ledger.item("move:card:2", "move", (1.0, 1.5), "card", track.move_values(rec, rec["segments"][1]))
        src = sources.Sources(
            "", {}, {it["id"]: it}, lambda x: coverage.item_values("", x, None, []), {}, {}, False, FRAME
        )
        src.take(text, [0.0, 4.0], "here", [])
        m = src.marks[-1]
        return m["checks"]["numbers agree"]["state"], m.get("agrees")

    def test_a_movement_s_amounts_agree(self):
        self.assertEqual(
            self.check("{the card slides right 0.12|measured:move:card:2}"), ("passed", ["0.12 = moves right"])
        )
        self.assertEqual(
            self.check("{it moves from dx +0.0000 to +0.1200|measured:move:card:2}"),
            ("passed", ["+0.0000 = dx at start (right +)", "+0.1200 = dx at end (right +)"]),
        )
        self.assertEqual(self.check("{it grows 1.25x|measured:move:card:2}")[0], "passed")
        self.assertEqual(self.check("{it turns 12° counterclockwise|measured:move:card:2}")[0], "passed")
        self.assertEqual(
            self.check("{it turns -12 degrees|measured:move:card:2}")[1], ["-12 degrees = turn at end (clockwise +)"]
        )
        self.assertEqual(self.check("{it fades to 0.4|measured:move:card:2}")[0], "passed")
        self.assertEqual(self.check("{it slides right 0.2|measured:move:card:2}")[0], "failed")

    def test_the_printed_line_agrees(self):
        """The line `track` prints (and the item's summary), written into a measured statement as printed."""
        seg = {"kind": "move", "from": 1.0, "to": 1.5, "frames": 15, "start": self.START, "end": self.END,
               "overshoot": None, "ease": None}  # fmt: skip
        line = track.seg_line(seg)
        self.assertEqual(
            line, "1.000-1.500 s move, 15 frames: scale 1.000x to 1.250x, dx +0.0000 to +0.1200, rot +0.0° to -12.0°, "
            "opacity 1.00 to 0.40",
        )  # fmt: skip
        state, agrees = self.check("{" + line.split(": ", 1)[1] + "|measured:move:card:2}")
        self.assertEqual(state, "passed", agrees)

    def test_an_entrance_or_exit_after_the_first_agrees_by_its_line(self):
        """An entrance or exit after the first carries no enter_* or exit_* keys: its line's start and end, its
        overshoot and its fitted ease are its values, so the line written into a statement as printed agrees."""
        seg = {"kind": "exit", "from": 1.0, "to": 1.5, "frames": 15, "start": self.START, "end": self.END,
               "overshoot": {"scale": 0.05, "rot": 1.5}, "ease": [0.3, 0.0, 0.2, 1.0]}  # fmt: skip
        line = track.seg_line(seg)
        self.assertTrue(line.endswith("; overshoot scale 0.05, rot 1.5°; ease [0.3, 0.0, 0.2, 1.0]"), line)
        state, agrees = self.check("{" + line.split(" s ", 1)[1] + "|measured:move:card:2}", seg=seg)
        self.assertEqual(state, "passed", agrees)
        self.assertIn("0.05 = overshoot scale", agrees)
        self.assertIn("1.5° = overshoot rot", agrees)
        self.assertEqual(self.check("{shrinks to 0.608x|measured:move:card:2}", seg=seg)[0], "failed")
        # a straight line, and an ease too short to tell, print no numbers
        self.assertTrue(track.seg_line(dict(seg, overshoot=None, ease=list(track.LINEAR))).endswith("; ease linear"))
        self.assertNotIn("ease", track.seg_line(dict(seg, frames=2, overshoot=None, ease=list(track.LINEAR))))

    def test_a_number_s_unit_is_not_asked_for_when_it_was_written(self):
        """When what a mark cites measured no value of a number's kind, the message names the kinds it measured; it
        asks for the unit only when none was written (the number was read as a share or a count)."""
        values = [("count", "frames", 1), ("time", "duration", 0.033)]
        for text in ("0.608x", "turns 12°", "from 0.5 to 0.7x"):
            msg = sources._nearest(sources.numbers(text)[0], values)
            self.assertIn("by its unit, and no", msg)
            self.assertNotIn("write the number with its unit", msg)
        self.assertIn("12° is an angle (° or degrees) by its unit", sources._nearest(sources.numbers("12°")[0], values))
        msg = sources._nearest(sources.numbers("0.6")[0], values)
        self.assertIn("0.6 is read as a share", msg)
        self.assertIn("write the number with its unit", msg)


class Directions(unittest.TestCase):
    """Each amount of the camera, a framing and an entrance is kept with its direction: signed, and named by the
    direction it goes, so a number given with the wrong direction agrees only with a value whose name says the
    other one, and a measured statement goes to the verifier with those names (verify.measured_text)."""

    CAM = {
        "measured": True,
        "steady": "smooth",
        "scale": 0.8,
        "outside": {"x": 0.25, "y": 0.0, "size": 0.0},
        "shake": {"place": 0.001, "scale": 0.0005},
        "cadence": None,
        "moves": [
            {"kind": "zoom", "from": 1.0, "to": 2.0, "scale": 0.8, "shift": [0.0, 0.0], "picture": None},
            {"kind": "place", "axes": "xy", "from": 2.0, "to": 3.0, "scale": 1.0, "shift": [0.1, -0.05],
             "picture": None},  # the picture moves right and up: the camera pans left and tilts down
        ],
        "picture": None,
        "unresolved": [],
        "unresolved_share": 0.0,
    }  # fmt: skip

    def test_the_tool_s_own_words_agree_with_its_values(self):
        """A move as the scan prints it, with its times' unit, written into a measured statement as printed: each
        time agrees with the move's own times (a range's unit is both its ends')."""
        from riffsheet_lib import camera

        words = camera.move_words(self.CAM["moves"][1])
        self.assertEqual(words, "pan left 0.10 and tilt down 0.05 2.000-3.000 s")
        values = camera.camera_values(self.CAM)
        got = [(n[0], n[1], sources.agrees(n, values, FRAME)) for n in sources.numbers(words)]
        self.assertEqual(
            [x[:2] for x in got], [("0.10", "share"), ("0.05", "share"), ("2.000", "time"), ("3.000 s", "time")]
        )
        self.assertEqual([x[2] for x in got[2:]], ["move 1 to", "move 2 to"])  # move 1 ends where move 2 starts
        self.assertEqual([x[2] for x in got[:2]], ["move 2 pan left", "move 2 tilt down"])  # named the way measured
        self.assertIn(
            "unresolved 1.000-1.200 s",
            camera.camera_words(dict(self.CAM, steady="handheld", unresolved=[{"from": 1.0, "to": 1.2}])),
        )

    def test_camera_values_carry_their_direction(self):
        from riffsheet_lib import camera, framing

        got = {name: (k, v) for k, name, v, *_ in camera.camera_values(self.CAM)}
        self.assertEqual(got["pulled out over the shot"], ("scale", 1.25))
        self.assertEqual(got["scale (over 1: larger)"], ("scale", 0.8))
        self.assertEqual(got["move 2 picture shift x (right +)"], ("share", 0.1))
        self.assertEqual(got["move 1 pull out"], ("scale", 1.25))
        self.assertEqual(got["move 2 pan left"], ("share", 0.1))
        self.assertEqual(got["move 2 tilt down"], ("share", 0.05))
        self.assertNotIn("move 2 pan right", got)
        self.assertNotIn("move 1 push in", got)
        values = camera.camera_values(self.CAM)

        def agree(text):
            (n,) = sources.numbers(text)
            return sources.agrees(n, values, FRAME)

        self.assertEqual(agree("1.25x"), "pulled out over the shot")  # its name says out, whatever the words say
        self.assertEqual(agree("-0.05"), "move 2 picture shift y (down +)")  # a signed number agrees only with its sign
        self.assertEqual(agree("0.8x"), "scale (over 1: larger)")
        fr = {name: v for _, name, v, *_ in framing.framing_values(
            {"same_framing": True, "change": "pulled out", "scale": 0.64, "crop": [0.1, 0.1, 0.74, 0.74],
             "offset": [-0.08, 0.02], "turn": 0.0})}  # fmt: skip
        self.assertEqual(fr["pulled out"], 1.562)
        self.assertEqual((fr["offset left"], fr["offset down"], fr["offset x (right +)"]), (0.08, 0.02, -0.08))
        self.assertEqual(agree("0.1"), "move 2 pan left")  # no sign: only an amount named by its direction
        self.assertEqual(agree("+0.1"), "move 2 picture shift x (right +)")  # a sign: only a signed amount
        self.assertIsNone(agree("-0.10"))  # written to a hundredth: not the y shift -0.05
        text = verify.measured_text("camera:S2 (camera), 0.000-4.000 s", "camera of S2", values)
        self.assertIn("  move 2 pan left: 0.1\n", text)
        self.assertIn("  move 1 pull out: 1.25x\n", text)

    def test_a_wrong_way_amount_agrees_with_the_name_of_the_way_measured(self):
        """`pans right 0.10` where the picture moved right 0.10 (the camera panned left): the number has no sign, so
        it is compared only with the amounts named by their direction and agrees with `pan left`, never with the
        signed `move 2 picture shift x (right +)`, which would read as a confirmation of "right". The ways ride on the
        ledger item."""
        from riffsheet_lib import camera

        it = ledger.item("camera:S2", "camera", (0.0, 4.0), "camera of S2", camera.camera_values(self.CAM))
        ways = {v["name"]: v.get("way") for v in it["values"]}
        self.assertEqual(
            (ways["move 2 picture shift x (right +)"], ways["move 2 pan left"], ways["outside the moves x"]),
            ("signed", "named", None),
        )
        src = sources.Sources(
            "", {}, {"camera:S2": it}, lambda x: coverage.item_values("", x, None, []), {}, {}, False, FRAME
        )

        def mark(text):
            src.take(text, [0.0, 4.0], "here", [])
            return src.marks[-1]

        m = mark("{the camera pans right 0.10|measured:camera:S2}")
        self.assertEqual((m["checks"]["numbers agree"]["state"], m["agrees"]), ("passed", ["0.10 = move 2 pan left"]))
        m = mark("{the picture shifts +0.10|measured:camera:S2}")
        self.assertEqual(m["agrees"], ["+0.10 = move 2 picture shift x (right +)"])
        m = mark("{the picture shifts -0.10|measured:camera:S2}")
        self.assertEqual(m["checks"]["numbers agree"]["state"], "failed")
        with self.assertRaises(ValueError):
            ledger.item("x:1", "x", (0, 1), "", [("share", "a", 0.1, "sideways")])
        msg = sources._nearest(sources.numbers("0.1")[0], [("share", "x (right +)", 0.1, "signed")])
        self.assertIn("written without a sign, so it is compared only with amounts named by their direction", msg)


class Claims(unittest.TestCase):
    """The statements a verifier is given are recorded where build takes the marks out, with the verdict that
    decides how each goes out."""

    class Said:
        def __init__(self, verdicts):
            self.verdicts = verdicts

        def verdict(self, c):
            return self.verdicts.get(c["text"], ("unchecked", "", "no answer"))

    def take(self, verdicts=None):
        src = sources.Sources("", {}, {}, lambda it: [], {}, {}, False, FRAME, answers=self.Said(verdicts or {}))
        unc = []
        src.take(
            "A {red|?} mug. It {sits|?} on a table. {Steam rises|own:a slowed copy}. The end.", [2.0, 4.0], "here",
            unc, prose=True,
        )  # fmt: skip
        return src, unc

    def test_a_measured_statement_is_a_claim_whose_verdict_counts(self):
        """build compares a measured statement's numbers; its words go to the verifier, and a refuted one (a pan given
        left where the values name it right) is an open check."""
        said = self.Said({"pans left 0.13": ("refuted", "the values say pan right 0.13", "")})
        src = sources.Sources("", {}, {}, lambda it: [], {}, {}, False, FRAME, answers=said)
        src.take("The camera {pans left 0.13|measured:camera:S2}.", [0.0, 4.0], "here", [], prose=True)
        self.assertEqual([(c["text"], c["source"]) for c in src.claims], [("pans left 0.13", "measured:camera:S2")])
        self.assertEqual(
            src.refuted,
            ["REFUTED by the verifier, here: 'pans left 0.13': it saw instead: the values say pan right 0.13"],
        )

    def test_verdicts(self):
        src, unc = self.take()
        self.assertEqual(
            [(c["claim"], c["text"], c["source"], c["time"]) for c in src.claims],
            [("c1", "red", "?", [2.0, 4.0]),
             ("c2", "It sits on a table.", None, [2.0, 4.0]),  # "on a table" rests on no mark: the whole sentence
             ("c3", "sits", "?", [2.0, 4.0]),
             ("c4", "Steam rises", "own:a slowed copy", [2.0, 4.0]), ("c5", "The end.", None, [2.0, 4.0])],
        )  # fmt: skip
        self.assertEqual(src.claims[1]["marked"], [{"text": "sits", "source": "?"}])
        self.assertEqual(src.claims[1]["_marks"], [("uncertain", [])])
        self.assertNotIn("marked", src.claims[0])  # "A mug." says nothing beside its mark: four words are needed
        self.assertEqual(unc, [sources.MARKED_UNCERTAIN + "red", sources.MARKED_UNCERTAIN + "sits"])
        said = {
            "red": ("confirmed", "", ""),  # a {words|?} the verifier confirmed: no uncertain note
            "sits": ("cannot_tell", "too small", ""),  # one note, the agent's
            "Steam rises": ("cannot_tell", "no steam in the frames", ""),
            "The end.": ("refuted", "a card that says More", ""),
        }
        src, unc = self.take(said)
        self.assertEqual(unc, [sources.MARKED_UNCERTAIN + "sits", sources.COULD_NOT_TELL + "Steam rises"])
        self.assertEqual(
            src.refuted, ["REFUTED by the verifier, here: 'The end.': it saw instead: a card that says More"]
        )


class Numbers(unittest.TestCase):
    def test_what_counts_as_a_number(self):
        found = sources.numbers("in S2 vs1 at 00:02.3, then 2.33 s and 300 ms, -12 dB, 45%, 21 fr, #fe0000, 2nd")
        self.assertEqual(
            [(t, k, v if k == "color" else round(v, 4), p) for t, k, v, p, _ in found],
            [
                ("00:02.3", "time", 2.3, 0.05),
                ("2.33 s", "time", 2.33, 0.005),
                ("300 ms", "time", 0.3, 0.0005),
                ("-12 dB", "db", -12.0, 0.5),
                ("45%", "share", 0.45, 0.005),
                ("21 fr", "count", 21.0, 0.5),
                ("#fe0000", "color", "#FE0000", 0),
            ],
        )
        self.assertEqual(
            [t for t, *_ in sources.numbers("from 2.3–3.0 s, 2.3-3.0 s")], ["2.3", "3.0 s", "2.3", "3.0 s"]
        )
        # the box in a default name, and an id's range, are part of the name; a range of numbers is two numbers
        summary = "track_0.20_7.30_25-40-75-54: 1.000-1.500 s move, 15 frames"
        self.assertEqual([t for t, *_ in sources.numbers(summary)], ["1.000", "1.500 s", "15 frames"])
        self.assertEqual(sources.numbers("move:track_0.20_7.30_25-40-75-54:1, loud:3-9, color_5.00_13-17-31-24"), [])
        # a date is a name too; a number next to it is read
        self.assertEqual([t for t, *_ in sources.numbers("posted 2026-11-30, at 1.5 s")], ["1.5 s"])
        self.assertEqual(sources.numbers("(2026-11-30)"), [])
        self.assertEqual(
            [t for t, *_ in sources.numbers("frames 10-12, 00:02.0-00:03.0")], ["10", "12", "00:02.0", "00:03.0"]
        )
        # a zoom as the scan prints it (pushed in 1.56x) is a scale; a size such as 4x4 is a name
        self.assertEqual(
            [(t, k, v) for t, k, v, *_ in sources.numbers("pushed in 1.56x, a 4x4 grid, 1080x1920")],
            [("1.56x", "scale", 1.56)],
        )
        # with no unit, a decimal is a share and a whole number a count; a rate has its own unit
        self.assertEqual(
            [(t, k) for t, k, *_ in sources.numbers("pan right 0.13, 6 frames, 7 hits, 1.82 words/s, 2 per second")],
            [("0.13", "share"), ("6 frames", "count"), ("7", "count"), ("1.82 words/s", "rate"),
             ("2 per second", "rate")],
        )  # fmt: skip

    def test_a_range_s_unit_is_both_its_ends(self):
        """A number with no unit written straight before a dash or `to` and a number with a unit takes that unit:
        a correct time range written with one unit is two times. A list or other words between are no range."""

        def kinds(text):
            return [(t, k, round(v, 4)) for t, k, v, *_ in sources.numbers(text)]

        self.assertEqual(kinds("1.0–2.0 s"), [("1.0", "time", 1.0), ("2.0 s", "time", 2.0)])
        self.assertEqual(kinds("from 1.0 to 2.0 s"), [("1.0", "time", 1.0), ("2.0 s", "time", 2.0)])
        self.assertEqual(kinds("1.000-2.000 s"), [("1.000", "time", 1.0), ("2.000 s", "time", 2.0)])
        self.assertEqual(
            kinds("1.0 - 1.5 - 2.0 s"), [("1.0", "time", 1.0), ("1.5", "time", 1.5), ("2.0 s", "time", 2.0)]
        )
        self.assertEqual(kinds("40–60%"), [("40", "share", 0.4), ("60%", "share", 0.6)])
        self.assertEqual(kinds("200 to 300 ms"), [("200", "time", 0.2), ("300 ms", "time", 0.3)])
        self.assertEqual(kinds("0.5 to 0.7x"), [("0.5", "scale", 0.5), ("0.7x", "scale", 0.7)])
        self.assertEqual(kinds("0.13 and 2.0 s"), [("0.13", "share", 0.13), ("2.0 s", "time", 2.0)])
        self.assertEqual(kinds("1.0, 2.0 s"), [("1.0", "share", 1.0), ("2.0 s", "time", 2.0)])
        self.assertEqual(kinds("1.0 s to 0.5"), [("1.0 s", "time", 1.0), ("0.5", "share", 0.5)])
        values = [("time", "on", 1.0), ("time", "off", 2.0)]
        self.assertEqual([sources.agrees(n, values, FRAME) for n in sources.numbers("1.0–2.0 s")], ["on", "off"])

    def test_a_range_s_dash_in_each_spelling(self):
        """Any dash joins a range: a hyphen, an en or em dash or a minus sign, with or without white space either side.
        A minus written on a time, a scale, a count or a rate (never below zero) straight after another number is that
        dash, not a sign; on a level, a share or an angle it stays a sign."""

        def kinds(text):
            return [(t, k, round(v, 4)) for t, k, v, *_ in sources.numbers(text)]

        both = [("4.0", "time", 4.0), ("4.4 s", "time", 4.4)]
        for text in ("4.0 -4.4 s", "4.0−4.4 s", "4.0 −4.4 s", "4.0 − 4.4 s", "4.0- 4.4 s", "4.0 — 4.4 s"):
            self.assertEqual(kinds(text), both, text)
        self.assertEqual(kinds("4.0 s -4.4 s"), [("4.0 s", "time", 4.0), ("4.4 s", "time", 4.4)])
        self.assertEqual(kinds("00:04.0 -00:04.4"), [("00:04.0", "time", 4.0), ("00:04.4", "time", 4.4)])
        self.assertEqual(kinds("1.0 -1.5 -2.0 s"), [("1.0", "time", 1.0), ("1.5", "time", 1.5), ("2.0 s", "time", 2.0)])
        self.assertEqual(kinds("0.5 -0.7x"), [("0.5", "scale", 0.5), ("0.7x", "scale", 0.7)])
        self.assertEqual(kinds("3 -5 frames"), [("3", "count", 3.0), ("5 frames", "count", 5.0)])
        # a sign where the kind can be below zero, or with no number before it
        self.assertEqual(kinds("dx +0.12 -0.05"), [("+0.12", "share", 0.12), ("-0.05", "share", -0.05)])
        self.assertEqual(kinds("-12 -6 dB"), [("-12", "count", -12.0), ("-6 dB", "db", -6.0)])
        self.assertEqual(kinds("turned 0 -12°"), [("0", "count", 0.0), ("-12°", "angle", -12.0)])
        self.assertEqual(kinds("at -0.03 s"), [("-0.03 s", "time", -0.03)])
        values = [("time", "on", 4.0), ("time", "off", 4.4)]
        found = sources.numbers("4.0 -4.4 s")
        self.assertEqual([sources.agrees(n, values, FRAME) for n in found], ["on", "off"])
        self.assertFalse(sources.signed(found[1]))
        self.assertEqual(kinds("a 16:9 frame, a 3:2 crop"), [])  # a ratio is a name

    def test_agrees_within_a_frame_and_the_precision_written(self):
        values = [("time", "on", 2.333), ("db", "level", -12.4), ("count", "frames", 21), ("color", "fill", "#FF0000")]

        def agree(text):
            (n,) = sources.numbers(text)
            return sources.agrees(n, values, FRAME)

        self.assertEqual(agree("2.3 s"), "on")  # 0.033 off: within a frame
        self.assertEqual(agree("00:02.34"), "on")
        self.assertIsNone(agree("00:02.37"))  # 0.037 off: more than a frame
        self.assertIsNone(agree("2.4 s"))  # 0.067 off: more than half a tenth
        self.assertEqual(agree("2 s"), "on")  # written to the second: within half of one
        self.assertEqual(agree("-12 dB"), "level")
        self.assertIsNone(agree("-13 dB"))
        self.assertEqual(agree("21 fr"), "frames")
        self.assertIsNone(agree("20 frames"))
        self.assertEqual(agree("#EE1010"), "fill")
        self.assertIsNone(agree("#0000FF"))
        self.assertEqual(agree("21"), "frames")  # no unit and no decimal point: a count

    def test_a_number_agrees_with_the_nearest_value(self):
        """Of the values a number lies within the tolerance of, the one recorded is the nearest, so the label names what
        the number reads: 0.0002 is the shake measured at 0.00017, not a pan of 0.004 listed first (a share written to
        a ten-thousandth is still read to at least 0.005); a time, the start it lies on, not one a frame away; a color,
        the nearer of two. As near as each other, the first."""
        values = [("share", "pan left", 0.004, "named"), ("share", "shake", 0.00017), ("time", "a start", 2.3),
                  ("time", "b start", 2.333), ("color", "fill", "#F01010"), ("color", "outline", "#FE0101"),
                  ("scale", "scale at end", 1.25), ("scale", "push in", 1.25)]  # fmt: skip

        def agree(text):
            (n,) = sources.numbers(text)
            return sources.agrees(n, values, FRAME)

        self.assertEqual(agree("0.0002"), "shake")
        self.assertEqual(agree("0.004"), "pan left")
        self.assertEqual(agree("2.333 s"), "b start")
        self.assertEqual(agree("2.31 s"), "a start")
        self.assertEqual(agree("#FF0000"), "outline")
        self.assertEqual(agree("1.25x"), "scale at end")

    def test_a_number_is_compared_only_with_values_of_its_kind(self):
        """A number agrees only with a value of its own kind on the items cited, each kind with its own tolerance:
        a zoom written 2x is no reading of 1.56x, a share 0.6 is not a time, a count is not a share."""
        values = [("time", "start", 0.6), ("scale", "zoom", 1.56), ("share", "pan", 0.13), ("count", "frames", 6),
                  ("db", "level", -12.4), ("rate", "words per second", 1.82)]  # fmt: skip

        def agree(text):
            (n,) = sources.numbers(text)
            return sources.agrees(n, values, FRAME)

        self.assertEqual(agree("1.56x"), "zoom")
        self.assertEqual(agree("1.6x"), "zoom")  # written to a tenth: within half of one
        self.assertIsNone(agree("2x"))  # a scale is read to a twentieth at the coarsest
        self.assertIsNone(agree("1.56"))  # no unit: a share, and no share is 1.56
        self.assertIsNone(agree("0.6x"))  # the time 0.6 is no scale
        self.assertIsNone(agree("0.6"))  # nor a share
        self.assertEqual(agree("0.6 s"), "start")
        self.assertEqual(agree("0.13"), "pan")
        self.assertEqual(agree("13%"), "pan")
        self.assertIsNone(agree("0.2"))  # a share written 0.2 is not 0.13
        self.assertIsNone(agree("6 s"))  # the 6 frames are no time
        self.assertEqual(agree("6 frames"), "frames")
        self.assertIsNone(agree("12"))  # a count; the level is in dB
        self.assertEqual(agree("1.8 words per second"), "words per second")
        self.assertIsNone(agree("1.82 s"))
        msg = sources._nearest(sources.numbers("2.33")[0], values)
        self.assertIn("2.33 vs pan 0.13", msg)
        msg = sources._nearest(sources.numbers("-12")[0], [("db", "level", -12.4)])
        self.assertIn("read as a count", msg)
        self.assertIn("write the number with its unit", msg)


class Marks(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="riffsheet-marks-")
        self.own = os.path.join(self.d, "my frame.png")
        for p in (self.own, os.path.join(self.d, "overview.jpg")):
            with open(p, "wb") as f:
                f.write(b"\x89PNG")
        views = {
            "zoom_2.50_3.20": {"image": "look/zoom_2.50_3.20.jpg", "times": [2.5, 3.2], "box": None},
            "moves": {"image": "look/moves.jpg", "span": [2.3, 2.6], "box": None, "sheet": "frames"},
            "shot_02": {"image": "shots/shot_02.jpg", "times": [3.0], "box": None},
        }
        items = {"cut:1": {"id": "cut:1", "kind": "cut", "time": [2.0, 2.0], "summary": ""}}
        self.src = sources.Sources(
            self.d,
            views,
            items,
            lambda it: [("time", "cut:1 start", 2.0)],
            {},
            {"whole": [0.0, 8.0]},
            False,
            FRAME,
            tool_images=["overview.jpg"],
        )

    def take(self, text, window=(2.0, 4.0)):
        unc = []
        out = self.src.take(text, list(window), "here", unc)
        return out, self.src.marks[-1] if self.src.marks else None, unc

    def states(self, m):
        return {k: c["state"] for k, c in m["checks"].items()}

    def test_parse(self):
        self.assertEqual(sources.parse_source("?")["source"], "uncertain")
        self.assertEqual(sources.parse_source("zoom_1")["refs"], ["zoom_1"])
        self.assertEqual(sources.parse_source("seen:zoom_1@2.5")["refs"], ["zoom_1@2.5"])
        self.assertEqual(sources.parse_source("measured:cut:1, line:L0")["refs"], ["cut:1", "line:L0"])
        self.assertEqual(sources.parse_source("own: a spectrum, by hand")["what"], "a spectrum, by hand")
        self.assertEqual(sources.parse_source("heard:whole.wav")["source"], "heard")

    def test_seen(self):
        out, m, _ = self.take("A {red mug|zoom_2.50_3.20@3.2} sits.")
        self.assertEqual(out, "A red mug sits.")
        self.assertEqual(self.states(m), {"view exists": "passed", "moment inside the statement": "passed"})
        self.assertEqual(self.src.confirmed[-1]["t"], 3.2)
        _, m, _ = self.take("{a red mug|zoom_2.50_3.20@3.2}", window=(4.0, 6.0))
        self.assertEqual(m["checks"]["moment inside the statement"]["state"], "failed")
        _, m, _ = self.take("{a red mug|zoom_2.50_3.20@2.9}")
        self.assertIn("@2.9 is no moment", m["checks"]["moment inside the statement"]["why"])
        _, m, _ = self.take("{a wave|seen:moves}", window=(2.5, 3.0))
        self.assertEqual(self.states(m)["moment inside the statement"], "passed")
        _, m, _ = self.take("{a wave|seen:overview}")
        self.assertEqual(self.states(m), {"view exists": "failed"})
        _, m, _ = self.take("{the frame|seen:overview.jpg}")
        self.assertIn("not a view", m["checks"]["view exists"]["why"])
        # an image of the agent's own: it must exist; its moment is checked only when given
        _, m, _ = self.take("{a red mug|seen:%s}" % self.own)
        self.assertEqual(self.states(m), {"view exists": "passed", "moment inside the statement": "not_run"})
        _, m, _ = self.take("{a red mug|seen:%s@5.0}" % self.own)
        self.assertEqual(self.states(m)["moment inside the statement"], "failed")
        _, m, _ = self.take("{a red mug|seen:my frame.png@3.0}")  # from the scan folder
        self.assertEqual(self.states(m)["moment inside the statement"], "passed")

    def test_measured_inferred_own_heard_and_uncertain(self):
        _, m, _ = self.take("{the cut at 00:02.0|measured:cut:1}")
        self.assertEqual(m["agrees"], ["00:02.0 = cut:1 start"])
        # words with no number have nothing to compare: no number check, so none is left not run
        _, m, _ = self.take("{a hard cut|measured:cut:1}")
        self.assertEqual(self.states(m), {"cited ids exist": "passed", "inside the statement": "passed"})
        self.assertNotIn("agrees", m)
        # every number inside a measured mark is compared: a label with a number goes outside it (METHOD.md)
        _, m, _ = self.take("{shot 1 of 3, a hard cut at 00:02.0|measured:cut:1}")
        self.assertEqual(m["checks"]["numbers agree"]["state"], "failed")
        _, m, _ = self.take("Shot 1 of 3, {a hard cut at 00:02.0|measured:cut:1}.")
        self.assertEqual(m["checks"]["numbers agree"]["state"], "passed")
        _, m, _ = self.take("{the cut at 00:02.5|measured:cut:1}")
        self.assertEqual(m["checks"]["numbers agree"]["state"], "failed")
        _, m, _ = self.take("{the cut at 00:02.0|measured:cut:1}", window=(5.0, 6.0))
        self.assertEqual(m["checks"]["inside the statement"]["state"], "failed")
        _, m, _ = self.take("{a pause|measured:zoom_2.50_3.20}")  # a view is not a measurement
        self.assertEqual(m["checks"]["cited ids exist"]["state"], "failed")
        _, m, _ = self.take("{only a voice|inferred:cut:1,moves}")
        self.assertEqual(self.states(m), {"cited ids exist": "passed", "inside the statement": "passed"})
        # an image of the agent's own cited without @T: which moment it shows is not known, so that check did not
        # run (as for a seen mark), with why; never passed
        _, m, _ = self.take("{a wave|inferred:cut:1,%s}" % self.own)
        why = "an image of the agent's own: the tool does not know which moment it shows"
        self.assertEqual(m["checks"]["inside the statement"], {"state": "not_run", "why": why})
        _, m, _ = self.take("{a wave|inferred:%s@3.0}" % self.own)
        self.assertEqual(self.states(m), {"cited ids exist": "passed", "inside the statement": "passed"})
        _, m, _ = self.take("{a wave|inferred:%s,%s@5.0}" % (self.own, self.own))  # a failure outweighs it
        self.assertEqual(m["checks"]["inside the statement"]["state"], "failed")
        _, m, _ = self.take("{only a voice|inferred:sound:4}")
        self.assertEqual(m["checks"]["cited ids exist"]["state"], "failed")
        _, m, _ = self.take("{a hum|own:a spectrum}")
        self.assertEqual((m["used"], self.states(m)), ("a spectrum", {"says what was used": "passed"}))
        _, m, _ = self.take("{a click|heard:whole}")
        self.assertEqual(self.src.unheard, ["here: {a click|heard:whole}"])
        out, m, unc = self.take("A {maybe red|?} mug.")
        self.assertEqual((out, m["source"], unc), ("A maybe red mug.", "uncertain", ["marked uncertain: maybe red"]))
        self.assertEqual(self.src.cited(), {"cut:1": ["here"] * 8})

    def test_a_mark_is_one_statement(self):
        _, m, _ = self.take("{" + " ".join(["word"] * 41) + "|shot_02}")
        self.assertEqual(m["checks"]["one statement"]["state"], "failed")


class Accounting(unittest.TestCase):
    def test_structure_accounts_for_items(self):
        ix = scan_index()
        s = build.BuildState(ix, pts=[], words=ix["_words"], J={})
        s.ledger = [it for it, _ in coverage.scan_items(ix)]
        s.J = {
            "lines": [{"words": "0-1"}],
            "video_format": "split_screen_top_bottom",
        }
        s.psegs = [
            {"window": [0.0, 2.0], "text": "one"},
            {"window": [2.0, 5.0], "text": "a flash at 00:03.0; a fade at 00:04.0"},
            {"window": [5.0, 8.0], "text": "a jump cut at 00:06.0"},
        ]
        s.jj = type("J", (), {"d": tempfile.mkdtemp()})()
        how = coverage.structural(s, s.ledger)
        self.assertEqual(
            {k: v for k, v in sorted(how.items())},
            {
                "cut:1": ["a segment boundary"],
                "cut:2": ["named at 00:06.0 in segment 3"],
                "fade:1": ["named at 00:04.0 in segment 2"],
                "flash:1": ["named at 00:03.0 in segment 2"],
                "line:L0": ["spoken line vs1 holds its words"],
                "loud:1": ["named at 00:03.0 in segment 2"],
                "split:1": ["video_format split_screen_top_bottom"],
            },
        )

    def test_the_window_build_writes_before_a_segment_names_nothing(self):
        """`build` heads each segment's prose with its window ([00:03.0-00:05.0]): a time there is the tool's, so a
        loudness event at the segment's start is not accounted for by it, only by the agent's own words."""
        ix = scan_index()
        s = build.BuildState(ix, pts=[], words=ix["_words"], J={})
        s.ledger = [it for it, _ in coverage.scan_items(ix)]
        s.jj = type("J", (), {"d": tempfile.mkdtemp()})()
        s.psegs = [
            {"window": [0.0, 2.98], "text": "[00:00.0-00:03.0] one"},
            {"window": [2.98, 8.0], "text": "[00:03.0-00:08.0] a fade at 00:04.0"},
        ]
        self.assertNotIn("loud:1", coverage.structural(s, s.ledger))  # loud:1 is at 2.99
        s.psegs[1]["text"] = "[00:03.0-00:08.0] a rise at 00:03.0, a fade at 00:04.0"
        self.assertEqual(coverage.structural(s, s.ledger)["loud:1"], ["named at 00:03.0 in segment 2"])
        self.assertEqual(coverage.segment_body(s.psegs[1]), "a rise at 00:03.0, a fade at 00:04.0")


if __name__ == "__main__":
    unittest.main()
