"""The ledger on hand-made records (no video, no ffmpeg): the items scan, text and element add."""

import os
import sys
import tempfile
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "riffsheet", "scripts")
)
from riffsheet_lib import coverage, ledger  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
