"""`verify`: the claims of a judgment with their evidence, and `build --verified` applying a verifier's answers."""

import json
import os
import shutil
import sys
import tempfile
import unittest
import wave

from tests import clips
from tests.clips import CLIPS, cs, index, jpeg_size, judgment, ok, read, refused

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
from riffsheet_lib import constants, ledger, report, schema, sources, verify  # noqa: E402


def setUpModule():
    clips.setUpModule()


def texts(claims):
    return [(c["text"], c["source"]) for c in claims]


class Statements(unittest.TestCase):
    """Claims are found by build's own mark parser (sources.py): by their marks and by splitting prose after . ? or
    ! and a space, never by reading it."""

    def test_sources(self):
        p = sources.source_text
        self.assertEqual(p("zoom_1.00_00-00-50-50"), "seen:zoom_1.00_00-00-50-50")
        self.assertEqual(p(" seen:zoom_4.00_10.50_01@10.50 "), "seen:zoom_4.00_10.50_01@10.5")
        self.assertEqual(p("inferred:sound:3, loud:2,frames_1.00_2.00"), "inferred:sound:3,loud:2,frames_1.00_2.00")
        self.assertEqual(p("own:a spectrum, by eye"), "own:a spectrum, by eye")
        self.assertEqual(p("heard:whole"), "heard:whole")
        self.assertEqual(p("?"), "?")
        self.assertEqual(p("measured:cut:3"), "measured:cut:3")

    def test_prose_is_split_into_sentences(self):
        text = (
            "Close-up, static. She {wears  a\ncap|seen:shot_01}. Is it 2.5 s long? {Yes|?} it is! "
            "{A cut lands at 00:02.0|measured:cut:1}. The end"
        )
        got = sources.statements(text, True)
        self.assertEqual(
            texts(got),
            [
                ("Close-up, static.", None),
                ("wears a cap", "seen:shot_01"),
                ("Is it 2.5 s long?", None),
                ("Yes", "?"),
                ("A cut lands at 00:02.0", "measured:cut:1"),  # its words are the verifier's to check
                ("The end", None),
            ],
        )
        self.assertEqual(got[1]["sentence"], "She wears a cap.")  # a marked statement keeps the sentence it is in
        # build takes the marks out with the same words, white space squeezed
        self.assertEqual(sources.split_marks(text)[0].split(". ")[1], "She wears a cap")

    def test_a_sentence_after_a_mark_that_ends_one_is_a_claim(self):
        got = sources.statements("{She smiles.|seen:shot_01} Then she waves.", True)
        self.assertEqual(texts(got), [("She smiles.", "seen:shot_01"), ("Then she waves.", None)])
        self.assertNotIn("sentence", got[0])

    def test_a_sentence_that_says_more_than_its_marks_is_a_claim(self):
        """A sentence with four words or more outside its marks states something no mark covers: it is a claim,
        whole, before its marks, which stay claims of their own; words that only join marks do not make one. The
        words are counted, never read."""
        got = sources.statements(
            "Then {she smiles|seen:shot_01} and {waves|seen:shot_02}. "
            "{She smiles|seen:shot_01} while the crowd behind her cheers. [image:P1] {waves|?} at the door.",
            True,
        )
        self.assertEqual(
            texts(got),
            [
                ("she smiles", "seen:shot_01"),
                ("waves", "seen:shot_02"),
                ("She smiles while the crowd behind her cheers.", None),
                ("She smiles", "seen:shot_01"),
                ("[image:P1] waves at the door.", None),
                ("waves", "?"),
            ],
        )
        self.assertEqual(
            [[(m["text"], m["source"]) for m in c.get("marks") or []] for c in got if c["source"] is None],
            [[("She smiles", "seen:shot_01")], [("waves", "?")]],
        )

    def test_outside_prose_only_marked_statements_are_claims(self):
        self.assertEqual(texts(sources.statements("A woman. She {wears a cap|?}.", False)), [("wears a cap", "?")])


class Answers(unittest.TestCase):
    """How answers count: by claim, the less favorable of two, only while the claim reads as it did."""

    def test_answers(self):
        v = tempfile.mkdtemp(prefix="riffsheet-verify-")
        self.addCleanup(shutil.rmtree, v, True)
        claims = [
            {"claim": f"c{k}", "where": "segment 1", "text": f"Statement {k}.", "source": None, "time": [0, 2]}
            for k in range(1, 6)
        ]
        with open(os.path.join(v, "claims.json"), "w", encoding="utf-8") as f:
            json.dump(claims, f)
        answers = [
            {"claim": "c1", "verdict": "confirmed", "saw": ""},
            {"claim": "c1", "verdict": "refuted", "saw": "a blue cap"},
            {"claim": "c2", "verdict": "probably", "saw": ""},
            {"claim": "c3", "verdict": "cannot_tell", "saw": "too small"},
            {"claim": "c9", "verdict": "confirmed"},
            "not an answer",
        ]
        with open(os.path.join(v, "answers.json"), "w", encoding="utf-8") as f:
            json.dump(answers, f)
        now = [dict(c) for c in claims]
        now[3]["text"] = "Statement 4, rewritten."  # changed after the verifier was given it
        A = verify.Answers(v)
        self.assertEqual(
            [A.verdict(c) for c in now],
            [
                ("refuted", "a blue cap", ""),
                ("unchecked", "", verify.NO_ANSWER),
                ("cannot_tell", "too small", ""),
                ("unchecked", "", verify.CHANGED),
                ("unchecked", "", verify.NO_ANSWER),
            ],
        )
        self.assertTrue(any("c1 has answers that disagree" in m for m in A.msgs), A.msgs)
        self.assertTrue(any("'probably'" in m for m in A.msgs), A.msgs)
        self.assertTrue(any(m.startswith("2 answer(s) name no claim") for m in A.msgs), A.msgs)

    def test_a_sentence_whose_marks_changed_is_unchecked(self):
        """A sentence that says more than its marks is answered with its marks' evidence: when only a source inside
        it changes, its evidence changed, so its old answer no longer counts."""
        v = tempfile.mkdtemp(prefix="riffsheet-verify-")
        self.addCleanup(shutil.rmtree, v, True)
        given = {
            "claim": "c1",
            "where": "segment 1",
            "text": "She smiles while the crowd behind her cheers.",
            "source": None,
            "marked": [{"text": "She smiles", "source": "seen:shot_01"}],
            "time": [0, 2],
        }
        with open(os.path.join(v, "claims.json"), "w", encoding="utf-8") as f:
            json.dump([given], f)
        with open(os.path.join(v, "answers.json"), "w", encoding="utf-8") as f:
            json.dump([{"claim": "c1", "verdict": "confirmed", "saw": ""}], f)
        moved = dict(given, marked=[{"text": "She smiles", "source": "seen:shot_02"}])
        self.assertEqual(verify.Answers(v).verdict(moved), ("unchecked", "", verify.CHANGED))
        self.assertEqual(verify.Answers(v).verdict(dict(given)), ("confirmed", "", ""))

    def test_first_line_of_the_account(self):
        line = report.verification_line

        def claim(verdict, why=None):
            c = {"where": "x", "text": "y", "source": None, "time": [0, 1], "verdict": verdict}
            return dict(c, why=why) if why else c

        self.assertEqual(
            line(verify.verification_record([{"_verdict": "unchecked", "_saw": "", "_why": sources.NOT_GIVEN,
                                              "where": "x", "text": "y", "source": None, "time": [0, 1]}], False)),
            "**Verification.** Did not run: its 1 statement was not given to an independent verifier. The statements "
            "below are the agent's, checked only by the tool's own checks (Open checks lists what those found).",
        )  # fmt: skip
        self.assertEqual(
            line({"state": "ran", "statements": 0}),
            "**Verification.** Nothing to verify: this account holds no statement for an independent verifier.",
        )
        ver = {"state": "ran", "statements": 2, "confirmed": 2, "uncertain": 0, "refuted": 0, "unchecked": 0}
        self.assertEqual(
            line(dict(ver, claims=[claim("confirmed"), claim("confirmed")])),
            "**Verification.** 2 statements given to an independent verifier: 2 confirmed, 0 refuted, 0 uncertain "
            "(the verifier could not tell), 0 not checked.",
        )


class Verify(unittest.TestCase):
    """verify and build --verified on a scan of the main clip, with its ledger and sound windows as scan writes them."""

    @classmethod
    def setUpClass(cls):
        cls.d = os.path.join(clips.WORK, "scan verify")
        steps = (
            ("scan", CLIPS["main"], "--out", cls.d, "--transcript", CLIPS["main_transcript"]),
            ("text", cls.d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap"),
            ("element", cls.d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"),
            ("zoom", cls.d, "--at", "3.0", "--at", "3.5", "--box", "0.1,0.2,0.6,0.7"),
            ("frames", cls.d, "--from", "2.3", "--to", "2.6", "--name", "moves"),
            ("track", cls.d, "--box", "0.05,0.75,0.95,0.88", "--from", "2.1", "--to", "2.6", "--name", "hello"),
        )
        for args in steps:
            r = cs(*args)
            if r.returncode:
                raise RuntimeError(r.stderr)
        cls.ids = clips.caption_ids(cls.d)
        z = [f for f in index(cls.d)["followups"] if f.get("cmd") == "zoom"][-1]
        cls.zoom = os.path.basename(z["images"][0]["path"])[:-4]
        # the caption pops on in one frame, so `track` measures it holding, with no movement: a movement item of
        # that run, in the shape `track` writes one, for a claim to cite
        cls.move = "move:hello:1"
        summary = "hello: 2.267-2.300 enter, 1 frame: scale 0.700 to 1.000; ease [0.0, 0.0, 1.0, 1.0]"
        values = [("count", "frames", 1), ("time", "duration", 0.033)]
        item = ledger.item(cls.move, "move", (2.267, 2.3), summary, values)
        ledger.add(cls.d, [item], prefix="move:hello:")
        cls.ledger = {it["id"]: it for it in json.loads(read(os.path.join(cls.d, "ledger.json")))}
        cls.sound = json.loads(read(os.path.join(cls.d, "sound.json")))
        cls.own = os.path.join(clips.WORK, "my frame.jpg")
        shutil.copyfile(os.path.join(cls.d, "shots", "shot_03.jpg"), cls.own)

    def write(self, name, j):
        p = os.path.join(clips.WORK, name + ".json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(j, f)
        return p

    def test_claims_and_their_evidence(self):
        hello = self.ids[0]
        j = judgment("", *self.ids)
        j["segments"][0]["text"] = (
            "A test pattern plays. {A tone sounds under the bars|inferred:sound:1}; "
            "{the cut lands at 00:02.0|measured:cut:1}."
        )
        j["segments"][1]["text"] = (
            f"Bars stand on a {{table|{self.zoom}@3.00}}. They {{hold still|moves}}. "
            f"{{HELLO pops in|inferred:state:cap:{hello},{self.move}}}! The voice says hello world [voice:vs1]."
        )
        j["segments"][2]["text"] = (
            "Cells swarm while a red block shows. {A bell rings|heard:whole}. "
            "{Nothing moves at 00:05.0|own:the overview, by eye}. {A logo shows|seen:zoom_9.99_none}. "
            f"{{The block is red|seen:{self.own}}}."
        )
        j["people"] = [{"id": "narrator", "semantic": "A voice {in a red cap|?}.", "time": [0, "end"]}]
        j["graphics"][0]["description"] = "{a red block|seen:shot_03}"
        j["report"]["swappable"] = ["{the tone|?}"]
        v = os.path.join(clips.WORK, "verify claims")
        r = cs("verify", self.d, "--judgment", self.write("verify claims", j), "--out", v)
        ok(self, r)
        claims = json.loads(read(os.path.join(v, "claims.json")))
        s1, s2, s3 = "segment 1 [00:00.0-00:02.0]", "segment 2 [00:02.0-00:04.0]", "segment 3 [00:04.0-00:06.0]"
        red = next(c["time"] for c in claims if c["where"] == "graphic red_box")
        self.assertEqual(
            [(c["claim"], c["where"], c["text"], c["source"], c["time"]) for c in claims],
            [
                ("c1", "person narrator", "in a red cap", "?", [0.0, 6.0]),
                ("c2", "graphic red_box", "a red block", "seen:shot_03", red),
                ("c3", s1, "A test pattern plays.", None, [0.0, 2.0]),
                ("c4", s1, "A tone sounds under the bars", "inferred:sound:1", [0.0, 2.0]),
                ("c5", s1, "the cut lands at 00:02.0", "measured:cut:1", [0.0, 2.0]),
                ("c6", s2, "Bars stand on a table.", None, [2.0, 4.0]),
                ("c7", s2, "table", f"seen:{self.zoom}@3", [2.0, 4.0]),
                ("c8", s2, "hold still", "seen:moves", [2.0, 4.0]),
                ("c9", s2, "HELLO pops in", f"inferred:state:cap:{hello},{self.move}", [2.0, 4.0]),
                ("c10", s2, "The voice says hello world [voice:vs1].", None, [2.0, 4.0]),
                ("c11", s3, "Cells swarm while a red block shows.", None, [4.0, 6.0]),
                ("c12", s3, "A bell rings", "heard:whole", [4.0, 6.0]),
                ("c13", s3, "Nothing moves at 00:05.0", "own:the overview, by eye", [4.0, 6.0]),
                ("c14", s3, "A logo shows", "seen:zoom_9.99_none", [4.0, 6.0]),
                ("c15", s3, "The block is red", f"seen:{self.own}", [4.0, 6.0]),
                ("c16", "report swappable[0]", "the tone", "?", [0.0, 6.0]),
            ],
        )
        self.assertFalse([k for c in claims for k in c if k.startswith("_")])
        c = {x["claim"]: x for x in claims}
        self.assertEqual(c["c7"]["at"], 3.0)
        self.assertEqual(c["c4"]["sentence"], "A tone sounds under the bars; the cut lands at 00:02.0.")

        def pack(cid, k=0):
            return os.path.join(v, c[cid]["pack"][k])

        # a cited view goes in the pack as it is
        for cid, src in (
            ("c2", os.path.join(self.d, "shots", "shot_03.jpg")),
            ("c7", os.path.join(self.d, "look", self.zoom + ".jpg")),
            ("c8", os.path.join(self.d, "look", "moves.jpg")),
            ("c15", self.own),
        ):
            self.assertEqual(len(c[cid]["pack"]), 1, c[cid])
            with open(pack(cid), "rb") as a, open(src, "rb") as b:
                self.assertEqual(a.read(), b.read(), cid)
        self.assertEqual(c["c15"]["pack"], ["packs/my frame.jpg"])
        # a movement `track` measured: its evidence sheet, with the items it cites as measured
        self.assertEqual(c["c9"]["pack"], ["packs/hello.jpg"])
        self.assertEqual([x["id"] for x in c["c9"]["cites"]], [f"state:cap:{hello}", self.move])
        self.assertEqual(c["c9"]["cites"][1]["summary"], self.ledger[self.move]["summary"])
        # a sentence that says more than its mark: whole, with the mark's evidence and frames over its stretch
        self.assertEqual(c["c6"]["marked"], [{"text": "table", "source": f"seen:{self.zoom}@3"}])
        self.assertEqual(c["c6"]["pack"][0], c["c7"]["pack"][0])
        self.assertTrue(c["c6"]["pack"][1].startswith("packs/frames"), c["c6"])
        self.assertTrue(c["c6"]["moments"])
        # a measured statement: what it cites, as text (its summary and every value measured), no picture, so the
        # verifier checks the words against the measurement
        self.assertEqual(c["c5"]["pack"], ["packs/measured_cut_1.txt"])
        self.assertEqual([x["id"] for x in c["c5"]["cites"]], ["cut:1"])
        self.assertNotIn("moments", c["c5"])
        told = read(pack("c5")).splitlines()
        self.assertEqual(told[0], "cut:1 (cut), 2.000 s")
        self.assertEqual(told[1], self.ledger["cut:1"]["summary"])
        self.assertEqual(told[2], verify.VALUES_HEAD)
        self.assertIn("  cut:1 start: 2 s", told)
        # a sound claim: the sound of the cited items' window, 0.5 s either side, and the numbers measured there (the
        # first pause runs to the start of the first word, 2.3 s)
        self.assertEqual(c["c4"]["pack"], ["packs/sound_00.00_02.80.wav", "packs/sound_00.00_02.80.json"])
        self.assertEqual([x["id"] for x in c["c4"]["cites"]], ["sound:1"])
        self.assertEqual(c["c4"]["cites"][0]["measured"], self.sound[0])
        with wave.open(pack("c4")) as w:
            self.assertEqual((w.getnchannels(), w.getframerate()), (1, 32000))
            self.assertAlmostEqual(w.getnframes() / w.getframerate(), 2.80, delta=0.05)
        nums = json.loads(read(pack("c4", 1)))
        self.assertEqual(nums["window"], [0.0, 2.8])
        self.assertTrue(nums["level_dbfs_per_100ms"])
        self.assertTrue(all(0.0 <= t < 2.8 for t, _ in nums["level_dbfs_per_100ms"]))
        self.assertEqual([x["id"] for x in nums["sound_windows"]], ["sound:1", "sound:2", "sound:3"])
        self.assertEqual([x["word"] for x in nums["words_recognized"]], ["hello"])
        # a heard: clip that listen did not cut: the statement's own stretch, and a note saying so
        self.assertEqual(c["c12"]["pack"][0], "packs/sound_04.00_06.00.wav")
        self.assertIn("'whole' is not one `listen` cut", c["c12"]["note"])
        self.assertIn("'zoom_9.99_none' is not in the scan folder", c["c14"]["note"])
        # every other claim: a few frames over its stretch, on sheets shared between claims
        framed = [x for x in claims if "moments" in x and not x.get("marked")]
        self.assertEqual([x["claim"] for x in framed], ["c1", "c3", "c10", "c11", "c13", "c14", "c16"])
        for x in framed:
            self.assertTrue(1 <= len(x["moments"]) <= verify.PACK_MOMENTS, x)
            self.assertTrue(all(x["time"][0] <= t < x["time"][1] for t in x["moments"]), x)
            self.assertTrue(all(p.startswith("packs/frames") for p in x["pack"]), x)
        sheets = sorted({p for x in framed for p in x["pack"]})
        self.assertLess(len(sheets), len(framed))
        for p in sheets:
            w, h = jpeg_size(os.path.join(v, p))
            self.assertTrue(w <= constants.MAX_SIDE and h <= constants.MAX_SIDE and w * h <= constants.MAX_PIXELS)
            self.assertGreaterEqual(h, verify.PACK_SIDE)  # cells PACK_SIDE px on their long side (the clip is upright)
        self.assertEqual(
            sorted(os.listdir(os.path.join(v, "packs"))),
            sorted({os.path.basename(p) for x in claims for p in x["pack"]}),
        )
        guide = read(os.path.join(v, "README.md"))
        self.assertIn("16 statements", guide)
        self.assertIn("answers.json", guide)
        self.assertNotIn(self.d, guide)
        self.assertIn("verify: 16 claim(s) in", r.stdout)
        self.assertIn(
            "1 measured statement(s), 11 other marked statement(s), 1 sentence(s) that say more than their marks, 3 "
            "sentence(s) of prose",
            r.stdout,
        )
        self.assertIn(f"NOTE c14 ({s3})", r.stdout)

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

    def test_answers_go_into_the_riffsheet(self):
        j = judgment("Bars stand on a {table|shot_02}. They sit on a {bench|?}.", *self.ids)
        jp = self.write("verify build", j)
        v = os.path.join(clips.WORK, "verify build")
        ok(self, cs("verify", self.d, "--judgment", jp, "--out", v))
        claims = json.loads(read(os.path.join(v, "claims.json")))
        self.assertEqual(
            texts(claims),
            [
                ("A test pattern plays; a hard cut at 00:02.0.", None),
                ("Bars stand on a table.", None),
                ("table", "seen:shot_02"),
                ("They sit on a bench.", None),
                ("bench", "?"),
                ("The voice says hello world [voice:vs1]; a hard cut at 00:04.0.", None),
                ("Cells swarm while a red block shows.", None),
            ],
        )
        with open(os.path.join(v, "answers.json"), "w", encoding="utf-8") as f:
            json.dump(
                [
                    {"claim": "c1", "verdict": "refuted", "saw": "a still card, not a pattern that plays"},
                    {"claim": "c3", "verdict": "confirmed", "saw": ""},
                    {"claim": "c5", "verdict": "confirmed", "saw": ""},
                    {"claim": "c6", "verdict": "cannot_tell", "saw": "no sound in the pack"},
                ],
                f,
            )
        out = os.path.join(clips.WORK, "verify build out")
        r = cs("build", self.d, "--judgment", jp, "--verified", v, "--out", out)
        ok(self, r)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        self.assertEqual(schema.validate(A, schema.ANALYSIS_SCHEMA), [])
        ver = A["_local"]["verification"]
        self.assertEqual(
            {k: ver[k] for k in ("state", "statements", "confirmed", "uncertain", "refuted", "unchecked")},
            {"state": "ran", "statements": 7, "confirmed": 2, "uncertain": 1, "refuted": 1, "unchecked": 3},
        )
        self.assertEqual(
            [x["verdict"] for x in ver["claims"]],
            ["refuted", "unchecked", "confirmed", "unchecked", "confirmed", "cannot_tell", "unchecked"],
        )
        self.assertEqual(ver["claims"][6]["why"], verify.NO_ANSWER)
        # refuted: an open check, with what the verifier saw
        refuted_ = [p for p in A["_local"]["checks"] if p.startswith("REFUTED")]
        self.assertEqual(len(refuted_), 1)
        self.assertIn("a still card, not a pattern that plays", refuted_[0])
        self.assertIn("REFUTED by the verifier, segment 1 [00:00.0-00:02.0]", r.stdout)
        self.assertIn("VERIFICATION (", r.stdout)
        # could not tell: it goes out uncertain; the {bench|?} the verifier confirmed no longer does
        unc = A["_prose_segments"][1]["claims"]["uncertain"]
        self.assertEqual(unc, [sources.COULD_NOT_TELL + claims[5]["text"]])
        md = read(os.path.join(out, "riffsheet.md"))
        lines = md.splitlines()
        self.assertEqual(lines[0], "# main clip")
        self.assertEqual(
            lines[2],
            "**Verification.** 7 statements given to an independent verifier: 2 confirmed, 1 refuted (under Open "
            "checks), 1 uncertain (the verifier could not tell), 3 not checked (no answer).",
        )
        self.assertIn("a still card, not a pattern that plays", md[md.index("## Open checks") :])
        self.assertIn("could not tell: The voice says", md[md.index("## Marked uncertain") :])
        self.assertNotIn("bench", md[md.index("## Marked uncertain") :])

        # a statement changed after the verifier saw it is unchecked; the other answers still count
        j["segments"][1]["text"] = j["segments"][1]["text"].replace("hello world", "hello, world")
        r = cs("build", self.d, "--judgment", self.write("verify build", j), "--verified", v, "--out", out)
        ok(self, r)
        ver = json.loads(read(os.path.join(out, "riffsheet.json")))["_local"]["verification"]
        self.assertEqual((ver["confirmed"], ver["refuted"], ver["uncertain"], ver["unchecked"]), (2, 1, 0, 4))
        self.assertEqual(
            read(os.path.join(out, "riffsheet.md")).splitlines()[2],
            "**Verification.** 7 statements given to an independent verifier: 2 confirmed, 1 refuted (under Open "
            f"checks), 0 uncertain (the verifier could not tell), 4 not checked (3 no answer, 1 {verify.CHANGED}).",
        )

        # without --verified nothing is verified, a {words|?} statement goes out uncertain, and riffsheet.md says
        # so first
        r = cs("build", self.d, "--judgment", jp, "--out", out)
        ok(self, r)
        self.assertIn("VERIFICATION: not run", r.stdout)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        self.assertEqual(A["_local"]["verification"]["state"], "not_run")
        self.assertEqual(A["_local"]["verification"]["unchecked"], 7)
        self.assertEqual(A["_prose_segments"][1]["claims"]["uncertain"], [sources.MARKED_UNCERTAIN + "bench"])
        self.assertEqual(
            read(os.path.join(out, "riffsheet.md")).splitlines()[2],
            "**Verification.** Did not run: none of its 7 statements was given to an independent verifier. The "
            "statements below are the agent's, checked only by the tool's own checks (Open checks lists what those "
            "found).",
        )
        refused(self, cs("build", self.d, "--judgment", jp, "--verified", out, "--out", out), "no claims.json")

    def test_every_field_with_marks_gives_claims_and_their_verdicts(self):
        """Marks in a caption's and a graphic's text and in the report become claims too; one the verifier could not
        tell goes out uncertain there as in prose."""
        j = judgment("Bars stand still.", *self.ids)
        j["captions"][0]["semantic"] = "the {spoken words|seen:moves}"
        j["graphics"][0]["semantic"] = "a {marker|seen:shot_03}"
        j["objects"] = [{"id": "block", "semantic": "a {red block|?}", "description": "{square|seen:shot_03}"}]
        j["report"]["why_it_holds"] = "{It changes every two seconds|inferred:cut:1,cut:2}."
        jp = self.write("verify fields", j)
        v = os.path.join(clips.WORK, "verify fields")
        ok(self, cs("verify", self.d, "--judgment", jp, "--out", v))
        claims = json.loads(read(os.path.join(v, "claims.json")))
        marked = [(c["where"], c["text"]) for c in claims if c["source"]]
        self.assertEqual(
            marked,
            [
                ("caption caption_vs1", "spoken words"),
                ("graphic red_box semantic", "marker"),
                ("object block", "square"),
                ("object block semantic", "red block"),
                ("report why_it_holds", "It changes every two seconds"),
            ],
        )
        cid = {w: c["claim"] for c in claims for w in [(c["where"], c["text"])]}
        with open(os.path.join(v, "answers.json"), "w", encoding="utf-8") as f:
            json.dump(
                [
                    {"claim": cid[("caption caption_vs1", "spoken words")], "verdict": "cannot_tell", "saw": "small"},
                    {"claim": cid[("report why_it_holds", "It changes every two seconds")], "verdict": "cannot_tell"},
                    {"claim": cid[("object block semantic", "red block")], "verdict": "confirmed"},
                ],
                f,
            )
        out = os.path.join(clips.WORK, "verify fields out")
        ok(self, cs("build", self.d, "--judgment", jp, "--verified", v, "--out", out))
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        ents = {e["id"]: e for e in A["scene_entities"]}
        self.assertIn(sources.COULD_NOT_TELL + "spoken words", ents["caption_vs1"]["_notes"])
        self.assertNotIn("_notes", ents["block"])  # its {red block|?} the verifier confirmed
        self.assertEqual(
            A["_local"]["report_uncertain"],
            ["why it holds: " + sources.COULD_NOT_TELL + "It changes every two seconds"],
        )
        md = read(os.path.join(out, "riffsheet.md"))
        unc = md[md.index("## Marked uncertain") :]
        self.assertIn("the caption “HELLO WORLD”: " + sources.COULD_NOT_TELL + "spoken words", unc)
        self.assertIn("why it holds: " + sources.COULD_NOT_TELL + "It changes every two seconds", unc)


if __name__ == "__main__":
    unittest.main()
