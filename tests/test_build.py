"""What `build` writes and refuses, run on the main clip's scan."""

import json
import os
import shlex
import shutil
import sys
import unittest

from tests import clips
from tests.clips import CLIPS, TOOL, MainClipCase, cs, index, judgment, ok, read, refused, scan

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
import riffsheet_lib  # noqa: E402
import riffsheet_lib.build  # noqa: E402
import riffsheet_lib.compare  # noqa: E402
import riffsheet_lib.details  # noqa: E402
import riffsheet_lib.ledger  # noqa: E402
import riffsheet_lib.report  # noqa: E402
import riffsheet_lib.scandir  # noqa: E402
import riffsheet_lib.schema  # noqa: E402
import riffsheet_lib.sheets  # noqa: E402


def setUpModule():
    clips.setUpModule()


class Build(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = scan("main", "--transcript", CLIPS["main_transcript"])
        for args in (
            ("text", cls.d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap"),
            ("element", cls.d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"),
        ):
            r = cs(*args)
            if r.returncode:
                raise RuntimeError(r.stderr)
        with open(os.path.join(cls.d, "look", "cap.json"), encoding="utf-8") as f:
            states = json.load(f)["states"]
        cls.ids = [next(s["id"] for s in states if s["on"] == t) for t in (2.3, 3.0)]

    def write(self, name, detail):
        p = os.path.join(clips.WORK, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(judgment(detail, *self.ids), f)
        return p

    def test_a_failed_mark_is_an_open_check_and_the_analysis_is_written(self):
        """A statement without a mark is not read; a mark whose view does not exist fails its check, which is
        printed under SOURCES and written under Open checks: the build is not stopped."""
        out = os.path.join(clips.WORK, "build failed mark")
        j = self.write("j1.json", "Bars stand on a table; {a mug sits there|zoom_9.99}.")
        r = cs("build", self.d, "--judgment", j, "--out", out)
        ok(self, r)
        self.assertRegex(r.stdout, r"CHECKS: \d+ ran: \d+ passed, 1 failed \(all under SOURCES below\)")
        self.assertIn("{a mug sits there|zoom_9.99}: no view 'zoom_9.99' in this scan folder", r.stdout)
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn("## Open checks", md)
        self.assertIn("no view 'zoom_9.99'", md)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        self.assertEqual(len(A["_local"]["checks"]), 1)
        self.assertEqual((A["_local"]["check_counts"]["failed"], A["_local"]["check_counts"]["not_run"]), (1, 0))
        self.assertIn("Bars stand on a table; a mug sits there.", A["prose"])

    def test_a_check_that_did_not_run_is_never_counted_as_passed(self):
        """A seen mark on an image of the agent's own with no moment: the tool cannot check which moment it shows.
        Nothing failed, yet the CHECKS line, `_local.checks`, `_local.check_counts` and riffsheet.md's Checks line
        say a check did not run, and why; none says all passed."""
        own = os.path.join(clips.WORK, "my own frame.png")
        shutil.copyfile(os.path.join(self.d, "shots", "shot_02.jpg"), own)
        out = os.path.join(clips.WORK, "build not run")
        j = self.write("j_not_run.json", "Bars stand on a {table|seen:%s}." % own)
        r = cs("build", self.d, "--judgment", j, "--out", out)
        ok(self, r)
        why = "an image of the agent's own: the tool does not know which moment it shows"
        self.assertRegex(r.stdout, r"CHECKS: (\d+) ran: \1 passed, 0 failed; 1 did not run \(1: " + why + r"\)")
        self.assertNotIn("all passed", r.stdout)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        c = A["_local"]["check_counts"]
        self.assertEqual((c["failed"], c["not_run"], c["not_run_why"]), (0, 1, {why: 1}))
        self.assertEqual(len(A["_local"]["checks"]), 1)
        self.assertTrue(A["_local"]["checks"][0].startswith("Did not run: segment 2"), A["_local"]["checks"])
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn(f"0 failed; 1 did not run (1: {why}).", md)
        self.assertIn("## Open checks", md)

    def test_passes_confirmed_detail_and_is_repeatable(self):
        j = self.write("j2.json", "Bars stand on a {table|shot_02}.")
        outs = []
        for k in (1, 2):
            out = os.path.join(clips.WORK, f"build {k}")
            r = cs("build", self.d, "--judgment", j, "--out", out)
            ok(self, r)
            outs.append(out)
        for f in ("riffsheet.json", "riffsheet.md"):
            with open(os.path.join(outs[0], f), "rb") as a, open(os.path.join(outs[1], f), "rb") as b:
                self.assertEqual(a.read(), b.read(), f + " differs between two runs")
        with open(os.path.join(outs[0], "riffsheet.json"), encoding="utf-8") as f:
            A = json.load(f)
        self.assertEqual(A["format_version"], riffsheet_lib.FORMAT_VERSION)
        self.assertEqual(riffsheet_lib.schema.validate(A, riffsheet_lib.schema.ANALYSIS_SCHEMA), [])
        self.assertEqual([c["view"] for c in A["_local"]["confirmations"]], ["shots/shot_02.jpg"])
        self.assertNotIn("{", A["prose"])
        cap = [e for e in A["scene_entities"] if e["kind"] == "subtitle"][0]
        self.assertEqual(cap["time_range"], [2.3, 3.7])
        g = [e for e in A["scene_entities"] if e["kind"] == "graphic"][0]
        self.assertEqual(g["time_range"], [4.5, 5.5])
        self.assertEqual(A["audio"]["voice_segments"][0]["time_range"], [2.3, 3.4])
        # the report reads as an account: beats in order, the spoken line in quotes, no markers or ids
        md = read(os.path.join(outs[0], "riffsheet.md"))
        self.assertIn("## Beat by beat", md)
        self.assertIn("\u201chello world\u201d", md)
        self.assertNotIn("[voice:", md)
        self.assertNotIn("[image:", md)
        self.assertIn("**Keep when remaking.**", md)
        # where sound events fall on the cuts and the caption's appearance: measured, not heard
        sp = A["_local"]["sound_at_picture"]
        self.assertEqual([c["span"] for c in sp["cuts"]["changes"]], [[2.0, 2.0], [4.0, 4.0]])
        self.assertTrue(sp["cuts"]["summary"].startswith("0 of 2 cuts land on a loudness peak or rise"))
        self.assertEqual([(c["id"], c["span"]) for c in sp["captions"]["changes"]], [(cap["id"], [2.3, 2.3])])
        self.assertIn("Sound and picture (measured times, not what the sound is): 0 of 2 cuts", md)

    def test_zoom_view_named_with_or_without_jpg(self):
        # a zoom name carries times and a box (zoom_3.00_10-20-60-70): its dots are not an extension
        ok(self, cs("zoom", self.d, "--at", "3.0", "--box", "0.1,0.2,0.6,0.7"))
        z = [f for f in index(self.d)["followups"] if f.get("cmd") == "zoom"][-1]
        name = os.path.basename(z["images"][0]["path"])
        self.assertTrue(name.endswith(".jpg") and "." in name[:-4], name)
        for k, ref in enumerate((name[:-4], name)):
            j = self.write(f"j_zoom{k}.json", "Bars stand on a {table|%s}." % ref)
            out = os.path.join(clips.WORK, f"build zoom {k}")
            ok(self, cs("build", self.d, "--judgment", j, "--out", out))
            with open(os.path.join(out, "riffsheet.json"), encoding="utf-8") as f:
                A = json.load(f)
            self.assertEqual([c["view"] for c in A["_local"]["confirmations"]], [z["images"][0]["path"]])

    def test_scan_is_repeatable(self):
        d2 = os.path.join(clips.WORK, "scan main again")
        ok(self, cs("scan", CLIPS["main"], "--out", d2, "--transcript", CLIPS["main_transcript"]))
        a, b = index(self.d), index(d2)
        for x in (a, b):
            x.pop("scan_seconds")
            x.pop("followups", None)
        self.assertEqual(a, b)
        base = [it["id"] for it in json.loads(read(os.path.join(d2, "ledger.json")))]
        cams = [f"camera:S{k}" for k in range(1, 4)]
        self.assertEqual(base, ["cut:1", "cut:2", "line:L0"] + cams + [f"sound:{k}" for k in range(1, 6)])
        here = [it["id"] for it in json.loads(read(os.path.join(self.d, "ledger.json")))]
        self.assertEqual(here[: len(base)], base)  # what the follow-up commands added comes after
        for root, _, files in os.walk(d2):
            for f in files:
                if f.endswith((".jpg", ".json")) and f not in ("index.json", "ledger.json"):
                    rel = os.path.relpath(os.path.join(root, f), d2)
                    with open(os.path.join(d2, rel), "rb") as x, open(os.path.join(self.d, rel), "rb") as y:
                        self.assertEqual(x.read(), y.read(), rel)

    def test_nothing_after_the_last_beat_is_left_out_of_the_account(self):
        """The last slot ending before the video does is a problem, and the files are still written: the prose
        segment and the graphic after its end are told in the last beat, as riffsheet.json holds them."""
        J = judgment("Bars stand still.", *self.ids)
        J["slots"] = [
            {"to": to, "formula": dict(J["slots"][0]["formula"], funnel_stage=st)}
            for to, st in (("S2", "hook"), ("S3", "build"))
        ]
        p = os.path.join(clips.WORK, "j last beat early.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(J, f)
        out = os.path.join(clips.WORK, "build last beat early")
        r = cs("build", self.d, "--judgment", p, "--out", out)
        ok(self, r)
        self.assertIn("last slot must end at 'end'", r.stdout)
        parts = read(os.path.join(out, "riffsheet.md")).split("\n### ")[1:]
        self.assertTrue(parts[-1].startswith("2. Build · 00:02.0–00:04.0"), parts[-1])
        for words in (
            "**00:04.0–00:06.0** Cells swarm while a red block shows.",
            "Also on screen: a marker (00:04.5–00:05.5).",
        ):
            self.assertEqual([k for k, x in enumerate(parts, 1) if words in x], [2], words)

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
        J = judgment("Bars stand still.", *clips.caption_ids(d))
        j = os.path.join(clips.WORK, "j rescanned.json")
        with open(j, "w", encoding="utf-8") as f:
            json.dump(J, f)
        ok(self, cs("build", d, "--judgment", j))  # into DIR/out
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
            f"`build` that writes there replaces them, one REFUSED or whose output breaks the format removes them, "
            f"and any other that stops on an error leaves them\n",
            r.stdout,
        )
        del J["lines"]  # the new video has no transcript: the judgment's caption region is what is read
        with open(j, "w", encoding="utf-8") as f:
            json.dump(J, f)
        refused(self, cs("build", d, "--judgment", j, "--out", out), "text region 'cap' not found")
        self.assertTrue(all(os.path.exists(p) for p in built))  # a build stopped by an error leaves them
        self.assertIn("TEXT REGIONS read so far (use the name in the judgment file): G1, mine\n", cs("build", d).stdout)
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
        self.assertIn("TEXT REGIONS read so far (use the name in the judgment file): G1\n", cs("build", d).stdout)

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
            f"scan into this folder starts its analysis over: run the follow-up commands and the hearing check again)",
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

    def test_output_that_breaks_the_format_is_not_written(self):
        j = judgment("Bars stand on a {table|shot_02}.", *self.ids)
        j["graphics"][0]["description"] = 7  # must be text
        p = os.path.join(clips.WORK, "j3.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(j, f)
        out = os.path.join(clips.WORK, "build bad")
        r = cs("build", self.d, "--judgment", p, "--out", out)
        refused(self, r, "does not fit the format", "description")
        self.assertFalse(os.path.exists(os.path.join(out, "riffsheet.json")))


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
        items = []
        for name, rec in runs.items():
            with open(os.path.join(cls.d, "look", name + ".json"), "w", encoding="utf-8") as f:
                json.dump(rec, f)
            for g in rec["segments"]:
                if g.get("id"):
                    items.append(
                        riffsheet_lib.ledger.item(g["id"], "move", (g["from"], g["to"]), f"{name}: {g['kind']}")
                    )
        riffsheet_lib.ledger.add(cls.d, items)

    def build(self, name, cap=None, red=None, skip=()):
        j = judgment("Bars stand still.", *self.ids)
        if cap:
            j["captions"][0]["motion"] = cap
        if red:
            j["graphics"][0]["motion"] = red
        why = "not this test's point"
        j["skip"] = [{"id": i, "why": why} for i in ("state:cap:T1-T99", "sound:1-99", "camera:S1-99", *skip)]
        p = os.path.join(clips.WORK, f"j motion {name}.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(j, f)
        out = os.path.join(clips.WORK, f"build motion {name}")
        r = cs("build", self.d, "--judgment", p, "--out", out)
        ok(self, r)
        return r, json.loads(read(os.path.join(out, "riffsheet.json")))

    def test_the_entrance_goes_into_the_params(self):
        others = ["move:red_early:1", "move:red_none:1", "move:cap_in:2", "move:red_in:1"]
        r, A = self.build("in", cap="cap_in", skip=others)
        cap = next(e for e in A["scene_entities"] if e["id"] == "caption_vs1")
        keys = ("enter_style", "enter_dx", "enter_dy", "enter_scale", "enter_opacity", "enter_dur", "enter_ease")
        self.assertEqual({k: cap["params"][k] for k in keys}, ENTER)
        self.assertEqual({cap["_src"]["params." + k] for k in keys}, {"measured"})
        motion = A["_local"]["motion"]
        self.assertEqual(motion[0]["track"], "cap_in")
        self.assertEqual(motion[0]["exit"], EXIT)  # the exit stays local
        self.assertNotIn("exit_dur", cap["params"])
        # the entrance's ledger item is accounted for by the caption that takes it
        led = {it["id"]: it for it in A["_local"]["ledger"]["items"]}
        self.assertEqual(
            led["move:cap_in:1"]["accounted_by"], ["caption caption_vs1 takes its entrance (motion cap_in)"]
        )
        self.assertIn("CHECKS: all passed", r.stdout)
        # a graphic takes the six keys, without a style
        r, A = self.build("graphic", red="red_in", skip=others[:3] + ["move:cap_in:1"])
        red = next(e for e in A["scene_entities"] if e["id"] == "red_box")
        self.assertNotIn("enter_style", red["params"])
        self.assertEqual(red["params"]["enter_scale"], 0.6)
        self.assertIn("CHECKS: all passed", r.stdout)
        # compare reads both, as the original's entrances
        caps, grs = riffsheet_lib.compare.original_items(A)
        self.assertEqual(grs[0]["enter"]["enter_dur"], 0.2)

    def test_an_entrance_elsewhere_or_none_is_said(self):
        r, A = self.build("early", red="red_early")
        self.assertIn("graphic red_box: the `track` run red_early measured an entrance at 1.000-1.200 s", r.stdout)
        red = next(e for e in A["scene_entities"] if e["id"] == "red_box")
        self.assertNotIn("enter_dur", red["params"])
        r, A = self.build("none", red="red_none")
        self.assertEqual(A["_local"]["motion"][0]["enter_why"], "the entrance was not measured")
        r, A = self.build("missing", red="no_such_run")
        self.assertIn("graphic red_box: motion 'no_such_run' is no `track` run of this scan folder", r.stdout)


class BuildChecks(unittest.TestCase):
    """What `build` says about the judgment: ordinary phrases are not details, movements need frames,
    misplaced markers and objects are named plainly, the report reads as plain words."""

    @classmethod
    def setUpClass(cls):
        cls.d = scan("main", "--transcript", CLIPS["main_transcript"])
        for args in (
            ("text", cls.d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap"),
            ("element", cls.d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"),
            ("frames", cls.d, "--from", "2.3", "--to", "2.6", "--name", "moves"),
        ):
            r = cs(*args)
            if r.returncode:
                raise RuntimeError(r.stderr)
        with open(os.path.join(cls.d, "look", "cap.json"), encoding="utf-8") as f:
            states = json.load(f)["states"]
        cls.ids = [next(s["id"] for s in states if s["on"] == t) for t in (2.3, 3.0)]

    def build(self, name, detail="Bars stand still.", edit=None):
        j = judgment(detail, *self.ids)
        if edit:
            edit(j)
        p = os.path.join(clips.WORK, name + ".json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(j, f)
        out = os.path.join(clips.WORK, "build " + name)
        return cs("build", self.d, "--judgment", p, "--out", out), out

    def test_the_words_are_not_read(self):
        """No list of words makes a statement need a mark: details, movements, what the sound is and that nobody
        speaks are all written as given; what the tool checks is the marks."""
        r, _ = self.build(
            "plain",
            "A bottle rests on a shelf; the bars nod twice while music plays and a whoosh lands; nobody speaks "
            "at a brisk pace.",
        )
        ok(self, r)
        self.assertIn("CHECKS: all passed", r.stdout)
        self.assertIn("SOURCES: no source marks in the judgment", r.stdout)

    def test_a_sheet_of_a_window_is_a_view_of_its_moments(self):
        """A `frames` sheet shows its window: a seen mark naming it holds inside that window, and fails in a
        segment it does not reach."""
        r, out = self.build("nod_frames", "The {bars nod twice on a table|seen:moves}.")
        ok(self, r)
        with open(os.path.join(out, "riffsheet.json"), encoding="utf-8") as f:
            self.assertEqual([c["view"] for c in json.load(f)["_local"]["confirmations"]], ["look/moves.jpg"])
        self.assertIn("VIEWS NAMED in seen marks (1): look/moves.jpg", r.stdout)

        def late(j):
            j["segments"][2]["text"] = "Cells swarm while {a red block shows|moves}."

        r, _ = self.build("frames_late", edit=late)
        ok(self, r)
        self.assertIn("look/moves.jpg shows 2.300–2.600 s, outside 4.000–6.000 s", r.stdout)

    def test_object_needs_a_caption_that_labels_it(self):
        def edit(j):
            j["objects"] = [{"id": "bars", "semantic": "color bars", "time": ["S2", "S2.end"], "description": "bars"}]
            j["segments"][1]["text"] = "[image:bars] stand still. " + j["segments"][1]["text"]

        r, _ = self.build("object", edit=edit)
        self.assertIn("object bars: no caption names it as visual_anchor", r.stdout)

        def labeled(j):
            edit(j)
            j["captions"][0]["visual_anchor"] = "bars"

        r, _ = self.build("object_labeled", edit=labeled)
        ok(self, r)
        self.assertIn("CHECKS: all passed", r.stdout)

    def test_voice_marker_in_the_wrong_segment_is_named_once(self):
        def edit(j):
            j["segments"][1]["text"] = "Bars stand still; a hard cut at 00:04.0."
            j["segments"][2]["text"] = "Cells swarm; the voice says hello world [voice:vs1]."

        r, _ = self.build("voice", edit=edit)
        self.assertIn("[voice:vs1] is in segment 3, but the line starts at 2.300, inside segment 2", r.stdout)
        self.assertNotIn("nearest marker", r.stdout)

    def test_id_as_a_plain_word_and_counts(self):
        r, _ = self.build("ids", "The protagonist waits by {a table|zoom_9.99}.")
        self.assertIn("the id 'protagonist' is written as a plain word", r.stdout)
        self.assertRegex(r.stdout, r"CHECKS: \d+ ran: \d+ passed, 2 failed \(1 listed here and 1 under SOURCES below\)")

    def test_report_words(self):
        def edit(j):
            j["slots"][0]["formula"]["funnel_stage"] = "cta"

        r, out = self.build("report", edit=edit)
        ok(self, r)
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn("### 1. Call to action · ", md)
        self.assertIn("Captions of the spoken words: \u201cHELLO WORLD\u201d (00:02.3\u201300:03.7).", md)

    def test_mouth_takes_a_word_range(self):
        r = cs("mouth", self.d, "--box", "0.3,0.3,0.7,0.5", "--words", "0-1")
        ok(self, r)
        self.assertIn("mouth: ", r.stdout)
        self.assertIn("hello[2.30-2.60]", r.stdout)
        self.assertIn("world[3.00-3.40]", r.stdout)

    def test_summary_prints_next_once(self):
        lines = read(os.path.join(self.d, "summary.txt")).splitlines()
        self.assertEqual(sum(1 for x in lines if x.startswith("NEXT")), 1)


class SourceMarkNames(MainClipCase):
    """The names views are given, and what each command prints to put after a mark's bar."""

    def test_each_image_states_its_mark_name(self):
        r = cs("zoom", self.d, "--at", "2.5", "--at", "3.2", "--box", "0.1,0.2,0.6,0.7")
        ok(self, r)
        z = [f for f in index(self.d)["followups"] if f.get("cmd") == "zoom"][-1]
        names = [riffsheet_lib.details.view_name(im["path"]) for im in z["images"]]
        for nm, im in zip(names, z["images"]):
            self.assertTrue(im["times"])
            for t in im["times"]:
                self.assertIn("{words|seen:%s@%.3f}" % (nm, t), r.stdout)
        r = cs("zoom", self.d, "--at", "5.0")
        ok(self, r)
        self.assertIn("in a mark: {words|seen:zoom_5.00}", r.stdout)
        # a long window fills several pages: each page is named with its suffix and the frames it shows
        r = cs("frames", self.d, "--from", "0", "--to", "6")
        ok(self, r)
        f = [x for x in index(self.d)["followups"] if x.get("cmd") == "frames"][-1]
        self.assertGreater(len(f["images"]), 1)
        for k, im in enumerate(f["images"], 1):
            nm = riffsheet_lib.details.view_name(im["path"])
            self.assertTrue(nm.endswith("_%02d" % k), nm)
            self.assertIn("in a mark: {words|seen:%s} (frames " % nm, r.stdout)
        # a page of a zoom confirms only the moments it shows
        imgs = [{"cells": 2}, {"cells": 1}]
        self.assertEqual(riffsheet_lib.sheets.page_times(imgs, [1.0, 2.0, 3.0]), [[1.0, 2.0], [3.0]])

    def test_the_sheet_lists_the_ledger_and_the_mark_forms(self):
        r = cs("build", self.d)
        ok(self, r)
        self.assertIn("LEDGER (", r.stdout)
        for row in (
            "cut:1          2.000 s         cut into S2",
            "line:L0        2.300–3.400 s   transcriber's line L0",
        ):
            self.assertIn(row, r.stdout)
        self.assertIn("graphic:red    4.500–5.500 s   drawn element red", r.stdout)
        self.assertIn("SOURCE MARKS: wrap each checkable statement where it is written", r.stdout)
        self.assertIn("so the mark holds only the words that state the measurement", r.stdout)
        self.assertNotIn("DETAIL WORDS", r.stdout)
        r = cs("color", self.d, "--at", "5.0", "--box", "0.13,0.17,0.31,0.24")
        ok(self, r)
        self.assertIn("in a mark: {words|measured:color_5.00_13-17-31-24}", r.stdout)


class MeasuredMarks(MainClipCase):
    """A measured statement's numbers are checked against what it cites: times to within a frame (and the
    precision written), levels and shares to their precision, colors within a tolerance."""

    def test_numbers_agree_with_what_is_cited(self):
        def edit(j):
            j["segments"][1]["text"] = (
                "Bars stand still; {HELLO pops on at 00:02.3 and holds 0.7 s|measured:state:cap:"
                + self.ids[0]
                + "}. The voice says hello world [voice:vs1]; {a hard cut at 4.00 s|measured:cut:2}."
            )
            j["segments"][2]["text"] = (
                "Cells swarm while {a #FE0101 block shows from 4.5 s to 5.5 s|measured:graphic:red,"
                "color_5.00_13-17-31-24}; {it leaves at 5.6 s|measured:graphic:red}; {a #0000FF one|measured:"
                "color_5.00_13-17-31-24}; {it is plain|measured:graphic:red}."
            )

        r, out = self.build("measured", edit=edit)
        ok(self, r)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        states = [(m["words"], m["checks"].get("numbers agree", {}).get("state")) for m in A["_local"]["sources"]]
        self.assertEqual(
            states,
            [
                ("HELLO pops on at 00:02.3 and holds 0.7 s", "passed"),
                ("a hard cut at 4.00 s", "passed"),
                ("a #FE0101 block shows from 4.5 s to 5.5 s", "passed"),
                ("it leaves at 5.6 s", "failed"),
                ("a #0000FF one", "failed"),
                ("it is plain", None),  # no number: nothing to compare, no such check
            ],
        )
        self.assertIn("5.6 s agrees with no measured time of graphic:red: 5.6 s vs graphic:red end 5.5", r.stdout)
        self.assertNotIn("did not run", r.stdout)

    def test_a_measured_mark_with_no_number_lets_all_pass(self):
        """{a hard cut|measured:cut:2}, as METHOD.md has the agent write it: its id exists and lies in the segment,
        and with no number in its words there is nothing to compare, so no check is held back and the build can
        reach all passed (the verifier checks its words against what was measured)."""

        def edit(j):
            j["segments"][1]["text"] += " At 00:04.0 {a hard cut|measured:cut:2}."

        r, out = self.build("measured_no_number", edit=edit)
        ok(self, r)
        self.assertIn("CHECKS: all passed", r.stdout)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        (m,) = A["_local"]["sources"]
        self.assertEqual(
            m["checks"], {"cited ids exist": {"state": "passed"}, "inside the statement": {"state": "passed"}}
        )
        self.assertEqual(A["_local"]["check_counts"]["not_run"], 0)

    def test_an_id_must_exist_and_lie_inside_the_statement(self):
        def edit(j):
            j["segments"][0]["text"] = (
                "A test pattern plays; {a hard cut at 00:04.0|measured:cut:2}; {a loud bang|inferred:loud:9}."
            )

        r, _ = self.build("ids outside", edit=edit)
        ok(self, r)
        self.assertIn("cut:2 is at 4.000–4.000 s, outside 0.000–2.000 s", r.stdout)
        self.assertIn("loud:9: not among this analysis's ids", r.stdout)


class Ledger(MainClipCase):
    """What the analysis has to account for, and how a judgment accounts for it."""

    def test_follow_up_commands_add_their_items_and_a_rerun_replaces_them(self):
        d = os.path.join(clips.WORK, "ledger scan")
        ok(self, cs("scan", CLIPS["main"], "--out", d, "--transcript", CLIPS["main_transcript"]))

        def ids():
            return [it["id"] for it in json.loads(read(os.path.join(d, "ledger.json")))]

        def shown():
            states = json.loads(read(os.path.join(d, "look", "cap.json")))["states"]
            return [f"state:cap:{st['id']}" for st in states if not st.get("empty")]

        cams = [f"camera:S{k}" for k in range(1, 4)]  # camera: one a shot
        sounds = [f"sound:{k}" for k in range(1, 6)]  # sound: a pause or words each
        base = ["cut:1", "cut:2", "line:L0"] + cams + sounds
        self.assertEqual(ids(), base)
        self.assertIn(
            "LEDGER (ledger.json): 11 measured item(s) the analysis accounts for (2 cut, 1 line, 3 camera, 5 sound)",
            read(os.path.join(d, "summary.txt")),
        )
        ok(self, cs("text", d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap"))
        self.assertEqual(ids(), base + shown())
        ok(self, cs("text", d, "--box", "0.05,0.75,0.95,0.88", "--from", "2.0", "--to", "4.5", "--name", "cap"))
        self.assertEqual(ids(), base + shown())
        for _ in (1, 2):
            ok(self, cs("element", d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"))
        self.assertEqual(ids(), base + shown() + ["graphic:red"])
        ok(self, cs("scan", CLIPS["main"], "--out", d, "--transcript", CLIPS["main_transcript"]))
        self.assertEqual(ids(), base)  # a new scan starts the analysis over

    def test_items_not_accounted_for_are_open_checks(self):
        def edit(j):
            j["skip"] = j["skip"][1:]  # the first state that shows no caption is left out
            j["graphics"] = []
            j["segments"][2]["text"] = "Cells swarm while {a red block shows|measured:graphic:red}."

        r, out = self.build("ledger open", edit=edit)
        ok(self, r)
        first = clips.other_states(*self.ids)[0]["id"]
        n = len(json.loads(read(os.path.join(self.d, "ledger.json"))))
        self.assertIn(f"LEDGER: {n} item(s), {n - 1} accounted for, 1 not", r.stdout)
        self.assertIn(f"Not accounted for: {first} at ", r.stdout)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        led = {it["id"]: it["accounted_by"] for it in A["_local"]["ledger"]["items"]}
        self.assertEqual(led["cut:1"], ["a segment boundary"])
        self.assertEqual(led["line:L0"], ["spoken line vs1 holds its words"])
        self.assertEqual(led[f"state:cap:{self.ids[0]}"], ["caption caption_vs1 reads it"])
        self.assertEqual(led["graphic:red"], ["cited by a mark in segment 3 [00:04.0-00:06.0]"])
        self.assertEqual(led[first], [])
        self.assertIn(f"- Not accounted for: {first} at ", read(os.path.join(out, "riffsheet.md")))

    def test_skip_names_an_item_with_why(self):
        def edit(j):
            j["skip"] += [{"id": "cut:9", "why": "x"}, {"id": "cut:1"}, {"id": "cut:2", "why": " "}]

        r, _ = self.build("skips", edit=edit)
        ok(self, r)
        self.assertIn("'cut:9' is not an item of this analysis's ledger", r.stdout)
        self.assertIn('give each as {"id": "cut:3", "why": "why it does not matter here"}', r.stdout)
        self.assertIn("cut:2 has no why", r.stdout)

    def test_a_scan_without_a_ledger_says_the_check_did_not_run(self):
        d = os.path.join(clips.WORK, "scan without a ledger")
        shutil.copytree(self.d, d)
        os.remove(os.path.join(d, "ledger.json"))
        out = os.path.join(clips.WORK, "build without a ledger")
        j = os.path.join(clips.WORK, "j without a ledger.json")
        J = judgment("Bars stand still.", *self.ids)
        del J["skip"]  # names items of a ledger this folder has not
        with open(j, "w", encoding="utf-8") as f:
            json.dump(J, f)
        r = cs("build", d, "--judgment", j, "--out", out)
        ok(self, r)
        self.assertIn("LEDGER: did not run: this scan folder has no ledger.json", r.stdout)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        self.assertEqual(A["_local"]["ledger"]["state"], "not_run")
        self.assertNotEqual(A["_local"]["checks"], "all passed")


class TimedReport(MainClipCase):
    """riffsheet.md lists every spoken line and every caption cue with its times, and the words of a caption
    shown a word at a time with the times they are spoken; its first line says whether verification ran."""

    def test_lines_cues_and_word_times(self):
        r, out = self.build("timed")
        ok(self, r)
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertEqual(
            md.splitlines()[2],
            "**Verification.** Did not run: none of its 4 statements was given to an independent verifier. The "
            "statements below are the agent's, checked only by the tool's own checks (Open checks lists what those "
            "found).",
        )
        self.assertIn("## Spoken lines\n\n- 00:02.30–00:03.40 (voiceover): “hello world”", md)
        self.assertIn(
            "## On-screen text\n\n- “HELLO” 00:02.30–00:03.00; “WORLD” 00:03.00–00:03.70 (the caption of a spoken "
            "line)\n  - each word as spoken (transcript times): HELLO 00:02.30, WORLD 00:03.00",
            md,
        )
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        cap = [e for e in A["scene_entities"] if e["kind"] == "subtitle"][0]
        self.assertEqual(cap["params"]["cue_texts"], ["HELLO", "WORLD"])
        self.assertEqual(
            cap["_cues"], [{"text": "HELLO", "time_range": [2.3, 3.0]}, {"text": "WORLD", "time_range": [3.0, 3.7]}]
        )
        self.assertEqual(cap["_word_times"], {"word_starts": [0.0, 0.7], "word_span": 1.1})
        self.assertEqual(A["_local"]["verification"]["state"], "not_run")
        self.assertEqual(A["format_version"], 2)

    def test_a_caption_whose_words_are_not_spoken_gets_no_word_times(self):
        def edit(j):
            j["captions"][0]["read"] = [[self.ids[0], "GO"], [self.ids[1], "NOW"]]

        r, out = self.build("unspoken", edit=edit)
        ok(self, r)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        cap = [e for e in A["scene_entities"] if e["kind"] == "subtitle"][0]
        self.assertNotIn("_word_times", cap)
        self.assertIn("no word of the caption is a word of vs1's transcript: no word times", cap["_notes"])
        self.assertNotIn("each word as spoken", read(os.path.join(out, "riffsheet.md")))


class PaceAndMessages(MainClipCase):
    """Pace before and after a spelling fix, and the commands and window messages the tool prints."""

    def test_pace_on_the_sheet_before_any_judgment(self):
        r = cs("build", self.d)
        ok(self, r)
        self.assertIn("PACE (measured, per sentence", r.stdout)
        self.assertIn("  0-1: unhurried, 1.82 words/s  | hello world", r.stdout)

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

        def joined(j):
            j["lines"][0]["fix"] = {"hello world": "helloworld"}
            j["segments"][1]["text"] = "Bars stand still. The voice says helloworld [voice:vs1]; a hard cut at 00:04.0."

        r, out = self.build("pace_fixed", edit=joined)
        ok(self, r)
        with open(os.path.join(out, "riffsheet.json"), encoding="utf-8") as f:
            pace = json.load(f)["audio"]["voice_segments"][0]["_pace"]
        self.assertEqual((pace["count"], pace["per_s"]), (1, 0.91))
        self.assertIn("0.91 words/s = unhurried", r.stdout)

    def test_printed_commands_use_the_running_python(self):
        summary = read(os.path.join(self.d, "summary.txt"))
        self.assertIn(shlex.quote(sys.executable) + " -I " + shlex.quote(TOOL) + " text ", summary)
        self.assertNotIn("\n  python3 -I ", summary)

    def test_window_edge_message_allows_a_caption_already_gone(self):
        d = os.path.join(clips.WORK, "scan main window edge")  # its states go into this folder's ledger only
        shutil.copytree(self.d, d)
        r = cs("text", d, "--box", "0.05,0.75,0.95,0.88", "--from", "2.0", "--to", "2.8", "--name", "cap_short")
        ok(self, r)
        self.assertIn("runs past the window: if it shows a caption, its off time is not measured", r.stdout)


class ReportWording(MainClipCase):
    """The wording of riffsheet.md: plain names, quotes, articles, merged items."""

    def test_report_wording(self):
        def edit(j):
            j["lines"] = [{"words": "0-1", "mode": "voiceover", "speaker": "narrator", "fix": {"world": "world."}}]
            j["people"] = [
                {
                    "id": "protagonist",
                    "semantic": "a person",
                    "time": [0, "end"],
                    "attributes": {"role": "protagonist"},
                },
                {
                    "id": "supporting_a",
                    "semantic": "another person",
                    "time": [0, "end"],
                    "attributes": {"role": "supporting"},
                },
            ]
            j["segments"][0]["text"] = "[image:supporting_a] waves; a hard cut at 00:02.0."
            j["segments"][1]["text"] = (
                "[image:protagonist] stands by {a oatmeal wall|shot_02}; [image:supporting_a] waits. "
                "The voice says hello world [voice:vs1]; a hard cut at 00:04.0."
            )
            j["segments"][2]["text"] = "[image:supporting_a] and [image:protagonist] watch while a red block shows."
            j["graphics"][0]["inline_text"] = {"label": "GO NOW"}
            j["report"]["what_happens"] = "A oatmeal wall, a one-off shot and a uniform look."

        r, out = self.build("wording", edit=edit)
        ok(self, r)
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn("An oatmeal wall, a one-off shot and a uniform look.", md)
        self.assertIn("by an oatmeal wall", md)
        self.assertIn("“hello world.”;", md)
        self.assertNotIn("”.", md)
        self.assertIn("A second person waves", md)
        self.assertIn("The video's main person stands", md)
        self.assertIn("the second person waits", md)
        self.assertIn("The second person and the main person watch", md)
        self.assertEqual(md.count("a second person") + md.count("A second person"), 1)
        self.assertIn("a marker: “GO NOW” (", md)

    def test_report_wording_after_quotes_and_uncertain_people(self):
        def edit(j):
            j["lines"][0].update({"fix": {"world": "world."}, "speaker": "protagonist"})
            j["people"] = [
                {
                    "id": "protagonist",
                    "semantic": "a person",
                    "time": [0, "end"],
                    "attributes": {"role": "protagonist"},
                },
                {
                    "id": "supporting_a",
                    "semantic": "the person in every clip",
                    "time": [0, "end"],
                    "attributes": {"role": "supporting"},
                    "uncertain": ["whether every clip shows the same person"],
                },
            ]
            j["segments"][1]["text"] = (
                "Bars stand still. [image:protagonist] says, smiling [voice:vs1]. "
                "[image:supporting_a] waits; a hard cut at 00:04.0."
            )
            j["segments"][1]["cannot_judge"] = ["tone of voice and pitch"]
            j["cannot_judge"] = ["tone of voice, pitch and energy of every line"]

        r, out = self.build("wording3", edit=edit)
        ok(self, r)
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn("smiling: \u201chello world.\u201d", md)
        self.assertIn(".\u201d A second person (uncertain: whether every clip shows the same person) waits", md)
        self.assertIn("- the second person: whether every clip shows the same person", md)
        self.assertIn("- tone of voice, pitch and energy of every line", md)
        self.assertNotIn("- tone of voice and pitch", md)

    def test_articles(self):
        fa = riffsheet_lib.report.fix_articles
        self.assertEqual(fa("a oatmeal sweater, a apple, A egg"), "an oatmeal sweater, an apple, An egg")
        self.assertEqual(
            fa("a one-off, a uniform, a euro, a umbrella, a LED, a 8"),
            "a one-off, a uniform, a euro, an umbrella, a LED, a 8",
        )

    def test_merge_items(self):
        m = riffsheet_lib.report.merge_items
        self.assertEqual(m(["b x", "a b x y", "b x", "z"]), ["a b x y", "z"])
        self.assertEqual(m(["same words", "words same"]), ["same words"])


if __name__ == "__main__":
    unittest.main()
