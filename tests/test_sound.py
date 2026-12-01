"""Sound windows (sound.json): numbers that tell drawn sounds apart, and what scan writes and prints.

Each sound is drawn with ffmpeg's own sources, so what it is made of is known: a held chord, noise of
three colors, digital silence, clicks at known times (over silence and over the chord), and, when a speech
synthesizer is on the machine, a voice with known pauses, alone and over the chord or noise. The tests
assert that the numbers keep these apart by wide margins, not exact values.
"""

import json
import os
import shutil
import sys
import time
import unittest
import wave

from tests import clips
from tests.clips import CLIPS, cs, ok, read

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
from riffsheet_lib import audio, hearing, ledger, sound  # noqa: E402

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
    """The windows of a drawn sound, measured as scan measures them (silences from the SOUND block's levels)."""
    p = SOUNDS[name]
    times, db = audio.rms_series(p, audio.track_end(p))
    return sound.measure_sound(p, list(words), audio.silences(times, db))


def numbers(ws, key):
    return [w[key] for w in ws if w[key] is not None]


class Windows(unittest.TestCase):
    """How the track is cut into windows (no ffmpeg)."""

    def test_pauses_and_stretches_of_words_cover_the_track(self):
        words = [{"start": 0.5, "end": 1.0}, {"start": 1.05, "end": 1.4}, {"start": 2.0, "end": 2.6}]
        w = sound.windows(words, 3.0, [])
        self.assertEqual([x[0] for x in w], ["pause", "words", "pause", "words", "pause"])
        spans = [(round(a, 2), round(b, 2)) for _, a, b, _, _ in w]
        # each pause from the end of the word before to the start of the word after: the words' own edges
        self.assertEqual(spans, [(0.0, 0.5), (0.5, 1.4), (1.4, 2.0), (2.0, 2.6), (2.6, 3.0)])
        # the pauses are measured where UNDER THE VOICE measures them
        self.assertEqual([(x[3], x[4]) for x in w if x[0] == "pause"], audio.pause_spans(words, 3.0))
        # the words between them are measured whole, a gap of 0.05 s (too short for a pause) inside them
        self.assertEqual((w[1][3], w[1][4]), (w[1][1], w[1][2]))

    def test_speech_to_the_edges_and_no_pause(self):
        w = sound.windows([{"start": 0.0, "end": 2.0}], 2.0, [])
        self.assertEqual([x[:3] for x in w], [["words", 0.0, 2.0]])

    def test_without_words_sound_and_silences(self):
        w = sound.windows([], 4.0, [(1.0, 1.5), (3.5, 4.1)])
        kinds = [["sound", 0.0, 1.0], ["silence", 1.0, 1.5], ["sound", 1.5, 3.5], ["silence", 3.5, 4.0]]
        self.assertEqual([x[:3] for x in w], kinds)
        self.assertEqual([round(x[3], 2) for x in w], [0.03, 1.03, 1.53, 3.53])  # 0.03 s in from each edge
        self.assertEqual([x[:3] for x in sound.windows([], 2.0, [])], [["sound", 0.0, 2.0]])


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
        (w,) = self.w["silence"]
        self.assertEqual((w["kind"], w["continuous"], w["transient"]), ("silence", False, []))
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
        # over silence the clicks stand alone: each is a stretch of sound between silences
        self.assertEqual([w["kind"] for w in self.w["clicks"]].count("silence"), len(CLICK_TIMES) + 1)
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


class Voice(unittest.TestCase):
    """A synthesized voice with known pauses, alone and over a bed: the pauses tell the beds apart."""

    @classmethod
    def setUpClass(cls):
        # like a missing ffmpeg: skipped on a machine without one, a failure where everything is required
        if not hearing.synthesizer():
            why = "no speech synthesizer on PATH (say, espeak-ng, espeak)"
            if os.environ.get("RIFFSHEET_REQUIRE_FFMPEG"):
                raise RuntimeError(why + ", and RIFFSHEET_REQUIRE_FFMPEG=1 requires every program the tests use")
            raise unittest.SkipTest(why)
        d = os.path.join(clips.WORK, "voice")
        os.makedirs(d, exist_ok=True)
        cls.words, t, parts = [], 0.3, []
        for i, text in enumerate(("Look at this.", "Nobody tells you", "how easy it is.")):
            p = os.path.join(d, f"phrase {i}.wav")
            hearing.synthesize(text, p, os.path.join(d, "tmp.wav"))
            with wave.open(p) as f:
                n = f.getnframes() / f.getframerate()
            cls.words.append({"start": round(t, 3), "end": round(t + n, 3), "word": text})
            parts.append((p, t))
            t += n + 0.6  # 0.6 s between phrases
        dur = round(t - 0.6 + 0.3, 3)
        args, mix = [], []
        for k, (p, at) in enumerate(parts):
            args += ["-i", p]
            mix.append(f"[{k}:a]adelay={round(at * 1000)}:all=1[a{k}]")
        mix.append("".join(f"[a{k}]" for k in range(len(parts))) + f"amix=inputs={len(parts)}:normalize=0[v]")
        beds = {
            "": "anullsrc=r=16000:cl=mono",
            " over the chord": f"aevalsrc='0.15*({CHORD})':s=16000",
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

    def pauses(self, name):
        return [w for w in self.w[name] if w["kind"] == "pause"]

    def test_windows_alternate(self):
        for name, ws in self.w.items():
            self.assertEqual([w["kind"] for w in ws], ["pause", "words"] * 3 + ["pause"], name)

    def test_a_voice_alone_falls_to_silence_in_its_pauses(self):
        for w in self.pauses(""):
            self.assertEqual(w["continuous"], False)
            self.assertLessEqual(w["bed_db"], -60)
            self.assertEqual((w["pitch_stability"], w["harmonic_ratio"], w["transient"]), (None, None, []))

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
            uv = audio.under_voice(audio.mono_16k(p, audio.track_end(p)), self.words)["pauses"]
            self.assertEqual(
                [[w["bed_db"], w["continuous"]] for w in self.pauses(name)],
                [[f, {"silent": False, "continues": True}.get(k)] for _, _, f, k in uv],
            )


class Scan(unittest.TestCase):
    """What scan writes (sound.json, the ledger's sound:N items) and prints (SOUND WINDOWS)."""

    def test_written_listed_and_printed(self):
        d = os.path.join(clips.WORK, "scan sound")
        r = cs("scan", CLIPS["main"], "--out", d, "--transcript", CLIPS["main_transcript"])
        ok(self, r)
        ws = json.loads(read(os.path.join(d, "sound.json")))
        self.assertEqual([w["id"] for w in ws], [f"sound:{n}" for n in range(1, len(ws) + 1)])
        self.assertEqual([w["kind"] for w in ws], ["pause", "words", "pause", "words", "pause"])
        for w in ws:
            self.assertEqual(
                set(w),
                {"id", "kind", "from", "to", "bed_db", "continuous", "pitch_stability", "harmonic_ratio"}
                | {"transient", "unresolved"},
            )
        for w in ws[::2]:  # the main clip's tone holds under its two words
            self.assertEqual(w["continuous"], True)
            self.assertGreaterEqual(w["pitch_stability"], 0.95)
            self.assertGreaterEqual(w["harmonic_ratio"], 0.95)
        items = {it["id"]: it for it in ledger.load(d) if it["id"].startswith("sound:")}
        self.assertEqual(list(items), [w["id"] for w in ws])
        self.assertEqual([items[w["id"]]["time"] for w in ws], [[w["from"], w["to"]] for w in ws])
        self.assertEqual({it["kind"] for it in items.values()}, {"sound"})
        self.assertEqual(
            [items[w["id"]]["values"] for w in ws],
            [ledger.item("x", "sound", (0, 1), "", sound.window_values(w))["values"] for w in ws],
        )
        # scan starts the ledger over before it adds them: its own items stay, the sound windows after them
        ids = [it["id"] for it in ledger.load(d)]
        cams = [f"camera:S{k}" for k in range(1, 4)]
        self.assertEqual(ids, ["cut:1", "cut:2", "line:L0"] + cams + list(items))
        self.assertIn(f"LEDGER (ledger.json): {len(ids)} measured item(s) the analysis accounts for (2 cut, 1 line, "
                      f"3 camera, {len(ws)} sound); `text`, `element` and `track` add theirs", r.stdout)  # fmt: skip
        self.assertIn("track ", r.stdout.split("NEXT")[1])  # the follow-up commands it names include `track`
        block = r.stdout.split("SOUND WINDOWS")[1].split("\n\n")[0]
        for w in ws:
            self.assertIn(f"{w['id']:<9} {w['kind']:<7} {w['from']:.2f}–{w['to']:.2f} s  {sound.window_text(w)}", block)
        self.assertIn("SOUND WINDOWS", read(os.path.join(d, "summary.txt")))
        # a scan of a video with no audio into the same folder leaves no sound windows behind
        ok(self, cs("scan", CLIPS["split"], "--out", d))
        self.assertFalse(os.path.exists(os.path.join(d, "sound.json")))
        self.assertEqual([it for it in ledger.load(d) if it["id"].startswith("sound:")], [])
        shutil.rmtree(d)

    def test_without_words_the_track_is_one_window(self):
        d = os.path.join(clips.WORK, "scan sound no words")
        r = cs("scan", CLIPS["main"], "--out", d)
        ok(self, r)
        (w,) = json.loads(read(os.path.join(d, "sound.json")))
        self.assertEqual((w["kind"], w["from"], w["continuous"]), ("sound", 0.0, True))
        self.assertIn("with no words known", r.stdout)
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
