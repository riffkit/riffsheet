"""Unit tests for the sound measures on hand-made level series (no video, no ffmpeg)."""

import math
import os
import random
import sys
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "riffsheet", "scripts")
)
from riffsheet_lib import audio  # noqa: E402


def series(*parts):
    """100 ms blocks: (seconds, dB) parts in order. Returns (times, db)."""
    times, db = [], []
    for dur, level in parts:
        for _ in range(round(dur / 0.1)):
            times.append(round(len(times) * 0.1, 2))
            db.append(float(level))
    return times, db


def no_speech(t):
    return False


class Levels(unittest.TestCase):
    def test_silences_last_at_least_0_3_s(self):
        times, db = series((1.0, -20), (0.5, -60), (0.5, -20), (0.2, -60), (0.5, -20), (0.4, -60))
        self.assertEqual(audio.silences(times, db), [[1.0, 1.5], [2.7, 3.1]])

    def test_rises_and_drops_on_10_ms_levels(self):
        """band_changes: a climb of 15 dB or more from the quietest 0.1 s before a step to the loudest 0.1 s from it,
        at the step where it climbs most; a slower climb is no event, nor is a smaller one."""
        flat = [-50.0] * 100

        def changes(L, full=None):
            return [(j, sign, round(ch, 1)) for j, sign, ch, _ in audio.band_changes(L, full or L)]

        step = flat[:30] + [-25.0] * 40 + flat[:30]  # a 25 dB step up at block 30 and down at block 70
        self.assertEqual(changes(step), [(30, 1, 25.0), (70, -1, 25.0)])
        # a boom: 22 dB over 0.08 s, steepest at block 41 (+8 dB), then held
        swell = flat[:40] + [-46.0, -38.0, -34.0, -31.0, -30.0, -29.0, -28.5, -28.0] + [-28.0] * 52
        self.assertEqual(changes(swell)[0][:2], (41, 1))
        self.assertGreaterEqual(changes(swell)[0][2], 21.5)
        # a fade-in of 20 dB over 0.5 s climbs 4 dB in any 0.1 s: no event
        fade = flat[:20] + [-50.0 + 0.4 * k for k in range(50)] + [-30.0] * 30
        self.assertEqual(changes(fade), [])
        self.assertEqual(changes(flat[:30] + [-38.0] * 70), [])  # 12 dB: under 15
        # a band 20 dB under the whole track's level at its top holds a hundredth of the power: not counted
        self.assertEqual(changes(step, full=[x + 20 for x in step]), [])
        self.assertEqual(changes(step, full=[x + 9 for x in step])[0][:2], (30, 1))
        # two steps 20 ms apart in one climb are one rise, at the larger step
        two = flat[:30] + [-40.0, -40.0, -25.0] + [-25.0] * 67
        self.assertEqual([c[:2] for c in changes(two) if c[1] == 1], [(32, 1)])

    def test_peak_stands_above_both_sides(self):
        times, db = series((1.0, -30), (0.3, -12), (1.0, -30))
        ev = audio.peaks(times, db, no_speech)
        self.assertEqual(len(ev), 1)
        self.assertEqual(
            (ev[0]["t"], ev[0]["db"], ev[0]["delta_db"]), (1.1, -12.0, 18.0)
        )  # the sides count as no lower than -25
        flat = audio.peaks(*series((2.0, -20)), no_speech)
        self.assertEqual(flat, [])

    def test_level_words_and_energy_segments(self):
        self.assertEqual([audio.level_word(d) for d in (-50, -30, -20, -10)], ["silent", "low", "normal", "high"])
        times, db = series((0.3, -50), (0.2, -10))
        self.assertEqual(
            audio.energy_segments(times, db),
            [
                {"start": 0.0, "end": 0.3, "level": "silent", "rms_db": -50.0},
                {"start": 0.3, "end": 0.5, "level": "high", "rms_db": -10.0},
            ],
        )

    def test_half_second_levels(self):
        times, db = series((0.5, -20), (0.5, -40))
        self.assertEqual(audio.half_second_levels(times, db), [-20, -40])
        self.assertEqual(audio.half_second_levels([], []), [])

    def test_momentary_peaks(self):
        mom = [(k * 0.1, -30.0) for k in range(30)]
        mom[10] = (1.0, -20.0)
        mom[14] = (1.4, -20.0)  # too close to the first
        mom[25] = (2.5, -20.0)
        self.assertEqual(audio.momentary_peaks(mom), [1.0, 2.5])

    def test_speech_test(self):
        speech = audio.speech_test([{"start": 1.0, "end": 1.5}])
        self.assertTrue(speech(0.96) and speech(1.54))
        self.assertFalse(speech(0.9) or speech(1.6))


class LoudnessFacts(unittest.TestCase):
    def test_range_quietest_drops_and_sound_without_words(self):
        times, db = series((1.0, -20), (0.5, -50), (1.0, -20))
        speech = audio.speech_test([{"start": 0.0, "end": 1.0}])
        events = [
            {"t": 1.0, "type": "cliff_drop", "db": -50.0, "delta_db": -30.0, "during_speech": True},
            {"t": 1.5, "type": "cliff_rise", "db": -20.0, "delta_db": 30.0, "during_speech": False},
        ]
        f = audio.loudness_facts(times, db, speech, events)
        self.assertEqual(f["min"], [1.0, -50.0])
        self.assertEqual(f["max"][1], -20.0)
        self.assertIn([1.0, 1.3, -50.0], [q[:3] for q in f["quietest"]])
        self.assertEqual([d[1] for d in f["deepest_drops"]], [-50.0])
        self.assertEqual(f["sound_without_words"], [[1.5, 2.5, -20.0]])
        self.assertEqual(audio.loudness_facts([], [], speech, []), {})


class UnderVoice(unittest.TestCase):
    """pause_verdict on 20 ms levels: words at speech level, quiet stretches at a chosen floor."""

    def levels(self, floor, pauses=4):
        db, words, spans, t = [], [], [], 0.0
        for k in range(pauses + 1):
            words.append({"start": round(t, 2), "end": round(t + 0.5, 2)})
            if k < pauses:
                spans.append((round(t + 0.5, 2), round(t + 1.0, 2)))
            db += [-20.0] * 25 + [float(floor)] * 25
            t += 1.0
        return db, words, spans

    def test_verdicts(self):
        self.assertEqual(audio.pause_verdict(*self.levels(-70))["verdict"], "no_continuous_bed")
        self.assertEqual(audio.pause_verdict(*self.levels(-30))["verdict"], "something_continues")
        self.assertEqual(audio.pause_verdict(*self.levels(-30, pauses=1))["verdict"], "too_few_pauses")
        r = audio.pause_verdict(*self.levels(-42))  # 22 dB under speech: neither near silence nor within 20 dB
        self.assertEqual((r["verdict"], r["silent"], r["continues"]), ("unclear", 0, 0))
        self.assertEqual(r["speech_db"], -20.0)

    def test_the_same_mix_quieter_or_louder(self):
        """The verdicts are set against the speech level alone: the same mix 25 dB quieter or 10 dB louder gets the
        same verdict (a bed 12 dB under a quiet voice still stays up)."""
        for floor in (-70, -32, -42):
            db, words, spans = self.levels(floor)
            want = audio.pause_verdict(db, words, spans)["verdict"]
            for gain in (-25.0, 10.0):
                self.assertEqual(audio.pause_verdict([x + gain for x in db], words, spans)["verdict"], want, floor)
        db, words, spans = self.levels(-32)
        self.assertEqual(audio.pause_verdict([x - 30 for x in db], words, spans)["verdict"], "something_continues")

    def test_only_while_the_voice_speaks(self):
        """The quiet stretches measured lie from the first word's start to the last word's end: a lead-in before the
        voice and a tail after it are not under it; of those, the ones between words when there are 3 or more."""

        def st(a, b, w=None):
            return {"from": a, "to": b, "in_word": w}

        q = {"speech_span": [1.0, 5.0], "stretches": [st(0.0, 0.9), st(1.5, 1.7), st(2.2, 2.3, "w")]}
        q["stretches"] += [st(2.5, 2.7), st(3.5, 3.7), st(4.9, 5.2), st(5.2, 6.0)]
        got = [(x["from"], x["to"]) for x in audio.under_voice_stretches(q)]
        self.assertEqual(got, [(1.5, 1.7), (2.5, 2.7), (3.5, 3.7)])
        q["stretches"] = [x for x in q["stretches"] if x["from"] != 3.5]  # two between words: every one inside
        got = [(x["from"], x["to"]) for x in audio.under_voice_stretches(q)]
        self.assertEqual(got, [(1.5, 1.7), (2.2, 2.3), (2.5, 2.7)])

    def test_a_pause_is_measured_on_the_20_ms_blocks_wholly_inside_it(self):
        db, words, _ = self.levels(-70)
        # 0.49-1.01 s holds the blocks 0.5-1.0 whole: the voice's blocks on either side are left out
        self.assertEqual(audio.pause_verdict(db, words, [(0.49, 1.01)])["pauses"], [[0.49, 1.01, -70.0, "silent"]])
        # a stretch shorter than a whole block holds none: not measured
        self.assertEqual(audio.pause_verdict(db, words, [(0.51, 0.53)])["pauses"], [])

    def test_no_words(self):
        self.assertEqual(audio.under_voice(None, [], []), {"verdict": "no transcript", "pauses": []})
        r = audio.pause_verdict([], [{"start": 0.0, "end": 0.5}], [])
        self.assertEqual(r["verdict"], "no audio under the words")


def bands_of(levels):
    """A Bands whose 10 ms blocks hold the given levels (dB per block, per band); bands not given are silent."""
    n = max(len(v) for v in levels.values())
    cum = {}
    for b in audio.BANDS:
        acc, out = 0.0, [0.0]
        for k in range(n):
            lv = levels.get(b, [])
            p = audio.FULL_POWER * 10 ** (lv[k] / 10) if k < len(lv) and lv[k] > -120 else 0.0
            for _ in range(10):
                acc += p * audio.STEP
                out.append(acc)
        cum[b] = out
    return audio.Bands(cum)


class QuietStretches(unittest.TestCase):
    """quiet_stretches on drawn 10 ms levels: where the voice pauses by the level, whatever the word times say."""

    def track(self, floor=-60.0, voice=-20.0):
        # 3 s: voice 0-1, a pause 1.0-1.3, voice 1.3-2.0, a dip of 50 ms (a closure) 1.6-1.65, voice to 2.5, quiet
        lv = [voice] * 300
        for k in range(100, 130):
            lv[k] = floor
        for k in range(160, 165):
            lv[k] = floor
        for k in range(250, 300):
            lv[k] = floor
        return bands_of({"full": lv, "mid": lv})

    def test_found_by_the_level(self):
        q = audio.quiet_stretches(self.track(), [{"start": 0.0, "end": 2.5, "word": "all"}])
        self.assertEqual(q["floor_db"], -60.0)
        self.assertEqual(q["speech_db"], -20.0)
        self.assertEqual(q["threshold_db"], -40.0)
        self.assertEqual([(x["from"], x["to"]) for x in q["stretches"]], [(1.0, 1.3), (2.5, 3.0)])
        # the transcriber's one word spans the first: the stretch says it lies inside a word
        self.assertEqual([x["in_word"] for x in q["stretches"]], ["all", None])
        self.assertAlmostEqual(q["stretches"][0]["level_db"], -60.0, places=1)

    def test_a_gap_between_words_with_a_breath_in_it(self):
        """A gap between the transcriber's words that a breath fills is no quiet stretch, though its level dips under
        the threshold for 60 ms: the level is not quiet there (SOUND WINDOWS measures the gap as a window of its own).
        Every stretch is 0.1 s or more whose every 10 ms lies under the threshold, its level under it too."""
        lv = [-60.0] * 50 + [-20.0] * 250  # 0.5 s at the floor, then the voice
        lv[100:150] = [-30.0] * 50  # a breath, above the threshold (-40 dB, midway between floor and voice) ...
        lv[100:106] = [-60.0] * 6  # ... after 60 ms at the floor
        lv[250:260] = [-60.0] * 10  # a quiet stretch of 0.1 s
        words = [{"start": 0.5, "end": 0.97, "word": "a"}, {"start": 1.53, "end": 2.47, "word": "b"}]
        words += [{"start": 2.63, "end": 3.0, "word": "c"}]
        q = audio.quiet_stretches(bands_of({"full": lv, "mid": lv}), words)
        self.assertEqual(q["threshold_db"], -40.0)
        self.assertEqual([(x["from"], x["to"]) for x in q["stretches"]], [(0.0, 0.5), (2.5, 2.6)])
        self.assertTrue(all(x["level_db"] < q["threshold_db"] for x in q["stretches"]))
        self.assertEqual(q["speech_span"], [0.5, 3.0])

    def test_the_high_band_over_each_stretch(self):
        """Each stretch gives the band above 4 kHz over it against that band's own floor: a hiss 30 dB over the high
        band's floor in a stretch the level above 60 Hz calls quiet (a rumble holds that level up) shows there."""
        full = [-20.0] * 100 + [-55.0] * 30 + [-20.0] * 100 + [-55.0] * 30 + [-20.0] * 40
        low = [x - 1 for x in full]  # the voice and a rumble, in the low band
        high = [-90.0] * 300
        high[230:250] = [-60.0] * 20  # a hiss, 30 dB over the high band's floor, in the second stretch
        q = audio.quiet_stretches(bands_of({"full": full, "low": low, "high": high}), [])
        self.assertEqual([(x["from"], x["to"]) for x in q["stretches"]], [(1.0, 1.3), (2.3, 2.6)])
        self.assertEqual(q["high_floor_db"], -90.0)
        self.assertAlmostEqual(q["stretches"][0]["high_db"], -90.0, places=1)
        self.assertAlmostEqual(q["stretches"][1]["high_db"], -60.0 - 10 * math.log10(30 / 20), places=1)

    def test_a_few_db_of_contrast_still_finds_the_dips(self):
        """Floor and speech level 3 dB apart: the threshold lies midway, and the dips under it are the stretches."""
        q = audio.quiet_stretches(self.track(floor=-23.0), [])
        self.assertEqual((q["floor_db"], q["speech_db"], q["threshold_db"]), (-23.0, -20.0, -21.5))
        self.assertEqual([(x["from"], x["to"]) for x in q["stretches"]], [(1.0, 1.3), (2.5, 3.0)])
        self.assertNotIn("why", q)

    def test_the_end_of_the_track(self):
        bands = self.track()
        q = audio.quiet_stretches(bands, [])
        e = audio.ending(bands, q, [])
        self.assertEqual((e["state"], e["from_s"], e["end_s"]), ("quiet", 2.5, 3.0))
        loud = bands_of({"full": [-60.0] * 100 + [-20.0] * 30, "mid": [-60.0] * 100 + [-20.0] * 30})
        e = audio.ending(loud, audio.quiet_stretches(loud, []), [])
        self.assertEqual(e["state"], "sound")
        self.assertAlmostEqual(e["last_20ms_db"], -20.0, places=1)
        cut = bands_of({"full": [-20.0] * 100 + [-120.0] * 30, "mid": [-20.0] * 100 + [-120.0] * 30})
        e = audio.ending(cut, audio.quiet_stretches(cut, []), [])
        self.assertEqual((e["state"], e["from_s"]), ("digital_silence", 1.0))


class QuietWhereTheLevelsSplit(unittest.TestCase):
    """The floor and the speech level are a percentile and a median: where the track's levels split into two groups,
    one holding about that share, either lies in one group or the other, and moves between them on a hair (a limit
    TOOL.md states). Drawn: 16 words at -20 dB (jittered 3 dB) with pauses of 0.2 s at -40 dB between and after them
    (jittered 1 dB), then a tail at -70 dB. The pauses then leave the stretches together, and stay listed as gaps
    between words with their level."""

    def measure(self, tail_steps):
        rng = random.Random(3)
        lv, words, t = [], [], 0
        for _ in range(16):
            words.append({"start": t / 100, "end": (t + 60) / 100, "word": "w"})
            lv += [-20.0 + rng.uniform(-3, 3) for _ in range(60)] + [-40.0 + rng.uniform(-1, 1) for _ in range(20)]
            t += 80
        lv += [-70.0 + rng.uniform(-1, 1) for _ in range(tail_steps)]
        return audio.quiet_stretches(bands_of({"full": lv, "mid": lv}), words)

    def test_a_quiet_tail_about_a_tenth_of_the_track(self):
        q = self.measure(138)  # 1.38 s, 9.7% of the track
        self.assertEqual((q["floor_db"], len(q["stretches"]), len(q["gaps"])), (-41.0, 16, 0))
        q = self.measure(146)  # 1.46 s, 10.2%
        self.assertEqual((q["floor_db"], len(q["stretches"]), len(q["gaps"])), (-69.0, 1, 15))
        for g in q["gaps"]:
            self.assertAlmostEqual(g["level_db"], -40.0, delta=1.0)


class QuietAsTheLevelsMove(unittest.TestCase):
    """A transcriber's words over a beat, the speech level swept toward the track's floor across what was once a
    switch (with floor and speech level under 6 dB apart the quiet stretches were the gaps between the transcriber's
    words): what the quiet stretches set (each band's floor, so the rises and drops, the chance figure and the pulse)
    moves only where a level crosses the threshold, never all at once.

    The track, in 10 ms steps: a quiet intro at -40 dB for 1.5 s (the floor), then a beat every 0.5 s: a hit 13 dB over
    the beat's level for 30 ms, the beat's level for 0.3 s, and a dip at -38 dB for 0.17 s, every level jittered by up
    to 0.2 dB. Each hit climbs 15 dB or more from the dip before it, and less than that from the beat's level. One
    transcriber's word spans the intro (a recognizer stretches a word over a pause), and ten more lie over the beat,
    so the speech level is the beat's level and the floor-to-speech contrast is set by it."""

    HITS = [round(k / 100, 2) for k in range(150, 1000, 50)]
    WORDS = [{"start": 0.0, "end": 1.6, "word": "a"}] + [
        {"start": round(1.8 + 0.8 * i, 2), "end": round(2.4 + 0.8 * i, 2), "word": "b"} for i in range(10)
    ]
    CHANGES = [{"id": "E1", "kind": "cut", "span": [2.5, 2.5]}, {"id": "E2", "kind": "cut", "span": [5.0, 5.0]}]

    def measure(self, contrast, words=WORDS):
        rng = random.Random(1)
        beat = -40.0 + contrast
        lv = [-40.0] * 150
        while len(lv) < 1000:
            lv += [beat + 13] * 3 + [beat] * 30 + [-38.0] * 17
        lv = [x + rng.uniform(-0.2, 0.2) for x in lv[:1000]]
        bands = bands_of({"full": lv, "mid": lv})
        q = audio.quiet_stretches(bands, words)
        events = audio.band_events(bands, audio.speech_test(words), q["stretches"])
        return {
            "threshold": q["threshold_db"],
            "stretches": [(x["from"], x["to"]) for x in q["stretches"]],
            "rises": [e["t"] for e in events if e["type"] == "cliff_rise"],
            "drops": [e["t"] for e in events if e["type"] == "cliff_drop"],
            "by_chance": audio.sound_at_picture(self.CHANGES, events, 0.043, 10.0)["by_chance"],
            "pulse": audio.pulse(bands, q["stretches"])["period_s"],
        }

    def test_across_6_db_nothing_jumps(self):
        """From 7 to 5 dB of contrast in steps of 0.1 dB the threshold moves 0.05 dB a step, and the stretches, every
        drawn hit's rise (and no drop), the chance figure and the pulse stay as they are: the intro and each dip under
        the threshold. Taking the gaps between the words as the stretches below 6 dB, as before, would have floored
        each band at the beat's own level inside them, and every rise would have gone."""
        runs = [self.measure(round(7.0 - 0.1 * i, 1)) for i in range(21)]
        first = runs[0]
        self.assertEqual(first["stretches"][0], (0.0, 1.5))
        self.assertEqual(len(first["stretches"]), 1 + len(self.HITS))  # the intro and each dip
        self.assertEqual(first["rises"], self.HITS)
        self.assertEqual(first["drops"], [])
        self.assertEqual(first["pulse"], 0.5)
        for a, b in zip(runs, runs[1:]):
            self.assertLessEqual(abs(a["threshold"] - b["threshold"]), 0.1 + 1e-9)  # 0.05 dB, rounded to 0.1
            self.assertEqual(
                {k: v for k, v in a.items() if k != "threshold"}, {k: v for k, v in b.items() if k != "threshold"}
            )
        floor_in_gaps = [{"from": a, "to": b} for a, b in audio.word_gaps(self.WORDS, 10.0)]
        rng = random.Random(1)
        lv = [-40.0] * 150
        while len(lv) < 1000:
            lv += [-35.0 + 13] * 3 + [-35.0] * 30 + [-38.0] * 17
        bands = bands_of({"full": [x + rng.uniform(-0.2, 0.2) for x in lv[:1000]]})
        self.assertEqual(audio.band_events(bands, audio.speech_test(self.WORDS), floor_in_gaps), [])

    def test_the_dips_leave_the_stretches_as_the_threshold_falls_past_them(self):
        """Below 4.6 dB of contrast the threshold falls past the dips' level, and they leave the stretches as each one's
        jittered levels cross it, the count never growing; the intro stays, and so do the rises."""
        runs = [self.measure(round(4.6 - 0.1 * i, 1)) for i in range(5)]
        counts = [len(r["stretches"]) for r in runs]
        self.assertEqual((counts[0], counts[-1]), (1 + len(self.HITS), 1))
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertTrue(all(r["stretches"][0] == (0.0, 1.5) and r["rises"] == self.HITS for r in runs))

    def test_the_transcript_moves_only_the_speech_level(self):
        """With no words the speech level is the median of all, here the beat's level as well: the same stretches and
        rises."""
        with_words, without = self.measure(6.0), self.measure(6.0, words=[])
        self.assertEqual((with_words["stretches"], with_words["rises"]), (without["stretches"], without["rises"]))


class Pulse(unittest.TestCase):
    """pulse on drawn onsets: a hit every 0.45 s is found at its period above chance; hits at random times are not."""

    def test_a_regular_hit(self):
        lv = [-60.0] * 1000
        for k in range(20, 1000, 45):
            lv[k] = lv[k + 1] = -20.0
        p = audio.pulse(bands_of({"sub": lv, "full": lv}))
        self.assertEqual((p["band"] in ("sub", "full"), p["period_s"]), (True, 0.45))
        self.assertGreater(p["score"], p["chance"])
        self.assertGreater(p["score"], 0.5)

    def test_hits_at_random_times(self):
        import random

        rng = random.Random(3)
        lv = [-60.0] * 1000
        for _ in range(22):
            k = rng.randrange(0, 998)
            lv[k] = lv[k + 1] = -20.0
        p = audio.pulse(bands_of({"sub": lv, "full": lv}))
        self.assertLessEqual(p["score"], p["chance"])

    def test_too_short(self):
        self.assertIn("shorter than", audio.pulse(bands_of({"full": [-20.0] * 100}))["why"])


def ev(kind, onset, db=-10.0):
    return {"t": onset, "type": kind, "db": db, "delta_db": 10.0, "during_speech": False, "onset_t": onset}


class SoundAtPicture(unittest.TestCase):
    """sound_at and its chance baseline on hand-made onsets; refine_onsets on hand-made samples."""

    def test_on_off_and_nearest(self):
        events = [ev("peak", 1.0), ev("cliff_rise", 1.01), ev("cliff_drop", 2.5), ev("cliff_rise", 5.0)]
        changes = [
            {"id": "E1", "kind": "cut", "span": [1.02, 1.02]},  # on the peak and the rise 10 ms after it: one onset
            {"id": "E2", "kind": "cut", "span": [2.0, 2.0]},  # half a second before the drop
            {"id": "E3", "kind": "cut", "span": [3.6, 3.7]},  # nothing within 1 s
            {"id": "E4", "kind": "cut", "span": [4.9, 4.96]},  # a gradual change the rise lands just after
        ]
        r = audio.sound_at(changes, events, 0.043)
        # the peak at 1.00 and the rise at 1.01 are one moment, given as the rise (it carries each band's change)
        self.assertEqual(r[0]["on"], [{"type": "cliff_rise", "t": 1.01, "dt": -0.01, "db": -10.0}])
        self.assertEqual((r[1]["on"], r[1]["nearest"]), ([], {"type": "cliff_drop", "t": 2.5, "dt": 0.5, "db": -10.0}))
        self.assertEqual((r[2]["on"], r[2]["nearest"]), ([], None))
        self.assertEqual([x["t"] for x in r[3]["on"]], [5.0])
        res = audio.sound_at_picture(changes, events, 0.043, 10.0)
        self.assertEqual(res["rises"], 2)
        self.assertTrue(audio.sound_at_summary(res).startswith("2 of 4 cuts land on a loudness peak or rise"))
        self.assertEqual(audio.sound_at_summary(audio.sound_at_picture([], events, 0.043, 10.0)), "no cuts to compare")

    def test_changes_named_by_kind(self):
        """A summary line names its changes for what they are: a fade or a flash is not counted as a cut."""

        def named(*kinds, empty="cuts", mixed="shot changes"):
            return audio.change_noun([{"kind": k} for k in kinds], empty, mixed)

        self.assertEqual(named("cut", "cut"), "cuts")
        self.assertEqual(named("fade"), "fades")
        self.assertEqual(named("fade", "cut", "dissolve", "cut"), "shot changes (2 cuts, 1 fade, 1 dissolve)")
        self.assertEqual(named(), "cuts")
        self.assertEqual(
            named("dip", "flash", empty="flashes or dips", mixed="flashes and dips"),
            "flashes and dips (1 flash, 1 dip)",
        )
        changes = [{"id": "E1", "kind": "fade", "span": [1.0, 1.1]}]
        res = audio.sound_at_picture(changes, [ev("peak", 1.05)], 0.043, 10.0)
        self.assertTrue(audio.sound_at_summary(res, named("fade")).startswith("1 of 1 fades land on a loudness peak"))

    def test_chance_baseline(self):
        # 19 rises, one every 0.5 s over 10 s, tolerance 0.05 s: a moment is within reach of one on 0.1 s
        # around each, so 3 changes land on one 3 x 19 x 0.1 / 10 times by chance (the drop does not count)
        events = [ev("cliff_rise", 0.5 * k) for k in range(1, 20)] + [ev("cliff_drop", 0.25)]
        self.assertAlmostEqual(audio.chance_on([[1.0, 1.0]] * 3, events, 0.05, 10.0), 3 * 19 * 0.1 / 10.0)
        # a change lasting 0.2 s reaches one from 0.3 s of every 0.5 s
        self.assertAlmostEqual(audio.chance_on([[1.0, 1.2]], events, 0.05, 10.0), 19 * 0.3 / 10.0)
        # overlapping reaches are joined, not added (0.95-1.09); a reach is cut at the clip's start
        dense = [ev("peak", 1.0), ev("peak", 1.04)]
        self.assertAlmostEqual(audio.chance_on([[0.0, 0.0]], dense, 0.05, 10.0), 0.14 / 10.0)
        self.assertAlmostEqual(audio.chance_on([[0.0, 0.0]], [ev("peak", 0.02)], 0.05, 10.0), 0.07 / 10.0)
        self.assertEqual(audio.chance_on([[1.0, 1.0]], [], 0.05, 10.0), 0.0)

    def test_refined_onsets(self):
        # 16 kHz: silence, a tone from 1.234 s to 1.6 s; the 100 ms curve puts the peak at 1.25 (blocks
        # 1.2-1.5 hold within 3 dB); it refines to the 10 ms block holding 1.234
        s = [0] * 19744 + [8000 if (i // 8) % 2 else -8000 for i in range(25600 - 19744)] + [0] * 8000
        events = [{"t": 1.35, "type": "peak", "db": -12.0, "_win": (1.2, 1.6)}]
        audio.refine_onsets(events, s)
        self.assertEqual([e["onset_t"] for e in events], [1.23])
        self.assertNotIn("_win", events[0])
        none = [{"t": 1.0, "type": "peak", "db": -12.0, "_win": (0.9, 1.2)}]
        audio.refine_onsets(none, None)
        self.assertEqual(none[0]["onset_t"], None)

    def test_a_cut_inside_a_swell(self):
        """A rise whose climb is still going on at a cut is named with it (`inside`), not counted as on it: a cut 0.1 s
        into a boom's swell; a cut after a drop has nothing inside; the chance figure counts onsets only."""
        rise = ev("cliff_rise", 1.0) | {"until_t": 1.1}
        drop = ev("cliff_drop", 2.0) | {"until_t": 2.1}
        changes = [{"id": "E1", "kind": "cut", "span": [1.1, 1.1]}, {"id": "E2", "kind": "cut", "span": [2.1, 2.1]}]
        r = audio.sound_at(changes, [rise, drop], 0.043)
        self.assertEqual((r[0]["on"], [x["t"] for x in r[0]["inside"]]), ([], [1.0]))
        self.assertEqual(r[0]["inside"][0]["until"], 1.1)
        self.assertEqual((r[1]["on"], r[1]["inside"]), ([], []))
        self.assertAlmostEqual(audio.chance_on([[0.0, 0.0]], [rise], 0.05, 10.0), 0.1 / 10.0)

    def test_a_drop_and_a_rise_close_together_are_two_moments(self):
        events = [ev("cliff_drop", 7.2), ev("cliff_rise", 7.23)]
        self.assertEqual([e["type"] for e in audio.onsets(events)], ["cliff_drop", "cliff_rise"])


if __name__ == "__main__":
    unittest.main()
