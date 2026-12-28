"""The drawings make.py saves: the hero picture, the social preview, the second example's picture and the
pictures of videos made with Riffkit.

Positions and sizes are in the saved picture's own pixels at full size. Everything but the video frame is
drawn GRAIN times larger and then reduced, which gives shapes and letters smooth edges.
"""

import json
import os
import re
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "skills", "riffsheet", "scripts"))
from riffsheet_lib.audio import RISES, onsets  # noqa: E402  (the peaks and rises the summaries count)
from riffsheet_lib.voice import word_mark  # noqa: E402  ('~' at a word edge not settled on the voice)

# A beat as the agent's account heads it: "**1. The excuse (0.000-2.750 s).**" or "1. **Hook, 0.000–0.80 s.**"
BEAT = re.compile(r"^(?:\*\*)?(\d+)\.\s+(?:\*\*)?(.+?)(?:,\s*|\s*\()(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?) s\b")
# or with its times first, in a list: "- 0.000–2.375 s, the rule and the first answer. …"
BEAT_TIMES_FIRST = re.compile(r"^- (?:\*\*)?(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?) s,\s*(.+?)\.(?:\*\*)?(?:\s|$)")

FONT = "/System/Library/Fonts/HelveticaNeue.ttc"  # part of macOS; its faces, by number:
REGULAR, BOLD, ITALIC, MEDIUM = 0, 1, 2, 10

PAPER = (247, 245, 240)
INK = (29, 29, 31)  # what the agent read from the pictures
TEAL = (14, 124, 134)  # what the tool measured
TEAL_MID = (111, 174, 180)
TEAL_PALE = (169, 207, 210)
GRAY = (110, 110, 115)
GRAY_MID = (154, 154, 158)
RULE = (217, 213, 204)
RED = (229, 72, 77)  # the playhead
WHITE = (255, 255, 255)

GRAIN = 3


def section(text, heading):
    """The lines of a Markdown section, from its heading to the next one."""
    lines = text.splitlines()
    start = lines.index(heading) + 1
    end = next((k for k in range(start, len(lines)) if lines[k].startswith("## ")), len(lines))
    return lines[start:end]


class Example:
    """One example: what its committed riffsheet says (`format_version` 3), and from a scan of its video only
    what the riffsheet does not hold: the loudness curve, its peaks and rises, and each shot's times."""

    def __init__(self, folder, scan):
        with open(os.path.join(folder, "riffsheet.json"), encoding="utf-8") as f:
            sheet = json.load(f)
        with open(os.path.join(folder, "riffsheet.md"), encoding="utf-8") as f:
            md = f.read()
        with open(os.path.join(scan, "index.json"), encoding="utf-8") as f:
            index = json.load(f)
        self.name = os.path.basename(folder)
        if sheet["format_version"] != 3:
            raise SystemExit(f"{self.name}: riffsheet.json is format {sheet['format_version']}; these scripts read 3")
        self.facts = md.splitlines()[2].split(" · ")
        # how each shot comes in, as the riffsheet's Shots table gives it: "fade 4.250–4.375 s; another picture"
        rows = [row.split(" | ") for row in section(md, "## Shots") if row.startswith("| S")]
        self.comes_in = {row[0].strip("| "): row[2] for row in rows}
        sound = sheet["_local"]["sound_at_picture"]
        measured = index["sound_at_cuts"]

        def spans(changes):
            return [(c["kind"], c["span"]) for c in changes]

        if (spans(measured["changes"]), spans(measured["flashes"]["changes"])) != (
            spans(sound["cuts"]["changes"]),
            spans(sound["flashes"]["changes"]),
        ):
            raise SystemExit(
                f"{self.name}: this scan's shot changes and flashes are not the ones in its riffsheet.json. "
                "Rebuild the example first (its commands.txt), then draw."
            )
        self.duration = sheet["metadata"]["duration_seconds"]
        self.changes = sound["cuts"]["changes"]
        self.flashes = sound["flashes"]["changes"]
        self.appearances = {c["id"]: c for c in sound["captions"]["changes"]}
        self.summary = {k: sound[k]["summary"].split(", with ")[0] for k in ("cuts", "flashes", "captions")}
        self.captions = [e for e in sheet["scene_entities"] if e["kind"] == "subtitle"]
        self.lines = sheet["audio"]["voice_segments"]
        # the beats as the agent's account heads them, and the tests it lists for a remake
        self.account = sheet["account"]
        self.beats = []
        for line in section(self.account, "## Beats and why it holds"):
            beat = BEAT.match(line)
            if beat:
                self.beats.append((float(beat.group(3)), float(beat.group(4)), beat.group(2).upper()))
            beat = BEAT_TIMES_FIRST.match(line)
            if beat:
                self.beats.append((float(beat.group(1)), float(beat.group(2)), beat.group(3).upper()))
        if not self.beats:
            raise SystemExit(f"{self.name}: no beat with its times under the account's Beats and why it holds")
        keep = section(self.account, "## What your version has to keep")
        self.tests = [line[2:] for line in keep if line.startswith("- ")]
        self.shots = index["shots"]
        rms = index["audio"]["rms_100ms"]
        self.levels = [(t, db) for t, db in zip(rms["t"], rms["db"]) if t <= self.duration]
        self.rises = [e["onset_t"] for e in onsets(index["audio"]["events"]) if e["type"] in RISES]


def said_by(item, key):
    """TEAL where the tool gave an item's value (measured, or a spoken line's time not settled on the voice, the speech
    recognizer's or a `parted` sound's, which carries a '~'), INK where the agent gave it: its time read on frames, or
    a spoken line's words where it fixed the transcript's spelling."""
    return TEAL if item["_src"].get(key) in ("measured", "recognizer") else INK


def rise(events):
    """The first loudness peak or rise among a change's sound events, which the summaries count: or None."""
    return next((e for e in events if e["type"] in RISES), None)


def sound_word(event):
    return {"peak": "peak", "cliff_rise": "rise", "cliff_drop": "drop"}[event["type"]]


class Picture:
    """A picture of w x h pixels, saved at `scale` times that size."""

    def __init__(self, w, h, scale=1.0):
        self.scale = scale
        self.k = scale * GRAIN
        self.size = (round(w * scale), round(h * scale))
        self.image = Image.new("RGB", (self.size[0] * GRAIN, self.size[1] * GRAIN), PAPER)
        self.pen = ImageDraw.Draw(self.image)
        self.frames = []
        self.fonts = {}

    def edge(self, v):
        """v on the grid of the saved picture's pixels, so that straight edges stay sharp."""
        return round(v * self.scale) * GRAIN

    def font(self, size, face=REGULAR):
        if (size, face) not in self.fonts:
            # Basic layout always: Pillow would use Raqm, which spaces letters differently, wherever it finds
            # the fribidi library, and whether it does depends on which Python runs this
            basic = ImageFont.Layout.BASIC
            self.fonts[size, face] = ImageFont.truetype(FONT, size * self.k, index=face, layout_engine=basic)
        return self.fonts[size, face]

    def width(self, text, size, face=REGULAR):
        return self.font(size, face).getlength(text) / self.k

    def text(self, x, y, text, size, color, face=REGULAR, anchor="ls"):
        """Text with its baseline at y and its left end at x, or as Pillow's `anchor` says. Returns its right end."""
        self.pen.text((x * self.k, y * self.k), text, font=self.font(size, face), fill=color, anchor=anchor)
        return x + self.width(text, size, face)

    def rows(self, text, size, face, width):
        out = [""]
        for word in text.split():
            longer = f"{out[-1]} {word}".strip()
            if out[-1] and self.width(longer, size, face) > width:
                out.append(word)
            else:
                out[-1] = longer
        return out

    def box(self, x0, y0, x1, y1, color, least=1):
        """A filled box, at least `least` wide."""
        left, right = self.edge(x0), self.edge(x1)
        if x1 - x0 < least:
            wide = max(1, round(least * self.scale)) * GRAIN
            left = self.edge((x0 + x1 - least) / 2)
            right = left + wide
        self.pen.rectangle([left, self.edge(y0), right - 1, max(self.edge(y1), self.edge(y0) + GRAIN) - 1], fill=color)

    def mark(self, x, y0, y1, color, wide=1):
        """An upright line `wide` pixels wide, the same width wherever it stands."""
        self.box(x, y0, x, y1, color, least=wide)

    def dot(self, x, y, landed):
        """A loudness peak or rise: filled when a picture change or a caption lands on it, else a ring."""
        x, y = x * self.k, y * self.k
        r = (6 if landed else 4) * self.k
        self.pen.ellipse([x - r, y - r, x + r, y + r], fill=TEAL)
        if not landed:
            r = 2 * self.k
            self.pen.ellipse([x - r, y - r, x + r, y + r], fill=PAPER)

    def frame(self, image, x, y, w, h):
        self.frames.append((image, x, y, w, h))

    def finish(self):
        out = self.image.reduce(GRAIN)
        for image, x, y, w, h in self.frames:
            place = [round(v * self.scale) for v in (x, y, w, h)]
            out.paste(image.convert("RGB").resize(place[2:], Image.LANCZOS), place[:2])
        return out


def clock(t, decimals=1):
    return f"{int(t // 60):02d}:{t % 60:0{3 + decimals}.{decimals}f}"


def signed(dt):
    return f"{'+' if dt >= 0 else '−'}{abs(dt):.2f}"


def current(items, t, start):
    """The number of the last item that has started at t."""
    return max([k for k, item in enumerate(items) if start(item) <= t], default=0)


def timeline(
    p, ex, t, left, x0, x1, lanes, drops, loudness, dots, beats, playhead, labels=16.5, axis=14.5, stage=11.5, step=1
):
    """The timeline with the playhead at t.

    lanes: (name, top of its label, [(top, bottom, bars)]), each bar (start, end, color). drops: (x time, top)
    of each dashed line down to the loudness curve's floor. loudness, beats: (top, bottom). dots: their y. step:
    seconds between the numbers of the axis, with one mark between two numbers.
    """

    def x(time):
        return x0 + time * (x1 - x0) / ex.duration

    for name, middle, bars in lanes:
        p.text(left, middle, name, labels, GRAY, anchor="lm")
        p.box(x0, bars[-1][1] - 1, x1, bars[-1][1], RULE)
        for top, bottom, spans in bars:
            for start, end, color in spans:
                p.box(x(start), top, x(end), bottom, color, least=4)

    # loudness: from 3 dB under the quietest 0.1 s up to the loudest at 72% of the lane's height
    top, bottom = loudness
    p.text(left, (top + bottom) / 2, "loudness", labels, GRAY, anchor="lm")
    p.box(x0, bottom - 1, x1, bottom, RULE)
    floor = min(db for _, db in ex.levels) - 3
    per_db = 0.72 * (bottom - top) / (max(db for _, db in ex.levels) - floor)
    curve = [(x(time) * p.k, (bottom - (db - floor) * per_db) * p.k) for time, db in ex.levels]
    base = p.edge(bottom) - 1
    p.pen.polygon([(curve[0][0], base), *curve, (curve[-1][0], base)], fill=TEAL_PALE)
    p.pen.line(curve, fill=TEAL_MID, width=GRAIN)
    for time, y in drops:
        while y < bottom - 1:
            p.mark(x(time), y, min(y + 4, bottom - 1), TEAL_MID, wide=2)
            y += 6
    landed = {on["t"] for c in (*ex.changes, *ex.flashes, *ex.appearances.values()) for on in c["on"]}
    for rise in ex.rises:
        p.dot(x(rise), dots, rise in landed)

    top, bottom = beats
    p.text(left, (top + bottom) / 2, "beats", labels, GRAY, anchor="lm")
    for k, (start, end, name) in enumerate(ex.beats):
        p.box(x(start) + 1, top, x(end) - 1, bottom, GRAY_MID if k % 2 else INK)
        size = stage
        while p.width(name, size, BOLD) > x(end) - x(start) - 10:
            size -= 0.5
        p.text(x(start) + 5, (top + bottom) / 2, name, size, WHITE, BOLD, anchor="lm")
    for k in range(int(2 * ex.duration / step) + 1):
        time = k * step / 2
        p.mark(x(time), bottom + 3, bottom + 7, GRAY_MID)
        if k % 2 == 0:
            label = f"{time:g} s"
            middle = min(x(time), x1 - p.width(label, axis) / 2)
            p.text(middle, bottom + 7 + axis * 1.2, label, axis, GRAY, anchor="ms")
    p.mark(x(t), playhead, bottom + 4, RED, wide=3)


def heading(p, ex, facts, note=None):
    """The name, the example's facts, and the key: teal for what the tool measured, black for what the agent gave,
    and a `note` after them."""
    end = p.text(440, 59, "riffsheet", 29.5, INK, BOLD)
    p.text(end + 16, 59, " · ".join([f"{ex.name} example", *facts]), 17.8, GRAY)
    p.box(440, 82, 450, 92, TEAL)
    p.text(456, 92, "measured by the tool", 17, TEAL)
    p.box(646, 82, 656, 92, INK)
    end = p.text(662, 92, "read by the agent from the pictures it laid out", 17, INK)
    if note:
        p.text(end + 24, 92, note, 17, GRAY)


def change_lanes(ex, shots, flashes):
    """The two lanes of red-carpet's changes, and the dashed lines from them."""
    lanes, drops = [], []
    for name, (top, bottom), changes in (("shot changes", shots, ex.changes), ("flashes", flashes, ex.flashes)):
        spans = [(*c["span"], TEAL) for c in changes]
        lanes.append((name, (top + bottom) / 2, [(top, bottom, spans)]))
        drops += [((a + b) / 2, bottom + 1) for a, b, _ in spans]
    return lanes, drops


# One line for each stretch of red-carpet, shortened from what the agent's account says about it
RED_CARPET = [
    (
        0.0,
        "A young woman sits on a fire escape at dusk in an oversized gray sweatshirt, a phone pinned between "
        "her ear and her shoulder.",
    ),
    (
        2.833,
        "Her knee comes up, she looks into the lens, and the sole of her sneaker comes at it until the picture "
        "washes white.",
    ),
    (
        4.25,
        "Out of the white, the back seat of a car at night: she now wears a champagne satin gown and ivory "
        "opera gloves and turns to smile at the camera.",
    ),
    (
        6.375,
        "A red carpet in a hotel entrance with chandeliers: she steps out of a black car and walks toward the camera.",
    ),
    (7.292, "The whole picture flashes lighter for one frame as starburst camera flashes go off behind the car."),
    (7.792, "A second flash, two frames long, as she walks down the carpet in an ivory coat over the satin gown."),
    (8.292, "Pale pink petals fall from the top and fill the frame as she walks toward the lens."),
]
# For each of red-carpet's beats, one of the tests the agent's account lists for a remake, word for word
RED_CARPET_KEEP = [
    "Does the first frame show the subject dressed down in an ordinary place, on the phone or otherwise turning "
    "plans down?",
    "Does the subject look into the lens just before the transition (here at 3.000 s)?",
    "Is there a lull of about one second in the sound right before the reveal, and does the drop land within "
    "about 0.1 s of the reveal's first frame?",
    "Do the escalation events (flashes, falling particles) land on beats?",
]


def hero(ex, t, frame, scale=1.0):
    """red-carpet at t: the video's frame, and beside it the riffsheet, filled in up to t."""
    t = round(t, 3)  # as the riffsheet's times are: frame 175, at 7.2917 s, is its 7.292
    p = Picture(1280, 720, scale)
    p.frame(frame, 40, 40, 360, 640)
    heading(p, ex, ex.facts[:4])  # the line has no room for the rest
    caption = ex.captions[0]
    on, off = caption["time_range"]
    lanes, drops = change_lanes(ex, (117, 137), (147, 159))
    lanes.append(("on screen", 177, [(170, 184, [(on, off, TEAL)])]))
    timeline(
        p, ex, t, 440, 560, 1236, lanes, drops, loudness=(196, 238), dots=201, beats=(250, 268), playhead=111, step=2
    )

    k = current(ex.shots, t, lambda s: s["start"])
    shot = ex.shots[k]
    how = ex.comes_in[shot["id"]]  # "the video's start", or as the change came in; then the framing against it
    if k:
        a, b = next(c["span"] for c in ex.changes if c["span"][0] == shot["start"])
        kind = {"cut": "hard cut"}.get(shot["in_by"], shot["in_by"])
        framing = how.split("; ", 1)[1:]
        how = "  ·  ".join([f"{kind} at {clock(a, 3)}" if a == b else f"{kind} {clock(a, 3)}–{clock(b, 3)}", *framing])
    p.text(440, 342, f"SHOT {k + 1}  ·  {clock(shot['start'])}–{clock(shot['end'])}", 13.5, GRAY, BOLD)
    p.text(440, 368, how, 19, TEAL)
    words = RED_CARPET[current(RED_CARPET, t, lambda s: s[0])][1]
    for k, row in enumerate(p.rows(words, 19, REGULAR, 800)):  # room for two rows, so nothing under them moves
        p.text(440, 397 + 25 * k, row, 19, INK)

    p.text(440, 453, "ON SCREEN", 13.5, GRAY, BOLD)
    end = p.text(440, 478, f"on {clock(on)}  ·  off {clock(off)}", 19, TEAL)
    p.text(end + 12, 478, f"“{caption['params']['text']}”", 19, INK if on <= t < off else GRAY, ITALIC)

    p.text(440, 509, "SOUND AT THE CUTS", 13.5, GRAY, BOLD)
    changes = sorted(ex.changes + ex.flashes, key=lambda c: c["span"])
    for k, c in enumerate(changes):
        if c["span"][0] <= t:
            sound = rise(c["on"])
            p.text(440 + 200 * k, 533, f"{c['kind']} {clock(c['span'][0], 3)}", 17.5, TEAL)
            if sound:
                said = f"{sound_word(sound)} {sound['t']:.2f} s ({signed(sound['dt'])})"
                p.text(440 + 200 * k, 556, said, 17.5, TEAL)
    size = 17.0
    while max(p.width(ex.summary[k], size) for k in ("cuts", "flashes")) > 796:
        size -= 0.1
    for y, name, group in ((581, "cuts", ex.changes), (602, "flashes", ex.flashes)):
        if group[-1]["span"][0] <= t:
            p.text(440, y, ex.summary[name], size, TEAL)

    k = current(ex.beats, t, lambda b: b[0])
    if len(RED_CARPET_KEEP) != len(ex.beats) or any(test not in ex.tests for test in RED_CARPET_KEEP):
        raise SystemExit(f"{ex.name}: RED_CARPET_KEEP is not one test of its account for each beat; choose again")
    p.text(440, 630, f"BEAT {k + 1}  ·  {ex.beats[k][2]}  ·  KEEP WHEN REMAKING", 13.5, GRAY, BOLD)
    for n, row in enumerate(p.rows(RED_CARPET_KEEP[k], 18.5, BOLD, 800)):
        p.text(440, 655 + 25 * n, row, 18.5, INK, BOLD)
    return p.finish()


def social(ex, t, frame):
    """The repository's social preview, with red-carpet's timeline at t."""
    p = Picture(1280, 640)
    p.frame(frame, 80, 40, 315, 560)
    p.text(460, 142, "riffsheet", 92, INK, BOLD)
    p.text(462, 207, "A short video, broken down shot by shot by your", 31.6, INK)
    p.text(462, 249, "coding agent, on your own machine.", 31.6, INK)
    lanes, drops = change_lanes(ex, (318, 338), (354, 368))
    lanes.append(("on screen", 390, [(382, 398, [(*ex.captions[0]["time_range"], TEAL)])]))
    timeline(
        p,
        ex,
        t,
        462,
        600,
        1200,
        lanes,
        drops,
        loudness=(410, 473),
        dots=422,
        beats=(488, 511),
        playhead=312,
        labels=19,
        axis=17,
        stage=13,
        step=2,
    )
    return p.finish()


def spoken_times(line):
    """A spoken line's start and end, each with '~' where the tool did not settle it on the voice, as riffsheet.md
    marks it. A time the agent gave has no such mark."""
    a, b = line["time_range"]
    words = line.get("_words")
    if line["_src"].get("time_range") == "seen" or not words:
        return f"{a:.2f}–{b:.2f}"
    return f"{word_mark(words[0], 'start')}{a:.2f}–{word_mark(words[-1], 'end')}{b:.2f}"


def outfit_rules(ex, t, frame):
    """outfit-rules at t: each spoken line with its caption and the sound the caption comes on with."""
    p = Picture(1280, 720)
    p.frame(frame, 40, 40, 360, 640)
    facts = [fact for fact in ex.facts if fact != "one picture at a time"]  # nor for that one here
    marked = any("~" in spoken_times(line) for line in ex.lines)
    heading(p, ex, facts, "~ not settled on the voice" if marked else None)
    header, labels = ex.captions[0], ex.captions[1:]
    lanes = [
        ("cuts", 127, [(118, 137, [(*c["span"], TEAL) for c in ex.changes])]),
        ("spoken", 153, [(146, 161, [(*v["time_range"], said_by(v, "time_range")) for v in ex.lines])]),
        (
            "on screen",
            185,
            [
                (170, 182, [(*header["time_range"], TEAL_MID)]),
                (184, 199, [(*c["time_range"], TEAL) for c in labels]),
            ],
        ),
    ]
    starts = sorted({c["time_range"][0] for c in ex.captions})
    timeline(
        p,
        ex,
        t,
        440,
        560,
        1236,
        lanes,
        drops=[(start, 200) for start in starts],
        loudness=(210, 257),
        dots=217,
        beats=(268, 289),
        playhead=112,
    )

    p.text(440, 344, "SPOKEN LINES AND THEIR CAPTIONS", 13.5, GRAY, BOLD)
    captions = {c["params"].get("voice_anchor"): c for c in ex.captions}  # the header is no line's
    for k, line in enumerate(ex.lines):
        y = 373 + 58 * k
        a, b = line["time_range"]
        if a <= t < b:
            p.box(426, y - 17, 430, y + 26, RED)
        p.text(440, y, f"said {spoken_times(line)} s", 19, said_by(line, "time_range"))
        p.text(630, y, f"“{line['text']}”", 20, said_by(line, "text"), ITALIC)
        caption = captions[line["id"]]
        on, off = caption["time_range"]
        p.text(440, y + 23, f"caption on {on:.2f} · off {off:.2f} s", 17, said_by(caption, "time_range"))
        p.text(690, y + 23, f"“{caption['params']['text']}”", 17, INK)
        appearance = ex.appearances[caption["id"]]
        event = rise(appearance["on"])
        if event:
            said = f"comes on with a {sound_word(event)} at {event['t']:.2f} s ({signed(event['dt'])})"
            p.text(910, y + 23, said, 17, TEAL)
        else:
            near = appearance["nearest"] or appearance["on"][0]  # a drop it lands on, when no peak or rise
            p.text(910, y + 23, f"no peak or rise (nearest: {sound_word(near)} {near['t']:.2f} s)", 17, GRAY)
    p.text(440, 665, ex.summary["captions"], 17, TEAL)
    return p.finish()


def tag(image, x, y, text, right=False):
    """A dark tag on a video frame, its left end at x, or its right end if `right`."""
    font = ImageFont.truetype(FONT, 15 * GRAIN, index=MEDIUM, layout_engine=ImageFont.Layout.BASIC)
    pad, h = 7, 24
    w = round(font.getlength(text) / GRAIN) + 2 * pad
    layer = Image.new("RGBA", (w * GRAIN, h * GRAIN))
    pen = ImageDraw.Draw(layer)
    pen.rounded_rectangle([0, 0, w * GRAIN - 1, h * GRAIN - 1], radius=5 * GRAIN, fill=(0, 0, 0, 120))
    pen.text((pad * GRAIN, h * GRAIN / 2), text, font=font, fill=WHITE, anchor="lm")
    image.alpha_composite(layer.reduce(GRAIN), (x - w if right else x, y))


def swaps(frames, wipe=False):
    """Frames of comparison videos in a row, 1400 wide, each tagged "original" and "new version": at its two
    ends when a divider moves across the video (`wipe`), else over its two halves, side by side."""
    gap = 10
    w = (1400 - gap * (len(frames) - 1)) // len(frames)
    h = round(w * frames[0].height / frames[0].width)
    out = Image.new("RGBA", (w * len(frames) + gap * (len(frames) - 1), h), (*PAPER, 255))
    for k, frame in enumerate(frames):
        x = k * (w + gap)
        out.paste(frame.convert("RGB").resize((w, h), Image.LANCZOS), (x, 0))
        tag(out, x + 8, 8, "original")
        if wipe:
            tag(out, x + w - 8, 8, "new version", right=True)
        else:
            tag(out, x + w // 2 + 8, 8, "new version")
    return out.convert("RGB")


def code_version(originals, remakes):
    """One frame of each shot of a video in a row, 1200 wide, over the same frames of its version in code."""
    gap = 10
    w = (1200 - gap * (len(originals) - 1)) // len(originals)
    h = round(w * remakes[0].height / remakes[0].width)
    out = Image.new("RGBA", (w * len(originals) + gap * (len(originals) - 1), 2 * h + gap), (*PAPER, 255))
    for row, (name, frames) in enumerate((("original", originals), ("drawn by code", remakes))):
        for k, frame in enumerate(frames):
            out.paste(frame.convert("RGB").resize((w, h), Image.LANCZOS), (k * (w + gap), row * (h + gap)))
        tag(out, 8, row * (h + gap) + 8, name)
    return out.convert("RGB")
