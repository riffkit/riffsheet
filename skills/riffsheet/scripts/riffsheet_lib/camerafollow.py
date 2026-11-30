"""`camera`: one shot's camera, or a window of one shot, measured on what the agent leaves in as its background.

The camera is the background's motion. Which part of a picture is background is recognition, the agent's: it
leaves out what is not (a person, captions, a pane), each box for the whole window or a stretch of it. The picture
left is fitted from each frame to the next as the scan fits the whole picture (camera.motion, camera.shot_camera),
and the path, moves, shake and the picture's shares come back in the scan's words and values. The evidence sheet
shows frames of the window with the boxes shaded and a mark where the path places each of 25 points of the
window's first frame: where the path follows the background, the marks stay on the same things in it.
"""

import math
import os
import re
import shutil
import statistics

from . import camera as C
from . import ledger
from .details import view_name
from .media import extract_cells
from .scandir import claim_name, frames_between, load_dir, parse_box, record_followup, scratch_dir
from .sheets import cell_dims, compose, report_images
from .track import CELL_LONG, _even
from .util import die, fmt_t, write_json

MAX_FRAMES = 900  # 30 s at 30 fps: the decoded window stays in memory
SHEET_FRAMES = 10  # frames on the evidence sheet at most: the window's first and last, each move's start and end
MARKS = (0.1, 0.3, 0.5, 0.7, 0.9)  # the marked points of the window's first frame: a 5 x 5 grid at these shares


def leave_out(s):
    """A --leave-out argument: a box x0,y0,x1,y1, with @S-E for the frames whose time lies from S to E s."""
    box, _, when = s.partition("@")
    out = {"box": parse_box(box, "--leave-out"), "from": None, "to": None}
    if when:
        try:
            t0, t1 = (float(x) for x in when.split("-"))
        except ValueError:
            t0 = t1 = -1.0
        if not 0 <= t0 <= t1:
            die(f"--leave-out {s}: the time after @ must be S-E in seconds, S no later than E (e.g. @0.5-2.0)")
        out["from"], out["to"] = t0, t1
    return out


def masks(sizes, boxes, times):
    """What to leave out of each frame of the window: mask(i) is None when no box covers frame i's time, else the
    union of the boxes that do, as the pixel rectangles covering them at both motion sizes ([level 0, level 1]
    bytes, 1 = left out). Also which boxes are active at each frame."""
    active = [
        tuple(k for k, b in enumerate(boxes) if b["from"] is None or b["from"] - 1e-6 <= t <= b["to"] + 1e-6)
        for t in times
    ]
    made = {}

    def make(act):
        out = []
        for w, h in sizes:
            m = bytearray(w * h)
            for k in act:
                b = boxes[k]["box"]
                x0, y0 = int(math.floor(b[0] * w)), int(math.floor(b[1] * h))
                x1, y1 = min(w, int(math.ceil(b[2] * w))), min(h, int(math.ceil(b[3] * h)))
                for y in range(y0, y1):
                    m[y * w + x0 : y * w + x1] = b"\x01" * (x1 - x0)
            out.append(bytes(m))
        return out

    def mask(i):
        act = active[i]
        if not act:
            return None
        if act not in made:
            made[act] = make(act)
        return made[act]

    return mask, active


def window_of(a, idx, pts):
    """The window's frames and its shot's id: the shot's frames after any gradual change into it (--shot), or the
    frames from --from to --to, which must lie inside one shot."""
    shots = idx["shots"]
    if a.shot is not None:
        if a.start is not None or a.end is not None:
            die("give --shot, or --from and --to, not both", 2)
        spans, _ = C.shot_spans(idx["events"], shots)
        k = next((k for k, sh in enumerate(shots) if sh["id"] == a.shot), None)
        if k is None:
            die(f"--shot {a.shot}: the scan's shots are S1 to S{len(shots)}")
        return list(range(spans[k][0], spans[k][1] + 1)), a.shot
    if a.start is None or a.end is None:
        die("give --shot SN, or --from S and --to E", 2)
    if a.end <= a.start:
        die("--to must be later than --from")
    frames = frames_between(pts, a.start, a.end)
    if not frames:
        die("the window holds no frame")
    k = next(k for k, sh in enumerate(shots) if sh["frames"][0] <= frames[0] <= sh["frames"][1])
    if frames[-1] > shots[k]["frames"][1]:
        die(f"the window crosses the shot change at {fmt_t(shots[k + 1]['start'])} s: measure each shot on its own")
    return frames, shots[k]["id"]


def sheet_frames(cam, wpts):
    """The window indices the sheet shows, with what each is: the first frame, each move's start and end, the last
    frame; at most SHEET_FRAMES, the first and last kept and the rest thinned evenly."""
    n = len(wpts)
    role = {0: ["first frame"], n - 1: ["last frame"]}
    for k, mv in enumerate(cam.get("moves") or [], 1):
        for t, what in ((mv["from"], "start"), (mv["to"], "end")):
            i = min(range(n), key=lambda i: abs(wpts[i] - t))
            role.setdefault(i, []).append(f"move {k} {what}")
    shown = _even(sorted(role), SHEET_FRAMES)
    return shown, {i: ", ".join(role[i]) for i in shown}


def cmd_camera(a):
    d = os.path.abspath(a.dir)
    idx, pts, _ = load_dir(d)
    info = idx["facts"]
    frames, shot = window_of(a, idx, pts)
    n = len(frames)
    if n < 4:
        die("the window holds fewer than 4 frames")
    if n > MAX_FRAMES:
        die(f"the window holds {n} frames; measure it in windows of at most {MAX_FRAMES}")
    boxes = [leave_out(s) for s in a.leave_out or []]
    wpts = [pts[f] for f in frames]
    name = a.name or f"camera_{wpts[0]:.2f}_{wpts[-1]:.2f}"
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        die("--name may hold only letters, digits, '_', '.' and '-'")
    if re.fullmatch(r"S\d+", name):
        die(f"--name {name}: camera:{name} is the scan's item for that shot; give another name")
    claim_name(idx, name, "camera")
    tmp = scratch_dir(d, "camera")
    F = C.decode(idx["video"], info, len(pts), [], tmp, window=frames)
    if F.motion is None:
        die(f"decoding the window gave other than its {n} frames")
    mask, active = masks(F.msizes, boxes, wpts)
    if not any(active):
        mask = None  # nothing left out in the window: the whole picture, as the scan measures it
    rows = C.motion(F, wpts, [(0, n - 1)], mask)
    cam = C.shot_camera(rows, 0, n - 1, wpts, info, F, mask)
    aspect = info["width"] / info["height"]
    path = C.chain(rows, 0, n - 1, wpts, aspect)[0]
    shown, roles = sheet_frames(cam, wpts)
    marks = [
        {
            "n": frames[i],
            "t": round(wpts[i], 3),
            "points": [[round(v, 4) for v in C.placed(path[i], x, y, aspect)] for y in MARKS for x in MARKS],
        }
        for i in shown
    ]
    cw, ch, _ = cell_dims(info, None, CELL_LONG)
    cellmap = extract_cells(idx["video"], [frames[i] for i in shown], None, cw, ch, tmp, "cam", info)
    cells = [
        {
            "path": cellmap[frames[i]],
            "lines": [f"{fmt_t(wpts[i])} s #{frames[i]}", roles[i]],
            "shade": [boxes[k]["box"] for k in active[i]],
            "marks": [p for p in mk["points"] if 0 <= p[0] <= 1 and 0 <= p[1] <= 1],
        }
        for i, mk in zip(shown, marks)
    ]
    imgs = compose(cells, cw, ch, 2, os.path.join(d, "look", name), tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    what = "camera (picture outside the boxes)" if mask else "camera (whole picture)"
    words = C.camera_words(cam, what=what)
    window = [round(wpts[0], 3), round(wpts[-1], 3)]
    rec = {
        "kind": "camera",
        "name": name,
        "shot": shot,
        "window": window,
        "fps": round(1 / statistics.median(b - a for a, b in zip(wpts, wpts[1:])), 3),
        "left_out": boxes,
        "camera": cam,
        "marks": marks,
        "images": [{"path": os.path.relpath(im["path"], d), "w": im["w"], "h": im["h"]} for im in imgs],
    }
    write_json(os.path.join(d, "look", name + ".json"), rec, indent=1, ensure_ascii=False)
    iid = "camera:" + name
    ledger.put(d, [ledger.item(iid, "camera", window, f"{name}: {words}", C.camera_values(cam))], ids=[iid])
    record_followup(
        d,
        {"cmd": "camera", "json": f"look/{name}.json", "window": window, "frames": [m["n"] for m in marks],
         "images": rec["images"]},
    )  # fmt: skip
    print_camera(rec, n, words, imgs, d)


def print_camera(rec, n, words, imgs, d):
    w0, w1 = rec["window"]
    left = "; ".join(
        ",".join(f"{v:.2f}" for v in b["box"])
        + (" (all window)" if b["from"] is None else f" ({fmt_t(b['from'])}-{fmt_t(b['to'])} s)")
        for b in rec["left_out"]
    )
    print(
        f"camera {rec['name']}: shot {rec['shot']}, {fmt_t(w0)}-{fmt_t(w1)} s ({n} frames at {rec['fps']:g} fps), "
        + (f"left out {left}" if left else "nothing left out (the whole picture, as the scan measures it)")
    )
    print("  " + words)
    for k, mv in enumerate(rec["camera"].get("moves") or [], 1):
        pic = mv.get("picture")
        if pic:
            print(f"  move {k}: " + ", ".join(
                f"{label} box " + (",".join(f"{v:.2f}" for v in pic["box"][name]) if pic["box"][name] else "none")
                for label, name in (("with the fit", "with"), ("held", "held"), ("neither", "neither"))
            ))  # fmt: skip
        else:
            print(f"  move {k}: not checked ({mv.get('picture_why')})")
    print(
        f"  saved as look/{rec['name']}.json; ledger item camera:{rec['name']}; on each frame shown the boxes left out "
        f"are shaded and a mark sits where the path places each of 25 points of the window's first frame: the marks "
        f"should stay on the same things in the background on every frame shown:"
    )
    report_images(imgs, d, [f"{{words|seen:{view_name(im['path'])}}}" for im in imgs])
