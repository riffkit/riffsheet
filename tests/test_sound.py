"""Sound windows (sound.json) and the SOUND block's measures: numbers that tell drawn sounds apart, and what scan
writes and prints.

Each sound is drawn with ffmpeg's own sources, so what it is made of is known: a held chord, noise of
three colors, digital silence, clicks at known times (over silence and over the chord), a voice-like harmonic
sound with pauses at known times over a room's floor, with a low boom in a pause, a short tonal pop over it, or a
bed with a regular low hit under it, and tracks that end in sound, in a fade or in digital silence; and, when a
speech synthesizer is on the machine, a voice with known pauses, alone and over the chord or noise. The tests
assert that the numbers keep these apart by wide margins, and the times to the 10 ms the levels are read on.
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
        # a stretch between quiet ones that holds no transcriber's word is sound, not words
        w = sound.windows(words, 3.0, [{"from": 1.42, "to": 1.6}, {"from": 1.7, "to": 1.98}])
        self.assertEqual([x[:3] for x in w][2], ["sound", 1.6, 1.7])

    def test_speech_to_the_edges_and_no_pause(self):
        w = sound.windows([{"start": 0.0, "end": 2.0}], 2.0, [])
        self.assertEqual(w, [["words", 0.0, 2.0]])

    def test_without_words_sound_and_quiet(self):
        w = sound.windows([], 4.0, [{"from": 1.0, "to": 1.5}, {"from": 3.5, "to": 4.1}])
        kinds = [["sound", 0.0, 1.0], ["quiet", 1.0, 1.5], ["sound", 1.5, 3.5], ["quiet", 3.5, 4.0]]
        self.assertEqual(w, kinds)
        self.assertEqual(sound.windows([], 2.0, []), [["sound", 0.0, 2.0]])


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
        dur = cls.dur = round(t - 0.6 + 0.3, 3)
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
        for w in self.pauses(""):
            self.assertEqual(w["continuous"], False)
            self.assertLessEqual(w["bed_db"], -60)
            self.assertLessEqual(w["level_db"], -45)  # its edges hold the voice's last and first 10 ms at most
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


def voice_track(name, phrases, extra="", dur=3.0, floor=True, fade=None):
    """A voice-like sound (clips.VOICE) speaking in syllables over each phrase, over a room's floor (pink noise about
    -60 dB; when `floor` is a time, only until then, digital silence after it), plus `extra` (an aevalsrc expression),
    faded out over `fade` (start, length) when given; written once as a 16 kHz wav. The transcriber's words are the
    phrases."""
    if name not in SOUNDS:
        gate = "+".join(f"between(t,{x:g},{y:g})" for a, b in phrases for x, y in syllables(a, b)) or "0"
        expr = f"{clips.VOICE}*({gate})" + (f"+{extra}" if extra else "")
        path = os.path.join(clips.WORK, "sounds", name + ".wav")
        noise = f"anoisesrc=c=pink:a=0.002:r=16000:seed=9:d={dur:g}"
        if floor is not True:  # the floor stops at `floor` s: digital silence after it
            noise += f",atrim=end={floor:g},apad=whole_dur={dur:g}"
        mix = "[0:a][1:a]amix=inputs=2:normalize=0" + (f",afade=t=out:st={fade[0]:g}:d={fade[1]:g}" if fade else "")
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

    def test_a_bed_with_a_regular_hit_under_the_voice(self):
        """The same voice over a bed: a soft chord and a 55 Hz hit every 0.45 s (each from the wave's zero, so it
        clicks nowhere). The pauses stay up, and the onsets repeat every 0.45 s, above chance."""
        bed = (
            "0.02*(sin(2*PI*220*t)+sin(2*PI*277.2*t)+sin(2*PI*329.6*t))"
            "+0.25*sin(2*PI*55*mod(t-0.1,0.45))*exp(-25*mod(t-0.1,0.45))*gte(t,0.1)"
        )
        p, words = voice_track("voice over a bed 8 s", self.PHRASES, bed, dur=8.4)
        a = audio.measure_audio(p, words)
        self.assertEqual(a["under_voice"]["verdict"], "something_continues")
        pl = a["pulse"]
        self.assertAlmostEqual(pl["period_s"], 0.45, delta=0.011)
        self.assertGreater(pl["score"], pl["chance"])

    def test_how_a_track_ends(self):
        """Ending mid-sound, in a fade, and in digital silence."""
        p, words = voice_track("ends speaking", [(0.3, 2.0), (2.1, 3.0)], f"{clips.VOICE}*gte(t,2.1)")
        e = audio.measure_audio(p, words)["end"]
        self.assertEqual(e["state"], "sound")
        self.assertGreater(e["last_20ms_db"], -40)
        p, words = voice_track("ends in a fade", [(0.3, 3.0)], fade=(2.5, 0.5))
        e = audio.measure_audio(p, words)["end"]
        self.assertEqual(e["last_100ms_db"], sorted(e["last_100ms_db"], reverse=True))
        self.assertGreaterEqual(e["last_100ms_db"][0] - e["last_100ms_db"][-1], 15)
        p, words = voice_track("ends in digital silence", [(0.3, 2.0)], floor=2.2)
        e = audio.measure_audio(p, words)["end"]
        self.assertEqual(e["state"], "digital_silence")
        self.assertAlmostEqual(e["from_s"], 2.2, delta=0.01)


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
        block = r.stdout.split("\nSOUND WINDOWS (")[1].split("\n\n")[0]
        self.assertIn("channels: one, or two the same", r.stdout)  # a mono track: no side printed
        for w in ws:
            text = sound.window_text(w, mono=True)
            self.assertIn(f"{w['id']:<9} {w['kind']:<7} {w['from']:.2f}–{w['to']:.2f} s  {text}", block)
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
