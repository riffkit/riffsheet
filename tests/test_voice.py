"""Speech times measured on the sound (voice.py).

A speech-like sound is drawn sample by sample (tests/clips.py speech_samples), so every word's onset and offset is
known; its transcript carries a recognizer's biases: starts pushed back into the silence before them, a word's
trailing sibilant left out, a word boundary placed early. The measured edges must land on the drawn ones; a breath
must not stretch a word, a sound the transcript has no word for must be listed, not given to a word, a stop's
closure inside a word must not split it, and a sound that runs on into the voice (music, a click) must not move an
edge further than a recognizer errs. Where a sound stays up under the voice (a held chord, a room's noise, a beat), the
edges must still land on the drawn ones where the voice stands out of it, and keep the recognizer's times, marked,
only where it does not: where a beat touches a word, and everywhere under a sound as loud as the voice.
"""

import json
import os
import re
import sys
import unittest

from tests import clips
from tests.clips import CLIPS, cs, ok, read

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
from riffsheet_lib import report, voice  # noqa: E402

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

# a line sung on over a held chord, with no pause between its words: the chord alone before and after the voice says
# that a sound stays up under it, and the line's start and end stand out of the chord
SUNG = [("voiced", 0.40, 1.40, -20, 220), ("voiced", 1.40, 2.40, -20, 247), ("voiced", 2.40, 3.40, -20, 262)]
SUNG_WORDS = [("Oh, la la.", [("Oh,", 0.30, 1.36), ("la", 1.36, 2.30), ("la.", 2.30, 3.34)])]
# a voice that fills the track with no pause and nothing under it: no pause shows a sound staying up
NOPAUSE = [("voiced", 0.03, 1.33, -20, 150), ("voiced", 1.33, 2.63, -20, 180), ("voiced", 2.63, 3.97, -20, 160)]
NOPAUSE_WORDS = [("One two three.", [("One", 0.0, 1.30), ("two", 1.30, 2.60), ("three.", 2.60, 3.90)])]
# the speech above with no breath or hum: under it, what an edge is set against is the drawn sound alone
TALK = [PARTS[k] for k in (1, 2, 3, 4, 6, 8)]
# ... with a hi-hat: 30 ms of hiss every 0.25 s, 16 dB under the voice, in the pauses and under the words
HATS = TALK + [("hiss", t / 4, t / 4 + 0.03, -36, None) for t in range(0, 18)]
# over a held chord 16 dB under the voice, a beat every 0.5 s: 40 ms of a 110 Hz tone 6 dB under the voice. A beat
# lies in each pause, under two and four., and touches One's end, three's start and four.'s end (5 ms from the voice)
PULSE = [
    ("voiced", 0.50, 0.90, -20, 140),
    ("voiced", 1.62, 2.02, -20, 160),
    ("voiced", 2.95, 3.30, -20, 150),
    ("voiced", 3.62, 4.40, -20, 130),
] + [("voiced", 0.405 + k / 2, 0.445 + k / 2, -26, 110) for k in range(10)]
PULSE_WORDS = [
    ("One two three four.", [("One", 0.48, 0.88), ("two", 1.58, 2.0), ("three", 2.88, 3.28), ("four.", 3.58, 4.36)])
]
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
# a voiceover's words over a cook's knocks: 40 ms voiced knocks (110 Hz, as loud as the voice) in the silences the
# recognizer stretches its words over. Milk.: a knock 0.36 s before the voice, the span from 0.40; Oats.: a knock
# 0.30 s after the voice, the span ending in the silence after it; Nuts.: a knock 0.11 s before the voice (as near as
# a stop's closure); Figs.: a knock 0.30 s after the voice that holds the recognizer's end
KNOCKS = [
    ("voiced", 0.60, 0.64, -20, 110),  # a knock
    ("voiced", 1.00, 1.40, -20, 150),  # Milk.
    ("voiced", 2.00, 2.40, -20, 150),  # Oats.
    ("voiced", 2.70, 2.74, -20, 110),  # a knock
    ("voiced", 3.85, 3.89, -20, 110),  # a knock
    ("voiced", 4.00, 4.40, -20, 150),  # Nuts.
    ("voiced", 5.00, 5.40, -20, 150),  # Figs.
    ("voiced", 5.70, 5.74, -20, 110),  # a knock
]
KNOCKS_WORDS = [
    ("Milk.", [("Milk.", 0.40, 1.38)]),
    ("Oats.", [("Oats.", 1.98, 3.00)]),
    ("Nuts.", [("Nuts.", 3.60, 4.38)]),
    ("Figs.", [("Figs.", 4.98, 5.72)]),
]
# a voiced sound no word holds 0.07 s after One.'s voice (its own last syllable, a breath or a laugh can lie there),
# an unvoiced hiss of 0.08 s no word holds 0.12 s before Two.'s, and an unvoiced tick of 0.03 s 0.07 s after Two.'s
# (too short to be a fricative)
TAIL = [
    ("voiced", 0.50, 0.90, -20, 150),  # One.
    ("voiced", 0.97, 1.12, -26, 120),  # no word
    ("hiss", 1.50, 1.58, -30, None),  # no word
    ("voiced", 1.70, 2.10, -20, 160),  # Two.
    ("hiss", 2.17, 2.20, -30, None),  # a tick
]
TAIL_WORDS = [("One.", [("One.", 0.45, 0.88)]), ("Two.", [("Two.", 1.65, 2.08)])]
# a music bed whose level changes at the voice's edges, under TALK: the voice's own spans (TALK_SPANS)
TALK_SPANS = [(0.50, 1.30), (1.80, 2.30), (2.90, 3.40), (3.70, 4.10)]


def ducked(t):
    """A chord at -30 in the pauses, ducked to -42 from 20 ms before the voice to 50 ms after it (as a voice-over's
    sidechain does)."""
    return -42 if any(a - 0.02 <= t < b + 0.05 for a, b in TALK_SPANS) else -30


def cut_after(t):
    """A chord 14 dB under the voice, cut 0.06 s after the last word's voice stops (faded out over its last 5 ms, as an
    edit's cut is, so it does not click)."""
    return -34 if t < 4.155 else -34 - 60 * (t - 4.155) / 0.005 if t < 4.16 else None


def swells(t):
    """A chord at -36 that swells to -26 from 0.38 s (0.12 s before Hello) to 0.70 s, and from 3.90 s to 4.25 s (0.15 s
    past now.'s end)."""
    return -26 if 0.38 <= t < 0.70 or 3.90 <= t < 4.25 else -36


SCANNED = {}
NAMES = (
    "speech",
    "speech_bed",
    "sung_bed",
    "nopause",
    "hats",
    "wide",
    "room15",
    "room25",
    "hiss15",
    "pulse",
    "loud_bed",
    "ducked",
    "bed_cut",
    "swells",
    "pulse39",
    "pulse40",
    "knocks",
    "tail",
)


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
    clips.speech_clip("room15", TALK, DUR, SEGMENTS, room_db=-35)  # a room's noise 15 dB under the voice
    clips.speech_clip("room25", TALK, DUR, SEGMENTS, room_db=-45)  # ... and 25 dB under it
    clips.speech_clip("hiss15", TALK, DUR, SEGMENTS, floor_db=-35)  # white: it fills the band above 4 kHz too
    clips.speech_clip("pulse", PULSE, 5.2, PULSE_WORDS, bed_db=-36)
    clips.speech_clip("loud_bed", TALK, DUR, SEGMENTS, room_db=-17)  # as loud as the voice between 100 Hz and 4 kHz
    clips.speech_clip("ducked", TALK, DUR, SEGMENTS, bed_db=ducked)
    clips.speech_clip("bed_cut", TALK, DUR, SEGMENTS, bed_db=cut_after)
    clips.speech_clip("swells", TALK, DUR, SEGMENTS, bed_db=swells)
    # the beat over a chord 19 and 20 dB under the voice: every pause's quietest 20 ms lies about half a dB over the
    # line 20 dB under the speech, or under it
    clips.speech_clip("pulse39", PULSE, 5.2, PULSE_WORDS, bed_db=-39)
    clips.speech_clip("pulse40", PULSE, 5.2, PULSE_WORDS, bed_db=-40)
    clips.speech_clip("knocks", KNOCKS, 6.2, KNOCKS_WORDS)
    clips.speech_clip("tail", TAIL, 2.6, TAIL_WORDS)
    for name in NAMES:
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
        # "there." follows "Hello" with no quiet between them: its start is the recognizer's and marked so; every other
        # start was measured on the voice
        self.assertRegex(r.stdout, r" 0:Hello@0\.\d\d 1:there\.@~0\.\d\d\n")
        self.assertEqual(r.stdout.count("@~"), 1)


def assert_drawn(test, ix, drawn=DRAWN, tol=TOL):
    """Each drawn edge measured on the sound, within tol."""
    w = {x["word"]: x for x in ix["_words"]}
    for word, a, b in drawn:
        for side, t in (("start", a), ("end", b)):
            if t is not None:
                test.assertAlmostEqual(w[word][side], t, delta=tol, msg=(word, side))
                test.assertEqual(w[word]["by"][0 if side == "start" else 1], "sound", (word, side))


class UnderABed(unittest.TestCase):
    """The same speech over a held chord 13 dB under it: the chord stays up in every pause, so each edge is set against
    what lies in the pause beyond it. The voice stands out of the chord, and of the hum before now., at every edge but
    one, and each of those lands on the drawn one; the breath before Again, as loud as speech, reaches within 3 dB of
    Again's onset, so that start keeps the recognizer's time, marked."""

    def test_the_edges_stand_out_of_the_chord(self):
        ix = index("speech_bed")
        self.assertEqual(ix["audio"]["under_voice"]["verdict"], "something_continues")
        self.assertTrue(ix["voice"]["bed_under_voice"])
        assert_drawn(self, ix, [x if x[0] != "Again" else ("Again", None, 3.40) for x in DRAWN])
        again = next(w for w in ix["_words"] if w["word"] == "Again")
        self.assertEqual((again["start"], again["by"][0]), (2.6, "bed"))
        summary = read(os.path.join(SCANNED["speech_bed"], "summary.txt"))
        self.assertIn("speech times measured on the sound", summary)
        self.assertIn("Edges of the lines' first and last words: 5 of 6 measured; 1 the recognizer's", summary)
        self.assertIn(
            "a sound stays up under the voice (its quietest 20 ms within 20 dB of the speech and above -50 dBFS) in 3 "
            "of 3 pause(s) between the words, so it lies under the words too: an edge measured on the sound stands "
            "only where the voice stands out of it",
            summary,
        )
        r = cs("build", SCANNED["speech_bed"])
        ok(self, r)
        self.assertRegex(r.stdout, r"\n L1 1\.[78]\d\d–2\.[23]\d\d s  2:Yes\.@1\.[78]\d\n")

    def test_with_two_pauses_the_line_stands_out_of_the_chord_before_and_after_it(self):
        # the chord alone before and after the voice: two pauses, too few for UNDER THE VOICE's verdict, both up
        ix = index("sung_bed")
        self.assertEqual(ix["audio"]["under_voice"]["verdict"], "too_few_pauses")
        self.assertTrue(ix["voice"]["bed_under_voice"])
        self.assertEqual(ix["voice"]["bed_in"], [2, 2])
        w = ix["_words"]
        self.assertEqual((w[0]["by"][0], w[-1]["by"][1]), ("sound", "sound"))
        self.assertAlmostEqual(w[0]["start"], 0.40, delta=TOL)
        self.assertAlmostEqual(w[-1]["end"], 3.40, delta=TOL)
        summary = read(os.path.join(SCANNED["sung_bed"], "summary.txt"))
        self.assertIn(
            "a sound stays up under the voice (its quietest 20 ms within 20 dB of the speech and above -50 dBFS) in 2 "
            "of 2 pause(s) between the words",
            summary,
        )


class RoomNoise(unittest.TestCase):
    """A room's noise (pink: most of it low) 15 dB under the voice stays up in every pause; 25 dB under it, it does
    not. White hiss 15 dB under the voice fills the band above 4 kHz as loud as a fricative's onset. Either way the
    voice stands out at every edge, and every edge lands on the drawn one."""

    def test_15_db_under_the_voice(self):
        ix = index("room15")
        self.assertTrue(ix["voice"]["bed_under_voice"])
        assert_drawn(self, ix)

    def test_25_db_under_the_voice(self):
        ix = index("room25")
        self.assertFalse(ix["voice"]["bed_under_voice"])
        assert_drawn(self, ix)

    def test_white_hiss_15_db_under_the_voice(self):
        # the high band's threshold lies at least 7 dB over its floor: the hiss's 10 ms windows rise up to about 4 dB
        # over it there, and a fricative stands out 3 dB over that
        ix = index("hiss15")
        vr = ix["voice"]
        self.assertAlmostEqual(vr["threshold_db"]["high"], vr["floor_db"]["high"] + 7, delta=0.11)
        assert_drawn(self, ix)
        self.assertEqual(vr["no_word"], [])


class Beat(unittest.TestCase):
    """A beat over a held chord: where a beat touches a word, the edge is the beat's as much as the voice's, and the
    loudest of the pause beyond it is a beat too, so the voice does not stand out there: the recognizer's time is kept
    and marked. Every other edge stands out of the beats and the chord and lands on the drawn one; a beat in a pause is
    listed as sound no word holds."""

    @classmethod
    def setUpClass(cls):
        cls.ix = index("pulse")
        cls.w = {x["word"]: x for x in cls.ix["_words"]}

    def test_an_edge_a_beat_touches_keeps_the_recognizer_time(self):
        for word, side, rec in (("One", "end", 0.88), ("three", "start", 2.88), ("four.", "end", 4.36)):
            x = self.w[word]
            self.assertEqual((x[side], x["by"][0 if side == "start" else 1]), (rec, "bed"), (word, side))

    def test_every_other_edge_stands_out(self):
        assert_drawn(
            self, self.ix, [("One", 0.50, None), ("two", 1.62, 2.02), ("three", None, 3.30), ("four.", 3.62, None)]
        )

    def test_a_beat_in_a_pause_is_listed(self):
        beats = [(a, b) for a, b, k in self.ix["voice"]["no_word"] if k == "voiced"]
        for t in (0.405, 1.405, 2.405, 3.405, 4.905):
            self.assertTrue(any(abs(a - t) <= TOL and abs(b - t - 0.04) <= TOL for a, b in beats), (t, beats))

    def test_the_summary_and_the_build_sheet_mark_them(self):
        summary = read(os.path.join(SCANNED["pulse"], "summary.txt"))
        self.assertIn("1 the recognizer's (the voice does not stand out of the sound under it there)", summary)
        r = cs("build", SCANNED["pulse"])
        ok(self, r)
        self.assertRegex(
            r.stdout,
            r" L0 0\.\d\d\d–~4\.360 \(sound 4\.4\d\d\) s  \[no word 0\.4\d–0\.4\d\] 0:One@0\.\d\d .*"
            r"2:three@~2\.88 \(sound 2\.9\d\) ",
        )
        # the time the sound gives such an edge bounds nothing where the sound stays up: both legends say so
        self.assertIn(
            "where only a sound under the voice kept it (where a sound stays up, the voice can lie further in than T)",
            r.stdout,
        )
        self.assertIn(
            "where only a sound under the voice kept it (where a sound stays up, the voice can lie further in than "
            "that time)",
            "\n".join(report.lines_table([])),
        )

    def test_each_edge_kept_for_the_sound_under_the_voice_is_listed_with_the_time_the_sound_gives_it(self):
        # the time each edge had before it was set against the sound under the voice: the beat's edge (the beat 5 ms
        # from the voice joins it), which the summary and the build sheet print beside the recognizer's time
        kept = {(self.ix["_words"][i]["word"], side): t for i, side, t in self.ix["voice"]["bed_kept"]}
        self.assertEqual(set(kept), {("One", "end"), ("three", "start"), ("four.", "end")})
        for edge, t in ((("One", "end"), 0.945), (("three", "start"), 2.905), (("four.", "end"), 4.445)):
            self.assertAlmostEqual(kept[edge], t, delta=TOL, msg=edge)
        self.assertNotIn("bed_unsettled", self.ix["voice"])
        summary = read(os.path.join(SCANNED["pulse"], "summary.txt"))
        self.assertIn(
            "edges kept from the recognizer for the sound under the voice, each with the time the sound gives it, "
            "which bounds nothing: the sound stays up under the voice there, so the voice can lie further in than that "
            f"time (where one matters, judge it on frames): One end {kept[('One', 'end')]:.3f} s (~0.880), three start "
            f"{kept[('three', 'start')]:.3f} s (~2.880), four. end {kept[('four.', 'end')]:.3f} s (~4.360)\n",
            summary,
        )


class BeatNearTheLine(unittest.TestCase):
    """The beat over a chord 19 dB and 20 dB under the voice: the chord's quietest 20 ms in every pause lies about half
    a dB over the line 20 dB under the speech, then under it, so whether a sound stays up turns on a hair. Both are
    unsettled, and come out the same: the three edges a beat touches keep the recognizer's times, marked, each listed
    with the time the sound gives it (the beat's), and every other edge is measured. Before, the edges by a beat took
    the beat's times when the chord lay 20 dB under the voice and the recognizer's when it lay 19 dB under."""

    def test_a_hair_either_side_of_the_line_moves_nothing(self):
        ix = {name: index(name) for name in ("pulse39", "pulse40")}
        self.assertEqual([u["stay_up"] for u in ix["pulse39"]["voice"]["under_voice"]], [5, 5])
        self.assertEqual([u["stay_up"] for u in ix["pulse40"]["voice"]["under_voice"]], [0, 0])
        for name, x in ix.items():
            un = x["voice"]["bed_unsettled"]
            self.assertEqual(un["near"], [5, 5], name)
            w = {y["word"]: y for y in x["_words"]}
            for word, side, rec in (("One", "end", 0.88), ("three", "start", 2.88), ("four.", "end", 4.36)):
                self.assertEqual((w[word][side], w[word]["by"][0 if side == "start" else 1]), (rec, "bed"), name)
            listed = {(x["_words"][i]["word"], side): t for i, side, t in un["edges"]}
            self.assertEqual(set(listed), {("One", "end"), ("three", "start"), ("four.", "end")}, name)
            self.assertAlmostEqual(listed[("One", "end")], 0.945, delta=TOL)
            self.assertAlmostEqual(listed[("three", "start")], 2.905, delta=TOL)
            assert_drawn(
                self, x, [("One", 0.50, None), ("two", 1.62, 2.02), ("three", None, 3.30), ("four.", 3.62, None)]
            )
            summary = read(os.path.join(SCANNED[name], "summary.txt"))
            self.assertIn("UNSETTLED whether a sound stays up under the voice", summary)
            self.assertIn(
                "edges kept from the recognizer only because of it, each with the time the sound gives it", summary
            )
            # listed once, as unsettled; the build sheet prints the time the sound gives each from that list
            self.assertNotIn("bed_kept", x["voice"], name)
            r = cs("build", SCANNED[name])
            ok(self, r)
            self.assertRegex(
                r.stdout, r" L0 0\.\d\d\d–~4\.360 \(sound 4\.4\d\d\) s .*2:three@~2\.88 \(sound 2\.9\d\) ", name
            )
        a, b = (ix[n]["_words"] for n in ("pulse39", "pulse40"))
        self.assertEqual([(y["start"], y["end"], y["by"]) for y in a], [(y["start"], y["end"], y["by"]) for y in b])


class LoudBed(unittest.TestCase):
    """A room's noise as loud as the voice between 100 Hz and 4 kHz: the voice stands out of it at no edge, and every
    edge keeps the recognizer's time, marked."""

    def test_no_edge_is_measured(self):
        ix = index("loud_bed")
        self.assertTrue(ix["voice"]["bed_under_voice"])
        for w in ix["_words"]:
            self.assertEqual((w["start"], w["end"]), tuple(w["rec"]), w["word"])
            self.assertNotIn("sound", w["by"], w["word"])
        r = cs("build", SCANNED["loud_bed"])
        ok(self, r)
        self.assertRegex(
            r.stdout, r" L1 ~1\.400 \(sound 1\.\d+\)–~2\.060 \(sound 2\.\d+\) s  2:Yes\.@~1\.40 \(sound 1\.\d\d\)\n"
        )


class BedChangesAtTheEdge(unittest.TestCase):
    """Music whose level changes right at the voice's edge: inside the edge the sound under the voice is not what lies
    beyond it. Where the bed falls beyond the edge (ducked under the voice and back up in the pause, or cut after the
    voice), the sound inside the edge is the bed at the level it holds in the pauses, and the voice does not stand out
    of that: the edge keeps the recognizer's time, marked, and no edge is left unmarked off the drawn one. Where the
    bed swells right at the edge, over its level in the pauses and over the pause beyond, level cannot tell it from the
    voice, and the swell is taken as the edge (a limit the docs state)."""

    def assert_no_unmarked_edge_off(self, ix):
        drawn = {(w, "start"): a for w, a, _ in DRAWN} | {(w, "end"): b for w, _, b in DRAWN}
        for w in ix["_words"]:
            for i, side in enumerate(("start", "end")):
                t = drawn.get((w["word"], side))
                if t is not None and w["by"][i] == "sound":
                    self.assertAlmostEqual(w[side], t, delta=TOL, msg=(w["word"], side))

    def test_a_bed_ducked_under_the_voice(self):
        ix = index("ducked")
        self.assertTrue(ix["voice"]["bed_under_voice"])
        self.assert_no_unmarked_edge_off(ix)
        w = {x["word"]: x for x in ix["_words"]}
        for word in ("Yes.", "now."):  # the bed's rise in the pause before them would start them 0.24-0.45 s early
            self.assertEqual((w[word]["start"], w[word]["by"][0]), (w[word]["rec"][0], "bed"), word)
        self.assertAlmostEqual(ix["voice"]["bed_level_db"]["voice"], -30, delta=1)

    def test_a_bed_cut_after_the_voice(self):
        ix = index("bed_cut")
        self.assertTrue(ix["voice"]["bed_under_voice"])
        self.assert_no_unmarked_edge_off(ix)
        now = ix["_words"][-1]
        self.assertEqual((now["end"], now["by"][1]), (4.06, "bed"))  # the cut, at 4.16, would end it

    def test_a_swell_right_at_an_edge_is_taken_for_the_voice(self):
        w = {x["word"]: x for x in index("swells")["_words"]}
        self.assertEqual((w["Hello"]["by"][0], w["now."]["by"][1]), ("sound", "sound"))
        self.assertAlmostEqual(w["Hello"]["start"], 0.38, delta=TOL)
        self.assertAlmostEqual(w["now."]["end"], 4.25, delta=TOL)


class UnsettledLineEdges(unittest.TestCase):
    """`build` lists under TO DO, for a line with no `time`, a start or end kept `~` for a sound it can be settled by (a
    sound runs on into it, a sound stays up under the voice there or may, or a quiet parts it from the rest of its
    word) and a voiced sound no word holds, 0.05 s or longer, within 0.2 s past the line's end or before its start; a
    line given its `time` is not listed, and neither is a beat or a tick too short to be a syllable, or an unvoiced
    sound."""

    def todo(self, name, lines):
        """The TO DO lines build prints for the readings' lines, those about a spoken line's edges."""
        R = os.path.join(clips.WORK, f"edges {name}.json")
        with open(R, "w", encoding="utf-8") as f:
            json.dump({"lines": lines, "language": "en"}, f)
        r = cs("build", SCANNED[name], "--readings", R, "--out", os.path.join(clips.WORK, f"edges {name} out"))
        ok(self, r)
        todo = r.stdout.split("\nTO DO (")[1].split("\n")[1:] if "\nTO DO (" in r.stdout else []
        return [t[4:] for t in todo if t.startswith("  - vs") and "give the line its `time`" in t]

    def test_a_sound_that_runs_on_into_an_edge(self):
        # music from the track's start runs into Hello. and on from under Bag. to the track's end; a voice no word
        # holds lies right after the second Yes. and 0.09 s before Bag.
        ix = index("wide")
        runs = {(i, side): (a, b) for i, side, a, b in ix["voice"]["runs_on"]}
        (nw,) = ix["voice"]["no_word"]
        self.assertAlmostEqual(nw[0], 8.20, delta=TOL_WIDE)
        self.assertAlmostEqual(nw[1], 8.30, delta=TOL_WIDE)
        w = ix["_words"]
        lines = [{"words": f"{k}-{k}"} for k in (0, 1)] + [{"words": "2-3"}, {"words": "4-5"}]
        lines += [{"words": f"{k}-{k}"} for k in (6, 7, 8)] + [
            {"words": "9-10"},
            {"words": "11-11"},
            {"words": "12-12"},
        ]
        got = self.todo("wide", lines)
        end = ": settle where the voice starts or ends there on frames or with the sound times; where the voice's edge "
        end += "lies elsewhere than the printed one, give the line its `time` (references/METHOD.md, section 5, rule "
        end += "1). The line stays listed until it has a `time`; where the printed edge stands, nothing more is needed"
        a, b = runs[(0, "start")]
        c, d = runs[(12, "end")]
        self.assertEqual(
            got,
            [
                f"vs1: its start ~0.260 s is the recognizer's (a sound runs on {a:.3f}–{b:.3f} s into it)" + end,
                f"vs9: a voiced sound no word holds, {nw[0]:.3f}–{nw[1]:.3f} s, starts {nw[0] - w[11]['end']:.3f} s "
                f"after its end ({w[11]['end']:.3f} s): it can be the line's last syllable or consonant, or a breath, "
                "a laugh or a click" + end,
                f"vs10: its end ~8.680 s is the recognizer's (a sound runs on out of it, {c:.3f}–{d:.3f} s); a voiced "
                f"sound no word holds, {nw[0]:.3f}–{nw[1]:.3f} s, ends {w[12]['start'] - nw[1]:.3f} s before its "
                f"start ({w[12]['start']:.3f} s): it can be the line's first syllable or consonant, or a breath, a "
                "laugh or a click" + end,
            ],
        )
        self.assertEqual((a, round(w[12]["start"] - nw[1], 2)), (0.0, 0.09))
        # each line given its time: nothing left
        for ln in lines:
            ln["time"] = [0.3, 9.4]
        self.assertEqual(self.todo("wide", [lines[0], lines[8], lines[9]]), [])

    def test_an_edge_kept_for_a_sound_under_the_voice(self):
        # four.'s end is the recognizer's (a beat touches it under a chord): the line prints the time the sound gives
        # it; the beats in the pauses (0.04 s) are too short to be a syllable, and One's end is inside the line
        (kept,) = [t for i, side, t in index("pulse")["voice"]["bed_kept"] if (i, side) == (3, "end")]
        got = self.todo("pulse", [{"words": "0-3"}])
        self.assertEqual(len(got), 1, got)
        self.assertTrue(
            got[0].startswith(
                f"vs1: its end ~4.360 s is the recognizer's (sound {kept:.3f} s; a sound stays up under the voice "
                "there, so the voice can lie further in): settle"
            ),
            got,
        )
        self.assertEqual(self.todo("pulse", [{"words": "0-3", "time": [0.5, 4.4]}]), [])

    def test_an_edge_kept_where_whether_a_sound_stays_up_is_unsettled(self):
        # the chord 19 and 20 dB under the voice: whether it stays up is unsettled (in 5 of 5 pauses, then 0 of 5), so
        # the line says so, and that the time the sound gives the edge holds if nothing lies under the voice there
        for name in ("pulse39", "pulse40"):
            (kept,) = [t for i, side, t in index(name)["voice"]["bed_unsettled"]["edges"] if (i, side) == (3, "end")]
            got = self.todo(name, [{"words": "0-3"}])
            self.assertEqual(len(got), 1, got)
            self.assertTrue(
                got[0].startswith(
                    f"vs1: its end ~4.360 s is the recognizer's (sound {kept:.3f} s, which holds if nothing lies under "
                    "the voice there; whether a sound stays up under the voice is unsettled, and where one does the "
                    "voice can lie further in): settle"
                ),
                (name, got),
            )

    def test_an_edge_on_a_sound_a_quiet_parts_from_its_word(self):
        # Milk. starts on a knock 0.36 s before its voice; Oats. ends on a knock 0.30 s after it
        got = self.todo("knocks", [{"words": f"{k}-{k}"} for k in range(4)])
        self.assertEqual([g.split(":")[0] for g in got], ["vs1", "vs2", "vs4"])
        self.assertRegex(
            got[0],
            r"^vs1: its start ~0\.\d{3} s stands on a sound a quiet of 0\.2 s or more parts from the rest of the word "
            r"\(sounds 0\.\d{3}–0\.\d{3}, 0\.9\d\d–1\.4\d\d s\): settle",
        )

    def test_a_voiced_sound_right_after_the_line(self):
        ix = index("tail")
        one, two = ix["_words"]
        tail, hiss, tick = ix["voice"]["no_word"]
        for got, want in (
            (one["end"], 0.90),
            (tail[0], 0.97),
            (tail[1], 1.12),
            (hiss[0], 1.50),
            (hiss[1], 1.58),
            (two["start"], 1.70),
            (tick[0], 2.17),
            (tick[1], 2.20),
        ):
            self.assertAlmostEqual(got, want, delta=TOL)
        self.assertEqual((tail[2], hiss[2], tick[2]), ("voiced", "unvoiced", "unvoiced"))
        self.assertEqual(two["by"], ["sound", "sound"])
        got = self.todo("tail", [{"words": "0-0"}, {"words": "1-1"}])
        gap = tail[0] - one["end"]
        self.assertAlmostEqual(gap, 0.07, delta=2 * TOL)
        # nothing for Two.: the hiss before it is unvoiced (0.08 s long, ending 0.12 s before its start), and the tick
        # after it unvoiced and 0.03 s long
        self.assertEqual(len(got), 1, got)
        self.assertTrue(
            got[0].startswith(
                f"vs1: a voiced sound no word holds, {tail[0]:.3f}–{tail[1]:.3f} s, starts {gap:.3f} s after its end "
                f"({one['end']:.3f} s): "
            ),
            got,
        )
        self.assertEqual(self.todo("tail", [{"words": "0-0", "time": [0.5, 1.12]}, {"words": "1-1"}]), [])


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


class Knocks(unittest.TestCase):
    """A voiceover's words over a cook's knocks in the silences the recognizer stretches the words over (KNOCKS). A
    knock the word's span holds is the word's by the voiced-span rule, so it is still the word's start or end, as in
    0.4.0; where a quiet of 0.2 s or more (longer than any inside one word) parts it from the stretch holding the
    word's end, the edge on it is marked `parted` and every sound the word holds is listed. A knock 0.11 s from the
    voice, as near as a stop's closure, is the word's sound, unmarked."""

    @classmethod
    def setUpClass(cls):
        cls.ix = index("knocks")
        cls.w = {x["word"]: x for x in cls.ix["_words"]}

    def edge(self, word, side):
        w = self.w[word]
        return w[side], w["by"][0 if side == "start" else 1]

    def test_the_times_stay_and_the_far_edges_are_marked(self):
        for word, side, t, by in (
            ("Milk.", "start", 0.60, "parted"),  # the knock 0.36 s before the voice, the span from 0.40
            ("Milk.", "end", 1.40, "sound"),
            ("Oats.", "start", 2.00, "sound"),
            ("Oats.", "end", 2.74, "parted"),  # the knock 0.30 s after the voice, the span to 3.00 past it
            ("Nuts.", "start", 3.85, "sound"),  # the knock 0.11 s before the voice: as near as a closure
            ("Nuts.", "end", 4.40, "sound"),
            # the knock after the voice holds the recognizer's end: its stretch is the word's, so the voice's start
            # is the edge marked and the knock's end stands
            ("Figs.", "start", 5.00, "parted"),
            ("Figs.", "end", 5.74, "sound"),
        ):
            got, how = self.edge(word, side)
            self.assertAlmostEqual(got, t, delta=TOL, msg=(word, side))
            self.assertEqual(how, by, (word, side))

    def test_each_marked_edge_lists_the_words_sounds(self):
        parted = self.ix["voice"]["parted"]
        self.assertEqual([(i, side) for i, side, _ in parted], [(0, "start"), (1, "end"), (3, "start")])
        drawn = {0: [(0.60, 0.64), (1.00, 1.40)], 1: [(2.00, 2.40), (2.70, 2.74)], 3: [(5.00, 5.40), (5.70, 5.74)]}
        for i, _, sounds in parted:
            self.assertEqual([k for _, _, k in sounds], ["voiced", "voiced"])
            for (a, b, _), (x, y) in zip(sounds, drawn[i]):
                self.assertAlmostEqual(a, x, delta=TOL)
                self.assertAlmostEqual(b, y, delta=TOL)
        self.assertEqual(self.ix["voice"]["no_word"], [])

    def test_the_summary_and_the_build_sheet_say_so(self):
        summary = read(os.path.join(SCANNED["knocks"], "summary.txt"))
        self.assertIn(
            "Edges of the lines' first and last words: 5 of 8 measured; 3 on a sound a quiet of 0.2 s or more parts "
            "from the rest of the word\n",
            summary,
        )
        s0 = self.ix["voice"]["parted"][0][2]
        self.assertIn(
            "edges on a sound that a quiet of 0.2 s or more (longer than any inside one word) parts from the rest of "
            "the word: only the recognizer's span gives the word that sound, which can be a knock, a tap, a note or "
            "the end of the word before rather than its voice (look on frames; its voice is one of the word's "
            "sounds): Milk. start "
            f"{s0[0][0]:.3f} s (its sounds {s0[0][0]:.3f}–{s0[0][1]:.3f} s voiced, {s0[1][0]:.3f}–{s0[1][1]:.3f} s "
            "voiced), Oats. end",
            summary,
        )
        r = cs("build", SCANNED["knocks"])
        ok(self, r)
        self.assertRegex(
            r.stdout, r"\n L0 ~0\.5\d\d \(sounds 0\.5\d\d–0\.6\d\d, 0\.99\d–1\.4\d\d\)–1\.4\d\d s  0:Milk\.@~0\.60 "
        )
        self.assertRegex(
            r.stdout, r"\n L1 1\.99\d–~2\.7\d\d \(sounds 1\.99\d–2\.4\d\d, 2\.69\d–2\.7\d\d\) s  1:Oats\.@2\.00\n"
        )
        self.assertRegex(r.stdout, r"\n L2 3\.8\d\d–4\.4\d\d s  2:Nuts\.@3\.85\n")

    def test_no_other_drawn_clip_has_a_parted_edge(self):
        # so every other clip's words keep 0.4.0's settling, which the tests above pin
        for name in NAMES:
            if name != "knocks":
                self.assertNotIn("parted", index(name)["voice"], name)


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

    def test_an_edge_stands_where_the_voice_stands_out_on_both_sides_of_it(self):
        # two words' stretches, windows 100-299 and 600-699, thresholds -40, the sound under the voice at -60 in the
        # pauses it stays up in; the pause between them is what lies beyond each edge, from the first window clear of
        # the edge's own (10 windows) out to the last clear of the other word
        st = [[100, 299, (100, 299)], [600, 699, (600, 699)]]
        own, thr, bed = {0: [0], 1: [1]}, {"voice": -40, "high": -40}, {"voice": -60, "high": -90}
        quiet_high = levels((700, -90))

        def edges(V, s=st, H=quiet_high, bed=bed):
            return [voice.stands_out(V, H, thr, bed, s, own, q, side, 700) for q, side in ((0, "end"), (1, "start"))]

        self.assertEqual(voice.pause_beyond(st, own, 299, "end", 700), (309, 590))
        self.assertEqual(voice.pause_beyond(st, own, 600, "start", 700), (309, 590))
        quiet = levels((100, -50), (200, -20), (300, -50), (100, -20))
        self.assertEqual(edges(quiet), [True, True])
        # a sound no word holds in the pause, 2 dB under the voice: the voice holds less power than it at the edges
        loud = levels((100, -50), (200, -20), (100, -50), (30, -22), (170, -50), (100, -20))
        self.assertEqual(edges(loud), [False, False])
        # the same sound 5 dB under the voice: the voice stands out of it by more than 3 dB
        self.assertEqual(
            edges(levels((100, -50), (200, -20), (100, -50), (30, -25), (170, -50), (100, -20))), [True] * 2
        )
        # with less than a window of pause beyond an edge, the edge is set against the sound under the voice alone
        near = [[100, 299, (100, 299)], [315, 699, (315, 699)]]
        self.assertEqual(edges(levels((100, -50), (200, -20), (15, -21), (385, -20)), near), [True, True])
        self.assertEqual(
            edges(levels((100, -50), (200, -20), (15, -21), (385, -20)), near, bed={"voice": -22, "high": -90}),
            [False, False],
        )
        # inside the edge, the sound under the voice where it stays up in the pauses: a bed at -30 there, ducked to -50
        # in the pause beyond, rises at the edge; the voice inside does not stand out of it, though it does of the pause
        ducked = {"voice": -30, "high": -90}
        self.assertEqual(edges(quiet, bed=ducked), [True, True])  # the voice at -20 stands 10 dB out of the bed
        self.assertEqual(edges(levels((100, -50), (200, -29), (300, -50), (100, -29)), bed=ducked), [False, False])
        # the edge's own window holds the voice under its threshold (a band that does not carry the edge does not
        # vouch for it), so a voice band 10 dB over the pause but under -40 does not make the edge stand out
        self.assertEqual(edges(levels((100, -60), (200, -41), (300, -60), (100, -41))), [False, False])
        # either band may vouch: a fricative ending the first word, 30 dB over the high band's sound under the voice
        fric = levels((295, -90), (10, -30), (395, -90))
        voice_under = levels((100, -60), (200, -41), (400, -60))
        self.assertEqual(edges(voice_under, H=fric, bed={"voice": -60, "high": -90}), [True, False])


class Levels:
    """A band's 10 ms windows every 1 ms as settle reads a Track: window k's level is levels[k]."""

    def __init__(self, levels, step):
        self.L, self.STEP = levels, step
        self.n = (len(levels) - 1) * step + 10 * step

    def level(self, a, b):
        return self.L[a // self.STEP]


class BedNearItsLine(unittest.TestCase):
    """Whether a sound stays up under the voice is counted over the pauses, and the count can turn on one pause lying
    a hair over or under its line. Drawn on levels: eight words at -10 dB (the speech level) and nine pauses (a
    lead-in, seven between the words, a tail): in four a bed stays up 5 dB over the line 20 dB under the speech, in
    four the track falls 15 dB under it, and the fifth is swept from 4 dB under the line to 4 dB over it in steps of
    0.1 dB, so half the pauses or more (five) stay up as it crosses the line. The bed is low (bass): in the voice band
    it lies at -50 dB in every pause. In the pauses after the first, third and fifth words a beat at -10 dB in the
    voice band starts 40 ms after the word's voice and ends 0.22 s before the next word's, so the voice does not stand
    out of the pause beyond those three ends and the three starts after them: set against a sound under the voice they
    keep the recognizer's times, and with none they are measured. Before the pauses' margins said when the count is
    unsettled, those six edges flipped where the swept pause crossed its line."""

    WORD_S, PAUSE_S = 0.4, 0.3
    UP, DOWN, SWEPT = (1, 3, 6, 8), (0, 2, 5, 7), 4  # pause k lies before word k (pause 8 is the tail)
    BEATS = (1, 3, 5)  # the pause after word k-1 holds a beat

    def settle(self, x):
        V, db, words = [], [], []
        for k in range(9):
            q = -25.0 if k in self.UP else -45.0 if k in self.DOWN else -30.0 + x
            pause = [-50.0] * round(self.PAUSE_S * 1000)
            if k in self.BEATS:
                pause[40:80] = [-10.0] * 40
            V += pause
            db += [q] * round(self.PAUSE_S * 50)
            if k == 8:
                break
            words.append({"word": f"w{k}", "start": len(V) / 1000, "end": len(V) / 1000 + self.WORD_S})
            V += [-10.0] * round(self.WORD_S * 1000)
            db += [-10.0] * round(self.WORD_S * 50)
        H = [-90.0] * len(V)
        times, rec = voice.settle(Levels(V, voice.STEP), Levels(H, voice.HighTrack.STEP), words, db=db)
        return [(round(a, 3), round(b, 3), sa, sb) for a, b, sa, sb in times], rec

    def test_the_count_says_unsettled_near_the_line_and_no_measured_time_is_lost(self):
        runs = {round(x / 10, 1): self.settle(x / 10) for x in range(-40, 41)}
        off, _ = runs[-4.0]
        measured = {(i, side): t for i, (a, b, _, _) in enumerate(off) for side, t in (("start", a), ("end", b))}
        self.assertEqual([b for a, b, sa, sb in off if sb != "sound"], [])  # with no sound under the voice
        for x, (times, rec) in runs.items():
            state = rec.get("bed_unsettled") and "unsettled" or ("yes" if rec["bed_under_voice"] else "no")
            want = "no" if x <= -3 else "yes" if x >= 3 else "unsettled"
            self.assertEqual(state, want, x)
            kept = [(i, side) for i, (_, _, sa, sb) in enumerate(times) for side, by in (("start", sa), ("end", sb))]
            kept = [(i, side) for i, side in kept if times[i][2 if side == "start" else 3] == "bed"]
            # the edges by the beats, set against the sound under the voice, keep the recognizer's times
            beat = [(0, "end"), (1, "start"), (2, "end"), (3, "start"), (4, "end"), (5, "start")]
            self.assertEqual(kept, [] if state == "no" else beat, x)
            if state == "unsettled":
                # each listed with the time the sound gives it, and every other edge as measured with no sound under it
                self.assertEqual(rec["bed_unsettled"]["edges"], [[i, side, measured[(i, side)]] for i, side in kept])
                given = {(i, side): t for i, (a, b, _, _) in enumerate(times) for side, t in (("start", a), ("end", b))}
                given.update({(i, side): t for i, side, t in rec["bed_unsettled"]["edges"]})
                self.assertEqual(given, measured, x)
                self.assertEqual(rec["bed_unsettled"]["nearest_db"][0], round(x, 1), x)
            # settled, each is listed as kept for the sound under the voice with the same time; unsettled, only once,
            # under bed_unsettled
            if state == "yes":
                self.assertEqual(rec["bed_kept"], [[i, side, measured[(i, side)]] for i, side in kept], x)
            else:
                self.assertNotIn("bed_kept", rec, x)
        # the swept pause crossing its line moves nothing: the count is unsettled on both sides of it
        self.assertEqual(runs[-0.1][0], runs[0.0][0])
        self.assertEqual(runs[-0.1][1]["bed_unsettled"]["edges"], runs[0.0][1]["bed_unsettled"]["edges"])
        self.assertEqual(runs[-0.1][1]["under_voice"][0], {"pauses": 9, "stay_up": 4})
        self.assertEqual(runs[0.0][1]["under_voice"][0], {"pauses": 9, "stay_up": 5})

    def test_the_sound_measures_hold_the_measured_spans_either_way(self):
        """The sound measures count a moment as under a word where the recognizer's span or the measured one holds it;
        an edge kept from the recognizer only because the count is unsettled is measured where the sound gives it,
        so on either side of the count's line, and with no sound under the voice, the words they set against are the
        same."""

        def held(x):
            times, rec = self.settle(x)
            words = [
                {"word": f"w{k}", "start": round(a, 3), "end": round(b, 3), "rec": [0.3 + 0.7 * k, 0.7 + 0.7 * k]}
                for k, (a, b, _, _) in enumerate(times)
            ]
            return [(w["start"], w["end"]) for w in voice.held_spans(words, rec)]

        off = held(-4.0)
        self.assertEqual(held(-0.1), off)
        self.assertEqual(held(0.0), off)
        self.assertEqual(held(2.9), off)
        self.assertEqual(off[0][1], 0.704)  # w0's measured end, past the recognizer's 0.7
        # settled: a sound stays up, and the edges it keeps from the recognizer are its alone
        self.assertEqual(held(3.0)[0][1], 0.7)

    def test_the_summary_says_so(self):
        times, rec = self.settle(0.5)
        words = [
            {"word": f"w{k}", "seg": k, "start": a, "end": b, "by": [sa, sb]} for k, (a, b, sa, sb) in enumerate(times)
        ]
        lines = [{"i": k, "start": w["start"], "end": w["end"]} for k, w in enumerate(words)]
        L = voice.voice_lines({"voice": rec, "_words": words, "transcript_meta": {"lines": lines}})
        text = "\n".join(L)
        self.assertIn(
            "UNSETTLED whether a sound stays up under the voice: it does where a pause's quietest 20 ms lies within 20 "
            "dB of the speech and above -50 dBFS in half the pauses or more, and it does so in 5 of 9 between the "
            "recognizer's words and 5 of 9 between the measured ones, but 1 and 1 of those pauses lie within 3 dB of "
            "that line (the nearest 0.5 dB over it and 0.5 dB over it)",
            text,
        )
        self.assertIn("The edges are set against the sound as if it stays up: an edge measured on the sound", text)
        e = rec["bed_unsettled"]["edges"]
        self.assertIn(
            "edges kept from the recognizer only because of it, each with the time the sound gives it, which holds if "
            f"nothing lies under the voice there (where one matters, judge it on frames): w0 end {e[0][2]:.3f} s "
            f"(~{words[0]['end']:.3f}), w1 start {e[1][2]:.3f} s (~{words[1]['start']:.3f}), w2 end",
            text,
        )


if __name__ == "__main__":
    unittest.main()
