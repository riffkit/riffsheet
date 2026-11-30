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
statement agrees with a measured value of what it cites. It never reads what the words say. Each check is
recorded as passed, failed or not run (with why): a check that did not run is never counted as passed."""

import os
import re

from .coverage import expand
from .details import view_name
from .layers import _near
from .util import fmt_t

MARK_RE = re.compile(r"\{([^{}|]+)\|([^{}]*)\}")
SOURCE_KINDS = ("seen", "measured", "inferred", "heard", "own")
MAX_MARK_WORDS = 40  # a mark wraps one statement, not a paragraph
EDGE_TOL_S = 0.05  # a moment this close outside a statement's stretch still counts as inside it
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
COLOR_TOL = 40  # a written #RRGGBB agrees with a measured color within this many levels in each channel
# a number in a measured statement: a color, a time written mm:ss(.s), or a number with an optional unit. A
# number that is part of a name (S2, vs1, L3, T4, 2nd, 4K) is no number of a measurement
NUMBER_RE = re.compile(
    r"(?P<hex>#[0-9A-Fa-f]{6})(?![0-9A-Za-z])"
    r"|(?<![\w.:#])(?P<mm>\d{1,2}):(?P<ss>\d{2}(?:\.\d+)?)(?![\w:])"
    r"|(?<![\w.:#])(?P<neg>(?<![\w.])[-−])?(?P<num>\d+(?:\.\d+)?)"
    r"(?:\s?(?P<unit>ms|seconds?|secs?|s|dB|db|%|frames?|fr|px|fps))?(?![\w.]?\w)"
)
UNIT_KIND = {
    "ms": "time",
    "s": "time",
    "sec": "time",
    "secs": "time",
    "second": "time",
    "seconds": "time",
    "db": "db",
    "%": "ratio",
    "fr": "count",
    "frame": "count",
    "frames": "count",
    "px": "count",
}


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
    """The numbers in a statement: (text, kind, value, precision). kind is time, db, ratio, count, color or
    any (a number with no unit); precision is half a unit of the last digit written."""
    out = []
    for m in NUMBER_RE.finditer(words):
        if m.group("hex"):
            out.append((m.group("hex"), "color", m.group("hex").upper(), 0))
            continue
        if m.group("mm"):
            ss = m.group("ss")
            dec = len(ss.partition(".")[2])
            out.append((m.group(0), "time", int(m.group("mm")) * 60 + float(ss), 0.5 * 10**-dec))
            continue
        num = m.group("num")
        dec = len(num.partition(".")[2])
        val, prec = float(num), 0.5 * 10**-dec
        if m.group("neg"):
            val = -val
        unit = (m.group("unit") or "").lower()
        if unit == "fps":
            continue  # no item measures a frame rate
        kind = UNIT_KIND.get(unit, "any")
        if unit == "ms":
            val, prec = val / 1000, prec / 1000
        elif unit == "%":
            val, prec = val / 100, prec / 100
        out.append((m.group(0).strip(), kind, val, prec))
    return out


def agrees(number, values, frame):
    """The measured value a written number agrees with, as its label, or None. A time agrees within one frame
    interval, or within half a unit of its last digit when it is written coarser than that (2.3 agrees with 2.333
    at 30 fps, 2.4 does not); a level, a share or a rate within half a unit of its last digit; a count exactly; a
    color within COLOR_TOL levels in each channel. A number written with no unit is compared with every value."""
    _, kind, val, prec = number
    for vk, label, x in values:
        if kind == "color" or vk == "color":
            if kind == vk == "color" and _near(val, x, COLOR_TOL):
                return label
            continue
        if kind != "any" and vk not in (kind, "number"):
            continue
        if vk == "count":
            if abs(val - round(val)) <= 1e-9 and abs(val - x) <= 1e-9:
                return label
            continue
        tol = max(prec, {"time": frame, "ratio": 0.005, "db": 0.05, "rate": 0.005}.get(vk, 0.0))
        if abs(val - x) <= tol + 1e-9:
            return label
    return None


def check(state, why=""):
    return {"state": state, "why": why} if why else {"state": state}


class Sources:
    """The source marks of one judgment, taken out of its texts and checked. `views` are the tool's views
    (details.confirm_views); `items` the ledger by id; `values` gives an item's measured values
    (coverage.item_values); `colors` the `color` measurements by name; `clips` the `listen` clips by name;
    `heard_ok` whether this agent passed the hearing check; `tool_images` the scan's own sheets (not views)."""

    def __init__(self, d, views, items, values, colors, clips, heard_ok, frame, tool_images=()):
        self.d, self.views, self.items, self.values = d, views, items, values
        self.colors, self.clips, self.heard_ok, self.frame = colors, clips, heard_ok, frame
        self.tool_images = {os.path.normpath(os.path.join(d, p)) for p in tool_images}
        self.marks = []  # every mark, with its checks
        self.confirmed = []  # seen marks whose view exists and shows a moment inside the stretch
        self.unheard = []  # heard marks without a passed hearing check: they refuse the build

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

    # ------------------------------------------------------------------ taking marks out of a text
    def take(self, text, window, where, uncertain):
        """The text with its marks taken out (their words kept); each mark recorded and checked."""
        if not isinstance(text, str):
            return text
        plain, pos = [], 0
        for m in MARK_RE.finditer(text):
            plain.append(text[pos : m.start()])
            pos = m.end()
            words, raw = m.group(1).strip(), m.group(2).strip()
            plain.append(words)
            src = parse_source(raw)
            rec = {
                "where": where,
                "words": words,
                "mark": raw,
                "source": src["source"],
                "refs": src["refs"],
                "time": [round(window[0], 3), round(window[1], 3)],
                "checks": {},
            }
            if src["what"] is not None:
                rec["used"] = src["what"]
            self.marks.append(rec)
            if src["source"] == "uncertain":
                uncertain.append(f"marked uncertain: {words}")
                continue
            if len(words.split()) > MAX_MARK_WORDS:
                rec["checks"]["one statement"] = check(
                    "failed",
                    f"a mark of {len(words.split())} words: wrap each statement on its own, with what it rests on",
                )
            getattr(self, "_" + src["source"])(rec, window)
        plain.append(text[pos:])
        return "".join(plain)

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
        items and color measurements."""
        missing, outside, values = [], [], []
        for ref in rec["refs"]:
            kind, x = self._resolve(ref)
            if kind == "view" and views_too:
                mc, _ = self.view_moment(x[0], x[1], window)
                if mc["state"] == "failed":
                    outside.append(mc["why"])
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
            rec["checks"]["inside the statement"] = check("failed", "; ".join(outside)) if outside else check("passed")
        return values, not missing and bool(rec["refs"])

    def _measured(self, rec, window):
        values, found = self._cited(rec, window, views_too=False)
        if not found:
            return
        nums = numbers(rec["words"])
        if not nums:
            rec["checks"]["numbers agree"] = check("not_run", "no number in the words to compare")
            return
        bad, told = [], []
        for n in nums:
            label = agrees(n, values, self.frame)
            if label:
                told.append(f"{n[0]} = {label}")
            else:
                bad.append(n)
        rec["agrees"] = told
        if bad:
            near = "; ".join(_nearest(n, values) for n in bad)
            rec["checks"]["numbers agree"] = check(
                "failed",
                f"{', '.join(n[0] for n in bad)} {'agrees' if len(bad) == 1 else 'agree'} with no measured value of "
                f"{', '.join(rec['refs'])}: {near}",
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


def _nearest(n, values):
    """The measured values nearest a number that agreed with none, for the message."""
    _, kind, val, _ = n
    if kind == "color":
        cols = [f"{label} {x}" for vk, label, x in values if vk == "color"]
        return f"{n[0]} vs " + (", ".join(cols[:3]) if cols else "no color measured")
    same = [(abs(x - val), label, x) for vk, label, x in values if vk != "color" and kind in ("any", vk)]
    if not same:
        return f"{n[0]}: nothing of that kind is measured"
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
            values.append(("ratio", f"share of {c.get('name')}", c.get("share")))
        out[color_name(t, f.get("box"))] = {
            "t": t,
            "box": f.get("box"),
            "values": [v for v in values if v[2] is not None],
        }
    return out


def color_name(t, box):
    """The name a `color` measurement is cited by: color_T and its box, as zoom names its views."""
    return f"color_{t:.2f}" + ("_" + "-".join(f"{round(x * 100):02d}" for x in box) if box else "")
