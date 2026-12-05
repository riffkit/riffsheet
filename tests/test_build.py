"""What `build` writes from readings and an account, and what it refuses, run on the main clip's scan."""

import json
import os
import shlex
import shutil
import sys
import unittest

from tests import clips
from tests.clips import CLIPS, TOOL, MainClipCase, cs, index, ok, read, refused, scan

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
import riffsheet_lib  # noqa: E402
import riffsheet_lib.build  # noqa: E402
import riffsheet_lib.compare  # noqa: E402
import riffsheet_lib.scandir  # noqa: E402
import riffsheet_lib.schema  # noqa: E402


def setUpModule():
    clips.setUpModule()


def doc(out):
    return json.loads(read(os.path.join(out, "riffsheet.json")))


class Build(MainClipCase):
    """riffsheet.md is the account as written with the measured tables in place; riffsheet.json holds what `compare`
    reads; a problem in the readings' structure writes nothing."""

    def test_the_account_with_the_tables_in_place(self):
        r, out = self.build("plain")
        ok(self, r)
        md = read(os.path.join(out, "riffsheet.md"))
        L = md.splitlines()
        self.assertEqual(L[0], "# main clip")
        self.assertEqual(L[2], "6.0 s · 3 shots · one picture at a time · spoken as voiceover (en) · 1 spoken line")
        # the account's own words, verbatim, in its own order, the placeholders replaced
        for line in clips.ACCOUNT.splitlines():
            if line and not line.startswith("{{"):
                self.assertIn(line + "\n", md)
        self.assertNotIn("{{", md)
        self.assertLess(md.index("## Shots"), md.index("| Shot | Time |"), md)
        self.assertLess(md.index("| Shot | Time |"), md.index("## Spoken lines"))
        self.assertIn("| S2 | 2.000–4.000 s | cut; another picture |", md)
        self.assertIn("| S3 | 4.000–6.000 s | cut; another picture |", md)
        self.assertIn("| vs1 | ~00:02.30–~00:03.40 | a narrator | voiceover |", md)
        self.assertIn("- vs1: hello ~2.30 · world ~3.00", md)
        # the voice is not measured (the drawn tone holds nothing above 4 kHz): the line's times are the recognizer's,
        # and riffsheet.json says so as riffsheet.md does
        line = doc(out)["audio"]["voice_segments"][0]
        self.assertEqual(line["_src"], {"time_range": "recognizer", "text": "measured"})
        self.assertIn("| caption_vs1 | “HELLO” | 2.300 s | 3.000 s | measured (T", md)
        self.assertIn("| caption_vs1 | “WORLD” | 3.000 s | 3.700 s | measured (T", md)
        self.assertRegex(
            md,
            r"\| red_box \| a red block \| 0\.1\d\d,0\.1\d\d,0\.3\d\d,0\.2\d\d \| 4\.500 s \| 5\.500 s \| measured \|",
        )
        self.assertIn("- red_box: a flat red block.", md)
        self.assertIn("A steady drawn tone under the voice, inferred from the numbers.\n", md)
        self.assertIn("- Loudness: integrated", md)
        self.assertNotIn("## Checks", md)  # no time was read: nothing to check
        A = doc(out)
        self.assertEqual(A["format_version"], riffsheet_lib.FORMAT_VERSION)
        self.assertEqual(A["account"], clips.ACCOUNT)
        self.assertEqual(riffsheet_lib.schema.validate(A, riffsheet_lib.schema.ANALYSIS_SCHEMA), [])
        # what compare reads: the cuts, the scan, the duration, the captions and graphics with their times
        caps, grs = riffsheet_lib.compare.original_items(A)
        self.assertEqual(
            [(c["text"], c["on"], c["off"], c["times"]) for c in caps], [("HELLO WORLD", 2.3, 3.7, "measured")]
        )
        self.assertEqual([(g["id"], g["on"], g["off"], g["times"]) for g in grs], [("red_box", 4.5, 5.5, "measured")])
        self.assertEqual(A["_local"]["cuts"], [2.0, 4.0])
        self.assertIn("CHECKS: 0 time(s) you read, set against the same item's measured edge: 0 agree, 0 differ, 0 not "
                      "measured", r.stdout)  # fmt: skip
        # the same inputs give the same files
        r2, out2 = self.build("plain")
        ok(self, r2)
        self.assertEqual(read(os.path.join(out, "riffsheet.md")), md)

    def test_a_table_the_account_lacks_goes_at_the_end_and_nothing_stops(self):
        r, out = self.build("bare", account="## What happens\n\nIt plays.\n\n{{lines}}\n\n{{mystery}}\n")
        ok(self, r)
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn("It plays.\n\nOutside the tool's tested path: ", md)
        self.assertIn("{{mystery}}", md)  # no table of that name: left as written
        tail = md[md.index("{{mystery}}") :]
        for h in ("## Shots", "## On-screen text", "## Graphics", "## Sound"):
            self.assertIn(h, tail)
        self.assertIn("TO DO (", r.stdout)
        self.assertIn("the account has no {{shots}}: its table is put at the end", r.stdout)
        self.assertIn("the account's {{mystery}} is no table", r.stdout)
        # no account at all: the tables alone
        R = os.path.join(clips.WORK, "bare.json")
        out2 = os.path.join(clips.WORK, "build tables only")
        r = cs("build", self.d, "--readings", R, "--out", out2)
        ok(self, r)
        self.assertIn("no account (--account): riffsheet.md holds the measured tables only", r.stdout)
        self.assertTrue(read(os.path.join(out2, "riffsheet.md")).splitlines()[4], "## Shots")

    def test_problems_in_the_readings_write_nothing(self):
        ok(self, self.build("before")[0])

        def bad(R):
            R["lines"].append({"words": "1-5"})  # past the words
            R["captions"][0]["read"][1][0] = "T99"
            R["graphics"][0]["region"] = "nothing_here"
            R["withdraw"] = [{"id": "S9", "why": "no such shot"}]
            R["extra"] = 1

        r, out = self.build("before", edit=bad)
        refused(self, r, "build: nothing written: 5 problem(s) in the readings, listed above")
        for p in (
            "'extra' is not a key of the readings file",
            "lines[1].words: '1-5' lies outside the words 0..1",
            "caption caption_vs1 read[1]: states 'T99' are not in that region",
            "graphic red_box: no run named nothing_here in this scan folder",
            "withdraw[0]: 'S9' is no shot change",
        ):
            self.assertIn(p, r.stdout)
        self.assertFalse(os.path.exists(os.path.join(out, "riffsheet.json")))  # the earlier one is gone too
        self.assertFalse(os.path.exists(os.path.join(out, "riffsheet.md")))

    def test_output_that_breaks_the_format_is_not_written(self):
        def edit(R):
            R["captions"][0]["cue_max_words"] = "three"  # must be a whole number

        r, out = self.build("format", edit=edit)
        refused(self, r, "does not fit the format", "cue_max_words")
        self.assertFalse(os.path.exists(os.path.join(out, "riffsheet.json")))

    def test_times_read_on_frames_are_checked_and_kept(self):
        """A caption cue, a graphic and a line given times read on frames keep them; each is set against the same
        item's nearest measured edge and said to agree, differ by N frames, or not be measured."""

        def edit(R):
            R["captions"][0]["read"] = [[2.3, 3.0, "HELLO"], [3.1, 3.7, "WORLD"]]  # WORLD on 3 frames late
            R["graphics"][0]["time"] = [4.5, 6.0]  # its off 0.5 s from any edge of the element
            R["lines"][0]["time"] = [2.25, 3.4]

        r, out = self.build("read times", edit=edit)
        ok(self, r)
        A = doc(out)
        cap = next(e for e in A["scene_entities"] if e["kind"] == "subtitle")
        self.assertEqual([c["time_range"] for c in cap["_cues"]], [[2.3, 3.0], [3.1, 3.7]])
        self.assertEqual({c["from"] for c in cap["_cues"]}, {"read"})
        self.assertEqual(cap["_src"]["time_range"], "seen")
        red = next(e for e in A["scene_entities"] if e["kind"] == "graphic")
        self.assertEqual((red["time_range"], red["_src"]["time_range"]), ([4.5, 6.0], "seen"))
        self.assertEqual(A["audio"]["voice_segments"][0]["time_range"], [2.25, 3.4])
        got = {(c["item"], c["what"]): c for c in A["_local"]["checks"]}
        self.assertEqual(got[("caption_vs1", "“HELLO” on")]["state"], "agrees")
        late = got[("caption_vs1", "“WORLD” on")]
        self.assertEqual((late["state"], late["frames"], late["measured"], late["read"]), ("differs", 3, 3.0, 3.1))
        self.assertEqual(got[("red_box", "on")]["state"], "agrees")
        self.assertEqual(got[("red_box", "off")]["state"], "not measured")
        # the line's edges are the recognizer's here (the voice is not measured: the drawn tone holds nothing above
        # 4 kHz): nothing measured to set against
        self.assertEqual(got[("vs1", "start")]["state"], "not measured")
        self.assertEqual(A["_local"]["check_counts"], {"agrees": 4, "differs": 1, "not measured": 3})
        self.assertIn("  - caption_vs1 “WORLD” on 3.100 s: the tool's cap T", r.stdout)
        self.assertIn("is 3.000 s, 3 frames earlier: look again on frames; keep yours if they show it", r.stdout)
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn("## Checks", md)
        self.assertIn("4 agree, 1 differ, 3 not measured", md)
        self.assertIn("- caption_vs1 “WORLD” on: read 3.100 s; measured 3.000 s (cap T", md)
        self.assertIn("| vs1 | 00:02.25–00:03.40 (read) |", md)
        self.assertIn("| caption_vs1 | “WORLD” | 3.100 s | 3.700 s | read on frames |", md)
        # compare takes read times as seen
        caps, grs = riffsheet_lib.compare.original_items(A)
        self.assertEqual((caps[0]["times"], grs[0]["times"]), ("seen", "seen"))

    def test_what_is_left_to_do_never_stops_the_build(self):
        def edit(R):
            R["captions"][0]["read"] = R["captions"][0]["read"][:1]  # WORLD's state left unread
            R["lines"][0]["speaker"] = ""
            del R["graphics"]  # the red element named by no graphic

        r, out = self.build("todo", edit=edit)
        ok(self, r)
        self.assertIn("vs1: no speaker", r.stdout)
        self.assertRegex(r.stdout, r"text region cap: \d+ state\(s\) no caption or graphic reads \([^)]*T")
        self.assertIn("element run red: no graphic names it as its region", r.stdout)
        self.assertTrue(os.path.exists(os.path.join(out, "riffsheet.md")))
        self.assertIn("vs1: no speaker", doc(out)["_local"]["todo"])

    def test_caption_words_against_the_transcript(self):
        """A caption of a spoken line whose words stand where the transcript has others is named, so a misheard word
        can be fixed; once the line is fixed, it is not."""

        def edit(R):
            R["captions"][0]["read"] = [
                [R["captions"][0]["read"][0][0], "HELLO"],
                [R["captions"][0]["read"][1][0], "WORD"],
            ]

        r, out = self.build("caption words", edit=edit)
        ok(self, r)
        self.assertIn(
            "caption_vs1 shows “WORD” where vs1's transcript has “world”: if the caption writes the line word for "
            "word, give vs1 a fix",
            r.stdout,
        )

        def fixed(R):
            edit(R)
            R["lines"][0]["fix"] = {"world": "word"}

        r, out = self.build("caption words fixed", edit=fixed)
        ok(self, r)
        self.assertNotIn("shows “WORD”", r.stdout)
        line = doc(out)["audio"]["voice_segments"][0]
        self.assertEqual((line["text"], line["_src"]["text"]), ("hello word", "seen"))  # as the caption has them

    def test_a_withdrawn_shot_change_leaves_the_shot_table(self):
        def edit(R):
            R["withdraw"] = [{"id": "S2", "why": "a test of withdrawing"}]

        r, out = self.build("withdrawn", edit=edit)
        ok(self, r)
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn("| S1 (with S2) | 0.000–4.000 s | the video's start |", md)
        self.assertIn("Withdrawn by the analysis: the cut at 2.000 s into S2 (a test of withdrawing).", md)
        self.assertIn(" · 2 shots · ", md)  # the headline counts the shots as the table gives them
        self.assertIn(" 2 shot(s), ", r.stdout)
        A = doc(out)
        self.assertEqual(A["_local"]["cuts"], [2.0, 4.0])  # the scan's own changes, which compare checks the scan by
        self.assertEqual(A["_local"]["withdrawn"][0]["shot"], "S2")

    def test_without_lines_the_transcribers_are_written(self):
        def edit(R):
            del R["lines"]
            del R["captions"][0]["voice_anchor"]

        r, out = self.build("no lines", edit=edit)
        ok(self, r)
        self.assertIn("no lines in the readings: the transcriber's lines are written as they are", r.stdout)
        v = doc(out)["audio"]["voice_segments"]
        self.assertEqual(
            [(x["id"], x["text"], x["speaker"], x["mode"]) for x in v], [("vs1", "hello world", None, None)]
        )
        self.assertIn("| vs1 | ~00:02.30–~00:03.40 | not given | not given |", read(os.path.join(out, "riffsheet.md")))

    def test_pace_counted_on_the_corrected_line(self):
        ws = [
            {"start": 0.0, "end": 0.4, "word": " This"},
            {"start": 0.4, "end": 0.6, "word": " is"},
            {"start": 0.6, "end": 0.8, "word": " Rift"},
            {"start": 0.8, "end": 1.0, "word": " Kit."},
        ]
        self.assertEqual(riffsheet_lib.build.pace_of(ws)["count"], 4)
        self.assertEqual(riffsheet_lib.build.pace_of(ws, "This is Riffkit.")["count"], 3)
        self.assertEqual(riffsheet_lib.build.pace_of(ws, "This is Riffkit.")["band"], "measured")  # 3.0 words/s
        self.assertEqual(riffsheet_lib.build.pace_of(ws)["band"], "brisk")  # 4.0 words/s

        def joined(R):
            R["lines"][0]["fix"] = {"hello world": "helloworld"}

        r, out = self.build("pace_fixed", edit=joined)
        ok(self, r)
        pace = doc(out)["audio"]["voice_segments"][0]["_pace"]
        self.assertEqual((pace["count"], pace["per_s"]), (1, 0.91))
        self.assertIn("0.91 words/s = unhurried", r.stdout)

    def test_word_times_of_a_caption_of_a_spoken_line(self):
        r, out = self.build("timed")
        ok(self, r)
        cap = next(e for e in doc(out)["scene_entities"] if e["kind"] == "subtitle")
        self.assertEqual(cap["params"]["cue_texts"], ["HELLO", "WORLD"])
        self.assertEqual(cap["_word_times"], {"word_starts": [0.0, 0.7], "word_span": 1.1})

        def edit(R):
            R["captions"][0]["read"] = [[self.ids[0], "GO"], [self.ids[1], "NOW"]]

        r, out = self.build("unspoken", edit=edit)
        ok(self, r)
        cap = next(e for e in doc(out)["scene_entities"] if e["kind"] == "subtitle")
        self.assertNotIn("_word_times", cap)
        self.assertIn("no word of the caption is a word of vs1's transcript: no word times", cap["_notes"])


class Sheet(MainClipCase):
    """The build sheet, the commands the tool prints and the views."""

    def test_pace_on_the_sheet_before_any_readings(self):
        r = cs("build", self.d)
        ok(self, r)
        self.assertIn("build sheet for ", r.stdout)
        self.assertIn("PACE (measured, per sentence", r.stdout)
        self.assertIn("  0-1: unhurried, 1.82 words/s  | hello world", r.stdout)
        self.assertNotIn("LEDGER", r.stdout)

    def test_printed_commands_use_the_running_python(self):
        summary = read(os.path.join(self.d, "summary.txt"))
        self.assertIn(shlex.quote(sys.executable) + " -I " + shlex.quote(TOOL) + " text ", summary)
        self.assertNotIn("\n  python3 -I ", summary)

    def test_window_edge_message_allows_a_caption_already_gone(self):
        d = os.path.join(clips.WORK, "scan main window edge")
        shutil.copytree(self.d, d)
        r = cs("text", d, "--box", "0.05,0.75,0.95,0.88", "--from", "2.0", "--to", "2.8", "--name", "cap_short")
        ok(self, r)
        self.assertIn("runs past the window: if it shows a caption, its off time is not measured", r.stdout)

    def test_mouth_takes_a_word_range(self):
        r = cs("mouth", self.d, "--box", "0.3,0.3,0.7,0.5", "--words", "0-1")
        ok(self, r)
        self.assertIn("mouth: ", r.stdout)
        self.assertIn("hello[2.30-2.60]", r.stdout)
        self.assertIn("world[3.00-3.40]", r.stdout)

    def test_summary_prints_next_once(self):
        lines = read(os.path.join(self.d, "summary.txt")).splitlines()
        self.assertEqual(sum(1 for x in lines if x.startswith("NEXT")), 1)


class Scans(unittest.TestCase):
    """What a new scan into a folder keeps and removes."""

    @classmethod
    def setUpClass(cls):
        cls.d = scan("main", "--transcript", CLIPS["main_transcript"])

    def test_scan_is_repeatable(self):
        d2 = os.path.join(clips.WORK, "scan main again")
        ok(self, cs("scan", CLIPS["main"], "--out", d2, "--transcript", CLIPS["main_transcript"]))
        a, b = index(self.d), index(d2)
        for x in (a, b):
            x.pop("scan_seconds")
            x.pop("followups", None)
        self.assertEqual(a, b)
        self.assertFalse(os.path.exists(os.path.join(d2, "ledger.json")))
        for root, _, files in os.walk(d2):
            for f in files:
                if f.endswith((".jpg", ".json")) and f != "index.json":
                    rel = os.path.relpath(os.path.join(root, f), d2)
                    with open(os.path.join(d2, rel), "rb") as x, open(os.path.join(self.d, rel), "rb") as y:
                        self.assertEqual(x.read(), y.read(), rel)

    def test_a_new_scan_forgets_what_follow_up_commands_wrote(self):
        """Caption states, element records and pictures measured on one video belong to it: scanning another
        video into the folder removes them, so build reads none; the person's own files and build's finished
        result stay, and scan says that result is an earlier one."""
        d = os.path.join(clips.WORK, "rescanned look")
        r = cs("scan", CLIPS["main"], "--out", d, "--transcript", CLIPS["main_transcript"])
        ok(self, r)
        self.assertNotIn("EARLIER RESULT", r.stdout)
        for args in (
            ("text", d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap"),
            ("element", d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"),
            ("zoom", d, "--at", "3.0"),
            ("frames", d, "--from", "2.3", "--to", "2.6"),
            ("mouth", d, "--box", "0.3,0.3,0.7,0.5", "--words", "0-1"),
        ):
            ok(self, cs(*args))
        look = os.path.join(d, "look")
        written = {"cap.json", "red.json"} | {
            os.path.basename(im["path"]) for f in index(d)["followups"] for im in f.get("images", [])
        }
        self.assertEqual(len(written), 6)  # the two records and a picture from each of text, zoom, frames, mouth
        self.assertEqual(set(os.listdir(look)), written)
        mine = [os.path.join(look, "my notes.txt"), os.path.join(look, "mine.json"), os.path.join(d, "notes.txt")]
        for p in mine:
            with open(p, "w", encoding="utf-8") as f:
                f.write("the person's own file\n")
        R = clips.readings(*clips.caption_ids(d))
        j = os.path.join(clips.WORK, "r rescanned.json")
        with open(j, "w", encoding="utf-8") as f:
            json.dump(R, f)
        ok(self, cs("build", d, "--readings", j))  # into DIR/out
        # another video into the same folder (its scan offers an element, G1)
        pictures = self.scan_pictures(d)
        r = cs("scan", CLIPS["jumpcut"], "--out", d)
        ok(self, r)
        self.assertEqual(sorted(os.listdir(look)), ["G1.json", "mine.json", "my notes.txt"])
        self.assertTrue(all(os.path.exists(p) for p in mine))
        # the earlier scan's pictures that this one did not write again (a shot this video does not have) go too
        self.assertEqual(self.scan_pictures(d), {im["path"] for im in index(d)["images"]})
        self.assertTrue(pictures - self.scan_pictures(d))
        out = os.path.join(d, "out")
        built = [os.path.join(out, f) for f in ("riffsheet.json", "riffsheet.md")]
        self.assertTrue(all(os.path.exists(p) for p in built))
        self.assertIn(
            f"EARLIER RESULT: {out} holds riffsheet.json and riffsheet.md built before this scan, not from it; a "
            f"`build` with readings or an account that writes there replaces them, and one that stops removes them\n",
            r.stdout,
        )
        del R["lines"]  # the new video has no transcript: the caption's region is what is read
        with open(j, "w", encoding="utf-8") as f:
            json.dump(R, f)
        r = cs("build", d, "--readings", j, "--out", out)
        refused(self, r, "nothing written")
        self.assertIn("no run named cap in this scan folder", r.stdout)
        self.assertFalse(any(os.path.exists(p) for p in built))  # a build that stops leaves no earlier result
        self.assertIn("TEXT AND ELEMENT RUNS so far (a caption's or graphic's region in the readings): G1, mine\n",
                      cs("build", d).stdout)  # fmt: skip
        # the same video again: its element record is written anew after the earlier one is removed
        ok(self, cs("scan", CLIPS["jumpcut"], "--out", d))
        self.assertEqual(sorted(os.listdir(look)), ["G1.json", "mine.json", "my notes.txt"])

    @staticmethod
    def scan_pictures(d):
        """The pictures in a scan folder itself and in its shots/, as paths inside it."""
        return {
            os.path.relpath(os.path.join(w, f), d)
            for w in (d, os.path.join(d, "shots"))
            for f in os.listdir(w)
            if f.endswith(".jpg")
        }

    def test_a_new_scan_forgets_records_an_earlier_version_left_unrecorded(self):
        """A scan by an earlier version wrote an index without the follow-up records made before it, and left
        them in look/: a new scan knows the text and element records by their content and removes them, with
        the pictures a text record lists."""
        d = os.path.join(clips.WORK, "rescanned by an earlier version")
        ok(self, cs("scan", CLIPS["main"], "--out", d, "--transcript", CLIPS["main_transcript"]))
        for args in (
            ("text", d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap"),
            ("element", d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"),
            ("zoom", d, "--at", "3.0"),
        ):
            ok(self, cs(*args))
        idx = index(d)
        zoomed = [os.path.basename(im["path"]) for f in idx["followups"] if f["cmd"] == "zoom" for im in f["images"]]
        del idx["followups"]  # as that scan wrote it
        with open(os.path.join(d, "index.json"), "w", encoding="utf-8") as f:
            json.dump(idx, f)
        ok(self, cs("scan", CLIPS["jumpcut"], "--out", d))
        # a zoom picture only that earlier index knew of stays; build takes no view from it
        self.assertEqual(sorted(os.listdir(os.path.join(d, "look"))), sorted(["G1.json"] + zoomed))
        self.assertIn("TEXT AND ELEMENT RUNS so far (a caption's or graphic's region in the readings): G1\n",
                      cs("build", d).stdout)  # fmt: skip

    def test_a_moved_video_is_scanned_again_and_the_analysis_starts_over(self):
        d = os.path.join(clips.WORK, "video moved")
        os.makedirs(d)
        for name, rec in (("index.json", {"video": os.path.join(d, "gone.mp4"), "facts": {}}), ("frames.json", {})):
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                json.dump(rec, f)
        refused(
            self,
            cs("build", d),
            f"the video this scan was made from is no longer at {os.path.join(d, 'gone.mp4')}; scan it again (a new "
            f"scan into this folder starts its analysis over: run the follow-up commands again)",
        )

    def test_a_new_scan_removes_only_files_the_tool_recorded_in_look(self):
        """A record naming a file outside look/ (a hand-edited or damaged index) removes nothing there, and an
        earlier scan's picture goes only from the folder itself or shots/, when this scan did not write it."""
        d = os.path.join(clips.WORK, "forget only look")
        os.makedirs(os.path.join(d, "look", "sub"))
        os.makedirs(os.path.join(d, "shots"))
        records = {
            "look/t.json": {"cmd": "text", "images": [{"path": "look/t_1.jpg"}, {"path": "notes.txt"}, {"path": 7}]},
            "look/e.json": {"cmd": "element", "name": "e"},
            "look/k.json": {"cmd": "color"},
            "look/sub/s.json": {"cmd": "text"},
        }
        gone = ["look/a.json", "look/b.jpg", "look/t.json", "look/t_1.jpg", "look/e.json"]
        gone += ["overview_02.jpg", "shots/shot_03.jpg"]
        kept = ["look/sub/c.json", "look/k.json", "look/sub/s.json", "shots/shot_01.jpg", "notes.txt", "x/y.jpg"]
        kept += ["index.json"]
        for rel in gone + kept[:-1]:
            os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
            with open(os.path.join(d, rel), "w", encoding="utf-8") as f:
                f.write(json.dumps(records[rel]) if rel in records else "x\n")
        record = {
            "elements": [{"id": "a"}, {"id": "../notes"}, "G9"],
            "followups": [
                {"cmd": "text", "json": "look/../notes.txt", "images": [{"path": "look/b.jpg"}, {"path": 7}]},
                {"cmd": "zoom", "images": [{"path": "shots/shot_01.jpg"}, {"path": "look/sub/c.json"}]},
                {"cmd": "element", "json": os.path.join(d, "index.json")},
                "not a record",
            ],
            "images": [{"path": p} for p in ("overview_02.jpg", "shots/shot_01.jpg", "shots/shot_03.jpg", "x/y.jpg")],
        }
        with open(os.path.join(d, "index.json"), "w", encoding="utf-8") as f:
            json.dump(record, f)
        riffsheet_lib.scandir.forget_followups(d, keep=["shots/shot_01.jpg"])
        self.assertEqual([rel for rel in gone + kept if os.path.exists(os.path.join(d, rel))], kept)
        with open(os.path.join(d, "index.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        riffsheet_lib.scandir.forget_followups(d)  # an index it cannot read: no error
        self.assertEqual([rel for rel in gone + kept if os.path.exists(os.path.join(d, rel))], kept)


def track_doc(name, enter_at, enter=None, exit_=None):
    """A `track` record in the shape `track` writes one: absent, an entrance from `enter_at` over 6 frames, then held
    (and, with `exit_`, an exit), with the entrance keys `enter` (and `exit_`)."""
    a = enter_at
    segs = [
        {"kind": "absent", "from": round(a - 0.2, 3), "to": round(a - 1 / 30, 3), "frames": 6},
        {"kind": "enter", "from": a, "to": round(a + 0.2, 3), "frames": 6, "id": f"move:{name}:1"},
        {"kind": "hold", "from": round(a + 0.2, 3), "to": round(a + 0.6, 3), "frames": 12},
    ]
    if exit_:
        segs.append(
            {"kind": "exit", "from": round(a + 0.6, 3), "to": round(a + 0.7, 3), "frames": 3, "id": f"move:{name}:2"}
        )
    rec = {"kind": "track", "name": name, "segments": segs, "unresolved": []}
    if enter:
        rec["enter"] = enter
    if exit_:
        rec["exit"] = exit_
    return rec


ENTER = {"enter_style": "pop", "enter_dx": 0.0, "enter_dy": 0.05, "enter_scale": 0.6, "enter_opacity": 1.0,
         "enter_dur": 0.2, "enter_ease": [0.3, 0.0, 0.2, 1.0]}  # fmt: skip
EXIT = {"exit_style": "fade", "exit_dx": 0.0, "exit_dy": 0.0, "exit_scale": 1.0, "exit_opacity": 0.1, "exit_dur": 0.1,
        "exit_ease": [0.0, 0.0, 1.0, 1.0]}  # fmt: skip


class Motion(unittest.TestCase):
    """A caption or graphic names the `track` run that measured how it comes in (`"motion": "NAME"`): `build` writes
    the entrance into its params, the keys `compare` reads, and the rest of the run into `_local.motion`."""

    @classmethod
    def setUpClass(cls):
        cls.d = os.path.join(clips.WORK, "scan motion")
        for args in (
            ("scan", CLIPS["main"], "--out", cls.d, "--transcript", CLIPS["main_transcript"]),
            ("text", cls.d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap"),
            ("element", cls.d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"),
        ):
            r = cs(*args)
            if r.returncode:
                raise RuntimeError(r.stderr)
        cls.ids = clips.caption_ids(cls.d)
        runs = {
            "cap_in": track_doc("cap_in", 2.3, ENTER, EXIT),  # the caption comes on at 2.3 s
            "red_in": track_doc("red_in", 4.5, dict(ENTER, enter_style="rise")),
            "red_early": track_doc("red_early", 1.0, ENTER),  # an entrance where the block does not come on
            "red_none": track_doc("red_none", 4.5),  # measured no entrance
        }
        for name, rec in runs.items():
            with open(os.path.join(cls.d, "look", name + ".json"), "w", encoding="utf-8") as f:
                json.dump(rec, f)

    def build(self, name, cap=None, red=None):
        def edit(R):
            if cap:
                R["captions"][0]["motion"] = cap
            if red:
                R["graphics"][0]["motion"] = red

        r, out = clips.build_readings(self.d, self.ids, f"motion {name}", edit)
        return r, (json.loads(read(os.path.join(out, "riffsheet.json"))) if not r.returncode else None)

    def test_the_entrance_goes_into_the_params(self):
        r, A = self.build("in", cap="cap_in")
        ok(self, r)
        cap = next(e for e in A["scene_entities"] if e["id"] == "caption_vs1")
        keys = ("enter_style", "enter_dx", "enter_dy", "enter_scale", "enter_opacity", "enter_dur", "enter_ease")
        self.assertEqual({k: cap["params"][k] for k in keys}, ENTER)
        self.assertEqual({cap["_src"]["params." + k] for k in keys}, {"measured"})
        motion = A["_local"]["motion"]
        self.assertEqual(motion[0]["track"], "cap_in")
        self.assertEqual(motion[0]["exit"], EXIT)  # the exit stays local
        self.assertNotIn("exit_dur", cap["params"])
        self.assertIn(
            "comes in (pop) over 0.200 s, at first 0.60x its size, moved +0.000,+0.050 of the frame",
            read(os.path.join(clips.WORK, "build motion in", "riffsheet.md")),
        )
        # a graphic takes the six keys, without a style
        r, A = self.build("graphic", red="red_in")
        ok(self, r)
        red = next(e for e in A["scene_entities"] if e["id"] == "red_box")
        self.assertNotIn("enter_style", red["params"])
        self.assertEqual(red["params"]["enter_scale"], 0.6)
        # compare reads both, as the original's entrances
        caps, grs = riffsheet_lib.compare.original_items(A)
        self.assertEqual(grs[0]["enter"]["enter_dur"], 0.2)

    def test_an_entrance_elsewhere_or_none_is_said(self):
        r, A = self.build("early", red="red_early")
        ok(self, r)
        self.assertIn("graphic red_box: the `track` run red_early measured an entrance at 1.000-1.200 s", r.stdout)
        red = next(e for e in A["scene_entities"] if e["id"] == "red_box")
        self.assertNotIn("enter_dur", red["params"])
        r, A = self.build("none", red="red_none")
        ok(self, r)
        self.assertEqual(A["_local"]["motion"][0]["enter_why"], "the entrance was not measured")
        r, A = self.build("missing", red="no_such_run")
        refused(self, r, "nothing written")
        self.assertIn("graphic red_box: no run named no_such_run in this scan folder", r.stdout)
        r, A = self.build("not a track", red="cap")
        refused(self, r, "nothing written")
        self.assertIn("graphic red_box: motion 'cap' is no `track` run", r.stdout)


class EventsNoWord(unittest.TestCase):
    """The rises, drops and peaks riffsheet.json and riffsheet.md list as having no word under them are set against the
    spoken lines' words only: a word set aside as not speech, or in no line, hides none."""

    # two words with their measured spans and the recognizer's (`rec`), as scan leaves them in index.json
    WORDS = [
        {"word": " la", "start": 1.0, "end": 1.5, "seg": 0, "rec": [1.0, 1.4], "by": ["sound", "sound"]},
        {"word": " hi", "start": 3.0, "end": 3.5, "seg": 1, "rec": [2.9, 3.5], "by": ["sound", "sound"]},
    ]
    # events with scan's during_speech (against both words, 0.05 s of slack): a rise under `la`, a peak listed at
    # 0.90 s whose refined onset 0.96 s lies within the slack before `la`, a rise under `hi` by its measured span, one
    # at 2.86 s under `hi` only by the recognizer's span and the slack, and a drop under neither
    EVENTS = [
        {"t": 1.2, "type": "cliff_rise", "onset_t": 1.2, "during_speech": True},
        {"t": 0.9, "type": "peak", "onset_t": 0.96, "during_speech": True},
        {"t": 2.86, "type": "cliff_rise", "onset_t": 2.86, "during_speech": True},
        {"t": 3.2, "type": "cliff_rise", "onset_t": 3.2, "during_speech": True},
        {"t": 5.0, "type": "cliff_drop", "onset_t": 5.0, "during_speech": False},
    ]

    def build(self, lined, voice="measured", events=None):
        b = riffsheet_lib.build.Build.__new__(riffsheet_lib.build.Build)
        b.words = [dict(w) for w in self.WORDS]
        b.idx = {"audio": {"events": [dict(e) for e in events or self.EVENTS]}, "voice": {"state": voice}}
        b.line_words = {f"vs{k + 1}": [b.words[i]] for k, i in enumerate(lined)}
        return [e["t"] for e in riffsheet_lib.build.events_no_word(b)]

    def test_set_against_the_lines_words(self):
        # every word in a line: scan's own during_speech stands
        self.assertEqual(self.build([0, 1]), [5.0])
        # `la` set aside (or in no line): the rise under it and the peak whose onset lies at it come back
        self.assertEqual(self.build([1]), [1.2, 0.9, 5.0])
        self.assertEqual(self.build([0]), [2.86, 3.2, 5.0])
        self.assertEqual(self.build([]), [1.2, 0.9, 2.86, 3.2, 5.0])
        # without the voice measured, scan set a peak at its listed time, not its onset: one listed at 1.10 s, under
        # `la`, with its onset at 0.80 s, is under a spoken word while `la` is in a line
        peak = [{"t": 1.1, "type": "peak", "onset_t": 0.8, "during_speech": True}]
        self.assertEqual(self.build([0], voice="not_measured", events=peak), [])
        self.assertEqual(self.build([1], voice="not_measured", events=peak), [1.1])

    def test_the_line_says_what_it_was_set_against(self):
        from riffsheet_lib import report

        def md(lined):
            A = {
                "audio": {
                    "sound": {"events_no_word": [{"t": 5.0, "type": "cliff_drop", "db": -40.0, "bands": {}}]},
                    "voice_segments": [{"_words": [self.WORDS[i]]} for i in lined],
                },
                "_local": {"stages": {"speech_recognition": {"state": "ran"}}},
            }
            idx = {"facts": {"has_audio": True}, "_words": self.WORDS}
            return [x for x in report.sound_md(idx, A) if x.startswith("- Rises and drops")]

        self.assertEqual(md([0, 1]), ["- Rises and drops with no word under them: 5.00 s drop to -40 dB."])
        want = "- Rises and drops with no word of a spoken line under them: 5.00 s drop to -40 dB."
        self.assertEqual(md([1]), [want])


class CaptionStyleLine(unittest.TestCase):
    """riffsheet.md's style line for a caption: an outline or box that states were measured for but no vote settled
    is `not found`, never `none`; one never measured is `not measured`; one the analysis read as none (`null` in the
    readings) is `none (read)`, whatever the vote kept; a shadow the vote settled is given."""

    def words(self, ms, read_none=(), **params):
        from riffsheet_lib import report

        p = dict({"position_y_ratio": 0.8, "approximate_size": "medium", "cue_max_words": 3}, **params)
        src = {"params." + k: "measured" for k in p}
        src.update({"params." + k: "seen" for k in read_none})  # as build leaves a key read as null: popped, `seen`
        return report.style_words({"params": p, "_src": src, "_measured_style": ms})

    def test_not_found_not_measured_and_a_shadow(self):
        found = {"states": 6, "states_measured": 6, "fill": "#FFFFFF"}
        self.assertEqual(
            self.words(found),
            "y 0.8, size medium, fill white, outline not found, box not found, at most 3 words at a time",
        )
        self.assertEqual(
            self.words({"states": 6, "states_measured": 0}),
            "y 0.8, size medium, fill not measured, outline not measured, box not measured, at most 3 words at a time",
        )
        self.assertEqual(
            self.words(dict(found, shadow_color="#202020"), outline_color="#000000"),
            "y 0.8, size medium, fill white, outline #000000, box not found, shadow #202020, at most 3 words at a time",
        )
        # the vote kept an outline, and the analysis read none, as it read the box: the line gives its reading
        self.assertEqual(
            self.words(dict(found, outline_color="#000000", outline_color_agree=0.8), ("outline_color", "box_color")),
            "y 0.8, size medium, fill white, outline none (read), box none (read), at most 3 words at a time",
        )


class UnderTheVoiceLine(unittest.TestCase):
    """riffsheet.md's line for UNDER THE VOICE: past 8 pauses, the floors' range and median, and, last, where the
    pauses of each kind lie, from the earliest to the latest (after the level and bands of the quiet stretches
    together, so that `them` there means the pauses, not the kind named last)."""

    def test_where_each_kind_lies(self):
        from riffsheet_lib import report

        def md(pauses):
            uv = {"speech_db": -20.0, "verdict": "unclear", "pauses": pauses, "continues": 0, "silent": 0}
            bq = {"full": -27.0, "sub": -44.0, "low": -35.0, "mid": -30.0, "high": -50.0}
            pw = {"pitch_stability": [0.1, 0.5, 0.9], "harmonic_ratio": [0.2, 0.4, 0.8]}
            au = {"under_voice": uv, "bands_in_quiet": bq, "pause_windows": pw}
            A = {
                "audio": {"sound": au, "voice_segments": []},
                "_local": {"stages": {"speech_recognition": {"state": "ran"}}},
            }
            (line,) = [x for x in report.sound_md({"facts": {"has_audio": True}}, A) if x.startswith("- Speech")]
            return line

        falls = [[0.5 * k, 0.5 * k + 0.2, -50.0, "silent"] for k in range(1, 7)]  # 0.50-0.70 ... 3.00-3.20 s
        up = [[11.0, 11.3, -25.0, "continues"], [12.0, 12.2, -26.0, "continues"]]
        between = [[4.0, 4.3, -40.0, "between"]]
        self.assertIn(
            "the quietest 20 ms of each pause: from -50 to -25 dB, median -50 dB; in them together -27 dB (7 dB under "
            "the speech): sub -44, low -35, mid -30, high -50 dB; over their windows, pitch stability 0.10 to 0.90 "
            "(median 0.50) and harmonic ratio 0.20 to 0.80 (median 0.40); the pauses that stay up lie from 11.00 to "
            "12.20 s, those that fall to near silence lie from 0.50 to 3.20 s, those that stay in between lie from "
            "4.00 to 4.30 s.",
            md(falls + between + up),
        )
        # 8 pauses or fewer: each is listed, with nothing more
        self.assertIn("the quietest 20 ms of each pause: 0.50–0.70 s -50 dB, ", md(falls[:2]))
        self.assertNotIn(" lie from ", md(falls[:2]))


if __name__ == "__main__":
    unittest.main()
