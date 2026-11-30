"""riffsheet.md: the plain-words report."""

import json
import os
import re

from .capabilities import sound_line, stage_lines, untested_lines
from .constants import CLOSING_QUOTES
from .sources import STATEMENT_NOTES
from .util import mmss

FORMAT_WORDS = {
    "single_shot": "one picture at a time",
    "split_screen_left_right": "split screen, left and right",
    "split_screen_top_bottom": "split screen, top and bottom",
    "picture_in_picture": "picture in picture",
    "multi_grid_2x2": "grid of four pictures",
    "multi_grid_other": "grid of pictures",
}
SPEAKING_WORDS = {
    "none": "no speech",
    "on_camera": "spoken on camera",
    "voiceover": "spoken as voiceover",
    "mixed": "spoken on camera and as voiceover",
}
STAGE_WORDS = {"cta": "call to action", "call to action": "call to action"}
MODE_WORDS = {"on_camera_dialogue": "on camera", "voiceover": "voiceover", "no_dialogue": "not dialogue"}
ORDINALS = ("second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")


def _sentence(x, cap=True):
    """A formula value as a sentence: closing full stop (none after a . ! or ? that ends it, closing quotes
    after it included), and a capital first letter unless it continues a sentence of the report."""
    x = str(x or "").strip()
    if not x:
        return ""
    if cap:
        x = x[0].upper() + x[1:]
    return x if x.rstrip(CLOSING_QUOTES).endswith((".", "!", "?")) else x + "."


def fix_articles(text):
    """'a' before a word said with a vowel sound becomes 'an' ("a oatmeal sweater" -> "an oatmeal
    sweater"). Lower-case words only, and not the ones said with a consonant sound (one, unit, euro)."""

    def an(m):
        w = m.group(2)
        if re.match(r"(one|once|eu|ewe|uni|use|usu|uti|ura|ure|uri|uro|u-)", w):
            return m.group(0)
        return m.group(1) + "n " + w

    return re.sub(r"(?<![\w'’-])([Aa]) ([aeiou][\w'’-]*)", an, text)


def _readable(text, names, lines, seen=None):
    """Prose for a person: markers become plain words, [voice:vsN] becomes the line in quotes. `names`
    maps an id to (first mention, later mentions); `seen` holds the ids already named in the document."""
    seen = set() if seen is None else seen

    def person(m):
        nm = names.get(m.group(1))
        if not nm:
            return "someone"
        first = m.group(1) not in seen
        seen.add(m.group(1))
        return nm[0] if first else nm[1]

    def voice(m):
        t = lines.get(m.group(1))
        return f"“{t}”" if t else ""

    text = re.sub(r"\[image:([^\]]+)\]", person, text)
    text = fix_articles(text)
    # a quoted line straight after the words that introduce it ("says, smiling [voice:vs2]") gets a colon
    text = re.sub(r"([\w)])\s*(\[voice:[^\]]+\])", r"\1: \2", text)
    text = re.sub(r"\[voice:([^\]]+)\]", voice, text)
    # a quoted line keeps its own closing mark: no second full stop after it, and the sentence after it
    # starts with a capital (the full stop that ended the quoting sentence is gone)
    text = re.sub(r"([.!?…。？！])”\.(\s+)([a-z])", lambda m: m.group(1) + "”" + m.group(2) + m.group(3).upper(), text)
    text = re.sub(r"([.!?…。？！])”\.", r"\1”", text)
    # a sentence that now starts with a lower-case name gets its capital back
    text = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)
    return re.sub(r"  +", " ", text).strip()


def merge_items(items, keep_order=False):
    """A list for the report with each point once: an item whose words all appear in a longer item
    ("tone of voice and pitch" beside "tone of voice, pitch and energy of every line") is dropped."""

    def words(x):
        return set(re.findall(r"[\w'’-]+", str(x).lower()))

    out = []
    uniq = list(dict.fromkeys(str(x).strip() for x in items if str(x).strip()))
    for x in uniq:
        wx = words(x)
        if any(y != x and wx <= words(y) and (len(words(y)) > len(wx) or uniq.index(y) < uniq.index(x)) for y in uniq):
            continue
        out.append(x)
    return out if keep_order else sorted(out)


def headline(m, n_shots, n_lines):
    """The headline, after the verification line under the title: length, shots, layout, speech and its
    language. With no speech the agent gives the on-screen text's language (METHOD: metadata), named as
    that; a language only the transcript gave is then a guess on sound without speech, and is left out.
    With the speech not transcribed, whether anyone speaks is not known, and the line says so instead of
    "no speech"."""
    lang = m.get("language")
    speech = SPEAKING_WORDS.get(m["speaking_mode"], m["speaking_mode"])
    if m["speaking_mode"] == "none" and (m.get("_src") or {}).get("speaking_mode") == "cannot_judge_locally":
        speech = "speech not transcribed"
    if m["speaking_mode"] != "none":
        speech += f" ({lang})" if lang else ""
    elif lang and (m.get("_src") or {}).get("language") == "seen":
        speech += f" · on-screen text in {lang}"
    return (
        f"{m['duration_seconds']} s · {n_shots} shot{'s' if n_shots != 1 else ''} · "
        f"{FORMAT_WORDS.get(m['video_format'], m['video_format'])} · {speech}"
        + (f" · {n_lines} spoken line{'s' if n_lines != 1 else ''}" if n_lines else "")
    )


def beat_of(span, beats):
    """The beat a time span is told in (its index in `beats`, a list of [start, end]): the beat it overlaps
    most, a tie going to the earlier beat. A point in time, or a span that overlaps no beat, goes to the beat
    that holds its start: the last beat starting at or before it, so a time at or after the last beat's end
    goes to the last beat. Overlaps are compared to the millisecond, the precision the times are written in."""
    a, b = span
    over = [round(min(b, t1) - max(a, t0), 3) for t0, t1 in beats]
    k = max(range(len(beats)), key=lambda i: (over[i], -i))
    if over[k] > 0:
        return k
    return max((i for i, (t0, _) in enumerate(beats) if t0 <= a), default=0)


def verification_line(v):
    """The first line under the title: what an independent verifier said of the statements it was given (how many
    confirmed, refuted, uncertain because it could not tell, and not checked, and why), or that verification did
    not run, and why."""
    v = v or {"state": "not_run", "why": "this file was built before riffsheet checked statements with a verifier"}
    n = v.get("statements")
    if n == 0:
        return "**Verification.** Nothing to verify: this account holds no statement for an independent verifier."
    if v.get("state") != "ran":
        why = str(v.get("why") or "").strip().rstrip(".")
        return (
            "**Verification.** Did not run"
            + (f": {why}" if why else "")
            + ". The statements below are the agent's, checked only by the tool's own checks (Open checks lists "
            "what those found)."
        )
    why = {}
    for c in v.get("claims") or []:
        if c.get("why"):
            why[c["why"]] = why.get(c["why"], 0) + 1
    if len(why) == 1:
        reasons = f" ({next(iter(why))})"
    else:
        reasons = " (" + ", ".join(f"{k} {w}" for w, k in why.items()) + ")" if why else ""
    refuted = v.get("refuted", 0)
    parts = [
        f"{v.get('confirmed', 0)} confirmed",
        f"{refuted} refuted" + (" (under Open checks)" if refuted else ""),
        f"{v.get('uncertain', 0)} uncertain (the verifier could not tell)",
        f"{v.get('unchecked', 0)} not checked{reasons}",
    ]
    return (
        f"**Verification.** {n} statement{'' if n == 1 else 's'} given to an independent verifier: "
        + ", ".join(parts)
        + "."
    )


def checks_md(c):
    """The line under the verification line: how many of the tool's checks ran and passed, failed (listed under
    Open checks) and did not run, with why; nothing for a file written before build counted them."""
    if not c:
        return None
    ran = c["passed"] + c["failed"]
    if not c["failed"] and not c["not_run"]:
        return f"**Checks.** All {ran} of the tool's checks ran and passed."
    out = f"**Checks.** Of the tool's checks, {ran} ran: {c['passed']} passed, {c['failed']} failed"
    out += " (under Open checks)" if c["failed"] else ""
    if c["not_run"]:
        why = "; ".join(f"{n}: {w.rstrip('.')}" for w, n in sorted((c.get("not_run_why") or {}).items()))
        out += f"; {c['not_run']} did not run ({why})"
    return out + "."


def clock(t):
    """t as mm:ss.ss: the times of spoken lines, words and caption cues, to the hundredth."""
    t = round(max(0.0, t), 2)
    m = int(t // 60)
    return f"{m:02d}:{t - 60 * m:05.2f}"


def spoken_lines_md(vsegs):
    """Every spoken line with its start and end time and its exact words."""
    rows = [v for v in vsegs if v.get("mode") != "no_dialogue"]
    if not rows:
        return []
    return ["", "## Spoken lines", ""] + [
        f"- {clock(v['time_range'][0])}–{clock(v['time_range'][1])} "
        f"({MODE_WORDS.get(v.get('mode'), v.get('mode'))}): “{v['text']}”"
        for v in rows
    ]


def word_by_word(e):
    """A caption shown a word at a time: each of its cues holds one word, or a state the `text` split did not
    separate brings its words in."""
    cues = e.get("_cues") or []
    return bool(e.get("_word_by_word")) or (len(cues) > 1 and all(len(c["text"].split()) <= 1 for c in cues))


def on_screen_md(ents, vsegs):
    """Every caption's cues, each with its words and its on and off times (measured from the pixels); for a
    caption shown word by word, each word's time as the transcript gives it."""
    caps = [e for e in ents if e["kind"] == "subtitle"]
    if not caps:
        return []
    L = ["", "## On-screen text", ""]
    for e in caps:
        cues = e.get("_cues") or [{"text": e["params"]["text"], "time_range": e["time_range"]}]
        spoken = " (the caption of a spoken line)" if e["params"].get("voice_anchor") else ""
        L.append(
            "- "
            + "; ".join(f"“{c['text']}” {clock(c['time_range'][0])}–{clock(c['time_range'][1])}" for c in cues)
            + spoken
        )
        wt, v = e.get("_word_times"), vsegs.get(e["params"].get("voice_anchor"))
        if wt and v and word_by_word(e):
            t0 = v["time_range"][0]
            words = e["params"]["text"].split()
            said = [
                f"{w} {clock(t0 + st)}" if st is not None else f"{w} (no spoken word)"
                for w, st in zip(words, wt["word_starts"])
            ]
            L.append("  - each word as spoken (transcript times): " + ", ".join(said))
    return L


def entity_name(e, names):
    """A filmed thing, caption or graphic as Marked uncertain names it."""
    if e["kind"] == "subtitle":
        return f"the caption “{e['params'].get('text', '')}”"
    if e["kind"] == "graphic":
        what = (e.get("semantic") or e["params"].get("description") or "").strip().rstrip(".")
        return f"the graphic {what}" if what else f"the graphic {e['id']}"
    return names.get(e["id"], (e["id"], e["id"]))[1]


def report_md(idx, A, J):
    """riffsheet.md: an account of the video, beat by beat, for a person who has not seen it."""
    R = J.get("report", {})
    m = A["metadata"]
    ents = A["scene_entities"]
    names, k = {}, 0  # id -> (first mention in the document, every later mention)
    for e in ents:
        if e["kind"] == "person":
            if e["id"] == "protagonist":
                nm = ("the video's main person", "the main person")
            else:
                o = ORDINALS[min(k, len(ORDINALS) - 1)]
                nm = (f"a {o} person", f"the {o} person")
                k += 1
            # what the agent tagged uncertain about the person itself (whether every clip shows the same
            # one) is said where the person is first named, so the account does not state it as settled; a
            # statement about the person that goes out uncertain is listed under Marked uncertain instead
            own = [x for x in e.get("_notes") or [] if not str(x).startswith(STATEMENT_NOTES)]
            names[e["id"]] = ((nm[0] + " (uncertain: " + "; ".join(own) + ")") if own else nm[0], nm[1])
        elif e["kind"] == "source_image":
            sem = re.sub(r"^(a|an|the)\s+", "", e["semantic"].strip().rstrip("."), flags=re.I)
            nm = ("the " + sem[0].lower() + sem[1:]) if sem and len(sem.split()) <= 6 else "the labeled object"
            names[e["id"]] = (nm, nm)
    seen = set()
    lines = {v["id"]: v["text"] for v in A["audio"]["voice_segments"]}
    title = os.path.splitext(os.path.basename(idx["video"]))[0]
    n_lines = len(A["audio"]["voice_segments"])
    L = [
        f"# {title}",
        "",
        verification_line(A["_local"].get("verification")),
        "",
    ]
    told = checks_md(A["_local"].get("check_counts"))
    L += [told, ""] if told else []
    L += [headline(m, len(idx["shots"]), n_lines)]
    music = A["_local"].get("dropped_as_music") or []
    if music:  # words the agent judged not speech (music_words): the line above rests on that judgment
        ws = idx.get("_words") or []
        told = []
        for x in music:
            a_, _, b_ = str(x["words"]).partition("-")
            span = f"{mmss(ws[int(a_)]['start'])}–{mmss(ws[int(b_ or a_)]['end'])}"
            # one paragraph: a line break in the agent's reason or the recognizer's words would end it
            why = _sentence(" ".join(str(x.get("why") or "").split()))
            told.append(f"“{' '.join(x['text'].split())}” ({span})." + (f" Its reason: {why}" if why else ""))
        L += [
            "",
            "**Set aside as not speech.** The agent judged these words, which the speech recognizer returned, not to "
            "be speech, so no spoken line holds them: " + " ".join(told),
        ]
    hearing = A["_local"].get("hearing")
    if hearing and hearing["state"] != "no_audio_track":  # what the sound is: heard, or not judged and why
        L += ["", "**Sound.** " + sound_line(hearing)]
    gaps = stage_lines(A["_local"].get("stages") or {}, idx["facts"])
    if gaps:  # an optional stage that failed or did not run, said where the reader starts
        L += ["", "**Not in this analysis.** " + " ".join(gaps)]
    other = untested_lines(A["_local"].get("stages") or {})
    if other:  # a stage that ran by the agent's choice of means, not the tool's tested path
        L += ["", "**Outside the tool's tested path.** " + " ".join(other)]
    sp = A["_local"].get("sound_at_picture")
    if sp:  # measured coincidence of sound events with picture changes and caption appearances (times only)
        parts = [g["summary"] for g in (sp["cuts"], sp.get("flashes"), sp["captions"]) if g and g["changes"]]
        if parts:
            L += ["", "Sound and picture (measured times, not what the sound is): " + "; ".join(parts) + "."]
    if R.get("what_happens"):
        L += ["", "## What happens", "", fix_articles(R["what_happens"].strip())]
    if R.get("why_it_holds"):
        L += ["", "## Why it holds a viewer", "", fix_articles(R["why_it_holds"].strip())]
    # beats: the slots, each with the prose segments told in it (beat_of); without slots, each segment
    segs = A["_prose_segments"]
    beats = [(s["time_range"], s["formula"]) for s in A["slots"]] if A["slots"] else [(p["window"], None) for p in segs]
    spans = [tr for tr, _ in beats]
    # each prose segment and heard statement is told in exactly one beat, and none is left out; an item on
    # screen is told in every beat it overlaps, and one that overlaps none in the beat beat_of gives it
    prose_in, heard_in = {}, {}  # beat index -> the prose segments, the heard statements told in it
    alone = {}  # index in ents -> the beat of an item on screen that overlaps no beat
    if beats:
        L += ["", "## Beat by beat"]
        for p in segs:
            prose_in.setdefault(beat_of(p["window"], spans), []).append(p)
        for h in A["audio"].get("heard") or []:
            heard_in.setdefault(beat_of(h["time_range"], spans), []).append(h)
        for k, e in enumerate(ents):
            a_, b_ = e["time_range"]
            if not any(a_ < t1 and b_ > t0 for t0, t1 in spans):
                alone[k] = beat_of(e["time_range"], spans)
    for n, ((t0, t1), f) in enumerate(beats, 1):
        stage = str((f or {}).get("funnel_stage") or "").strip().replace("_", " ")
        stage = STAGE_WORDS.get(stage.lower(), stage)
        L += [
            "",
            f"### {n}. " + (stage[:1].upper() + stage[1:] + " · " if stage else "") + f"{mmss(t0)}–{mmss(t1)}",
            "",
        ]
        for p in prose_in.get(n - 1, []):
            body = re.sub(r"^\[[0-9:.]+-[0-9:.]+\]\s*", "", p["text"])
            L += [f"**{mmss(p['window'][0])}–{mmss(p['window'][1])}** " + _readable(body, names, lines, seen), ""]
        shown, spoken = [], []
        for k, e in enumerate(ents):
            a_, b_ = e["time_range"]
            if not (a_ < t1 and b_ > t0 or alone.get(k) == n - 1):
                continue
            if e["kind"] == "subtitle" and e["params"].get("voice_anchor"):
                spoken.append(f"“{e['params']['text']}” ({mmss(a_)}–{mmss(b_)})")
            elif e["kind"] == "subtitle":
                shown.append(f"“{e['params']['text']}” ({mmss(a_)}–{mmss(b_)})")
            elif e["kind"] == "graphic":
                what = (e["semantic"] or e["params"].get("description") or "").strip().rstrip(".")
                said = [str(v).strip() for v in (e["params"].get("inline_text") or {}).values() if str(v).strip()]
                if said:  # the words on a card or graphic, as read
                    what = (what + ": " if what else "") + ", ".join(f"“{x}”" for x in said)
                if what:
                    shown.append(f"{what} ({mmss(a_)}–{mmss(b_)})")
        heard = heard_in.get(n - 1)
        if heard:  # what the agent heard, after it passed the hearing check
            L += [
                "**Heard by the agent.** "
                + "; ".join(
                    f"{mmss(h['time_range'][0])}–{mmss(h['time_range'][1])}, {h['about']}: {h['text'].rstrip('.')}"
                    for h in heard
                )
                + ".",
                "",
            ]
        if shown:
            L += ["Also on screen: " + "; ".join(shown) + ".", ""]
        if spoken:
            L += ["Captions of the spoken words: " + "; ".join(spoken) + ".", ""]
        if f:
            does = " ".join(x for x in (_sentence(f.get("function")), _sentence(f.get("mechanism"))) if x)
            before = _sentence(f.get("viewer_state_before"), cap=False)
            after = _sentence(f.get("viewer_state_after"), cap=False)
            if before and after:
                does += f" Before this beat: {before} After it: {after}"
            if does.strip():
                L += ["**What it does for the viewer.** " + does.strip(), ""]
            if f.get("constraint"):
                L += ["**Keep when remaking.** " + _sentence(f["constraint"]), ""]
        while L and L[-1] == "":
            L.pop()
    L += spoken_lines_md(A["audio"]["voice_segments"])
    L += on_screen_md(ents, {v["id"]: v for v in A["audio"]["voice_segments"]})
    if R.get("swappable"):
        L += ["", "## What you can change when remaking", ""] + [f"- {fix_articles(str(x))}" for x in R["swappable"]]
    cj = merge_items(
        list(A["_local"].get("cannot_judge_locally", []))
        + [x for p in segs for x in p.get("claims", {}).get("cannot_judge_locally", [])]
    )
    if cj:
        heard_or_silent = (hearing or {}).get("state") in ("passed", "no_audio_track")
        heading = (
            "## Not judged (what the pictures and measurements do not settle)"
            if heard_or_silent
            else "## Not judged (needs hearing, or motion the still pictures do not settle)"
        )
        L += ["", heading, ""] + [f"- {x}" for x in cj]
    unc = []
    for e in ents:
        if e["kind"] == "person" and e.get("_notes"):
            unc += [f"{names[e['id']][1]}: {x}" for x in e["_notes"]]
        elif e.get("_notes"):  # the statements about a filmed thing, a caption or a graphic that go out uncertain
            unc += [f"{entity_name(e, names)}: {x}" for x in e["_notes"] if str(x).startswith(STATEMENT_NOTES)]
    for v in A["audio"]["voice_segments"]:
        unc += [
            f"“{v['text']}” ({mmss(v['time_range'][0])}): {x[len('uncertain: ') :]}"
            for x in v.get("_notes") or []
            if str(x).startswith("uncertain: ")
        ]
    for p in segs:
        unc += [f"{mmss(p['window'][0])}–{mmss(p['window'][1])}: {x}" for x in p.get("claims", {}).get("uncertain", [])]
    unc += A["_local"].get("report_uncertain") or []  # the report's own statements that go out uncertain
    if unc:
        L += ["", "## Marked uncertain", ""] + [f"- {x}" for x in merge_items(unc, keep_order=True)]
    own = A["_local"].get("own_means") or []
    if own:
        L += ["", "## Established by the agent's own means, outside the tool", ""] + [
            f"- {fix_articles(x['fact'].rstrip('.'))} (used: {x['used'].rstrip('.')}"
            + (f"; {mmss(x['time_range'][0])}–{mmss(x['time_range'][1])}" if x.get("time_range") else "")
            + ")."
            for x in own
        ]
    gaps_ = [x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in A["_local"].get("tool_gaps") or []]
    if gaps_:
        L += ["", "## What the tool lacked here (recorded by the agent)", ""] + [f"- {x}" for x in gaps_]
    if A["_local"]["checks"] != "all passed":
        L += ["", "## Open checks", ""] + [f"- {_readable(x, names, lines, set(names))}" for x in A["_local"]["checks"]]
    return "\n".join(L) + "\n"
