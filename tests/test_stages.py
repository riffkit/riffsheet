"""`check` and the optional stages: what this machine can do, and a riffsheet that says what did not run."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from tests import clips
from tests.clips import CLIPS, TOOL, cs, index, judgment, ok, read, refused

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
import riffsheet_lib.capabilities as caps  # noqa: E402
from riffsheet_lib import build, report, transcript  # noqa: E402

from tests.test_build_checks import prose, state  # noqa: E402


def setUpModule():
    clips.setUpModule()


def without_faster_whisper(*args, env=None):
    """Run the tool with faster-whisper unimportable, whether or not it is installed here."""
    argv = [TOOL] + [str(a) for a in args]
    code = (
        "import runpy, sys; sys.modules['faster_whisper'] = None; "
        f"sys.argv = {argv!r}; runpy.run_path(sys.argv[0], run_name='__main__')"
    )
    return subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, env=env)


def empty_home():
    """An environment whose home and Hugging Face cache are empty folders: nothing is prepared."""
    home = tempfile.mkdtemp(prefix="riffsheet-home-", dir=clips.WORK)
    env = dict(os.environ, HOME=home, HF_HOME=os.path.join(home, "hf"))
    for k in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "XDG_CACHE_HOME"):
        env.pop(k, None)
    return home, env


class Check(unittest.TestCase):
    def test_nothing_prepared(self):
        home, env = empty_home()
        r = without_faster_whisper("check", CLIPS["main"], "--json", env=env)
        ok(self, r)
        R = json.loads(r.stdout)
        self.assertEqual(R["ffmpeg"]["state"], "ready")
        self.assertEqual(R["ffmpeg"]["filters_missing"], [])
        sp, hc = R["capabilities"]
        self.assertEqual((sp["id"], sp["state"], hc["id"]), ("speech_recognition", "missing", "hearing_check"))
        # facts only: no verdict on whether this video needs it
        self.assertNotIn("verdict", R)
        self.assertNotIn("not_for_this_video", sp)
        # the package and the model, each with its measured size, time, the network and nothing sent
        self.assertEqual([c["download_mb"] for c in sp["cost"]], [caps.SPEECH_PACKAGE_DOWNLOAD_MB, 486])
        self.assertTrue(all(c["network"] and not c["sends_media"] and c["time"] for c in sp["cost"]))
        venv = os.path.join(home, ".riffsheet", "venv")
        vpy = shlex.quote(os.path.join(venv, "bin", "python"))
        self.assertIn("-m venv " + shlex.quote(venv), sp["prepare"][0])
        self.assertEqual(sp["prepare"][1], f"{vpy} -m pip install faster-whisper")
        self.assertTrue(sp["prepare"][2].endswith("transcribe VIDEO --out T.json --download"), sp["prepare"])
        self.assertTrue(sp["prepare"][2].startswith(f"{vpy} -I "), sp["prepare"])
        # removing takes away what preparing adds: the environment and the model
        self.assertEqual(len(sp["remove"]), 2)
        self.assertIn("knows nothing about other tools", R["covers"])
        # the same as text
        r = without_faster_whisper("check", CLIPS["main"], env=env)
        ok(self, r)
        self.assertIn("speech recognition (optional; the tool's tested path", r.stdout)
        self.assertIn("): MISSING", r.stdout)
        self.assertIn(f"about {caps.SPEECH_PACKAGE_DOWNLOAD_MB} MB to download", r.stdout)
        self.assertIn("sends no audio or video anywhere", r.stdout)
        self.assertNotIn("VERDICT", r.stdout)
        self.assertNotIn("needed", r.stdout)
        self.assertTrue(r.stdout.rstrip().endswith(R["covers"]), r.stdout[-300:])

    def test_no_audio_track_is_a_plain_exclusion(self):
        _, env = empty_home()
        R = json.loads(without_faster_whisper("check", CLIPS["split"], "--json", env=env).stdout)
        self.assertEqual(
            R["capabilities"][0]["not_for_this_video"], "the video has no audio track: there is nothing to transcribe"
        )

    def test_removing_lists_only_what_preparing_adds(self):
        home, env = empty_home()
        snap = os.path.join(home, "hf", "hub", "models--Systran--faster-whisper-small", "snapshots", "abc")
        os.makedirs(snap)
        with open(os.path.join(snap, "model.bin"), "wb") as f:
            f.write(b"0" * 1000)
        sp = json.loads(without_faster_whisper("check", "--json", env=env).stdout)["capabilities"][0]
        # the model is here: preparing downloads only the package, and removing deletes only its environment
        self.assertEqual([c["download_mb"] for c in sp["cost"]], [caps.SPEECH_PACKAGE_DOWNLOAD_MB])
        self.assertEqual(sp["remove"], ["rm -rf " + shlex.quote(os.path.join(home, ".riffsheet", "venv"))])

    def test_found_in_the_suggested_environment_and_model_in_cache(self):
        home, env = empty_home()
        venv = os.path.join(home, ".riffsheet", "venv")
        pkg = os.path.join(venv, "lib", "python3.9", "site-packages", "faster_whisper")
        os.makedirs(pkg)
        open(os.path.join(pkg, "__init__.py"), "w").close()
        os.makedirs(os.path.join(venv, "bin"))
        open(os.path.join(venv, "bin", "python"), "w").close()
        snap = os.path.join(home, "hf", "hub", "models--Systran--faster-whisper-small", "snapshots", "abc")
        os.makedirs(snap)
        with open(os.path.join(snap, "model.bin"), "wb") as f:
            f.write(b"0" * 1000)
        R = json.loads(without_faster_whisper("check", "--json", env=env).stdout)
        sp = R["capabilities"][0]
        self.assertEqual((sp["state"], sp["cost"], sp["prepare"], sp["remove"]), ("partial", [], [], []))
        self.assertTrue(sp["run_with"].startswith(shlex.quote(os.path.join(venv, "bin", "python")) + " -I "))
        self.assertIn("installed in " + venv, sp["facts"][0])

    def test_every_listed_filter_is_used(self):
        src = "".join(read(p) for p in clips.SOURCES if not p.endswith("capabilities.py"))
        for f in caps.FFMPEG_FILTERS:
            self.assertRegex(src, r"[\"',;\]\[ ]%s[=,;\[\"]" % re.escape(f), f)

    def test_a_missing_drawtext_says_what_the_build_lacks(self):
        """An ffmpeg without drawtext (as Homebrew's ffmpeg formula is built) is told what it lacks: freetype."""
        fake = tempfile.mkdtemp(prefix="riffsheet-ffmpeg-", dir=clips.WORK)
        listed = "".join(f" ... {f} V->V x\n" for f in caps.FFMPEG_FILTERS if f != "drawtext")
        with open(os.path.join(fake, "ffmpeg"), "w", encoding="utf-8") as f:
            # its -version line, or its -filters list after the --- line, without drawtext
            script = ["#!/bin/sh", 'case "$*" in', "*-version*) echo 'ffmpeg version 8.0';;"]
            f.write("\n".join(script + [f"*) printf ' ---\\n{listed}';;", "esac", ""]))
        os.chmod(os.path.join(fake, "ffmpeg"), 0o755)
        os.symlink(shutil.which("ffprobe"), os.path.join(fake, "ffprobe"))
        r = cs("check", "--json", env=dict(os.environ, PATH=fake + os.pathsep + os.environ["PATH"]))
        ok(self, r)
        ff = json.loads(r.stdout)["ffmpeg"]
        self.assertEqual((ff["state"], ff["filters_missing"]), ("missing", ["drawtext"]))
        why = "this ffmpeg lacks the filter(s) drawtext: drawtext needs ffmpeg built with freetype"
        if sys.platform == "darwin":
            why += ", as Homebrew's ffmpeg-full formula is on macOS and its ffmpeg formula is not"
        self.assertEqual(ff["problems"], [why])


class Stages(unittest.TestCase):
    """Every optional stage ends ran, failed or not_run, and the riffsheet says so."""

    def test_transcribe_leaves_a_record_of_why(self):
        t = os.path.join(clips.WORK, "t missing.json")
        refused(self, without_faster_whisper("transcribe", CLIPS["main"], "--out", t), "faster-whisper")
        rec = json.loads(read(t))
        self.assertEqual(rec["segments"], [])
        self.assertEqual(rec["stage"]["state"], "not_run")
        self.assertIn("faster-whisper package is not installed", rec["stage"]["why"])
        d = os.path.join(clips.WORK, "scan with record")
        r = cs("scan", CLIPS["main"], "--out", d, "--transcript", t)
        ok(self, r)
        ix = index(d)
        self.assertEqual(ix["stages"]["speech_recognition"], rec["stage"])
        self.assertIsNone(ix["transcript_meta"])
        self.assertIn("NOT IN THIS SCAN: Speech recognition did not run: the faster-whisper", r.stdout)
        refused(self, cs("transcribe", CLIPS["split"], "--out", t), "no audio stream")
        self.assertEqual(json.loads(read(t))["stage"], {"state": "not_run", "why": "the video has no audio track"})

    def test_a_record_with_words_is_refused(self):
        t = os.path.join(clips.WORK, "t bad record.json")
        with open(t, "w", encoding="utf-8") as f:
            json.dump({"segments": [{"start": 0, "end": 1, "text": "hi"}], "stage": {"state": "failed", "why": "x"}}, f)
        refused(self, cs("scan", CLIPS["main"], "--out", os.path.join(clips.WORK, "y"), "--transcript", t), "holds no")

    def test_ran_with_a_transcript(self):
        d = clips.scan("main", "--transcript", CLIPS["main_transcript"])
        sp = index(d)["stages"]["speech_recognition"]
        self.assertEqual(
            sp, {"state": "ran", "by": "a transcript given to scan that does not say what made it", "tested": None}
        )
        d = os.path.join(clips.WORK, "scan main transcript by")
        r = cs(
            "scan",
            CLIPS["main"],
            "--out",
            d,
            "--transcript",
            CLIPS["main_transcript"],
            "--transcript-by",
            "other-asr large",
        )
        ok(self, r)
        self.assertEqual(
            index(d)["stages"]["speech_recognition"], {"state": "ran", "by": "other-asr large", "tested": False}
        )
        self.assertIn(
            "TRANSCRIPT: The spoken words were transcribed by other-asr large, not by the tool's tested path",
            r.stdout,
        )
        refused(self, cs("scan", CLIPS["main"], "--out", d, "--transcript-by", "x"), "--transcript-by")

    def test_tested_path_is_transcribe_with_the_default_model(self):
        info = {"has_audio": True}
        for model, by, tested in (
            ("faster-whisper small (int8, cpu)", None, True),
            ("faster-whisper medium (int8, cpu)", None, False),
            ("faster-whisper small (int8, cpu)", "the person's own transcript", False),
            ("other-asr-1", None, False),
        ):
            st = caps.speech_stage(info, {"model": model}, by)
            self.assertEqual((st["state"], st["tested"]), ("ran", tested), (model, by))
        self.assertEqual(
            caps.speech_stage(info, {"model": "other-asr-1"})["by"], "other-asr-1 (as the transcript names it)"
        )
        # a record written while 0.2.0 was in development, without `tested`, gets it from `by`
        old = {"stages": {"speech_recognition": {"state": "ran", "by": "faster-whisper small (int8, cpu)"}}}
        self.assertTrue(caps.stages_of(old)["speech_recognition"]["tested"])

    def test_a_recognizer_that_stops_while_running_failed(self):
        """Present but failing at run time is `failed`, told apart from not installed (`not_run`)."""
        t = os.path.join(clips.WORK, "t broken.json")
        model_dir = tempfile.mkdtemp(prefix="riffsheet-model-", dir=clips.WORK)
        argv = [TOOL, "transcribe", CLIPS["main"], "--out", t]
        code = (
            "import runpy, sys, types\n"
            "np = types.ModuleType('numpy'); np.int16 = np.float32 = None\n"
            "class A:\n"
            "    def __init__(s, b): s.n = len(b) // 2\n"
            "    def astype(s, t): return s\n"
            "    def __truediv__(s, x): return s\n"
            "    def __len__(s): return s.n\n"
            "np.frombuffer = lambda b, t: A(b)\n"
            "fw = types.ModuleType('faster_whisper')\n"
            f"fw.download_model = lambda *a, **k: {model_dir!r}\n"
            "def broken(*a, **k): raise RuntimeError('unable to open file model.bin')\n"
            "fw.WhisperModel = broken\n"
            "sys.modules.update(numpy=np, faster_whisper=fw)\n"
            f"sys.argv = {argv!r}; runpy.run_path(sys.argv[0], run_name='__main__')\n"
        )
        r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
        refused(self, r, "faster-whisper stopped with RuntimeError")
        st = json.loads(read(t))["stage"]
        self.assertEqual(st["state"], "failed")
        (line,) = caps.stage_lines({"speech_recognition": st}, {"has_audio": True})
        self.assertTrue(line.startswith("Speech recognition was there but failed while running: faster-whisper"), line)

    def test_no_audio_track(self):
        sp = index(clips.scan("split"))["stages"]["speech_recognition"]
        self.assertEqual(sp, {"state": "not_run", "why": "the video has no audio track"})

    def test_riffsheet_without_speech_recognition(self):
        d = os.path.join(clips.WORK, "scan main untranscribed")
        r = cs("scan", CLIPS["main"], "--out", d)
        ok(self, r)
        self.assertIn("NOT IN THIS SCAN: Speech recognition did not run: no transcript was made", r.stdout)
        self.assertIn("loudness events (speech not transcribed", r.stdout)
        self.assertNotIn("with no word under them", r.stdout)
        ok(self, cs("text", d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap"))
        ok(self, cs("element", d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"))
        sheet = cs("build", d)
        ok(self, sheet)
        self.assertIn("no transcript words: speech recognition did not run: no transcript was made", sheet.stdout)
        states = json.loads(read(os.path.join(d, "look", "cap.json")))["states"]
        ids = [next(s["id"] for s in states if s["on"] == t) for t in (2.3, 3.0)]

        def run(name, what_happens):
            j = judgment("Bars stand still.", *ids)
            j.pop("lines")
            j["captions"][0].pop("voice_anchor")
            j["captions"][0]["semantic"] = "a caption"
            j["segments"][1]["text"] = "Bars stand still; a hard cut at 00:04.0."
            j["report"]["what_happens"] = what_happens
            p = os.path.join(clips.WORK, name + ".json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(j, f)
            out = os.path.join(clips.WORK, "build " + name)
            return cs("build", d, "--judgment", p, "--out", out), out

        r, _ = run("untranscribed claim", "Three pictures in turn; nobody speaks.")
        self.assertIn("'nobody speaks', but the speech was not transcribed", r.stdout)
        r, out = run("untranscribed", "Three pictures in turn.")
        ok(self, r)
        self.assertIn("CHECKS: all passed", r.stdout)
        self.assertIn("speaking none (speech not transcribed)", r.stdout)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        self.assertEqual(A["_local"]["stages"]["speech_recognition"]["state"], "not_run")
        self.assertEqual(A["metadata"]["_src"]["speaking_mode"], "cannot_judge_locally")
        md = read(os.path.join(out, "riffsheet.md")).splitlines()
        self.assertTrue(md[2].startswith("**Verification.** "), md[2])  # first under the title, then the headline
        self.assertIn("· speech not transcribed", md[4])
        self.assertNotIn("no speech", "\n".join(md))
        self.assertTrue(md[6].startswith("**Sound.** Not judged: no hearing check was taken"), md[6])
        self.assertTrue(md[8].startswith("**Not in this analysis.** Speech recognition did not run:"), md[8])
        self.assertIn("whether anyone speaks is not known", md[8])


def fake_transcribe(t, *extra, no_speech=0.412):
    """`transcribe` on the main clip with a stand-in for faster-whisper that returns the main clip's two
    words in one segment with the given no-speech probability, and detects a language at 0.396."""
    model_dir = tempfile.mkdtemp(prefix="riffsheet-model-", dir=clips.WORK)
    argv = [TOOL, "transcribe", CLIPS["main"], "--out", t] + list(extra)
    code = (
        "import runpy, sys, types\n"
        "N = types.SimpleNamespace\n"
        "np = types.ModuleType('numpy'); np.int16 = np.float32 = None\n"
        "class A:\n"
        "    def __init__(s, b): s.n = len(b) // 2\n"
        "    def astype(s, t): return s\n"
        "    def __truediv__(s, x): return s\n"
        "    def __len__(s): return s.n\n"
        "np.frombuffer = lambda b, t: A(b)\n"
        "class Model:\n"
        "    def __init__(s, *a, **k): pass\n"
        "    def transcribe(s, audio, language=None, **k):\n"
        "        ws = [N(start=2.3, end=2.6, word=' hello', probability=0.9),\n"
        "              N(start=3.0, end=3.4, word=' world', probability=0.9)]\n"
        f"        seg = N(start=2.3, end=3.4, text=' hello world', no_speech_prob={no_speech!r}, words=ws)\n"
        "        return iter([seg]), N(language=language or 'en', language_probability=1 if language else 0.396)\n"
        "fw = types.ModuleType('faster_whisper')\n"
        f"fw.download_model = lambda *a, **k: {model_dir!r}\n"
        "fw.WhisperModel = Model\n"
        "sys.modules.update(numpy=np, faster_whisper=fw)\n"
        f"sys.argv = {argv!r}; runpy.run_path(sys.argv[0], run_name='__main__')\n"
    )
    return subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)


class PossiblyNotSpeech(unittest.TestCase):
    """Words the recognizer itself rates as possibly not speech are flagged where the agent reads them."""

    def test_transcribe_records_the_recognizers_own_estimates(self):
        t = os.path.join(clips.WORK, "t estimates.json")
        ok(self, fake_transcribe(t))
        T = json.loads(read(t))
        self.assertEqual(list(T)[:2], ["language", "language_probability"])
        self.assertEqual((T["language"], T["language_probability"]), ("en", 0.396))
        self.assertEqual(T["segments"][0]["no_speech_prob"], 0.412)
        # a language given, not detected, has no probability of its own
        ok(self, fake_transcribe(t, "--language", "en"))
        self.assertNotIn("language_probability", json.loads(read(t)))

    def test_the_threshold_and_what_is_read(self):
        doubt = transcript.speech_doubt
        self.assertIsNone(doubt({"no_speech_prob": 0.29}, {}))
        self.assertIsNone(doubt({}, {"language": "en", "language_probability": 0.2}))
        self.assertEqual(doubt({"no_speech_prob": 0.3}, {"language": "en"}), "no-speech probability 0.30")
        self.assertEqual(
            doubt({"no_speech_prob": 0.412}, {"language": "ko", "language_probability": 0.378}),
            "no-speech probability 0.41; language ko detected with probability 0.38",
        )
        p = os.path.join(clips.WORK, "t odd values.json")
        for odd in (True, "0.9", 1.5, -0.1, None):
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"language_probability": odd, "segments": [{"start": 0, "end": 1, "no_speech_prob": odd}]}, f)
            _, meta = transcript.load_words(p)
            self.assertNotIn("no_speech_prob", meta["lines"][0], odd)
            self.assertNotIn("language_probability", meta, odd)

    def test_scan_sheet_and_lines_flag_the_words(self):
        t = os.path.join(clips.WORK, "t doubted.json")
        ok(self, fake_transcribe(t))
        d = os.path.join(clips.WORK, "scan main doubted")
        r = cs("scan", CLIPS["main"], "--out", d, "--transcript", t)
        ok(self, r)
        flag = (
            "POSSIBLY NOT SPEECH: words 0-1 (L0, 2.300–3.400), by the recognizer's own estimates (not "
            "measurements of the sound): no-speech probability 0.41; language en detected with probability 0.40. "
            "Check the mouth before taking them as speech: "
        )
        self.assertIn(flag, r.stdout)
        self.assertIn(f"mouth {shlex.quote(d)} --box x0,y0,x1,y1 --words 0-1\n", r.stdout)
        tm = index(d)["transcript_meta"]
        self.assertEqual((tm["language_probability"], tm["lines"][0]["no_speech_prob"]), (0.396, 0.412))
        sheet = cs("build", d)
        ok(self, sheet)
        self.assertIn(
            "    POSSIBLY NOT SPEECH, by the recognizer's own estimates (not measurements of the sound): "
            "no-speech probability 0.41; language en detected with probability 0.40. Check the mouth "
            "(`mouth --words 0-1`) before taking these words as speech\n",
            sheet.stdout,
        )
        for args in (
            ("text", d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap"),
            ("element", d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"),
        ):
            ok(self, cs(*args))
        r, out = clips.build_judgment(d, clips.caption_ids(d), "doubted")
        ok(self, r)
        self.assertIn(
            ", POSSIBLY NOT SPEECH by the recognizer's own estimates (no-speech probability 0.41; language en "
            "detected with probability 0.40): check the mouth (`mouth --words 0-1`) before taking it as speech  |",
            r.stdout,
        )
        self.assertNotIn("no_speech", read(os.path.join(out, "riffsheet.json")))  # printed, not recorded
        self.assertEqual(
            json.loads(read(os.path.join(out, "riffsheet.json")))["metadata"]["_src"]["speaking_mode"], "measured"
        )
        self.assertNotIn("Set aside as not speech", read(os.path.join(out, "riffsheet.md")))

        # the same words set aside as not speech: riffsheet.md names them with the agent's reason, and
        # speaking_mode rests on that judgment
        def set_aside(j):
            j["lines"] = []
            j["music_words"] = [{"words": "0-1", "why": "flagged POSSIBLY NOT SPEECH at 0.41, and no face is in frame"}]
            j["captions"][0]["voice_anchor"] = None
            j["segments"][1]["text"] = "Bars stand still; a hard cut at 00:04.0."

        r, out = clips.build_judgment(d, clips.caption_ids(d), "doubted set aside", edit=set_aside)
        ok(self, r)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        self.assertEqual((A["metadata"]["speaking_mode"], A["metadata"]["_src"]["speaking_mode"]), ("none", "inferred"))
        md = read(os.path.join(out, "riffsheet.md")).split("\n")
        self.assertIn(" · no speech · ", md[4])
        self.assertRegex(
            md[6],
            r"^\*\*Set aside as not speech\.\*\* The agent judged these words, which the speech recognizer returned, "
            r"not to be speech, so no spoken line holds them: “[^”]+” \(00:02\.3–00:03\.4\)\. Its reason: Flagged "
            r"POSSIBLY NOT SPEECH at 0\.41, and no face is in frame\.$",
        )
        # under the threshold, or from a recognizer that gives no such estimate: nothing is printed
        ok(self, fake_transcribe(t, no_speech=0.011))
        r = cs("scan", CLIPS["main"], "--out", d, "--transcript", t)
        ok(self, r)
        self.assertNotIn("POSSIBLY NOT SPEECH", r.stdout + cs("build", d).stdout)
        self.assertNotIn(
            "POSSIBLY NOT SPEECH",
            read(os.path.join(clips.scan("main", "--transcript", CLIPS["main_transcript"]), "summary.txt")),
        )

    def test_words_set_aside_beside_a_spoken_line(self):
        """A spoken line kept and words set aside from two other ranges: the paragraph names each set, on
        one line of riffsheet.md whatever the reason or the words hold, and speaking_mode keeps the line's
        mode, tagged as resting on the agent's judgment."""
        t = os.path.join(clips.WORK, "t beside a line.json")
        T = json.loads(read(CLIPS["main_transcript"]))  # hello world, 2.3-3.4 s: the line kept
        hey = [{"start": 5.0, "end": 5.3, "word": " hey"}, {"start": 5.3, "end": 5.6, "word": " hey"}]
        # a segment without words is one word, its text as written, line break included
        T["segments"] += [{"start": 4.2, "end": 4.8, "text": "na na\nna"}, {"start": 5.0, "end": 5.6, "words": hey}]
        with open(t, "w", encoding="utf-8") as f:
            json.dump(T, f)
        d = os.path.join(clips.WORK, "scan main beside a line")
        for args in (
            ("scan", CLIPS["main"], "--out", d, "--transcript", t),
            ("text", d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap"),
            ("element", d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"),
        ):
            ok(self, cs(*args))

        def set_aside(j):
            j["music_words"] = [
                {"words": "2", "why": "no mouth moves through them\n\n# while a face is in frame"},
                {"words": "3-4", "why": "repeated like a refrain, as the caption “HEY HEY.”"},
            ]

        r, out = clips.build_judgment(d, clips.caption_ids(d), "beside a line", edit=set_aside)
        ok(self, r)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        self.assertEqual(
            (A["metadata"]["speaking_mode"], A["metadata"]["_src"]["speaking_mode"]), ("voiceover", "inferred")
        )
        self.assertEqual([v["text"] for v in A["audio"]["voice_segments"]], ["hello world"])
        md = read(os.path.join(out, "riffsheet.md")).split("\n")
        self.assertEqual(
            md[6:8],
            [
                "**Set aside as not speech.** The agent judged these words, which the speech recognizer returned, "
                "not to be speech, so no spoken line holds them: “na na na” (00:04.2–00:04.8). Its reason: No mouth "
                "moves through them # while a face is in frame. “hey hey” (00:05.0–00:05.6). Its reason: Repeated "
                "like a refrain, as the caption “HEY HEY.”",
                "",
            ],
        )

    def test_each_line_of_a_rated_stretch_is_flagged(self):
        # the recognizer gives one value per stretch it decodes (up to 30 s), the same on every segment
        # from it: each of those lines is flagged with its own words
        def seg(start, end, word):
            w = {"start": start, "end": end, "word": " " + word, "prob": 0.9}
            return {"start": start, "end": end, "text": word, "no_speech_prob": 0.412, "words": [w]}

        t = os.path.join(clips.WORK, "t one stretch.json")
        with open(t, "w", encoding="utf-8") as f:
            json.dump({"language": "en", "segments": [seg(2.3, 2.6, "hello"), seg(3.0, 3.4, "world")]}, f)
        r = cs("scan", CLIPS["main"], "--out", os.path.join(clips.WORK, "scan main one stretch"), "--transcript", t)
        ok(self, r)
        self.assertIn("POSSIBLY NOT SPEECH: words 0-0 (L0, 2.300–2.600), ", r.stdout)
        self.assertIn("POSSIBLY NOT SPEECH: words 1-1 (L1, 3.000–3.400), ", r.stdout)


class OtherMeans(clips.MainClipCase):
    """What the agent did by its own means, and what the tool lacked, are said in riffsheet.md."""

    def test_riffsheet_says_what_came_from_elsewhere(self):
        def edit(j):
            j["own_means"] = [{"fact": "The tone is a 440 Hz sine", "used": "a spectrum of my own", "time": [4, "end"]}]
            j["tool_gaps"] = ["no command measures pitch"]

        r, out = self.build("other means", edit=edit)
        ok(self, r)
        self.assertIn("OUTSIDE THE TESTED PATH: The spoken words come from a transcript given to scan", r.stdout)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        self.assertEqual(
            A["_local"]["own_means"],
            [{"fact": "The tone is a 440 Hz sine", "used": "a spectrum of my own", "time_range": [4.0, 6.0]}],
        )
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn("**Outside the tool's tested path.** The spoken words come from a transcript", md)
        self.assertIn("## Established by the agent's own means, outside the tool", md)
        self.assertIn("- The tone is a 440 Hz sine (used: a spectrum of my own; 00:04.0–00:06.0).", md)
        self.assertIn("## What the tool lacked here (recorded by the agent)\n\n- no command measures pitch", md)
        r, _ = self.build("bad other means", edit=lambda j: j.update(own_means=[{"fact": "x"}]))
        self.assertIn("own_means[0]: give each as", r.stdout)
        # wrong types are problems listed by build, never a traceback or a list of characters
        for change, needle in (
            ({"own_means": "a spectrum"}, "own_means: give a list"),
            ({"own_means": [{"fact": {"a": 1}, "used": "x"}]}, "own_means[0]: give each as"),
            ({"own_means": [{"fact": "x", "used": "y", "time": [{"a": 1}, 2]}]}, "own_means[0]: 'time' is"),
            ({"tool_gaps": "no pitch command"}, "tool_gaps: give a list"),
        ):
            r, out = self.build("bad other means", edit=lambda j, c=change: j.update(c))
            ok(self, r)
            self.assertIn(needle, r.stdout)
            self.assertNotIn("\n- n\n", read(os.path.join(out, "riffsheet.md")))


class NoHomeFolder(clips.MainClipCase):
    """Nothing the tool writes into riffsheet.json or riffsheet.md names the person: no home folder, by
    which a user name travels, whatever path reaches them."""

    def test_records_name_the_python_by_version(self):
        saved = caps.importlib.util.find_spec
        caps.importlib.util.find_spec = lambda name: None
        try:
            why = caps.speech_ready_here()
        finally:
            caps.importlib.util.find_spec = saved
        self.assertNotIn(sys.executable, why)
        self.assertIn("(Python %d.%d.%d)" % sys.version_info[:3], why)

    def test_a_path_in_the_home_folder_goes_out_as_tilde(self):
        home = os.path.dirname(clips.WORK)  # the home folder, as far as the build below knows
        d = os.path.join(clips.WORK, "scan private")
        shutil.copytree(self.d, d)
        p = os.path.join(d, "index.json")
        idx = json.loads(read(p))
        idx["stages"]["speech_recognition"] = {
            "state": "failed",
            "why": f"faster-whisper stopped: no model in {home}/models/small",
        }
        with open(p, "w", encoding="utf-8") as f:
            json.dump(idx, f)

        def edit(j):
            j["own_means"] = [{"fact": "The tone is a 440 Hz sine", "used": f"a spectrum from {home}/bin/spec"}]

        j = judgment("Bars stand still.", *self.ids)
        edit(j)
        jp = os.path.join(clips.WORK, "private.json")
        with open(jp, "w", encoding="utf-8") as f:
            json.dump(j, f)
        out = os.path.join(clips.WORK, "build private")
        ok(self, cs("build", d, "--judgment", jp, "--out", out, env=dict(os.environ, HOME=home)))
        for name in ("riffsheet.json", "riffsheet.md"):
            text = read(os.path.join(out, name))
            self.assertNotIn(home, text, name)
            self.assertIn("~/models/small", text, name)
            self.assertIn("~/bin/spec", text, name)


class Words(unittest.TestCase):
    """The wording, on hand-made state (no video)."""

    def test_no_speech_claims_only_when_speech_unknown(self):
        unknown = {"speech_recognition": {"state": "not_run", "why": "no transcript was made"}}
        for stages, audio, n in ((unknown, True, 2), (unknown, False, 0), (None, True, 0)):
            s = prose(state(J={"report": {"what_happens": "A wordless clip."}}), (0, 6, "No one speaks here."))
            s.idx["facts"]["has_audio"] = audio
            if stages:
                s.idx["stages"] = stages
            else:
                s.idx["transcript_meta"] = {"language": "en", "words": 0, "lines": []}
            build.check_no_speech_claims(s)
            self.assertEqual(len(s.problems), n, (stages, audio, s.problems))

    def test_stage_lines(self):
        self.assertEqual(caps.stage_lines({"speech_recognition": {"state": "ran", "by": "x"}}, {"has_audio": True}), [])
        (line,) = caps.stage_lines({"speech_recognition": {"state": "failed", "why": "it broke."}}, {"has_audio": True})
        self.assertTrue(
            line.startswith("Speech recognition was there but failed while running: it broke. The speech was not"), line
        )
        no_audio = {"speech_recognition": {"state": "not_run", "why": "the video has no audio track"}}
        self.assertEqual(
            caps.stage_lines(no_audio, {"has_audio": False}),
            ["Speech recognition did not run: the video has no audio track."],
        )

    def test_headline_says_not_transcribed(self):
        m = {
            "duration_seconds": 8.0,
            "video_format": "single_shot",
            "speaking_mode": "none",
            "language": "es",
            "_src": {"language": "seen", "speaking_mode": "cannot_judge_locally"},
        }
        self.assertEqual(
            report.headline(m, 4, 0),
            "8.0 s · 4 shots · one picture at a time · speech not transcribed · on-screen text in es",
        )


if __name__ == "__main__":
    unittest.main()
