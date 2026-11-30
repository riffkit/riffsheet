"""`verify`: the claims of a judgment with their evidence."""

import json
import os
import shutil
import sys
import unittest
import wave

from tests import clips
from tests.clips import CLIPS, cs, index, jpeg_size, judgment, ok, read, refused

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
from riffsheet_lib import constants, verify  # noqa: E402


def setUpModule():
    clips.setUpModule()


def texts(claims):
    return [(c["text"], c["source"]) for c in claims]


class Statements(unittest.TestCase):
    """Claims are found by their marks and by splitting prose after . ? or ! and a space, never by reading it."""

    def test_sources(self):
        p = verify.parse_source
        self.assertEqual(p("zoom_1.00_00-00-50-50"), ("seen", ["zoom_1.00_00-00-50-50"], None))
        self.assertEqual(p(" seen:zoom_4.00_10.50_01@10.5 "), ("seen", ["zoom_4.00_10.50_01"], 10.5))
        self.assertEqual(
            p("inferred:sound:3, loud:2,frames_1.00_2.00"),
            ("inferred", ["sound:3", "loud:2", "frames_1.00_2.00"], None),
        )
        self.assertEqual(p("own:a spectrum, by eye"), ("own", ["a spectrum, by eye"], None))
        self.assertEqual(p("heard:whole"), ("heard", ["whole"], None))
        self.assertEqual(p("?"), ("?", [], None))
        self.assertEqual(p("measured:cut:3")[0], "measured")

    def test_prose_is_split_into_sentences(self):
        text = (
            "Close-up, static. She {wears a cap|seen:shot_01}. Is it 2.5 s long? {Yes|?} it is! "
            "{A cut lands at 00:02.0|measured:cut:1}. The end"
        )
        got = verify.statements(text, True)
        self.assertEqual(
            texts(got),
            [
                ("Close-up, static.", None),
                ("wears a cap", "seen:shot_01"),
                ("Is it 2.5 s long?", None),
                ("Yes", "?"),
                ("The end", None),
            ],
        )
        self.assertEqual(got[1]["sentence"], "She wears a cap.")  # a marked statement keeps the sentence it is in

    def test_a_sentence_after_a_mark_that_ends_one_is_a_claim(self):
        got = verify.statements("{She smiles.|seen:shot_01} Then she waves.", True)
        self.assertEqual(texts(got), [("She smiles.", "seen:shot_01"), ("Then she waves.", None)])
        self.assertNotIn("sentence", got[0])

    def test_outside_prose_only_marked_statements_are_claims(self):
        self.assertEqual(texts(verify.statements("A woman. She {wears a cap|?}.", False)), [("wears a cap", "?")])


class Verify(unittest.TestCase):
    """verify on a scan of the main clip, with a ledger and sound windows written beside it."""

    @classmethod
    def setUpClass(cls):
        cls.d = os.path.join(clips.WORK, "scan verify")
        steps = (
            ("scan", CLIPS["main"], "--out", cls.d, "--transcript", CLIPS["main_transcript"]),
            ("text", cls.d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap"),
            ("element", cls.d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"),
            ("zoom", cls.d, "--at", "3.0", "--at", "3.5", "--box", "0.1,0.2,0.6,0.7"),
            ("frames", cls.d, "--from", "2.3", "--to", "2.6", "--name", "moves"),
        )
        for args in steps:
            r = cs(*args)
            if r.returncode:
                raise RuntimeError(r.stderr)
        cls.ids = clips.caption_ids(cls.d)
        z = [f for f in index(cls.d)["followups"] if f.get("cmd") == "zoom"][-1]
        cls.zoom = os.path.basename(z["images"][0]["path"])[:-4]
        # the ledger and the sound windows other commands write; here as the format gives them
        with open(os.path.join(cls.d, "ledger.json"), "w", encoding="utf-8") as f:
            json.dump(
                [
                    {"id": "cut:1", "kind": "cut", "time": [2.0, 2.0], "summary": "cut at 2.000"},
                    {"id": "state:cap:T2", "kind": "state", "time": [2.3, 3.0], "summary": "caption state"},
                    {"id": "loud:1", "kind": "loud", "time": [4.5, 4.5], "summary": "loudness peak"},
                ],
                f,
            )
        cls.sound = {"id": "sound:1", "from": 2.5, "to": 3.5, "bed_db": -30.0, "continuous": True}
        with open(os.path.join(cls.d, "sound.json"), "w", encoding="utf-8") as f:
            json.dump([cls.sound], f)
        cls.own = os.path.join(clips.WORK, "my frame.jpg")
        shutil.copyfile(os.path.join(cls.d, "shots", "shot_03.jpg"), cls.own)

    def write(self, name, j):
        p = os.path.join(clips.WORK, name + ".json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(j, f)
        return p

    def test_claims_and_their_evidence(self):
        j = judgment("", *self.ids)
        j["segments"][0]["text"] = (
            "A test pattern plays. {A tone sounds under the bars|inferred:sound:1,loud:1}; "
            "{the cut lands at 00:02.0|measured:cut:1}."
        )
        j["segments"][1]["text"] = (
            f"Bars stand on a {{table|{self.zoom}@3.0}}. They {{hold still|moves}}. "
            "{HELLO pops in|inferred:state:cap:T2}! The voice says hello world [voice:vs1]."
        )
        j["segments"][2]["text"] = (
            "Cells swarm while a red block shows. {A bell rings|heard:whole}. "
            "{Nothing moves at 00:05.0|own:the overview, by eye}. {A logo shows|seen:zoom_9.99_none}. "
            f"{{The block is red|seen:{self.own}}}."
        )
        j["people"] = [{"id": "narrator", "semantic": "A voice {in a red cap|?}.", "time": [0, "end"]}]
        v = os.path.join(clips.WORK, "verify claims")
        r = cs("verify", self.d, "--judgment", self.write("verify claims", j), "--out", v)
        ok(self, r)
        claims = json.loads(read(os.path.join(v, "claims.json")))
        self.assertEqual(
            [(c["claim"], c["where"], c["text"], c["source"], c["time"]) for c in claims],
            [
                ("c1", "segments[0].text", "A test pattern plays.", None, [0.0, 2.0]),
                ("c2", "segments[0].text", "A tone sounds under the bars", "inferred:sound:1,loud:1", [0.0, 2.0]),
                ("c3", "segments[1].text", "table", f"seen:{self.zoom}@3", [2.0, 4.0]),
                ("c4", "segments[1].text", "hold still", "seen:moves", [2.0, 4.0]),
                ("c5", "segments[1].text", "HELLO pops in", "inferred:state:cap:T2", [2.0, 4.0]),
                ("c6", "segments[1].text", "The voice says hello world [voice:vs1].", None, [2.0, 4.0]),
                ("c7", "segments[2].text", "Cells swarm while a red block shows.", None, [4.0, 6.0]),
                ("c8", "segments[2].text", "A bell rings", "heard:whole", [4.0, 6.0]),
                ("c9", "segments[2].text", "Nothing moves at 00:05.0", "own:the overview, by eye", [4.0, 6.0]),
                ("c10", "segments[2].text", "A logo shows", "seen:zoom_9.99_none", [4.0, 6.0]),
                ("c11", "segments[2].text", "The block is red", f"seen:{self.own}", [4.0, 6.0]),
                ("c12", "people[0].semantic", "in a red cap", "?", [0.0, 6.0]),
            ],
        )
        self.assertFalse([k for c in claims for k in c if k.startswith("_")])
        c = {x["claim"]: x for x in claims}
        self.assertEqual(c["c3"]["at"], 3.0)
        self.assertEqual(c["c2"]["sentence"], "A tone sounds under the bars; the cut lands at 00:02.0.")

        def pack(cid, k=0):
            return os.path.join(v, c[cid]["pack"][k])

        # a cited view goes in the pack as it is
        for cid, src in (
            ("c3", os.path.join(self.d, "look", self.zoom + ".jpg")),
            ("c4", os.path.join(self.d, "look", "moves.jpg")),
            ("c11", self.own),
        ):
            self.assertEqual(len(c[cid]["pack"]), 1, c[cid])
            with open(pack(cid), "rb") as a, open(src, "rb") as b:
                self.assertEqual(a.read(), b.read(), cid)
        self.assertEqual(c["c11"]["pack"], ["packs/my frame.jpg"])
        # a sound claim: the sound of the cited items' window, 0.5 s either side, and the numbers measured there
        self.assertEqual(c["c2"]["pack"], ["packs/sound_02.00_05.00.wav", "packs/sound_02.00_05.00.json"])
        self.assertEqual([x["id"] for x in c["c2"]["cites"]], ["sound:1", "loud:1"])
        self.assertEqual(c["c2"]["cites"][0]["measured"], self.sound)
        with wave.open(pack("c2")) as w:
            self.assertEqual((w.getnchannels(), w.getframerate()), (1, 32000))
            self.assertAlmostEqual(w.getnframes() / w.getframerate(), 3.0, delta=0.05)
        nums = json.loads(read(pack("c2", 1)))
        self.assertEqual(nums["window"], [2.0, 5.0])
        self.assertTrue(nums["level_dbfs_per_100ms"])
        self.assertTrue(all(2.0 <= t < 5.0 for t, _ in nums["level_dbfs_per_100ms"]))
        self.assertEqual(nums["sound_windows"], [self.sound])
        self.assertEqual([x["word"] for x in nums["words_recognized"]], ["hello", "world"])
        # a heard: clip that listen did not cut: the statement's own stretch, and a note saying so
        self.assertEqual(c["c8"]["pack"][0], "packs/sound_04.00_06.00.wav")
        self.assertIn("'whole' is not one `listen` cut", c["c8"]["note"])
        self.assertIn("'zoom_9.99_none' is not in the scan folder", c["c10"]["note"])
        # every other claim: a few frames over its stretch, on sheets shared between claims
        framed = [x for x in claims if "moments" in x]
        self.assertEqual([x["claim"] for x in framed], ["c1", "c5", "c6", "c7", "c9", "c10", "c12"])
        self.assertEqual(
            c["c5"]["cites"], [{"id": "state:cap:T2", "kind": "state", "time": [2.3, 3.0], "summary": "caption state"}]
        )
        for x in framed:
            self.assertTrue(1 <= len(x["moments"]) <= verify.PACK_MOMENTS, x)
            self.assertTrue(all(x["time"][0] <= t < x["time"][1] for t in x["moments"]), x)
            self.assertTrue(all(p.startswith("packs/frames") for p in x["pack"]), x)
        sheets = sorted({p for x in framed for p in x["pack"]})
        self.assertLess(len(sheets), len(framed))
        for p in sheets:
            w, h = jpeg_size(os.path.join(v, p))
            self.assertTrue(w <= constants.MAX_SIDE and h <= constants.MAX_SIDE and w * h <= constants.MAX_PIXELS)
            self.assertGreaterEqual(h, 480)  # cells 480 px on their long side (the clip is upright)
        self.assertEqual(
            sorted(os.listdir(os.path.join(v, "packs"))),
            sorted({os.path.basename(p) for x in claims for p in x["pack"]}),
        )
        guide = read(os.path.join(v, "README.md"))
        self.assertIn("12 statements", guide)
        self.assertIn("answers.json", guide)
        self.assertNotIn(self.d, guide)
        self.assertIn("verify: 12 claim(s)", r.stdout)
        self.assertIn("NOTE c10", r.stdout)

    def test_each_run_starts_the_folder_afresh(self):
        j = judgment("Bars stand still.", *self.ids)
        jp = self.write("verify fresh", j)
        v = os.path.join(clips.WORK, "verify fresh")
        ok(self, cs("verify", self.d, "--judgment", jp, "--out", v))
        for name in ("answers.json", os.path.join("packs", "stale.jpg"), "notes.txt"):
            with open(os.path.join(v, name), "w", encoding="utf-8") as f:
                f.write("[]")
        r = cs("verify", self.d, "--judgment", jp, "--out", v)
        ok(self, r)
        self.assertFalse(os.path.exists(os.path.join(v, "answers.json")))
        self.assertFalse(os.path.exists(os.path.join(v, "packs", "stale.jpg")))
        self.assertTrue(os.path.exists(os.path.join(v, "notes.txt")))
        self.assertIn("notes.txt", r.stdout)
        refused(self, cs("verify", self.d, "--judgment", jp, "--out", self.d), "no claims.json")


if __name__ == "__main__":
    unittest.main()
