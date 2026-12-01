"""What scan and the follow-up commands measure, on clips drawn with known times and boxes."""

import contextlib
import json
import os
import random
import shutil
import subprocess
import sys
import unittest
from unittest import mock

from tests import clips
from tests.clips import CLIPS, FPS, SCANS, TOOL, H, W, cs, ff, index, jpeg_size, ok, read, scan

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
import riffsheet_lib.camera  # noqa: E402
import riffsheet_lib.constants  # noqa: E402
import riffsheet_lib.layers  # noqa: E402
import riffsheet_lib.media  # noqa: E402
import riffsheet_lib.picture  # noqa: E402
import riffsheet_lib.sheets  # noqa: E402
import riffsheet_lib.text  # noqa: E402
import riffsheet_lib.util  # noqa: E402


def setUpModule():
    clips.setUpModule()


class ScanFolders(unittest.TestCase):
    """The tests' scan folders are kept by the clip and the scan's arguments: a scan made without a transcript is
    never handed to a test that asks for one with it, whichever test runs first."""

    def test_kept_by_the_clip_and_the_arguments(self):
        calls = []

        def run(*args, env=None):
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, "", "")

        stub = mock.patch.object(clips, "cs", run)
        with stub, mock.patch.dict(SCANS, clear=True), mock.patch.dict(CLIPS, {"probe": "probe.mp4"}):
            plain = scan("probe")
            told = scan("probe", "--transcript", "probe.json")
            self.assertNotEqual(plain, told)
            self.assertEqual((scan("probe"), scan("probe", "--transcript", "probe.json")), (plain, told))
        self.assertEqual([c[4:] for c in calls], [(), ("--transcript", "probe.json")])  # each scanned once


class Measurements(unittest.TestCase):
    def test_hard_cut_found(self):
        ix = index(scan("main", "--transcript", CLIPS["main_transcript"]))
        cuts = [e for e in ix["events"] if e["kind"] == "cut"]
        self.assertEqual([round(e["t"], 3) for e in cuts], [2.0, 4.0])
        self.assertTrue(all(e["onset"] == "abrupt" for e in cuts))
        self.assertEqual([(s["start"], s["end"]) for s in ix["shots"]], [(0.0, 2.0), (2.0, 4.0), (4.0, 6.0)])

    def test_caption_change_on_still_picture_is_not_a_cut(self):
        ix = index(scan("main", "--transcript", CLIPS["main_transcript"]))
        inside = [e for e in ix["events"] if 2.0 < e["t"] < 4.0]
        self.assertTrue(inside, "the caption change should be reported")
        self.assertTrue(all(e["kind"] != "cut" for e in inside), inside)
        self.assertIn("band", [e["kind"] for e in inside])

    def test_caption_on_and_off_times_exact(self):
        d = scan("main", "--transcript", CLIPS["main_transcript"])
        r = cs("text", d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap")
        ok(self, r)
        with open(os.path.join(d, "look", "cap.json"), encoding="utf-8") as f:
            states = json.load(f)["states"]
        spans = [(s["on"], s["off"]) for s in states]
        self.assertIn((2.3, 3.0), spans)  # HELLO
        self.assertIn((3.0, 3.7), spans)  # WORLD
        self.assertIn("hello", [s["spoken_during"] for s in states if (s["on"], s["off"]) == (2.3, 3.0)][0])

    def test_change_in_one_pane_is_a_panel_change(self):
        ix = index(scan("split"))
        self.assertFalse(ix["facts"]["has_audio"])
        self.assertIsNone(ix["audio"])
        ev = [e for e in ix["events"] if abs(e["t"] - 1.5) < 0.04]
        self.assertEqual(len(ev), 1, ix["events"])
        self.assertEqual(ev[0]["kind"], "panel")
        x0, y0, x1, y1 = ev[0]["box"]
        self.assertGreaterEqual(y0, 0.5)  # inside the bottom pane (it starts at 0.6)
        self.assertEqual((x0, x1, y1), (0.0, 1.0, 1.0))
        self.assertEqual(len(ix["shots"]), 1)

    def test_frame_times_are_decoder_timestamps(self):
        truths = {}  # each clip's frame times as ffprobe reports them
        for name in ("main", "vfr"):
            d = scan(name) if name != "main" else scan("main", "--transcript", CLIPS["main_transcript"])
            with open(os.path.join(d, "frames.json")) as f:
                pts = json.load(f)["pts"]
            r = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "v",
                    "-show_entries",
                    "frame=pts_time,best_effort_timestamp_time",
                    "-of",
                    "json",
                    CLIPS[name],
                ],
                capture_output=True,
                text=True,
            )
            fr = json.loads(r.stdout)["frames"]
            truth = [float(x.get("pts_time", x.get("best_effort_timestamp_time"))) for x in fr]
            self.assertEqual(len(pts), len(truth))
            self.assertLess(max(abs(a - b) for a, b in zip(pts, truth)), 1e-6)
            truths[name] = truth
        ix = index(scan("vfr"))
        self.assertTrue(ix["facts"]["variable_frame_rate"])
        # 30 + 12 + 24 frames are drawn, and the encoder may store one fewer (Ubuntu's ffmpeg 8.0.1 stores 65)
        self.assertEqual(ix["facts"]["frames"], len(truths["vfr"]))
        # what a sheet prints under a cell is that frame's time: the frames sheet of the 12 fps part (1.000,
        # 1.083, 1.167 and 1.250 as drawn)
        r = cs("frames", scan("vfr"), "--from", "1.0", "--to", "1.3")
        ok(self, r)
        part = [t for t in truths["vfr"] if 1.0 - 1e-6 <= t <= 1.3 + 1e-6]
        self.assertIn(f"{len(part)} real frames {part[0]:.3f}–{part[-1]:.3f}", r.stdout)

    def test_element_box_and_times(self):
        d = scan("main", "--transcript", CLIPS["main_transcript"])
        r = cs("element", d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red")
        ok(self, r)
        with open(os.path.join(d, "look", "red.json"), encoding="utf-8") as f:
            m = json.load(f)["measured"]
        truth = [40 / W, 100 / H, 120 / W, 160 / H]
        for got, want, size in zip(m["box"], truth, (W, H, W, H)):
            self.assertLessEqual(abs(got - want) * size, 3.0, (m["box"], truth))
        self.assertAlmostEqual(m["on"], 4.5, delta=0.5 / FPS)
        self.assertAlmostEqual(m["off"], 5.5, delta=0.5 / FPS)

    def test_rotated_video_is_shown_upright(self):
        d = scan("rotated")
        ix = index(d)
        self.assertEqual((ix["facts"]["width"], ix["facts"]["height"]), (640, 360))
        r = cs("color", d, "--at", "0.5", "--box", "0.02,0.70,0.13,0.97")  # where the block shows
        ok(self, r)
        self.assertRegex(r.stdout, r"\n  \d+%  #\w+  red ")

    def test_odd_dimensions(self):
        d = scan("odd")
        self.assertEqual((index(d)["facts"]["width"], index(d)["facts"]["height"]), (241, 427))
        ok(self, cs("text", d, "--box", "0.1,0.1,0.9,0.3"))
        ok(self, cs("zoom", d, "--at", "0.5", "--box", "0.33,0.33,0.67,0.67"))

    def test_long_video_warns_and_runs(self):
        d = os.path.join(clips.WORK, "scan long")
        r = cs("scan", CLIPS["long"], "--out", d)
        ok(self, r)
        self.assertIn("warning: 200 s video", r.stderr)
        self.assertIn("short clips", r.stderr)
        self.assertEqual(index(d)["overview_step_s"], 3.75)

    def test_every_image_within_size_cap(self):
        d = scan("main", "--transcript", CLIPS["main_transcript"])
        for args in (
            ("zoom", d, "--at", "1", "--at", "3", "--at", "5"),
            ("frames", d, "--from", "0", "--to", "6"),
            ("mouth", d, "--box", "0.3,0.3,0.7,0.5", "--from", "2", "--to", "3.5", "--every-frame"),
            ("text", d, "--box", "0.02,0.02,0.98,0.98", "--name", "whole"),
        ):
            ok(self, cs(*args))
        n = 0
        for folder in [d] + list(SCANS.values()):
            for root, _, files in os.walk(folder):
                for f in files:
                    if f.endswith(".jpg"):
                        w, h = jpeg_size(os.path.join(root, f))
                        n += 1
                        self.assertLessEqual(max(w, h), riffsheet_lib.constants.MAX_SIDE, f)
                        self.assertLessEqual(w * h, riffsheet_lib.constants.MAX_PIXELS, f)
        self.assertGreater(n, 10)


class CaptionsAndFrames(unittest.TestCase):
    """A caption that leaves before a cut, a layer that cannot be told from still picture, and one-frame
    flashes and dips: measured right, or withdrawn."""

    @classmethod
    def setUpClass(cls):
        cls.d = scan("fx", "--transcript", CLIPS["fx_transcript"])
        r = cs("text", cls.d, "--box", "0.05,0.36,0.95,0.60", "--to", "1.95", "--name", "cap")
        if r.returncode:
            raise RuntimeError(r.stderr)
        cls.text_out = r.stdout
        with open(os.path.join(cls.d, "look", "cap.json"), encoding="utf-8") as f:
            cls.states = json.load(f)["states"]

    def test_caption_gone_before_cut_is_a_state_with_no_layer(self):
        on = [s for s in self.states if s["on"] == 0.0][0]
        self.assertEqual(on["off"], 1.5)
        self.assertNotIn("empty", on)
        after = [s for s in self.states if s["on"] == 1.5]
        self.assertEqual(len(after), 1, self.states)
        self.assertIn("empty", after[0])
        self.assertIn("NO LAYER", self.text_out)

    def test_build_ends_a_chunk_at_the_last_state_showing_the_layer(self):
        last = self.states[-1]["id"]
        formula = {k: "x" for k in riffsheet_lib.constants.FORMULA_KEYS}
        j = {
            "video_format": "single_shot",
            "language": "en",
            "lines": [{"words": "0-3", "mode": "voiceover", "speaker": "narrator"}],
            "captions": [
                {"id": "hook", "region": "cap", "read": [["T1-" + last, "gone soon"]], "semantic": "a hook line"}
            ],
            "segments": [
                {"to": "end", "text": "Cells swarm, then bars, then a test pattern; the voice says a line [voice:vs1]."}
            ],
            "slots": [{"to": "end", "formula": formula}],
            "report": {"what_happens": "x", "why_it_holds": "x", "swappable": []},
        }
        p = os.path.join(clips.WORK, "j_fx.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(j, f)
        out = os.path.join(clips.WORK, "build fx")
        r = cs("build", self.d, "--judgment", p, "--out", out)
        ok(self, r)
        with open(os.path.join(out, "riffsheet.json"), encoding="utf-8") as f:
            A = json.load(f)
        cap = [e for e in A["scene_entities"] if e["kind"] == "subtitle"][0]
        self.assertEqual(cap["time_range"], [0.0, 1.5])
        self.assertEqual(cap["_src"]["time_range"], "measured")
        self.assertIn("shows no drawn layer", " ".join(cap["_notes"]))
        # a layer the still cells held with reaches the box's edges: size and place withdrawn, not guessed
        self.assertNotIn("approximate_size", cap["params"])
        self.assertNotIn("position_y_ratio", cap["params"])
        # one line holding a sentence end and a comma, each followed by a pause: both warned about
        self.assertIn("WARNINGS (2)", r.stdout)
        self.assertIn("'Gone.' (word 0) ends a sentence", r.stdout)
        self.assertIn("'again,' (word 2) is followed by a 0.30 s pause", r.stdout)

    def test_layer_held_with_still_picture_is_withdrawn(self):
        ly = [s for s in self.states if s["on"] == 0.0][0]["layer"]
        self.assertFalse(ly.get("measured"), ly)
        self.assertIn("reaches", ly.get("why", "") + json.dumps(ly))

    def test_one_frame_flash_and_dip_are_measured(self):
        ix = index(self.d)
        between = {r["t"]: r for e in ix["events"] for r in e.get("between", [])}
        flash, dip = between.get(2.5), between.get(3.0)
        self.assertIsNotNone(flash, ix["events"])
        self.assertIsNotNone(dip, ix["events"])
        self.assertEqual((flash["vs_before"], flash["vs_after"]), ("lighter", "lighter"))
        self.assertEqual((dip["vs_before"], dip["vs_after"]), ("darker", "darker"))
        self.assertGreater(flash["luma"][1], 200)
        self.assertLess(dip["luma"][1], 40)
        self.assertFalse(flash["mix_of_neighbors"])
        summary = read(os.path.join(self.d, "summary.txt"))
        self.assertIn("frame 2.500 s #75 is lighter than both neighbors (a flash)", summary)
        self.assertIn("frame 3.000 s #90 is darker than both neighbors (a dip)", summary)

    def test_flash_over_the_bars_is_no_cut_and_the_dip_into_the_pattern_is_a_fade(self):
        ix = index(self.d)
        self.assertEqual(
            [(e["kind"], e.get("transition"), e["t"]) for e in ix["events"]][1:],
            [
                ("flash", None, 2.5),  # the bars come back after the white frame: the same picture
                ("cut", "fade", 3.0),  # the black frame leads to another picture
            ],
        )
        # the last shot ends where the video does: 4 s and one frame as drawn, which ffmpeg 7 stores as 120
        # frames (4.000) and 8 and 9 as 121 (4.033)
        end = ix["facts"]["duration_video_s"]
        self.assertAlmostEqual(end, 4.017, delta=0.017)
        self.assertEqual(
            [(sh["start"], sh["end"], sh.get("in_by")) for sh in ix["shots"]],
            [(0.0, 2.0, None), (2.0, 3.0, "cut"), (3.0, end, "fade")],
        )
        self.assertEqual(ix["shots"][1]["inner_events"], ["E2"])
        summary = read(os.path.join(self.d, "summary.txt"))
        self.assertIn(
            "in by fade 3.000–3.033 s, peak 3.033 s [scdet]; frame 3.000 s #90 is nearly one level all over", summary
        )
        self.assertIn("E2 2.500 s flash 2.500 s #75, 0.00 of the picture changed", summary)  # its own frame
        self.assertIsNone(ix["events"][1]["box"])
        self.assertGreaterEqual(ix["events"][2]["changed_across"], 0.5)  # the whole picture: another one


class FlashesAndFades(unittest.TestCase):
    """A flash over one framing is no cut and starts no shot, also over a moving picture or camera; a white
    or black frame between two pictures, or frames that mix them, start a new shot named for what they are
    (a fade, a dissolve); a jump hidden by a flash is left to the agent, as a POSSIBLE JUMP CUT."""

    @classmethod
    def setUpClass(cls):
        work = clips.WORK
        white = "drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable="
        bars = f"smptehdbars=s={W}x{H}:r={FPS}:d=1"
        # 3 s: cells of the game of life (the whole picture moves every frame), all white on part frames 30
        # (1.000 s: a flash, the cells go on after it) and 59 (1.967 s, the last before the bars), then still
        # bars; tone bursts at 1.0 (on the flash), 1.967 (on the white frame) and 2.5 (on no change)
        cls.flash = os.path.join(work, "flash and fade.mp4")
        on = "+".join(f"between(t,{x:g},{x + 0.2:g})" for x in (1.0, 1.967, 2.5))
        ff(
            "-f", "lavfi", "-i", clips.life(W, H, 3, "#3050C0", ",trim=duration=2"),
            "-f", "lavfi", "-i", bars,
            "-f", "lavfi", "-i", f"aevalsrc=exprs='0.5*sin(2*PI*700*t)*({on})':s=16000:d=3",
            "-filter_complex", f"[0:v]setpts=PTS-STARTPTS,{white}'eq(n,30)+eq(n,59)'[a];[a][1:v]concat=n=2:v=1:a=0,"
            "format=yuv420p[v]",
            "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-crf", "18", "-c:a", "aac", cls.flash,
        )  # fmt: skip
        # 2 s: a still test pattern whose last frame (part frame 29, 0.967 s) is all white, then still bars
        cls.white = os.path.join(work, "white between two pictures.mp4")
        ff(
            "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r={FPS}:d=1", "-f", "lavfi", "-i", bars,
            "-filter_complex", f"[0:v]{white}'eq(n,29)'[a];[a][1:v]concat=n=2:v=1:a=0,format=yuv420p[v]",
            "-map", "[v]", "-c:v", "libx264", "-crf", "18", cls.white,
        )  # fmt: skip
        # 2 s on a still gray-blue background: a moving test pattern 100x180 at x 120, y 300 jumps to x 170,
        # y 340 through one white frame (frame 29, 0.967 s): a jump cut inside one framing, with a flash
        cls.jump = os.path.join(work, "jump through white.mp4")
        ff(
            "-f", "lavfi", "-i", f"color=c=0x506070:s={W}x{H}:r={FPS}:d=2",
            "-f", "lavfi", "-i", f"testsrc2=s=100x180:r={FPS}:d=2",
            "-filter_complex", "[1:v]split[p][q];[0:v][p]overlay=x=120:y=300:enable='lt(t,0.98)'[a];"
            f"[a][q]overlay=x=170:y=340:enable='gte(t,0.98)',{white}'eq(n,29)',format=yuv420p[v]",
            "-map", "[v]", "-c:v", "libx264", "-crf", "18", cls.jump,
        )  # fmt: skip
        # 3 s: a camera pans over one still frame of a test pattern at 8 px a frame; a white veil on frame 30
        # (1.000 s) and on frames 60-61 (2.000 s, fading): each frame after a flash is 16 or 24 px on
        cls.pan = os.path.join(work, "flash over a pan.mp4")
        veil = "drawbox=x=0:y=0:w=iw:h=ih:color=white@{a}:t=fill:enable='eq(n,{n})'"
        ff(
            "-f", "lavfi", "-i", f"testsrc2=s=1200x{H}:r={FPS}:d=3",
            "-vf", f"trim=end_frame=1,loop=loop=89:size=1:start=0,setpts=N/{FPS}/TB,crop={W}:{H}:'8*n':0,"
            + ",".join(veil.format(a=a, n=n) for a, n in ((0.6, 30), (0.6, 60), (0.3, 61)))
            + ",format=yuv420p",
            "-r", str(FPS), "-c:v", "libx264", "-crf", "18", cls.pan,
        )  # fmt: skip
        # 3 s of a moving picture (game of life) with a caption 0.5-2.5 s (part frames 15-74) and a white veil
        # over everything, caption too, on frame 45 (1.500 s)
        cls.veiled = os.path.join(work, "flash over a caption.mp4")
        ff(
            "-f", "lavfi", "-i", clips.life(W, H, 3, "#3050C0", ",trim=duration=3"),
            "-vf", clips.text_filter("HELLO THERE", 15, 74, 500) + "," + veil.format(a=0.7, n=45) + ",format=yuv420p",
            "-c:v", "libx264", "-crf", "18", cls.veiled,
        )  # fmt: skip
        # 3 s of noise (every pixel changes every frame), a white veil on frame 45 (1.500 s), and a card
        # x 40-160, y 60-120 from frame 46, right after it, to the end
        cls.card = os.path.join(work, "card after a flash.mp4")
        ff(
            "-f", "lavfi", "-i", f"color=c=gray:s={W}x{H}:r={FPS}:d=3",
            "-vf", "noise=alls=90:allf=t,drawbox=x=40:y=60:w=120:h=60:color=0x2040C0:t=fill:enable='gte(n,46)',"
            "drawbox=x=60:y=75:w=80:h=30:color=red:t=fill:enable='gte(n,46)',"
            + veil.format(a=0.7, n=45) + ",format=yuv420p",
            "-c:v", "libx264", "-crf", "18", cls.card,
        )  # fmt: skip
        # 2 s: a test pattern, then bars, mixed over 0.1 s from 1.0 s (three frames, each a blend of the two)
        cls.dissolve = os.path.join(work, "dissolve.mp4")
        ff(
            "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r={FPS}:d=1.5", "-f", "lavfi", "-i", bars,
            "-filter_complex", "[0:v][1:v]xfade=transition=fade:duration=0.1:offset=1.0,format=yuv420p[v]",
            "-map", "[v]", "-c:v", "libx264", "-crf", "18", cls.dissolve,
        )  # fmt: skip

    def scan_of(self, clip, name):
        d = os.path.join(clips.WORK, "scan " + name)
        if not os.path.exists(os.path.join(d, "index.json")):
            ok(self, cs("scan", clip, "--out", d))
        return d

    def test_flash_over_a_moving_picture_is_no_cut(self):
        d = self.scan_of(self.flash, "flash and fade")
        ix = index(d)
        self.assertEqual(
            [(e["id"], e["kind"], e.get("transition"), e["t"]) for e in ix["events"]],
            [("E1", "flash", None, 1.0), ("E2", "cut", "fade", 1.967)],
        )
        self.assertEqual(ix["events"][0]["changed_across"], 0.0)
        self.assertIsNone(ix["events"][0]["box"])
        self.assertEqual(
            [(sh["start"], sh["end"], sh.get("in_by")) for sh in ix["shots"]],
            [(0.0, 1.967, None), (1.967, 3.0, "fade")],
        )
        self.assertEqual(ix["shots"][0]["inner_events"], ["E1"])
        summary = read(os.path.join(d, "summary.txt"))
        self.assertIn(
            "E1 1.000 s flash 1.000 s #30, 0.00 of the picture changed from the frame before to the frame after",
            summary,
        )
        self.assertIn(
            "(the whole picture turns lighter and the same framing comes back: not a cut, no new shot)", summary
        )
        self.assertIn("in by fade 1.967–2.000 s", summary)
        # the flash and the fade each land on a burst, counted on their own lines against their own chance
        sc = ix["sound_at_cuts"]
        self.assertEqual([(c["id"], c["kind"], bool(c["on"])) for c in sc["changes"]], [("E2", "fade", True)])
        self.assertEqual(
            [(c["id"], c["kind"], bool(c["on"])) for c in sc["flashes"]["changes"]], [("E1", "flash", True)]
        )
        self.assertIn("  1 of 1 fades land on a loudness peak or rise", summary)
        self.assertIn("  1 of 1 flashes land on a loudness peak or rise", summary)
        self.assertIn("(a flash or dip starts no shot)", summary)
        self.assertIn("  E1 flash 1.000–1.033 s: on", summary)
        r = cs("build", d)
        ok(self, r)
        self.assertIn("cuts at none; fades at 1.967 s; flashes at 1.000 s (a flash or dip starts no shot)", r.stdout)

    def test_two_pictures_joined_by_a_white_frame_stay_two_shots(self):
        d = self.scan_of(self.white, "white between two pictures")
        ix = index(d)
        self.assertEqual([(e["kind"], e.get("transition"), e["t"]) for e in ix["events"]], [("cut", "fade", 0.967)])
        self.assertGreaterEqual(ix["events"][0]["changed_across"], 0.5)
        self.assertEqual([(sh["start"], sh.get("in_by")) for sh in ix["shots"]], [(0.0, None), (0.967, "fade")])
        self.assertIn(
            "of the picture changed from the frame before to the frame after, a whole-picture change",
            read(os.path.join(d, "summary.txt")),
        )

    def test_a_jump_hidden_by_a_flash_is_a_possible_jump_cut(self):
        """Under a white frame the pattern jumps inside one framing: the frames that would show whether it
        moved or jumped are the flash's own, so the agent decides, on jumps.jpg."""
        d = self.scan_of(self.jump, "jump through white")
        ix = index(d)
        (ev,) = ix["events"]
        self.assertEqual((ev["kind"], ev["t"], ev.get("possible_jump_cut")), ("flash", 0.967, True))
        self.assertEqual(len(ix["shots"]), 1)
        b = ev["box"]  # holds both places of the pattern (x 120-270, y 300-520), to the grid cell
        self.assertTrue(b[0] <= 120 / W and b[1] <= 300 / H and b[2] >= 270 / W and b[3] >= 490 / H, b)
        self.assertLess(ev["changed_across"], 0.5)
        self.assertIn("jumps.jpg", [im["path"] for im in ix["images"]])
        summary = read(os.path.join(d, "summary.txt"))
        self.assertIn(
            "the same framing comes back, the box changed: not a cut, no new shot)  POSSIBLE JUMP CUT", summary
        )
        self.assertIn("On a flash or dip it is the part of the picture that changed from the frame before", summary)

    def test_flash_over_a_camera_move_is_no_cut(self):
        ix = index(self.scan_of(self.pan, "flash over a pan"))
        self.assertEqual([(e["kind"], e["t"]) for e in ix["events"]], [("flash", 1.0), ("flash", 2.0)])
        self.assertEqual(len(ix["shots"]), 1)

    def test_caption_under_a_flash_stays_measured(self):
        """A flash over everything, caption too, changes the picture behind the caption as a cut does: the
        caption is still on after it."""
        d = self.scan_of(self.veiled, "flash over a caption")
        self.assertEqual([(e["kind"], e["t"]) for e in index(d)["events"]], [("flash", 1.5)])
        ok(self, cs("text", d, "--box", "0.05,0.74,0.95,0.86", "--name", "cap"))
        with open(os.path.join(d, "look", "cap.json"), encoding="utf-8") as f:
            states = json.load(f)["states"]
        shown = [(s["on"], s["off"]) for s in states if 0.5 <= s["on"] < 2.5]
        self.assertEqual(shown, [(0.5, 1.5), (1.5, 2.5)])
        self.assertFalse([s for s in states if 0.5 <= s["on"] < 2.5 and s.get("empty")], states)

    def test_card_that_comes_with_a_flash_is_offered(self):
        """What holds through a moving shot is looked for on each side of a flash in it."""
        ix = index(self.scan_of(self.card, "card after a flash"))
        self.assertIn(("flash", 1.5), [(e["kind"], e["t"]) for e in ix["events"]])
        self.assertEqual(ix["fixed_layers"].get("layers", []), [])
        self.assertEqual(
            [(m["box"], m["on"], m["off"]) for m in ix["elements"]],
            [([round(40 / W, 4), round(60 / H, 4), round(160 / W, 4), round(120 / H, 4)], 1.533, 3.0)],
        )

    def test_frames_that_mix_two_pictures_are_a_dissolve(self):
        ix = index(self.scan_of(self.dissolve, "dissolve"))
        self.assertEqual([(e["kind"], e.get("transition")) for e in ix["events"]], [("cut", "dissolve")])
        self.assertEqual([sh.get("in_by") for sh in ix["shots"]], [None, "dissolve"])

    def test_a_judgment_need_not_name_a_flash_and_may_end_a_segment_on_it(self):
        d = self.scan_of(self.flash, "flash and fade")
        formula = {k: "x" for k in riffsheet_lib.constants.FORMULA_KEYS}
        for k, first in enumerate(("S2", 1.0)):
            j = {
                "skip": [clips.CAMERA_SKIP],
                "video_format": "single_shot",
                "language": "en",
                "segments": [
                    {"to": first, "text": "Cells swarm."},
                    {"to": "end", "text": "Cells swarm, then bars after a white frame at 00:02.0."},
                ],
                "slots": [{"to": "end", "formula": formula}],
                "report": {"what_happens": "x", "why_it_holds": "x", "swappable": []},
            }
            p = os.path.join(clips.WORK, f"j_flash{k}.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(j, f)
            out = os.path.join(clips.WORK, f"build flash {k}")
            r = cs("build", d, "--judgment", p, "--out", out)
            ok(self, r)
            # the loudness events of the beats under the pictures, and the sound's windows: accounted for by ranges
            j["skip"] = [
                {"id": "loud:1-99", "why": "the beats of the sound track; not about the pictures here"},
                {"id": "sound:1-99", "why": "the sound track's windows; not about the pictures here"},
                clips.CAMERA_SKIP,
            ]
            with open(p, "w", encoding="utf-8") as f:
                json.dump(j, f)
            r = cs("build", d, "--judgment", p, "--out", out)
            ok(self, r)
            if k == 0:  # the format asks for no flash, but the ledger lists it until it is accounted for
                self.assertRegex(r.stdout, r"CHECKS: \d+ ran: \d+ passed, 1 failed \(all under LEDGER below\)")
                self.assertIn("Not accounted for: flash:1 at 1.000 s (flash over one framing", r.stdout)
                j["skip"].append({"id": "flash:1", "why": "a white frame over the same cells, nothing new shown"})
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(j, f)
                r = cs("build", d, "--judgment", p, "--out", out)
                ok(self, r)
            self.assertIn("CHECKS: all passed", r.stdout)
            self.assertIn("2 shot(s)", r.stdout)
            with open(os.path.join(out, "riffsheet.json"), encoding="utf-8") as f:
                A = json.load(f)
            self.assertEqual(A["_local"]["cuts"], [1.967])
            self.assertEqual(A["_local"]["non_cut_changes"], [{"id": "E1", "t": 1.0, "kind": "flash", "box": None}])
            sp = A["_local"]["sound_at_picture"]
            self.assertTrue(sp["cuts"]["summary"].startswith("1 of 1 fades land on"))
            self.assertTrue(sp["flashes"]["summary"].startswith("1 of 1 flashes land on"))
            md = read(os.path.join(out, "riffsheet.md"))
            self.assertIn("3.0 s · 2 shots", md)
            self.assertIn("1 of 1 fades land on", md)
            self.assertIn("1 of 1 flashes land on", md)


class CaptionGapAndEndCard(unittest.TestCase):
    def test_caption_after_a_one_frame_gap_is_its_own_state(self):
        d = scan("gap")
        r = cs("text", d, "--box", "0.05,0.40,0.95,0.56", "--name", "cap")
        ok(self, r)
        with open(os.path.join(d, "look", "cap.json"), encoding="utf-8") as f:
            st = json.load(f)["states"]
        spans = [(s["on"], s["off"], bool(s.get("empty"))) for s in st]
        self.assertIn((0.0, 1.5, False), spans)
        self.assertIn((1.5, 1.533, False), spans)  # the empty frame, a state of its own
        self.assertIn((1.533, 2.5, False), spans)  # the second caption: on screen, not NO LAYER
        self.assertIn((2.5, 3.0, True), spans)  # gone, the picture behind still moving
        self.assertNotIn("NO STYLE MEASURED", r.stdout)  # its captions' style is measured

    def test_end_card_timed_but_not_boxed(self):
        d = scan("endcard")
        r = cs("element", d, "--box", "0.1,0.35,0.9,0.6", "--at", "1.5", "--name", "card")
        ok(self, r)
        self.assertIn("box not measured", r.stdout)
        self.assertIn("with its times only", r.stdout)
        self.assertNotIn("takes its box", r.stdout)
        formula = {k: "x" for k in riffsheet_lib.constants.FORMULA_KEYS}
        j = {
            "skip": [clips.CAMERA_SKIP],
            "video_format": "single_shot",
            "language": "en",
            "graphics": [{"id": "end_card", "region": "card", "semantic": "an end card", "description": "a card"}],
            "segments": [
                {"to": "S2", "text": "Cells swarm; a hard cut at 00:01.0."},
                {"to": "end", "text": "A white card stays up."},
            ],
            "slots": [{"to": "end", "formula": formula}],
            "report": {"what_happens": "x", "why_it_holds": "x", "swappable": []},
        }
        for k, box in enumerate((None, [0.2, 0.4, 0.8, 0.5])):
            if box:
                j["graphics"][0].update({"box": box, "why": "drawn by eye: the card is a still picture"})
            p = os.path.join(clips.WORK, f"j_card{k}.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(j, f)
            out = os.path.join(clips.WORK, f"build card {k}")
            r = cs("build", d, "--judgment", p, "--out", out)
            ok(self, r)
            if not box:
                self.assertIn("graphic end_card: no box: region card measured its times but not its box", r.stdout)
                continue
            self.assertIn("CHECKS: all passed", r.stdout)
            with open(os.path.join(out, "riffsheet.json"), encoding="utf-8") as f:
                g = [e for e in json.load(f)["scene_entities"] if e["kind"] == "graphic"][0]
            self.assertEqual(g["time_range"], [1.0, 2.0])
            self.assertEqual(g["_src"]["time_range"], "measured")
            self.assertEqual((g["params"]["x_ratio"], g["params"]["width_ratio"]), (0.2, 0.6))


class CaptionLeavingOverAPictureOfItsGray(unittest.TestCase):
    """A caption that leaves over a moving picture close to its own gray moves most of its strokes by less
    than the change threshold, yet they stop holding to within compression noise: it left there. Seen on
    red-carpet, where the caption left over a light shoe sole 5 frames before the state ended."""

    def test_off_time_where_the_strokes_stop_holding(self):
        clip = os.path.join(clips.WORK, "caption over its gray.mp4")
        font = riffsheet_lib.sheets.font_path()
        fo = f"fontfile={riffsheet_lib.media.fq(font)}:" if font else ""
        # 3 s of light noise (every pixel changes every frame) with a still flat band y 340-349 (a still
        # part of the picture, which the state's picture-held layer then mostly is), and a white caption
        # with a thin gray border on frames 0-44 (0.000-1.500 s), a hair fainter on frame 20 so that it does
        # not hold exactly through the whole state: at frame 45 a quarter of its strokes change by more than
        # 40 levels, and nearly none hold
        ff(
            "-f", "lavfi", "-i", f"color=c=0xE0E0E0:s={W}x{H}:r={FPS}:d=3",
            "-vf", f"noise=alls=32:allf=t,drawbox=x=0:y=340:w=iw:h=10:color=0xC8C8C8:t=fill,"
            f"drawtext={fo}text=gone soon:fontsize=40:fontcolor=white:borderw=1:bordercolor=0x606060:"
            "alpha='if(eq(n,20),0.96,1)':x=(w-tw)/2:y=300:enable='between(n,0,44)',format=yuv420p",
            "-c:v", "libx264", "-crf", "18", clip,
        )  # fmt: skip
        d = os.path.join(clips.WORK, "scan caption over its gray")
        r = cs("scan", clip, "--out", d)
        ok(self, r)
        ok(self, cs("text", d, "--box", "0.05,0.42,0.95,0.56", "--name", "cap"))
        with open(os.path.join(d, "look", "cap.json"), encoding="utf-8") as f:
            st = json.load(f)["states"]
        self.assertEqual((st[0]["on"], st[0]["off"]), (0.0, 1.5), st)  # not 3.0: the state ran on to the end


class FramesGiven(riffsheet_lib.text.RegionStates):
    """A region's states from frames given as gray bytes, where the tool decodes them from a video: it says
    exactly which pixels change on which frame, and by how much."""

    AW, AH = 120, 40

    def __init__(self, frames):
        n = len(frames)
        self.frames = frames
        every = frozenset(range(n))  # the camera moves throughout
        super().__init__(None, (0, 0, self.AW, self.AH), list(range(n)), n, None, (), every)

    def decode(self, video, tmp):
        t, n_px = riffsheet_lib.text, self.AW * self.AH
        self.aw, self.ah, self.n_px, self.G = self.AW, self.AH, n_px, self.frames
        size, cols, rows = t.CELL, self.AW // t.CELL, self.AH // t.CELL
        self.n_cells = cols * rows
        dif = [bytes(n_px)]
        dif += [bytes(abs(p - q) for p, q in zip(a, b)) for a, b in zip(self.frames, self.frames[1:])]
        self.cel = []
        for d in dif:
            cells = []
            for cell in range(self.n_cells):
                top, left = divmod(cell, cols)
                starts = [(top * size + k) * self.AW + left * size for k in range(size)]
                cells.append(sum(sum(d[i : i + size]) for i in starts) / size**2 / 255)
            self.cel.append(cells)
        self.lo, self.hi, self.tight = ([t._flags(d, lim) for d in dif] for lim in (t.HOLD_T, t.CHG_T, t.EXACT_T))
        self.ALL = int.from_bytes(b"\x01" * n_px, "big")
        self.tab = riffsheet_lib.util.above(t.CHG_T)


class CaptionOverMovingPicture(unittest.TestCase):
    """A drawn caption over stripes: on each frame some of their 4 px blocks move a little, so that the stripes
    mostly do not hold for long. Taken from what happened on red-carpet, where a shoe is pushed at the lens
    behind the caption."""

    @staticmethod
    def scene(n, caption, panel=lambda f: 0, pulse=(), drift=0.1, moving=1.0):
        """n frames: caption(f) is the caption's number (None: none), panel(f) the columns covered by a panel
        whose own pixels move on every frame. `drift` is the share of the blocks that move on each frame, in
        the `moving` share of the columns; the others hold. On the frames in `pulse` every pixel moves by 6
        levels, as it can where the video codec refreshes."""
        aw, ah = FramesGiven.AW, FramesGiven.AH
        rng, level, out, lift = random.Random(1), {}, [], 0
        blocks = (aw // 4) * (ah // 4)
        for f in range(n):
            for b in range(blocks):
                if rng.random() < drift and b % (aw // 4) < moving * (aw // 4):
                    level[b] = 25 - level.get(b, 0)
            grain = [rng.randrange(30) for _ in range(blocks)]
            if f in pulse:
                lift = 6 - lift
            cols, words, g = panel(f), caption(f), bytearray(aw * ah)
            for y in range(ah):
                for x in range(aw):
                    b = (y // 4) * (aw // 4) + x // 4
                    v = 215 + grain[b] if x < cols else (60 if (x + y) % 16 < 8 else 160) + level.get(b, 0)
                    if words is not None and 13 <= y < 27 and 19 <= x < 101:
                        bar = (x + words) % 5  # thin upright strokes, white inside a dark border
                        if bar < 2 and 14 <= y < 26 and 20 <= x < 100:
                            v = 245
                        elif bar < 4:
                            v = 15
                    g[y * aw + x] = v + lift
            out.append(bytes(g))
        return out

    def test_caption_that_leaves_or_changes_is_found(self):
        R = FramesGiven(self.scene(90, lambda f: 0 if f < 50 else None))
        self.assertEqual([(s[0], s[1], bool(s[5])) for s in R.states()], [(0, 49, False), (50, 89, True)])
        R = FramesGiven(self.scene(110, lambda f: 0 if f < 50 else 2))
        self.assertEqual([(s[0], s[1], bool(s[5])) for s in R.states()], [(0, 49, False), (50, 109, False)])

    def test_a_new_caption_shown_for_long_is_not_an_empty_state(self):
        # one caption gives way to another, and the codec refreshes once, 40 frames later: then no stroke
        # holds exactly through the whole state, and the new caption's hold through its first 24 frames
        R = FramesGiven(self.scene(140, lambda f: 0 if f < 50 else 2, pulse=(90,)))
        self.assertEqual(riffsheet_lib.util._pc(R.exact(50, 139)), 0)
        self.assertEqual([(s[0], s[1], s[5]) for s in R.states()], [(0, 49, None), (50, 139, None)])

    @staticmethod
    def drawn(n, gray, ink, word):
        """n frames of upright strokes of `ink` with no outline, over the gray level gray(f, x, y): word(f) is
        which words they are."""
        aw, ah = FramesGiven.AW, FramesGiven.AH

        def level(f, x, y):
            return ink if 14 <= y < 26 and 20 <= x < 100 and (x + word(f)) % 5 < 2 else gray(f, x, y)

        return [bytes(level(f, x, y) for y in range(ah) for x in range(aw)) for f in range(n)]

    def test_a_caption_over_one_bright_frame_is_not_an_empty_state(self):
        # the picture moves on every frame, and is bright on the new caption's 24th: there the strokes, which
        # hold throughout, have no edges
        rng = random.Random(1)
        picture = [
            [rng.randrange(195, 226) if f == 63 else rng.randrange(40, 131) for _ in range(300)] for f in range(110)
        ]
        frames = self.drawn(110, lambda f, x, y: picture[f][y // 4 * 30 + x // 4], 245, lambda f: 0 if f < 40 else 2)
        states = FramesGiven(frames).states()
        self.assertEqual([(s[0], s[1], s[5]) for s in states], [(0, 39, None), (40, 109, None)])

    def test_a_caption_that_something_moves_behind_is_not_an_empty_state(self):
        # over frames 50-58 a panel covers the whole picture, and the caption stays in front of it. Enough of
        # the strokes held before are the picture's for the change to look like a caption that left
        R = FramesGiven(self.scene(90, lambda f: 0, lambda f: max(0, 14 * (f - 49)), drift=0.4, moving=0.7))
        pc, L8, D = riffsheet_lib.util._pc, R.drawn_before(50, 0), R.changed(49, 58)
        self.assertGreater(pc(D), 0.5 * R.n_px)
        self.assertGreater(pc(D & L8), riffsheet_lib.text.LEFT_SHARE * pc(L8))
        self.assertIsNone(R.empty(58, 89, (50, 57), 0))


class LoneCaptionState(unittest.TestCase):
    """A caption measured from one state alone has no other state to agree with, so its style stands only
    when its own pixels are separated from the picture: a layer that reaches an edge of the box may be a
    still part of the picture running on past it."""

    @classmethod
    def setUpClass(cls):
        clip = os.path.join(clips.WORK, "lone caption.mp4")
        font = riffsheet_lib.sheets.font_path()
        fo = f"fontfile={riffsheet_lib.media.fq(font)}:" if font else ""
        # 2 s of noise (every pixel changes every frame) with a still blue patch x 0-70, y 290-330 (a still
        # part of the picture) and a white caption on a black box, centered at y 295, on throughout
        ff(
            "-f", "lavfi", "-i", f"color=c=gray:s={W}x{H}:r={FPS}:d=2",
            "-vf", f"noise=alls=90:allf=t,drawbox=x=0:y=290:w=70:h=40:color=#4080D0:t=fill,"
            f"drawtext={fo}text=HELLO:fontsize=30:fontcolor=white:borderw=2:bordercolor=black:box=1:"
            "boxcolor=black:boxborderw=6:x=(w-tw)/2:y=295,format=yuv420p",
            "-c:v", "libx264", "-crf", "18", clip,
        )  # fmt: skip
        cls.d = os.path.join(clips.WORK, "scan lone caption")
        r = cs("scan", clip, "--out", cls.d)
        if r.returncode:
            raise RuntimeError(r.stderr)

    def layer(self, box, name):
        r = cs("text", self.d, "--box", box, "--name", name)
        ok(self, r)
        with open(os.path.join(self.d, "look", name + ".json"), encoding="utf-8") as f:
            states = json.load(f)["states"]
        self.assertEqual(len(states), 1, states)
        return states[0]["layer"], r.stdout

    def test_lone_layer_reaching_the_box_edge_is_withdrawn(self):
        ly, out = self.layer("0.05,0.43,0.95,0.55", "wide")  # the blue patch runs on past the box's left edge
        self.assertFalse(ly["measured"], ly)
        self.assertEqual(ly["untrusted"]["edges_reached"], ["left"])
        self.assertIn("the measured layer reaches the left edge of the box, and this region has no color", ly["why"])
        self.assertIn("it may be the picture behind, or the box cuts the text (then a box holding the text", out)
        # no state keeps a style, and the one that reached an edge is named with the remedy for a cut caption
        self.assertIn(
            "NO STYLE MEASURED: no state of this region kept a measured style. In its one state not marked NO LAYER",
            out,
        )
        self.assertIn("In T1, the measured layer reaches an edge of the box: if the box cuts the caption there", out)

    def test_lone_layer_inside_the_box_is_kept(self):
        ly, out = self.layer("0.25,0.43,0.75,0.55", "tight")  # the caption alone, with a margin
        self.assertTrue(ly["measured"], ly)
        self.assertNotIn("edges_reached", ly)
        self.assertTrue(all(c >= 230 for c in riffsheet_lib.util._rgb(ly["fill"])), ly)
        self.assertTrue(all(c <= 30 for c in riffsheet_lib.util._rgb(ly["box_color"])), ly)
        self.assertNotIn("NO STYLE MEASURED", out)


class NoLayerOverMovingPicture(unittest.TestCase):
    """Over a picture that moves, holding through motion separates a layer; when nothing holds, the state
    has no layer, rather than one the picture hides."""

    def test_nothing_held_says_no_layer_held(self):
        import random

        rnd = random.Random(7)
        ow = oh = 16
        F = {i: bytes(rnd.randrange(256) for _ in range(ow * oh * 3)) for i in range(15)}  # noise: all moves
        ly = riffsheet_lib.layers.layer_style(F, [(2, 12, None)], 15, 160, 160, (0, 0, 160, 160), ow, oh)
        self.assertFalse(ly["measured"], ly)
        self.assertEqual(ly["picture_behind"], "moved")
        self.assertRegex(
            ly["why"],
            r"^no layer held through the state: the picture behind moved, and (no pixel|only \d+ pixels?) held "
            r"through it \(20 are needed\)$",
        )


class StatesAgreeingOnStillPicture(unittest.TestCase):
    """A layer reaching two opposite edges of the box is not separated from the picture, and states over one
    still picture agree on its colors: such a layer does not count toward the region's color."""

    @staticmethod
    def rows(*layers):
        return [
            {"id": f"T{k}", "frames": nfr, "layer": {"measured": True, "fill": fill, "evidence": ev, **extra}}
            for k, (fill, nfr, ev, extra) in enumerate(layers, 1)
        ]

    def test_layers_reaching_opposite_edges_do_not_agree_among_themselves(self):
        # a dark brown picked up from hair behind a persistent caption, at three edges of states over one
        # still picture (the outfit-rules header): the old rule took their agreement as the caption's color
        rows = self.rows(
            ("#3C2011", 8, "one edge", {"edges_reached": ["top", "bottom"]}),
            ("#321B12", 8, "one edge", {"edges_reached": ["top", "bottom", "left", "right"]}),
            ("#301F15", 4, "two edges", {"edges_reached": ["bottom"]}),
        )
        riffsheet_lib.layers.trust_styles(rows)
        for r in rows:
            self.assertFalse(r["layer"]["measured"], r)
            self.assertIn("and this region has no color to check it against", r["layer"]["why"])

    def test_layer_reaching_opposite_edges_is_kept_when_states_that_count_agree(self):
        # the long brown state no longer outweighs the white the separated states agree on
        rows = self.rows(
            ("#FCFCFC", 10, "two edges", {}),
            ("#FBFBFB", 10, "two edges", {}),
            ("#F8F8F8", 10, "one edge", {"edges_reached": ["left", "right"]}),  # the box cuts the text
            ("#3C2011", 60, "one edge", {"edges_reached": ["top", "bottom"]}),  # the picture
        )
        riffsheet_lib.layers.trust_styles(rows)
        self.assertEqual([r["layer"]["measured"] for r in rows], [True, True, True, False])
        self.assertIn("differs from this region's color #FCFCFC", rows[3]["layer"]["why"])


class CaptionStyleNotMeasured(unittest.TestCase):
    """Captions that change on the same frames as cuts between still pictures: nothing held through
    motion and every edge is a cut, so no state keeps a style. Each state says what its evidence gave,
    and the region says why none was measured and what to do instead."""

    def test_why_no_style_was_measured(self):
        clip = os.path.join(clips.WORK, "still captions.mp4")
        font = riffsheet_lib.sheets.font_path()
        fo = f"fontfile={riffsheet_lib.media.fq(font)}:" if font else ""
        cap = f"drawtext={fo}text=%s:fontsize=40:fontcolor=white:borderw=3:bordercolor=black:x=(w-tw)/2:y=300"
        # three still pictures of 1 s joined by hard cuts at 1.0 and 2.0, each under its own caption
        ff(
            "-f", "lavfi", "-i", f"smptehdbars=s={W}x{H}:r={FPS}:d=1",
            "-f", "lavfi", "-i", f"color=c=#305080:s={W}x{H}:r={FPS}:d=1",
            "-f", "lavfi", "-i", f"smptebars=s={W}x{H}:r={FPS}:d=1",
            "-filter_complex", f"[0:v]{cap % 'ONE'}[a];[1:v]{cap % 'TWO'}[b];[2:v]{cap % 'THREE'}[c];"
            "[a][b][c]concat=n=3:v=1:a=0,format=yuv420p[v]",
            "-map", "[v]", "-c:v", "libx264", "-crf", "18", clip,
        )  # fmt: skip
        d = os.path.join(clips.WORK, "scan still captions")
        ok(self, cs("scan", clip, "--out", d))
        r = cs("text", d, "--box", "0.05,0.43,0.95,0.56", "--name", "cap")
        ok(self, r)
        with open(os.path.join(d, "look", "cap.json"), encoding="utf-8") as f:
            res = json.load(f)
        self.assertEqual([(s["on"], s["off"]) for s in res["states"]], [(0.0, 1.0), (1.0, 2.0), (2.0, 3.0)])
        for s in res["states"]:
            ly = s["layer"]
            self.assertFalse(ly["measured"], ly)
            self.assertEqual(ly["picture_behind"], "held still")
            self.assertIn("the picture behind held still (100% of the region held through the state", ly["why"])
        self.assertIn("there is no frame before it", res["states"][0]["layer"]["why"])
        self.assertRegex(
            res["states"][1]["layer"]["why"], r"where it appeared, \d+% of the region changed \(over 60%: a cut"
        )
        gap = res["style_not_measured"]
        self.assertIn(
            "Of its 3 states not marked NO LAYER: in 3 (T1, T2, T3), the picture behind held still", gap["why"]
        )
        self.assertIn("look/cap.jpg", gap["what_to_do"])
        self.assertTrue(gap["what_to_do"].startswith("Read the caption's colors"), gap)  # no layer reached an edge
        self.assertIn("NO STYLE MEASURED: no state of this region kept a measured style", r.stdout)


class ElementMessages(unittest.TestCase):
    """What `element` and `text` say about end cards, split seams and arrivals over several frames."""

    def test_full_frame_end_card_keeps_its_times_on_the_first_try(self):
        d = scan("endcard")
        r = cs("element", d, "--box", "0.1,0.35,0.9,0.8", "--at", "1.5", "--name", "card_wide")
        ok(self, r)
        self.assertIn("element card_wide: on 1.000", r.stdout)
        self.assertIn("with its times only", r.stdout)

    def test_box_across_a_split_seam_is_explained(self):
        # the split clip's seam (y 0.6) is too short-lived to be measured as a layout: a second scan folder made
        # from its scan is given the layout a longer clip would get, as `scan` writes it
        d = os.path.join(clips.WORK, "scan split with a layout")
        shutil.copytree(scan("split"), d)
        ix = index(d)
        seam = 0.6
        ix["panes"] = [
            {
                "axis": "top/bottom",
                "seam": seam,
                "seam_px": 384,
                "on": 0.0,
                "off": 3.0,
                "panes": [[0.0, 0.0, 1.0, seam], [0.0, seam, 1.0, 1.0]],
                "evidence": [],
                "id": "P1",
            }
        ]
        with open(os.path.join(d, "index.json"), "w", encoding="utf-8") as f:
            json.dump(ix, f)
        r = cs("text", d, "--box", f"0.05,{seam - 0.1:.2f},0.95,{seam + 0.1:.2f}", "--name", "across")
        ok(self, r)
        self.assertIn("This box crosses the seam between the panes", r.stdout)
        r = cs("text", d, "--box", f"0.05,0.05,0.95,{seam - 0.1:.2f}", "--name", "top_only")
        ok(self, r)
        self.assertNotIn("crosses the seam", r.stdout)

    def test_cell_inside_an_arrival_is_labeled(self):
        clip = os.path.join(clips.WORK, "fade clip.mp4")
        font = riffsheet_lib.sheets.font_path()
        fo = f"fontfile={riffsheet_lib.media.fq(font)}:" if font else ""
        ff(
            "-f",
            "lavfi",
            "-i",
            f"smptehdbars=s={W}x{H}:r={FPS}:d=3",
            "-vf",
            f"drawtext={fo}text=FADE IN:fontsize=44:fontcolor=white:borderw=3:bordercolor=black:"
            f"x=(w-tw)/2:y=500:alpha='if(lt(t\\,1)\\,0\\,min(1\\,(t-1)/0.2))',format=yuv420p",
            "-c:v",
            "libx264",
            "-crf",
            "18",
            clip,
        )
        d = os.path.join(clips.WORK, "scan fade")
        ok(self, cs("scan", clip, "--out", d))
        r = cs("text", d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap")
        ok(self, r)
        self.assertIn("labeled 'mid-change a→b'", r.stdout)
        self.assertIn("not a state of its own", r.stdout)


class ParallelCommands(unittest.TestCase):
    def test_commands_run_at_once_on_one_scan_folder(self):
        """Agents run independent follow-up commands at once: none may break another, and every record
        reaches index.json."""
        d = os.path.join(clips.WORK, "scan main parallel")
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(scan("main", "--transcript", CLIPS["main_transcript"]), d)
        before = len(index(d).get("followups", []))
        box = "0.05,0.75,0.95,0.88"
        cmds = [("text", d, "--box", box, "--name", f"same{k}") for k in range(3)]
        cmds += [("zoom", d, "--at", "1.0", "--name", "z1"), ("zoom", d, "--at", "5.0", "--name", "z2")]
        procs = [
            subprocess.Popen(
                [sys.executable, "-I", TOOL] + list(c), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
            )
            for c in cmds
        ]
        for c, p in zip(cmds, procs):
            _, err = p.communicate()
            self.assertEqual(p.returncode, 0, f"{c[0]} {c[-1]}: {err}")
            self.assertEqual(err, "")
        fu = index(d)["followups"][before:]
        self.assertEqual(
            sorted(f.get("json") or f["images"][0]["path"] for f in fu),
            ["look/same0.json", "look/same1.json", "look/same2.json", "look/z1.jpg", "look/z2.jpg"],
        )
        states = []
        for k in range(3):
            with open(os.path.join(d, "look", f"same{k}.json"), encoding="utf-8") as f:
                states.append(json.load(f)["states"])
        self.assertEqual(states[0], states[1])
        self.assertEqual(states[0], states[2])
        self.assertEqual([f for f in os.listdir(d) if f.startswith(".tmp") or f.endswith((".lock", ".tmp"))], [])


class SoundBlock(unittest.TestCase):
    """The main clip's sound: a steady tone under two words, cut off at the clip's end."""

    def test_levels_events_and_what_lies_under_the_voice(self):
        a = index(scan("main", "--transcript", CLIPS["main_transcript"]))["audio"]
        self.assertEqual(a["silences"], [])  # the tone never stops
        # the track's 6 s and nothing after: the last 100 ms block at 5.9 s, 12 half seconds, and no drop at the
        # end (ffmpeg 7 and 8 also decode the encoder's padding past it, 16 ms here, which made one)
        self.assertEqual((a["rms_100ms"]["t"][-1], len(a["rms_db_per_0_5s"])), (5.9, 12))
        self.assertEqual(a["events"], [])  # a steady tone: no peak, rise or drop
        self.assertEqual(a["energy_segments"][0]["level"], "normal")  # the tone, from the first block
        self.assertEqual(a["under_voice"]["verdict"], "something_continues")  # the tone fills the pauses
        f = a["facts"]
        self.assertEqual(sorted(f), ["deepest_drops", "max", "min", "quietest", "sound_without_words"])
        self.assertTrue(f["sound_without_words"])  # the tone with no word under it
        summary = read(os.path.join(scan("main", "--transcript", CLIPS["main_transcript"]), "summary.txt"))
        self.assertIn("SOMETHING CONTINUES", summary)


class SoundAtCuts(unittest.TestCase):
    """Cuts against tone bursts placed by construction (tests/clips.py, beats and train)."""

    def changes(self, name):
        sc = index(scan(name))["sound_at_cuts"]
        return sc, [(c["span"][0], [x["type"] for x in c["on"]], c["nearest"]) for c in sc["changes"]]

    def test_burst_on_a_cut_off_a_cut_and_none(self):
        sc, ch = self.changes("beats")
        self.assertEqual([c[0] for c in ch], [1.0, 2.0, 4.5])
        self.assertTrue(ch[0][1])  # the burst at 1.0 starts on the cut
        on = sc["changes"][0]["on"][0]
        self.assertLessEqual(abs(on["t"] - 1.0), 0.02)
        self.assertEqual(ch[1][1], [])  # the burst half a second after the cut is not on it ...
        self.assertAlmostEqual(ch[1][2]["t"], 2.5, delta=0.02)  # ... and is named as the nearest, +0.5 s
        self.assertAlmostEqual(ch[1][2]["dt"], 0.5, delta=0.02)
        self.assertEqual(ch[2][1], [])  # nothing within 1 s of the cut at 4.5 lands on it
        self.assertEqual(sc["tolerance_s"], round(1 / 30 + 0.01, 3))
        self.assertEqual(sc["rises"], 3)  # the burst at 3.3 has no cut: counted for the baseline only
        summary = read(os.path.join(scan("beats"), "summary.txt"))
        self.assertIn("SOUND AT THE CUTS", summary)
        self.assertIn("1 of 3 cuts land on a loudness peak or rise", summary)

    def test_steady_train(self):
        sc, ch = self.changes("train")
        self.assertEqual([c[0] for c in ch], [1.0, 2.0, 2.8])
        self.assertEqual([bool(c[1]) for c in ch], [True, True, False])
        self.assertEqual(sc["rises"], 7)
        # seven onsets, each reaching 2 x 0.043 s, over 4 s: 3 cuts would land on one about 0.45 times
        self.assertAlmostEqual(sc["by_chance"], 3 * 7 * 2 * sc["tolerance_s"] / 4.0, delta=0.02)
        self.assertIn("2 of 3 cuts", read(os.path.join(scan("train"), "summary.txt")))

    def test_voice_takes_start_on_the_cuts(self):
        """A talking head cut take to take: each take's voice starts on its first frame, out of a room's floor about
        -60 dB, and each cut lands on that rise, timed to the 10 ms block that holds the cut; chance stays small with
        four rises in 5 s."""
        sc, ch = self.changes("takes")
        self.assertEqual([c[0] for c in ch], [1.2, 2.3, 3.6])
        for c in sc["changes"]:
            rises = [x for x in c["on"] if x["type"] == "cliff_rise"]
            self.assertEqual(len(rises), 1, c)
            self.assertLessEqual(abs(rises[0]["t"] - c["span"][0]), 0.01, c)
            self.assertGreaterEqual(rises[0]["bands"]["full"][0], 30)  # out of the floor: 30 dB or more at once
        self.assertEqual(sc["rises"], 4)  # the first take's voice at 0.1 s has no cut
        self.assertLess(sc["by_chance"], 0.5)
        summary = read(os.path.join(scan("takes"), "summary.txt"))
        self.assertIn("3 of 3 cuts land on a loudness peak or rise", summary)
        self.assertIn("E1 cut 1.200 s: on rise 1.20 s", summary)

    def test_cuts_with_no_sound_events(self):
        sc = index(scan("main", "--transcript", CLIPS["main_transcript"]))["sound_at_cuts"]
        self.assertEqual([c["on"] for c in sc["changes"]], [[], []])  # a steady tone: nothing on the cuts
        self.assertIsNone(index(scan("split"))["sound_at_cuts"])  # no audio stream


class ScanOffersLayersAndJumps(unittest.TestCase):
    """What scan finds without being pointed at: text-like regions, a fixed layer over a moving picture
    (offered as a measured element too), and a small area that changes in one frame (a possible jump cut)."""

    @classmethod
    def setUpClass(cls):
        work = clips.WORK
        cls.fixed = os.path.join(work, "fixed card.mp4")
        # 3 s of noise (every pixel changes every frame) under a white card x 40-160, y 60-120
        ff(
            "-f", "lavfi", "-i", f"color=c=gray:s={W}x{H}:r={FPS}:d=3",
            "-vf", "noise=alls=90:allf=t,drawbox=x=40:y=60:w=120:h=60:color=white:t=fill,"
            "drawbox=x=60:y=75:w=80:h=30:color=red:t=fill,format=yuv420p",
            "-c:v", "libx264", "-crf", "18", cls.fixed,
        )  # fmt: skip
        cls.jump = os.path.join(work, "jump.mp4")
        # 3 s of still bars; a small white square at x 200-240, y 300-340 from frame 45 (1.5 s)
        ff(
            "-f", "lavfi", "-i", f"smptehdbars=s={W}x{H}:r={FPS}:d=3",
            "-vf", "drawbox=x=200:y=300:w=40:h=40:color=white:t=fill:enable='between(n,45,89)',format=yuv420p",
            "-c:v", "libx264", "-crf", "18", cls.jump,
        )  # fmt: skip

    def test_text_region_suggested_for_a_changing_caption(self):
        d = scan("main", "--transcript", CLIPS["main_transcript"])
        regions = index(d)["text_regions"]
        self.assertEqual(len(regions), 1, regions)
        y0, y1 = regions[0]["box"][1], regions[0]["box"][3]
        self.assertTrue(y0 <= 500 / H and 544 / H <= y1, regions[0])  # holds the caption's rows
        self.assertIn("TEXT-LIKE REGIONS", read(os.path.join(d, "summary.txt")))

    def test_fixed_layer_and_element_over_a_moving_picture(self):
        d = os.path.join(clips.WORK, "scan fixed card")
        ok(self, cs("scan", self.fixed, "--out", d))
        ix = index(d)
        layers = ix["fixed_layers"]["layers"]
        self.assertEqual(len(layers), 1, layers)
        b = layers[0]["box"]
        self.assertTrue(b[0] <= 40 / W and b[1] <= 60 / H and b[2] >= 160 / W and b[3] >= 120 / H, b)
        self.assertEqual(len(ix["elements"]), 1, ix["elements"])
        el = ix["elements"][0]
        self.assertEqual(el["box"], [round(40 / W, 4), round(60 / H, 4), round(160 / W, 4), round(120 / H, 4)])
        self.assertEqual((el["on"], el["off"]), (0.0, 3.0))
        self.assertTrue(os.path.exists(os.path.join(d, "look", el["id"] + ".json")))
        self.assertNotIn("untested", ix["fixed_layers"])  # every second of it moved
        self.assertNotIn("not tested:", read(os.path.join(d, "summary.txt")))

    def test_seconds_the_fixed_layer_test_cannot_use_are_named(self):
        # the main clip's still bars from 2.0 to 4.0: the second from 2.0 holds no cut (the one at 4.0 falls
        # in the next), so too much of the picture holds in it to tell a held caption from it
        d = scan("main", "--transcript", CLIPS["main_transcript"])
        ix = index(d)
        fl = ix["fixed_layers"]
        self.assertIn([2.0, 3.0], fl["untested"])
        self.assertEqual(fl["untested"][-1][1], ix["facts"]["duration_video_s"])  # the last ends with the video
        summary = read(os.path.join(d, "summary.txt"))
        line = [ln for ln in summary.splitlines() if ln.startswith("  not tested: ")]
        self.assertEqual(len(line), 1, summary)
        self.assertIn("2.000–3.000", line[0])
        self.assertIn("less than 85% of the picture changed", line[0])
        self.assertIn("take its box from the overview, with a margin, and read it with `text`", line[0])

    def test_whole_video_is_untested_when_the_fixed_layer_test_cannot_run(self):
        # the gap clip: only one of its seconds moves enough, and the test needs two such seconds, so it runs
        # over none of the video, the moving second included
        d = scan("gap")
        ix = index(d)
        fl = ix["fixed_layers"]
        self.assertEqual(fl["blocks_used"], 1, fl)
        self.assertEqual(fl["untested"], [[0.0, ix["facts"]["duration_video_s"]]])
        summary = read(os.path.join(d, "summary.txt"))
        line = [ln for ln in summary.splitlines() if ln.startswith("  not tested: ")]
        self.assertEqual(len(line), 1, summary)
        self.assertIn("the whole video, since the test did not run", line[0])
        self.assertNotIn("less than 85%", line[0])
        self.assertIn("take its box from the overview, with a margin, and read it with `text`", line[0])

    def test_one_frame_change_in_a_still_picture_is_a_possible_jump_cut(self):
        d = os.path.join(clips.WORK, "scan jump")
        r = cs("scan", self.jump, "--out", d)
        ok(self, r)
        ix = index(d)
        jumps = [e for e in ix["events"] if e.get("possible_jump_cut")]
        self.assertEqual([(e["kind"], e["onset"], e["t"]) for e in jumps], [("local", "abrupt", 1.5)])
        self.assertEqual([e for e in ix["events"] if e["kind"] == "cut"], [])
        self.assertIn("jumps.jpg", [im["path"] for im in ix["images"]])
        self.assertIn("POSSIBLE JUMP CUT", r.stdout)


class JumpCut(unittest.TestCase):
    """A jump inside one framing is a cut; a graphic of about the same size popping on is not."""

    def test_jump_is_a_cut_and_the_pop_is_not(self):
        d = scan("jumpcut")
        ev = index(d)["events"]
        cuts = [e for e in ev if e["kind"] == "cut"]
        self.assertEqual(len(cuts), 1, ev)
        self.assertAlmostEqual(cuts[0]["t"], 1.0, delta=0.04)
        self.assertGreaterEqual(cuts[0]["jump_cut"]["same_colors"], riffsheet_lib.picture.JUMP_SAME_COLORS)
        b = cuts[0]["box"]  # the box holds both places of the pattern (to the grid cell), not the block
        self.assertTrue(190 / H <= b[1] <= 300 / H and b[0] <= 120 / W and b[2] >= 270 / W and b[3] >= 490 / H, b)
        pop = [e for e in ev if e["kind"] != "cut"]
        self.assertEqual([(e["kind"], e["t"], e.get("possible_jump_cut")) for e in pop], [("local", 2.0, True)])
        self.assertGreaterEqual(pop[0]["changed_fraction"], riffsheet_lib.picture.JUMP_MIN_FRAC)  # large enough ...
        self.assertNotIn("jump_cut", pop[0])  # ... but its colors are new
        self.assertEqual(len(index(d)["shots"]), 2)
        self.assertIn("in by jump cut (only box", read(os.path.join(d, "summary.txt")))


def boxes(spec):
    """drawbox filters for (x, y, w, h, color) boxes, filled."""
    return ",".join(f"drawbox=x={x}:y={y}:w={w}:h={h}:color={c}:t=fill" for x, y, w, h, c in spec)


# a drawn person on a 260x380 canvas: a sweater, arms down apart from it, a head with hair, eyes and a mouth; and the
# same person with both arms raised and the head turned (shifted 12 px, its eyes and mouth with it)
PERSON = [(50, 140, 160, 230, "0x2E5E8E"), (85, 20, 90, 110, "0xE8B898"), (78, 10, 104, 28, "0x3A2618")]
ARMS_DOWN = [(15, 150, 25, 170, "0xE0B090"), (220, 150, 25, 170, "0xE0B090"), (105, 60, 14, 8, "0x202020"),
             (141, 60, 14, 8, "0x202020"), (115, 102, 30, 8, "0x902020")]  # fmt: skip
ARMS_UP = [(15, 20, 25, 130, "0xE0B090"), (220, 20, 25, 130, "0xE0B090"), (97, 22, 90, 110, "0xE8B898"),
           (90, 12, 104, 28, "0x3A2618"), (125, 62, 14, 8, "0x202020"), (161, 62, 14, 8, "0x202020"),
           (136, 104, 24, 10, "0x902020")]  # fmt: skip


ROOM = [(0, 470, W, 170, "0x6A4A30"), (20, 40, 70, 90, "0x405060"), (300, 60, 40, 300, "0xF0F0E8")]  # a still room


def held(source, frames):
    """A lavfi source's first frame, held for `frames` frames."""
    return f"{source},trim=end_frame=1,loop=loop={frames - 1}:size=1:start=0,setpts=N/{FPS}/TB"


class CutsFoundWhereTheyHappen(unittest.TestCase):
    """A cut is a change from one frame to the next that the motion around it does not make. A jump cut in a locked
    shot is found by the region that changes in that frame alone, while a hand moves fast and a toy steps at half the
    frame rate (the whole picture's change does not stand out then: ee61bc7 found none of the three); a cut hidden
    inside a whip pan's blur is placed at the frame where the picture switches; a hand, a toy stepping at half the
    frame rate, a slow push and a step inside a whip pan's blur are not cuts. The region finds only jump cuts inside
    one framing: a dimmed screen lit up in one frame as a sheet slides away, and a caption block that changes in one
    frame over a picture shaking in the hand, are no cut; a jump cut in a shot held in the hand is found by the whole
    picture's spike, as before."""

    @classmethod
    def setUpClass(cls):
        work = clips.WORK
        canvas = f"color=c=0x00FF00:s=260x380:r={FPS}:d=5"
        # 5 s, a locked shot of a still room: the person sways slowly (4 px) and jumps at frame 30 (1.000 s: +12,+6
        # px), at frame 60 (2.000 s: arms raised, head turned) and at frame 120 (4.000 s: -14,-4 px); a hand (a skin
        # colored block 60x45) swings fast along the bottom all through (up to 28 px a frame); a toy (a test pattern
        # 100x110) steps 12 px every other frame along the top, turning back every 8 steps; a magenta card 110x160
        # pops on at frame 90 (3.000 s)
        x = "50+4*sin(2*PI*t*0.7)+if(gte(t,0.99),12,0)+if(gte(t,3.99),-14,0)"
        y = "150+if(gte(t,0.99),6,0)+if(gte(t,3.99),-4,0)"
        cls.talk = os.path.join(work, "jump cuts in a locked shot.mp4")
        ff(
            "-f", "lavfi", "-i", f"color=c=0xA8AC98:s={W}x{H}:r={FPS}:d=5",
            "-f", "lavfi", "-i", f"{canvas},{boxes(PERSON + ARMS_DOWN)},colorkey=0x00FF00:0.05:0",
            "-f", "lavfi", "-i", f"{canvas},{boxes(PERSON[:1] + ARMS_UP)},colorkey=0x00FF00:0.05:0",
            "-f", "lavfi", "-i", f"color=c=0xE0B090:s=60x45:r={FPS}:d=5",
            "-f", "lavfi", "-i", held(f"testsrc=s=100x110:r={FPS}:d=5", 150),
            "-filter_complex",
            f"[0:v]{boxes(ROOM)}[bg];[bg][1:v]overlay=x='{x}':y='{y}':enable='lt(t,1.99)'[a1];"
            f"[a1][2:v]overlay=x='{x}':y='{y}':enable='gte(t,1.99)'[a];"
            "[a][3:v]overlay=x='30+150*abs(sin(2*PI*t*0.9))':y=545[c];"
            "[c][4:v]overlay=x='10+12*abs(mod(floor(t*15),16)-8)':y=8[d];"
            "[d]drawbox=x=245:y=40:w=110:h=160:color=0xE020E0:t=fill:enable='gte(t,2.99)',format=yuv420p[v]",
            "-map", "[v]", "-frames:v", "150", "-c:v", "libx264", "-crf", "18", cls.talk,
        )  # fmt: skip
        # 3 s, a whip pan: a drawn room held for frames 0-33, then panned right faster and faster (x = 16(n-34)^2 px)
        # to frame 39; a hard switch at frame 40 (1.333 s) to a drawn hall panned slower and slower (the same law
        # backwards) to frame 45, then held. Each part is blurred by averaging 3 frames (the hall from before the
        # switch, so its first frames are blurred too)
        room = boxes([(0, 470, 1300, 170, "0x6A4A30"), (100, 60, 200, 300, "0x405060"), (500, 100, 80, 360, "0xF0F0E8"),
                      (800, 200, 260, 200, "0x803020"), (1150, 50, 60, 400, "0x304030")])  # fmt: skip
        hall = boxes([(0, 0, 1300, 120, "0xE8E4D8"), (0, 520, 1300, 120, "0x404850"), (150, 150, 120, 330, "0xC09060"),
                      (420, 180, 60, 300, "0x203040"), (700, 140, 300, 60, "0xA0C0E0"),
                      (1050, 220, 160, 260, "0x60A060")])  # fmt: skip
        cls.whip = os.path.join(work, "whip pan.mp4")
        ff(
            "-f", "lavfi", "-i", held(f"color=c=0xA8AC98:s=1300x{H}:r={FPS}:d=4,{room}", 120),
            "-f", "lavfi", "-i", held(f"color=c=0x8890A0:s=1300x{H}:r={FPS}:d=4,{hall}", 120),
            "-filter_complex",
            f"[0:v]crop={W}:{H}:'if(lt(n,34),0,16*(n-34)*(n-34))':0,trim=end_frame=40,tmix=frames=3,"
            "setpts=PTS-STARTPTS[a];"
            f"[1:v]crop={W}:{H}:'if(lt(n,6),800-16*(6-n)*(6-n),800)':0,trim=end_frame=53,tmix=frames=3,"
            "trim=start_frame=3,setpts=PTS-STARTPTS[b];[a][b]concat=n=2:v=1:a=0,format=yuv420p[v]",
            "-map", "[v]", "-c:v", "libx264", "-crf", "18", cls.whip,
        )  # fmt: skip
        # 4 s on a still background: a test pattern 150x200 that steps 12 px every other frame (an animation at half
        # the frame rate: each frame after a step shows it again), turning back every 8 steps
        cls.toy = os.path.join(work, "toy at half the frame rate.mp4")
        ff(
            "-f", "lavfi", "-i", f"color=c=0xA8AC98:s={W}x{H}:r={FPS}:d=4",
            "-f", "lavfi", "-i", held(f"testsrc=s=150x200:r={FPS}:d=4", 120),
            "-filter_complex", "[0:v][1:v]overlay=x='30+12*abs(mod(floor(t*15),16)-8)':y=200,format=yuv420p[v]",
            "-map", "[v]", "-frames:v", "120", "-c:v", "libx264", "-crf", "18", cls.toy,
        )  # fmt: skip
        # 3 s of a soft texture shaking as a camera held in the hand does (up to 9 px a frame), with the drawn person
        # laid over it; at frame 30 (+12,+6 px) and frame 60 (-14,-4 px) the person jumps and the picture behind with
        # it (+20,-12 px, then -36,+18 px): two jump cuts in a shot held in the hand
        cls.shaky = os.path.join(work, "jump cuts held in the hand.mp4")
        tex = "life=s=500x800:r=30:ratio=0.3:life_color=#C8CCD0:death_color=#A8ACB4:mold=0:seed=4,gblur=sigma=4"
        ff(
            "-f", "lavfi", "-i", held(tex, 90),
            "-f", "lavfi", "-i", f"color=c=0x00FF00:s=260x380:r={FPS}:d=3,{boxes(PERSON + ARMS_DOWN)},"
            "colorkey=0x00FF00:0.05:0",
            "-filter_complex",
            f"[0:v]crop={W}:{H}:'60+5*sin(n*1.7)+4*sin(n*2.9)+if(gte(n,30),20,0)+if(gte(n,60),-36,0)':"
            "'60+5*sin(n*1.3)+4*sin(n*3.1)+if(gte(n,30),-12,0)+if(gte(n,60),18,0)'[b];"
            "[b][1:v]overlay=x='50+if(gte(t,0.99),12,0)+if(gte(t,1.99),-14,0)':"
            "y='150+if(gte(t,0.99),6,0)+if(gte(t,1.99),-4,0)',format=yuv420p[v]",
            "-map", "[v]", "-frames:v", "90", "-c:v", "libx264", "-crf", "18", cls.shaky,
        )  # fmt: skip
        # 3 s of a sharp texture shaking the same way, under a caption block of five white lines (a word or two each)
        # that changes to five others at frame 45 (1.500 s)
        cls.caption = os.path.join(work, "caption block over a shaking picture.mp4")
        font = riffsheet_lib.sheets.font_path()
        fo = f"fontfile={riffsheet_lib.media.fq(font)}:" if font else ""
        cap = ",".join(
            f"drawtext={fo}text={w}:fontsize=40:fontcolor=white:borderw=3:bordercolor=black:x=(w-tw)/2:"
            f"y={170 + 50 * k}:enable='{when}'"
            for words, when in ((("SO", "WAIT FOR", "IT", "RIGHT", "HERE"), "lt(n,45)"),
                                (("THEN", "SHE", "TURNED", "AND", "LEFT US"), "gte(n,45)"))
            for k, w in enumerate(words)
        )  # fmt: skip
        sharp = "life=s=500x800:r=30:ratio=0.3:life_color=#D8DCE0:death_color=#404850:mold=0:seed=4,gblur=sigma=1.5"
        ff(
            "-f", "lavfi", "-i", held(sharp, 90),
            "-filter_complex",
            f"[0:v]crop={W}:{H}:'60+5*sin(n*1.7)+4*sin(n*2.9)':'60+5*sin(n*1.3)+4*sin(n*3.1)',{cap},format=yuv420p[v]",
            "-map", "[v]", "-frames:v", "90", "-c:v", "libx264", "-crf", "18", cls.caption,
        )  # fmt: skip
        # 4 s of a screen recording: a list under a 55% black scrim with a bottom sheet over it (320 px); at frame 45
        # (1.500 s) the scrim goes in one frame and the sheet slides down out of the picture, 80 px a frame
        ui = boxes([(0, 0, W, 50, "0x1A3020"), (20, 70, 200, 24, "0xE0E0E0"), (20, 110, 320, 30, "0x305040"),
                    (20, 160, 150, 16, "0x40C080"), (200, 160, 140, 16, "0x40C080")]
                   + [(20, 200 + 36 * k, 320 - 40 * (k % 3), 18, "0x8AA090") for k in range(10)])  # fmt: skip
        sheet = boxes([(0, 0, W, 300, "0x202224"), (20, 20, 200, 20, "0xF0F0F0"), (20, 260, 320, 30, "0x30C0A0")]
                      + [(20, 60 + 40 * k, 320, 24, "0x404448") for k in range(5)])  # fmt: skip
        cls.dismiss = os.path.join(work, "sheet dismissed.mp4")
        ff(
            "-f", "lavfi", "-i", f"color=c=0x0E1A12:s={W}x{H}:r={FPS}:d=4,{ui}",
            "-f", "lavfi", "-i", f"color=c=0x202224:s={W}x320:r={FPS}:d=4,{sheet}",
            "-filter_complex",
            f"[0:v]drawbox=x=0:y=0:w={W}:h={H}:color=black@0.55:t=fill:enable='lt(n,45)'[a];"
            f"[a][1:v]overlay=x=0:y='if(lt(n,45),{H - 320},{H - 320}+80*(n-44))',format=yuv420p[v]",
            "-map", "[v]", "-frames:v", "120", "-c:v", "libx264", "-crf", "18", cls.dismiss,
        )  # fmt: skip
        # the whip pan of above at 60 frames a second: the room panned faster and faster from frame 68, a hard switch
        # at frame 80 (1.333 s) to the hall
        cls.whip60 = os.path.join(work, "whip pan at 60.mp4")
        ff(
            "-f", "lavfi", "-i", held(f"color=c=0xA8AC98:s=1300x{H}:r=60:d=4,{room}", 240).replace(f"/{FPS}/", "/60/"),
            "-f", "lavfi", "-i", held(f"color=c=0x8890A0:s=1300x{H}:r=60:d=4,{hall}", 240).replace(f"/{FPS}/", "/60/"),
            "-filter_complex",
            f"[0:v]crop={W}:{H}:'if(lt(n,68),0,4*(n-68)*(n-68))':0,trim=end_frame=80,tmix=frames=3,"
            "setpts=PTS-STARTPTS[a];"
            f"[1:v]crop={W}:{H}:'if(lt(n,12),800-4*(12-n)*(12-n),800)':0,trim=end_frame=103,tmix=frames=3,"
            "trim=start_frame=3,setpts=PTS-STARTPTS[b];[a][b]concat=n=2:v=1:a=0,format=yuv420p[v]",
            "-map", "[v]", "-c:v", "libx264", "-crf", "18", cls.whip60,
        )  # fmt: skip
        # 3 s of a still test pattern pushed in slowly (the zoom grows 0.004 a frame)
        cls.push = os.path.join(work, "slow push.mp4")
        ff(
            "-f", "lavfi", "-i", held(f"testsrc2=s=720x1280:r={FPS}:d=3", 90),
            "-vf", f"zoompan=z='1+0.004*on':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={FPS},"
            "format=yuv420p",
            "-frames:v", "90", "-c:v", "libx264", "-crf", "18", cls.push,
        )  # fmt: skip

    def scan_of(self, clip):
        d = os.path.join(clips.WORK, "scan " + os.path.basename(clip)[:-4])
        if not os.path.exists(os.path.join(d, "index.json")):
            ok(self, cs("scan", clip, "--out", d))
        return d

    def steps(self, clip, **patch):
        """picture.step_events on the clip as scan measures it, with module constants patched."""
        info = riffsheet_lib.media.probe(clip)
        tmp = os.path.join(clips.WORK, "grid " + os.path.basename(clip)[:-4])
        M = riffsheet_lib.picture.measure_picture(clip, info, tmp)
        base = riffsheet_lib.picture.Baseline(M["pts"], M["grid"], M["cols"] * M["rows"])
        with mock.patch.multiple(riffsheet_lib.picture, **patch) if patch else contextlib.nullcontext():
            return [(e["frame"], e["kind"]) for e in riffsheet_lib.picture.step_events(M, info, base, set())]

    def test_jump_cuts_in_a_locked_shot_while_a_hand_moves(self):
        d = self.scan_of(self.talk)
        ix = index(d)
        # the three jumps and the card, at their own frames; the hand and the toy give no event
        self.assertEqual(
            [(e["frame"], e["kind"], e["found_by"]) for e in ix["events"]],
            [(30, "cut", ["step"]), (60, "cut", ["step"]), (90, "local", ["step"]), (120, "cut", ["step"])],
        )
        self.assertEqual([sh["start"] for sh in ix["shots"]], [0.0, 1.0, 2.0, 4.0])
        for e in ix["events"]:
            self.assertEqual(e["onset"], "abrupt")
            self.assertGreaterEqual(e["changed_fraction"], riffsheet_lib.picture.JUMP_MIN_FRAC)
            self.assertGreaterEqual(e["rest_still"], riffsheet_lib.constants.STILL_LOCKED)
            # most of what changed changed in that frame alone, 4x or more its change in the frames either side
            self.assertGreaterEqual(e["one_frame"]["share"], riffsheet_lib.picture.STEP_MOST * e["changed_fraction"])
            self.assertGreaterEqual(e["one_frame"]["x"], riffsheet_lib.constants.SPIKE_NEIGHBOR_X)
        jumps = [e for e in ix["events"] if e["kind"] == "cut"]
        self.assertTrue(all(e["jump_cut"]["same_colors"] >= riffsheet_lib.picture.JUMP_SAME_COLORS for e in jumps))
        # each box holds the person (x 65-305, y 160-540 at most), not the hand, the toy or the card
        for e in jumps:
            b = e["box"]
            self.assertTrue(b[0] >= 30 / W and b[1] >= 120 / H and b[2] <= 1.0 and b[3] <= 560 / H, (e["frame"], b))
        card = ix["events"][2]  # new colors: a possible jump cut for the agent, not a cut
        self.assertEqual((card.get("possible_jump_cut"), card.get("jump_cut")), (True, None))
        summary = read(os.path.join(d, "summary.txt"))
        self.assertIn("in by jump cut (only box", summary)
        self.assertIn("in that frame alone", summary)
        self.assertIn("[step]", summary)

    def test_two_frames_either_side(self):
        """Measured against one frame either side, the toy stepping at half the frame rate would change in one frame
        alone at every step (the frame after a step shows it again); against two, it never does."""
        self.assertEqual(self.steps(self.toy), [])
        one = self.steps(self.toy, STEP_SIDE=1)
        self.assertGreaterEqual(len(one), 5, one)
        self.assertEqual({k for _, k in one}, {"local"})
        self.assertEqual(self.steps(self.talk), [(30, "local"), (60, "local"), (90, "local"), (120, "local")])

    def test_the_switch_inside_a_whip_pan(self):
        d = self.scan_of(self.whip)
        ix = index(d)
        (e,) = ix["events"]
        self.assertEqual((e["kind"], e["onset"], e["transition"]), ("cut", "gradual", "cut"))
        s, t = e["span_frames"]
        self.assertTrue(s < 40 <= t, e["span_frames"])  # the blur on both sides of the switch
        self.assertEqual((e["frame"], e["t"], e["switch"]["frame"]), (40, 1.333, 40))
        self.assertGreaterEqual(e["switch"]["x"], riffsheet_lib.constants.STEP_X)
        self.assertEqual([(sh["start"], sh["end"]) for sh in ix["shots"]], [(0.0, 1.333), (1.333, 3.0)])
        summary = read(os.path.join(d, "summary.txt"))
        a, b = e["span"]
        self.assertIn(f"in by cut at 1.333 s #40 inside a gradual change {a:.3f}–{b:.3f} s", summary)
        # its ledger item names the switch; its time stays the change's, which a segment boundary at either end meets
        with open(os.path.join(d, "ledger.json"), encoding="utf-8") as f:
            (item,) = [it for it in json.load(f) if it["id"] == "cut:1"]
        self.assertEqual(item["time"], [a, b])
        self.assertIn("cut into S2 at 1.333 s #40, inside a gradual change", item["summary"])
        # the change's own frames before the switch are measured by neither shot's camera
        spans, _ = riffsheet_lib.camera.shot_spans(ix["events"], ix["shots"])
        self.assertEqual(spans, [(0, s - 1), (t + 1, ix["shots"][1]["frames"][1])])

    def test_motion_is_not_a_cut(self):
        self.assertEqual(index(self.scan_of(self.push))["events"], [])
        toy = index(self.scan_of(self.toy))
        self.assertEqual([e for e in toy["events"] if e["kind"] == "cut"], [])
        self.assertEqual(len(toy["shots"]), 1)
        # inside the whip pan's blur at 60 frames a second a part of the picture steps in one frame where an edge
        # crosses it, but most of what changes in that frame is the pan: no step counts, and the switch is the one cut
        whip = index(self.scan_of(self.whip60))
        self.assertEqual([(e["frame"], e["kind"]) for e in whip["events"]], [(80, "cut")])
        self.assertEqual(self.steps(self.whip60), [])
        self.assertTrue(all(68 <= f < 80 for f, _ in self.steps(self.whip60, STEP_MOST=0.1)))
        self.assertNotEqual(self.steps(self.whip60, STEP_MOST=0.1), [])

    def test_jump_cuts_held_in_the_hand_are_found_as_before(self):
        """The rest of the picture holding is the region finder's own rule: in a shot held in the hand the whole
        picture's spike finds the two jump cuts, as at ee61bc7, and the region finder adds nothing there."""
        ix = index(self.scan_of(self.shaky))
        cuts = [(e["frame"], e["found_by"], "rest_still" in e) for e in ix["events"] if e.get("jump_cut")]
        self.assertEqual(cuts, [(30, ["spike"], False), (60, ["spike"], False)])
        self.assertEqual([sh["start"] for sh in ix["shots"]], [0.0, 1.0, 2.0])
        self.assertEqual(self.steps(self.shaky), [])
        self.assertEqual(self.steps(self.shaky, STILL_LOCKED=0.0), [(30, "local"), (60, "local")])

    def test_a_caption_block_over_a_shaking_picture_is_no_cut(self):
        """The caption block changes in one frame alone, all of it, as a person who jumps does, and its colors stay
        alike; only the rest of the picture, which does not hold, keeps it from being taken for a jump cut."""
        ix = index(self.scan_of(self.caption))
        self.assertEqual([e for e in ix["events"] if e["kind"] == "cut"], [])
        self.assertEqual(len(ix["shots"]), 1)
        self.assertEqual(self.steps(self.caption), [])
        info = riffsheet_lib.media.probe(self.caption)
        M = riffsheet_lib.picture.measure_picture(self.caption, info, os.path.join(clips.WORK, "grid caption"))
        base = riffsheet_lib.picture.Baseline(M["pts"], M["grid"], M["cols"] * M["rows"])
        with mock.patch.object(riffsheet_lib.picture, "STILL_LOCKED", 0.0):
            (e,) = riffsheet_lib.picture.step_events(M, info, base, set())
        self.assertEqual((e["frame"], e["kind"]), (45, "local"))
        self.assertLess(e["rest_still"], riffsheet_lib.constants.STILL_LOCKED)
        riffsheet_lib.picture.jump_cuts(self.caption, info, [e], os.path.join(clips.WORK, "grid caption"))
        self.assertEqual(e["kind"], "cut")  # its colors alone would make it one

    def test_a_screen_lit_up_as_a_sheet_slides_away_is_no_cut(self):
        """In the frame the scrim goes, most of the picture changes in that frame alone while the sheet starts to slide
        away; the region finder reads only a local change, a jump cut's, and leaves a change of most of the picture to
        the whole picture's finders, which find nothing here (as at ee61bc7)."""
        self.assertEqual(index(self.scan_of(self.dismiss))["events"], [])
        info = riffsheet_lib.media.probe(self.dismiss)
        M = riffsheet_lib.picture.measure_picture(self.dismiss, info, os.path.join(clips.WORK, "grid dismiss"))
        n = M["cols"] * M["rows"]
        base = riffsheet_lib.picture.Baseline(M["pts"], M["grid"], n)
        _, cells, region = riffsheet_lib.picture.step_region(M, base, 45)
        kind, frac, _ = riffsheet_lib.picture.classify(
            [k in region for k in range(n)], M["cols"], M["rows"], info["width"], info["height"]
        )
        self.assertEqual(kind, "cut")
        self.assertGreaterEqual(len(cells & region), riffsheet_lib.picture.STEP_MOST * len(region))
        self.assertEqual(self.steps(self.dismiss), [])
        self.assertEqual(self.steps(self.dismiss, STILL_LOCKED=0.0), [])

    def test_one_size_test_for_both_finders(self):
        """A jump cut's candidate is a local change in one frame of a tenth of the frame or more, as its share is
        written (jump_sized): the spike rule's and the region's alike."""
        ev = {"kind": "local", "onset": "abrupt", "box": [0.2, 0.2, 0.6, 0.6], "changed_fraction": round(25 / 252, 2)}
        self.assertTrue(riffsheet_lib.picture.jump_sized(ev))
        for k, v in (("changed_fraction", 0.09), ("kind", "band"), ("onset", "gradual"), ("box", None)):
            self.assertFalse(riffsheet_lib.picture.jump_sized({**ev, k: v}), k)
        with mock.patch.object(riffsheet_lib.picture, "jump_sized", lambda ev: False):
            self.assertEqual(self.steps(self.talk), [])


class ColorAndFrames(unittest.TestCase):
    def test_color_ref_corrects_for_the_light(self):
        clip = os.path.join(clips.WORK, "warm paper.mp4")
        # warm paper (#F0D0A0) with a cool gray square: under the paper as neutral, the square reads blue
        ff(
            "-f", "lavfi", "-i", f"color=c=0xF0D0A0:s={W}x{H}:r={FPS}:d=2",
            "-vf", "drawbox=x=100:y=200:w=160:h=160:color=0x9090A0:t=fill,format=yuv420p",
            "-c:v", "libx264", "-crf", "18", clip,
        )  # fmt: skip
        d = os.path.join(clips.WORK, "scan warm paper")
        ok(self, cs("scan", clip, "--out", d))
        r = cs("color", d, "--at", "1.0", "--box", "0.3,0.33,0.7,0.53", "--ref", "0.05,0.05,0.25,0.2")
        ok(self, r)
        self.assertIn("(light corrected with --ref)", r.stdout)
        self.assertIn("with --ref as neutral", r.stdout)
        rec = index(d)["followups"][-1]
        self.assertEqual(rec["ref"], "0.05,0.05,0.25,0.2")
        self.assertEqual([c.get("name_ref") for c in rec["colors"]], ["blue"])

    def test_frames_every_keeps_every_kth_frame(self):
        d = scan("main", "--transcript", CLIPS["main_transcript"])
        r = cs("frames", d, "--from", "2.3", "--to", "3.6", "--every", "2", "--name", "every2")
        ok(self, r)
        self.assertIn("20 real frames 2.300–3.567 (every 2)", r.stdout)
        fu = index(d)["followups"][-1]
        self.assertEqual(sum(im["cells"] for im in fu["images"]), 20)


if __name__ == "__main__":
    unittest.main()
