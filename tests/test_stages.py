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
from tests.clips import CLIPS, TOOL, cs, index, ok, read, refused

sys.path.insert(0, os.path.join(clips.SKILL, "scripts"))
import riffsheet_lib.capabilities as caps  # noqa: E402
from riffsheet_lib import report, transcript  # noqa: E402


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
        (sp,) = R["capabilities"]
        self.assertEqual((sp["id"], sp["state"]), ("speech_recognition", "missing"))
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


class SystemPackage(unittest.TestCase):
    def test_check_says_what_needs_a_system_package(self):
        """On Debian and Ubuntu, `python3 -m venv` needs python3-venv: a system package, and check says so (installing
        one needs the person's yes); SKILL.md tells the agent to say so when it asks."""
        saved = caps.importlib.util.find_spec, caps._in_venv
        caps.importlib.util.find_spec = lambda name: None
        caps._in_venv = lambda venv: False
        try:
            sp = caps.speech_status()
        finally:
            caps.importlib.util.find_spec, caps._in_venv = saved
        facts = " ".join(sp["facts"])
        self.assertIn("system package python3-venv", facts)
        self.assertIn("the person's yes", facts)
        skill = read(os.path.join(clips.SKILL, "SKILL.md"))
        self.assertIn("any system package it needs", skill)
        self.assertIn("`python3-venv`", skill)
        self.assertNotIn("cut to music", skill)  # an agent that only sees pictures cannot tell that
        self.assertIn("a voice-over cannot be seen", skill)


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

        def edit(R):
            R.pop("lines")
            R["captions"][0].pop("voice_anchor")

        r, out = clips.build_readings(d, ids, "untranscribed", edit)
        ok(self, r)
        self.assertIn("speaking none (speech not transcribed)", r.stdout)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        self.assertEqual(A["_local"]["stages"]["speech_recognition"]["state"], "not_run")
        self.assertEqual(A["metadata"]["_src"]["speaking_mode"], "not_measured")
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn("· speech not transcribed", md.splitlines()[2])
        self.assertNotIn("no speech", md)
        self.assertIn("## Spoken lines\n\nNot in this analysis: Speech recognition did not run:", md)
        self.assertIn("whether anyone speaks is not known", md)
        self.assertIn("- Rises and drops (the words are not known): ", md)


def fake_transcribe(t, *extra, no_speech=0.412):
    """`transcribe` on the main clip with a stand-in for faster-whisper that returns the main clip's two
    words in one segment with the given no-speech probability, and detects a language at 0.396; the decode's
    avg_logprob is -0.86 at temperature 0.2 when it detects the language, -0.43 at 0 when one is given."""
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
        f"        seg = N(start=2.3, end=3.4, text=' hello world', no_speech_prob={no_speech!r}, words=ws,\n"
        "                avg_logprob=-0.43 if language else -0.8612, temperature=0.0 if language else 0.2)\n"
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
        # the decode's own values, next to its no-speech probability, rounded as stored
        self.assertEqual(list(T["segments"][0])[3:6], ["no_speech_prob", "avg_logprob", "temperature"])
        self.assertEqual((T["segments"][0]["avg_logprob"], T["segments"][0]["temperature"]), (-0.861, 0.2))
        # a language given, not detected, has no probability of its own
        ok(self, fake_transcribe(t, "--language", "en"))
        T = json.loads(read(t))
        self.assertNotIn("language_probability", T)
        self.assertEqual((T["segments"][0]["avg_logprob"], T["segments"][0]["temperature"]), (-0.43, 0.0))

    def test_compare_prints_each_runs_values_by_stretch(self):
        # an earlier transcript from another recognizer: one segment before this run's, one overlapping it, and
        # neither with the decode's values; it loads as before, with nothing new in what scan reads
        old = os.path.join(clips.WORK, "t earlier.json")
        with open(old, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "language": "ko",
                    "segments": [
                        {"start": 0.5, "end": 1.0, "text": "na", "words": [{"start": 0.5, "end": 1.0, "word": " na"}]},
                        {"start": 3.0, "end": 4.0, "words": [{"start": 3.0, "end": 4.0, "word": " world"}]},
                    ],
                },
                f,
            )
        words, meta = transcript.load_words(old)
        self.assertEqual(meta["lines"][1], {"i": 1, "start": 3.0, "end": 4.0, "text": ""})
        self.assertEqual(sorted(words[0]), ["end", "prob", "seg", "start", "word"])
        t = os.path.join(clips.WORK, "t forced.json")
        r = fake_transcribe(t, "--language", "en", "--compare", old)
        ok(self, r)
        name = max(len(old), len("this run"))
        self.assertIn(
            "  segments of both, by stretch of overlapping time (avg_logprob: the recognizer's mean log probability "
            "per token; temperature above 0: it decoded again after a degenerate decode; both its own values for the "
            "decode of up to 30 s each segment came from):\n"
            "    0.50-1.00 s\n"
            f"      {'this run':<{name}}  no segment\n"
            f"      {old:<{name}}  0.50-1.00  avg_logprob, temperature not given  na\n"
            "    2.30-4.00 s\n"
            f"      {'this run':<{name}}  2.30-3.40  avg_logprob -0.43, temperature 0.0  hello world\n"
            f"      {old:<{name}}  3.00-4.00  avg_logprob, temperature not given  world\n",
            r.stdout,
        )
        self.assertNotIn("compares decodes of one model only", r.stdout)  # the earlier one names no model
        # against the run that detected the language: the same stretch, each run's own values
        t2 = os.path.join(clips.WORK, "t detected.json")
        ok(self, fake_transcribe(t2))
        r = fake_transcribe(t, "--language", "en", "--compare", t2)
        ok(self, r)
        self.assertIn(
            "    2.30-3.40 s\n"
            f"      {'this run':<{len(t2)}}  2.30-3.40  avg_logprob -0.43, temperature 0.0  hello world\n"
            f"      {t2}  2.30-3.40  avg_logprob -0.86, temperature 0.2  hello world\n",
            r.stdout,
        )
        self.assertNotIn("compares decodes of one model only", r.stdout)  # both by the same model

    def test_compare_says_when_another_model_or_a_hint_made_one_of_the_two(self):
        # avg_logprob is a model's own value for a decode, and a hint biases the decode toward its words: a smaller
        # model's and a larger one's do not compare, nor a hinted run's and a plain one's, so where the two
        # transcripts name different models or hints the comparison says so before the segments' values
        small = os.path.join(clips.WORK, "t small.json")
        ok(self, fake_transcribe(small))
        t = os.path.join(clips.WORK, "t large.json")
        r = fake_transcribe(t, "--model", "large-v3", "--compare", small)
        ok(self, r)
        self.assertEqual(json.loads(read(t))["model"], "faster-whisper large-v3 (int8, cpu)")
        rules = "(which words to take: references/METHOD.md, section 5, rules 2 and 3)\n"
        self.assertIn(
            f"  words that differ from {small} (0): none\n"
            f"  this run was made by faster-whisper large-v3 (int8, cpu) and {small} by faster-whisper small (int8, "
            "cpu): avg_logprob compares decodes of one model only, so these values do not say which run heard better "
            + rules
            + "  segments of both, by stretch",
            r.stdout,
        )
        r = fake_transcribe(t, "--hint", "hello world", "--compare", small)
        ok(self, r)
        self.assertIn(
            f"  this run was made with a hint and {small} without one: a hint biases the decode toward its words, so "
            "these values do not say which run heard better " + rules,
            r.stdout,
        )
        r = fake_transcribe(small, "--model", "medium", "--hint", "hello", "--compare", t)
        ok(self, r)
        self.assertIn(
            f"  this run was made by faster-whisper medium (int8, cpu) with a hint and {t} by faster-whisper small "
            "(int8, cpu) with another: avg_logprob compares decodes of one model only, and a hint biases the decode "
            "toward its words, so these values do not say which run heard better " + rules,
            r.stdout,
        )
        # the same model and no hint on either (the --language case): nothing is said
        ok(self, fake_transcribe(t))
        r = fake_transcribe(small, "--language", "en", "--compare", t)
        ok(self, r)
        self.assertNotIn("this run was made", r.stdout)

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
            "POSSIBLY NOT SPEECH: words 0-1 (L0, 2.300–3.400 s), by the recognizer's own estimates (not "
            "measurements of the sound): no-speech probability 0.41; language en detected with probability 0.40. "
            "Check the mouth before taking them as speech: "
        )
        self.assertIn(flag, r.stdout)
        self.assertIn(
            f"mouth {shlex.quote(d)} --box x0,y0,x1,y1 --words 0-1; if their language is not the on-screen text's, "
            f"also run {shlex.quote(sys.executable)} -I {shlex.quote(TOOL)} transcribe {shlex.quote(CLIPS['main'])} "
            f"--out T_xx.json --language xx --compare {shlex.quote(t)} (xx: the on-screen text's language code)\n",
            r.stdout,
        )
        tm = index(d)["transcript_meta"]
        self.assertEqual((tm["language_probability"], tm["lines"][0]["no_speech_prob"]), (0.396, 0.412))
        sheet = cs("build", d)
        ok(self, sheet)
        self.assertIn(
            "    POSSIBLY NOT SPEECH, by the recognizer's own estimates (not measurements of the sound): "
            "no-speech probability 0.41; language en detected with probability 0.40. Check the mouth "
            "(`mouth --words 0-1`) before taking these words as speech; if their language is not the on-screen "
            "text's, also run `transcribe VIDEO --out T_xx.json --language xx --compare T.json` (xx: the on-screen "
            "text's language code)\n",
            sheet.stdout,
        )
        # a transcript `transcribe` made with another model: the run in another language is made with the same one
        tm_ = os.path.join(clips.WORK, "t doubted medium.json")
        ok(self, fake_transcribe(tm_, "--model", "medium"))
        dm = os.path.join(clips.WORK, "scan main doubted medium")
        r = cs("scan", CLIPS["main"], "--out", dm, "--transcript", tm_)
        ok(self, r)
        self.assertIn(f"--out T_xx.json --language xx --model medium --compare {shlex.quote(tm_)} (xx: ", r.stdout)
        self.assertIn(
            "`transcribe VIDEO --out T_xx.json --language xx --model medium --compare T.json`", cs("build", dm).stdout
        )
        for args in (
            ("text", d, "--box", "0.05,0.75,0.95,0.88", "--name", "cap"),
            ("element", d, "--box", "0.05,0.10,0.45,0.32", "--at", "5.0", "--name", "red"),
        ):
            ok(self, cs(*args))
        r, out = clips.build_readings(d, clips.caption_ids(d), "doubted")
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
        # speaking_mode rests on that reading
        def set_aside(R):
            R["lines"] = []
            R["music_words"] = [{"words": "0-1", "why": "flagged POSSIBLY NOT SPEECH at 0.41, and no face is in frame"}]
            R["captions"][0]["voice_anchor"] = None

        r, out = clips.build_readings(d, clips.caption_ids(d), "doubted set aside", edit=set_aside)
        ok(self, r)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        self.assertEqual((A["metadata"]["speaking_mode"], A["metadata"]["_src"]["speaking_mode"]), ("none", "seen"))
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn(" · no speech", md.splitlines()[2])
        self.assertIn(
            "Set aside as not speech by the analysis (words the speech recognizer returned): “hello world” "
            "(00:02.3–00:03.4): flagged POSSIBLY NOT SPEECH at 0.41, and no face is in frame.\n",
            md,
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
        mode, tagged as resting on the agent's reading."""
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

        def set_aside(R):
            R["music_words"] = [
                {"words": "2", "why": "no mouth moves through them\n\n# while a face is in frame"},
                {"words": "3-4", "why": "repeated like a refrain, as the caption “HEY HEY.”"},
            ]

        r, out = clips.build_readings(d, clips.caption_ids(d), "beside a line", edit=set_aside)
        ok(self, r)
        A = json.loads(read(os.path.join(out, "riffsheet.json")))
        self.assertEqual(
            (A["metadata"]["speaking_mode"], A["metadata"]["_src"]["speaking_mode"]), ("voiceover", "seen")
        )
        self.assertEqual([v["text"] for v in A["audio"]["voice_segments"]], ["hello world"])
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn(
            "Set aside as not speech by the analysis (words the speech recognizer returned): “na na na” "
            "(00:04.2–00:04.8): no mouth moves through them # while a face is in frame; “hey hey” (00:05.0–00:05.6): "
            "repeated like a refrain, as the caption “HEY HEY.”\n",
            md,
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
        self.assertIn("POSSIBLY NOT SPEECH: words 0-0 (L0, 2.300–2.600 s), ", r.stdout)
        self.assertIn("POSSIBLY NOT SPEECH: words 1-1 (L1, 3.000–3.400 s), ", r.stdout)


class OtherPath(clips.MainClipCase):
    """A transcript that is not the tool's tested path is said where the spoken lines are."""

    def test_riffsheet_says_what_came_from_elsewhere(self):
        r, out = self.build("other path")
        ok(self, r)
        self.assertIn("OUTSIDE THE TESTED PATH: The spoken words come from a transcript given to scan", r.stdout)
        md = read(os.path.join(out, "riffsheet.md"))
        self.assertIn("## Spoken lines\n\nOutside the tool's tested path: The spoken words come from a transcript", md)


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

        jp = os.path.join(clips.WORK, "private.json")
        with open(jp, "w", encoding="utf-8") as f:
            json.dump(clips.readings(*self.ids), f)
        ap = os.path.join(clips.WORK, "private.md")
        with open(ap, "w", encoding="utf-8") as f:
            f.write(f"The tone is a 440 Hz sine, by a spectrum from {home}/bin/spec.\n\n{{{{lines}}}}\n")
        out = os.path.join(clips.WORK, "build private")
        ok(self, cs("build", d, "--readings", jp, "--account", ap, "--out", out, env=dict(os.environ, HOME=home)))
        for name in ("riffsheet.json", "riffsheet.md"):
            text = read(os.path.join(out, name))
            self.assertNotIn(home, text, name)
            self.assertIn("~/models/small", text, name)
            self.assertIn("~/bin/spec", text, name)


class Words(unittest.TestCase):
    """The wording, on hand-made state (no video)."""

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
            "_src": {"language": "seen", "speaking_mode": "not_measured"},
        }
        self.assertEqual(
            report.headline(m, 4, 0),
            "8.0 s · 4 shots · one picture at a time · speech not transcribed · on-screen text in es",
        )


if __name__ == "__main__":
    unittest.main()
