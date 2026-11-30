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
from riffsheet_lib import build, coverage, ledger, sources  # noqa: E402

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
                },
                {"t": 7.0, "onset_t": None, "type": "cliff_drop", "db": -60.0, "delta_db": -30, "during_speech": False},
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
                ("loud:2", [7.0, 7.0], "loudness drop, -60 dB"),  # no onset found: placed at its time
                ("split:1", [6.0, 8.0], "split layout top/bottom, seam at 0.500"),
            ],
        )
        # with the words not known, every loudness event is listed
        loud = [it["id"] for it, _ in coverage.scan_items(scan_index(ran=False)) if it["kind"] == "loud"]
        self.assertEqual(loud, ["loud:1", "loud:2", "loud:3"])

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


class Numbers(unittest.TestCase):
    def test_what_counts_as_a_number(self):
        found = sources.numbers("in S2 vs1 at 00:02.3, then 2.33 s and 300 ms, -12 dB, 45%, 21 fr, #fe0000, 2nd")
        self.assertEqual(
            [(t, k, v if k == "color" else round(v, 4), p) for t, k, v, p in found],
            [
                ("00:02.3", "time", 2.3, 0.05),
                ("2.33 s", "time", 2.33, 0.005),
                ("300 ms", "time", 0.3, 0.0005),
                ("-12 dB", "db", -12.0, 0.5),
                ("45%", "ratio", 0.45, 0.005),
                ("21 fr", "count", 21.0, 0.5),
                ("#fe0000", "color", "#FE0000", 0),
            ],
        )
        self.assertEqual(
            [t for t, *_ in sources.numbers("from 2.3–3.0 s, 2.3-3.0 s")], ["2.3", "3.0 s", "2.3", "3.0 s"]
        )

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
        self.assertEqual(agree("21"), "frames")  # no unit: any value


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
        _, m, _ = self.take("{the cut|measured:cut:1}")
        self.assertEqual(m["checks"]["numbers agree"], {"state": "not_run", "why": "no number in the words to compare"})
        _, m, _ = self.take("{the cut at 00:02.5|measured:cut:1}")
        self.assertEqual(m["checks"]["numbers agree"]["state"], "failed")
        _, m, _ = self.take("{the cut at 00:02.0|measured:cut:1}", window=(5.0, 6.0))
        self.assertEqual(m["checks"]["inside the statement"]["state"], "failed")
        _, m, _ = self.take("{a pause|measured:zoom_2.50_3.20}")  # a view is not a measurement
        self.assertEqual(m["checks"]["cited ids exist"]["state"], "failed")
        _, m, _ = self.take("{only a voice|inferred:cut:1,moves}")
        self.assertEqual(self.states(m), {"cited ids exist": "passed", "inside the statement": "passed"})
        _, m, _ = self.take("{only a voice|inferred:sound:4}")
        self.assertEqual(m["checks"]["cited ids exist"]["state"], "failed")
        _, m, _ = self.take("{a hum|own:a spectrum}")
        self.assertEqual((m["used"], self.states(m)), ("a spectrum", {"says what was used": "passed"}))
        _, m, _ = self.take("{a click|heard:whole}")
        self.assertEqual(self.src.unheard, ["here: {a click|heard:whole}"])
        out, m, unc = self.take("A {maybe red|?} mug.")
        self.assertEqual((out, m["source"], unc), ("A maybe red mug.", "uncertain", ["marked uncertain: maybe red"]))
        self.assertEqual(self.src.cited(), {"cut:1": ["here"] * 5})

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


if __name__ == "__main__":
    unittest.main()
