"""`verify`: the statements of a judgment that the tool cannot check against its own measurements, each with the
evidence an independent verifier needs (V/claims.json and V/packs/), and, for `build --verified V`, the verifier's
answers (V/answers.json) applied to the riffsheet.

A statement is a claim when it carries a source mark other than `measured` (`{words|seen:VIEW}`, the older
`{words|VIEW}`, `{words|inferred:ID,VIEW}`, `{words|heard:CLIP}`, `{words|own:WHAT}`, `{words|?}`), or when it is a
sentence of segment prose with no mark in it. Prose is split after `.`, `?` or `!` followed by white space: the text
is split, not read. A `measured` statement is checked against the measurements by `build`.

The tool judges no claim: it gathers what shows one. A claim's evidence is the view it cites; for one citing none,
frames over its stretch (a few cells each, on as few shared sheets as hold them); for a claim about the sound (it
cites a heard: clip, a sound: or loud: item, or a sound window), the sound of its window as WAV with the numbers
measured there. The verifier is given only V, and its job is to find errors.
"""

import os
import re
import shlex
import shutil

from . import util
from .details import CONFIRM_MIN_SIDE, confirm_views, view_name
from .hearing import LISTEN_RATE, clip_name, listen_clips
from .ledger import by_id as ledger_by_id
from .media import extract_cells, run
from .scandir import frames_between, load_dir, nearest_frame, scratch_dir
from .sheets import cell_dims, compose, report_images
from .util import die, fmt_t, mmss, read_json, write_json, write_text

MARK_RE = re.compile(r"\{([^{}|]+)\|([^{}]*)\}")  # {words|source}, the marks `build` takes out of the text
SOURCE_KINDS = ("seen", "measured", "inferred", "heard", "own")
UNCERTAIN = "?"  # {words|?}: the agent could not settle it; it goes out tagged uncertain
SENTENCE_END_RE = re.compile(r"(?<=[.?!])\s+")
# where marks stand besides segment prose (`build` takes them out of these): only marked statements there are claims
ENTITY_FIELDS = (("people", "semantic"), ("objects", "semantic"), ("objects", "description"))
SOUND_ID_PREFIXES = ("sound:", "loud:")  # ledger items of the sound: a claim citing one is about the sound
SOUND_WINDOW_RE = re.compile(r"sound_(\d+(?:\.\d+)?)_(\d+(?:\.\d+)?)")  # a sound window by name, as `listen` cuts
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
# frames given for a stretch no cited view shows: one from each shot in it, then spread over it; enough to see
# what holds through a stretch, few enough that a sheet of 480 px cells carries the frames of two claims
PACK_MOMENTS = 4
SOUND_PAD_S = 0.5  # a cited sound item's window is heard with this much before and after it (an event is a moment)
WRITTEN = ("claims.json", "answers.json", "README.md", "packs")  # what a verify folder holds; a new run removes it
CLAIM_KEYS = ("claim", "text", "sentence", "where", "source", "time", "at", "cites", "pack", "moments", "note")


# ----------------------------------------------------------------------------- the claims of a judgment
def _number(s):
    try:
        float(s)
    except ValueError:
        return False
    return True


def parse_source(src):
    """A mark's source as (kind, refs, at): kind one of SOURCE_KINDS or `?`; refs the views, ids or clip it names
    (one free text for `own`); at the moment `@T` picks on a view of several moments. `{words|VIEW}`, written before
    sources had kinds, is `seen`."""
    src = src.strip()
    if src == UNCERTAIN:
        return UNCERTAIN, [], None
    kind, sep, rest = src.partition(":")
    if not (sep and kind in SOURCE_KINDS):
        kind, rest = "seen", src
    rest = rest.strip()
    if kind == "inferred":
        return kind, [x.strip() for x in rest.split(",") if x.strip()], None
    if kind == "seen":
        view, sep, t = rest.rpartition("@")
        if sep and _number(t):
            return kind, [view.strip()], float(t)
    return kind, [rest], None


def source_text(kind, refs, at):
    if kind == UNCERTAIN:
        return UNCERTAIN
    return f"{kind}:" + ",".join(refs) + (f"@{at:g}" if at is not None else "")


def _plain(text):
    """The text with each mark's words in place of the mark, and where each mark's words stand in it."""
    out, spans, pos, n = [], [], 0, 0
    for m in MARK_RE.finditer(text):
        out.append(text[pos : m.start()])
        n += m.start() - pos
        spans.append((n, n + len(m.group(1)), m))
        out.append(m.group(1))
        n += len(m.group(1))
        pos = m.end()
    out.append(text[pos:])
    return "".join(out), spans


def _sentences(plain):
    """[start, end) of each sentence: the text split after . ? or ! followed by white space."""
    out, a = [], 0
    for m in SENTENCE_END_RE.finditer(plain):
        out.append((a, m.start()))
        a = m.end()
    out.append((a, len(plain)))
    return [(a, b) for a, b in out if plain[a:b].strip()]


def _squeeze(s):
    return " ".join(s.split())


def statements(text, prose):
    """The claims one piece of judgment text makes, in the order written: each marked statement but a measured one,
    and, in prose (`prose`), each sentence with no mark in it. A marked statement keeps the sentence it stands in."""
    plain, spans = _plain(text)
    sents = _sentences(plain)
    items = []
    for a, b, m in spans:
        kind, refs, at = parse_source(m.group(2))
        if kind == "measured" or not m.group(1).strip():
            continue
        c = {"text": _squeeze(m.group(1)), "source": source_text(kind, refs, at), "_how": (kind, refs, at)}
        around = _squeeze(" ".join(plain[x:y] for x, y in sents if x < b and y > a))
        if around.rstrip(".?!") != c["text"].rstrip(".?!"):
            c["sentence"] = around
        if at is not None:
            c["at"] = at
        items.append((a, c))
    if prose:
        for a, b in sents:
            if not any(x < b and y > a for x, y, _ in spans) and re.search(r"\w", plain[a:b]):
                items.append((a, {"text": _squeeze(plain[a:b]), "source": None, "_how": (None, [], None)}))
    return [c for _, c in sorted(items, key=lambda x: x[0])]


def claims_of(J, t):
    """Every claim of judgment J, in the order written: segment prose first, then people and objects. `t` reads a
    judgment time (Judgment.t), so a claim's time is the stretch `build` gives its statement (the segment's window,
    the entity's time range). Keys starting with _ are not written to claims.json."""
    out = []
    t0 = 0.0
    for k, sg in enumerate(J.get("segments") or []):
        t1 = t(sg.get("to", "end"), f"segments[{k}].to")
        span = [round(t0, 3), round(t1, 3)]
        label = f"segment {k + 1} [{mmss(t0)}-{mmss(t1)}]"
        for c in statements((sg.get("text") or "").strip(), True):
            out.append({**c, "where": f"segments[{k}].text", "time": span, "_place": ("segments", k), "_label": label})
        t0 = t1
    for coll, field in ENTITY_FIELDS:
        for k, e in enumerate(J.get(coll) or []):
            span = [round(t(x, e.get("id")), 3) for x in e.get("time", [0, "end"])]
            label = f"{'person' if coll == 'people' else 'object'} {e.get('id')}"
            for c in statements(e.get(field) or "", False):
                out.append({**c, "where": f"{coll}[{k}].{field}", "time": span, "_place": (coll, k), "_label": label})
    for n, c in enumerate(out, 1):
        c["claim"] = f"c{n}"
    return out


def _key(c):
    """What a claim says, where, on what source, over what time: an answer counts for a claim only while it is so."""
    return (c.get("where"), c.get("text"), c.get("source"), tuple(c.get("time") or ()))


# ----------------------------------------------------------------------------- the evidence packs
def resolve_view(d, views, ref):
    """The picture a cited view names: a view of this scan by the name the tool printed (a `zoom` image, a shot frame,
    a `frames` sheet), another picture the tool wrote in the scan folder, or one of the agent's own, by its path."""
    view, sep, t = ref.rpartition("@")
    name = view_name(view if sep and _number(t) else ref)
    v = views.get(name)
    if v:
        return os.path.join(d, v["image"])
    for p in (
        os.path.join(d, "look", name + ".jpg"),
        os.path.join(d, "shots", name + ".jpg"),
        os.path.join(d, name + ".jpg"),
    ):
        if os.path.isfile(p):
            return p
    p = os.path.expanduser(ref.strip())
    for q in (p, os.path.join(d, p)):
        if os.path.isfile(q) and q.lower().endswith(IMAGE_EXTS):
            return os.path.abspath(q)
    return None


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
        """The chosen frames of every claim, in time order, on as few sheets as hold them (cells 480 px on the long
        side, the size a view needs to confirm a detail); each claim gets the sheets holding its frames."""
        frames = sorted({f for fs in self.frames.values() for f in fs})
        if not frames:
            return []
        info = self.idx["facts"]
        cw, ch, _ = cell_dims(info, None, CONFIRM_MIN_SIDE)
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

    def sound(self, a, b, sounds):
        name = f"sound_{a:05.2f}_{b:05.2f}"
        wav, js = os.path.join(self.dir, name + ".wav"), os.path.join(self.dir, name + ".json")
        if not os.path.exists(wav):
            cut_sound(self.idx["video"], a, b, wav)
            write_json(js, sound_numbers(self.idx, self.words, sounds, a, b), indent=1, ensure_ascii=False)
        return [self.rel(wav), self.rel(js)]


def gather(d, idx, pts, words, claims, v):
    """Fill in each claim's evidence: `cites` (the ledger items and sound windows it names, as measured), `pack`
    (the files to check it on) and `note` (what could not be given, and why)."""
    views = confirm_views(idx, pts)
    ledger = ledger_by_id(d)
    sounds = sound_items(d)
    clips = listen_clips(d)
    P = Packs(d, idx, pts, words, v)
    has_audio = idx["facts"].get("has_audio")
    for ci, c in enumerate(claims):
        kind, refs, _ = c["_how"]
        pics, cited, windows, notes = [], [], [], []
        sound = kind == "heard"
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
            if kind == "inferred" and (r in ledger or r in sounds):
                it = ledger.get(r) or {
                    "id": r,
                    "kind": "sound",
                    "time": [sounds[r]["from"], sounds[r].get("to", sounds[r]["from"])],
                }
                cited.append({k: it[k] for k in ("id", "kind", "time", "summary") if k in it})
                if r in sounds:
                    cited[-1]["measured"] = sounds[r]
                sound = sound or r.startswith(SOUND_ID_PREFIXES)
                continue
            p = resolve_view(d, views, r)
            if p:
                pics.append(P.view(p))
            elif kind == "seen":
                notes.append(f"the cited view '{r}' is not in the scan folder; frames over the stretch instead")
            else:
                notes.append(f"'{r}' is neither an item of the scan's ledger nor a view of this scan")
        if cited:
            c["cites"] = cited
        c["pack"] = pics
        if sound:
            if not has_audio:
                notes.append("the video has no audio track")
            else:
                c["pack"] += P.sound(*sound_window(c, cited, windows, P.dur), sounds)
        elif not pics:
            P.frames[ci] = moments(idx, pts, c["time"][0], c["time"][-1])
        if notes:
            c["note"] = "; ".join(notes)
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
- `source`: what its writer says it rests on. `seen:` a picture; `inferred:` the measurements or pictures it was
  inferred from; `heard:` a sound file the writer listened to; `own:` other means the writer used; `?` the writer was
  not sure; `null` nothing named.
- `cites`: the measurements it names, with their times in seconds and what was measured.
- `pack`: the files to check it on, relative to this folder.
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
cannot_tell. A statement inferred from measurements is confirmed only when they bear it out.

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
    from .build import Judgment  # build imports this module (apply_verified), so not at the top

    d = os.path.abspath(a.dir)
    idx, pts, words = load_dir(d)
    J = read_json(a.judgment, "judgment file")
    if not isinstance(J, dict):
        die(f"judgment file {a.judgment}: expected a JSON object (format in references/METHOD.md, section 9)")
    claims = claims_of(J, Judgment(d, idx, pts, words).t)
    v = os.path.abspath(a.out)
    others = fresh_folder(v)
    imgs, P = gather(d, idx, pts, words, claims, v)
    write_json(
        os.path.join(v, "claims.json"),
        [{k: c[k] for k in CLAIM_KEYS if k in c} for c in claims],
        indent=1,
        ensure_ascii=False,
    )
    write_text(os.path.join(v, "README.md"), readme(len(claims)))
    marked = sum(1 for c in claims if c["source"] is not None)
    print(
        f"verify: {len(claims)} claim(s) in {v}/claims.json: {marked} marked statement(s) (any source but measured), "
        f"{len(claims) - marked} sentence(s) of prose with no mark; their evidence in {v}/packs:"
    )
    shown = sorted(
        {p for c in claims for p in c["pack"] if p.endswith(IMAGE_EXTS)} - {P.rel(im["path"]) for im in imgs}
    )
    if shown:
        print(f"  {len(shown)} cited view(s): " + ", ".join(shown))
    if imgs:
        print(f"  frames over the stretches no cited view shows ({PACK_MOMENTS} at most per claim):")
        report_images(imgs, v)
    wavs = sorted(P.rel(os.path.join(P.dir, f)) for f in os.listdir(P.dir) if f.endswith(".wav"))
    if wavs:
        print(f"  {len(wavs)} sound file(s), each with the numbers measured over it (.json): " + ", ".join(wavs))
    for c in claims:
        if c.get("note"):
            print(f"  NOTE {c['claim']} ({c['_label']}): {c['note']}")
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
