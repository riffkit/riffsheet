"""Source marks: where each checkable statement of a judgment comes from, and what `build` checks of it.

A statement is wrapped where it is written, `{words|SOURCE}`, SOURCE being one of
  seen:VIEW        a view the agent looked at: a tool view's name as the tool printed it (a `zoom` page, a shot
                   frame, a `frames`, `mouth` or `text` sheet), with @T for one moment of a page of several; or
                   the path of an image the agent made itself, which must exist (@T may say which moment it
                   shows). VIEW alone, without `seen:`, means the same.
  measured:ID,...  ledger ids (or a `color` measurement's name) whose measurement the statement reports
  inferred:A,...   ledger ids, `color` measurements or views the statement is inferred from
  heard:CLIP       a sound file `listen` cut, after a passed hearing check
  own:WHAT         what the agent used, outside the tool
  ?                uncertain
`build` checks only what can be measured: that each id, view or clip a mark cites exists; that a view's moment,
an item's time or a clip's span lies inside the statement's stretch; and that each number in a measured
statement agrees with a measured value of what it cites (a measured statement with no number has nothing to
compare, and gets no such check). It never reads what the words say. Each check is recorded as passed, failed or
not run (with why): a check that did not run is never counted as passed.

Taking the marks out also records the statements an independent verifier is given (`verify`): each marked statement
(a measured one too: whether its words say what the numbers say, the direction and the quantity, is the verifier's
to check), each sentence of prose with no mark (the prose split after `.`, `?` or `!` and white space), and each
sentence of prose with UNMARKED_WORDS words or more outside its marks, whole.
With a verifier's answers (`build --verified`), each statement's verdict decides how it goes out: a refuted one is
an open check, one it could not tell goes out uncertain, a {words|?} one it confirmed goes out without its note."""

import os
import re

from .coverage import expand
from .details import view_name
from .layers import _near
from .util import _rgb, fmt_t

MARK_RE = re.compile(r"\{([^{}|]+)\|([^{}]*)\}")
SOURCE_KINDS = ("seen", "measured", "inferred", "heard", "own")
SENTENCE_END_RE = re.compile(r"(?<=[.?!])\s+")  # prose is split into sentences here: the text is split, not read
MARKED_UNCERTAIN = "marked uncertain: "  # the one note a {words|?} statement goes out with
COULD_NOT_TELL = "the verifier could not tell: "  # the note a statement the verifier could not tell goes out with
STATEMENT_NOTES = (MARKED_UNCERTAIN, COULD_NOT_TELL)  # notes about one statement, not about a whole entity
NOT_GIVEN = "not given to a verifier"  # why a statement is unchecked when build has no verifier's answers
MAX_MARK_WORDS = 40  # a mark wraps one statement, not a paragraph
# a sentence of prose with this many words or more outside its marks states something of its own (more than the
# words that join its marked statements: "and", "while", "then, as"), which no mark covers: it is a claim, whole.
# Told by how many words there are, never by which words they are; a marker such as [image:P1] counts as one
UNMARKED_WORDS = 4
EDGE_TOL_S = 0.05  # a moment this close outside a statement's stretch still counts as inside it
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
COLOR_TOL = 40  # a written #RRGGBB agrees with a measured color within this many levels in each channel
# a number in a measured statement: a color, a time written mm:ss(.s), or a number with an optional unit. The unit
# says what kind of value it is (ledger.VALUE_KINDS): s or ms a time, dB a level, % or no unit with a decimal point
# a share, x a scale (times as large, as the scan prints a zoom: `pushed in 1.56x`), ° or degrees an angle (a turn,
# as `track` prints it), fr, frames or px or no unit and no decimal point a count, words/s or per second a rate; a
# range's unit is both its ends' (numbers()). A number that is part of a name (S2, vs1, L3, T4, 2nd, 4K, 4x4, 16:9,
# the box in a default name such as track_1.00_2.00_25-40-75-54, and a date such as 2026-11-30, numbers()) is no
# number of a measurement
NUMBER_RE = re.compile(
    r"(?P<hex>#[0-9A-Fa-f]{6})(?![0-9A-Za-z])"
    r"|(?<![\w.:#])(?P<mm>\d{1,2}):(?P<ss>\d{2}(?:\.\d+)?)(?![\w:])"
    r"|(?<![\w.:#])(?P<sign>(?<![\w.])[-−+])?(?P<num>\d+(?:\.\d+)?)"
    r"(?:\s?(?P<unit>ms|seconds?|secs?|s|dB|db|%|frames?|fr|px|fps|x|°|deg(?:rees?)?"
    r"|(?:(?:words?|characters?)\s?)?(?:/\s?s|per\s+second)))?(?![\w.:]?\w)"
)
DATE_RE = re.compile(r"(?<![\w.])\d{4}-\d{2}-\d{2}(?![\w.]?\d)")  # a date (2026-11-30): a name, read as no number
SIGNS = ("+", "-", "−")  # a number written with one of these is signed (comparable())
# what joins the two ends of a range: a dash (a hyphen, an en or em dash, or a minus sign), with or without white
# space either side, or `to`: 1.0–2.0 s, 1.0 - 2.0 s, 1.0−2.0 s, 1.0 to 2.0 s
RANGE_JOIN_RE = re.compile(r"\s*[-–—−]\s*|\s+to\s+")
# the kinds of value that are never below zero: a minus written on such a number straight after another number,
# with white space between and none after it (4.0 -4.4 s), is the dash of a range, not a sign
NEVER_NEGATIVE = ("time", "scale", "count", "rate")
UNIT_KIND = {
    "ms": "time",
    "s": "time",
    "sec": "time",
    "secs": "time",
    "second": "time",
    "seconds": "time",
    "db": "db",
    "%": "share",
    "x": "scale",
    "°": "angle",
    "deg": "angle",
    "degree": "angle",
    "degrees": "angle",
    "fr": "count",
    "frame": "count",
    "frames": "count",
    "px": "count",
}
# how far a written number may lie from a measured value of its kind: the measurement's own step (a frame for a
# time), or half a unit of the number's last digit when it is written coarser, but never coarser than COARSEST
# (a zoom written 2x is no reading of 1.56x; a share written 0.1 may stand for 0.13)
FLOOR = {"db": 0.05, "share": 0.005, "scale": 0.005, "angle": 0.05, "rate": 0.005}
COARSEST = {"time": 0.5, "db": 0.5, "share": 0.05, "scale": 0.05, "angle": 0.5, "rate": 0.05}


def parse_source(ref):
    """{"source": kind, "refs": [...], "at": T or None, "what": text or None} for the text after a mark's bar."""
    ref = ref.strip()
    if ref == "?":
        return {"source": "uncertain", "refs": [], "at": None, "what": None}
    head, sep, rest = ref.partition(":")
    kind = head.strip().lower() if sep else ""
    if kind == "own":
        return {"source": "own", "refs": [], "at": None, "what": rest.strip()}
    if kind not in SOURCE_KINDS:
        kind, rest = "seen", ref  # the earlier form, {words|VIEW}
    # one view (a path of the agent's own can hold a comma); a list of ids or views after the other kinds
    parts = [rest.strip()] if kind == "seen" else [x.strip() for x in rest.split(",") if x.strip()]
    return {"source": kind, "refs": parts, "at": None, "what": None}


def source_text(raw):
    """A mark's source as a claim names it: `kind:what`, `?` for uncertain. The earlier form {words|VIEW} is
    seen:VIEW, and a moment @T is written as a number (@10.50 is @10.5)."""
    src = parse_source(raw)
    kind = src["source"]
    if kind == "uncertain":
        return "?"
    if kind == "own":
        return "own:" + src["what"]
    if kind == "seen":
        name, at = split_at(src["refs"][0])
        return "seen:" + name.strip() + (f"@{at:g}" if at is not None else "")
    return f"{kind}:" + ",".join(src["refs"])


def squeeze(s):
    return " ".join(s.split())


def split_marks(text):
    """The text with each mark's words (white space squeezed) in place of the mark; each mark as (start, end,
    words, source) in that plain text; and each sentence's [start, end): the plain text split after `.`, `?` or
    `!` followed by white space."""
    out, marks, pos, n = [], [], 0, 0
    for m in MARK_RE.finditer(text):
        out.append(text[pos : m.start()])
        n += m.start() - pos
        words = squeeze(m.group(1))
        marks.append((n, n + len(words), words, m.group(2).strip()))
        out.append(words)
        n += len(words)
        pos = m.end()
    out.append(text[pos:])
    plain = "".join(out)
    sents, a = [], 0
    for m in SENTENCE_END_RE.finditer(plain):
        sents.append((a, m.start()))
        a = m.end()
    sents.append((a, len(plain)))
    return plain, marks, [(a, b) for a, b in sents if plain[a:b].strip()]


def statements(text, prose):
    """The statements of one piece of judgment text an independent verifier is given, in the order written: each
    marked statement, and, in prose, each sentence that holds no mark or that has UNMARKED_WORDS words or more
    outside its marks (it is given whole, with its marks listed under "marks"). Each is {"text", "source"
    (source_text; None for a sentence), "raw" (the text after the mark's bar), "sentence" (for a marked statement,
    the sentence it stands in, when that holds more)}. A measured statement is given too: build compares its
    numbers with the measurements, and the verifier its words with what was measured."""
    plain, marks, sents = split_marks(text)
    items = []
    for a, b, words, raw in marks:
        if not words:
            continue
        c = {"text": words, "source": source_text(raw), "raw": raw}
        around = squeeze(" ".join(plain[x:y] for x, y in sents if x < b and y > a))
        if around.rstrip(".?!") != words.rstrip(".?!"):
            c["sentence"] = around
        items.append((a, c))
    if prose:
        for a, b in sents:
            inside = [(x, y, words, raw) for x, y, words, raw in marks if x < b and y > a]
            if not re.search(r"\w", plain[a:b]):
                continue
            if not inside:
                items.append((a, {"text": squeeze(plain[a:b]), "source": None, "raw": None}))
                continue
            rest, pos = [], a
            for x, y, _, _ in inside:
                rest.append(plain[pos:x])
                pos = max(pos, y)
            rest.append(plain[pos:b])
            if len([w for w in " ".join(rest).split() if re.search(r"[^\W_]", w)]) >= UNMARKED_WORDS:
                marks_in = [{"text": words, "source": source_text(raw), "raw": raw} for _, _, words, raw in inside]
                items.append((a - 0.5, {"text": squeeze(plain[a:b]), "source": None, "raw": None, "marks": marks_in}))
    return [c for _, c in sorted(items, key=lambda x: x[0])]


def split_at(ref):
    """A view name and its @T moment, or None."""
    name, sep, at = ref.rpartition("@")
    if not sep:
        return ref, None
    try:
        return name, float(at)
    except ValueError:
        return ref, None


def numbers(words):
    """The numbers in a statement: (text, kind, value, precision, unit), kind the kind of value it is compared with
    (one of ledger.VALUE_KINDS, by its unit, NUMBER_RE); precision is half a unit of the last digit written; unit
    what its kind was read from: its unit or its range's, `#` for a color, `mm:ss` for such a time, or "" for none
    (a share by its decimal point, else a count). A range's
    unit is both its ends': a number with no unit written straight before a dash (RANGE_JOIN_RE) or `to` and a
    number with a unit takes that unit (`1.0–2.0 s`, `1.0−2.0 s`, `1.0 to 2.0 s`: both times). A minus written on a
    number of a kind that is never below zero (NEVER_NEGATIVE), straight after another number with only white space
    between, is that dash, not a sign (`4.0 -4.4 s`: 4.0 s to 4.4 s); on a level, a share or an angle it is a sign
    (`-12 -6 dB`, `dx +0.12 -0.05`). A date (2026-11-30) is a name: none of its numbers is read."""
    found = []
    dates = [d.span() for d in DATE_RE.finditer(words)]
    for m in NUMBER_RE.finditer(words):
        a = m.start()
        if any(x <= a < y for x, y in dates):
            continue  # a date is a name
        if a >= 2 and words[a - 1] in "-–—−" and words[a - 2].isdigit() and not (found and found[-1].end() == a - 1):
            continue  # joined by a dash to digits that are no number: part of the same name (loud:3-9, 25-40-75-54)
        found.append(m)
    units = [(m.group("unit") or "").lower() if m.group("num") else None for m in found]
    dash = [False] * len(found)  # the minus written on this number is the dash of a range
    for i in range(len(found) - 1, 0, -1):  # from the last, so each end of a longer range takes the unit
        m, before = found[i], found[i - 1]
        gap = words[before.end() : m.start()]
        dash[i] = (
            bool(units[i])
            and UNIT_KIND.get(units[i], "rate") in NEVER_NEGATIVE
            and m.group("sign") in ("-", "−")
            and not before.group("hex")
            and gap.isspace()
        )
        if units[i - 1] == "" and units[i] and (dash[i] or RANGE_JOIN_RE.fullmatch(gap)):
            units[i - 1] = units[i]
    out = []
    for i, (m, unit) in enumerate(zip(found, units)):
        if m.group("hex"):
            out.append((m.group("hex"), "color", m.group("hex").upper(), 0, "#"))
            continue
        if m.group("mm"):
            ss = m.group("ss")
            dec = len(ss.partition(".")[2])
            out.append((m.group(0), "time", int(m.group("mm")) * 60 + float(ss), 0.5 * 10**-dec, "mm:ss"))
            continue
        num = m.group("num")
        dec = len(num.partition(".")[2])
        val, prec = float(num), 0.5 * 10**-dec
        text = m.group(0).strip()
        if dash[i]:
            text = text[1:]  # the dash before it, not its sign
        elif m.group("sign") in ("-", "−"):
            val = -val
        if unit == "fps":
            continue  # no item measures a frame rate
        # a unit not in UNIT_KIND is a rate's (words/s, per second)
        kind = UNIT_KIND.get(unit, "rate") if unit else "share" if "." in num else "count"
        if unit == "ms":
            val, prec = val / 1000, prec / 1000
        elif unit == "%":
            val, prec = val / 100, prec / 100
        out.append((text, kind, val, prec, unit))
    return out


def signed(number):
    """Whether a number was written with a sign (+0.12, -0.05, −0.05)."""
    return number[0][:1] in SIGNS


def comparable(number, value):
    """Whether a number is compared with a value: of its own kind, and, for an amount with a direction
    (ledger.WAYS), a number written with a sign only with a signed amount and one without only with an amount
    named by its direction, so the value it agrees with names the way that was measured (`pans right 0.13` where
    the picture moved right 0.13 agrees with `pan left`, never with `picture shift x (right +)`)."""
    way = value[3] if len(value) > 3 else None
    return value[0] == number[1] and (way is None or (way == "signed") == signed(number))


def agrees(number, values, frame):
    """The measured value a written number agrees with, as its label, or None: of the values it agrees with, the
    nearest (the first of those as near), so the label names what the number reads, not another value that happens
    to lie within its tolerance (0.0002 written where the shake is 0.00017 and a pan 0.004 is the shake). A number is
    compared only with the values of its own kind (a time with times, a scale with scales, a level with levels, a
    share with shares, a count with counts, a rate with rates, a color with colors), and with an amount with a
    direction only as comparable() says. A time agrees within one frame interval, or within half a unit of its last
    digit when it is written coarser than that (2.3 agrees with 2.333 at 30 fps, 2.4 does not); a level, a share, a
    scale or a rate within half a unit of its last digit, but at least FLOOR and at most COARSEST; a count exactly; a
    color within COLOR_TOL levels in each channel."""
    _, kind, val, prec = number[:4]
    best = None  # (how far, label)
    for value in values:
        if not comparable(number, value):
            continue
        _, label, x = value[:3]
        if kind == "color":
            if not _near(val, x, COLOR_TOL):
                continue
            off = max(abs(a - b) for a, b in zip(_rgb(val), _rgb(x)))
        elif kind == "count":
            if abs(val - round(val)) > 1e-9 or abs(val - x) > 1e-9:
                continue
            off = 0.0
        else:
            off = abs(val - x)
            if off > max(frame if kind == "time" else FLOOR[kind], min(prec, COARSEST[kind])) + 1e-9:
                continue
        if best is None or off < best[0]:
            best = (off, label)
    return best[1] if best else None


def check(state, why=""):
    return {"state": state, "why": why} if why else {"state": state}


class Sources:
    """The source marks of one judgment, taken out of its texts and checked, and the statements an independent
    verifier is given (the claims). `views` are the tool's views (details.confirm_views); `items` the ledger by
    id; `values` gives an item's measured values (coverage.item_values); `colors` the `color` measurements by
    name; `clips` the `listen` clips by name; `heard_ok` whether this agent passed the hearing check;
    `tool_images` the scan's own sheets (not views); `answers` a verifier's answers (verify.Answers), or None
    when build was given none."""

    def __init__(self, d, views, items, values, colors, clips, heard_ok, frame, tool_images=(), answers=None):
        self.d, self.views, self.items, self.values = d, views, items, values
        self.colors, self.clips, self.heard_ok, self.frame = colors, clips, heard_ok, frame
        self.tool_images = {os.path.normpath(os.path.join(d, p)) for p in tool_images}
        self.answers = answers
        self.marks = []  # every mark, with its checks
        self.confirmed = []  # seen marks whose view exists and shows a moment inside the stretch
        self.unheard = []  # heard marks without a passed hearing check: they refuse the build
        self.claims = []  # the statements a verifier is given, with its verdict on each
        self.refuted = []  # each statement the verifier refuted, with what it saw: an open check

    def cited(self):
        """{ledger id: [where each mark citing it stands]}"""
        out = {}
        for m in self.marks:
            if m["source"] in ("measured", "inferred"):
                for r in m["refs"]:
                    for iid in expand(r, self.items):
                        out.setdefault(iid, []).append(m["where"])
        return out

    def failures(self):
        """Each failed check of a mark, as one sentence for Open checks."""
        out = []
        for m in self.marks:
            for c in m["checks"].values():
                if c["state"] == "failed":
                    out.append(f"{m['where']}: {{{m['words']}|{m['mark']}}}: {c['why']}")
        return out

    def not_run(self):
        """Each check of a mark that did not run, with its name and why, as one sentence for Open checks."""
        out = []
        for m in self.marks:
            for name, c in m["checks"].items():
                if c["state"] == "not_run":
                    out.append(f"{m['where']}: {{{m['words']}|{m['mark']}}}: {name}: {c['why']}")
        return out

    # ------------------------------------------------------------------ taking marks out of a text
    def take(self, text, window, where, uncertain, prose=False):
        """The text with its marks taken out (their words kept); each mark recorded and checked; each statement
        a verifier is given recorded as a claim (`prose`: the text is prose, so its sentences without a mark are
        claims too). The notes of statements that go out uncertain are added to `uncertain`."""
        if not isinstance(text, str):
            return text
        plain, marks, _ = split_marks(text)
        span = [round(window[0], 3), round(window[1], 3)]
        for _, _, words, raw in marks:
            src = parse_source(raw)
            rec = {
                "where": where,
                "words": words,
                "mark": raw,
                "source": src["source"],
                "refs": src["refs"],
                "time": span,
                "checks": {},
            }
            if src["what"] is not None:
                rec["used"] = src["what"]
            self.marks.append(rec)
            if src["source"] == "uncertain":
                continue
            if len(words.split()) > MAX_MARK_WORDS:
                rec["checks"]["one statement"] = check(
                    "failed",
                    f"a mark of {len(words.split())} words: wrap each statement on its own, with what it rests on",
                )
            getattr(self, "_" + src["source"])(rec, window)
        for c in statements(text, prose):
            self._claim(c, where, span, uncertain)
        return plain

    def _claim(self, c, where, span, uncertain):
        """One statement for the verifier, with the verifier's verdict when build has its answers: refuted is
        an open check; could not tell sends it out uncertain; a {words|?} statement goes out uncertain (one note)
        unless the verifier confirmed it."""
        raw = c.pop("raw")
        marks = c.pop("marks", None)
        src = parse_source(raw) if raw is not None else None
        claim = {"claim": f"c{len(self.claims) + 1}", **c, "where": where, "time": span}
        if src and src["source"] == "seen":
            _, at = split_at(src["refs"][0])
            if at is not None:
                claim["at"] = at
        claim["_kind"] = src["source"] if src else None
        claim["_refs"] = src["refs"] if src else []
        if marks:  # a sentence that states something beside its marks: given whole, with what each mark rests on
            claim["marked"] = [{"text": m["text"], "source": m["source"]} for m in marks]
            claim["_marks"] = [(parse_source(m["raw"])["source"], parse_source(m["raw"])["refs"]) for m in marks]
        verdict, saw, why = self.answers.verdict(claim) if self.answers else ("unchecked", "", NOT_GIVEN)
        claim["_verdict"], claim["_saw"], claim["_why"] = verdict, saw, why
        self.claims.append(claim)
        if verdict == "refuted":
            self.refuted.append(
                f"REFUTED by the verifier, {where}: '{c['text']}': it saw instead: {saw or '(it did not say)'}"
            )
        if claim["_kind"] == "uncertain":
            if verdict != "confirmed":
                uncertain.append(MARKED_UNCERTAIN + c["text"])
        elif verdict == "cannot_tell":
            uncertain.append(COULD_NOT_TELL + c["text"])

    def _inside(self, a, b, window):
        return b >= window[0] - EDGE_TOL_S and a <= window[1] + EDGE_TOL_S

    def _stretch(self, window):
        return f"{fmt_t(window[0])}–{fmt_t(window[1])} s"

    # ------------------------------------------------------------------ views
    def _own_image(self, ref):
        """The path of an image of the agent's own (absolute, or from the scan folder or the current folder),
        or None."""
        for p in (ref, os.path.join(self.d, ref), os.path.abspath(ref)):
            if p.lower().endswith(IMAGE_TYPES) and os.path.isfile(p):
                return os.path.normpath(os.path.abspath(p))
        return None

    def view(self, ref):
        """(what the view is, how to check its moment), or (None, why it is no view)."""
        name, at = split_at(ref)
        v = self.views.get(view_name(name))
        if v:
            return v, at
        own = self._own_image(name)
        if own and own in self.tool_images:
            return None, (
                f"{os.path.basename(own)} is one of the scan's sheets for finding things (overview, events, "
                f"jumps), not a view: open a `zoom`, `frames` or `mouth` view of the moment"
            )
        if own:
            return {"image": own, "own": True}, at
        return None, (
            f"no view '{name}' in this scan folder and no image at that path (a `zoom`, `frames`, `mouth` or "
            f"`text` image or shots/shot_NN, named as the tool printed it, or the path of an image you made)"
        )

    def view_moment(self, v, at, window):
        """The check of a view's moment against the statement's stretch, and the moment it confirms."""
        if v.get("own"):
            if at is None:
                return check(
                    "not_run", "an image of the agent's own: the tool does not know which moment it shows"
                ), None
            if self._inside(at, at, window):
                return check("passed"), at
            return check("failed", f"the moment given, {fmt_t(at)} s, lies outside {self._stretch(window)}"), None
        if "span" in v:  # every frame of a window: frames, mouth, text
            a, b = v["span"]
            if at is not None and not a - EDGE_TOL_S <= at <= b + EDGE_TOL_S:
                return check("failed", f"{v['image']} shows {fmt_t(a)}–{fmt_t(b)} s, not {fmt_t(at)}"), None
            if at is not None:
                a = b = at
            if self._inside(a, b, window):
                return check("passed"), round(max(a, window[0]), 3)
            return check("failed", f"{v['image']} shows {fmt_t(a)}–{fmt_t(b)} s, outside {self._stretch(window)}"), None
        ts = [t for t in v["times"] if at is None or abs(t - at) <= EDGE_TOL_S]
        if not ts:
            return check(
                "failed",
                f"@{at:g} is no moment {v['image']} shows ({', '.join(f'{t:.2f}' for t in v['times'])} s)",
            ), None
        inside = [t for t in ts if self._inside(t, t, window)]
        if inside:
            return check("passed"), inside[0]
        return check(
            "failed", f"{v['image']} shows {', '.join(f'{t:.2f}' for t in ts)} s, outside {self._stretch(window)}"
        ), None

    def _seen(self, rec, window):
        for ref in rec["refs"] or [""]:
            v, at = self.view(ref)
            if not v:
                rec["checks"]["view exists"] = check("failed", at)
                return
            rec["checks"]["view exists"] = check("passed")
            rec["view"] = v["image"]
            mc, t = self.view_moment(v, at, window)
            rec["checks"]["moment inside the statement"] = mc
            if mc["state"] == "passed" and not v.get("own"):
                self.confirmed.append(
                    {
                        "where": rec["where"],
                        "words": rec["words"],
                        "view": v["image"],
                        "t": round(t, 3),
                        "box": v.get("box"),
                    }
                )

    # ------------------------------------------------------------------ measurements
    def _resolve(self, ref):
        """(kind, record) of a cited id: ledger items (a range of text states is several), a `color` measurement,
        or a view; or (None, None)."""
        ids = expand(ref, self.items)
        if ids:
            return "item", [self.items[i] for i in ids]
        if ref in self.colors:
            return "color", self.colors[ref]
        v, at = self.view(ref)
        if v:
            return "view", (v, at)
        return None, None

    def _cited(self, rec, window, views_too):
        """Check that every cited id exists and lies inside the stretch; return the measured values of the cited
        items and color measurements. A cited view whose moment cannot be checked (an image of the agent's own
        without @T) leaves that check not run, with why, as for a seen mark: never passed."""
        missing, outside, unknown, values = [], [], [], []
        for ref in rec["refs"]:
            kind, x = self._resolve(ref)
            if kind == "view" and views_too:
                mc, _ = self.view_moment(x[0], x[1], window)
                if mc["state"] == "failed":
                    outside.append(mc["why"])
                elif mc["state"] == "not_run":
                    unknown.append(mc["why"])
                continue
            if kind == "item":
                a, b = min(it["time"][0] for it in x), max(it["time"][1] for it in x)
                if not self._inside(a, b, window):
                    outside.append(f"{ref} is at {fmt_t(a)}–{fmt_t(b)} s, outside {self._stretch(window)}")
                for it in x:
                    values += self.values(it)
            elif kind == "color":
                t = x["t"]
                if not self._inside(t, t, window):
                    outside.append(f"{ref} was measured at {fmt_t(t)} s, outside {self._stretch(window)}")
                values += x["values"]
            else:
                missing.append(ref)
        if not rec["refs"]:
            rec["checks"]["cited ids exist"] = check("failed", "the mark names nothing after the colon")
        elif missing:
            what = "ids, `color` measurements or views" if views_too else "ledger ids or `color` measurements"
            rec["checks"]["cited ids exist"] = check(
                "failed", f"{', '.join(missing)}: not among this analysis's {what} (`build DIR` lists the ledger)"
            )
        else:
            rec["checks"]["cited ids exist"] = check("passed")
        if rec["refs"] and not missing:
            rec["checks"]["inside the statement"] = (
                check("failed", "; ".join(outside))
                if outside
                else check("not_run", "; ".join(dict.fromkeys(unknown)))
                if unknown
                else check("passed")
            )
        return values, not missing and bool(rec["refs"])

    def _measured(self, rec, window):
        values, found = self._cited(rec, window, views_too=False)
        if not found:
            return
        nums = numbers(rec["words"])
        if not nums:
            return  # nothing to compare, so no such check: the verifier checks the words against what was measured
        bad, told = [], []
        for n in nums:
            label = agrees(n, values, self.frame)
            if label:
                told.append(f"{n[0]} = {label}")
            else:
                bad.append(n)
        rec["agrees"] = told
        if bad:
            cited = ", ".join(rec["refs"])
            rec["checks"]["numbers agree"] = check(
                "failed",
                "; ".join(
                    f"{n[0]} agrees with no measured {KIND_NAME[n[1]]} of {cited}: {_nearest(n, values)}" for n in bad
                ),
            )
        else:
            rec["checks"]["numbers agree"] = check("passed")

    def _inferred(self, rec, window):
        self._cited(rec, window, views_too=True)

    def _heard(self, rec, window):
        clip = rec["refs"][0] if rec["refs"] else ""
        name = clip[:-4] if clip.lower().endswith(".wav") else clip
        if not self.heard_ok:
            self.unheard.append(f"{rec['where']}: {{{rec['words']}|{rec['mark']}}}")
            rec["checks"]["hearing check passed"] = check("failed", "this agent has not passed the hearing check")
            return
        rec["checks"]["hearing check passed"] = check("passed")
        span = self.clips.get(name)
        if not span:
            known = ", ".join(sorted(self.clips)) or "none"
            rec["checks"]["clip exists"] = check(
                "failed", f"'{clip}' is not a sound file `listen` cut in this scan folder ({known})"
            )
            return
        rec["checks"]["clip exists"] = check("passed")
        a, b = span
        rec["checks"]["inside the statement"] = (
            check("passed")
            if self._inside(a, b, window)
            else check("failed", f"{name} holds {fmt_t(a)}–{fmt_t(b)} s, outside {self._stretch(window)}")
        )

    def _own(self, rec, window):
        if not rec.get("used"):
            rec["checks"]["says what was used"] = check("failed", "own: names nothing after the colon")
        else:
            rec["checks"]["says what was used"] = check("passed")


KIND_WORDS = {  # each kind of value, and how a number of it is written
    "time": "time (s, ms or mm:ss.s)",
    "db": "level (dB)",
    "share": "share (a number with a decimal point, or %)",
    "scale": "scale (x)",
    "angle": "angle (° or degrees)",
    "count": "count (a whole number, fr or px)",
    "rate": "rate (per second)",
    "color": "color (#RRGGBB)",
}

KIND_NAME = {k: v.split(" (")[0] for k, v in KIND_WORDS.items()}


def _a(words):
    """The words with their article: `an angle`, `a time`."""
    return ("an " if words[:1] in "aeiou" else "a ") + words


def _nearest(n, values):
    """The measured values it is compared with nearest a number that agreed with none, for the message; when it is
    compared with none (its sign matches no amount of its kind, or none of its kind is measured), why: and, when it
    was written with no unit (so it was read as a share or a count), to write it with its unit."""
    _, kind, val, _, unit = n
    if kind == "color":
        cols = [f"{v[1]} {v[2]}" for v in values if v[0] == "color"]
        return f"{n[0]} vs " + (", ".join(cols[:3]) if cols else "no color measured")
    same = [(abs(v[2] - val), v[1], v[2]) for v in values if comparable(n, v)]
    other = sorted((abs(v[2] - val), v[1], v[2]) for v in values if v[0] == kind and not comparable(n, v))
    if not same and other:
        how = (
            "with a sign, so it is compared only with signed amounts"
            if signed(n)
            else "without a sign, so it is compared only with amounts named by their direction"
        )
        return f"{n[0]} is written {how}, and none is measured there: " + ", ".join(
            f"{label} {x:g}" for _, label, x in other[:2]
        )
    if not same:
        kinds = sorted({v[0] for v in values}, key=list(KIND_WORDS).index)
        what = f"is {_a(KIND_WORDS[kind])} by its unit" if unit else f"is read as {_a(KIND_WORDS[kind])}"
        told = (
            "measured: "
            + ", ".join(KIND_WORDS[k] for k in kinds)
            + ("" if unit else "; write the number with its unit")
        )
        return f"{n[0]} {what}, and no {kind} is measured there" + (f" ({told})" if kinds else "")
    same.sort(key=lambda z: z[0])
    return f"{n[0]} vs " + ", ".join(f"{label} {x:g}" for _, label, x in same[:2])


def color_measurements(idx, pts):
    """The scan's `color` measurements by name ({"t", "box", "values"}), as `color` printed each name."""
    out = {}
    for f in idx.get("followups", []):
        if f.get("cmd") != "color" or not f.get("frames"):
            continue
        i = f["frames"][0]
        t = pts[i] if 0 <= i < len(pts) else None
        if t is None:
            continue
        values = [("time", "measured at", t)]
        for c in f.get("colors") or []:
            for key in ("hex", "hex_ref"):
                if c.get(key):
                    values.append(("color", f"{c.get('name')} ({key.replace('hex_ref', 'with --ref')})", c[key]))
            values.append(("share", f"share of {c.get('name')}", c.get("share")))
        out[color_name(t, f.get("box"))] = {
            "t": t,
            "box": f.get("box"),
            "values": [v for v in values if v[2] is not None],
        }
    return out


def color_name(t, box):
    """The name a `color` measurement is cited by: color_T and its box, as zoom names its views."""
    return f"color_{t:.2f}" + ("_" + "-".join(f"{round(x * 100):02d}" for x in box) if box else "")
