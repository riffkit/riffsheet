"""Speech times measured on the sound (voice.py).

A speech-like sound is drawn sample by sample (tests/clips.py speech_samples), so every word's onset and offset is
known; its transcript carries a recognizer's biases: starts pushed back into the silence before them, a word's
trailing sibilant left out. The measured edges must land on the drawn ones; a breath must not stretch a word, a
sound the transcript has no word for must be listed, not given to a word, and where a held chord stays up under
the voice the recognizer's times must be kept and marked.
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
    ("hiss", 0.10, 0.25, -58, None),  # a faint breath, 38 dB under the voice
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

# a line sung on over a held chord, with no pause between its words: no pause to judge the chord by, so the track's
# own floor (the chord alone, before and after the voice) must say that a sound stays up under the voice
SUNG = [("voiced", 0.40, 1.40, -20, 220), ("voiced", 1.40, 2.40, -20, 247), ("voiced", 2.40, 3.40, -20, 262)]
SUNG_WORDS = [("Oh, la la.", [("Oh,", 0.30, 1.36), ("la", 1.36, 2.30), ("la.", 2.30, 3.34)])]
SCANNED = {}


def setUpModule():
    clips.setUpModule()
    if SCANNED:
        return
    clips.speech_clip("speech", PARTS, DUR, SEGMENTS)
    clips.speech_clip("speech_bed", PARTS, DUR, SEGMENTS, bed_db=-33)  # a chord 13 dB under the voice
    clips.speech_clip("sung_bed", SUNG, 3.8, SUNG_WORDS, bed_db=-33)
    for name in ("speech", "speech_bed", "sung_bed"):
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
        pauses = [p[:2] for p in self.ix["audio"]["under_voice"]["pauses"]]
        # 0.03 s in from each measured edge (UNDER THE VOICE's margin)
        for a, b in ((0.03, 0.47), (1.33, 1.77), (2.33, 2.87), (4.13, DUR - 0.03)):
            self.assertTrue(any(abs(x - a) <= TOL and abs(y - b) <= TOL for x, y in pauses), (a, b, pauses))
        with open(os.path.join(SCANNED["speech"], "sound.json"), encoding="utf-8") as f:
            wins = json.load(f)
        gap = [w for w in wins if w["kind"] == "pause" and w["from"] < 2.5 < w["to"]][0]
        self.assertAlmostEqual(gap["from"], 2.30, delta=TOL)  # from the end of Yes. to the start of Again
        self.assertAlmostEqual(gap["to"], 2.90, delta=TOL)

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

    def test_with_no_pause_to_judge_the_tracks_floor_says_so(self):
        ix = index("sung_bed")
        self.assertEqual(ix["audio"]["under_voice"]["verdict"], "too_few_pauses")
        self.assertTrue(ix["voice"]["bed_under_voice"])
        for w in ix["_words"]:
            self.assertEqual(((w["start"], w["end"]), w["by"]), (tuple(w["rec"]), ["bed", "bed"]), w["word"])


def levels(*runs):
    """10 ms window levels every 1 ms: runs of (number of windows, level dB)."""
    return [db for n, db in runs for _ in range(n)]


class Stretches(unittest.TestCase):
    """The rules on levels alone: thresholds -40 dB in both bands, the voice's weak limit -60 dB."""

    def test_a_quiet_gap_shorter_than_20_ms_is_not_a_pause(self):
        V = levels((100, -80), (200, -20), (15, -80), (200, -20), (100, -80))
        H = levels((615, -90))
        self.assertEqual(voice.stretches(V, H, -40, -40, -60), [[100, 514, True]])
        V = levels((100, -80), (200, -20), (25, -80), (200, -20), (100, -80))
        H = levels((625, -90))
        self.assertEqual(len(voice.stretches(V, H, -40, -40, -60)), 2)

    def test_weak_sound_is_not_the_voice(self):
        V = levels((100, -80), (200, -20), (100, -80))
        H = levels((300, -90), (50, -50), (50, -90))  # above 4 kHz only, 30 dB under the -20 dB voice
        self.assertEqual(voice.stretches(V, H, -40, -60, -40), [[100, 299, True]])
        # a high-band edge of a voiced stretch as loud as speech is kept: a fricative ending the word
        H = levels((300, -90), (50, -30), (50, -90))
        self.assertEqual(voice.stretches(V, H, -40, -60, -40), [[100, 349, True]])

    def test_which_word_a_stretch_belongs_to(self):
        at = voice.at

        def k(t):  # the window whose middle is at t
            return round((t - at(0)) * 1000)

        st = [[k(0.5), k(0.9), True], [k(1.0), k(1.05), True], [k(1.1), k(1.4), True], [k(1.5), k(1.7), False]]
        spans = [(0.3, 0.88), (0.95, 1.4)]
        # word 0 holds the first (its end); the second lies mostly inside word 1's span: its start; the third holds
        # word 1's end; the fourth, above 4 kHz only and 0.1 s after the third, is word 1's final fricative
        self.assertEqual(voice.owners(st, spans), {0: [0], 1: [1], 2: [1], 3: [1]})
        spans = [(0.3, 0.88), (1.08, 1.4)]  # the second stretch now lies in the gap: no word's
        self.assertEqual(voice.owners(st, spans), {0: [0], 2: [1], 3: [1]})
        st[3] = [k(1.65), k(1.8), False]  # 0.25 s after the stretch before: past a stop closure, no word's
        self.assertEqual(voice.owners(st, spans), {0: [0], 2: [1]})


if __name__ == "__main__":
    unittest.main()
