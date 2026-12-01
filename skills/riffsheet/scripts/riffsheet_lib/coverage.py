"""What an analysis has to account for: the ledger's items as `scan`, `text` and `element` measure them, the
measured values of each item (a `measured` mark's numbers are checked against them), and how a judgment
accounts for each item.

An item is accounted for when a source mark cites its id, when the judgment lists it under `skip` with a
reason, or when the judgment's own structure uses it by its measurement: a caption or graphic that reads a
text state, a graphic on an element's region, a caption or graphic whose params take a `track` run's entrance
(`motion`), a spoken line (or words set aside as not speech) holding a transcriber's line's words, a segment
boundary on a picture change, a picture change or loudness event named by its time (mm:ss.s) in the segment that
holds it, a split layout matched by a split video_format or a split graphic. Nothing here reads what the agent's
words say."""

import os
import re
import statistics

from .camera import camera_values, camera_words
from .framing import framing_values, framing_words
from .ledger import item as _ledger_item
from .picture import FLASHES
from .transcript import join_words
from .util import mmss, read_json

NAMED_TIME_STEPS_S = (-0.1, -0.05, 0, 0.05, 0.1)  # a time is named in prose as mm:ss.s within a frame or two
BOUNDARY_TOL_S = 0.1  # a picture change this close to a segment boundary is that boundary
EDGE_TOL_S = 0.05  # a moment counts as inside a segment from this much before its start
CHANGE_KINDS = ("cut", "fade", "dissolve") + FLASHES  # picture changes: each kind is numbered on its own
POINT_KINDS = CHANGE_KINDS + ("loud",)  # items at a moment: a segment naming the moment accounts for them


def _item(id_, kind, a, b, summary, values=None):
    return _ledger_item(id_, kind, (a, b), summary, values)


def change_kind(e):
    """A picture change's kind: how a shot change brings its picture in (cut, fade, dissolve), or flash or dip."""
    return e["kind"] if e["kind"] in FLASHES else e.get("transition", "cut")


def change_ids(events):
    """The picture changes (shot changes and flashes or dips), each with its ledger id: its kind (change_kind) and
    its number among the changes of that kind, in time order."""
    out, n = [], {}
    for e in events:
        if e["kind"] == "cut" or e["kind"] in FLASHES:
            kind = change_kind(e)
            n[kind] = n.get(kind, 0) + 1
            out.append((e, f"{kind}:{n[kind]}"))
    return out


def scan_items(ix):
    """(item, the measurement it stands for) for each item `scan` puts in the ledger, in this order: the picture
    changes (shot changes by how they come in, flashes and dips, each kind numbered from 1 in time order), the
    transcriber's lines (`line:LN`, N as on the build sheet), the loudness peaks and rises SOUND lists (`loud:N`), the
    split layouts (`split:N`), the drawn elements scan offers (`graphic:Gn`) and each shot's camera (`camera:Sn`).
    A shot change's item holds its framing (framing.framing_values) and a camera item the shot's camera
    (camera.camera_values) as values."""
    out = []
    shot_at = {(sh.get("frames") or [None])[0]: sh for sh in ix["shots"][1:]}
    for e, iid in change_ids(ix.get("events") or []):
        kind = change_kind(e)
        if kind in FLASHES:
            rows = e.get("between") or [{"t": e["t"]}]
            a, b = rows[0]["t"], rows[-1]["t"]
            summary = f"{kind} over one framing (starts no shot)"
        else:
            a, b = e.get("span") or [e["t"], e["t"]]
            sh = shot_at.get(e.get("frame"))
            into = f" into {sh['id']}" if sh else ""
            summary = ("jump cut" if e.get("jump_cut") else kind) + into
            if e.get("switch"):  # picture.switch_frame: the frame inside the gradual change where the picture switches
                summary += f" at {e['switch']['t']:.3f} s #{e['switch']['frame']}, inside a gradual change"
            if e.get("framing"):
                summary += ", " + framing_words(e["framing"])
        values = framing_values(e.get("framing")) if kind not in FLASHES else None
        item = _item(iid, kind, a, b, summary, values)
        out.append((item, {"event": e, "shot": shot_at.get(e.get("frame"))}))
    words = ix.get("_words") or []
    for ln in (ix.get("transcript_meta") or {}).get("lines", []):
        ws = [w for w in words if w.get("seg") == ln["i"]]
        if not ws:
            continue
        text = join_words([w["word"] for w in ws])
        out.append(
            (
                _item(
                    f"line:L{ln['i']}", "line", ws[0]["start"], ws[-1]["end"], f"transcriber's line L{ln['i']} “{text}”"
                ),
                {"words": ws, "line": ln},
            )
        )
    au = ix.get("audio") or {}
    ran = (ix.get("stages") or {}).get("speech_recognition", {}).get("state") == "ran"
    k = 0
    for e in au.get("events", []):
        if ran and e.get("during_speech"):
            continue  # SOUND lists the events with no word under them when the words are known
        if e["type"] == "cliff_drop":
            continue  # a sound stopping: the rise or peak that started it is the item, the drop is printed beside it
        k += 1
        t = e["t"] if e.get("onset_t") is None else e["onset_t"]
        word = {"peak": "loudness peak", "cliff_rise": "loudness rise", "cliff_drop": "loudness drop"}[e["type"]]
        out.append((_item(f"loud:{k}", "loud", t, t, f"{word}, {e['db']:.0f} dB"), {"event": e}))
    for k, P in enumerate(ix.get("panes") or [], 1):
        out.append(
            (
                _item(f"split:{k}", "split", P["on"], P["off"], f"split layout {P['axis']}, seam at {P['seam']:.3f}"),
                {"pane": P},
            )
        )
    for m in ix.get("elements") or []:
        out.append((element_item(m["id"], m), {"element": m}))
    for sh in ix["shots"]:
        if sh.get("camera"):
            cam = sh["camera"]
            summary = camera_words(cam, what=f"camera of {sh['id']} (whole picture):")
            item = _item(f"camera:{sh['id']}", "camera", sh["start"], sh["end"], summary, camera_values(cam))
            out.append((item, {"camera": cam, "shot": sh}))
    return out


def element_item(name, m):
    """The ledger item of an element measurement (`element`, or one `scan` offers), or None when it measured no
    times."""
    if "on" not in m:
        return None
    b = m.get("box")
    where = f", box {','.join(f'{v:.2f}' for v in b)}" if b else ", box not measured"
    return _item(f"graphic:{name}", "graphic", m["on"], m["off"], f"drawn element {name}{where}")


def text_items(tag, states):
    """The ledger items of a `text` region: each state that shows a drawn layer (NO LAYER states are measured as
    showing none and are left out)."""
    out = []
    for st in states:
        if st.get("empty"):
            continue
        a = st.get("appearing_from", st["on"])
        past = ", runs past the window" if st.get("off_clipped") else ""
        out.append(
            _item(
                f"state:{tag}:{st['id']}",
                "state",
                a,
                st["off"],
                f"text state {st['id']} of {tag} ({st['frames']} fr){past}",
            )
        )
    return out


# ----------------------------------------------------------------------------- measured values
def frame_interval(pts):
    """The median frame interval, the tolerance a written time gets beside its own precision."""
    if len(pts) < 2:
        return 1 / 30
    return statistics.median(pts[i] - pts[i - 1] for i in range(1, len(pts)))


def _v(out, kind, label, x, way=None):
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        out.append((kind, label, x) + ((way,) if way else ()))


def _times(out, label, a, b):
    _v(out, "time", f"{label} start", a)
    _v(out, "time", f"{label} end", b)
    if b - a > 1e-6:
        _v(out, "time", f"{label} length", round(b - a, 3))


def _box(out, label, b):
    if b:
        for name, x in zip(("x0", "y0", "x1", "y1"), b):
            _v(out, "share", f"{label} {name}", x)
        _v(out, "share", f"{label} width", round(b[2] - b[0], 4))
        _v(out, "share", f"{label} height", round(b[3] - b[1], 4))


def item_values(d, item, src, pts):
    """The measured values of one ledger item, as (kind, label, value), kind one of ledger.VALUE_KINDS: time
    (seconds), db, share (a fraction of the frame or of a whole), scale (times as large), count, rate (per second)
    or color (#RRGGBB); an amount with a direction as (kind, label, value, way), way one of ledger.WAYS. `src` is
    what the item stands for (scan_items), or None for an item a follow-up command added; for an item of a kind this
    module does not know, its time and the values it carries."""
    out = []
    a, b = item["time"]
    _times(out, item["id"], a, b)
    kind = item["kind"]
    if kind in CHANGE_KINDS and src:
        e = src["event"]
        for r in e.get("between", []):
            _v(out, "time", "frame inside", r["t"])
        if e.get("span"):
            _times(out, "change", *e["span"])
            _v(
                out,
                "count",
                "frames of the change",
                sum(1 for t in pts if e["span"][0] - 1e-6 <= t <= e["span"][1] + 1e-6),
            )
        _v(out, "time", "change", e["t"])
        _v(out, "share", "share that changed", e.get("changed_across"))
        _v(out, "share", "share that changed", e.get("changed_fraction"))
        sh = src.get("shot")
        if sh:
            _times(out, sh["id"], sh["start"], sh["end"])
            _v(out, "share", f"{sh['id']} still share", sh.get("still_share"))
    elif kind == "line" and src:
        ws = src["words"]
        for w in ws:
            _v(out, "time", f"'{w['word']}' start", w["start"])
            _v(out, "time", f"'{w['word']}' end", w["end"])
        _v(out, "count", "words", len(ws))
        from .build import pace_of  # pace is measured where build measures it, one source

        pace = pace_of(ws)
        _v(out, "rate", f"{pace['unit']} per second", pace["per_s"])
        _v(out, "count", pace["unit"], pace["count"])
        _v(out, "time", "longest gap", pace["longest_gap_s"])
    elif kind == "loud" and src:
        e = src["event"]
        _v(out, "time", "listed at", e["t"])
        _v(out, "db", "level", e["db"])
        _v(out, "db", "step", e.get("delta_db"))
        for b, (change, level) in (e.get("bands") or {}).items():
            _v(out, "db", f"{b} change", change)
            _v(out, "db", f"{b} level", level)
        if e.get("until_t") and e["until_t"] > e["t"]:
            _v(out, "time", "climbing until", e["until_t"])
    elif kind == "split" and src:
        P = src["pane"]
        _v(out, "share", "seam", P["seam"])
        _v(out, "count", "seam px", P.get("seam_px"))
        for k, pb in enumerate(P.get("panes") or [], 1):
            _box(out, f"pane {k}", pb)
    elif kind == "state":
        _, tag, sid = item["id"].split(":", 2)
        p = os.path.join(d, "look", tag + ".json")
        st = (
            next((x for x in (read_json(p, "region file").get("states") or []) if x["id"] == sid), None)
            if os.path.exists(p)
            else None
        )
        if st:
            _times(out, sid, st["on"], st["off"])
            _v(out, "count", "frames", st.get("frames"))
            _v(out, "time", "arriving from", st.get("appearing_from"))
            _v(out, "count", "arriving frames", st.get("transition_frames"))
            ly = st.get("layer") or {}
            for key in ("fill", "outline_color", "shadow_color", "box_color"):
                if isinstance(ly.get(key), str):
                    out.append(("color", key, ly[key]))
            if ly.get("measured"):
                _box(out, "layer", ly.get("box"))
                for name, x in zip(("x", "y"), ly.get("center") or ()):
                    _v(out, "share", f"layer center {name}", x)
                _v(out, "count", "rows", ly.get("rows"))
    elif kind == "graphic":
        name = item["id"].split(":", 1)[1]
        m = (src or {}).get("element")
        p = os.path.join(d, "look", name + ".json")
        if m is None and os.path.exists(p):
            m = read_json(p, "element record").get("measured")
        if m:
            for key, label in (("settled", "in place from"), ("leaving_from", "leaving from")):
                _v(out, "time", label, m.get(key))
            _box(out, "box", m.get("box"))
    for v in item.get("values") or []:
        if v.get("kind") == "color":
            out.append(("color", v["name"], v["value"]))
        else:
            _v(out, v.get("kind"), v.get("name"), v.get("value"), v.get("way"))
    return out


# ----------------------------------------------------------------------------- accounted for
ID_RANGE = re.compile(r"(?P<head>.+:)(?P<tag>[A-Za-z]*)(?P<a>\d+)-(?P=tag)?(?P<b>\d+)")


def expand(ref, items):
    """The ledger ids a cited id stands for: itself; or, for a range (`loud:3-9`, `state:cap:T2-T5`, `line:L0-L2`),
    each item of that kind (and region) numbered from the first to the last that the ledger holds (a NO LAYER
    state between them is in no ledger); none when it names nothing there."""
    if ref in items:
        return [ref]
    m = ID_RANGE.fullmatch(ref)
    if not m:
        return []
    head, a, b = m.group("head") + m.group("tag"), int(m.group("a")), int(m.group("b"))
    return [i for i in items if i.startswith(head) and i[len(head) :].isdigit() and a <= int(i[len(head) :]) <= b]


def named_in(t, text):
    """Is time t written (as mm:ss.s, within a frame or two) in text?"""
    return any(mmss(t + dt) in text for dt in NAMED_TIME_STEPS_S)


SEGMENT_HEAD_RE = re.compile(r"\[\d+:\d+\.\d-\d+:\d+\.\d\] ")  # the window `build` writes before a segment's prose


def segment_body(p):
    """A prose segment's text as the agent wrote it, without the head `build` writes before it ([mm:ss.s-mm:ss.s],
    the segment's window): a time in that head is the tool's, not one the agent named."""
    m = SEGMENT_HEAD_RE.match(p["text"])
    return p["text"][m.end() :] if m else p["text"]


def word_span(spec):
    a, _, b = str(spec).strip().partition("-")
    try:
        a = int(a)
        return a, int(b) if b else a
    except ValueError:
        return None


def state_ids(reg, spec):
    """The ids of the states 'T3' or 'T3-T7' names in a region file, or none."""
    ids = [s["id"] for s in reg.get("states") or []]
    a, _, b = str(spec).partition("-")
    b = b or a
    if a not in ids or b not in ids:
        return []
    return ids[ids.index(a) : ids.index(b) + 1]


def structural(s, items):
    """{id: [how the judgment's own structure accounts for it]} for the items whose measurement the judgment
    uses without a mark (the module docstring lists the ways)."""
    J, d = s.J, s.jj.d
    how = {}

    def say(iid, text):
        if text not in how.setdefault(iid, []):
            how[iid].append(text)

    def region(tag):
        p = os.path.join(d, "look", f"{tag}.json")
        return read_json(p, "region file") if isinstance(tag, str) and os.path.exists(p) else {}

    for c in J.get("captions") or []:
        reg = region(c.get("region"))
        for spec, _ in c.get("read") or []:
            for sid in state_ids(reg, spec):
                say(f"state:{c['region']}:{sid}", f"caption {c.get('id')} reads it")
    for g in J.get("graphics") or []:
        tag = g.get("region")
        if not tag:
            continue
        say(f"graphic:{tag}", f"graphic {g.get('id')} is on its region")
        reg = region(tag)
        specs = [g["states"]] if g.get("states") else [s_["id"] for s_ in reg.get("states") or []]
        for spec in specs:
            for sid in state_ids(reg, spec):
                say(f"state:{tag}:{sid}", f"graphic {g.get('id')} reads it")
    used = {}
    for k, ln in enumerate(J.get("lines") or [], 1):
        r = word_span(ln.get("words", ""))
        if r:
            used.update({i: f"spoken line vs{k} holds its words" for i in range(r[0], r[1] + 1)})
    for m in J.get("music_words") or []:
        r = word_span(m.get("words", "")) if isinstance(m, dict) else None
        if r:
            used.update({i: "set aside as not speech (music_words)" for i in range(r[0], r[1] + 1)})
    for i, w in enumerate(s.words):
        if i in used and w.get("seg") is not None:
            say(f"line:L{w['seg']}", used[i])
    for iid, who in (getattr(s, "motion_used", None) or {}).items():
        say(iid, who)
    bounds = [p["window"][0] for p in s.psegs[1:]]
    vf = J.get("video_format") or "single_shot"
    for it in items:
        if it["kind"] in POINT_KINDS:
            for t in sorted(set(it["time"])):
                if it["kind"] != "loud" and any(abs(t - b) <= BOUNDARY_TOL_S for b in bounds):
                    say(it["id"], "a segment boundary")
                    break
                seg = s.segment_at(t, before=EDGE_TOL_S)
                if seg and named_in(t, segment_body(seg)):
                    say(it["id"], f"named at {mmss(t)} in segment {s.psegs.index(seg) + 1}")
                    break
        elif it["kind"] == "split":
            if vf != "single_shot":
                say(it["id"], f"video_format {vf}")
            for g in J.get("graphics") or []:
                if g.get("split"):
                    say(it["id"], f"graphic {g.get('id')} is a split graphic")
    return how
