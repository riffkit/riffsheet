"""`build`: the measured sheet, and riffsheet.json + riffsheet.md from a judgment."""

import difflib
import json
import os
import re
import sys

from . import FORMAT_VERSION, ledger, util
from .audio import PLURALS, change_noun, sound_at_picture, sound_at_summary
from .capabilities import sound_line, stage_lines, stages_of, untested_lines
from .constants import (
    CLOSING_QUOTES,
    DESCENDERS,
    ENTER_KEYS,
    ENTER_STYLES,
    EXIT_REFUSED,
    FORMULA_KEYS,
    LINE_PAUSE_S,
    PACE_BANDS,
    PACE_WORDS,
    SENTENCE_ENDS,
    VIDEO_FORMATS,
)
from .coverage import (
    BOUNDARY_TOL_S,
    EDGE_TOL_S,
    expand,
    frame_interval,
    item_values,
    named_in,
    scan_items,
    segment_body,
    structural,
)
from .details import confirm_views
from .hearing import HEARD_ABOUT, clip_name, hearing_state, listen_clips
from .layers import _near, withdrawn
from .picture import FLASHES
from .report import fix_articles, report_md
from .scandir import load_dir
from .schema import ANALYSIS_SCHEMA, validate
from .sources import Sources, color_measurements
from .transcript import counts_by_character, is_unspaced_script, join_words, speech_doubt
from .util import die, fmt_t, mmss, private, private_doc, read_json, weighted_median, write_json, write_text
from .verify import Answers, verification_lines, verification_record
from .voice import word_mark

PAUSE_LISTED_S = 0.4  # pauses longer than this are listed with a line's pace (a breath, not a word gap)
TREND_MIN_WORDS = 7  # a speed-up or slow-down is judged only on lines this long: halves of 3+ words each
TREND_FASTER = 0.75  # the second half's word spacing under this share of the first's: the line speeds up
TREND_SLOWER = 1.33  # over this share (the inverse of 0.75): it slows down


def pace_of(ws, text=None):
    """Speaking rate of a run of transcript words. Languages written without spaces are counted
    in characters (about one syllable each), others in words; thresholds per unit. `text` is the line
    as corrected (a spelling fix can join two misheard words into one name): the count is taken from
    it, the time from the words' own start and end."""
    if text is None:
        text = " ".join(w["word"] for w in ws)
    letters = [c for c in text if c.isalnum()]
    cjk = sum(1 for c in letters if counts_by_character(c))
    unit = "characters" if letters and cjk / len(letters) > 0.5 else "words"
    n = cjk if unit == "characters" else sum(1 for tok in text.split() if any(c.isalnum() for c in tok))
    dur = max(0.01, ws[-1]["end"] - ws[0]["start"])
    rate = n / dur
    lo, mid, hi = PACE_BANDS[unit]
    band = (
        PACE_WORDS[0] if rate < lo else PACE_WORDS[1] if rate < mid else PACE_WORDS[2] if rate < hi else PACE_WORDS[3]
    )
    gaps = [round(ws[i + 1]["start"] - ws[i]["end"], 2) for i in range(len(ws) - 1)]
    pauses = [[round(ws[i]["end"], 2), g] for i, g in enumerate(gaps) if g > PAUSE_LISTED_S]
    trend = None
    if len(ws) >= TREND_MIN_WORDS:  # word onsets: a word's own length absorbs pauses and line-final drawl
        on = [w["start"] for w in ws]
        h = len(on) // 2
        a = (on[h] - on[0]) / h
        b = (on[-1] - on[h]) / (len(on) - 1 - h)
        trend = "speeds up" if b < TREND_FASTER * a else "slows down" if b > TREND_SLOWER * a else "even"
    return {
        "unit": unit,
        "count": n,
        "per_s": round(rate, 2),
        "band": band,
        "longest_gap_s": max(gaps) if gaps else 0.0,
        "pauses_over_0_4s": pauses,
        "trend": trend,
    }


def parse_range(s, n, what):
    s = str(s).strip()
    a, _, b = s.partition("-")
    try:
        a = int(a)
        b = int(b) if b else a
    except ValueError:
        die(f"{what}: '{s}' must be 'a-b' (integers)")
    if not (0 <= a <= b < n):
        die(f"{what}: '{s}' outside 0..{n - 1}")
    return a, b


class Judgment:
    def __init__(self, d, idx, pts, words):
        self.d, self.idx, self.pts, self.words = d, idx, pts, words
        self.dur = idx["facts"]["duration_video_s"]
        self.shots = {sh["id"]: sh for sh in idx["shots"]}

    def t(self, v, what):
        """A time: seconds, 'Sn' (start of shot n), 'Sn.end' or 'end'."""
        if isinstance(v, (int, float)):
            return float(v)
        v = str(v).strip()
        if v == "end":
            return self.dur
        m = re.fullmatch(r"(S\d+)(\.end)?", v)
        if m and m.group(1) in self.shots:
            sh = self.shots[m.group(1)]
            return sh["end"] if m.group(2) else sh["start"]
        if m:  # shots are numbered by the scan: a judgment written for another scan can name one it lacks
            die(f"{what}: time '{v}' names no shot of this scan (it has S1-S{len(self.shots)}); give seconds")
        try:
            return float(v)
        except ValueError:
            die(f"{what}: time '{v}' must be seconds, Sn, Sn.end or end")

    def region(self, tag):
        p = os.path.join(self.d, "look", tag + ".json")
        if not os.path.exists(p):
            die(f"text region '{tag}' not found (expected look/{tag}.json from the `text` command)")
        return read_json(p, "region file")

    def track_run(self, name):
        """A `track` run's record by its name (look/NAME.json), or None when there is no such run."""
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            return None
        p = os.path.join(self.d, "look", name + ".json")
        rec = read_json(p, "track record") if os.path.exists(p) else None
        return rec if isinstance(rec, dict) and rec.get("kind") == "track" else None

    def states(self, reg, spec, what):
        """'T3' or 'T3-T7' -> list of state dicts from a text-region file."""
        ids = [s["id"] for s in reg["states"]]
        a, _, b = str(spec).partition("-")
        b = b or a
        if a not in ids or b not in ids:
            die(f"{what}: states '{spec}' not in that region (has {ids[0]}..{ids[-1]})")
        return reg["states"][ids.index(a) : ids.index(b) + 1]


def vote_style(styles):
    """Combine per-state layer measurements (weighted by frames): a color wins when states
    holding most of the measured frames agree on it within 40 levels per channel."""
    # a state's fill that agreed with its region's reference color counts as that color
    ok = [({**s, "fill": s.get("agrees_with", s.get("fill"))}, w) for s, w in styles if s.get("measured")]
    total = sum(w for _, w in styles) or 1
    out = {"states_measured": len(ok), "states": len(styles)}
    if not ok:
        out["why"] = sorted({s.get("why", "") for s, _ in styles})
        return out

    def pick(key):
        votes = []
        for s, w in ok:
            if s.get(key):
                for v in votes:
                    if _near(v[0], s[key]):
                        v[1] += w
                        break
                else:
                    votes.append([s[key], w])
        if not votes:
            return None, 0.0
        best = max(votes, key=lambda v: v[1])
        return best[0], best[1] / sum(w for _, w in ok)

    for key in ("fill", "outline_color", "shadow_color", "box_color"):
        v, share = pick(key)
        if v and share >= 0.5:
            out[key] = v
            out[key + "_agree"] = round(share, 2)
    meas_w = sum(w for _, w in ok)
    out["frames_measured_share"] = round(meas_w / total, 2)
    ok = [(s, w) for s, w in ok if s.get("box")]  # size and place: only where they were kept
    if not ok:
        out["size_why"] = sorted({s.get("size_withdrawn", "") for s, _ in styles if s.get("measured")})
        return out
    cy = sorted((s["center"][1], w) for s, w in ok)
    cx = sorted((s["center"][0], w) for s, w in ok)
    out["center"] = [weighted_median(cx), weighted_median(cy)]
    out["box"] = [
        min(s["box"][0] for s, _ in ok),
        min(s["box"][1] for s, _ in ok),
        max(s["box"][2] for s, _ in ok),
        max(s["box"][3] for s, _ in ok),
    ]
    rp = [(s["row_px_1080w"], w) for s, w in ok if s.get("row_px_1080w")]
    out["row_px_1080w"] = weighted_median(sorted(rp)) if rp else None
    out["rows"] = max(s.get("rows", 1) for s, _ in ok)
    return out


def state_layer(st):
    """A text-region state's layer as `build` uses it: the trusted measurement, or why there is none."""
    return st.get("layer") or {"measured": False, "why": "not measured"}


# letter heights (px on a 1080-wide frame) below which a caption is each size; above the last, very_large
SIZE_BANDS = (("very_small", 30), ("small", 55), ("medium", 80), ("large", 120))


def size_class(row_px, text):
    """Letter height from a measured text-row height: a row with descenders is about 1.4 letter
    heights, lower-case without descenders about 1.2, all capitals 1.0. Bands for a 1080-wide frame:
    medium = 55-80 px letters, the usual vertical-video caption."""
    if not row_px:
        return None
    letters = [c for c in text if c.isalpha()]
    if letters and not any(c.islower() for c in letters):
        k = 1.0
    elif any(c in DESCENDERS for c in text):
        k = 1.4
    else:
        k = 1.2
    h = row_px / k
    for name, top in SIZE_BANDS:
        if h < top:
            return name
    return "very_large"


def box_params(b):
    """A graphic's box as the format's params."""
    return {
        "x_ratio": b[0],
        "y_ratio": b[1],
        "width_ratio": round(b[2] - b[0], 3),
        "height_ratio": round(b[3] - b[1], 3),
    }


def count_words(chunk):
    """Words in a caption chunk: space-separated tokens, each Han or kana character counting as one."""
    n = 0
    for tok in chunk.split():
        cj = sum(1 for c in tok if is_unspaced_script(c) and c.isalnum())
        n += cj if cj else 1
    return n


# ----------------------------------------------------------------------------- build stages
# `build` with a judgment file runs in stages on one BuildState: the stages turn the judgment into
# the format's parts (lines, entities, prose, slots), the checks compare them with each other and with
# the measurements, and the last two write the files and print the report. Problems, failed source-mark
# checks and ledger items not accounted for are written out under the analysis's open checks; warnings are
# printed only; statements of what was heard without a passed hearing check refuse the build.
LOW_PROB = 0.5  # a transcript word below this probability is listed as low-probability (shown '?')
CENTERED_TOL = 0.03  # a caption whose center is within this of the frame's middle is centered: no x
NEAR_WHITE = 0xE6  # a fill with every channel at or above this is white, the default: no color written
END_TOL_S = 0.06  # segment and slot ends match a boundary or the clip's end within this (rounding, a frame)
MAX_SLOTS = 4  # the format's slots are funnel stages: hook, build, payoff, call to action at most
SPEAKING_MODES = ("on_camera_dialogue", "voiceover", "no_dialogue")
MEANING_KEYS = {"attention_contract", "payoff_meaning", "proof_surface"}


class BuildState:
    """What the build stages share: the scan, the judgment, and what the stages find."""

    def __init__(self, idx, pts, words, J, jj=None, views=None, d=None, verified=None):
        self.idx, self.pts, self.words, self.J = idx, pts, words, J
        self.jj, self.views = jj, views or {}
        self.d = d or (jj.d if jj else None)
        self.dur = idx["facts"]["duration_video_s"]
        self.cuts = [sh["start"] for sh in idx["shots"][1:]]
        self.cut_word = {sh["start"]: sh.get("in_by", "cut") for sh in idx["shots"][1:]}  # cut, fade, dissolve
        self.flashes = [(e["t"], e["kind"]) for e in idx["events"] if e["kind"] in FLASHES]  # no new shot
        self.problems, self.warnings = [], []
        self.vsegs, self.line_facts = [], []
        self.line_words = {}  # voice segment id -> its transcript words
        self.speaking = "none"
        self.ents, self.ids = [], set()
        self.cap_report = []
        self.psegs, self.prose = [], ""
        self.report = {}  # the judgment's report with its source marks taken out
        self.report_notes = []  # the report's statements that go out uncertain, each with its field
        self.slots = []
        self.meta = None
        self.own_means, self.tool_gaps = [], []
        self.motion = []  # each caption's and graphic's `track` run: what went into its params, and the rest
        self.motion_used = {}  # the ledger id of each entrance taken into params -> who took it
        self.heard, self.unheard = [], []  # unheard: statements given as heard without a passed hearing check
        self.hearing = self.hearing_now()
        # the ledger: what the analysis has to account for (coverage.py), and the source marks (sources.py)
        self.ledger = ledger.load(self.d) if self.d else []
        found = {it["id"]: src for it, src in scan_items(idx)}
        cache = {}

        def values(it):
            if it["id"] not in cache:
                cache[it["id"]] = item_values(self.d, it, found.get(it["id"]), pts)
            return cache[it["id"]]

        clips = listen_clips(self.d) if self.d and self.hearing["state"] == "passed" else {}
        # an independent verifier's answers (`build --verified V`): each statement's verdict is applied where the
        # statement is taken out of the judgment (sources.Sources.take)
        self.verified = verified
        self.answers = Answers(verified) if verified else None
        tool_images = [im["path"] for im in idx.get("images", []) if im.get("kind") != "shot"]
        self.src = Sources(
            self.d or "",
            self.views,
            {it["id"]: it for it in self.ledger},
            values,
            color_measurements(idx, pts),
            clips,
            self.hearing["state"] == "passed",
            frame_interval(pts),
            tool_images,
            self.answers,
        )
        self.skips, self.accounted, self.unaccounted = [], {}, []

    def hearing_now(self):
        """The hearing record for this analysis (no audio track: nothing to hear)."""
        if not self.idx["facts"].get("has_audio"):
            return {"state": "no_audio_track"}
        return hearing_state(self.d) if self.d else {"state": "not_taken", "checks_answered": 0, "checks_passed": 0}

    @property
    def confirmed(self):
        return self.src.confirmed

    def add(self, e):
        if e["id"] in self.ids:
            self.problems.append(f"entity id '{e['id']}' used twice")
        self.ids.add(e["id"])
        self.ents.append(e)

    def take_marks(self, text, window, where, uncertain, prose=False):
        """Take the source marks out of a piece of judgment text, checking each, and record the statements a
        verifier is given (sources.Sources.take)."""
        return self.src.take(text, window, where, uncertain, prose)

    def segment_at(self, t, before=0.0):
        """The prose segment holding time t (counted from `before` seconds ahead of its start)."""
        return next((p for p in self.psegs if p["window"][0] - before <= t < p["window"][1]), None)

    def boundaries(self):
        return [p["window"][0] for p in self.psegs[1:]]

    def changes_at(self, times, word="cut", at=""):
        """Shot changes at these times in words: `word` and the times when all are cuts ("cut 2.000,
        4.000"), else each with its own word ("fade 4.250, cut 6.375"); `at` goes after each word."""
        ws = [self.cut_word.get(c, "cut") for c in times]
        if all(w == "cut" for w in ws):
            return f"{word}{at} " + ", ".join(f"{fmt_t(c)} s" for c in times)
        return ", ".join(f"{w}{at} {fmt_t(c)} s" for w, c in zip(ws, times))

    def person_ids(self):
        return {e["id"] for e in self.ents if e["kind"] in ("person", "source_image")}


def sentence_pause_warnings(k, a_, ws):
    """One line is one sentence (references/METHOD.md, section 5): a sentence end with a pause after it
    inside a line is two lines in one; a comma with a pause after it may be one too (recognizers often
    join two sentences with a comma)."""
    out = []
    for j in range(len(ws) - 1):
        gap = ws[j + 1]["start"] - ws[j]["end"]
        end = ws[j]["word"].strip().rstrip(CLOSING_QUOTES)
        if gap >= LINE_PAUSE_S and end.endswith(SENTENCE_ENDS):
            out.append(
                f"vs{k}: '{ws[j]['word'].strip()}' (word {a_ + j}) ends a sentence and a {gap:.2f} s "
                f"pause follows; one line is one sentence: end the line at word {a_ + j}"
            )
        elif gap >= LINE_PAUSE_S and end.endswith((",", "，", "、", ";", "；")):
            out.append(
                f"vs{k}: '{ws[j]['word'].strip()}' (word {a_ + j}) is followed by a {gap:.2f} s pause; "
                f"if the words up to it make a complete sentence, end the line at word {a_ + j}"
            )
    return out


def line_fact(k, ws, pace, crossing, low, text, doubt, span):
    """The LINES row `build` prints for one spoken line."""
    return (
        f"  vs{k} {word_mark(ws[0], 'start')}{fmt_t(ws[0]['start'])}–"
        f"{word_mark(ws[-1], 'end')}{fmt_t(ws[-1]['end'])} s {pace['per_s']} {pace['unit']}/s "
        f"= {pace['band']}"
        + (f", {pace['trend']}" if pace["trend"] and pace["trend"] != "even" else "")
        + (f", pauses {pace['pauses_over_0_4s']}" if pace["pauses_over_0_4s"] else "")
        + (
            f", crosses {crossing}: its [voice:vs{k}] goes in the segment holding {fmt_t(ws[0]['start'])} s, "
            "where it starts"
            if crossing
            else ""
        )
        + (f", low-prob: {' '.join(low)}" if low else "")
        + (
            f", POSSIBLY NOT SPEECH by the recognizer's own estimates ({doubt}): check the mouth "
            f"(`mouth --words {span}`) before taking it as speech"
            if doubt
            else ""
        )
        + f"  | {text}"
    )


def build_lines(s):
    """Spoken lines: voice segments with measured times and pace, and the facts printed under LINES."""
    words = s.words
    for k, ln in enumerate(s.J.get("lines", []), 1):
        a_, b_ = parse_range(ln.get("words", ""), len(words), f"lines[{k - 1}].words")
        ws = words[a_ : b_ + 1]
        text = join_words([w["word"] for w in ws])
        src, notes = {"time_range": "measured", "text": "measured"}, []
        for old, new in (ln.get("fix") or {}).items():
            if old not in text:
                s.problems.append(f"vs{k}: fix '{old}' not found in transcript text '{text}'")
            text = text.replace(old, new, 1)
            notes.append(f"transcript '{old}' -> '{new}' (seen in a word-for-word caption)")
        if ln.get("text"):
            text = ln["text"]
            src["text"] = "seen"
        low = [w["word"] for w in ws if w.get("prob") is not None and w["prob"] < LOW_PROB]
        crosses = [c for c in s.cuts if ws[0]["start"] < c < ws[-1]["end"]]
        pace = pace_of(ws, text)  # counted on the line as corrected, timed on its words
        s.warnings += sentence_pause_warnings(k, a_, ws)
        seg = {
            "id": f"vs{k}",
            "time_range": [round(ws[0]["start"], 2), round(ws[-1]["end"], 2)],
            "text": text.strip(),
            "mode": ln.get("mode", "on_camera_dialogue"),
            "speaker": ln.get("speaker"),
        }
        for f in ("mode", "speaker"):
            if f in (ln.get("inferred") or []):
                src[f] = "inferred"
            if f in (ln.get("cannot_judge") or []):
                src[f] = "cannot_judge_locally"
        seg["_src"] = src
        seg["_pace"] = pace
        if low:
            notes.append("low-probability words: " + ", ".join(low))
        if crosses:
            notes.append("line runs across " + s.changes_at(crosses, "cut(s)", " at"))
        if ln.get("uncertain"):
            notes.append("uncertain: " + "; ".join(ln["uncertain"]))
        if notes:
            seg["_notes"] = notes
        if seg["mode"] not in SPEAKING_MODES:
            s.problems.append(f"vs{k}: mode '{seg['mode']}' is not on_camera_dialogue / voiceover / no_dialogue")
        if seg["mode"] != "no_dialogue" and not seg["speaker"]:
            s.problems.append(f"vs{k}: speaker missing")
        s.vsegs.append(seg)
        s.line_words[seg["id"]] = ws
        tm = s.idx.get("transcript_meta") or {}
        doubts = [t for t in tm.get("lines", []) if t["i"] in {w["seg"] for w in ws} and speech_doubt(t, tm)]
        doubt = speech_doubt(max(doubts, key=lambda t: t["no_speech_prob"]), tm) if doubts else None
        crossing = s.changes_at(crosses) if crosses else ""
        s.line_facts.append(line_fact(k, ws, pace, crossing, low, seg["text"], doubt, f"{a_}-{b_}"))
    s.speaking = speaking_mode(s.vsegs)


def check_words_used_once(s):
    """A transcript word belongs to one spoken line, and a word of a line is not also music."""
    used = {}
    for k, ln in enumerate(s.J.get("lines", []), 1):
        a_, b_ = parse_range(ln.get("words", ""), len(s.words), "lines")
        for i in range(a_, b_ + 1):
            if i in used:
                s.problems.append(f"word {i} is in both {used[i]} and vs{k}")
            used[i] = f"vs{k}"
    for m in s.J.get("music_words", []):
        a_, b_ = parse_range(m.get("words", ""), len(s.words), "music_words")
        for i in range(a_, b_ + 1):
            if i in used:
                s.problems.append(f"word {i} is both a spoken line ({used[i]}) and music")
                break


def speaking_mode(vsegs):
    modes = {v["mode"] for v in vsegs if v["mode"] != "no_dialogue"}
    if not modes:
        return "none"
    if modes == {"on_camera_dialogue"}:
        return "on_camera"
    if modes == {"voiceover"}:
        return "voiceover"
    return "mixed"


def build_people(s):
    for p in s.J.get("people", []):
        tr_ = [round(s.jj.t(x, p["id"]), 3) for x in p.get("time", [0, "end"])]
        unc = list(p.get("uncertain") or [])
        sem = s.take_marks(p.get("semantic", ""), tr_, f"person {p['id']}", unc)
        e = {
            "id": p["id"],
            "kind": "person",
            "semantic": sem,
            "time_range": tr_,
            "attributes": p.get("attributes", {}),
            "params": {},
        }
        src = {f"attributes.{x}": "inferred" for x in p.get("inferred", [])}
        if src:
            e["_src"] = src
        if unc:
            e["_notes"] = unc
        s.add(e)


def caption_chunks(s, c, reg):
    """A caption's chunks [text, on, off] from the region states it reads, the styles of those states
    weighted by frames, and notes on chunks trimmed to the states that show its layer."""
    chunks, styles, trim = [], [], []
    for spec, txt in c.get("read", []):
        sts = s.jj.states(reg, spec, f"caption {c['id']}")
        # a state measured as showing no drawn layer (the strokes held before it left as it began,
        # nothing drawn held through it) is not part of the caption: a chunk ends before it.
        # Trimmed at either end, with a note; inside a chunk it splits two displays
        gone = [x["id"] for x in sts if x.get("empty")]
        if gone:
            while sts and sts[-1].get("empty"):
                sts = sts[:-1]
            while sts and sts[0].get("empty"):
                sts = sts[1:]
            if not sts or any(x.get("empty") for x in sts):
                s.problems.append(
                    f"caption {c['id']}: chunk {spec} includes {', '.join(gone)}, measured as showing "
                    f"no drawn layer; read the states on either side as separate chunks"
                )
                if not sts:
                    continue
            else:
                trim.append(
                    f"chunk {spec} taken as {sts[0]['id']}-{sts[-1]['id']} "
                    f"({fmt_t(sts[0].get('appearing_from', sts[0]['on']))}–{fmt_t(sts[-1]['off'])}): "
                    f"{', '.join(gone)} shows no drawn layer (measured)"
                )
        # times are the states' own edges: the frames where the layer's pixels changed
        chunks.append([txt, sts[0].get("appearing_from", sts[0]["on"]), sts[-1]["off"]])
        styles += [(state_layer(x), x["frames"]) for x in sts]
        if any(x.get("on_clipped") for x in sts[:1]) or any(x.get("off_clipped") for x in sts[-1:]):
            s.problems.append(
                f"caption {c['id']}: a chunk touches the edge of the `text` window; "
                "re-run `text` over a window that contains the whole caption (end it a second past "
                "where the caption leaves, never on a cut: a caption can stay into the next shot)"
            )
    return chunks, styles, trim


def caption_moving_states(s, c, reg, sty):
    """States of a caption in which the layer kept changing across the caption's own text line.

    Words per caption is measured only when every chunk is one display: a state in which the layer
    kept changing where this caption sits (a word-by-word reveal not separated) shows several displays,
    and its words-per-caption would be too high. Only changes reaching across the caption's own text
    line count: a recorded screen changing beside the caption in the same region says nothing about it."""
    cb = sty.get("box")
    cy_ = c.get("position_y_ratio")
    if cb:
        mid, half = (cb[1] + cb[3]) / 2, 0.25 * (cb[3] - cb[1])
    elif isinstance(cy_, (int, float)):
        mid, half = cy_, 0.005
    else:
        mid, half = None, 0
    return [
        x["id"]
        for spec, _ in c.get("read", [])
        for x in s.jj.states(reg, spec, c["id"])
        if x.get("changes_inside")
        and (mid is None or (x["changes_inside"][1] <= mid - half and x["changes_inside"][3] >= mid + half))
    ]


CAPTION_READ_KEYS = (
    "color",
    "outline_color",
    "box_color",
    "approximate_size",
    "position_y_ratio",
    "position_x_ratio",
    "cue_max_words",
)


def build_caption(s, c):
    """One caption entity: its text and times from the states it reads, its style from their pixels,
    with the agent's own reading replacing a measurement where it gives one."""
    reg = s.jj.region(c["region"])
    chunks, styles, trim = caption_chunks(s, c, reg)
    if not chunks:
        s.problems.append(f"caption {c['id']}: no 'read' chunks")
        return
    sty = vote_style(styles)
    text = " ".join(t for t, _, _ in chunks if t)
    params = {"text": text}
    src = {"time_range": "measured", "params.cue_max_words": "measured"}
    if sty.get("center"):
        params["position_y_ratio"] = round(sty["center"][1], 3)
        src["params.position_y_ratio"] = "measured"
        if abs(sty["center"][0] - 0.5) >= CENTERED_TOL:
            params["position_x_ratio"] = round(sty["center"][0], 3)
            src["params.position_x_ratio"] = "measured"
    size = size_class(sty.get("row_px_1080w"), text)
    if size:
        params["approximate_size"] = size
        src["params.approximate_size"] = "measured"
    fill = sty.get("fill")
    if fill and not all(int(fill[i : i + 2], 16) >= NEAR_WHITE for i in (1, 3, 5)):
        params["color"] = fill
        src["params.color"] = "measured"
    for key in ("outline_color", "box_color"):
        if sty.get(key):
            params[key] = sty[key]
            src["params." + key] = "measured"
    moving = caption_moving_states(s, c, reg, sty)
    if moving:
        notes_cue = (
            f"cue_max_words not measured: the layer kept changing inside {', '.join(moving)} (a "
            f"reveal the `text` split did not separate)"
        )
        src.pop("params.cue_max_words", None)
    else:
        notes_cue = None
        params["cue_max_words"] = max(count_words(t) for t, _, _ in chunks)
    for key in ("voice_anchor", "visual_anchor", "highlight_words", "highlight_color"):
        if c.get(key):
            params[key] = c[key]
    notes = trim + ([notes_cue] if notes_cue else [])
    for key in CAPTION_READ_KEYS:
        if key in c:  # the agent's own reading replaces a measurement
            if key in params and params[key] != c[key]:
                notes.append(f"{key}: measured {params[key]}, set to {c[key]} by reading ({c.get('why', 'see notes')})")
            params[key] = c[key]
            src["params." + key] = "seen"
            if c[key] is None:
                params.pop(key)
    if sty.get("shadow_color") and "outline_color" not in params:
        notes.append(f"measured a shadow {sty['shadow_color']}, not an outline")
    if not sty.get("states_measured"):  # worded as `text` words each state (layers.layer_line)
        for word, was in (("withdrawn", True), ("not measured", False)):
            why = sorted({ly.get("why", "") for ly, _ in styles if withdrawn(ly) == was})
            if why:
                notes.append(f"style {word}: " + "; ".join(why))
    elif sty.get("size_why"):  # each a size and place measured and not kept
        notes.append("size and place withdrawn: " + "; ".join(sty["size_why"]))
    tr = [round(chunks[0][1], 3), round(chunks[-1][2], 3)]
    unc = list(c.get("uncertain") or [])
    sem = s.take_marks(c.get("semantic", ""), tr, f"caption {c['id']}", unc)
    notes += unc
    if len(chunks) > 1:  # how the caption split into cues over time, each as its words are read
        params["cue_texts"] = [t for t, _, _ in chunks]
    e = {
        "id": c["id"],
        "kind": "subtitle",
        "semantic": sem,
        "time_range": tr,
        "attributes": {},
        "params": params,
        "_src": src,
        "_measured_style": sty,
        "_cues": [{"text": t, "time_range": [round(a, 3), round(b, 3)]} for t, a, b in chunks],
    }
    if moving:
        e["_word_by_word"] = True  # a state the `text` split did not separate: the words come in inside it
    wt = spoken_word_times(s, params)
    if wt:
        e["_word_times"] = wt
    elif params.get("voice_anchor") in s.line_words:
        notes.append(f"no word of the caption is a word of {params['voice_anchor']}'s transcript: no word times")
    if notes:
        e["_notes"] = notes
    take_motion(s, c, e)
    e["_region"] = c["region"]
    e["_trim"] = trim
    s.add(e)


def entrance_keys(enter, caption):
    """A `track` record's measured entrance as a caption's or graphic's params: the six keys, all or none (a caption
    also takes enter_style), or None when the record holds no whole entrance."""
    if not isinstance(enter, dict):
        return None
    nums = [enter.get(k) for k in ENTER_KEYS[:5]]
    ease = enter.get("enter_ease")
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in nums + list(ease or [])):
        return None
    if not (isinstance(ease, list) and len(ease) == 4):
        return None
    out = {k: enter[k] for k in ENTER_KEYS}
    if caption and enter.get("enter_style") in ENTER_STYLES:
        out = {"enter_style": enter["enter_style"], **out}
    return out


def take_motion(s, x, e):
    """A caption's or graphic's `"motion": "NAME"`: the `track` run that measured how it moves. When the run
    measured an entrance that lies at the start of the entity's time, its keys go into the params (ENTER_KEYS, and
    enter_style for a caption), tagged measured; the run's exit and its unresolved stretches go to `_local.motion`,
    as does why no entrance was taken."""
    name = x.get("motion")
    if name is None:
        return
    what = f"{'caption' if e['kind'] == 'subtitle' else 'graphic'} {e['id']}"
    rec = s.jj.track_run(name)
    if rec is None:
        s.problems.append(f"{what}: motion '{name}' is no `track` run of this scan folder (look/{name}.json)")
        return
    out = {"id": e["id"], "track": name}
    seg = next((g for g in rec.get("segments") or [] if g.get("kind") == "enter"), None)
    keys = entrance_keys(rec.get("enter"), e["kind"] == "subtitle")
    a = e["time_range"][0]
    if keys and seg and not (a - EDGE_TOL_S - keys["enter_dur"] <= seg["from"] <= a + EDGE_TOL_S + keys["enter_dur"]):
        s.problems.append(
            f"{what}: the `track` run {name} measured an entrance at {fmt_t(seg['from'])}-{fmt_t(seg['to'])} s, "
            f"not where the {what.split()[0]} comes on ({fmt_t(a)} s): give the run over its own entrance"
        )
        keys = None
        out["enter_why"] = "the run's entrance is not where it comes on"
    elif keys:
        e["params"].update(keys)
        src = e.setdefault("_src", {})
        for k in keys:
            src["params." + k] = "measured"
        if seg and seg.get("id"):
            s.motion_used[seg["id"]] = f"{what} takes its entrance (motion {name})"
        out["enter"] = "in params" + (f" (from {seg['id']})" if seg and seg.get("id") else "")
    else:
        why = [
            u["why"] for u in rec.get("unresolved") or [] if seg and u["from"] <= seg["to"] and seg["from"] <= u["to"]
        ]
        out["enter_why"] = (
            "; ".join(why) if why else "the run measured no entrance" if not seg else "the entrance was not measured"
        )
    if rec.get("exit"):
        out["exit"] = rec["exit"]
    if rec.get("unresolved"):
        out["unresolved"] = rec["unresolved"]
    s.motion.append(out)


def _plain_word(w):
    return "".join(ch for ch in w.casefold() if ch.isalnum())


def spoken_word_times(s, params):
    """When the caption is the caption of a spoken line: each of its display words (its text split on
    whitespace) with the time the line's transcript says it is spoken, as `word_starts` (seconds from the
    line's start; null for a display word that matches no spoken word) and `word_span` (the line's length).
    Display words and transcript words are matched in order, letters and digits compared without case; a
    caption whose words the transcript does not hold gets none."""
    ws = s.line_words.get(params.get("voice_anchor"))
    if not ws:
        return None
    shown = params["text"].split()
    a = [_plain_word(x) for x in shown]
    b = [_plain_word(w["word"]) for w in ws]
    hit = [None] * len(shown)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            if a[blk.a + k]:
                hit[blk.a + k] = ws[blk.b + k]
    if not any(hit):
        return None
    t0, t1 = ws[0]["start"], ws[-1]["end"]
    return {
        "word_starts": [None if w is None else round(w["start"] - t0, 3) for w in hit],
        "word_span": round(t1 - t0, 3),
    }


SIBLING_KEYS = ("position_y_ratio", "approximate_size", "color", "outline_color", "box_color")


def fill_captions_from_siblings(caps):
    """A caption whose states all change on the same frames as the picture behind it (or whose
    measurement was withdrawn) takes what it lacks from a measured caption of the same region."""
    for e in caps:
        ms = e["_measured_style"]
        lack = [
            k
            for k in SIBLING_KEYS
            if k not in e["params"]
            and not e["_src"].get("params." + k)
            and (
                k in ("position_y_ratio", "approximate_size")
                and not ms.get("box")
                or k not in ("position_y_ratio", "approximate_size")
                and not ms.get("states_measured")
            )
        ]
        sib = next(
            (
                x
                for x in caps
                if x is not e
                and x["_region"] == e["_region"]
                and x["_measured_style"].get("states_measured")
                and x["_measured_style"].get("box")
            ),
            None,
        )
        if not lack or not sib:
            continue
        got = [k for k in lack if k in sib["params"] and sib["_src"].get("params." + k) == "measured"]
        for k in got:
            e["params"][k] = sib["params"][k]
            e["_src"]["params." + k] = "inferred"
        if got:
            e.setdefault("_notes", []).append(f"{', '.join(got)} taken from {sib['id']} (same region, measured)")


def caption_lines(e, trim):
    """The CAPTIONS rows `build` prints for one caption: values read or inferred are tagged so."""
    p_, ms, sr = e["params"], e["_measured_style"], e["_src"]

    def val(k):
        tag = {"seen": " (read)", "inferred": " (inferred)"}.get(sr.get("params." + k), "")
        return f"{p_.get(k)}{tag}" if k in p_ else "-"

    fill = val("color") if "color" in p_ else ("white" if ms.get("fill") else "-")
    return [
        f"  {e['id']}: {e['time_range'][0]:.3f}–{e['time_range'][1]:.3f} s y {val('position_y_ratio')} "
        f"size {val('approximate_size')} fill {fill} outline {val('outline_color')} "
        f"box {val('box_color')} cue {val('cue_max_words')} "
        f"[{ms.get('states_measured')}/{ms.get('states')} states measured"
        f"{'; shadow ' + ms['shadow_color'] if ms.get('shadow_color') else ''}]  {p_['text']}"
    ] + ["      " + x for x in trim]


def build_captions(s):
    for c in s.J.get("captions", []):
        build_caption(s, c)
    caps = [e for e in s.ents if e["kind"] == "subtitle"]
    fill_captions_from_siblings(caps)
    for e in caps:
        e.pop("_region", None)
        s.cap_report += caption_lines(e, e.pop("_trim", []))


def build_graphics(s):
    jj = s.jj
    for g in s.J.get("graphics", []):
        params = {"description": g.get("description", "")}  # marks taken out once the time is known
        if g.get("inline_text"):
            params["inline_text"] = g["inline_text"]
        src = {}
        if g.get("region") and not jj.region(g["region"]).get("states"):
            s.problems.append(
                f"graphic {g['id']}: region {g['region']} was not measured "
                f"({jj.region(g['region']).get('why', '')}); give a tighter box to `element`, or 'box' and 'time'"
            )
            tr = [jj.t(x, g["id"]) for x in g.get("time", [0, "end"])]
        elif g.get("region"):
            reg = jj.region(g["region"])
            sts = jj.states(
                reg, g.get("states", reg["states"][0]["id"] + "-" + reg["states"][-1]["id"]), f"graphic {g['id']}"
            )
            tr = [sts[0].get("appearing_from", sts[0]["on"]), sts[-1]["off"]]
            src["time_range"] = "measured"
            sty = vote_style([(state_layer(x), x["frames"]) for x in sts])
            if sty.get("box") and "box" not in g:
                params.update(box_params(sty["box"]))
                for f in ("x_ratio", "y_ratio", "width_ratio", "height_ratio"):
                    src["params." + f] = "measured"
        else:
            tr = [jj.t(x, g["id"]) for x in g.get("time", [0, "end"])]
        if g.get("box"):
            params.update(box_params(g["box"]))
        elif "x_ratio" not in params:
            why_ = ""
            if g.get("region"):
                sts_ = jj.region(g["region"]).get("states") or []
                why_ = next(
                    (
                        x["layer"].get("why", "")
                        for x in sts_
                        if not (x.get("layer") or {}).get("measured") and x.get("layer")
                    ),
                    "",
                )
            s.problems.append(
                f"graphic {g['id']}: no box: "
                + (f"region {g['region']} measured its times but not its box ({why_}); " if g.get("region") else "")
                + "give 'box': [x0, y0, x1, y1] drawn by eye, with a 'why'"
            )
        params["split"] = bool(g.get("split", False))
        tr = [round(x, 3) for x in tr]
        unc = list(g.get("uncertain") or [])
        params["description"] = s.take_marks(params["description"], tr, f"graphic {g['id']}", unc)
        e = {
            "id": g["id"],
            "kind": "graphic",
            "semantic": s.take_marks(g.get("semantic", ""), tr, f"graphic {g['id']} semantic", unc),
            "time_range": tr,
            "attributes": {},
            "params": params,
        }
        if src:
            e["_src"] = src
        if unc:
            e["_notes"] = unc
        take_motion(s, g, e)
        s.add(e)


def build_objects(s):
    for o in s.J.get("objects", []):
        tr_ = [round(s.jj.t(x, o["id"]), 3) for x in o.get("time", [0, "end"])]
        unc = list(o.get("uncertain") or [])
        desc = s.take_marks(o.get("description", ""), tr_, f"object {o['id']}", unc)
        sem = s.take_marks(o.get("semantic", ""), tr_, f"object {o['id']} semantic", unc)
        e = {
            "id": o["id"],
            "kind": "source_image",
            "semantic": sem,
            "time_range": tr_,
            "attributes": {},
            "params": {"description": desc},
        }
        if unc:
            e["_notes"] = unc
        s.add(e)


# `to` is where a segment or slot ends; Sn is the start of shot n, so one over shot n ends at S(n+1) or Sn.end
TO_HINT = " (`to` is where it ends: Sn is the start of shot n, so one over shot n alone ends at S(n+1) or Sn.end)"


def build_prose(s):
    """Prose segments: each judgment segment's text with its marks checked and taken out, headed by its
    window, with the claims it makes and the measurements that fall inside it."""
    t0 = 0.0
    for k, sg in enumerate(s.J.get("segments", [])):
        t1 = s.jj.t(sg.get("to", "end"), f"segments[{k}].to")
        if t1 <= t0 + 1e-6:
            s.problems.append(f"segments[{k}]: ends at {t1} which is not after its start {t0}{TO_HINT}")
        head = f"[{mmss(t0)}-{mmss(t1)}]"
        unc = list(sg.get("uncertain") or [])
        body = s.take_marks(
            sg.get("text", "").strip(), [t0, t1], f"segment {k + 1} [{mmss(t0)}-{mmss(t1)}]", unc, prose=True
        )
        body = fix_articles(re.sub(r"  +", " ", body))
        ps = {"window": [round(t0, 3), round(t1, 3)], "text": f"{head} {body}"}
        tags = {}
        for lab, val in (
            ("inferred", sg.get("inferred")),
            ("uncertain", unc),
            ("cannot_judge_locally", sg.get("cannot_judge")),
        ):
            if val:
                tags[lab] = val
        changes = sorted([(c, s.cut_word[c]) for c in s.cuts] + s.flashes)
        meas = [f"{w} at {mmss(c)}" for c, w in changes if t0 - EDGE_TOL_S <= c <= t1 + EDGE_TOL_S]
        meas += [
            f"{e['type']} {e['db']} dB at {mmss(e['t'])}"
            for e in (s.idx.get("audio") or {}).get("events", [])
            if t0 <= e["t"] < t1 and mmss(e["t"]) in body
        ]
        if meas:
            tags["measured"] = meas
        if tags:
            ps["claims"] = tags
        s.psegs.append(ps)
        t0 = t1
    if s.psegs and abs(t0 - s.dur) > END_TOL_S:
        s.problems.append(f"segments end at {t0:.2f}, clip ends at {s.dur:.2f} (last 'to' should be 'end')")
    s.prose = "\n\n".join(p["text"] for p in s.psegs)


def speech_unknown(s):
    """Why the speech is not known (speech recognition failed or did not run on a video with sound), or
    None when it is known."""
    st = stages_of(s.idx)["speech_recognition"]
    return st["why"] if st["state"] != "ran" and s.idx["facts"].get("has_audio") else None


def time_pair(tm):
    """Whether a judgment's 'time' is [start, end], each seconds, Sn, Sn.end or end."""
    return isinstance(tm, list) and len(tm) == 2 and all(isinstance(v, (str, int, float)) for v in tm)


def build_own_means(s):
    """Facts the agent established by means the tool does not provide (another program, a service, a source
    of its own), each with what it used: they go out marked as such, never as measured or seen."""
    s.own_means = []
    given = s.J.get("own_means") or []
    if not isinstance(given, list):
        s.problems.append('own_means: give a list, [{"fact": "...", "used": "what you used"}, ...]')
        given = []
    for k, x in enumerate(given):
        if not (
            isinstance(x, dict)
            and isinstance(x.get("fact"), str)
            and x["fact"].strip()
            and isinstance(x.get("used"), str)
            and x["used"].strip()
        ):
            s.problems.append(f'own_means[{k}]: give each as {{"fact": "...", "used": "what you used"}}')
            continue
        e = {"fact": x["fact"].strip(), "used": x["used"].strip()}
        if x.get("time") is not None and not time_pair(x["time"]):
            s.problems.append(f"own_means[{k}]: 'time' is [start, end]")
        elif x.get("time") is not None:
            e["time_range"] = [round(s.jj.t(v, f"own_means[{k}]"), 3) for v in x["time"]]
        s.own_means.append(e)
    gaps = s.J.get("tool_gaps")
    if gaps is not None and not isinstance(gaps, list):
        s.problems.append('tool_gaps: give a list, ["what the tool lacked, and what you did instead", ...]')
    s.tool_gaps = gaps if isinstance(gaps, list) else []


def build_heard(s):
    """What the sound is, as the agent heard it: only after it passed the hearing check for this analysis,
    and each from a sound file `listen` cut. Without a passed check, every such statement refuses the build."""
    given = s.J.get("heard") or []
    if not isinstance(given, list):
        s.problems.append('heard: give a list of statements, [{"clip": NAME, "about": ..., "text": "..."}, ...]')
        return
    if not given:
        return
    if s.hearing["state"] != "passed":
        why = {
            "failed": "this agent's hearing check failed",
            "cannot_hear": "this agent said it cannot open sound",
            "not_taken": "no hearing check was answered for this analysis",
            "no_audio_track": "the video has no audio track",
        }[s.hearing["state"]]
        for k, x in enumerate(given):
            text = str(x.get("text") if isinstance(x, dict) else x)
            s.unheard.append(f"heard[{k}] ({text[:60]}): {why}")
        return
    clips = listen_clips(s.jj.d)
    for k, x in enumerate(given):
        if not (isinstance(x, dict) and isinstance(x.get("text"), str) and x["text"].strip()):
            s.problems.append(f'heard[{k}]: give each as {{"clip": NAME, "about": ..., "text": "..."}}')
            continue
        raw_clip = x.get("clip")
        clip = clip_name(raw_clip) if isinstance(raw_clip, str) else None
        span = clips.get(clip) if clip else None
        if not span:
            s.problems.append(
                f"heard[{k}]: clip {json.dumps(raw_clip, ensure_ascii=False)} is not a sound file `listen` cut in this "
                f"scan folder ({', '.join(sorted(clips)) or 'none yet: run listen'})"
            )
            continue
        if not (isinstance(x.get("about"), str) and x["about"] in HEARD_ABOUT):
            s.problems.append(f"heard[{k}]: 'about' is one of {', '.join(HEARD_ABOUT)}")
            continue
        tm = x.get("time")
        if tm is not None and not time_pair(tm):
            s.problems.append(f"heard[{k}]: 'time' is [start, end] (seconds, Sn, Sn.end or end)")
            continue
        tr = [round(s.jj.t(v, f"heard[{k}]"), 3) for v in tm or span]
        if tr[0] < span[0] - EDGE_TOL_S or tr[1] > span[1] + EDGE_TOL_S or tr[1] <= tr[0]:
            s.problems.append(f"heard[{k}]: time {tr} lies outside the clip it was heard in ({span[0]}–{span[1]} s)")
            continue
        # kept inside the clip and inside this video
        tr = [max(tr[0], span[0], 0.0), min(tr[1], span[1], s.jj.dur)]
        if tr[1] <= tr[0]:
            s.problems.append(f"heard[{k}]: time {tr} lies outside this video (0–{s.jj.dur} s)")
            continue
        s.heard.append(
            {
                "id": f"h{len(s.heard) + 1}",
                "time_range": tr,
                "about": x["about"],
                "text": x["text"].strip(),
                "clip": clip,
                "_src": {"text": "heard"},
            }
        )


def build_slots(s):
    t0 = 0.0
    for k, sl in enumerate(s.J.get("slots", []), 1):
        t1 = s.jj.t(sl.get("to", "end"), f"slots[{k - 1}].to")
        f = sl.get("formula", {})
        miss = [x for x in FORMULA_KEYS if x not in f]
        if miss:
            s.problems.append(f"s{k}: formula missing {', '.join(miss)}")
        mc = f.get("meaning_contract")
        if isinstance(mc, dict) and set(mc) != MEANING_KEYS:
            s.problems.append(f"s{k}: meaning_contract needs attention_contract, payoff_meaning, proof_surface")
        if t1 <= t0 + 1e-6:
            s.problems.append(f"s{k}: ends at {t1} which is not after its start {t0}{TO_HINT}")
        slot = {
            "id": f"s{k}",
            "time_range": [round(t0, 3), round(t1, 3)],
            "formula": f,
            "_src": {"time_range": "inferred", "formula": "inferred"},
        }
        if sl.get("cannot_judge"):
            slot["_src"].update({f"formula.{x}": "cannot_judge_locally" for x in sl["cannot_judge"]})
        s.slots.append(slot)
        t0 = t1


# ---- checks: the format's rules, and consistency with the measurements
def check_cuts_named(s):
    """Every shot change (cut, fade or dissolve) is a segment boundary or is named in its segment; a flash
    or dip over one framing starts no shot and need not be."""
    bounds = s.boundaries()
    for c in s.cuts:
        if any(abs(c - b) <= BOUNDARY_TOL_S for b in bounds):
            continue
        seg = s.segment_at(c)
        if seg and not named_in(c, segment_body(seg)):
            s.problems.append(
                f"{s.cut_word[c]} at {fmt_t(c)} is neither a segment boundary nor named ({mmss(c)}) in its segment"
            )


def check_panel_changes_named(s):
    """A panel change (a cut inside one pane) is a segment boundary or is named in its segment."""
    bounds = s.boundaries()
    for ev in s.idx["events"]:
        if ev["kind"] == "panel":
            seg = s.segment_at(ev["t"])
            if (
                seg
                and not any(abs(ev["t"] - b) <= BOUNDARY_TOL_S for b in bounds)
                and not named_in(ev["t"], segment_body(seg))
            ):
                s.problems.append(
                    f"{ev['id']} panel change at {fmt_t(ev['t'])} (a cut inside one pane?) is not named in its segment"
                )


def check_prose_quotes(s):
    if '"' in s.prose:
        s.problems.append("prose contains the ASCII double-quote character")


def check_image_markers(s):
    pid = s.person_ids()
    for m in re.finditer(r"\[image:([^\]]+)\]", s.prose):
        if m.group(1) not in pid:
            s.problems.append(f"[image:{m.group(1)}] names no person or source_image entity")


def check_entities(s):
    """Objects are labeled by a caption, people and objects appear in prose, caption anchors exist."""
    labeled = {e["params"].get("visual_anchor") for e in s.ents if e["kind"] == "subtitle"}
    for e in s.ents:
        if e["kind"] == "source_image" and e["id"] not in labeled:
            s.problems.append(
                f"object {e['id']}: no caption names it as visual_anchor. 'objects' holds only a filmed "
                f"object some caption labels (marked [image:{e['id']}] in prose, named by that caption's "
                f"visual_anchor); any other filmed thing is described in prose only, with no entry"
            )
        elif e["kind"] in ("person", "source_image") and f"[image:{e['id']}]" not in s.prose:
            s.problems.append(f"{e['kind']} {e['id']} never appears as [image:{e['id']}] in prose")
        if e["kind"] == "subtitle":
            va = e["params"].get("voice_anchor")
            if va and va not in {v["id"] for v in s.vsegs}:
                s.problems.append(f"{e['id']}: voice_anchor {va} is not a voice segment")
            vis = e["params"].get("visual_anchor")
            if vis and vis not in s.ids:
                s.problems.append(f"{e['id']}: visual_anchor {vis} is not an entity")


def check_voice_markers(s):
    """Each spoken line's [voice:X] marker: once in prose, in the segment where the line starts, after
    the marker of the person speaking it."""
    pid = s.person_ids()
    for v in s.vsegs:
        if v["speaker"] and v["speaker"] not in ("protagonist", "narrator") and v["speaker"] not in pid:
            s.problems.append(f"{v['id']}: speaker {v['speaker']} is not protagonist, narrator or a person entity")
        mark = f"[voice:{v['id']}]"
        n = s.prose.count(mark)
        if v["mode"] == "no_dialogue":
            if n:
                s.problems.append(f"{mark} in prose but the line is no_dialogue")
            continue
        if n != 1:
            s.problems.append(f"{mark} appears {n} times in prose (must be once)")
            continue
        st = v["time_range"][0]
        seg = s.segment_at(st, before=EDGE_TOL_S)
        if seg and mark not in seg["text"]:
            k_ = s.psegs.index(seg)
            at = next((j for j, p in enumerate(s.psegs) if mark in p["text"]), None)
            s.problems.append(
                f"{mark} is in segment {at + 1}, but the line starts at {fmt_t(st)}, inside "
                f"segment {k_ + 1} [{mmss(seg['window'][0])}-{mmss(seg['window'][1])}]: put its marker "
                f"there, after the speaker's marker; a line that runs on across the cut is not marked again "
                f"(the next segment says the speaker is still talking)"
            )
            continue  # the speaker check below reads the segment the marker belongs in
        # a speaker who is no person entity (a narrator, or the featured person seen only as hands or
        # from below the face: protagonist with no protagonist entity) has no marker to stand next to
        if seg and v["speaker"] and v["speaker"] in pid:
            left = seg["text"].split(mark)[0]
            mk = re.findall(r"\[image:([^\]]+)\]", left)
            if not mk:
                s.problems.append(f"{mark}: no [image:X] marker before it in its segment")
            elif mk[-1] != v["speaker"]:
                s.problems.append(f"{mark}: nearest marker to its left is {mk[-1]}, speaker is {v['speaker']}")


def check_ids_as_words(s):
    """An entity id is a marker or nothing: written as a plain word it reaches the person's report as
    jargon ("the protagonist"); markers become plain words there ("the main person")."""
    plain = re.sub(r"\[(image|voice):[^\]]*\]", " ", s.prose)
    report = s.report or s.J.get("report") or {}
    rep = (
        " ".join(str(x) for x in report.values() if isinstance(x, str))
        + " "
        + " ".join(str(x) for x in report.get("swappable") or [])
    )
    for name in sorted({x for x in s.person_ids() if re.search(r"[_\d]", x)} | {"protagonist"}):  # id-like
        for where, txt in (("prose", plain), ("report", rep)):
            if re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", txt, re.I):
                s.problems.append(
                    f"{where}: the id '{name}' is written as a plain word; "
                    + (
                        f"write the marker [image:{name}] or plain words"
                        if where == "prose"
                        else "write plain words (the report is read by people, who never see ids)"
                    )
                )


def check_voice_ids(s):
    vids = {v["id"] for v in s.vsegs}
    for m in re.finditer(r"\[voice:([^\]]+)\]", s.prose):
        if m.group(1) not in vids:
            s.problems.append(f"[voice:{m.group(1)}] names no voice segment")
    if s.speaking == "none" and "[voice:" in s.prose:
        s.problems.append("speaking_mode none but prose has [voice:X]")


def check_slots(s):
    """At most four slots, one per funnel stage, each ending on a prose boundary, the last at the end."""
    stages = [x["formula"].get("funnel_stage") for x in s.slots]
    if len(s.slots) > MAX_SLOTS:
        s.problems.append(f"{len(s.slots)} slots (at most {MAX_SLOTS})")
    if len(set(stages)) != len(stages):
        s.problems.append("two slots share a funnel_stage")
    bounds = s.boundaries()
    for x in s.slots[:-1]:
        if not any(abs(x["time_range"][1] - b) <= END_TOL_S for b in bounds):
            s.problems.append(f"{x['id']} ends at {x['time_range'][1]} which is not a prose segment boundary")
    if s.slots and abs(s.slots[-1]["time_range"][1] - s.dur) > END_TOL_S:
        s.problems.append("last slot must end at 'end'")
    for need in ("segments", "slots"):
        if not s.J.get(need):
            s.problems.append(f"no {need} yet")


def check_video_format(s):
    """video_format = how the camera picture is partitioned at one moment, never how many shots. A
    measured split layout must be accounted for: two camera pictures at once is a split video_format;
    a recording, card or screenshot in one pane beside camera footage is a split graphic on single_shot."""
    J = s.J
    vf = J.get("video_format") or "single_shot"
    if vf not in VIDEO_FORMATS:
        s.problems.append(f"video_format '{vf}' is not one of {', '.join(VIDEO_FORMATS)}")
    if vf != "single_shot" and any(g.get("split") for g in J.get("graphics", [])):
        s.problems.append(
            f"video_format {vf} with a split graphic: a recording or card beside camera footage is "
            "a split graphic on single_shot; a split video_format needs two camera pictures at once"
        )
    for P in s.idx.get("panes") or []:
        sg = [g for g in J.get("graphics", []) if g.get("split")]
        if vf == "single_shot" and not sg:
            s.problems.append(
                f"{P['id']}: the frame is split {P['axis']} at {P['seam']:.3f} from {fmt_t(P['on'])} to "
                f"{fmt_t(P['off'])} (measured), but video_format is single_shot and no graphic has split: "
                f"true. Two camera pictures at once: video_format "
                f"{'split_screen_top_bottom' if P['axis'] == 'top/bottom' else 'split_screen_left_right'}; "
                f"a recording, card or screenshot in one pane: a graphic with split: true (region {P['id']} "
                f"via `element`)"
            )


def build_report_text(s):
    """The report's fields with their source marks taken out: each statement there is about the whole video."""
    R = s.J.get("report") or {}
    if not isinstance(R, dict):
        s.problems.append('report: give an object, {"what_happens": "...", "why_it_holds": "...", "swappable": []}')
        R = {}
    out, whole = dict(R), [0.0, s.dur]

    def take(text, field, said):
        unc = []
        plain = s.take_marks(text, whole, f"report {field}", unc)
        s.report_notes += [f"{said}: {x}" for x in unc]
        return plain

    for k in ("what_happens", "why_it_holds"):
        if isinstance(R.get(k), str):
            out[k] = take(R[k], k, k.replace("_", " "))
    if isinstance(R.get("swappable"), list):
        out["swappable"] = [
            take(x, f"swappable[{k}]", "what can change") if isinstance(x, str) else x
            for k, x in enumerate(R["swappable"])
        ]
    s.report = out


def build_skips(s):
    """The ledger items the judgment sets aside, each with why it does not matter for this video."""
    given = s.J.get("skip")
    if given is None:
        return
    if not isinstance(given, list):
        s.problems.append('skip: give a list, [{"id": "cut:3", "why": "why it does not matter here"}, ...]')
        return
    ids = {it["id"]: it for it in s.ledger}
    for k, x in enumerate(given):
        if not (isinstance(x, dict) and isinstance(x.get("id"), str) and isinstance(x.get("why"), str)):
            s.problems.append(f'skip[{k}]: give each as {{"id": "cut:3", "why": "why it does not matter here"}}')
            continue
        if not x["why"].strip():
            s.problems.append(f"skip[{k}]: {x['id']} has no why")
            continue
        if not expand(x["id"], ids):
            s.problems.append(
                f"skip[{k}]: '{x['id']}' is not an item of this analysis's ledger (`build DIR` lists them)"
            )
            continue
        s.skips.append({"id": x["id"], "why": x["why"].strip()})


def ledger_state(s):
    """Whether the ledger check ran: a scan folder written before the ledger existed has none."""
    if s.d and os.path.exists(ledger.ledger_path(s.d)):
        return {"state": "ran"}
    return {
        "state": "not_run",
        "why": "this scan folder has no ledger.json (scanned by an earlier riffsheet): scan the video again for one",
    }


def check_ledger(s):
    """Each ledger item accounted for: cited by a source mark, listed under skip, or used by the judgment's own
    structure (coverage.structural). The rest are listed under LEDGER and in the analysis's open checks."""
    how = {}
    for iid, wheres in s.src.cited().items():
        for w in dict.fromkeys(wheres):
            how.setdefault(iid, []).append(f"cited by a mark in {w}")
    items = {it["id"]: it for it in s.ledger}
    for x in s.skips:
        for iid in expand(x["id"], items):
            how.setdefault(iid, []).append(f"skipped: {x['why']}")
    for iid, ways in structural(s, s.ledger).items():
        how.setdefault(iid, []).extend(ways)
    s.accounted = how
    s.unaccounted = [it for it in s.ledger if not how.get(it["id"])]


def unaccounted_line(it):
    a, b = it["time"]
    when = fmt_t(a) if a == b else f"{fmt_t(a)}–{fmt_t(b)}"
    return (
        f"Not accounted for: {it['id']} at {when} s ({it['summary']}): cite it in a source mark "
        f"({{words|measured:{it['id']}}} or inferred:), or list it under skip with why"
    )


def open_checks(s):
    """Every check that failed or did not run, in the order printed: the format's problems, the failed
    source-mark checks, the ledger items not accounted for, each statement the verifier refuted, then each
    check that did not run, with why (a mark's, or the ledger check)."""
    out = list(s.problems) + s.src.failures() + [unaccounted_line(it) for it in s.unaccounted] + s.src.refuted
    out += [f"{NOT_RUN}{x}" for x in s.src.not_run()]
    led = ledger_state(s)
    if led["state"] != "ran":
        out.append(f"{NOT_RUN}the ledger check: " + led["why"])
    return out


NOT_RUN = "Did not run: "  # how an open check that did not run begins


def check_counts(s):
    """How many of build's checks ran and passed, failed, and did not run, with why: the format's checks (one
    check, passed when they find nothing, else each problem they find a failed check), each check of each source
    mark, the ledger (each item a check, passed when it is accounted for and failed when not; or one check that
    did not run, with why) and each statement the verifier refuted (a failed check). What the verifier said of
    the rest is counted under `_local.verification`."""
    out = {"passed": 0 if s.problems else 1, "failed": len(s.problems) + len(s.src.refuted), "not_run": 0}
    why = {}
    for m in s.src.marks:
        for c in m["checks"].values():
            out[c["state"]] += 1
            if c["state"] == "not_run":
                why[c["why"]] = why.get(c["why"], 0) + 1
    led = ledger_state(s)
    if led["state"] == "ran":
        out["passed"] += len(s.ledger) - len(s.unaccounted)
        out["failed"] += len(s.unaccounted)
    else:
        out["not_run"] += 1
        why["the ledger check: " + led["why"]] = 1
    if why:
        out["not_run_why"] = why
    return out


def build_metadata(s):
    J = s.J
    vf = J.get("video_format") or "single_shot"
    lang = J.get("language") or (s.idx.get("transcript_meta") or {}).get("language")
    s.meta = {
        "duration_seconds": s.dur,
        "video_format": vf,
        "language": lang,
        "speaking_mode": s.speaking,
        "_src": {
            "duration_seconds": "measured",
            # with the speech not transcribed nothing measured whether anyone speaks: "none" only means
            # that the analysis has no spoken lines; with words set aside as not speech (music_words) the
            # value rests on the agent's judgment of them
            "speaking_mode": (
                "cannot_judge_locally" if speech_unknown(s) else "inferred" if J.get("music_words") else "measured"
            ),
            "video_format": "seen" if J.get("video_format") else "default",
            "language": "seen" if J.get("language") else "measured",
        },
    }
    if not lang:
        s.problems.append("language unknown: no transcript language; give 'language' (on-screen text language)")


STAGES = (
    build_lines,
    check_words_used_once,
    build_people,
    build_captions,
    build_graphics,
    build_objects,
    build_prose,
    build_report_text,
    build_own_means,
    build_heard,
    build_slots,
    build_skips,
    check_cuts_named,
    check_panel_changes_named,
    check_prose_quotes,
    check_image_markers,
    check_entities,
    check_voice_markers,
    check_ids_as_words,
    check_voice_ids,
    check_slots,
    check_video_format,
    check_ledger,
    build_metadata,
)  # in this order: problems are printed in the order the stages find them


def music_words(s):
    out = []
    for m in s.J.get("music_words", []):
        a_, b_ = parse_range(m["words"], len(s.words), "music_words")
        out.append(
            {
                "words": m["words"],
                "text": join_words([w["word"] for w in s.words[a_ : b_ + 1]]),
                "why": m.get("why", ""),
            }
        )
    return out


def sound_at_record(c):
    """A change's record under sound_at_picture as riffsheet.json holds it: its events' type, onset, offset from the
    change and level (index.json keeps each band's change and a rise's climb beside them)."""

    def ev(x):
        return {k: x[k] for k in ("type", "t", "dt", "db")}

    return {k: c[k] for k in ("id", "kind", "span")} | {
        "on": [ev(x) for x in c["on"]],
        "nearest": ev(c["nearest"]) if c.get("nearest") else None,
    }


def sound_at_picture_doc(s):
    """Which shot changes, flashes and dips, and caption appearances a sound event falls on, as scan
    measured for the picture changes and the same way for each caption's measured on time (tool-measured:
    times only, not what the sound is)."""
    sc, au = s.idx.get("sound_at_cuts"), s.idx.get("audio")
    if not sc or not au:
        return None
    caps = [
        {"id": e["id"], "kind": "caption", "span": [e["time_range"][0]] * 2}
        for e in s.ents
        if e["kind"] == "subtitle" and e.get("_src", {}).get("time_range") == "measured"
    ]
    cap = sound_at_picture(caps, au["events"], sc["tolerance_s"], sc["duration_s"])
    doc = {
        "tolerance_s": sc["tolerance_s"],
        "peaks_and_rises": sc["rises"],
        "cuts": {
            "summary": sound_at_summary(sc, change_noun(sc["changes"], "cuts", "shot changes")),
            "by_chance": sc["by_chance"],
            "changes": [sound_at_record(c) for c in sc["changes"]],
        },
    }
    fl = sc.get("flashes")
    if fl is not None:
        doc["flashes"] = {
            "summary": sound_at_summary(fl, change_noun(fl["changes"], "flashes or dips", "flashes and dips")),
            "by_chance": fl["by_chance"],
            "changes": [sound_at_record(c) for c in fl["changes"]],
        }
    doc["captions"] = {
        "summary": sound_at_summary(cap, "caption appearances"),
        "by_chance": cap["by_chance"],
        "changes": [sound_at_record(c) for c in cap["changes"]],
    }
    return doc


def analysis_of(s, d, out_dir):
    """The riffsheet.json document."""
    idx, J = s.idx, s.J
    return {
        "format_version": FORMAT_VERSION,
        "prose": s.prose,
        "audio": {"voice_segments": s.vsegs, "heard": s.heard},
        "scene_entities": s.ents,
        "slots": s.slots,
        "metadata": s.meta,
        "_prose_segments": s.psegs,
        "_local": {
            "method": "riffsheet build",
            "scan": os.path.relpath(d, out_dir),
            "stages": stages_of(idx),
            "hearing": s.hearing,
            "tags": "untagged = seen; _src lists measured fields and exceptions only",
            "cuts": s.cuts,
            "non_cut_changes": [
                {k: e[k] for k in ("id", "t", "kind", "box")} for e in idx["events"] if e["kind"] != "cut"
            ],
            "camera_still_share": {sh["id"]: sh.get("still_share") for sh in idx["shots"]},
            "sound_at_picture": sound_at_picture_doc(s),
            "dropped_as_music": music_words(s),
            "cannot_judge_locally": J.get("cannot_judge", []),
            "tool_gaps": s.tool_gaps,
            "own_means": s.own_means,
            **({"motion": s.motion} if s.motion else {}),
            "followups": [
                {k: f.get(k) for k in ("cmd", "json", "window", "box", "frames")} for f in idx.get("followups", [])
            ],
            "images_viewed": J.get("images_viewed"),
            "checks": open_checks(s) or "all passed",
            "check_counts": check_counts(s),
            "confirmations": s.confirmed,
            "ledger": dict(
                ledger_state(s),
                items=[dict(it, accounted_by=s.accounted.get(it["id"], [])) for it in s.ledger],
            ),
            "sources": s.src.marks,
            "skips": s.skips,
            "report_uncertain": s.report_notes,
            "verification": verification_record(s.src.claims, False),
        },
    }


def apply_verification(s, analysis, verified_dir):
    """Merge an independent verifier's answers (`build --verified V`) into the analysis: `_local.verification`
    holds the counts (confirmed, uncertain, refuted, unchecked) and each statement's verdict, and riffsheet.md's
    first line under the title says them; each refuted statement, with what the verifier saw, is an open check
    (`_local.checks`). The statements it could not tell went out uncertain, and the {words|?} ones it confirmed
    went out without that note, where build took them out of the judgment (sources.Sources.take). Without V,
    `_local.verification` says verification did not run."""
    if not verified_dir:
        return analysis
    analysis["_local"]["verification"] = verification_record(s.src.claims, True)
    return analysis


def write_outputs(s, analysis, out_dir):
    """Write riffsheet.json and riffsheet.md, or, when the build is refused or the document does not fit
    the format, remove any earlier ones (never leave an earlier, unchecked analysis behind). The build is
    refused for a statement under NOT HEARD only; every other problem the checks found is written out with
    the analysis, under `_local.checks` and Open checks in riffsheet.md, as SKILL.md (step 4) and METHOD.md
    tell the agent."""
    outs = [os.path.join(out_dir, f) for f in ("riffsheet.json", "riffsheet.md")]

    def remove_earlier():
        for f in outs:
            if os.path.exists(f):
                os.remove(f)

    unheard = s.unheard + s.src.unheard
    if unheard:
        remove_earlier()
        print(
            f"build: REFUSED, nothing written to {out_dir}: {len(unheard)} statement(s) given as heard, and this "
            f"agent has not passed the hearing check for this analysis. Take it ({util.CMD} hear-check DIR), or "
            f"give what they rest on instead (a sound measurement, as inferred:ID): without a passed check, nothing "
            f"is heard."
        )
        return
    # files meant to be shared: no home folder in them (it names the person)
    analysis = private_doc(analysis)
    # the file goes out only in the documented format: check it as it will be read back
    bad = validate(json.loads(json.dumps(analysis)), ANALYSIS_SCHEMA)
    if bad:
        remove_earlier()
        die(
            f"build: nothing written: the analysis does not fit the format (schema/riffsheet.schema.json), "
            f"{len(bad)} problem(s): " + "; ".join(bad[:8]) + (" ..." if len(bad) > 8 else "")
        )
    write_json(outs[0], analysis, indent=1, ensure_ascii=False)
    write_text(outs[1], private(report_md(s.idx, analysis, dict(s.J, report=s.report))))
    print(f"build: {out_dir}/riffsheet.json and riffsheet.md ({len(s.src.marks)} source mark(s))")


def checks_line(counts, n_problems=0, n_sources=0, n_ledger=0):
    """The CHECKS line: how many checks ran and passed, failed (and under which heading each failed one is listed:
    `n_problems` here, `n_sources` under SOURCES, `n_ledger` under LEDGER) and did not run, with why. All passed
    only when every check ran and none failed."""
    ran = counts["passed"] + counts["failed"]
    if not counts["failed"] and not counts["not_run"]:
        return f"CHECKS: all passed: {ran} check(s) ran, none failed"
    out = f"CHECKS: {ran} ran: {counts['passed']} passed, {counts['failed']} failed"
    heads = [
        (n, where)
        for n, where in ((n_problems, "listed here"), (n_sources, "under SOURCES"), (n_ledger, "under LEDGER"))
        if n
    ]
    if len(heads) == 1:
        out += f" ({'' if heads[0][1] == 'listed here' else 'all '}{heads[0][1]}{'' if n_problems else ' below'})"
    elif heads:
        parts = [f"{n} {where}" for n, where in heads]
        out += " (" + ", ".join(parts[:-1]) + " and " + parts[-1] + " below)"
    if counts["not_run"]:
        why = counts.get("not_run_why") or {}
        out += f"; {counts['not_run']} did not run (" + "; ".join(f"{n}: {w}" for w, n in sorted(why.items())) + ")"
    return out


def sources_lines(s):
    """The SOURCES block: the marks by source, each check's three states counted, and every failed check."""
    marks = s.src.marks
    if not marks:
        return [
            "SOURCES: no source marks in the judgment (each checkable statement carries one: {words|seen:VIEW}, "
            "measured:ID, inferred:ID,..., heard:CLIP, own:WHAT or ?)"
        ]
    by = {}
    for m in marks:
        by[m["source"]] = by.get(m["source"], 0) + 1
    states = {"passed": 0, "failed": 0, "not_run": 0}
    why_not = {}
    for m in marks:
        for c in m["checks"].values():
            states[c["state"]] += 1
            if c["state"] == "not_run":
                why_not[c["why"]] = why_not.get(c["why"], 0) + 1
    out = [
        f"SOURCES: {len(marks)} mark(s): "
        + ", ".join(f"{n} {k}" for k, n in sorted(by.items()))
        + f"; checks: {states['passed']} passed, {states['failed']} failed, {states['not_run']} not run"
        + ("" if not why_not else " (" + "; ".join(f"{n}: {w}" for w, n in sorted(why_not.items())) + ")")
    ]
    out += ["  - " + x for x in s.src.failures()]
    return out


def ledger_lines(s):
    """The LEDGER block: how many items there are and how many are accounted for, then each one that is not."""
    led = ledger_state(s)
    if led["state"] != "ran":
        return ["LEDGER: did not run: " + led["why"]]
    n = len(s.ledger)
    out = [f"LEDGER: {n} item(s), {n - len(s.unaccounted)} accounted for, {len(s.unaccounted)} not"]
    out += ["  - " + unaccounted_line(it) for it in s.unaccounted]
    return out


def print_report(s):
    unknown = speech_unknown(s)
    print(
        f"  {s.dur} s, {len(s.idx['shots'])} shot(s), speaking {s.speaking}"
        + (" (speech not transcribed)" if unknown else "")
        + f", {len(s.vsegs)} line(s), "
        f"{len(s.ents)} entit(ies), {len(s.psegs)} prose segment(s), {len(s.slots)} slot(s)"
    )
    for line in stage_lines(stages_of(s.idx), s.idx["facts"]):
        print("NOT IN THIS ANALYSIS: " + line + " riffsheet.md says so under its headline.")
    for line in untested_lines(stages_of(s.idx)):
        print("OUTSIDE THE TESTED PATH: " + line + " riffsheet.md says so under its headline.")
    if s.hearing and s.hearing["state"] != "no_audio_track":
        print(f"SOUND: {sound_line(s.hearing)} riffsheet.md says so near the top.")
    if s.line_facts:
        print("LINES (measured: pace, shot changes the line crosses, low-probability words)")
        print("\n".join(s.line_facts))
    if s.cap_report:
        print("CAPTIONS (measured from pixels; override a value in the judgment file only after looking)")
        print("\n".join(s.cap_report))
    sp = sound_at_picture_doc(s)
    if sp and sp["captions"]["changes"]:
        print("SOUND AT CAPTION APPEARANCES (measured times, not what the sound is): " + sp["captions"]["summary"])
    for line in verification_lines(verification_record(s.src.claims, bool(s.verified)), s.verified, s.answers):
        print(line)
    print(checks_line(check_counts(s), len(s.problems) + len(s.src.refuted), len(s.src.failures()), len(s.unaccounted)))
    for p in s.problems + s.src.refuted:
        print("  - " + p)
    print("\n".join(sources_lines(s)))
    print("\n".join(ledger_lines(s)))
    named = sorted({c["view"] for c in s.confirmed})
    if named:
        print(
            f"VIEWS NAMED in seen marks ({len(named)}): " + ", ".join(named) + ". A mark says what you looked at "
            "only if you compared its words with that image: open any of these you have not opened, in one step"
        )
    if s.warnings:
        print(f"WARNINGS ({len(s.warnings)}): look at each; they do not stop the build")
        for w in s.warnings:
            print("  - " + w)
    unheard = s.unheard + s.src.unheard
    if unheard:
        print(f"NOT HEARD ({len(unheard)}): statements given as heard need a passed hearing check")
        for p in unheard:
            print("  - " + p)


def judged(d, idx, pts, words, J, verified=None):
    """The build state after every stage has run on judgment J (`verify` takes its statements from here, so a
    verifier is given exactly the statements build records)."""
    jj, views = Judgment(d, idx, pts, words), confirm_views(idx, pts, d)
    s = BuildState(idx, pts, words, J, jj=jj, views=views, d=d, verified=verified)
    for stage in STAGES:
        stage(s)
    return s


def cmd_build(a):
    d = os.path.abspath(a.dir)
    idx, pts, words = load_dir(d)
    if not a.judgment:
        return build_sheet(d, idx, words, [sh["start"] for sh in idx["shots"][1:]])
    J = read_json(a.judgment, "judgment file")
    if not isinstance(J, dict):
        die(f"judgment file {a.judgment}: expected a JSON object (format in references/METHOD.md, section 9)")
    out_dir = os.path.abspath(a.out or os.path.join(d, "out"))
    os.makedirs(out_dir, exist_ok=True)
    s = judged(d, idx, pts, words, J, getattr(a, "verified", None))
    analysis = apply_verification(s, analysis_of(s, d, out_dir), getattr(a, "verified", None))
    write_outputs(s, analysis, out_dir)
    print_report(s)
    if s.unheard or s.src.unheard:
        sys.exit(EXIT_REFUSED)


def changes_line(idx):
    """The build sheet's picture changes: the shot changes by kind (cuts, fades, dissolves), then the
    flashes and dips, which start no shot."""
    at = {}
    for sh in idx["shots"][1:]:
        at.setdefault(sh.get("in_by", "cut"), []).append(sh["start"])
    for e in idx["events"]:
        if e["kind"] in FLASHES:
            at.setdefault(e["kind"], []).append(e["t"])
    out = "cuts at " + (", ".join(f"{fmt_t(c)} s" for c in at.get("cut", [])) or "none")
    for k in ("fade", "dissolve") + FLASHES:
        if at.get(k):
            out += f"; {PLURALS[k]} at " + ", ".join(f"{fmt_t(c)} s" for c in at[k])
    return out + (" (a flash or dip starts no shot)" if any(at.get(k) for k in FLASHES) else "")


def tracked(d, f):
    """Whether look/f is a `track` or `camera` record: the measure of a movement, not a region a caption or graphic
    reads (a file that holds no JSON is someone else's, and is listed as before)."""
    try:
        with open(os.path.join(d, "look", f), encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return False
    return isinstance(rec, dict) and rec.get("kind") in ("track", "camera")


def build_sheet(d, idx, words, cuts):
    """Without a judgment file: the measured facts the judgment is written against."""
    tm = idx.get("transcript_meta") or {}
    print(f"build sheet for {d} (no judgment file given: nothing written)")
    print(f"duration {idx['facts']['duration_video_s']} s; " + changes_line(idx))
    if not words:
        st = stages_of(idx)["speech_recognition"]
        if st["state"] == "ran":
            print(f"no transcript words: speech recognition ({st['by']}) heard none")
        else:
            verb = "failed" if st["state"] == "failed" else "did not run"
            print(
                f"no transcript words: speech recognition {verb}: {st['why']}. The judgment has no lines; "
                f"never write that nobody speaks: whether anyone does is not known"
            )
    else:
        for line in untested_lines(stages_of(idx)):
            print("TRANSCRIPT: " + line)
        measured = (idx.get("voice") or {}).get("state") == "measured"
        print(
            f"WORDS language {tm.get('language')}: index:word@start (seconds), '?' = probability < 0.5, "
            f"'|gap|' = pause of {LINE_PAUSE_S} s or more, '✂' = a new shot (a line of yours that crosses one: its "
            f"[voice:X] goes in the segment where its first word starts). Lines L0, L1 ... are the transcriber's, "
            f"not yours (`mouth --line N` takes N; `mouth --words A-B` takes one of your own lines). PACE "
            f"below gives the measured band for each sentence as the transcript punctuates it"
        )
        if measured:
            print(
                "  Times and pauses are measured on the sound where the voice rises out of a quiet stretch or falls "
                "back into one; between two words with no quiet between them they are the recognizer's. '~' = the "
                "recognizer's where the sound could not settle the edge (a sound stays up under the voice there, the "
                "sound runs on past the edge further than a recognizer errs, or no stretch of the voice holds the "
                "word): measure it yourself. '[no word A–B]' = sound the measure gives no word to (a breath, a hum, a "
                "click, an effect, or words the transcript lacks: look and listen). A breath just before a word, "
                "inside the span the recognizer gives the word, reads as the word's start"
            )
        loose = [x for x in (idx.get("voice") or {}).get("no_word", [])]
        for ln in tm.get("lines", []):
            idxs = [i for i, w in enumerate(words) if w["seg"] == ln["i"]]
            if not idxs:
                continue
            parts = []
            for j, i in enumerate(idxs):
                w = words[i]
                while loose and loose[0][1] <= w["start"] + 1e-9:
                    parts.append(f"[no word {loose[0][0]:.2f}–{loose[0][1]:.2f}]")
                    loose.pop(0)
                if j:
                    g = w["start"] - words[idxs[j - 1]]["end"]
                    if g >= LINE_PAUSE_S:
                        parts.append(f"|{g:.2f}|")
                for c in cuts:
                    if (words[idxs[j - 1]]["end"] if j else w["start"]) <= c < w["end"] and (j or c > w["start"]):
                        parts.append(f"✂{fmt_t(c)}")
                q = "?" if w.get("prob") is not None and w["prob"] < LOW_PROB else ""
                parts.append(f"{i}:{w['word']}{q}@{word_mark(w, 'start')}{w['start']:.2f}")
            if ln is tm["lines"][-1]:
                parts += [f"[no word {a:.2f}–{b:.2f}]" for a, b, _ in loose]
            a, b = words[idxs[0]], words[idxs[-1]]
            print(
                f" L{ln['i']} {word_mark(a, 'start')}{fmt_t(a['start'])}–{word_mark(b, 'end')}{fmt_t(b['end'])} s  "
                + " ".join(parts)
            )
            doubt = speech_doubt(ln, tm)
            if doubt:
                print(
                    f"    POSSIBLY NOT SPEECH, by the recognizer's own estimates (not measurements of the sound): "
                    f"{doubt}. Check the mouth (`mouth --words {idxs[0]}-{idxs[-1]}`) before taking these words "
                    f"as speech"
                )
    if words:
        # pace per sentence as the transcript punctuates it: a line is one sentence, so these are usually
        # the lines the judgment gives, and the first judgment can use the measured band word
        sents, start = [], 0
        for i, w in enumerate(words):
            end = w["word"].strip().rstrip(CLOSING_QUOTES)
            if end.endswith(SENTENCE_ENDS) or i == len(words) - 1:
                sents.append((start, i))
                start = i + 1
        print(
            "PACE (measured, per sentence as the transcript punctuates it; words A-B: band, rate). A line split "
            "differently gets its own, printed under LINES by build with the judgment file (counted on the line "
            "as corrected: a spelling fix that joins two misheard words into one changes it)"
        )
        for a_, b_ in sents:
            pc = pace_of(words[a_ : b_ + 1])
            txt = join_words([w["word"].strip() for w in words[a_ : b_ + 1]])
            print(
                f"  {a_}-{b_}: {pc['band']}, {pc['per_s']} {pc['unit']}/s  | {txt[:70]}{'…' if len(txt) > 70 else ''}"
            )
    regs = sorted(f[:-5] for f in os.listdir(os.path.join(d, "look")) if f.endswith(".json") and not tracked(d, f))
    print("TEXT REGIONS read so far (use the name in the judgment file): " + (", ".join(regs) or "none"))
    for sh in idx["shots"]:
        if sh.get("still_share") is not None:
            print(f"  {sh['id']} {fmt_t(sh['start'])}–{fmt_t(sh['end'])} s still {sh['still_share']}")
    for line in sheet_ledger_lines(d):
        print(line)


SOURCE_MARKS_NOTE = (
    "SOURCE MARKS: wrap each checkable statement where it is written, {words|SOURCE}: seen:VIEW (a view you "
    "looked at, named as the tool printed it under `in a mark:`, @T for one moment of a page of several; or the "
    "path of an image you made; {words|VIEW} means the same), measured:ID (ledger ids or a `color` "
    "measurement: each number in the words, written with its unit as the tool printed it, is checked against what "
    "they measured, a time to within a frame, so the mark holds only the words that state the measurement), "
    "inferred:A,B (the ids or views it is inferred from), heard:CLIP (after a passed hearing check), own:WHAT "
    "(what you used, outside the tool), ? (uncertain). Marks go in segment text, people's and objects' text, "
    "captions' and graphics' semantic and description, and the report"
)


def sheet_ledger_lines(d):
    """The build sheet's ledger: every item the analysis has to account for, and how marks cite them."""
    if not os.path.exists(ledger.ledger_path(d)):
        return [
            "LEDGER: none in this scan folder (scanned by an earlier riffsheet): scan the video again to have one",
            SOURCE_MARKS_NOTE,
        ]
    items = ledger.load(d)
    out = [
        f"LEDGER ({len(items)} item(s) to account for: cite each in a source mark, use it in the judgment (a caption "
        f"reading a state, a line holding a transcriber's line's words, a segment boundary on a cut or its time "
        f"written mm:ss.s in its segment), or list it under skip with why; a range such as loud:3-9 or "
        f"state:cap:T2-T5 stands for each item in it, in a mark or under skip)"
    ]
    for it in items:
        a, b = it["time"]
        when = f"{fmt_t(a)} s" if a == b else f"{fmt_t(a)}–{fmt_t(b)} s"
        out.append(f"  {it['id']:<14} {when:<15} {it['summary']}")
    return out + [SOURCE_MARKS_NOTE]
