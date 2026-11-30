"""`verify`: the statements of a judgment that the tool cannot check against its own measurements, each with the
evidence an independent verifier needs (V/claims.json and V/packs/), and, for `build --verified V`, the verifier's
answers (V/answers.json).

The statements are the ones `build` records as it takes the source marks out of the judgment (sources.Sources.take):
each marked statement (`{words|measured:ID}`, `{words|seen:VIEW}`, the older `{words|VIEW}`,
`{words|inferred:ID,VIEW}`, `{words|heard:CLIP}`, `{words|own:WHAT}`, `{words|?}`), wherever marks are allowed, and
each sentence of segment prose with no mark in it or with words of its own beside its marks (sources.UNMARKED_WORDS),
given whole. `verify` runs build's stages on the judgment to get them, so a
verifier is given exactly the statements, words, sources and times `build` matches its answers to. `build` compares
a `measured` statement's numbers with the measurements; the verifier checks its words against them (the direction,
which quantity, the times), from the measurements given as text.

The tool judges no claim: it gathers what shows one. A claim's evidence is the view it cites (a movement a `track`
run measured: its evidence sheet); for a measured statement, what it cites as text (each summary and value); for
one citing none, frames over its stretch (a few cells each, on as few shared
sheets as hold them); for a claim about the sound (it cites a heard: clip, a sound: or loud: item, or a sound
window), the sound of its window as WAV with the numbers measured there. The verifier is given only V, and its job
is to find errors.
"""

import os
import re
import shlex
import shutil

from . import util
from .coverage import expand
from .hearing import LISTEN_RATE, clip_name, listen_clips
from .media import extract_cells, run
from .scandir import frames_between, load_dir, nearest_frame, scratch_dir
from .sheets import cell_dims, compose, report_images
from .sources import NOT_GIVEN
from .util import die, fmt_t, read_json, write_json, write_text

SOUND_ID_PREFIXES = ("sound:", "loud:")  # ledger items of the sound: a claim citing one is about the sound
SOUND_WINDOW_RE = re.compile(r"sound_(\d+(?:\.\d+)?)_(\d+(?:\.\d+)?)")  # a sound window by name, as `listen` cuts
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
# frames given for a stretch no cited view shows: one from each shot in it, then spread over it; enough to see
# what holds through a stretch, few enough that a sheet of PACK_SIDE px cells carries the frames of two claims
PACK_MOMENTS = 4
PACK_SIDE = 480  # px on a frame's long side: large enough to see a detail, small enough to share a sheet
SOUND_PAD_S = 0.5  # a cited sound item's window is heard with this much before and after it (an event is a moment)
VERDICTS = ("confirmed", "refuted", "cannot_tell")
WORST_FIRST = ("refuted", "cannot_tell", "confirmed")  # two answers to one claim: the less favorable one counts
WRITTEN = ("claims.json", "answers.json", "README.md", "packs")  # what a verify folder holds; a new run removes it
CLAIM_KEYS = (
    "claim",
    "text",
    "sentence",
    "where",
    "source",
    "marked",
    "time",
    "at",
    "cites",
    "pack",
    "moments",
    "note",
)
NO_ANSWER, CHANGED = "no answer", "changed after it was given to the verifier"
COUNTS = ("confirmed", "uncertain", "refuted", "unchecked")  # how each statement goes out, counted
COUNTED_AS = {"cannot_tell": "uncertain"}  # a statement the verifier could not tell goes out uncertain


def _key(c):
    """What a claim says, where, on what source, over what time, and, for a sentence that says more than its marks,
    each marked part with its source (its evidence): an answer counts for a claim only while all of it is so."""
    marked = tuple((m.get("text"), m.get("source")) for m in c.get("marked") or () if isinstance(m, dict))
    return (c.get("where"), c.get("text"), c.get("source"), tuple(c.get("time") or ()), marked)


# ----------------------------------------------------------------------------- the evidence packs
def sound_items(d):
    """id -> each measured sound window of `sound.json` (a pause or a stretch of speech, with its numbers), when the
    scan folder has one; ids are written `sound:N` as the ledger names them."""
    p = os.path.join(d, "sound.json")
    if not os.path.exists(p):
        return {}
    doc = read_json(p, "sound features")
    rows = doc.get("windows") if isinstance(doc, dict) else doc
    out = {}
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and "id" in r and isinstance(r.get("from"), (int, float)):
            i = str(r["id"])
            out[i if i.startswith("sound:") else f"sound:{i}"] = r
    return out


def track_sheets(d, iid):
    """The evidence sheets of the `track` run a movement item (`move:NAME:k`) comes from."""
    p = os.path.join(d, "look", iid.split(":")[1] + ".json")
    rec = read_json(p, "track record") if os.path.exists(p) else {}
    ims = rec.get("images") if isinstance(rec, dict) else None
    out = [os.path.join(d, im["path"]) for im in ims or [] if isinstance(im, dict) and isinstance(im.get("path"), str)]
    return [x for x in out if os.path.isfile(x)]


def moments(idx, pts, a, b):
    """Up to PACK_MOMENTS real frames over [a, b): the middle of each shot inside it, then each time the frame
    farthest from those chosen and from the stretch's ends. A moment (a == b) gets its nearest frame."""
    sel = [i for i in frames_between(pts, a, b) if pts[i] < b - 1e-6] or [nearest_frame(pts, a)]
    if len(sel) <= PACK_MOMENTS:
        return sel
    picks = []
    for sh in idx["shots"]:
        lo, hi = max(a, sh["start"]), min(b, sh["end"])
        f = nearest_frame(pts, (lo + hi) / 2)
        if hi > lo and f in sel and f not in picks:
            picks.append(f)
    if len(picks) > PACK_MOMENTS:
        picks = [picks[(2 * j + 1) * len(picks) // (2 * PACK_MOMENTS)] for j in range(PACK_MOMENTS)]
    while len(picks) < PACK_MOMENTS:

        def gap(i):
            return min([abs(pts[i] - pts[p]) for p in picks] + [pts[i] - a, b - pts[i]])

        picks.append(max((i for i in sel if i not in picks), key=lambda i: (gap(i), -i)))
    return sorted(picks)


def cut_sound(video, a, b, path):
    """The video's sound from a to b as mono 16-bit WAV, as `listen` cuts it."""
    r = run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", fmt_t(a), "-to", fmt_t(b), "-i", video]
        + ["-vn", "-map_metadata", "-1", "-fflags", "+bitexact", "-ac", "1", "-ar", str(LISTEN_RATE)]
        + ["-c:a", "pcm_s16le", path]
    )
    if r.returncode != 0:
        die("ffmpeg could not cut the sound: " + r.stderr.decode("utf-8", "ignore").strip()[-200:])


def sound_numbers(idx, words, sounds, a, b):
    """What the scan measured over a sound window: the level of each 100 ms block, silences, loudness events, the
    words the speech recognizer returned and the measured sound windows it overlaps."""
    au = idx.get("audio") or {}
    rms = au.get("rms_100ms") or {}
    return {
        "window": [a, b],
        "level_dbfs_per_100ms": [
            [round(t, 2), v] for t, v in zip(rms.get("t", []), rms.get("db", [])) if a - 1e-6 <= t < b - 1e-6
        ],
        "silences_below_-40_dbfs": [s for s in au.get("silences", []) if s[0] < b and s[1] > a],
        "loudness_events": [
            {k: e.get(k) for k in ("t", "onset_t", "type", "db")}
            for e in au.get("events", [])
            if a <= (e["t"] if e.get("onset_t") is None else e["onset_t"]) <= b
        ],
        "words_recognized": [
            {"word": w["word"].strip(), "start": w["start"], "end": w["end"]}
            for w in words
            if w["end"] > a and w["start"] < b
        ],
        "sound_windows": [s for s in sounds.values() if s["from"] < b and s.get("to", s["from"]) > a],
    }


class Packs:
    """The pictures and sound files of V/packs, each made once however many claims it serves."""

    def __init__(self, d, idx, pts, words, v):
        self.d, self.idx, self.pts, self.words, self.v = d, idx, pts, words, v
        self.dir = os.path.join(v, "packs")
        self.dur = idx["facts"]["duration_video_s"]
        self.placed = {}  # source picture -> its path in the pack folder
        self.frames = {}  # claim index -> the frames chosen over its stretch

    def rel(self, p):
        return os.path.relpath(p, self.v).replace(os.sep, "/")

    def view(self, src):
        if src not in self.placed:
            base, ext = os.path.splitext(os.path.basename(src))
            dest, n = os.path.join(self.dir, base + ext), 1
            while os.path.exists(dest):
                n += 1
                dest = os.path.join(self.dir, f"{base}_{n}{ext}")
            shutil.copyfile(src, dest)
            self.placed[src] = dest
        return self.rel(self.placed[src])

    def sheets(self, claims):
        """The chosen frames of every claim, in time order, on as few sheets as hold them (cells PACK_SIDE px on
        the long side); each claim gets the sheets holding its frames."""
        frames = sorted({f for fs in self.frames.values() for f in fs})
        if not frames:
            return []
        info = self.idx["facts"]
        cw, ch, _ = cell_dims(info, None, PACK_SIDE)
        tmp = scratch_dir(self.d, "verify")
        cellmap = extract_cells(self.idx["video"], frames, None, cw, ch, tmp, "vf", info)
        cells = [{"path": cellmap[i], "lines": [f"{fmt_t(self.pts[i])}  #{i}"]} for i in frames]
        imgs = compose(cells, cw, ch, 1, os.path.join(self.dir, "frames"), tmp)
        shutil.rmtree(tmp, ignore_errors=True)
        page, k = {}, 0
        for im in imgs:
            for f in frames[k : k + im["cells"]]:
                page[f] = self.rel(im["path"])
            k += im["cells"]
        for ci, fs in self.frames.items():
            c = claims[ci]
            c["pack"] += list(dict.fromkeys(page[f] for f in fs))
            c["moments"] = [round(self.pts[f], 3) for f in fs]
        return imgs

    def text(self, name, body):
        """A text file in the pack, made once: one measurement's values (measured_text)."""
        path = os.path.join(self.dir, "measured_" + re.sub(r"[^A-Za-z0-9_.-]", "_", name) + ".txt")
        if not os.path.exists(path):
            write_text(path, body)
        return self.rel(path)

    def sound(self, a, b, sounds):
        name = f"sound_{a:05.2f}_{b:05.2f}"
        wav, js = os.path.join(self.dir, name + ".wav"), os.path.join(self.dir, name + ".json")
        if not os.path.exists(wav):
            cut_sound(self.idx["video"], a, b, wav)
            write_json(js, sound_numbers(self.idx, self.words, sounds, a, b), indent=1, ensure_ascii=False)
        return [self.rel(wav), self.rel(js)]


def gather(s, claims, v):
    """Fill in each claim's evidence: `cites` (the ledger items, sound windows and color measurements it names, as
    measured), `pack` (the files to check it on) and `note` (what could not be given, and why). Views, ids and clips
    are found as `build` finds them (s.src: sources.Sources). A measured statement's pack is what it cites, as text:
    each measurement's summary and every value measured (measured_text), no picture. A sentence that states
    something of its own beside its marks gets the evidence of each of its marks and frames over its stretch."""
    d, idx, pts = s.d, s.idx, s.pts
    sounds = sound_items(d)
    clips = listen_clips(d)
    P = Packs(d, idx, pts, s.words, v)
    has_audio = idx["facts"].get("has_audio")
    for ci, c in enumerate(claims):
        mixed = bool(c.get("_marks"))
        texts, pics, cited, windows, notes = [], [], [], [], []
        sound = False
        for kind, refs in c["_marks"] if mixed else [(c["_kind"], c["_refs"])]:
            if kind == "measured":
                got = measured_files(s, P, refs)
                cited += got[0]
                texts += got[1]
                notes += got[2]
                continue
            sound = sound or kind == "heard"
            for r in refs if kind in ("seen", "inferred", "heard") else []:
                if kind == "heard" or clip_name(r) in clips or SOUND_WINDOW_RE.fullmatch(clip_name(r)):
                    span = clips.get(clip_name(r))
                    m = SOUND_WINDOW_RE.fullmatch(clip_name(r))
                    if span is None and m:
                        span = [float(m.group(1)), float(m.group(2))]
                    if span is None:
                        notes.append(f"the cited sound clip '{r}' is not one `listen` cut in this scan")
                    else:
                        windows.append(span)
                    sound = True
                    continue
                ids = expand(r, s.src.items) if kind == "inferred" else []
                for iid in ids:
                    it = s.src.items[iid]
                    cited.append({k: it[k] for k in ("id", "kind", "time", "summary") if k in it})
                    if iid in sounds:
                        cited[-1]["measured"] = sounds[iid]
                    sound = sound or iid.startswith(SOUND_ID_PREFIXES)
                    if it.get("kind") == "move":
                        pics += [P.view(x) for x in track_sheets(d, iid)]
                if ids:
                    continue
                if kind == "inferred" and r in s.src.colors:
                    col = s.src.colors[r]
                    cited.append(
                        {
                            "id": r,
                            "kind": "color",
                            "time": [col["t"], col["t"]],
                            "measured": {label: x for _, label, x in col["values"]},
                        }
                    )
                    continue
                view, _ = s.src.view(r)
                if view:
                    pics.append(P.view(view["image"] if view.get("own") else os.path.join(d, view["image"])))
                elif kind == "seen":
                    notes.append(f"the cited view '{r}' is not in the scan folder; frames over the stretch instead")
                else:
                    notes.append(f"'{r}' is neither an item of the scan's ledger nor a view of this scan")
        if cited:
            c["cites"] = cited
        c["pack"] = list(dict.fromkeys(texts + pics))
        if sound:
            if not has_audio:
                notes.append("the video has no audio track")
            else:
                c["pack"] += P.sound(*sound_window(c, cited, windows, P.dur), sounds)
        if mixed or not (sound or pics or texts):
            P.frames[ci] = moments(idx, pts, c["time"][0], c["time"][-1])
        if notes:
            c["note"] = "; ".join(dict.fromkeys(notes))
    imgs = P.sheets(claims)
    return imgs, P


def sound_window(c, cited, windows, dur):
    """The window a sound claim is heard over: its cited sound items, SOUND_PAD_S either side; else its cited sound
    clips, as far as they overlap its stretch; else its stretch."""
    items = [it["time"] for it in cited if it["id"].startswith(SOUND_ID_PREFIXES) and it.get("time")]
    if items:
        a, b = min(t[0] for t in items) - SOUND_PAD_S, max(t[-1] for t in items) + SOUND_PAD_S
    elif windows:
        a, b = min(w[0] for w in windows), max(w[1] for w in windows)
        lo, hi = max(a, c["time"][0]), min(b, c["time"][1])
        if hi > lo:
            a, b = lo, hi
    else:
        a, b = c["time"][0], c["time"][-1]
    a, b = max(0.0, a), min(dur, b)
    if b - a < 2 * SOUND_PAD_S:  # a moment: heard with what comes before and after it
        m = (a + b) / 2
        a, b = max(0.0, m - SOUND_PAD_S), min(dur, m + SOUND_PAD_S)
    return round(a, 2), round(b, 2)


UNITS = {
    "time": " s",
    "db": " dB",
    "scale": "x",
    "angle": "°",
    "rate": " per second",
}  # how a value of each kind is written
VALUES_HEAD = (
    "Measured values (times in seconds, levels in dB, shares as fractions of the frame's width or height or of a "
    "whole, scales as how many times as large, angles in degrees; right, down and clockwise are positive):"
)


def measured_text(head, summary, values):
    """One measurement as the verifier reads it: what it is, its summary, and each value measured with its unit."""
    lines = [head] + ([summary] if summary else []) + [VALUES_HEAD]
    for k, label, x, *_ in values:
        lines.append(f"  {label}: " + (x if k == "color" else f"{x:g}{UNITS.get(k, '')}"))
    return "\n".join(lines) + "\n"


def measured_files(s, P, refs):
    """What a measured statement cites, as text: for each ledger item (each item of a range) and `color`
    measurement, a text file with its summary and every value measured, the numbers build compared the words with.
    Returns (cites, files, notes)."""
    cited, files, notes = [], [], []
    for r in refs:
        ids = expand(r, s.src.items)
        for iid in ids:
            it = s.src.items[iid]
            cited.append({k: it[k] for k in ("id", "kind", "time", "summary") if k in it})
            a, b = it["time"]
            head = f"{iid} ({it['kind']}), " + (f"{fmt_t(a)} s" if a == b else f"{fmt_t(a)}-{fmt_t(b)} s")
            files.append(P.text(iid, measured_text(head, it.get("summary"), s.src.values(it))))
        if ids:
            continue
        if r in s.src.colors:
            col = s.src.colors[r]
            cited.append({"id": r, "kind": "color", "time": [col["t"], col["t"]]})
            head = f"{r} (a `color` measurement), at {fmt_t(col['t'])} s"
            files.append(P.text(r, measured_text(head, None, col["values"])))
        else:
            notes.append(f"'{r}' is neither an item of the scan's ledger nor a `color` measurement of this scan")
    return cited, files, notes


# ----------------------------------------------------------------------------- the verify folder
def fresh_folder(v):
    """Empty V of what an earlier run wrote (its claims, answers, instructions and packs), so no answer outlives the
    claims it was given for; a folder `verify` did not write is refused. Returns any other files left in it."""
    if os.path.isdir(v):
        names = os.listdir(v)
        if names and "claims.json" not in names:
            die(f"{v} holds files but no claims.json, so `verify` did not write it: give a new or empty folder")
        for n in WRITTEN:
            p = os.path.join(v, n)
            if os.path.isdir(p):
                shutil.rmtree(p)
            elif os.path.exists(p):
                os.remove(p)
    os.makedirs(os.path.join(v, "packs"), exist_ok=True)
    return sorted(set(os.listdir(v)) - {"packs"})


def readme(n):
    """V/README.md: the verifier's instructions."""
    return f"""# Check these statements

Someone wrote statements about a short video. Your job is to find the ones that are wrong. You are given only this
folder: `claims.json` and the files in `packs/`. Do not open anything outside it (the video, the rest of the
writer's work, other folders): each statement is checked against its own evidence alone.

`claims.json` lists {n} statement{"" if n == 1 else "s"}. Each has:

- `claim`: its id.
- `text`: the statement to check. `sentence`, when given, is the sentence it stands in, for context: check only
  `text`, read as that sentence uses it.
- `time`: the stretch of the video it is about, in seconds, `[start, end]`; `at`, when given, the moment its writer
  looked at.
- `source`: what its writer says it rests on. `measured:` measurements the tool made, which the statement reports;
  `seen:` a picture; `inferred:` the measurements or pictures it was inferred from; `heard:` a sound file the writer
  listened to; `own:` other means the writer used; `?` the writer was not sure; `null` nothing named.
- `marked`: for a whole sentence that says more than the parts its writer marked, those parts, each with what it
  rests on. Check the whole sentence, the words outside those parts above all: the pack holds the evidence of each
  part and frames over the sentence's stretch. Each part is also given as a statement of its own.
- `cites`: the measurements it names, with their times in seconds and what was measured.
- `pack`: the files to check it on, relative to this folder. A sheet of a movement (a caption, card or picture that
  comes in, moves or goes) shows each frame of it with a box drawn where the tool measured the moving thing, and the
  measured values under each frame. A `.txt` file is one measurement a `measured:` statement cites: what it is, its
  summary, and every value measured, each named with its direction where it has one (a pan right or left, a tilt up
  or down, a push in or pull out; signed values are right and down positive).
- `moments`: when the pack holds frames chosen over its stretch, the times of the frames that belong to it. Each
  frame on a sheet is labeled with its time in seconds and its frame number (`#n`); a sheet can hold the frames of
  several statements.
- `note`: what could not be given, and why.

In a statement, `[image:NAME]` stands for a person or a filmed thing, named by an id, and `[voice:NAME]` for a
spoken line, whose words are not given.

For each statement, open every file in its pack, then decide:

- `confirmed`: the pack shows what the statement says, every part of it: what, how many, which side, what color,
  what material, in what order, when.
- `refuted`: the pack shows something else. In `saw`, say what it shows instead, plainly and exactly.
- `cannot_tell`: the pack does not show enough to decide (too small, not in the frames given, the sound cannot be
  opened). In `saw`, say what is missing.

A statement with one wrong part is refuted. Never confirm what the pack does not show: when in doubt, answer
cannot_tell. A statement inferred from measurements is confirmed only when they bear it out. A `measured:` statement
is confirmed only when its words say what the values in its `.txt` files say: the same quantity, the same direction,
the same amount and the same times. A number that matches a value of the wrong direction (a pan left where the
values say pan right, a push in where they say pull out) or of another quantity makes it refuted.

Sound. A `.wav` file is the video's sound over the window its name gives, in seconds. The `.json` file of the same
name holds what was measured over that window: the level of each 100 ms block (dBFS), silences, loudness events,
the words a speech recognizer returned with their times, and measured sound windows. A statement's `cites` name the
measured items it rests on. Open a `.wav` file as sound only if you can; if you cannot, do not guess what it holds:
judge from the numbers, or answer cannot_tell.

Write `answers.json` in this folder: a JSON list with one entry for each statement.

```
[{{"claim": "c1", "verdict": "confirmed", "saw": ""}},
 {{"claim": "c2", "verdict": "refuted", "saw": "what the pack shows instead"}},
 {{"claim": "c3", "verdict": "cannot_tell", "saw": "what is missing"}}]
```
"""


def cmd_verify(a):
    from .build import judged  # build imports this module (Answers), so not at the top

    d = os.path.abspath(a.dir)
    idx, pts, words = load_dir(d)
    J = read_json(a.judgment, "judgment file")
    if not isinstance(J, dict):
        die(f"judgment file {a.judgment}: expected a JSON object (format in references/METHOD.md, section 9)")
    s = judged(d, idx, pts, words, J)
    claims = s.src.claims
    v = os.path.abspath(a.out)
    others = fresh_folder(v)
    imgs, P = gather(s, claims, v)
    write_json(
        os.path.join(v, "claims.json"),
        [{k: c[k] for k in CLAIM_KEYS if k in c} for c in claims],
        indent=1,
        ensure_ascii=False,
    )
    write_text(os.path.join(v, "README.md"), readme(len(claims)))
    measured = sum(1 for c in claims if c["_kind"] == "measured")
    marked = sum(1 for c in claims if c["source"] is not None) - measured
    mixed = sum(1 for c in claims if c.get("marked"))
    print(
        f"verify: {len(claims)} claim(s) in {v}/claims.json: {measured} measured statement(s), {marked} other marked "
        f"statement(s), {mixed} sentence(s) that say more than their marks, {len(claims) - marked - measured - mixed} "
        f"sentence(s) of prose with no mark; their evidence in {v}/packs:"
    )
    shown = sorted(
        {p for c in claims for p in c["pack"] if p.endswith(IMAGE_EXTS)} - {P.rel(im["path"]) for im in imgs}
    )
    if shown:
        print(f"  {len(shown)} cited view(s): " + ", ".join(shown))
    if imgs:
        print(f"  frames over the stretches no cited view shows ({PACK_MOMENTS} at most per claim):")
        report_images(imgs, v)
    texts = sorted(P.rel(os.path.join(P.dir, f)) for f in os.listdir(P.dir) if f.endswith(".txt"))
    if texts:
        print(f"  {len(texts)} measurement(s) a measured statement cites, as text: " + ", ".join(texts))
    wavs = sorted(P.rel(os.path.join(P.dir, f)) for f in os.listdir(P.dir) if f.endswith(".wav"))
    if wavs:
        print(f"  {len(wavs)} sound file(s), each with the numbers measured over it (.json): " + ", ".join(wavs))
    for c in claims:
        if c.get("note"):
            print(f"  NOTE {c['claim']} ({c['where']}): {c['note']}")
    if others:
        print(f"  left in {v} (not the verifier's to read): " + ", ".join(others))
    print(
        f"NEXT: give the verifier this folder and nothing else: a new subagent with a fresh context where you can "
        f"start one, told to read {v}/README.md and do what it says; where you cannot, a step of your own that opens "
        f"only that folder's README.md, claims.json and packs. It writes {v}/answers.json. Then build with "
        f"--verified {v}: {util.CMD} build {shlex.quote(d)} --judgment {shlex.quote(a.judgment)} --verified "
        f"{shlex.quote(v)} --out OUT. A refuted statement "
        f"comes back as a problem to rewrite; after revising, run verify again (each run starts the folder afresh) "
        f"until none is refuted."
    )


# ----------------------------------------------------------------------------- build --verified
class Answers:
    """A verifier's answers (V/answers.json) to the claims `verify` gave it (V/claims.json). An answer counts for a
    claim of this judgment only while the claim reads as it did when V was written (where, words, source, time, and
    a sentence's marked parts with their sources); one changed since is unchecked. `msgs` says which answers do not
    count, and why."""

    def __init__(self, vdir):
        v = os.path.abspath(vdir)
        cp, ap = os.path.join(v, "claims.json"), os.path.join(v, "answers.json")
        if not os.path.isfile(cp):
            die(f"--verified {vdir}: no claims.json there; run verify DIR --judgment J --out {vdir} first")
        given = read_json(cp, "verify claims")
        if not (
            isinstance(given, list) and all(isinstance(g, dict) and isinstance(g.get("claim"), str) for g in given)
        ):
            die(f"{cp} is not a claims file `verify` wrote; run verify again")
        answers = read_json(ap, "verifier's answers") if os.path.exists(ap) else []
        if not isinstance(answers, list):
            die(f"{ap}: expected a JSON list of {{claim, verdict, saw}} (format in {v}/README.md)")
        known = {g["claim"] for g in given}
        said, msgs, stray = {}, [], 0
        for x in answers:
            cid = x.get("claim") if isinstance(x, dict) else None
            if cid not in known:
                stray += 1
                continue
            if x.get("verdict") not in VERDICTS:
                msgs.append(
                    f"the answer for {cid} gives verdict {x.get('verdict')!r}, not one of {', '.join(VERDICTS)}"
                )
                continue
            saw = " ".join(str(x.get("saw") or "").split())
            old = said.get(cid)
            if old and old[0] != x["verdict"]:
                msgs.append(f"{cid} has answers that disagree; the less favorable one counts")
            if not old or WORST_FIRST.index(x["verdict"]) < WORST_FIRST.index(old[0]):
                said[cid] = (x["verdict"], saw)
            elif old[0] == x["verdict"] and saw and saw not in old[1]:
                said[cid] = (old[0], (old[1] + "; " + saw).strip("; "))
        if stray:
            msgs.append(f"{stray} answer(s) name no claim of {cp}: not counted")
        if not os.path.exists(ap):
            msgs.append(f"no answers.json in {v}: the verifier has not answered")
        self.dir, self.said, self.msgs = v, said, msgs
        self.pending = {}
        for g in given:
            self.pending.setdefault(_key(g), []).append(g["claim"])

    def verdict(self, c):
        """(verdict, what the verifier saw, why unchecked) for one claim of this judgment, taking its answer."""
        ids = self.pending.get(_key(c))
        if not ids:
            return "unchecked", "", CHANGED
        cid = ids.pop(0)
        return self.said[cid] + ("",) if cid in self.said else ("unchecked", "", NO_ANSWER)


def verification_record(claims, ran):
    """`_local.verification`: whether a verifier's answers were applied (state ran) or not (not_run, with why), how
    many statements went out confirmed, uncertain (the verifier could not tell), refuted and unchecked, and each
    statement with its verdict."""
    counts = dict.fromkeys(COUNTS, 0)
    rows = []
    for c in claims:
        counts[COUNTED_AS.get(c["_verdict"], c["_verdict"])] += 1
        row = {k: c[k] for k in ("where", "text", "source", "time")}
        row["verdict"] = c["_verdict"]
        if c["_saw"]:
            row["saw"] = c["_saw"]
        if c["_why"] and c["_why"] != NOT_GIVEN:
            row["why"] = c["_why"]
        rows.append(row)
    n = len(claims)
    out = {"state": "ran" if ran else "not_run", "statements": n, **counts, "claims": rows}
    if not ran:
        out["why"] = (
            "this account holds no statement for an independent verifier to check"
            if not n
            else "its 1 statement was not given to an independent verifier"
            if n == 1
            else f"none of its {n} statements was given to an independent verifier"
        )
    return out


def verification_lines(ver, vdir, answers):
    """What `build` prints of the verification, before its checks."""
    n = ver["statements"]
    if not n:
        return ["VERIFICATION: nothing to verify: the judgment holds no statement a verifier would check"]
    if ver["state"] != "ran":
        return [
            f"VERIFICATION: not run: none of the {n} statement(s) a verifier would check was checked (riffsheet.md "
            f"says so on its first line). To check them: {util.CMD} verify DIR --judgment J --out V"
        ]
    why = {}
    for c in ver["claims"]:
        if c.get("why"):
            why[c["why"]] = why.get(c["why"], 0) + 1
    return [
        f"VERIFICATION ({os.path.abspath(vdir)}): {n} statement(s): {ver['confirmed']} confirmed, "
        f"{ver['uncertain']} the verifier could not tell (marked uncertain), {ver['refuted']} refuted (problems "
        f"under CHECKS), {ver['unchecked']} not checked"
        + (" (" + ", ".join(f"{k} {w}" for w, k in why.items()) + ")" if why else "")
    ] + ["  - " + m for m in (answers.msgs if answers else [])]
