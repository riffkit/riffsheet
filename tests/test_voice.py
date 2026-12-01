"""Speech times measured on the sound (voice.py).

A speech-like sound is drawn sample by sample (tests/clips.py speech_samples), so every word's onset and offset is
known; its transcript carries a recognizer's biases: starts pushed back into the silence before them, a word's
trailing sibilant left out, a word boundary placed early. The measured edges must land on the drawn ones; a breath
must not stretch a word, a sound the transcript has no word for must be listed, not given to a word, a stop's
closure inside a word must not split it, a sound that runs on into the voice (music, a click) must not move an
edge further than a recognizer errs, and where a held chord stays up under the voice the recognizer's times must
be kept and marked.
"""

import json
import os
import re
import sys
import unittest

from tests import clips
from tests.clips import CLIPS, cs, ok, read

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
from riffsheet_lib import voice  # noqa: E402

# what is drawn: (kind, start, end, level dBFS, pitch Hz)
PARTS = [
    ("hiss", 0.10, 0.25, -62, None),  # a faint breath, 42 dB under the voice
    ("voiced", 0.50, 0.90, -20, 140),  # Hello
    ("voiced", 0.90, 1.30, -20, 175),  # there.: runs on from Hello with no pause
    ("voiced", 1.80, 2.05, -20, 150),  # Yes.: its vowel
    ("hiss", 2.11, 2.30, -32, None),  # Yes.: its s, 60 ms after the vowel, 12 dB under it (a sibilant)
    ("breath", 2.40, 2.55, -30, None),  # a breath as loud as speech, in the gap the recognizer leaves
    ("voiced", 2.90, 3.40, -20, 130),  # Again
    ("voiced", 3.46, 3.52, -24, 110),  # a hum the transcript has no word for
    ("voiced", 3.70, 4.10, -20, 160),  # now.
]
DUR = 4.6
# as a recognizer writes it: each start early (the silence before pushed into the word), Yes. ended at its vowel
SEGMENTS = [
    ("Hello there.", [("Hello", 0.30, 0.88), ("there.", 0.88, 1.28)]),
    ("Yes.", [("Yes.", 1.40, 2.06)]),
    ("Again now.", [("Again", 2.60, 3.40), ("now.", 3.50, 4.06)]),
]
# the edges the sound settles: (word, start, end); None = the recognizer's (no pause between the two words)
DRAWN = [
    ("Hello", 0.50, None),
    ("there.", None, 1.30),
    ("Yes.", 1.80, 2.30),
    ("Again", 2.90, 3.40),
    ("now.", 3.70, 4.10),
]
TOL = 0.012  # 10 ms windows placed at their middles: a sharp edge is found up to half a window outside it
# ... and a little further when the floor is far under the voice (the window has to leave the sound almost wholly
# before its level falls halfway in dB to the floor) and the band filters ring on for a few ms
TOL_WIDE = 0.015

# a line sung on over a held chord, with no pause between its words: no pause to judge the chord by, so the track's
# own floor (the chord alone, before and after the voice) must say that a sound stays up under the voice
SUNG = [("voiced", 0.40, 1.40, -20, 220), ("voiced", 1.40, 2.40, -20, 247), ("voiced", 2.40, 3.40, -20, 262)]
SUNG_WORDS = [("Oh, la la.", [("Oh,", 0.30, 1.36), ("la", 1.36, 2.30), ("la.", 2.30, 3.34)])]
# a voice that fills the track with no pause and nothing under it: no pause shows a sound staying up
NOPAUSE = [("voiced", 0.03, 1.33, -20, 150), ("voiced", 1.33, 2.63, -20, 180), ("voiced", 2.63, 3.97, -20, 160)]
NOPAUSE_WORDS = [("One two three.", [("One", 0.0, 1.30), ("two", 1.30, 2.60), ("three.", 2.60, 3.90)])]
# the speech above with a hi-hat: 30 ms of hiss every 0.25 s, 16 dB under the voice, in the pauses and under the words
HATS = [PARTS[k] for k in (1, 2, 3, 4, 6, 8)] + [("hiss", t / 4, t / 4 + 0.03, -36, None) for t in range(0, 18)]
# at 48 kHz, a picture cut at 106/30 s: what a talking head with jump cuts, music and fricatives above 8 kHz holds
CUT48 = 106 / 30
WIDE = [
    ("voiced", 0.00, 0.35, -26, 220),  # a note from the track's start, running into Hello.
    ("voiced", 0.30, 0.70, -20, 140),  # Hello.
    ("voiced", 1.10, 1.35, -20, 150),  # Yes.: its vowel
    ("sib", 1.38, 1.58, -30, (8000, 12000)),  # Yes.: its s, all of it between 8 and 12 kHz
    ("voiced", 2.00, 2.20, -20, 150),  # On
    ("voiced", 2.20, 2.42, -20, 170),  # baggy.: ba-, run on from On
    ("voiced", 2.54, 2.70, -20, 160),  # baggy.: -ggy, after the closure of its g
    ("voiced", 3.10, 3.30, -20, 140),  # Filter: fil-
    ("voiced", 3.30, 3.50, -20, 130),  # Filter: -ter, to the jump cut
    ("voiced", 3.57, 3.80, -20, 150),  # it.: the next take, after the cut at 3.533
    ("voiced", 4.20, 4.45, -20, 140),  # Glass.: its vowel
    ("sib", 4.45, 4.65, -14, (4000, 8000), 0.1),  # Glass.: a loud s, then 60 dB down over 0.1 s, evenly in dB
    ("voiced", 5.20, 5.45, -20, 150),  # Miss.: its vowel
    ("sib", 5.47, 5.65, -48, (4000, 8000)),  # Miss.: its s, about the level of the voice's own high band
    ("voiced", 5.95, 6.20, -20, 150),  # Miff.: its vowel
    ("sib", 6.22, 6.40, -60, (4000, 8000)),  # a breath 12 dB under the voice's high band and 38 dB under its vowels
    ("voiced", 6.70, 7.00, -20, 140),  # Weather
    ("hiss", 7.00, 7.15, -32, None),  # sports,: its s, run on from Weather's vowel
    ("voiced", 7.25, 7.50, -20, 150),  # sports,: -ports, after the closure of its p
    ("voiced", 7.70, 7.95, -20, 150),  # Yes.: its vowel
    ("hiss", 8.00, 8.20, -32, None),  # Yes.: its s, spliced onto ...
    ("voiced", 8.20, 8.30, -30, 120),  # ... a voice no word holds (a prevoiced stop after a jump cut)
    ("voiced", 8.40, 8.70, -20, 160),  # Bag.
    ("voiced", 8.60, 9.50, -26, 220),  # a note from under Bag. to the track's end
]
WIDE_WORDS = [
    ("Hello.", [("Hello.", 0.26, 0.68)]),
    ("Yes.", [("Yes.", 1.00, 1.36)]),
    ("On baggy.", [("On", 1.96, 2.20), ("baggy.", 2.20, 2.68)]),
    ("Filter it.", [("Filter", 3.05, 3.35), ("it.", 3.35, 3.78)]),  # the boundary 0.15 s early, into Filter's sound
    ("Glass.", [("Glass.", 4.15, 4.45)]),
    ("Miss.", [("Miss.", 5.15, 5.46)]),
    ("Miff.", [("Miff.", 5.90, 6.21)]),
    ("Weather sports.", [("Weather", 6.65, 6.90), ("sports.", 7.05, 7.48)]),  # sports. started inside its s
    ("Yes.", [("Yes.", 7.65, 7.96)]),
    ("Bag.", [("Bag.", 8.45, 8.68)]),
]
SCANNED = {}


def setUpModule():
    clips.setUpModule()
    if SCANNED:
        return
    clips.speech_clip("speech", PARTS, DUR, SEGMENTS)
    clips.speech_clip("speech_bed", PARTS, DUR, SEGMENTS, bed_db=-33)  # a chord 13 dB under the voice
    clips.speech_clip("sung_bed", SUNG, 3.8, SUNG_WORDS, bed_db=-33)
    clips.speech_clip("nopause", NOPAUSE, 4.0, NOPAUSE_WORDS)
    clips.speech_clip("hats", HATS, DUR, SEGMENTS)
    clips.speech_clip("wide", WIDE, 9.5, WIDE_WORDS, sr=48000, floor_db=-80, cut_at=CUT48, fps=30)
    for name in ("speech", "speech_bed", "sung_bed", "nopause", "hats", "wide"):
        SCANNED[name] = clips.scan(name, "--transcript", CLIPS[name + "_transcript"])


def index(name):
    with open(os.path.join(SCANNED[name], "index.json"), encoding="utf-8") as f:
        return json.load(f)


class DrawnSpeech(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ix = index("speech")
        cls.w = {w["word"]: w for w in cls.ix["_words"]}

    def test_each_edge_lands_on_the_drawn_one(self):
        for word, a, b in DRAWN:
            w = self.w[word]
            if a is not None:
                self.assertAlmostEqual(w["start"], a, delta=TOL, msg=word)
                self.assertEqual(w["by"][0], "sound", word)
            if b is not None:
                self.assertAlmostEqual(w["end"], b, delta=TOL, msg=word)
                self.assertEqual(w["by"][1], "sound", word)

    def test_the_recognizer_times_are_kept_beside_them(self):
        rec = {w: (a, b) for _, ws in SEGMENTS for w, a, b in ws}
        for word, w in self.w.items():
            self.assertEqual(tuple(w["rec"]), rec[word])

    def test_between_words_with_no_pause_the_recognizer_time_stays(self):
        self.assertEqual((self.w["Hello"]["end"], self.w["Hello"]["by"][1]), (0.88, "joined"))
        self.assertEqual((self.w["there."]["start"], self.w["there."]["by"][0]), (0.88, "joined"))

    def test_a_trailing_sibilant_is_its_word_and_a_breath_is_not(self):
        self.assertAlmostEqual(self.w["Yes."]["end"], 2.30, delta=TOL)  # not the vowel's 2.05
        self.assertAlmostEqual(self.w["Hello"]["start"], 0.50, delta=TOL)  # not the faint breath's 0.10
        listed = self.ix["voice"]["no_word"]
        self.assertFalse([x for x in listed if x[0] < 0.25 and x[1] > 0.10], listed)  # too weak to be the voice

    def test_a_sound_with_no_word_is_listed_not_given_to_a_word(self):
        # the breath (more of it in the voice band than above 4 kHz: voiced, by band) lies in the gap between Yes. and
        # the span the recognizer gives Again; the hum before now. lies mostly outside the span it gives now.
        breath, hum = self.ix["voice"]["no_word"]
        for got, want in ((breath, (2.40, 2.55, "voiced")), (hum, (3.46, 3.52, "voiced"))):
            self.assertAlmostEqual(got[0], want[0], delta=TOL)
            self.assertAlmostEqual(got[1], want[1], delta=TOL)
            self.assertEqual(got[2], want[2])
        self.assertAlmostEqual(self.w["Again"]["start"], 2.90, delta=TOL)
        self.assertAlmostEqual(self.w["now."]["start"], 3.70, delta=TOL)

    def test_the_transcribers_lines_take_their_words_edges(self):
        lines = self.ix["transcript_meta"]["lines"]
        for got, want in zip([(ln["start"], ln["end"]) for ln in lines], [(0.5, 1.3), (1.8, 2.3), (2.9, 4.1)]):
            self.assertAlmostEqual(got[0], want[0], delta=TOL)
            self.assertAlmostEqual(got[1], want[1], delta=TOL)
        self.assertEqual(lines[1]["rec"], [1.4, 2.06])
        with open(os.path.join(SCANNED["speech"], "ledger.json"), encoding="utf-8") as f:
            items = {it["id"]: it for it in json.load(f)}
        self.assertAlmostEqual(items["line:L1"]["time"][0], 1.8, delta=TOL)
        self.assertAlmostEqual(items["line:L1"]["time"][1], 2.3, delta=TOL)

    def test_the_pauses_set_against_the_words_are_the_measured_ones(self):
        # UNDER THE VOICE measures the quiet stretches while the voice speaks: they lie at the measured edges (the
        # recognizer ends Yes. at 2.06 and starts Again at 2.60), the breath between Yes. and Again splitting one
        pauses = [p[:2] for p in self.ix["audio"]["under_voice"]["pauses"]]
        for a, b in ((1.30, 1.80), (2.30, 2.40), (2.55, 2.90), (3.52, 3.70)):
            self.assertTrue(any(abs(x - a) <= TOL and abs(y - b) <= TOL for x, y in pauses), (a, b, pauses))
        with open(os.path.join(SCANNED["speech"], "sound.json"), encoding="utf-8") as f:
            wins = json.load(f)
        got = [(w["from"], w["to"]) for w in wins if w["kind"] == "pause" and 2.0 < w["from"] < 3.0]
        self.assertEqual(len(got), 2, wins)
        for (x, y), (a, b) in zip(got, ((2.30, 2.40), (2.55, 2.90))):  # from the end of Yes. to the start of Again
            self.assertAlmostEqual(x, a, delta=TOL)
            self.assertAlmostEqual(y, b, delta=TOL)

    def test_a_sound_lies_between_words_only_where_neither_span_holds_it(self):
        # Yes.'s s (2.11-2.30) lies past the recognizer's end of the word (2.06) and inside the measured one: its drop
        # at 2.30 is under a word. The hum at 3.46-3.52 lies outside the measured words and inside the recognizer's
        # span of now. (3.50-4.06, within 0.05 s): under a word by that account, so not said to lie between words. The
        # breath at 2.40-2.55 lies outside both: its rise and drop have no word under them
        ev = {(e["type"], round(e["t"], 2)): e["during_speech"] for e in self.ix["audio"]["events"]}
        self.assertTrue(ev[("cliff_drop", 2.3)], ev)
        self.assertTrue(ev[("cliff_rise", 3.46)], ev)
        self.assertFalse(ev[("cliff_rise", 2.4)], ev)
        self.assertFalse(ev[("cliff_drop", 2.55)], ev)

    def test_the_summary_and_the_build_sheet_say_so(self):
        summary = read(os.path.join(SCANNED["speech"], "summary.txt"))
        self.assertIn("speech times measured on the sound", summary)
        self.assertIn("Edges of the lines' first and last words: 6 of 6 measured", summary)
        listed = re.search(r"naming it\): ([0-9.]+)–([0-9.]+) s voiced, ([0-9.]+)–([0-9.]+) s voiced\n", summary)
        for got, want in zip(listed.groups(), (2.40, 2.55, 3.46, 3.52)):
            self.assertAlmostEqual(float(got), want, delta=TOL)
        r = cs("build", SCANNED["speech"])
        ok(self, r)
        line = re.search(r"\n L1 ([0-9.]+)–([0-9.]+) s  2:Yes\.@([0-9.]+)\n", r.stdout)
        for got, want in zip(line.groups(), (1.80, 2.30, 1.80)):
            self.assertAlmostEqual(float(got), want, delta=TOL)
        self.assertRegex(r.stdout, r"3:Again@2\.90 \[no word 3\.4\d–3\.5\d\] \|0\.\d\d\| 4:now\.@3\.70")
        self.assertNotIn("@~", r.stdout)


class UnderABed(unittest.TestCase):
    """The same speech over a held chord 13 dB under it: the level stays up in the pauses, so no edge is measured
    against the voice; every word keeps the recognizer's times, marked."""

    def test_the_recognizer_times_stay_and_are_marked(self):
        ix = index("speech_bed")
        self.assertEqual(ix["audio"]["under_voice"]["verdict"], "something_continues")
        for w in ix["_words"]:
            self.assertEqual((w["start"], w["end"]), tuple(w["rec"]), w["word"])
            self.assertEqual(w["by"], ["bed", "bed"], w["word"])
        summary = read(os.path.join(SCANNED["speech_bed"], "summary.txt"))
        self.assertIn(
            "speech times: the recognizer's, not measured on the sound: a sound stays up under the voice", summary
        )
        self.assertEqual(ix["voice"]["no_word"], [])
        r = cs("build", SCANNED["speech_bed"])
        ok(self, r)
        self.assertIn(" L1 ~1.400–~2.060 s  2:Yes.@~1.40", r.stdout)

    def test_with_too_few_pauses_for_a_verdict_the_pauses_there_are_say_so(self):
        # the chord alone before and after the voice: two pauses, too few for UNDER THE VOICE's verdict, both up
        ix = index("sung_bed")
        self.assertEqual(ix["audio"]["under_voice"]["verdict"], "too_few_pauses")
        self.assertTrue(ix["voice"]["bed_under_voice"])
        self.assertEqual(ix["voice"]["bed_in"], [2, 2])
        for w in ix["_words"]:
            self.assertEqual(((w["start"], w["end"]), w["by"]), (tuple(w["rec"]), ["bed", "bed"]), w["word"])
        summary = read(os.path.join(SCANNED["sung_bed"], "summary.txt"))
        self.assertIn(
            "a sound stays up under the voice (its quietest 20 ms within 20 dB of the speech and above -50 dBFS) in 2 "
            "of 2 pause(s) between the words",
            summary,
        )


class NoAudio(unittest.TestCase):
    def test_a_transcript_for_a_clip_with_no_audio_keeps_the_recognizer_times_and_says_why(self):
        tr = os.path.join(clips.WORK, "split transcript.json")
        with open(tr, "w", encoding="utf-8") as f:
            words = [{"start": 0.2, "end": 0.6, "word": " Hi", "prob": 0.9}]
            json.dump({"language": "en", "segments": [{"start": 0.2, "end": 0.6, "text": "Hi", "words": words}]}, f)
        d = clips.scan("split", "--transcript", tr)
        with open(os.path.join(d, "index.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["voice"]["state"], "not_measured")
        summary = read(os.path.join(d, "summary.txt"))
        self.assertIn(
            "speech times: the recognizer's, not measured on the sound (the clip has no audio track)", summary
        )


class NoPause(unittest.TestCase):
    """A voice that fills the track with no pause and nothing under it: no pause to judge a bed by, so nothing is said
    to stay up under the voice and the edges are measured."""

    def test_the_edges_are_measured(self):
        ix = index("nopause")
        self.assertEqual(ix["audio"]["under_voice"]["verdict"], "too_few_pauses")
        self.assertFalse(ix["voice"]["bed_under_voice"])
        w = {x["word"]: x for x in ix["_words"]}
        self.assertAlmostEqual(w["One"]["start"], 0.03, delta=TOL)
        self.assertAlmostEqual(w["three."]["end"], 3.97, delta=TOL)
        self.assertEqual((w["One"]["by"][0], w["three."]["by"][1]), ("sound", "sound"))
        summary = read(os.path.join(SCANNED["nopause"], "summary.txt"))
        self.assertIn("speech times measured on the sound", summary)
        self.assertNotIn("stays up under the voice", summary)


class HiHat(unittest.TestCase):
    """30 ms of hiss every 0.25 s, 16 dB under the voice, as loud as a fricative: in the pauses and right after the
    words. A burst is too short to be a fricative, so none stretches a word; each in a pause is listed."""

    def test_no_burst_stretches_a_word(self):
        ix = index("hats")
        w = {x["word"]: x for x in ix["_words"]}
        for word, end in (("there.", 1.30), ("Yes.", 2.30), ("Again", 3.40), ("now.", 4.10)):
            self.assertAlmostEqual(w[word]["end"], end, delta=TOL, msg=word)
            self.assertEqual(w[word]["by"][1], "sound", word)
        for word, start in (("Hello", 0.50), ("Again", 2.90), ("now.", 3.70)):
            self.assertAlmostEqual(w[word]["start"], start, delta=TOL, msg=word)
        listed = [(a, b) for a, b, k in ix["voice"]["no_word"] if k == "unvoiced"]
        for t in (0.25, 1.50, 2.50, 3.50, 4.25):  # bursts in the pauses, 0.1 to 0.2 s after a word among them
            self.assertTrue(any(abs(a - t) <= TOL for a, _ in listed), (t, listed))
        self.assertEqual(ix["voice"]["runs_on"], [])


class Wide(unittest.TestCase):
    """At 48 kHz, with a jump cut in the picture at 3.533 s: a sibilant above 8 kHz, a loud s falling slowly, a stop's
    closure inside a word, a pause at a jump cut where the recognizer's boundary is early, fricatives on either side
    of the weak limit, a word's first s run on from the vowel before it, an s spliced onto a voice no word holds, and
    music running into the first word and on from under the last one to the track's end."""

    @classmethod
    def setUpClass(cls):
        cls.ix = index("wide")
        cls.vr = cls.ix["voice"]
        cls.w = cls.ix["_words"]

    def edge(self, i, side):
        w = self.w[i]
        return (w["start"], w["by"][0]) if side == "start" else (w["end"], w["by"][1])

    def assertEdge(self, i, side, t, by="sound", delta=TOL_WIDE):
        got, how = self.edge(i, side)
        self.assertAlmostEqual(got, t, delta=delta, msg=(self.w[i]["word"], side))
        self.assertEqual(how, by, (self.w[i]["word"], side))

    def test_a_sibilant_above_8_khz_ends_its_word(self):
        self.assertEqual(self.vr["high_band_to_hz"], 24000)
        self.assertEdge(1, "end", 1.58)  # Yes.: not its vowel's 1.35

    def test_a_loud_fricative_ends_where_its_own_fall_is_half_done(self):
        # drawn: -14 dB, then 60 dB down over 0.1 s from 4.65; half-way in dB to the high band's floor
        half = 4.65 + (-14 - self.vr["floor_db"]["high"]) / 2 / 600
        self.assertEdge(6, "end", half)  # Glass.
        late = 4.65 + (-14 - self.vr["threshold_db"]["high"]) / 600  # where the track's halfway level would put it
        self.assertGreater(late - self.w[6]["end"], 0.02)

    def test_the_weak_limit_in_the_high_band(self):
        # the limit: weak against both the speech (20 dB under it) and the voice's high band (5 dB under its loud level)
        want = min(self.vr["speech_db"] - 20, self.vr["loud_db"]["high"] - 5)
        self.assertAlmostEqual(self.vr["weak_below_db"]["high"], want, delta=0.11)
        self.assertEdge(7, "end", 5.65)  # Miss.: its s, about the voice's high band, is its end
        self.assertEdge(8, "end", 6.20)  # Miff.: the noise after it, under both limits, is not

    def test_a_stop_closure_does_not_split_its_word(self):
        self.assertEdge(2, "start", 2.00)  # On
        self.assertEqual(self.edge(2, "end"), (2.2, "joined"))  # On | baggy.: the recognizer's boundary stays
        self.assertEqual(self.edge(3, "start"), (2.2, "joined"))
        self.assertEdge(3, "end", 2.70)

    def test_a_jump_cut_parts_the_words_where_the_recognizer_boundary_is_early(self):
        # Filter | it.: the recognizer parts them at 3.35, 0.15 s into Filter's sound; the quiet 3.50-3.57 holds the
        # cut at 3.533, so the words part there (without the cut the boundary would stay the recognizer's)
        self.assertEdge(4, "end", 3.50)
        self.assertEdge(5, "start", 3.57)

    def test_a_fricative_run_on_from_a_vowel_starts_the_next_word(self):
        # Weather | s-p-orts: the s runs on from the vowel, then the p's closure; the recognizer starts sports. in it
        self.assertEdge(9, "end", 7.00)
        self.assertEdge(10, "start", 7.00)
        self.assertEdge(10, "end", 7.50)

    def test_a_fricative_spliced_onto_a_voice_no_word_holds(self):
        self.assertEdge(11, "end", 8.20)  # Yes.: its s
        voiced = [(a, b) for a, b, k in self.vr["no_word"] if k == "voiced"]
        self.assertTrue(any(abs(a - 8.20) <= TOL_WIDE and abs(b - 8.30) <= TOL_WIDE for a, b in voiced), voiced)

    def test_sound_running_into_the_track_start_or_end_keeps_the_recognizer_times(self):
        self.assertEqual(self.edge(0, "start"), (0.26, "runs_on"))  # Hello.: the note runs from 0.0 into it
        self.assertEdge(0, "end", 0.70)
        self.assertEdge(12, "start", 8.40)  # Bag.
        self.assertEqual(self.edge(12, "end"), (8.68, "runs_on"))  # Bag.: the note runs on to 9.5
        runs = {(i, side): (a, b) for i, side, a, b in self.vr["runs_on"]}
        self.assertAlmostEqual(runs[(0, "start")][0], 0.0, delta=TOL_WIDE)
        self.assertAlmostEqual(runs[(12, "end")][1], 9.5, delta=TOL_WIDE)
        summary = read(os.path.join(SCANNED["wide"], "summary.txt"))
        self.assertIn("edges kept from the recognizer because the sound runs on past them", summary)
        r = cs("build", SCANNED["wide"])
        ok(self, r)
        self.assertRegex(r.stdout, r"\n L0 ~0\.260–0\.7\d\d s  0:Hello\.@~0\.26\n")
        self.assertRegex(r.stdout, r"\n L9 8\.\d+–~8\.680 s  ")


def levels(*runs):
    """10 ms window levels every 1 ms: runs of (number of windows, level dB)."""
    return [db for n, db in runs for _ in range(n)]


class Stretches(unittest.TestCase):
    """The rules on levels alone: thresholds -40 dB in both bands, the weak limits -60 dB (voice band) and -40 dB
    (high band) unless a test says otherwise."""

    def test_a_quiet_gap_shorter_than_20_ms_is_not_a_pause(self):
        V = levels((100, -80), (200, -20), (15, -80), (200, -20), (100, -80))
        H = levels((615, -90))
        self.assertEqual(voice.stretches(V, H, -40, -40, -60, -40), [[100, 514, (100, 514)]])
        V = levels((100, -80), (200, -20), (25, -80), (200, -20), (100, -80))
        H = levels((625, -90))
        self.assertEqual(len(voice.stretches(V, H, -40, -40, -60, -40)), 2)

    def test_weak_sound_is_not_the_voice(self):
        V = levels((100, -80), (200, -20), (100, -80))
        H = levels((300, -90), (50, -36), (50, -90))  # above 4 kHz only, under the high band's weak limit of -35
        self.assertEqual(voice.stretches(V, H, -40, -60, -60, -35), [[100, 299, (100, 299)]])
        # the same fricative edge with the limit swept across its level: kept from the limit down
        for limit, end in ((-37, 349), (-36, 349), (-35, 299), (-30, 299)):
            self.assertEqual(voice.stretches(V, H, -40, -60, -60, limit), [[100, end, (100, 299)]], limit)
        # an unvoiced stretch alone, the same way
        V = levels((400, -80))
        H = levels((100, -90), (60, -45), (240, -90))
        for limit, n in ((-46, 1), (-45, 1), (-44, 0)):
            self.assertEqual(len(voice.stretches(V, H, -40, -60, -60, limit)), n, limit)

    def test_a_fricative_edge_is_where_its_own_fall_is_half_done(self):
        # a stretch's unvoiced tail falling 1 dB a window from -20 dB to the floor of -80: the track's threshold of
        # -60 is crossed 40 windows into the fall, the fricative's own half (-50) 30 windows in
        H = [-90.0] * 100 + [-20.0] * 100 + [-20.0 - k for k in range(60)] + [-90.0] * 40
        V = [-90.0] * 300
        st = voice.stretches(V, H, -40, -60, -60, -60)
        self.assertEqual(st, [[100, 240, None]])
        self.assertEqual(voice.fricative_edges(st, H, -80), [[100, 230, None]])
        # a weak fricative (its peak under the threshold's own half) keeps its edge: the edge only moves inward
        H = [-90.0] * 100 + [-50.0] * 100 + [-90.0] * 100
        self.assertEqual(voice.fricative_edges(voice.stretches(V, H, -40, -60, -60, -60), H, -80), [[100, 199, None]])

    def test_a_fricative_lead_or_tail_the_recognizer_puts_in_another_word_is_split_off(self):
        def k(t):
            return round((t - voice.at(0)) * 1000)

        # a voice 1.0-1.3 with a lead 0.9-1.0 and a tail 1.3-1.4 (windows), the recognizer's words around it
        S = [[k(0.9), k(1.4), (k(1.0), k(1.3))]]
        whole = [S[0]]
        # the voice starts where the recognizer has no word: the lead is split off (a final s spliced onto it)
        self.assertEqual(voice.split_fricatives(S, [(0.5, 0.88), (1.6, 1.9)])[0], [k(0.9), k(1.0) - 1, None])
        # inside a word's span: one sound
        self.assertEqual(voice.split_fricatives(S, [(0.95, 1.2), (1.6, 1.9)]), whole)
        # the recognizer ends a word in the voice and starts the next in the tail, ending none there: split off
        self.assertEqual(
            voice.split_fricatives(S, [(0.95, 1.2), (1.35, 1.9)]),
            [[k(0.9), k(1.3), (k(1.0), k(1.3))], [k(1.3) + 1, k(1.4), None]],
        )
        # it also ends a word in the tail (the s of the word before): one sound
        self.assertEqual(voice.split_fricatives(S, [(0.95, 1.36), (1.36, 1.9)]), whole)
        # an unvoiced stretch in which the recognizer starts a word is that word's first sound
        st = [[k(0.5), k(0.9), (k(0.5), k(0.9))], [k(0.901), k(1.0), None], [k(1.1), k(1.4), (k(1.1), k(1.4))]]
        self.assertEqual(voice.owners(st, [(0.3, 0.7), (0.95, 1.38)]), {0: [0], 1: [1], 2: [1]})

    def test_which_word_a_stretch_belongs_to(self):
        def k(t):  # the window whose middle is at t
            return round((t - voice.at(0)) * 1000)

        def st(*spans):
            return [[k(a), k(b), (k(a), k(b)) if v else None] for a, b, v in spans]

        S = st((0.5, 0.9, True), (1.0, 1.05, True), (1.1, 1.4, True), (1.5, 1.7, False))
        spans = [(0.3, 0.88), (0.95, 1.4)]
        # word 0 holds the first (its end); the second lies mostly inside word 1's span: its start; the third holds
        # word 1's end; the fourth, above 4 kHz only and 0.1 s after the third, is word 1's final fricative
        self.assertEqual(voice.owners(S, spans), {0: [0], 1: [1], 2: [1], 3: [1]})
        spans = [(0.3, 0.88), (1.08, 1.4)]  # the second stretch now lies in the gap: no word's
        self.assertEqual(voice.owners(S, spans), {0: [0], 2: [1], 3: [1]})
        S[3] = st((1.65, 1.8, False))[0]  # 0.25 s after the stretch before: past a stop closure, no word's
        self.assertEqual(voice.owners(S, spans), {0: [0], 2: [1]})
        S[3] = st((1.5, 1.54, False))[0]  # 40 ms: a click or a stop's burst, not a fricative
        self.assertEqual(voice.owners(S, spans), {0: [0], 2: [1]})

    def test_a_closure_does_not_split_a_word_and_a_jump_cut_does(self):
        def k(t):
            return round((t - voice.at(0)) * 1000)

        # On ba- | closure | -ggy: the recognizer starts baggy. at 2.20, 0.22 s before the quiet; the stretch before
        # sounds voiced to 2.42, a syllable into the word: the word holds it too, and the boundary stays the
        # recognizer's
        S = [[k(2.0), k(2.42), (k(2.0), k(2.42))], [k(2.54), k(2.7), (k(2.54), k(2.7))]]
        spans = [(1.96, 2.2), (2.2, 2.68)]
        self.assertEqual(voice.owners(S, spans), {0: [0, 1], 1: [1]})
        # a cut in the picture inside the quiet: a jump cut, the sound spliced there; the words part at it
        self.assertEqual(voice.owners(S, spans, [(2.45, 2.5)]), {0: [0], 1: [1]})
        # a quiet of 0.2 s or more is a pause whatever the recognizer says: no closure lasts that long
        S = [[k(2.0), k(2.42), (k(2.0), k(2.42))], [k(2.63), k(2.8), (k(2.63), k(2.8))]]
        self.assertEqual(voice.owners(S, [(1.96, 2.2), (2.2, 2.78)]), {0: [0], 1: [1]})
        # under a syllable of voice past the recognizer's start: the recognizer's boundary is early, the words part
        S = [[k(2.0), k(2.28), (k(2.0), k(2.28))], [k(2.4), k(2.7), (k(2.4), k(2.7))]]
        self.assertEqual(voice.owners(S, spans), {0: [0], 1: [1]})


if __name__ == "__main__":
    unittest.main()
