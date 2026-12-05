"""Unit tests for what `build` checks of the readings and how riffsheet.md says it, one part at a time, on hand-made
scan records. No video and no ffmpeg: each test writes the few records the part reads."""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "riffsheet", "scripts")
)
from riffsheet_lib import build, report  # noqa: E402

FPS = 30


def scan_dir(records=None):
    """A scan folder holding only look/NAME.json for each record."""
    d = tempfile.mkdtemp(prefix="riffsheet-unit-")
    os.makedirs(os.path.join(d, "look"))
    for name, rec in (records or {}).items():
        with open(os.path.join(d, "look", name + ".json"), "w", encoding="utf-8") as f:
            json.dump(rec, f)
    return d


def state(R=None, cuts=(3.0,), dur=6.0, events=(), panes=None, words=(), records=None, idx_extra=None):
    """A Build for a clip of `dur` seconds at 30 fps with cuts at `cuts`, the readings R and the records given."""
    starts = [0.0] + list(cuts)
    ends = list(cuts) + [dur]
    pts = [round(k / FPS, 6) for k in range(int(dur * FPS))]
    idx = {
        "video": "/videos/clip.mp4",
        "facts": {"duration_video_s": dur, "has_audio": True},
        "shots": [
            {"id": f"S{k + 1}", "start": a, "end": b, "frames": [round(a * FPS), round(b * FPS) - 1]}
            for k, (a, b) in enumerate(zip(starts, ends))
        ],
        "events": list(events)
        or [
            {"id": f"E{k + 1}", "kind": "cut", "t": c, "frame": round(c * FPS), "onset": "abrupt"}
            for k, c in enumerate(cuts)
        ],
        "followups": [],
        **(idx_extra or {}),
    }
    if panes is not None:
        idx["panes"] = panes
    d = scan_dir(records)
    b = build.Build(d, idx, pts, list(words), R or {})
    b._cleanup = d
    return b


def word(w, start, end, seg=0, by=("sound", "sound")):
    return {"word": w, "start": start, "end": end, "seg": seg, "by": list(by)}


def text_record(*states):
    """A `text` record: states (id, on, off, extra)."""
    return {
        "cmd": "text",
        "states": [{"id": i, "on": a, "off": b, "frames": round((b - a) * FPS), **x} for i, a, b, x in states],
    }


class Case(unittest.TestCase):
    def tearDown(self):
        for b in getattr(self, "made", []):
            shutil.rmtree(b._cleanup, ignore_errors=True)

    def make(self, *a, **k):
        b = state(*a, **k)
        self.made = getattr(self, "made", []) + [b]
        return b


class Lines(Case):
    def test_speaking_mode(self):
        def v(mode):
            return {"mode": mode}

        self.assertEqual(build.speaking_mode([]), "none")
        self.assertEqual(build.speaking_mode([v("no_dialogue")]), "none")
        self.assertEqual(build.speaking_mode([v("on_camera_dialogue")]), "on_camera")
        self.assertEqual(build.speaking_mode([v("voiceover")]), "voiceover")
        self.assertEqual(build.speaking_mode([v("on_camera_dialogue"), v("voiceover")]), "mixed")
        self.assertEqual(build.speaking_mode([v("voiceover"), v(None)]), "not given")

    def test_sentence_end_or_comma_before_a_pause_is_listed(self):
        ws = [word(" One.", 0.0, 0.3), word(" Two,", 0.6, 0.9), word(" three", 1.2, 1.5), word(" four", 1.55, 1.8)]
        out = build.sentence_pause_warnings(1, 10, ws)
        self.assertEqual(len(out), 2)
        self.assertIn("'One.' (word 10) ends a sentence", out[0])
        self.assertIn("'Two,' (word 11) is followed by a 0.30 s pause", out[1])

    def test_a_word_belongs_to_one_line_and_is_not_music(self):
        ws = [word(f" w{i}", i * 0.3, i * 0.3 + 0.2) for i in range(6)]
        b = self.make({"lines": [{"words": "0-2"}, {"words": "2-3"}], "music_words": [{"words": "3-5"}]}, words=ws)
        build.build_lines(b)
        self.assertEqual(b.errors, ["word 2 is in both vs1 and vs2", "word 3 is both a spoken line (vs2) and music"])

    def test_problems_with_a_line(self):
        ws = [word("hello", 1.0, 1.3), word("world", 1.4, 1.8)]
        R = {"lines": [{"words": "0-9"}, {"words": "0-1", "mode": "shouted", "fix": {"wurld": "world"}, "who": 1}]}
        b = self.make(R, words=ws)
        build.build_lines(b)
        self.assertEqual(
            b.errors,
            [
                "lines[0].words: '0-9' lies outside the words 0..1",
                "lines[1]: 'who' is not a key of a line (words, speaker, mode, fix, time)",
                "vs2: fix 'wurld' is not in the line's transcript text 'hello world'",
                "vs2: mode 'shouted' is not one of on_camera_dialogue, voiceover, no_dialogue",
            ],
        )
        b = self.make({"lines": [{"words": "0-1", "fix": "word"}]}, words=ws)
        build.build_lines(b)  # the form METHOD.md, section 6, gives
        self.assertEqual(
            b.errors, ['lines[0].fix: give {"as the transcript has it": "as the caption writes it, or as you read it"}']
        )

    def test_a_line_time_read_is_set_against_the_voice(self):
        ws = [word("hello", 1.0, 1.3), word("world", 1.4, 1.8, by=("sound", "bed"))]
        R = {"lines": [{"words": "0-1", "speaker": "a man", "mode": "voiceover", "time": [1.1, 1.9]}]}
        b = self.make(R, words=ws)
        build.build_lines(b)
        self.assertEqual(b.errors, [])
        v = b.vsegs[0]
        self.assertEqual((v["time_range"], v["_src"]["time_range"]), ([1.1, 1.9], "seen"))
        start, end = b.checks
        self.assertEqual((start["state"], start["frames"], start["measured"]), ("differs", 3, 1.0))
        self.assertEqual(start["edge"], "voice start of “hello”")
        # the end is the recognizer's (the voice does not stand out of a sound under it there): nothing measured to set
        # it against
        self.assertEqual((end["state"], end["why"]), ("not measured", "no measured edge of this item"))
        self.assertIn("3 frames earlier: look again on frames; keep yours if they show it", build.check_line(start))

    def test_an_edge_the_sound_did_not_settle_is_marked(self):
        # two lines split between two words with no quiet between them: the edge there is the recognizer's (`joined`),
        # marked as every edge the sound did not settle is; the line's other edges were measured on the voice
        ws = [word("one", 1.0, 1.3, by=("sound", "joined")), word("two", 1.3, 1.6, by=("joined", "sound")),
              word("three", 2.0, 2.4, by=("bed", "sound"))]  # fmt: skip
        R = {"lines": [{"words": "0-0"}, {"words": "1-2"}]}
        b = self.make(R, words=ws)
        build.build_lines(b)
        rows = [r for r in report.lines_table(b.vsegs) if r.startswith("| vs")]
        self.assertTrue(rows[0].startswith("| vs1 | 00:01.00–~00:01.30 |"), rows[0])
        self.assertTrue(rows[1].startswith("| vs2 | ~00:01.30–00:02.40 |"), rows[1])
        words = [r for r in report.lines_table(b.vsegs) if r.startswith("- vs")]
        self.assertEqual(words, ["- vs1: one 1.00", "- vs2: two ~1.30 · three ~2.00"])
        self.assertEqual(build.word_mark(ws[0], "start") + build.word_mark({"word": "x"}, "end"), "~")  # not measured

    def test_an_edge_on_a_parted_sound_or_kept_for_a_bed_prints_what_the_sound_gives_it(self):
        # milk starts on a knock a quiet of 0.2 s or more parts from its voice (parted: the sound's time, marked, with
        # the word's sounds); blend's end is kept from the recognizer for the sound under the voice (bed_kept: the time
        # the sound gives it); a pause edge that is such an edge is marked too
        ws = [word("banana", 0.17, 0.54), word("milk", 0.71, 1.82, by=("parted", "sound")),
              word("now", 2.30, 2.60), word("blend", 2.70, 3.00, by=("sound", "bed"))]  # fmt: skip
        voice = {
            "state": "measured",
            "parted": [[1, "start", [[0.707, 1.013, "voiced"], [1.215, 1.266, "voiced"], [1.636, 1.816, "voiced"]]]],
            "bed_kept": [[3, "end", 3.104]],
        }
        R = {"lines": [{"words": "0-1"}, {"words": "2-3", "time": [2.3, 3.1]}]}
        b = self.make(R, words=ws, idx_extra={"voice": voice, "_words": ws})
        build.build_lines(b)
        self.assertEqual(b.errors, [])
        words = [r for r in report.lines_table(b.vsegs, b.idx) if r.startswith("- vs")]
        self.assertEqual(words, ["- vs1: banana 0.17 · milk ~0.71 (sounds 0.71–1.01, 1.22–1.27, 1.64–1.82)",
                                 "- vs2: now 2.30 · blend 2.70"])  # fmt: skip
        rows = [r.split(" | ") for r in report.lines_table(b.vsegs, b.idx) if r.startswith("| vs")]
        self.assertEqual((rows[0][1], rows[0][5]), ("00:00.17–00:01.82", "0.54–~0.71"))
        self.assertTrue(b.line_facts[0].startswith("  vs1 0.170–1.820 s "), b.line_facts[0])
        self.assertEqual(b.vsegs[0]["_src"]["time_range"], "measured")  # its first start and last end are the voice's
        self.assertTrue(b.line_facts[1].startswith("  vs2 2.300–3.100 s (read) "), b.line_facts[1])
        # the line's end read on frames is set against no measured edge: blend's end was not settled on the voice
        end = next(c for c in b.checks if c["item"] == "vs2" and c["what"] == "end")
        self.assertEqual((end["state"], end["why"]), ("not measured", "no measured edge of this item"))
        # the same words with milk first in its line: its start prints the sounds in the LINES row, and the line's
        # time is not set against the knock's start
        R = {"lines": [{"words": "0-0"}, {"words": "1-1", "time": [1.6, 1.82]}, {"words": "2-3"}]}
        b = self.make(R, words=ws, idx_extra={"voice": voice, "_words": ws})
        build.build_lines(b)
        self.assertEqual(b.errors, [])
        self.assertTrue(b.line_facts[2].startswith("  vs3 2.300–~3.000 (sound 3.104) s "), b.line_facts[2])
        self.assertEqual(b.vsegs[1]["_src"]["time_range"], "seen")
        start = next(c for c in b.checks if c["item"] == "vs2" and c["what"] == "start")
        self.assertEqual((start["state"], start["why"]), ("not measured", "no measured edge of this item"))
        R = {"lines": [{"words": "0-0"}, {"words": "1-1"}, {"words": "2-3"}]}
        b = self.make(R, words=ws, idx_extra={"voice": voice, "_words": ws})
        build.build_lines(b)
        self.assertTrue(
            b.line_facts[1].startswith("  vs2 ~0.710 (sounds 0.707–1.013, 1.215–1.266, 1.636–1.816)–1.820 s "),
            b.line_facts[1],
        )
        self.assertEqual(b.vsegs[1]["_src"]["time_range"], "recognizer")

    def test_the_time_the_sound_gives_an_edge_names_a_rise_or_band_peak_with_no_word_under_it_that_it_falls_on(self):
        # a voiceover over a bed: "Download" starts after a boom in the pause before it, and the time the sound gives
        # its start kept for the bed (1.496) falls on the boom's rise (from its step, 1.43, to the end of its loudest
        # 10 ms, 1.55-1.56) and on the sub band's peak (its 40 ms window, 1.47-1.51), neither with a word under it;
        # the rise of Download's own voice (under the word), a drop, a loudness peak, a rise that ends before the time
        # and a peak of another band's window are not named. "pitcher."'s end, kept for the bed too, falls on none
        ws = [word("the", 0.20, 0.50), word("pitcher.", 0.50, 1.20, by=("sound", "bed")),
              word("Download", 1.60, 1.80, seg=1, by=("bed", "joined")),
              word("Outlier,", 1.80, 2.30, seg=1, by=("joined", "sound"))]  # fmt: skip
        voice = {"state": "measured", "bed_kept": [[1, "end", 1.25], [2, "start", 1.496]]}

        def rise(t, until, bands, under=False):
            return {"t": t, "type": "cliff_rise", "db": -11.0, "delta_db": 23.0, "during_speech": under,
                    "onset_t": t, "until_t": until, "bands": bands}  # fmt: skip

        audio = {
            "events": [
                rise(1.30, 1.40, {"high": [20.4, -30.0]}),
                rise(1.43, 1.55, {"low": [23.1, -13.8]}),
                rise(1.49, 1.49, {"mid": [24.4, -11.4]}, under=True),
                {
                    "t": 1.49,
                    "type": "cliff_drop",
                    "db": -30.0,
                    "delta_db": -20.0,
                    "during_speech": False,
                    "onset_t": 1.49,
                    "until_t": 1.52,
                    "bands": {"high": [-20.0, -50.0]},
                },
                {"t": 1.5, "type": "peak", "db": -9.3, "delta_db": 15.7, "during_speech": False, "onset_t": 1.48},
            ],
            "band_peaks": {
                "sub": [[0.30, -20.4, True], [1.50, -24.6, False]],
                "low": [[1.50, -8.1, True]],
                "mid": [[1.53, -9.0, False]],
            },
        }
        R = {"lines": [{"words": "0-1"}, {"words": "2-3"}]}
        b = self.make(R, words=ws, idx_extra={"voice": voice, "_words": ws, "audio": audio})
        build.build_lines(b)
        self.assertEqual(b.errors, [])
        on = "on the rise 1.43–1.56 s (low +23) and the sub band's peak at 1.50 s, with no word under them"
        self.assertTrue(b.line_facts[0].startswith("  vs1 0.200–~1.200 (sound 1.250) s "), b.line_facts[0])
        self.assertTrue(b.line_facts[1].startswith(f"  vs2 ~1.600 (sound 1.496: {on})–2.300 s "), b.line_facts[1])
        self.assertIn(
            f"vs2: its start ~1.600 s is the recognizer's (sound 1.496 s: {on}; a sound stays up under the voice "
            "there, so the voice can lie further in): settle",
            "\n".join(b.todo),
        )
        self.assertIn(
            "vs1: its end ~1.200 s is the recognizer's (sound 1.250 s; a sound stays up under the voice there",
            "\n".join(b.todo),
        )
        table = report.lines_table(b.vsegs, b.idx)
        words = [r for r in table if r.startswith("- vs")]
        self.assertEqual(words[1], f"- vs2: Download ~1.60 (sound 1.50: {on}) · Outlier, ~1.80")
        self.assertIn(
            "where that time falls on a rise or band peak the scan lists with no word under it, what it falls on "
            "follows (the voice's own start or another sound)",
            "\n".join(table),
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            build.build_sheet(b._cleanup, {**b.idx, "transcript_meta": {"lines": [{"i": 0}, {"i": 1}]}}, ws, [])
        self.assertIn(f" L1 ~1.600 (sound 1.496: {on})–2.300 s  2:Download@~1.60 (sound 1.50: {on}) 3:", out.getvalue())
        self.assertIn(
            "where T falls on a rise or band peak the scan lists with no word under it, what it falls on follows (the "
            "voice or another sound: set their bands against the line's words windows in SOUND WINDOWS)",
            out.getvalue(),
        )
        # where whether a sound stays up is unsettled, the same; a rise is taken from half a 10 ms window before its
        # step (an edge's time is its window's middle) to the end of its loudest 10 ms, a band's peak over the window
        # its level is taken on
        voice = {"state": "measured", "bed_unsettled": {"edges": [[2, "start", 1.496]]}}
        audio = {"events": [rise(1.43, 1.55, {"low": [23.1, -13.8]})]}
        b = self.make(R, words=ws, idx_extra={"voice": voice, "_words": ws, "audio": audio})
        build.build_lines(b)
        self.assertIn(
            "vs2: its start ~1.600 s is the recognizer's (sound 1.496 s: on the rise 1.43–1.56 s (low +23), with no "
            "word under it; that time holds if nothing lies under the voice there; whether a sound stays up under "
            "the voice is unsettled",
            "\n".join(b.todo),
        )
        sounds_at = build.sounds_at
        audio["band_peaks"] = {"sub": [[1.50, -24.6, False]]}
        self.assertEqual([bool(sounds_at(audio, t)) for t in (1.424, 1.426, 1.56, 1.561)], [False, True, True, False])
        # a rise whose loudest 10 ms is the step's own, and two rises and a peak named together
        lone = rise(1.49, 1.49, {"mid": [24.4, -11.4]})
        self.assertEqual(
            sounds_at({"events": [lone]}, 1.496), "on the rise 1.49–1.50 s (mid +24), with no word under it"
        )
        self.assertEqual(
            sounds_at({"events": audio["events"] + [lone], "band_peaks": audio["band_peaks"]}, 1.496),
            "on the rise 1.43–1.56 s (low +23), the rise 1.49–1.50 s (mid +24) and the sub band's peak at 1.50 s, "
            "with no word under them",
        )
        audio["events"] = []
        self.assertEqual(
            [sounds_at(audio, t) for t in (1.469, 1.47, 1.51, 1.511)],
            ["", "on the sub band's peak at 1.50 s, with no word under it", "on the sub band's peak at 1.50 s, with "
             "no word under it", ""],
        )  # fmt: skip

    def test_a_pause_on_an_edge_not_settled_on_the_voice_is_marked_in_lines_md_and_build_sheet(self):
        # b starts on a knock a quiet parts from its voice (parted) and c's end is kept for a sound under the voice
        # (bed): the pauses they bound are timed by those edges, so the LINES row, the Pauses column and the build
        # sheet mark them; riffsheet.json's _pace, and the TO DO line on a pause after a sentence, keep their numbers
        ws = [word("a", 0.2, 0.5), word("b", 1.0, 1.3, by=("parted", "sound")),
              word("c", 1.4, 1.6, by=("sound", "bed")), word("d", 2.2, 2.5)]  # fmt: skip
        b = self.make({"lines": [{"words": "0-3"}]}, words=ws)
        build.build_lines(b)
        self.assertEqual(b.errors, [])
        self.assertEqual(b.vsegs[0]["_pace"]["pauses_over_0_4s"], [[0.5, 0.5], [1.6, 0.6]])
        self.assertIn(", pauses [[0.5, ~0.5], [~1.6, ~0.6]]  |", b.line_facts[0])
        rows = [r.split(" | ") for r in report.lines_table(b.vsegs) if r.startswith("| vs")]
        self.assertEqual(rows[0][5], "0.50–~1.00, ~1.60–2.20")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            build.build_sheet(b._cleanup, {**b.idx, "transcript_meta": {"lines": [{"i": 0}]}}, ws, [])
        self.assertIn(" 0:a@0.20 |~0.50| 1:b@~1.00 2:c@1.40 |~0.60| 3:d@2.20\n", out.getvalue())
        # with every edge settled on the voice, nothing is marked: as before
        ws = [word("a", 0.2, 0.5), word("b", 1.0, 1.3)]
        b = self.make({"lines": [{"words": "0-1"}]}, words=ws)
        build.build_lines(b)
        self.assertIn(", pauses [[0.5, 0.5]]  |", b.line_facts[0])

    def test_where_a_lines_times_and_words_came_from(self):
        # a line's times are `measured` only when its first word's start and its last word's end were both measured on
        # the voice (edges inside it do not count); `recognizer` when either keeps the recognizer's time, or the voice
        # was not measured at all: the same edges riffsheet.md marks '~'. Its words are the agent's (`seen`) once it
        # fixes their spelling, from a caption or its own reading alike.
        ws = [word("one", 1.0, 1.3, by=("sound", "joined")), word("two", 1.3, 1.7, by=("joined", "sound")),
              word("three", 2.0, 2.3, by=("sound", "bed")), word("four", 2.6, 2.9, by=("runs_on", "sound")),
              {"word": "five", "start": 3.2, "end": 3.5, "seg": 0}]  # fmt: skip
        R = {"lines": [{"words": "0-1"}, {"words": "2-2", "fix": {"three": "tree"}},
                       {"words": "3-3"}, {"words": "4-4"}]}  # fmt: skip
        b = self.make(R, words=ws)
        build.build_lines(b)
        self.assertEqual(b.errors, [])
        self.assertEqual(
            [(v["_src"]["time_range"], v["_src"]["text"], v["text"]) for v in b.vsegs],
            [("measured", "measured", "one two"), ("recognizer", "seen", "tree"),
             ("recognizer", "measured", "four"), ("recognizer", "measured", "five")],
        )  # fmt: skip
        self.assertEqual(b.vsegs[1]["_notes"], ["transcript 'three' -> 'tree' (the agent's fix)"])
        rows = [r.split(" | ")[1] for r in report.lines_table(b.vsegs) if r.startswith("| vs")]
        self.assertEqual(rows, ["00:01.00–00:01.70", "00:02.00–~00:02.30", "~00:02.60–00:02.90", "~00:03.20–~00:03.50"])

    def test_what_a_line_lacks_is_left_to_do(self):
        ws = [word("a", 0.0, 0.2), word("b", 0.3, 0.5), word("c", 0.6, 0.8)]
        b = self.make({"lines": [{"words": "0-0", "mode": "voiceover"}, {"words": "1-1", "speaker": "her"}]}, words=ws)
        build.build_lines(b)
        self.assertEqual(b.errors, [])
        self.assertIn("vs1: no speaker", b.todo)
        self.assertIn("vs2: no mode", b.todo)
        self.assertIn(
            "words in no line and not set aside as music: 2 (give each to a line, or to music_words with why)", b.todo
        )

    def test_without_lines_the_transcribers_lines(self):
        ws = [word("a", 0.0, 0.2), word("b", 0.3, 0.5, seg=1)]
        b = self.make({}, words=ws, idx_extra={"transcript_meta": {"lines": [{"i": 0}, {"i": 1}]}})
        build.build_lines(b)
        self.assertEqual([(v["id"], v["text"], v["speaker"], v["mode"]) for v in b.vsegs],
                         [("vs1", "a", None, None), ("vs2", "b", None, None)])  # fmt: skip
        self.assertEqual(len(b.todo), 1)


class Captions(Case):
    REG = text_record(
        ("T1", 1.0, 2.0, {"layer": {"measured": False, "why": "x"}}),
        ("T2", 2.0, 2.5, {"empty": {"strokes_left": 1}}),
        ("T3", 2.5, 3.0, {"appearing_from": 2.4}),
        ("T4", 3.0, 5.0, {"off_clipped": True}),
    )

    def caption(self, read, **extra):
        b = self.make({"captions": [{"id": "c1", "region": "cap", "read": read, **extra}]}, records={"cap": self.REG})
        build.build_captions(b)
        return b

    def test_states_give_the_times(self):
        b = self.caption([["T1", "one"], ["T3", "two"]])
        self.assertEqual(b.errors, [])
        (e,) = b.ents
        self.assertEqual(e["_cues"], [{"text": "one", "time_range": [1.0, 2.0], "from": "T1"},
                                      {"text": "two", "time_range": [2.4, 3.0], "from": "T3"}])  # fmt: skip
        self.assertEqual((e["time_range"], e["_src"]["time_range"]), ([1.0, 3.0], "measured"))
        self.assertEqual(b.checks, [])

    def test_a_state_with_no_layer_inside_a_chunk_is_a_problem_and_at_its_end_is_trimmed(self):
        b = self.caption([["T1-T3", "one two"]])
        self.assertIn("includes T2, measured as showing no drawn layer (NO LAYER)", b.errors[0])
        b = self.caption([["T1-T2", "one"]])
        self.assertEqual(b.errors, [])
        self.assertEqual(b.ents[0]["time_range"], [1.0, 2.0])
        self.assertIn("chunk T1-T2 taken as T1-T1", b.ents[0]["_notes"][0])

    def test_unknown_states_and_regions(self):
        b = self.caption([["T9", "x"]])
        self.assertEqual(b.errors, ["caption c1 read[0]: states 'T9' are not in that region (it has T1..T4)"])
        b = self.make({"captions": [{"region": "none", "read": [["T1", "x"]]}]})
        build.build_captions(b)
        self.assertEqual(b.errors, ["caption c1: no run named none in this scan folder (expected look/none.json)"])
        b = self.make({"captions": [{"read": [["T1", "x"]]}]})
        build.build_captions(b)
        self.assertEqual(b.errors, ["caption c1 read[0]: states read need the caption's region (a `text` run)"])

    def test_times_read_on_frames_against_the_region_edges(self):
        # on: 2.4 is T3's arrival (agrees), 2.6 is 3 frames after T3's on 2.5, 4.0 is 1 s from any on edge
        b = self.caption([[2.4, 3.0, "two"], [2.6, 3.1, "late"], [4.0, 4.8, "far"]])
        self.assertEqual(b.errors, [])
        got = [(c["what"], c["state"], c.get("frames"), c.get("edge")) for c in b.checks]
        self.assertEqual(
            got,
            [
                ("“two” on", "agrees", None, "cap T3 arriving from"),
                ("“two” off", "agrees", None, "cap T3 off"),
                ("“late” on", "differs", 3, "cap T3 on"),
                ("“late” off", "differs", 3, "cap T3 off"),
                ("“far” on", "not measured", None, None),
                ("“far” off", "not measured", None, None),  # T4's off is cut by the window: no edge
            ],
        )
        e = b.ents[0]
        self.assertEqual([c["time_range"] for c in e["_cues"]], [[2.4, 3.0], [2.6, 3.1], [4.0, 4.8]])  # kept
        self.assertEqual(e["_src"]["time_range"], "seen")
        self.assertEqual(e["_src"]["params.cue_max_words"], "seen")

    def test_a_read_time_is_set_only_against_the_displays_it_shows(self):
        # a caption shown word by word, its states as `text` measured them on a real one (c3): "10 times," from 12.0
        # to 12.533, then "and we can" to 13.2, "can see he's" and "he's hitting". The word "times" read on frames from
        # 12.300 to 12.733 lies mostly in neither display: no edge of another word's display is set against it (before,
        # 12.533 was, 7 and 6 frames off). "and we can see", read from 12.733 to 13.567, holds three displays: its on is
        # set against the first one's (6 frames), its off against the last one's
        reg = text_record(("T35", 11.9, 12.0, {}), ("T36", 12.0, 12.533, {}), ("T37", 12.533, 13.2, {}),
                          ("T38", 13.2, 13.467, {}), ("T39", 13.467, 13.567, {}))  # fmt: skip
        read = [[12.3, 12.733, "times"], [12.733, 13.567, "and we can see"]]
        b = self.make({"captions": [{"id": "c1", "region": "cap", "read": read}]}, records={"cap": reg}, dur=16.0)
        build.build_captions(b)
        self.assertEqual(b.errors, [])
        got = [(c["what"], c["state"], c.get("frames"), c.get("edge"), c.get("why")) for c in b.checks]
        self.assertEqual(
            got,
            [
                ("“times” on", "not measured", None, None, "no measured edge of this item"),
                ("“times” off", "not measured", None, None, "no measured edge of this item"),
                ("“and we can see” on", "differs", 6, "cap T37 on", None),
                ("“and we can see” off", "agrees", None, "cap T39 off", None),
            ],
        )
        # a caption read by its times alone, with no region: both times counted, neither measured
        b = self.make({"captions": [{"id": "c1", "read": [[1.0, 2.0, "x"]]}]})
        build.build_captions(b)
        self.assertEqual(b.errors, [])
        none = ("not measured", "no region: nothing measured it")
        self.assertEqual([(c["state"], c["why"]) for c in b.checks], [none, none])

    def test_a_state_read_word_by_word_is_read(self):
        # TO DO lists a state no caption or graphic reads: one whose times read, together, cover no more than half of
        # it. A state read word by word, in chunks that each cover a part of it, is read
        reg = text_record(("T1", 1.0, 2.0, {"changes_inside": [0, 0, 1, 1]}), ("T2", 2.0, 3.0, {}))
        idx = {"followups": [{"cmd": "text", "json": "look/cap.json"}]}
        for read, left in (([[1.0, 1.3, "a"], [1.3, 1.6, "b"], [1.6, 2.0, "c"]], "T2"),
                           ([[1.0, 1.25, "a"], [1.25, 1.5, "b"]], "T1, T2")):  # fmt: skip
            b = self.make({"captions": [{"id": "c1", "region": "cap", "read": read}]}, records={"cap": reg},
                          idx_extra=idx)  # fmt: skip
            build.build_captions(b)
            build.unread_todo(b)
            self.assertEqual(len(b.todo), 1, b.todo)
            self.assertIn(f"({left}): read each that shows a caption", b.todo[0])

    def test_a_read_time_outside_the_video_or_backwards(self):
        b = self.caption([[7.0, 8.0, "x"], [2.0, 1.0, "y"]])
        self.assertEqual(
            b.errors,
            [
                "caption c1 read[0]: 7.0 is not a time in this video (seconds from 0 to 6.0, or 'end')",
                "caption c1 read[1]: [2.0, 1.0] ends before it starts",
            ],
        )

    def test_a_chunk_at_the_window_edge_is_left_to_do(self):
        b = self.caption([["T4", "four"]])
        self.assertEqual(b.errors, [])
        self.assertIn("touches the edge of the `text` window", b.todo[0])

    def test_caption_words_against_the_transcript(self):
        ws = [word("built", 1.0, 1.3), word("by", 1.4, 1.6), word("us", 1.7, 1.9)]
        R = {
            "lines": [{"words": "0-2", "speaker": "her", "mode": "voiceover"}],
            "captions": [{"id": "c1", "region": "cap", "voice_anchor": "vs1", "read": [["T1", "Filter by US"]]}],
        }
        b = self.make(R, words=ws, records={"cap": self.REG})
        build.build_lines(b)
        build.build_captions(b)
        build.caption_word_prompts(b)
        self.assertEqual(b.prompts, ["c1 shows “Filter” where vs1's transcript has “built”: if the caption writes the "
                                     "line word for word, give vs1 a fix"])  # fmt: skip


class Graphics(Case):
    ELEMENT = {
        "cmd": "element",
        "measured": {"on": 1.0, "off": 3.0, "settled": 1.2, "leaving_from": 2.8, "edges_unresolved": {}},
        "states": [{"id": "T1", "on": 1.0, "off": 3.0, "frames": 60,
                    "layer": {"measured": True, "box": [0.1, 0.2, 0.3, 0.4], "center": [0.2, 0.3]}}],
    }  # fmt: skip

    def test_region_gives_box_and_times_and_a_read_time_is_checked(self):
        R = {"graphics": [{"id": "g1", "what": "a logo", "region": "logo"}, {"what": "a card", "region": "logo",
              "time": [1.2, 2.0], "box": [0, 0, 1, 1]}]}  # fmt: skip
        b = self.make(R, records={"logo": self.ELEMENT})
        build.build_graphics(b)
        self.assertEqual(b.errors, [])
        g1, g2 = b.ents
        self.assertEqual(
            (g1["time_range"], g1["params"]["x_ratio"], g1["_src"]["time_range"]), ([1.0, 3.0], 0.1, "measured")
        )
        self.assertEqual((g2["id"], g2["time_range"], g2["_src"]["time_range"]), ("g2", [1.2, 2.0], "seen"))
        self.assertEqual(g2["_src"]["params.x_ratio"], "seen")
        on, off = b.checks
        self.assertEqual((on["state"], on["edge"]), ("agrees", "logo in place"))  # the element's own in-place moment
        self.assertEqual(
            (off["state"], off["why"]), ("not measured", "no measured edge within 0.25 s (nearest logo leaving from)")
        )

    def test_no_times_is_a_problem_no_box_left_to_do(self):
        b = self.make({"graphics": [{"what": "x", "region": "logo"}]},
                      records={"logo": {"cmd": "element", "states": [], "why": "too faint"}})  # fmt: skip
        build.build_graphics(b)
        self.assertEqual(b.errors, ['graphic g1: no times measured (too faint): give "time": [on, off] read on frames'])
        b = self.make({"graphics": [{"what": "x", "time": [1, 2]}]})
        build.build_graphics(b)
        self.assertEqual(b.errors, [])
        self.assertEqual(b.todo, ['graphic g1: no box measured: give "box" read on frames'])
        # no region: nothing of the item measured to set the time against, and both times are counted as read
        self.assertEqual([(c["side"], c["state"], c["why"]) for c in b.checks],
                         [("on", "not measured", "no region: nothing measured it"),
                          ("off", "not measured", "no region: nothing measured it")])  # fmt: skip


class DrawnElements(Case):
    def test_the_scans_drawn_elements_no_graphic_names_are_left_to_do(self):
        g1 = {**Graphics.ELEMENT, "cmd": "element"}
        idx = {"elements": [{"id": "G1", "on": 1.0, "off": 3.0}]}
        b = self.make({}, records={"G1": g1}, idx_extra=idx)
        build.unread_todo(b)
        self.assertEqual(b.todo, ["drawn element G1: no graphic names it as its region"])
        b = self.make({"graphics": [{"what": "a sticker", "region": "G1"}]}, records={"G1": g1}, idx_extra=idx)
        build.build_graphics(b)
        build.unread_todo(b)
        self.assertEqual((b.errors, [t for t in b.todo if "G1" in t]), ([], []))


class ShortUnresolved(Case):
    def test_a_camera_stretch_unresolved_over_one_or_two_frames_is_left_to_do(self):
        # S1: one frame at 1.000-1.033 s and five at 2.000-2.167 s; S2: two frames right after its start
        b = self.make()
        b.idx["shots"][0]["camera"] = {
            "unresolved": [{"from": 1.0, "to": 1.033, "why": "x"}, {"from": 2.0, "to": 2.167, "why": "x"}]
        }
        b.idx["shots"][1]["camera"] = {"unresolved": [{"from": 3.033, "to": 3.1, "why": "x"}]}
        build.short_unresolved_todo(b)
        self.assertEqual(
            b.todo,
            [
                "S1: the camera's fit is unresolved over one frame, 1.000–1.033 s: a hard cut inside fast motion can "
                "hide there; look at every frame from 0.900 to 1.134 s (`frames DIR --from 0.900 --to 1.134`, no "
                "`--every`) and decide it as a change inside one shot or a cut (references/METHOD.md, section 3, "
                "Camera; section 4)",
                "S2: the camera's fit is unresolved over two frames, 3.033–3.100 s: a hard cut inside fast motion can "
                "hide there; look at every frame from 3.000 to 3.200 s (`frames DIR --from 3.000 --to 3.200`, no "
                "`--every`) and decide it as a change inside one shot or a cut (references/METHOD.md, section 3, "
                "Camera; section 4)",
            ],
        )

    def test_a_frames_run_that_shows_every_frame_around_it_settles_it(self):
        def frames(window, every=1):
            n = len(build.frames_between(b.pts, *window)[::every])
            return {"cmd": "frames", "window": window, "box": None, "images": [{"path": "look/f.jpg", "cells": n}]}

        b = self.make()
        b.idx["shots"][0]["camera"] = {"unresolved": [{"from": 1.0, "to": 1.033, "why": "x"}]}
        for runs, left in (
            ([frames([0.9, 1.134])], 0),  # the printed window, every frame
            ([frames([0.96, 1.07])], 0),  # one frame before it to one after
            ([frames([0.6, 1.4], every=4)], 1),  # every fourth frame: 1.033 is not shown
            ([frames([0.99, 1.2])], 1),  # from the stretch's own first frame: the frame before it is not shown
            ([{**frames([0.9, 1.134]), "cmd": "mouth"}], 1),  # mouth shows the mouth's frames only
        ):
            b.todo = []
            b.idx["followups"] = runs
            build.short_unresolved_todo(b)
            self.assertEqual(len(b.todo), left, runs)

    def test_a_run_of_the_printed_command_settles_its_line(self):
        # one stretch inside a shot, and one at the first frame and one at the last of a shot, where the window stops
        # at the shot's edge; 4.067 and 4.033 s round the frames at 4.0667 and 4.0333 s inward, so the printed times
        # are rounded outward
        b = self.make(cuts=(3.0, 4.067, 5.033))
        for k, us in ((0, [(1.0, 1.033)]), (1, [(3.0, 3.033), (4.0, 4.033)]), (2, [(4.067, 4.1), (4.967, 5.0)])):
            b.idx["shots"][k]["camera"] = {"unresolved": [{"from": a, "to": z, "why": "x"} for a, z in us]}
        build.short_unresolved_todo(b)
        printed = [t.split("`frames DIR --from ")[1].split("`")[0].split(" --to ") for t in b.todo]
        self.assertEqual(
            printed,
            [["0.900", "1.134"], ["3.000", "3.134"], ["3.900", "4.034"], ["4.066", "4.200"], ["4.866", "5.000"]],
        )
        lines = list(b.todo)
        for line, (a, z) in zip(lines, printed):
            window = [float(a), float(z)]
            n = len(build.frames_between(b.pts, *window))
            b.todo = []
            b.idx["followups"] = [{"cmd": "frames", "window": window, "images": [{"path": "f.jpg", "cells": n}]}]
            build.short_unresolved_todo(b)
            self.assertEqual(b.todo, [x for x in lines if x != line], window)


class SoundApart(Case):
    def test_the_two_kinds_of_pause_lying_apart_in_time_are_left_to_do(self):
        pauses = [[3.64, 4.05, -62.2, "silent"], [5.06, 5.31, -57.9, "silent"], [9.84, 10.04, -46.6, "between"],
                  [10.57, 11.02, -54.3, "silent"], [13.62, 13.79, -37.0, "continues"],
                  [18.46, 18.95, -34.5, "continues"]]  # fmt: skip
        b = self.make(idx_extra={"audio": {"under_voice": {"pauses": pauses}}})
        build.sound_apart_todo(b)
        self.assertEqual(
            b.todo,
            [
                "sound under the voice: the pauses that fall lie from 3.64 to 11.02 s and those that stay up from "
                "13.62 to 18.95 s (UNDER THE VOICE): say in the account's Sound what lies under the voice in each "
                "part, from the windows of SOUND WINDOWS over that part's pauses and gaps (`pause` and `sound`), and "
                "that it changes between 10.57 and 13.62 s, or that the numbers leave a part unsettled; where the "
                "pauses stay up, never write that nothing lies under the voice (references/METHOD.md, section 8; this "
                "line stays listed: it is done when the account's Sound says it)"
            ],
        )
        b = self.make(idx_extra={"audio": {"under_voice": {"pauses": pauses[:5]}}})  # one that stays up
        build.sound_apart_todo(b)
        self.assertEqual(b.todo, [])

    def test_the_change_lies_inside_the_pause_that_falls_next_to_the_other_kind(self):
        # a pause falls where its quietest 20 ms does: the sound can stay up into the first one that falls (here to
        # 23.94 s), so the change lies before that pause's end, not its start
        pauses = [[8.23, 8.64, -52.7, "continues"], [22.60, 23.11, -58.8, "continues"],
                  [23.71, 24.48, -120.0, "silent"], [27.14, 27.78, -120.0, "silent"]]  # fmt: skip
        b = self.make(idx_extra={"audio": {"under_voice": {"pauses": pauses}}})
        build.sound_apart_todo(b)
        self.assertEqual(len(b.todo), 1)
        self.assertIn(
            "the pauses that stay up lie from 8.23 to 23.11 s and those that fall from 23.71 to 27.78 s", b.todo[0]
        )
        self.assertIn("and that it changes between 23.11 and 24.48 s,", b.todo[0])


class Withdraw(Case):
    def test_shot_changes_and_events(self):
        b = self.make({"withdraw": [{"id": "S2", "why": "a push-in"}, {"id": "E9", "why": "x"}, {"id": "S2"}]})
        build.withdraw_rows(b)
        self.assertEqual(
            b.withdrawn, [{"id": "S2", "event": "E1", "t": 3.0, "kind": "cut", "shot": "S2", "why": "a push-in"}]
        )
        self.assertEqual(len(b.errors), 2)
        self.assertIn("'E9' is no shot change (S2 ... S2) or picture change (E1 ...)", b.errors[0])
        md = report.shots_md(b.idx, {"_local": {"withdrawn": b.withdrawn}})
        self.assertEqual(md[2], "| S1 (with S2) | 0.000–6.000 s | the video's start |")
        self.assertEqual(md[-1], "Withdrawn by the analysis: the cut at 3.000 s into S2 (a push-in).")


class VideoFormat(Case):
    def test_format_name_and_split_graphic(self):
        b = self.make({"video_format": "two_up"})
        build.check_video_format(b)
        self.assertTrue(b.errors[0].startswith("video_format 'two_up' is not one of single_shot"))
        b = self.make({"video_format": "split_screen_top_bottom"})
        b.ents = [{"kind": "graphic", "params": {"split": True}}]
        build.check_video_format(b)
        self.assertTrue(b.errors[0].startswith("video_format split_screen_top_bottom with a split graphic"))

    def test_measured_split_must_be_accounted_for(self):
        pane = {"id": "P1", "axis": "top/bottom", "seam": 0.5, "on": 0.0, "off": 6.0}
        b = self.make(panes=[pane])
        build.check_video_format(b)
        self.assertEqual(len(b.errors), 1)
        self.assertIn("P1: the frame is split top/bottom at 0.500", b.errors[0])
        self.assertIn("video_format split_screen_top_bottom", b.errors[0])
        b = self.make({"video_format": "split_screen_top_bottom"}, panes=[pane])
        build.check_video_format(b)
        self.assertEqual(b.errors, [])
        b = self.make(panes=[pane])
        b.ents = [{"kind": "graphic", "params": {"split": True}}]
        build.check_video_format(b)
        self.assertEqual(b.errors, [])

    def test_language_needed(self):
        b = self.make(idx_extra={"stages": {"speech_recognition": {"state": "ran", "by": "x", "tested": True}}})
        build.build_metadata(b)
        self.assertEqual(b.todo, ['language unknown: no transcript language; give "language" (the on-screen text\'s)'])
        b = self.make({"language": "en"}, idx_extra={"stages": {"speech_recognition": {"state": "ran", "by": "x"}}})
        build.build_metadata(b)
        self.assertEqual((b.todo, b.meta["language"], b.meta["_src"]["language"]), ([], "en", "seen"))


class Report(unittest.TestCase):
    def test_placeholders(self):
        A = {
            "account": "## Shots\n\n{{shots}}\n\nWords of mine {{sound}} inline.\n",
            "audio": {"voice_segments": [], "sound": None},
            "scene_entities": [],
            "metadata": {"duration_seconds": 6.0, "video_format": "single_shot", "language": None,
                         "speaking_mode": "none", "_src": {}},
            "_local": {"stages": {}, "withdrawn": [], "checks": [], "check_counts": {}},
        }  # fmt: skip
        idx = {"video": "/v/ad.mp4", "facts": {"has_audio": False}, "shots": [{"id": "S1", "start": 0.0, "end": 6.0,
               "frames": [0, 179]}], "events": []}  # fmt: skip
        md = report.report_md(idx, A)
        L = md.splitlines()
        self.assertEqual(L[:5], ["# ad", "", "6.0 s · 1 shot · one picture at a time · no speech", "", "## Shots"])
        self.assertIn("| S1 | 0.000–6.000 s | the video's start |", md)
        self.assertIn("Words of mine The video has no audio track. inline.", md)
        # the tables the account lacks, at the end, in order
        tail = md[md.index("inline.") :]
        self.assertLess(tail.index("## Spoken lines"), tail.index("## On-screen text"))
        self.assertLess(tail.index("## On-screen text"), tail.index("## Graphics"))
        self.assertNotIn("## Sound", tail)
        self.assertNotIn("## Checks", md)

    def test_checks_section(self):
        A = {"_local": {"check_counts": {"agrees": 1, "differs": 1, "not measured": 1}, "checks": [
            {"item": "c1", "what": "“a” on", "read": 1.0, "state": "agrees", "measured": 1.0, "edge": "cap T1 on"},
            {"item": "c1", "what": "“b” on", "read": 1.5, "state": "differs", "measured": 1.6, "frames": 3,
             "edge": "cap T2 on"},
            {"item": "g1", "what": "off", "read": 4.0, "state": "not measured", "why": "no measured edge of this item"},
        ]}}  # fmt: skip
        L = report.checks_md(A)
        self.assertEqual(L[0], "## Checks")
        self.assertIn("1 agree, 1 differ, 1 not measured", L[2])
        self.assertEqual(L[4:], ["- c1 “b” on: read 1.500 s; measured 1.600 s (cap T2 on), 3 frames later.",
                                 "- g1 off: read 4.000 s; not measured (no measured edge of this item)."])  # fmt: skip

    def test_mmss_rounds_before_splitting_minutes(self):
        from riffsheet_lib.util import mmss

        self.assertEqual(
            [mmss(t) for t in (0, 2.0, 59.94, 59.97, 61.26, -1)],
            ["00:00.0", "00:02.0", "00:59.9", "01:00.0", "01:01.3", "00:00.0"],
        )

    def test_size_class(self):
        self.assertIsNone(build.size_class(None, "abc"))
        self.assertEqual(build.size_class(60, "ABC"), "medium")  # capitals: letters = row height
        self.assertEqual(build.size_class(60, "ace"), "small")  # 60 / 1.2 = 50
        self.assertEqual(build.size_class(200, "jog"), "very_large")  # 200 / 1.4 = 143


class Headline(unittest.TestCase):
    """The line under the title names the speech's language, and with no speech only the on-screen text's language
    the agent gave."""

    def meta(self, mode, lang, src, speaking=None):
        return {
            "duration_seconds": 12.0,
            "video_format": "single_shot",
            "speaking_mode": mode,
            "language": lang,
            "_src": {"language": src, **({"speaking_mode": speaking} if speaking else {})},
        }

    def test_language_follows_the_speech(self):
        line = report.headline(self.meta("on_camera", "es", "measured"), 4, 5)
        self.assertEqual(line, "12.0 s · 4 shots · one picture at a time · spoken on camera (es) · 5 spoken lines")

    def test_no_speech_names_the_text_language_only(self):
        seen = report.headline(self.meta("none", "en", "seen"), 5, 0)
        self.assertEqual(seen, "12.0 s · 5 shots · one picture at a time · no speech · on-screen text in en")
        guessed = report.headline(self.meta("none", "ko", "measured"), 1, 0)
        self.assertEqual(guessed, "12.0 s · 1 shot · one picture at a time · no speech")

    def test_speech_not_transcribed(self):
        line = report.headline(self.meta("none", None, "measured", "not_measured"), 1, 0)
        self.assertEqual(line, "12.0 s · 1 shot · one picture at a time · speech not transcribed")


if __name__ == "__main__":
    unittest.main()
