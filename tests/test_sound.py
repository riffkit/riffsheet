"""Sound windows (sound.json) and the SOUND block's measures: numbers that tell drawn sounds apart, and what scan
writes and prints.

Each sound is drawn with ffmpeg's own sources, so what it is made of is known: a held chord, noise of
three colors, digital silence, clicks at known times (over silence and over the chord), a voice-like harmonic
sound with pauses at known times over a room's floor, with a low boom in a pause, a short tonal pop over it, or a
bed with a regular low hit under it, and tracks that end in sound, in a fade or in digital silence; and, when a
speech synthesizer is on the machine, a voice with known pauses, alone and over the chord or noise. The tests
assert that the numbers keep these apart by wide margins, and the times to the 10 ms the levels are read on.
"""

import array
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
import time
import unittest
import wave

from tests import clips
from tests.clips import CLIPS, cs, ok, read

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
from riffsheet_lib import audio, report, sound  # noqa: E402

SOUNDS = {}  # name -> path of a drawn sound
CHORD = "0.2*sin(2*PI*261.63*t)+0.2*sin(2*PI*329.63*t)+0.2*sin(2*PI*392*t)"  # C major, held
CLICK_TIMES = (0.5, 1.0, 1.5, 2.0, 2.5)  # a 3 ms burst also starts at 0, with nothing before it to rise from
CLICKS = "0.8*between(mod(t,0.5),0,0.003)*(2*random(1)-1)"


def setUpModule():
    clips.setUpModule()
    if SOUNDS:
        return
    d = os.path.join(clips.WORK, "sounds")
    os.makedirs(d, exist_ok=True)
    srcs = {
        "chord": f"aevalsrc='{CHORD}':s=44100:d=3",
        "white": "anoisesrc=c=white:a=0.2:d=3:r=44100:seed=1",
        "pink": "anoisesrc=c=pink:a=0.2:d=3:r=44100:seed=2",
        "brown": "anoisesrc=c=brown:a=0.2:d=3:r=44100:seed=3",
        "silence": "anullsrc=r=44100:cl=mono:d=3",
        "clicks": f"aevalsrc='{CLICKS}':s=44100:d=3",
        "clicks on chord": f"aevalsrc='0.25*({CHORD})+{CLICKS}':s=44100:d=3",
    }
    for name, src in srcs.items():
        SOUNDS[name] = os.path.join(d, name + ".wav")
        clips.ff("-f", "lavfi", "-i", src, "-ac", "1", SOUNDS[name])


def measure(name, words=()):
    """The windows of a drawn sound, measured as scan measures them (the quiet stretches the SOUND block finds)."""
    p = SOUNDS[name]
    quiet = audio.quiet_stretches(audio.band_power(p, audio.track_end(p)), list(words))
    return sound.measure_sound(p, list(words), quiet["stretches"])


def numbers(ws, key):
    return [w[key] for w in ws if w[key] is not None]


class Windows(unittest.TestCase):
    """How the track is cut into windows (no ffmpeg)."""

    def test_quiet_stretches_and_the_sound_between_cover_the_track(self):
        words = [{"start": 0.5, "end": 1.0}, {"start": 1.05, "end": 1.4}, {"start": 2.0, "end": 2.6}]
        quiet = [{"from": 0.0, "to": 0.48}, {"from": 1.42, "to": 1.98}, {"from": 2.62, "to": 3.0}]
        w = sound.windows(words, 3.0, quiet)
        self.assertEqual([x[0] for x in w], ["pause", "words", "pause", "words", "pause"])
        spans = [(round(a, 2), round(b, 2)) for _, a, b in w]
        self.assertEqual(spans, [(0.0, 0.48), (0.48, 1.42), (1.42, 1.98), (1.98, 2.62), (2.62, 3.0)])
        # a stretch between quiet ones that holds no transcriber's word is sound, not words; so is a gap between the
        # words (0.03 s in from each, 0.12 s or more) that holds no quiet stretch: before the first and after the last
        w = sound.windows(words, 3.0, [{"from": 1.42, "to": 1.6}, {"from": 1.7, "to": 1.98}])
        got = [[k, round(a, 2), round(b, 2)] for k, a, b in w]
        self.assertEqual(
            got,
            [["sound", 0.0, 0.47], ["words", 0.47, 1.42], ["pause", 1.42, 1.6], ["sound", 1.6, 1.7]]
            + [["pause", 1.7, 1.98], ["words", 1.98, 2.63], ["sound", 2.63, 3.0]],
        )

    def test_a_gap_between_words_the_level_does_not_fall_in(self):
        """A gap between the transcriber's words that a breath or a sound fills holds no quiet stretch: it is a `sound`
        window of its own, edged 0.03 s in from the words, so its numbers are measured apart from the words'."""
        words = [{"start": 0.2, "end": 1.0}, {"start": 1.6, "end": 2.6}]
        w = sound.windows(words, 3.0, [{"from": 0.0, "to": 0.18}, {"from": 2.62, "to": 3.0}])
        got = [[k, round(a, 2), round(b, 2)] for k, a, b in w]
        want = [["pause", 0.0, 0.18], ["words", 0.18, 1.03], ["sound", 1.03, 1.57], ["words", 1.57, 2.62]]
        self.assertEqual(got, want + [["pause", 2.62, 3.0]])

    def test_speech_to_the_edges_and_no_pause(self):
        w = sound.windows([{"start": 0.0, "end": 2.0}], 2.0, [])
        self.assertEqual(w, [["words", 0.0, 2.0]])

    def test_without_words_sound_and_quiet(self):
        w = sound.windows([], 4.0, [{"from": 1.0, "to": 1.5}, {"from": 3.5, "to": 4.1}])
        kinds = [["sound", 0.0, 1.0], ["quiet", 1.0, 1.5], ["sound", 1.5, 3.5], ["quiet", 3.5, 4.0]]
        self.assertEqual(w, kinds)
        self.assertEqual(sound.windows([], 2.0, []), [["sound", 0.0, 2.0]])


class Pitch(unittest.TestCase):
    """pitch_frames on drawn harmonic sounds whose period is no whole number of the 8 kHz samples it is read on (no
    ffmpeg): every frame reads the fundamental, not a half or a third of it, nor its second partial when that one is
    16 dB over it."""

    PARTIALS = {
        "voice": ((1, 0.8, 0.6, 0.5, 0.4, 0.3, 0.15), (1, 2, 3, 4, 6, 9, 16)),  # clips.VOICE's
        "second partial on top": ((0.15, 1, 0.3, 0.2, 0.1), (1, 2, 3, 4, 5)),
    }

    def test_periods_between_samples(self):
        for name, (amps, mults) in self.PARTIALS.items():
            for f0 in (85, 113, 150, 175, 230, 260, 300, 330, 440):
                x = [
                    sum(a * math.sin(2 * math.pi * f0 * m * k / 16000) for a, m in zip(amps, mults))
                    for k in range(8000)
                ]
                fr = [f for f in sound.pitch_frames(sound.Track([round(2000 * v) for v in x])) if f[1]]
                self.assertGreaterEqual(len(fr), 20, (name, f0))
                for _, hz, r in fr:
                    self.assertAlmostEqual(hz, f0, delta=0.01 * f0, msg=(name, f0))
                    self.assertGreaterEqual(r, 0.95, (name, f0))


class DrawnSounds(unittest.TestCase):
    """The numbers on drawn sounds of known make, and the margins between them."""

    @classmethod
    def setUpClass(cls):
        cls.w = {name: measure(name) for name in SOUNDS}

    def test_a_held_chord(self):
        (w,) = self.w["chord"]
        self.assertEqual((w["kind"], w["continuous"], w["transient"], w["unresolved"]), ("sound", True, [], {}))
        self.assertGreaterEqual(w["pitch_stability"], 0.95)
        self.assertGreaterEqual(w["harmonic_ratio"], 0.95)
        self.assertGreater(w["bed_db"], -20)

    def test_noise_of_any_color(self):
        for name in ("white", "pink", "brown"):
            (w,) = self.w[name]
            self.assertEqual((w["continuous"], w["transient"]), (True, []), name)
            self.assertLessEqual(w["pitch_stability"], 0.05, name)  # no frame holds a period
            self.assertLessEqual(w["harmonic_ratio"], 0.15, name)  # the spectrum is new in every frame

    def test_silence(self):
        (w,) = self.w["silence"]  # digital silence throughout: one quiet stretch, the whole track
        self.assertEqual((w["kind"], w["continuous"], w["transient"]), ("quiet", False, []))
        self.assertLessEqual(w["bed_db"], -90)
        # nothing to measure a pitch or a spectrum on: not measured, with the reason, never a number
        self.assertEqual((w["pitch_stability"], w["harmonic_ratio"]), (None, None))
        self.assertIn("-60 dB", w["unresolved"]["pitch_stability"])
        self.assertIn("-60 dB", w["unresolved"]["harmonic_ratio"])

    def test_clicks_at_their_times(self):
        for name in ("clicks", "clicks on chord"):
            hits = [h for w in self.w[name] for h in w["transient"]]
            self.assertEqual(len(hits), len(CLICK_TIMES), (name, hits))
            for h, t in zip(hits, CLICK_TIMES):
                self.assertAlmostEqual(h["t"], t, delta=0.003, msg=name)
                self.assertGreaterEqual(h["rise_db"], sound.HIT_RISE_DB)
        # over silence the clicks stand alone: each is a stretch of sound between quiet stretches
        self.assertEqual([w["kind"] for w in self.w["clicks"]].count("quiet"), len(CLICK_TIMES) + 1)
        # over the chord, one window: the chord's numbers hold, the clicks are hits in it
        (w,) = self.w["clicks on chord"]
        self.assertGreaterEqual(w["harmonic_ratio"], 0.9)
        self.assertGreaterEqual(w["pitch_stability"], 0.7)

    def test_the_margins_between_them(self):
        tonal = self.w["chord"] + self.w["clicks on chord"]
        noise = self.w["white"] + self.w["pink"] + self.w["brown"]
        self.assertGreater(min(numbers(tonal, "harmonic_ratio")) - max(numbers(noise, "harmonic_ratio")), 0.7)
        self.assertGreater(min(numbers(tonal, "pitch_stability")) - max(numbers(noise, "pitch_stability")), 0.6)
        self.assertGreater(min(numbers(noise, "bed_db")) - max(numbers(self.w["silence"], "bed_db")), 50)
        self.assertEqual(sum(len(w["transient"]) for w in tonal[:1] + noise + self.w["silence"]), 0)


SYNTHESIZERS = ("say", "espeak-ng", "espeak")


def synthesizer():
    """(name, path) of the first speech synthesizer on PATH, or None."""
    for name in SYNTHESIZERS:
        p = shutil.which(name)
        if p:
            return name, p
    return None


VOICE_DB = -24  # each phrase's median 10 ms level once drawn: every synthesizer's voice at one level, which the beds
# are set against
VOICE_RANGE_DB = 40  # a phrase's median is taken over its 10 ms within this of its loudest (not a silent pad or a
# fade-out's tail)
VOICE_FADE = 32  # samples (2 ms at 16 kHz): each cut end is faded over this, so the cut makes no click


def synthesize(text, out_wav, tmp_wav):
    """Speak `text` into out_wav (16 kHz mono WAV, no metadata) with the first synthesizer found, cut to where its
    voice is full: from its first to its last 10 ms at or above its median level, so that the phrase begins and ends
    at full voice whatever the synthesizer puts around it (espeak-ng ends a phrase in 0.3 s of digital silence and
    begins "how" with 60 ms of breath 20 dB under its vowels; say fades a phrase out over 0.2 s), each end faded over
    VOICE_FADE samples, and set so that median is VOICE_DB. The phrase's file is then the voice from end to end, so
    its length is the transcriber's word, and the silence or bed around it is the pause."""
    name, path = synthesizer()
    if name == "say":
        cmd = [path, "--file-format=WAVE", "--data-format=LEI16@22050", "-o", tmp_wav, "-f", "-"]
    else:
        cmd = [path, "-w", tmp_wav, "--stdin"]
    subprocess.run(cmd, input=text.encode("ascii"), capture_output=True, check=True)
    clips.ff("-i", tmp_wav, "-map_metadata", "-1", "-fflags", "+bitexact", "-ac", "1", "-ar", "16000", "-c:a",
             "pcm_s16le", out_wav)  # fmt: skip
    os.remove(tmp_wav)
    with wave.open(out_wav) as f:
        x = array.array("h", f.readframes(f.getnframes()))
    if sys.byteorder == "big":
        x.byteswap()
    B = 160  # 10 ms
    db = [10 * math.log10(max(1e-12, sum(v * v for v in x[i : i + B]) / B / 32768**2)) for i in range(0, len(x), B)]
    full = sorted(v for v in db if v > max(db) - VOICE_RANGE_DB)
    median = full[len(full) // 2]
    first = next(k for k, v in enumerate(db) if v >= median)
    last = max(k for k, v in enumerate(db) if v >= median)
    gain = 10 ** ((VOICE_DB - median) / 20)
    y = x[first * B : (last + 1) * B]
    n = len(y)
    edge = [min(1.0, (j + 1) / VOICE_FADE, (n - j) / VOICE_FADE) for j in range(n)]
    y = array.array("h", (max(-32767, min(32767, round(v * gain * e))) for v, e in zip(y, edge)))
    if sys.byteorder == "big":
        y.byteswap()
    with wave.open(out_wav, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes(y.tobytes())


class Voice(unittest.TestCase):
    """A synthesized voice with known pauses, alone and over a bed: the pauses tell the beds apart."""

    @classmethod
    def setUpClass(cls):
        # like a missing ffmpeg: skipped on a machine without one, a failure where everything is required
        if not synthesizer():
            why = "no speech synthesizer on PATH (say, espeak-ng, espeak)"
            if os.environ.get("RIFFSHEET_REQUIRE_FFMPEG"):
                raise RuntimeError(why + ", and RIFFSHEET_REQUIRE_FFMPEG=1 requires every program the tests use")
            raise unittest.SkipTest(why)
        d = os.path.join(clips.WORK, "voice")
        os.makedirs(d, exist_ok=True)
        cls.words, t, parts = [], 0.3, []
        for i, text in enumerate(("Look at this.", "Nobody tells you", "how easy it is.")):
            p = os.path.join(d, f"phrase {i}.wav")
            synthesize(text, p, os.path.join(d, "tmp.wav"))
            with wave.open(p) as f:
                n = f.getnframes() / f.getframerate()
            cls.words.append({"start": round(t, 3), "end": round(t + n, 3), "word": text})
            parts.append((p, t))
            t += n + 0.6  # 0.6 s between phrases
        dur = cls.dur = round(t - 0.6 + 0.3, 3)
        args, mix = [], []
        for k, (p, at) in enumerate(parts):
            args += ["-i", p]
            mix.append(f"[{k}:a]adelay={round(at * 1000)}:all=1[a{k}]")
        mix.append("".join(f"[a{k}]" for k in range(len(parts))) + f"amix=inputs={len(parts)}:normalize=0[v]")
        beds = {
            "": "anullsrc=r=16000:cl=mono",
            " over the chord": f"aevalsrc='0.075*({CHORD})':s=16000",  # -35 dB: 11 dB under the voice's median
            " over noise": "anoisesrc=c=pink:a=0.03:r=16000:seed=4",
        }
        for name, bed in beds.items():
            SOUNDS["voice" + name] = os.path.join(d, f"voice{name}.wav")
            clips.ff(
                *args,
                "-f",
                "lavfi",
                "-i",
                f"{bed}:d={dur}",
                "-filter_complex",
                ";".join(mix) + f";[v][{len(parts)}:a]amix=inputs=2:normalize=0:duration=longest[o]",
                "-map",
                "[o]",
                "-ac",
                "1",
                "-ar",
                "16000",
                SOUNDS["voice" + name],
            )
        cls.w = {name: measure("voice" + name, cls.words) for name in beds}

    def gaps(self):
        """The known pauses: before the first phrase, between phrases, after the last."""
        edges = [0.0] + [x for w in self.words for x in (w["start"], w["end"])] + [self.dur]
        return list(zip(edges[0::2], edges[1::2]))

    def pauses(self, name):
        """The pause windows that lie mostly inside a known pause."""
        out = []
        for w in self.w[name]:
            inside = sum(max(0.0, min(w["to"], b) - max(w["from"], a)) for a, b in self.gaps())
            if w["kind"] == "pause" and inside >= 0.5 * (w["to"] - w["from"]):
                out.append(w)
        return out

    def test_the_known_pauses_are_found(self):
        for name, ws in self.w.items():
            for a, b in self.gaps():
                covered = sum(max(0.0, min(w["to"], b) - max(w["from"], a)) for w in ws if w["kind"] == "pause")
                self.assertGreaterEqual(covered, 0.8 * (b - a), (name, a, b))

    def test_a_voice_alone_falls_to_silence_in_its_pauses(self):
        ps = self.pauses("")
        self.assertEqual(len(ps), len(self.gaps()), ps)
        for w, (a, b) in zip(ps, self.gaps()):
            self.assertEqual(w["continuous"], False)
            self.assertLessEqual(w["bed_db"], -60)
            # the pause is the silence between the phrases to the 10 ms its level is read on: its edges hold the
            # voice's last and first 10 ms at most
            self.assertLessEqual(max(abs(w["from"] - a), abs(w["to"] - b)), 0.01 + 1e-9, (w["from"], w["to"], a, b))
            self.assertIn(w["pitch_stability"], (None, 0.0))
            self.assertEqual(w["transient"], [])

    def test_a_chord_under_the_voice_shows_in_its_pauses(self):
        for w in self.pauses(" over the chord"):
            self.assertEqual(w["continuous"], True)
            self.assertGreaterEqual(w["pitch_stability"], 0.9)
            self.assertGreaterEqual(w["harmonic_ratio"], 0.9)

    def test_noise_under_the_voice_has_no_pitch_and_no_steady_spectrum(self):
        for w in self.pauses(" over noise"):
            self.assertGreater(w["bed_db"], -60)
            self.assertLessEqual(w["pitch_stability"], 0.05)
            self.assertLessEqual(w["harmonic_ratio"], 0.2)

    def test_the_pauses_agree_with_under_the_voice(self):
        for name in self.w:
            p = SOUNDS["voice" + name]
            end = audio.track_end(p)
            st = audio.quiet_stretches(audio.band_power(p, end), self.words)["stretches"]
            uv = audio.under_voice(audio.mono_16k(p, end), self.words, st)["pauses"]
            self.assertEqual(
                [[w["from"], w["bed_db"], w["continuous"]] for w in self.w[name] if w["kind"] == "pause"],
                [[a, f, {"silent": False, "continues": True}.get(k)] for a, _, f, k in uv],
            )


def syllables(a, b):
    """Syllables over a..b: stretches of irregular length (0.11 to 0.29 s) with 40 ms closures between them, as a
    voice's syllables come: [(start, end)]."""
    out, t, k = [], a, 0
    lengths = (0.17, 0.11, 0.29, 0.14, 0.23, 0.19, 0.12, 0.26)
    while t < b - 0.05:
        e = min(b, t + lengths[k % len(lengths)])
        out.append((round(t, 3), round(e, 3)))
        t, k = e + 0.04, k + 1
    return out


def voice_track(name, phrases, extra="", dur=3.0, floor=True, fade=None, gain_db=0, floor_a=0.002, sylls=None):
    """A voice-like sound (clips.VOICE) speaking in syllables over each phrase (`sylls`, when given, are the syllables),
    over a room's floor (pink noise about -60 dB, `floor_a` its amplitude; when `floor` is a time, only until then,
    digital silence after it), plus `extra` (an aevalsrc expression), faded out over `fade` (start, length) when given,
    all of it `gain_db` louder; written once as a 16 kHz wav. The transcriber's words are the phrases."""
    if name not in SOUNDS:
        sylls = sylls or [x for a, b in phrases for x in syllables(a, b)]
        gate = "+".join(f"between(t,{x:g},{y:g})" for x, y in sylls) or "0"
        expr = f"{clips.VOICE}*({gate})" + (f"+{extra}" if extra else "")
        path = os.path.join(clips.WORK, "sounds", name + ".wav")
        noise = f"anoisesrc=c=pink:a={floor_a:g}:r=16000:seed=9:d={dur:g}"
        if floor is not True:  # the floor stops at `floor` s: digital silence after it
            noise += f",atrim=end={floor:g},apad=whole_dur={dur:g}"
        mix = "[0:a][1:a]amix=inputs=2:normalize=0" + (f",afade=t=out:st={fade[0]:g}:d={fade[1]:g}" if fade else "")
        mix += f",volume={gain_db:g}dB" if gain_db else ""
        clips.ff(
            "-f", "lavfi", "-i", f"aevalsrc=exprs='{expr}':s=16000:d={dur:g}",
            "-f", "lavfi", "-i", noise,
            "-filter_complex", mix, "-ac", "1", "-ar", "16000", path,
        )  # fmt: skip
        SOUNDS[name] = path
    return SOUNDS[name], [{"start": a, "end": b, "word": f"phrase{k}"} for k, (a, b) in enumerate(phrases)]


class DrawnVoice(unittest.TestCase):
    """The SOUND block's measures on a voice-like sound of known make: what lies under it, a boom in a pause, a pop
    over it, a regular hit under it, and how a track ends."""

    def test_a_low_boom_in_a_pause(self):
        """A 70 Hz boom that swells in about 50 ms from 1.5 s, in the pause between two phrases: a rise in the low
        band with no word under it, timed to the 10 ms it starts in, and the low band's loudest moment."""
        boom = "0.4*sin(2*PI*70*t)*(1-exp(-60*(t-1.5)))*exp(-6*(t-1.5))*between(t,1.5,2.0)"
        p, words = voice_track("boom", [(0.3, 1.3), (1.9, 2.9)], boom)
        a = audio.measure_audio(p, words)
        on = [e for e in a["events"] if e["type"] == "cliff_rise" and "low" in (e.get("bands") or {})]
        boom_rise = [e for e in on if abs(e["onset_t"] - 1.5) <= 0.02]
        self.assertEqual(len(boom_rise), 1, on)
        self.assertGreaterEqual(boom_rise[0]["bands"]["low"][0], 15)
        self.assertFalse(boom_rise[0]["during_speech"])
        t, db, under_word = a["band_peaks"]["low"][
            [x[1] for x in a["band_peaks"]["low"]].index(max(x[1] for x in a["band_peaks"]["low"]))
        ]
        self.assertAlmostEqual(t, 1.55, delta=0.1)
        self.assertFalse(under_word)

    def test_a_short_tonal_pop_over_the_voice(self):
        """A 35 ms 820 Hz tone at 1.5 s, 60 ms into a syllable and about 14 dB over it: the track's loudest 10 ms, in
        the mid band, with a 40 ms frame over it holding 820 Hz; a rise of its own at 1.50 s, apart from the
        syllable's at 1.44 s; the mid band's loudest moment."""
        p, words = voice_track("pop", [(0.3, 2.7)], "0.5*sin(2*PI*820*t)*between(t,1.5,1.535)")
        a = audio.measure_audio(p, words)
        t, db, bands, period = a["loudness"]["loudest_10ms"]
        self.assertTrue(1.5 <= t <= 1.53, t)
        self.assertEqual(max(bands, key=bands.get), "mid")
        self.assertAlmostEqual(period[0], 820, delta=25)
        self.assertGreaterEqual(period[1], 0.9)
        self.assertTrue(any(e["type"] == "cliff_rise" and abs(e["onset_t"] - 1.5) <= 0.01 for e in a["events"]))
        top = max(a["band_peaks"]["mid"], key=lambda x: x[1])
        self.assertTrue(1.5 <= top[0] <= 1.53, top)

    PHRASES = [(0.3, 1.4), (2.0, 3.3), (3.9, 4.8), (5.5, 6.9), (7.4, 7.9)]
    # the pauses as drawn: from a phrase's last syllable to the next phrase's first
    GAPS = [(syllables(*a)[-1][1], syllables(*b)[0][0]) for a, b in zip(PHRASES, PHRASES[1:])]

    def test_a_voice_alone_over_a_room_floor(self):
        """The voice with nothing under it but a floor about -60 dB: its pauses are found by the level where they
        are, fall to the floor, hold nothing at one period, and the onsets repeat at no period more than chance."""
        p, words = voice_track("voice alone 8 s", self.PHRASES, dur=8.4)
        a = audio.measure_audio(p, words)
        st = a["quiet"]["stretches"]
        for g0, g1 in self.GAPS:
            (q,) = [x for x in st if x["from"] < g1 and x["to"] > g0]
            self.assertLessEqual(abs(q["from"] - g0), 0.02, q)
            self.assertLessEqual(abs(q["to"] - g1), 0.02, q)
            self.assertLessEqual(q["level_db"], -55)
        self.assertEqual(a["under_voice"]["verdict"], "no_continuous_bed")
        self.assertLessEqual(a["pulse"]["score"], a["pulse"]["chance"], a["pulse"])
        self.assertTrue(a["mono"])

    # a bed: a soft chord and a 55 Hz hit every 0.45 s (each from the wave's zero, so it clicks nowhere)
    CHORD = "0.02*(sin(2*PI*220*t)+sin(2*PI*277.2*t)+sin(2*PI*329.6*t))"
    HIT = "0.25*sin(2*PI*55*mod(t-0.1,0.45))*exp(-25*mod(t-0.1,0.45))*gte(t,0.1)"

    def pauses(self, p, words):
        """The quiet stretches' sound windows, measured as scan measures them."""
        a = audio.measure_audio(p, words)
        return a, [w for w in sound.measure_sound(p, words, a["quiet"]["stretches"]) if w["kind"] == "pause"]

    def test_a_bed_with_a_regular_hit_under_the_voice(self):
        """The same voice over the bed: the pauses stay up and hold the chord's pitch and a still spectrum, and the
        onsets repeat every 0.45 s, above chance."""
        p, words = voice_track("voice over a bed 8 s", self.PHRASES, f"{self.CHORD}+{self.HIT}", dur=8.4)
        a, ws = self.pauses(p, words)
        self.assertEqual(a["under_voice"]["verdict"], "something_continues")
        pl = a["pulse"]
        self.assertAlmostEqual(pl["period_s"], 0.45, delta=0.011)
        self.assertGreater(pl["score"], pl["chance"] + 0.3)
        self.assertGreaterEqual(min(w["harmonic_ratio"] for w in ws), 0.5)
        self.assertGreaterEqual(statistics.median(w["pitch_stability"] for w in ws), 0.5)

    def test_a_bed_that_comes_in_under_a_stretch_with_no_pause(self):
        """A chord that comes in at 5.1 s, with a phrase of 3.9 s that has no pause in it, after four phrases with
        pauses between them: UNDER THE VOICE's pauses all fall to near silence, and the line says that they lie
        from 0.96 to 5.10 s while the speech runs to 9.00 s, and names the long phrase's window, whose bed stays up
        where every other stretch of words falls."""
        phrases = [(0.3, 1.0), (1.5, 2.2), (2.7, 3.4), (3.9, 4.6), (5.1, 9.0)]
        p, words = voice_track("a bed under the last phrase", phrases, f"{self.CHORD}*gte(t,5.1)", dur=9.4)
        a = audio.measure_audio(p, words)
        ws = sound.measure_sound(p, words, a["quiet"]["stretches"])
        self.assertEqual(a["under_voice"]["verdict"], "no_continuous_bed")
        ps = a["under_voice"]["pauses"]
        self.assertLessEqual(abs(ps[0][0] - 1.0), 0.05, ps)
        self.assertLessEqual(abs(ps[-1][1] - 5.1), 0.01, ps)
        said = [w for w in ws if w["kind"] == "words"]
        last = max(said, key=lambda w: w["to"] - w["from"])
        self.assertLessEqual(abs(last["from"] - 5.1), 0.01, last)
        self.assertGreaterEqual(last["to"], 9.0)
        self.assertEqual([w["continuous"] for w in said], [False] * 4 + [True])
        # the words measured on the voice at both edges (`by`): no '~'; the bed in dB, with no stays-up word (inside
        # connected speech a window's quietest 20 ms is often the voice itself)
        (line,) = sound.under_voice_line(a, ws, [{**w, "by": ["sound", "sound"]} for w in words])
        self.assertIn(
            f" Its pauses lie from {ps[0][0]:.2f} to {ps[-1][1]:.2f} s; the speech runs from 0.30 to 9.00 s; the "
            f"words window whose words run longest (no pause or gap in it): {last['id']} {last['from']:.2f}-"
            f"{last['to']:.2f} s, its words from {max(last['from'], words[-1]['start']):.2f} to 9.00 s, bed "
            f"{last['bed_db']:.0f} dB.",
            line,
        )
        # every pause lies between words and inside the speech: the heading says it holds no lead-in or tail
        self.assertIn(
            "marked (gap), between the transcriber's words, from the first word's start to the last word's end, not a "
            "lead-in or a tail; quote this)",
            line,
        )
        # a words window that runs from a quiet stretch to well before its first word (the lead-in's gap overlapped
        # that stretch, so it is no window of its own): the line says where its words lie in it, '~' on an edge the
        # sound did not settle on the voice, and the window's own edge where a word runs past it
        win = {"id": "sound:4", "kind": "words", "from": 4.36, "to": 7.03, "bed_db": -27.0, "continuous": True}
        said = [{"start": 5.98, "end": 6.5, "by": ["bed", "sound"]}, {"start": 6.6, "end": 7.22, "by": ["sound"] * 2}]
        self.assertEqual(
            sound.reach_text({"pauses": []}, {}, [win], said),
            " The words window whose words run longest (no pause or gap in it): sound:4 4.36-7.03 s, its words from "
            "~5.98 to 7.03 s, bed -27 dB.",
        )
        # the window is picked by how long its words run, not by its own length: a motor before the voice fills the
        # longer window (as on a voiceover over a blender, 9.78-12.94 s with one word's recognizer start at 12.52 s
        # inside it), and the next window, all speech, is named
        motor = {"id": "sound:40", "kind": "words", "from": 9.78, "to": 12.94, "bed_db": -57.0, "continuous": True}
        speech = {"id": "sound:42", "kind": "words", "from": 13.06, "to": 16.0, "bed_db": -40.0, "continuous": True}
        said = [
            {"start": 12.52, "end": 12.94, "by": ["runs_on", "sound"]},
            {"start": 13.06, "end": 14.46, "by": ["sound", "joined"]},
            {"start": 14.46, "end": 16.0, "by": ["joined", "sound"]},
        ]
        self.assertEqual(
            sound.reach_text({"pauses": []}, {}, [motor, speech], said),
            " The words window whose words run longest (no pause or gap in it): sound:42 13.06-16.00 s, its words "
            "from 13.06 to 16.00 s, bed -40 dB.",
        )

    APART = [(0.3, 1.0), (1.5, 2.2), (2.7, 3.4), (3.9, 4.6), (5.1, 5.8), (6.3, 7.0), (7.5, 8.2)]

    def apart(self, name, bed):
        """The voice in seven phrases with `bed` under it: UNDER THE VOICE as scan measures it, its line, and the
        riffsheet.md sound line."""
        p, words = voice_track(name, self.APART, bed, dur=8.6)
        a = audio.measure_audio(p, words)
        (line,) = sound.under_voice_line(a, sound.measure_sound(p, words, a["quiet"]["stretches"]), words)
        A = {"audio": {"sound": a, "voice_segments": []}, "_local": {"stages": {}}}
        (md,) = [x for x in report.sound_md({"facts": {"has_audio": True}, "_words": []}, A) if "Under the voice" in x]
        return a["under_voice"], line, md

    def test_a_bed_that_comes_in_after_pauses_that_fall(self):
        """The chord comes in at 4.0 s, inside the fourth phrase: the three pauses before it fall to near silence
        (quiet stretches from the last syllable before each to the first after it) and the three after it stay up
        (gaps between the phrases, 0.03 s in from each): the two kinds lie apart in time, and both the summary's line
        and riffsheet.md say where each lies."""
        uv, line, md = self.apart("apart: a bed from 4.0 s", f"{self.CHORD}*gte(t,4.0)")
        ((k1, n1, a1, b1), (k2, n2, a2, b2)) = sound.pauses_apart(uv["pauses"])
        self.assertEqual((k1, n1, k2, n2), ("silent", 3, "continues", 3))
        for got, want in ((a1, syllables(0.3, 1.0)[-1][1]), (b1, 3.9), (a2, 4.6 + 0.03), (b2, 7.5 - 0.03)):
            self.assertAlmostEqual(got, want, delta=0.02)
        clause = f"apart in time: the 3 that fall lie from {a1:.2f} to {b1:.2f} s, the 3 that stay up from {a2:.2f} to "
        clause += f"{b2:.2f} s"
        self.assertIn(f"in 3 of 6 the level stays up; {clause}. Speech median", line)
        self.assertIn(f"3 of 6 pauses stay within 20 dB of the speech, 3 fall to near silence; {clause}); ", md)

    def test_a_bed_that_comes_and_goes_or_one_pause_apart(self):
        """The chord on and off in turn, so the pauses that stay up and those that fall interleave; and the chord only
        from 6.6 s, so only the last pause stays up (one pause is no part: the s of a last word stays up as well):
        neither line says the kinds lie apart."""
        on_off = "+".join(f"between(t,{a},{b})" for a, b in ((0.6, 1.6), (2.4, 3.6), (4.4, 5.4), (6.2, 7.2)))
        for name, bed, kinds in (
            ("apart: a bed on and off", f"{self.CHORD}*({on_off})", "csscss"),
            ("apart: a bed from 6.6 s", f"{self.CHORD}*gte(t,6.6)", "sssssc"),
        ):
            uv, line, md = self.apart(name, bed)
            self.assertEqual("".join(p[3][0] for p in uv["pauses"]), kinds, uv)
            self.assertIsNone(sound.pauses_apart(uv["pauses"]))
            self.assertNotIn("apart in time", line + md)

    def test_which_pause_lists_lie_apart(self):
        def p(*kinds):
            return [[k, k + 0.5, -40.0, kind] for k, kind in enumerate(kinds)]

        self.assertEqual(
            sound.pauses_apart(p("continues", "continues", "silent", "silent")),
            [("continues", 2, 0, 1.5), ("silent", 2, 2, 3.5)],
        )
        self.assertEqual(
            sound.pauses_apart(p("silent", "between", "silent", "between", "continues", "continues")),
            [("silent", 2, 0, 2.5), ("continues", 2, 4, 5.5)],
        )  # those in between are left out
        self.assertIsNone(sound.pauses_apart(p("silent", "continues", "continues", "continues")))  # 1 and 3
        self.assertIsNone(sound.pauses_apart(p("silent", "continues", "silent", "continues")))  # interleaved
        self.assertIsNone(sound.pauses_apart(p("silent", "silent", "silent")))  # one kind
        self.assertEqual(
            sound.apart_text(p("continues", "continues", "silent", "silent")),
            "; apart in time: the 2 that stay up lie from 0.00 to 1.50 s, the 2 that fall from 2.00 to 3.50 s",
        )

    def test_the_same_mix_quieter(self):
        """The same voice and bed 25 dB quieter (about -50 LUFS): the same rises to 10 ms, the same verdict under the
        voice and the same pulse; the voice alone 25 dB quieter still falls to near silence in its pauses. Every
        measure is set against the track's own floor and speech, none against a fixed level."""
        bed = f"{self.CHORD}+{self.HIT}"
        loud = audio.measure_audio(*voice_track("voice over a bed 8 s", self.PHRASES, bed, dur=8.4))
        quiet = audio.measure_audio(
            *voice_track("voice over a bed 8 s, quiet", self.PHRASES, bed, dur=8.4, gain_db=-25)
        )
        for e in (e for e in loud["events"] if e["type"] == "cliff_rise" and e["delta_db"] >= 20):
            near = [x for x in quiet["events"] if x["type"] == "cliff_rise" and abs(x["t"] - e["t"]) <= 0.01]
            self.assertTrue(near, e)
        self.assertEqual(quiet["under_voice"]["verdict"], loud["under_voice"]["verdict"])
        self.assertEqual(quiet["pulse"]["period_s"], loud["pulse"]["period_s"])
        self.assertGreater(quiet["pulse"]["score"], quiet["pulse"]["chance"])
        alone = audio.measure_audio(*voice_track("voice alone 8 s, quiet", self.PHRASES, dur=8.4, gain_db=-25))
        self.assertEqual(alone["under_voice"]["verdict"], "no_continuous_bed")

    def test_a_noise_floor_under_the_voice(self):
        """The voice over pink noise about 15 dB under it (a noisy room or hiss, no music): the pauses stay up, so
        something continues, but they hold no pitch and no still spectrum, and the onsets repeat at no period more
        than chance: the numbers that tell a noise floor from a music bed."""
        p, words = voice_track("voice over a noise floor 8 s", self.PHRASES, dur=8.4, floor_a=0.08)
        a, ws = self.pauses(p, words)
        uv = a["under_voice"]
        self.assertEqual(uv["verdict"], "something_continues")
        self.assertTrue(all(uv["speech_db"] - 20 <= f <= uv["speech_db"] - 10 for _, _, f, _ in uv["pauses"]), uv)
        self.assertLessEqual(max(w["pitch_stability"] for w in ws), 0.05)
        self.assertLessEqual(max(w["harmonic_ratio"] for w in ws), 0.2)
        self.assertLessEqual(a["pulse"]["score"], a["pulse"]["chance"], a["pulse"])

    def test_a_voices_own_rhythm(self):
        """A voice whose syllables come every 0.36 s like a metronome, with nothing under it: its onsets repeat more
        than chance, though its pauses fall to near silence. A pulse alone is no bed."""
        sylls = [(round(0.2 + 0.36 * k, 2), round(0.42 + 0.36 * k, 2)) for k in range(22)]
        p, words = voice_track("a regular voice", [(0.2, 8.1)], dur=8.4, sylls=sylls)
        a = audio.measure_audio(p, words)
        self.assertGreater(a["pulse"]["score"], a["pulse"]["chance"])
        k = round(a["pulse"]["period_s"] / 0.36)  # the syllables' period or a multiple of it
        self.assertAlmostEqual(a["pulse"]["period_s"], 0.36 * k, delta=0.011)
        self.assertEqual(a["under_voice"]["verdict"], "no_continuous_bed")

    def test_a_lead_in_is_not_under_the_voice(self):
        """Hits alone for 2.4 s, falling to near silence between them, then the voice over the chord and the hits: what
        lies under the voice is measured from its first word, so the hits' quiet stretches before it do not count, and
        the bed under the voice is found."""
        bed = f"{self.CHORD}*gte(t,2.4)+{self.HIT}"
        phrases = [(2.6, 3.6), (4.2, 5.4), (6.0, 7.0), (7.6, 8.2)]
        p, words = voice_track("hits, then a voice over a bed", phrases, bed, dur=8.4)
        a = audio.measure_audio(p, words)
        early = [x for x in a["quiet"]["stretches"] if x["to"] <= 2.4]
        self.assertGreaterEqual(len(early), 3)  # the hits' own quiet stretches, before the voice
        self.assertTrue(all(a0 >= 2.6 - 1e-9 for a0, _, _, _ in a["under_voice"]["pauses"]), a["under_voice"])
        self.assertEqual(a["under_voice"]["verdict"], "something_continues")

    def test_a_breath_between_words(self):
        """A gap between the transcriber's words that a breath fills (noise 12 dB under the voice, from 60 ms after the
        last syllable to 60 ms before the next): no quiet stretch, as the level is not quiet there, but a gap of its
        own: a `sound` window measured apart from the words, with no pitch held, and how the track ends is not changed
        by it."""
        breath = "0.012*(2*random(0)-1)*between(t,1.46,1.99)"
        p, words = voice_track("a breath between words", [(0.3, 1.45), (2.05, 2.9)], breath, dur=3.0)
        a = audio.measure_audio(p, words)
        self.assertFalse([x for x in a["quiet"]["stretches"] if x["from"] < 1.99 and x["to"] > 1.46])
        (g,) = a["quiet"]["gaps"]
        self.assertEqual((g["from"], g["to"]), (1.48, 2.02))
        ws = sound.measure_sound(p, words, a["quiet"]["stretches"])
        (w,) = [w for w in ws if w["kind"] == "sound" and w["from"] <= 1.5 and w["to"] >= 1.98]
        self.assertIn(w["pitch_stability"], (None, 0.0))
        self.assertGreater(w["level_db"], a["quiet"]["threshold_db"])
        self.assertNotEqual(a["end"]["state"], "sound")

    def test_a_hiss_the_level_above_60_hz_hides(self):
        """A hiss (noise above 4.5 kHz, 0.2 s) after a word, over a room's low rumble louder than it and a faint floor:
        the level above 60 Hz, which the rumble holds, calls the hiss quiet, and the stretch says its band above 4 kHz
        stands 15 dB or more over that band's floor; a pause with no hiss in it does not."""
        p = os.path.join(clips.WORK, "sounds", "hiss.wav")
        phrases = ((0.3, 1.2), (2.0, 2.8), (3.4, 4.0))
        if not os.path.exists(p):
            gate = "+".join(f"between(t,{x:g},{y:g})" for a, b in phrases for x, y in syllables(a, b))
            hiss = "highpass=f=4500,highpass=f=4500,volume=volume='between(t,1.25,1.45)':eval=frame"
            clips.ff(
                "-f", "lavfi", "-i", f"aevalsrc=exprs='{clips.VOICE}*({gate})':s=16000:d=4.4",
                "-f", "lavfi", "-i", "anoisesrc=c=brown:a=0.05:r=16000:seed=3:d=4.4,lowpass=f=150,lowpass=f=150",
                "-f", "lavfi", "-i", f"anoisesrc=c=white:a=0.01:r=16000:seed=4:d=4.4,{hiss}",
                "-f", "lavfi", "-i", "anoisesrc=c=pink:a=0.002:r=16000:seed=5:d=4.4",
                "-filter_complex", "[0:a][1:a][2:a][3:a]amix=inputs=4:normalize=0", "-ac", "1", p,
            )  # fmt: skip
        words = [{"start": a, "end": b, "word": f"w{k}"} for k, (a, b) in enumerate(phrases)]
        q = audio.measure_audio(p, words)["quiet"]
        (hiss,) = [x for x in q["stretches"] if x["from"] <= 1.3 and x["to"] >= 1.45]
        (still,) = [x for x in q["stretches"] if x["from"] <= 2.9 and x["to"] >= 3.3]
        self.assertGreaterEqual(hiss["high_db"] - q["high_floor_db"], 15)
        self.assertLess(still["high_db"] - q["high_floor_db"], 15)
        lines = "\n".join(sound.quiet_lines({"quiet": q}, True))
        self.assertIn(f"{hiss['from']:.2f}–{hiss['to']:.2f} s {hiss['level_db']:.0f} dB (high +", lines)


class EdgeTracks(unittest.TestCase):
    """Tracks that hold no sound in the mono mix: two channels that cancel (one the other inverted), and digital
    silence. Measured without failing, and said as they are."""

    def test_channels_that_cancel_and_digital_silence(self):
        d = os.path.join(clips.WORK, "sounds")
        anti, silent = os.path.join(d, "antiphase.wav"), os.path.join(d, "silent stereo.wav")
        clips.ff("-f", "lavfi", "-i", "aevalsrc=exprs='0.3*sin(2*PI*440*t)|-0.3*sin(2*PI*440*t)':s=16000:d=1.5", anti)
        clips.ff("-f", "lavfi", "-i", "anullsrc=r=16000:cl=stereo:d=1.5", silent)
        a = audio.measure_audio(anti, [])
        self.assertIn("channels cancel in the mono mix", a["quiet"]["why"])
        self.assertEqual(a["end"]["state"], "channels_cancel")
        self.assertIn("with its two channels cancelling in the mono mix", "\n".join(sound.sound_block(a, False, [])))
        a = audio.measure_audio(silent, [])
        self.assertNotIn("loudest_10ms", a["loudness"])
        self.assertEqual(a["end"]["state"], "digital_silence")
        self.assertIn("the mono mix holds digital silence only", sound.loudness_line(a))


class StopsUnderNoise(unittest.TestCase):
    """The train clip's tone bursts (0.2 s at 700 Hz every 0.5 s from 0.5) over a room's noise between 250 Hz and
    1.5 kHz, drawn as PCM. A burst cut off makes a click in the bands above and below it that rings on for a few ms
    after the stop; over digital silence the band is then louder than the whole track and is no rise (audio.OVER_DB),
    but the noise keeps the whole track up through the stop, and the bands above 4 kHz and below 60 Hz, which the
    noise leaves empty, climb at the stops (with the noise at 0.01, above 4 kHz at five of the seven; at 0.03, below
    60 Hz at all seven): a rise is only the bursts' starts."""

    def test_a_stop_is_no_rise_where_the_track_goes_on(self):
        d = os.path.join(clips.WORK, "sounds")
        on = "+".join(f"between(t,{0.5 * k:g},{0.5 * k + 0.2:g})" for k in range(1, 8))
        tone = f"aevalsrc=exprs='0.5*sin(2*PI*700*t)*({on})':s=16000:d=4"
        band = "highpass=f=250,highpass=f=250,lowpass=f=1500,lowpass=f=1500"
        mix = "[0:a][1:a]amix=inputs=2:normalize=0"
        for a in (0.003, 0.01, 0.03):
            p = os.path.join(d, f"bursts over a room {a}.wav")
            room = f"anoisesrc=c=white:a={a}:r=16000:seed=3:d=4,{band}"
            clips.ff("-f", "lavfi", "-i", tone, "-f", "lavfi", "-i", room, "-filter_complex", mix, "-c:a", "pcm_s16le",
                     p)  # fmt: skip
            rises = [e for e in audio.measure_audio(p, [])["events"] if e["type"] == "cliff_rise"]
            self.assertEqual([round(e["onset_t"], 2) for e in rises], [0.5 * k for k in range(1, 8)], (a, rises))


class Scan(unittest.TestCase):
    """What scan writes (sound.json, the windows sound:N) and prints (SOUND WINDOWS)."""

    def test_written_listed_and_printed(self):
        d = os.path.join(clips.WORK, "scan sound")
        r = cs("scan", CLIPS["main"], "--out", d, "--transcript", CLIPS["main_transcript"])
        ok(self, r)
        ws = json.loads(read(os.path.join(d, "sound.json")))
        self.assertEqual([w["id"] for w in ws], [f"sound:{n}" for n in range(1, len(ws) + 1)])
        # the clip's tone holds the level everywhere, so no stretch is quiet: the gaps between the two words are
        # `sound` windows (no word, and the level is not quiet there)
        self.assertEqual([w["kind"] for w in ws], ["sound", "words", "sound", "words", "sound"])
        for w in ws:
            self.assertEqual(
                set(w),
                {"id", "kind", "from", "to", "level_db", "bed_db", "continuous", "bands", "pitch_stability"}
                | {"pitch_hz", "harmonic_ratio", "transient", "unresolved"}
                | ({"in_word"} if w["kind"] == "pause" else set()),
            )
            self.assertEqual(set(w["bands"]), {"sub", "low", "mid", "high", "side"})
        for w in ws:  # the 440 Hz tone, in every window
            self.assertEqual(w["pitch_hz"][0], 440)
        for w in ws[::2]:  # the main clip's tone holds under its two words
            self.assertEqual(w["continuous"], True)
            self.assertGreaterEqual(w["pitch_stability"], 0.95)
            self.assertGreaterEqual(w["harmonic_ratio"], 0.95)
        self.assertIn("track ", r.stdout.split("NEXT")[1])  # the follow-up commands it names include `track`
        block = r.stdout.split("\nSOUND WINDOWS (")[1].split("\n\n")[0]
        self.assertIn("channels: one, or two the same", r.stdout)  # a mono track: no side printed
        for w in ws:
            text = sound.window_text(w, mono=True)
            self.assertIn(f"{w['id']:<9} {w['kind']:<7} {w['from']:.2f}–{w['to']:.2f} s  {text}", block)
        self.assertIn("SOUND WINDOWS", read(os.path.join(d, "summary.txt")))
        # UNDER THE VOICE's pauses here are the three gaps (the tone stays up in each): each listed apart with its
        # own window's numbers, the tone's 440 Hz period among them
        gaps = "; ".join(
            f"{w['id']} {w['from']:.2f}-{w['to']:.2f} s pitch stability 1.00, harmonic ratio 1.00, period 440-440 Hz "
            "(middle half)"
            for w in ws[::2]
        )
        self.assertIn(
            f"Gaps among the pauses that stay up, apart (a breath or words the recognizer missed can hold a gap up): "
            f"{gaps}.\n",
            r.stdout,
        )
        # one gap lies between the words (2.30-3.40 s): the lead-in and tail are measured too, and the line says so
        self.assertIn(
            "between the transcriber's words (fewer than 3 lie from the first word's start to the last word's end: the "
            "lead-in and tail too); quote this)",
            r.stdout,
        )
        # the words window whose words run longest is the one around `world` (3.00-3.40 s), and scan passes the words
        # in, so the line says where they lie in it, each edge marked '~' as the speech times are the recognizer's here
        w = max((w for w in ws if w["kind"] == "words"), key=lambda w: w["to"] - w["from"])
        self.assertIn(
            "Its pauses lie from 0.00 to 6.00 s; the speech runs from 2.30 to 3.40 s; the words window whose words run "
            f"longest (no pause or gap in it): {w['id']} {w['from']:.2f}-{w['to']:.2f} s, its words from ~3.00 to "
            f"~3.40 s, bed {w['bed_db']:.0f} dB. Gaps",
            r.stdout,
        )
        # a scan of a video with no audio into the same folder leaves no sound windows behind
        ok(self, cs("scan", CLIPS["split"], "--out", d))
        self.assertFalse(os.path.exists(os.path.join(d, "sound.json")))
        shutil.rmtree(d)

    def test_without_words_the_track_is_one_window(self):
        d = os.path.join(clips.WORK, "scan sound no words")
        r = cs("scan", CLIPS["main"], "--out", d)
        ok(self, r)
        (w,) = json.loads(read(os.path.join(d, "sound.json")))
        self.assertEqual((w["kind"], w["from"], w["continuous"]), ("sound", 0.0, True))
        self.assertIn("`quiet`: no words are known", r.stdout)
        shutil.rmtree(d)


class Speed(unittest.TestCase):
    def test_a_minute_takes_seconds(self):
        """A minute of a chord with clicks over noise is measured in a few seconds (about 1 s here)."""
        p = os.path.join(clips.WORK, "sounds", "minute.m4a")
        clips.ff(
            "-f",
            "lavfi",
            "-i",
            f"aevalsrc='0.5*({CHORD})+{CLICKS}':s=44100:d=60",
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=c=pink:a=0.02:d=60:r=44100:seed=5",
            "-filter_complex",
            "[0:a][1:a]amix=inputs=2:normalize=0",
            "-c:a",
            "aac",
            p,
        )
        t0 = time.time()
        (w,) = sound.measure_sound(p, [], [])
        took = time.time() - t0
        self.assertLess(took, 10, took)
        self.assertEqual(len(w["transient"]), 119)  # every click but the first, at 0 s
