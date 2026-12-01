"""The camera within a shot, measured from the picture's motion: the picture fitted from each frame to the next
(scale, place, turn), with any parts the agent leaves out (boxes, each for a stretch of time) not looked at, the fits
chained into the picture's path, the path cut into moves (push in, pull out, pan, tilt), and the shake around it
measured. The scan fits the whole picture, which is the camera's motion only where the picture is the background;
which part of a picture is the background is the agent's call, so the scan adds evidence instead of a verdict: along
the path, the share of the picture's detail that holds still, that moves with the fit, and that does neither, and
where each lies. The `camera` command measures the same with the parts that are not background left out. Where the
fit explains too little of the picture (its content changes everywhere: motion blur, a graphic animating, light
changing) the stretch is unresolved, with the reason; a short one is measured across, from the frame before it to the
frame after it. The fits themselves are camfit's; the path's states and the picture's evidence along it are
campath's; the shake and a frame-rate cadence are camshake's; the framing at each shot change is framing's.
"""

import math
import os
import statistics

from .camfit import (
    BLOCKS_MIN,
    EDGE_STEP,
    HALVES,
    SPREAD_STEP,
    Picture,
    agreement,
    best_crop,
    center,
    decode,
    edge_points,
    inverse,
    pyramid,
    spread_points,
)
from .campath import (
    CHANNELS,
    EDGE,
    NO_CHECK,
    SMOOTH_S,
    channels,
    compose,
    moved,
    picture,
    picture_checks,
    picture_values,
    picture_words,
    point,
    runs_of,
    steps,
)
from .camshake import shake_of
from .framing import _or, framing, shift_values, zoom_values
from .util import fmt_t

# ----------------------------------------------------------------------------- within a shot
FOLLOWS = 0.6  # agreement from which a frame-to-frame fit follows the picture (over BLOCKS_MIN blocks)
BRIDGE_MAX_S = 1.0  # an unresolved stretch up to this long is measured across, frame before to frame after
MOVE_MIN = 0.02  # a move goes at least this far, at any speed: share of the frame, or log of the scale ...
TURN = MOVE_MIN / 2  # ... one way: it ends where the path comes back from its farthest point by more than half the
# least move, or more than the path's own noise where that is larger (a turn back no larger than the path strays from
# its smoothed course cannot be told from its shake), across, down and in size each on its own ...
HOLD_S = 0.5  # ... or where it makes no progress past the path's own noise for this long
SHAKE = 0.0015  # how far the path strays from its smoothed course (robust spread; share of the frame for the place,
# the scale's log for the size), in either, from which the camera shakes
UNRESOLVED_MOST = 0.5  # with more than this share of a shot unresolved, its steadiness is not measured


# ----------------------------------------------------------------------------- frame to frame
def step(F, i, prev, mask=None):
    """The picture of frame i+1 fitted against frame i, with what mask(i) leaves out of frame i and mask(i+1) of
    frame i+1 not looked at: (state relative to frame i at the motion size, agreement, blocks). Starts from `prev`
    (the step before) and, when that does not follow, from no motion. A fit started from the step before that cannot
    steer (too little of the picture there matches it) measures nothing, so that start is set aside and the step is
    fitted from no motion: taken as it is, the step before would be repeated, and over a flat picture its zoom run on
    frame after frame."""
    sizes = F.msizes
    imgs_a = [F.motion[lv][i] for lv in range(2)]
    imgs_b = [F.motion[lv][i + 1] for lv in range(2)]
    ska, skb = (mask(i), mask(i + 1)) if mask else (None, None)
    anchor = center(sizes[0])
    P = [
        edge_points(imgs_a[lv], sizes[lv][0], sizes[lv][1], lv, anchor, max(1, EDGE_STEP >> lv), ska and ska[lv])
        for lv in range(2)
    ]
    PH = spread_points(imgs_a[:1], sizes[:1], anchor, SPREAD_STEP, ska and ska[0], HALVES)
    W0, H0 = sizes[0]
    home = (1.0, 0.0) + anchor
    best = None
    for start in [prev, home] if prev and prev != home else [home]:
        st, steered = pyramid(imgs_b, sizes, P, start, 1, skb, iters=6)
        if start is prev and not steered:
            continue
        a, nb = agreement(imgs_b[0], W0, H0, PH, st, skb and skb[0])
        if best is None or a > best[1]:
            best = (st, a, nb)
        if a >= FOLLOWS and nb >= BLOCKS_MIN:
            break
    return best


def bridge(F, i, j, mask=None):
    """Frame j fitted against frame i across a stretch the frame-to-frame fit does not follow: at its own size,
    the picture before as a crop of the picture after (it shrank), or the picture after as a crop of the picture
    before (it grew), what either frame's mask leaves out left out of both. (state from i to j at the motion size,
    agreement, blocks)."""
    sizes = F.msizes
    a_imgs = [F.motion[lv][i] for lv in range(2)]
    b_imgs = [F.motion[lv][j] for lv in range(2)]
    sk = [_or(x, y) for x, y in zip(mask(i) or [None] * 2, mask(j) or [None] * 2)] if mask else None
    W0, H0 = sizes[0]
    pa = Picture(a_imgs, sizes, sk, halves=True)
    st = pyramid(b_imgs, sizes, pa.P, (1.0, 0.0) + pa.anchor, 1, sk)[0]
    tries = [(agreement(b_imgs[0], W0, H0, pa.PH, st, sk and sk[0]), st)]
    a, nb, st = best_crop(pa, b_imgs, sk, 0.5)
    tries.append(((a, nb), st))
    pb = Picture(b_imgs, sizes, sk, halves=True)
    a, nb, st = best_crop(pb, a_imgs, sk, 0.5)
    tries.append(((a, nb), inverse(st, pb.anchor)))
    (a, nb), st = max(tries, key=lambda x: x[0][0])
    return st, a, nb


def follows(row):
    """Whether a frame-to-frame row is measured: the fit follows the picture, or it holds a stretch measured
    across."""
    return row is not None and (
        "bridged" in row or (row["agreement"] >= FOLLOWS and row["blocks"] >= BLOCKS_MIN and "inside_bridge" not in row)
    )


def _row(st, ag, nb, anchor, W0, H0):
    s, r, x, y = st
    return {
        "s": s,
        "turn": r,
        "dx": (x - anchor[0]) / W0,
        "dy": (y - anchor[1]) / H0,
        "agreement": round(ag, 3),
        "blocks": nb,
    }


def motion(F, pts, spans, mask=None):
    """Frame-to-frame fits within each shot (`spans`: its first and last frame, as indices of F's frames and
    `pts`): rows[i] for the step from frame i to i+1, None across a shot change. `mask(i)`, when given, is what to
    leave out of frame i ([level 0, level 1] bytes, 1 = left out; None for nothing). Each row: s, turn (radians),
    dx, dy (where the frame's center goes, as shares of the frame's width and height), agreement, blocks; `bridged`
    [i, j] when it holds the stretch from frame i to frame j measured across (the rows inside it then hold
    `inside_bridge`)."""
    N = len(pts)
    rows = [None] * max(0, N - 1)
    if F.motion is None:
        return rows
    W0, H0 = F.msizes[0]
    anchor = center(F.msizes[0])
    for a, b in spans:
        prev = None
        for i in range(a, b):
            st, ag, nb = step(F, i, prev, mask)
            rows[i] = _row(st, ag, nb, anchor, W0, H0)
            prev = st if ag >= FOLLOWS and nb >= BLOCKS_MIN else None
        dt = statistics.median(pts[k + 1] - pts[k] for k in range(a, b)) if b > a else 1 / 30
        i = a
        while i < b:
            if follows(rows[i]):
                i += 1
                continue
            j = i
            while j + 1 < b and not follows(rows[j + 1]):
                j += 1
            # a stretch with a measured step on each side, up to BRIDGE_MAX_S: measured across
            if i > a and j + 1 < b and (j + 1 - i) * dt <= BRIDGE_MAX_S + 1e-6:
                st, ag, nb = bridge(F, i, j + 1, mask)
                if ag >= FOLLOWS and nb >= BLOCKS_MIN:
                    r = _row(st, ag, nb, anchor, W0, H0)
                    r["bridged"] = [i, j + 1]
                    r["steps"] = [rows[k] for k in range(i, j + 1)]
                    rows[i] = r
                    for k in range(i + 1, j + 1):
                        rows[k] = dict(rows[k], inside_bridge=i)
            i = j + 1
    return rows


# ----------------------------------------------------------------------------- a shot's path
def _why(r):
    if r is None:
        return "not fitted"
    if r["blocks"] < BLOCKS_MIN:
        return f"only {r['blocks']} block(s) with detail"
    return f"agreement {r['agreement']:.2f}"


def chain(rows, a, b, pts, aspect):
    """The path of frames a to b from their frame-to-frame rows: path[m] (frame a + m) as compose() gives it;
    known[m] for the step from m to m+1, "step" (fitted; a single step measured across, from the frame before to the
    frame after, is measured as any step is), "across" (inside a longer stretch measured across: only its two ends
    are known, and the path is spread evenly between them) or None (unresolved: the path holds still across it); and
    the unresolved stretches, with why."""
    path = [(1.0, 0.0, 0.0, 0.0)]
    known = []
    unresolved = []
    i = a
    while i < b:
        r = rows[i]
        if r is not None and "bridged" in r and r["bridged"][1] - r["bridged"][0] > 1:
            p, q = r["bridged"]
            end = compose(path[-1], r, aspect)
            start = path[-1]
            for k in range(1, q - p + 1):
                f = k / (q - p)
                path.append(tuple(start[m] + (end[m] - start[m]) * f for m in range(4)))
                known.append("across")
            unresolved.append(
                {
                    "from": round(pts[p], 3),
                    "to": round(pts[q], 3),
                    "why": f"the frame-to-frame fit does not follow the picture ({_why(r['steps'][0])}); measured "
                    f"across, from the frame before to the frame after (agreement {r['agreement']:.2f})",
                    "measured_across": True,
                }
            )
            i = q
            continue
        if follows(r):
            path.append(compose(path[-1], r, aspect))
            known.append("step")
            i += 1
            continue
        j = i
        while j + 1 < b and not follows(rows[j + 1]):
            j += 1
        for _ in range(i, j + 1):
            path.append(path[-1])
            known.append(None)
        unresolved.append(
            {
                "from": round(pts[i], 3),
                "to": round(pts[j + 1], 3),
                "why": f"the fit does not follow the picture ({_why(r)}): its content changes everywhere (motion "
                f"blur, a graphic animating, light changing) or it holds too little detail; the path is held still "
                f"across it",
            }
        )
        i = j + 1
    return path, known, unresolved


def smooth(vals, k):
    """Centered moving average over k values (fewer at the ends)."""
    h = k // 2
    out = []
    for i in range(len(vals)):
        seg = vals[max(0, i - h) : i + h + 1]
        out.append(sum(seg) / len(seg))
    return out


# ----------------------------------------------------------------------------- moves
def pieces(v, near, hold, turn):
    """The values v cut into pieces that each go one way: a piece takes its direction where the values leave its
    start by more than `near`; its farthest point advances while they go on that way, and it ends there once they
    come back from it by more than `turn` (a turn back) or make no progress of more than `near` for `hold` values (a
    hold); the next piece starts there. Returns the pieces' (start, farthest) indices."""
    out, s = [], 0
    while s < len(v) - 1:
        d, f, g, nxt = 0, s, s, None
        for k in range(s + 1, len(v)):
            if d == 0:
                if abs(v[k] - v[s]) > near:
                    d = 1 if v[k] > v[s] else -1
                    f = g = k
                continue
            p, pf = (v[k] - v[s]) * d, (v[f] - v[s]) * d
            if p > pf:
                f, pf = k, p
                if p > (v[g] - v[s]) * d + near:
                    g = k
            if pf - p > turn or k - g >= hold:
                nxt = f
                break
        if d:
            out.append((s, f))
        if nxt is None:
            break
        s = nxt
    return out


def one_way(raw, k, hold):
    """One channel of a stretch of measured steps cut into one-way pieces: smoothed over k values, cut by pieces()
    (the path's own noise, three times the robust spread of the values around their smoothed course and at least a
    tenth of MOVE_MIN, decides where a piece starts, makes progress and holds; a turn back counts past TURN or that
    noise, whichever is larger), each piece timed from the last value still within that noise of its start to the
    first within it of its end, and kept when it goes at least MOVE_MIN over its piece and over those times. Returns
    (first, last) indices."""
    sm = smooth(raw, k)
    noise = 1.4826 * statistics.median(abs(p - q) for p, q in zip(raw, sm))
    near = max(MOVE_MIN / 10, 3 * noise)
    out = []
    for i, j in pieces(sm, near, hold, max(TURN, near)):
        L = raw[j] - raw[i]
        if abs(L) < MOVE_MIN:
            continue
        gone = [(raw[q] - raw[i]) * (1 if L > 0 else -1) for q in range(i, j + 1)]
        st = max(q for q in range(len(gone)) if gone[q] <= near)
        en = min(q for q in range(st, len(gone)) if gone[q] >= abs(L) - near or q == len(gone) - 1)
        if en > st and gone[en] - gone[st] >= MOVE_MIN:  # over its own times, too
            out.append((i + st, i + en))
    return out


def place(path, st, known, zooms, points, k, hold, aspect, runs=None):
    """The place channels (campath.channels(): the frame's content across and down at each step's point, a zoom's own
    point within it, else the frame's center) and their pieces (one_way(), in each stretch of measured steps, or in
    `runs`) that are moves: how far the content at the piece's point moves from where it is in the piece's first frame
    to where it sits in its last (campath.moved()) is at least MOVE_MIN. A piece's point is that of the zooms it goes on
    during when they share one, else the frame's center. Returns (channels, [(channel, first, last path index,
    amount)])."""
    at = [next((points[q] or 0j for q in zooms if q[0] <= m < q[1]), 0j) for m in range(len(st))]
    ch = channels(path, aspect, at)
    out = []
    for r0, r1 in runs or runs_of(known):
        for c in "xy":
            for i, j in one_way(ch[c][r0 : r1 + 1], k, hold):
                i, j = r0 + i, r0 + j
                over = {points[q] for q in zooms if min(j, q[1]) > max(i, q[0])}
                d = moved(st, i, j, (over.pop() or 0j) if len(over) == 1 else 0j)
                v = d.real / aspect if c == "x" else d.imag
                if abs(v) >= MOVE_MIN:
                    out.append((c, i, j, v))
    return ch, out


def measure(path, known, dt, aspect):
    """What the path's moves are measured on: the size channel cut into zoom pieces (one_way()), each with the point it
    grows about (campath.point(): the median of its steps' fixed points), and the place channels and their pieces at
    those points (place()). A pan during part of a zoom gives the steps it covers fixed points of their own, and the
    median breaks down at half the zoom's weight: where the zoom read at the median holds two pieces or more of one axis
    (pans the other way around a pan taken into the point), or leaves MOVE_MIN or more of its own steps outside its
    pieces, the medians of its steps' groups are tried (the steps inside each piece over it, and those in none), each
    said only as campath.point() says it, and one is taken when the zoom read at it holds one piece at most of each axis
    and its stretch of measured steps leaves less outside its pieces, or as much in fewer pieces. Returns (channels,
    place pieces, zoom pieces as (first, last) path indices, their points)."""
    k = max(3, int(round(SMOOTH_S / dt)) | 1)
    hold = max(1, int(round(HOLD_S / dt)))
    z = [math.log(p[0]) for p in path]
    st = steps(path, aspect)
    runs = runs_of(known)
    zooms = [(r0 + i, r0 + j) for r0, r1 in runs for i, j in one_way(z[r0 : r1 + 1], k, hold)]

    def at(q, keep=None):  # the point of the zoom q's measured steps (those in `keep`)
        sub = [st[m] for m in range(*q) if known[m] == "step" and (keep is None or m in keep)]
        return point(sub, aspect, MOVE_MIN, math.exp(z[q[1]] - z[q[0]]))

    def read(q, c):  # the zoom q read at the point c: (what its stretch leaves outside the pieces, the pieces), what
        # the zoom's own steps leave outside them, and whether the pieces hold one at most of each axis over the zoom
        run = next(r for r in runs if r[0] <= q[0] < r[1])
        ch, pcs = place(path, st, known, zooms, {**points, q: c}, k, hold, aspect, [run])
        left = [outside(ch, known, pcs, span) for span in (run, q)]
        left = [sum(o[n] for n in "xy" if o[n] >= MOVE_MIN) for o in left]
        over = [p for p in pcs if p[2] > q[0] and p[1] < q[1]]
        return (left[0], len(pcs)), left[1], len({p[0] for p in over}) == len(over), over

    points = {q: at(q) for q in zooms}
    for q in zooms:
        best, own, one, over = read(q, points[q])
        if one and not own:  # one piece at most of each axis over the zoom, and nothing left: the median holds
            continue
        tried = [points[q]]
        for g in over + [None]:  # each piece's steps, then those of none
            c = at(q, range(g[1], g[2]) if g else {m for m in range(*q) if not any(p[1] <= m < p[2] for p in over)})
            if c not in tried:
                tried.append(c)
                got, _, one, _ = read(q, c)
                if one and got < best:
                    best, points[q] = got, c
    return place(path, st, known, zooms, points, k, hold, aspect) + (zooms, points)


def moves(path, known, pts, a, dt, aspect, measured=None):
    """The path's pieces (measure(), or `measured`, what it gave) joined into moves: two pieces of different channels
    that each make more than half of their change while the other goes on are one move, never two of one channel in a
    move (a piece no other one meets that way is a move of its own). Each piece keeps its own amount and time: a move
    with a size piece is a zoom (its scale, and `about` with `toward` when it has a point), with the shift of the place
    pieces joined to it along their axes ("x", "y" or "xy"); one without is a place move. No move is left out. Each
    move: kind, axes, from and to (its pieces' first start and last end), scale, shift, about and toward, `times` (each
    piece's own, by channel), `at`, its first and last path index, and `pieces` (each piece's path indices, by
    channel)."""
    chans, pcs, zooms, points = measured or measure(path, known, dt, aspect)
    found = [("z", i, j) for i, j in zooms] + [p[:3] for p in pcs]  # (channel, first, last path index)
    amount = {p[:3]: p[3] for p in pcs}

    def made(c, i, j, o0, o1):  # how much the piece (c, i, j) changes from o0 to o1
        v = chans[c]
        lo, hi = max(i, o0), min(j, o1)
        return v[hi] - v[lo] if hi > lo else 0.0

    def most(c, i, j, o0, o1):  # the piece makes more than half of its change from o0 to o1
        return 2 * abs(made(c, i, j, o0, o1)) > abs(made(c, i, j, i, j))

    group = list(range(len(found)))
    has = [{f[0]} for f in found]  # the channels each group holds

    def top(i):
        while group[i] != i:
            i = group[i]
        return i

    for i, (c, a0, a1) in enumerate(found):
        for j, (d, b0, b1) in enumerate(found[:i]):
            o0, o1 = max(a0, b0), min(a1, b1)
            ti, tj = top(i), top(j)
            if ti != tj and not has[ti] & has[tj] and o1 > o0 and most(c, a0, a1, o0, o1) and most(d, b0, b1, o0, o1):
                group[ti] = tj
                has[tj] |= has[ti]
    joined = {}
    for i, f in enumerate(found):
        joined.setdefault(top(i), []).append(f)
    out = []
    for parts in joined.values():
        by = {c: (i, j) for c, i, j in parts}  # one piece of each channel: joins never put two in a move
        m0, m1 = min(i for i, _ in by.values()), max(j for _, j in by.values())
        axes = "".join(c for c in "xy" if c in by)
        mv = {"kind": "zoom" if "z" in by else "place", **({"axes": axes} if axes else {})}
        mv.update({"from": round(pts[a + m0], 3), "to": round(pts[a + m1], 3)})
        mv["scale"] = round(math.exp(chans["z"][by["z"][1]] - chans["z"][by["z"][0]]), 3) if "z" in by else 1.0
        mv["shift"] = [round(amount[(c,) + by[c]], 4) if c in by else 0.0 for c in "xy"]
        c = points.get(by.get("z"))
        if c is not None:  # the zoom's own point, where its scale grows from
            mv["about"] = [round(0.5 + c.real / aspect, 3), round(0.5 + c.imag, 3)]
            mv["toward"] = True
        mv["times"] = {c: [round(pts[a + by[c][0]], 3), round(pts[a + by[c][1]], 3)] for c in "zxy" if c in by}
        mv["at"] = [m0, m1]
        mv["pieces"] = by
        if any(known[x] != "step" for x in range(m0, m1)):
            mv["partly_across"] = True
        out.append(mv)
    return sorted(out, key=lambda mv: (mv["from"], mv["kind"], mv.get("axes", "")))


def outside(ch, known, pieces, span=None):
    """How far the path goes outside its pieces on each channel (channels()): the measured steps (of the path indices
    `span`, by default all) that no piece of that channel ((channel, first, last path index, ...)) covers, added up in
    order, and the range they span; the place as a share of the frame, the size as the scale's log. A change no move
    accounts for (one the cutting does not find, or the stretches between moves) shows here. {x, y, size}."""
    out = {}
    for c, name in zip(CHANNELS, ("x", "y", "size")):
        cov = {m for p in pieces if p[0] == c for m in range(p[1], p[2])}
        acc = lo = hi = 0.0
        for i in range(*(span or (0, len(known)))):
            if known[i] and i not in cov:
                acc += ch[c][i + 1] - ch[c][i]
                lo, hi = min(lo, acc), max(hi, acc)
        out[name] = round(hi - lo, 4)
    return out


# ----------------------------------------------------------------------------- a shot's camera
def shot_camera(rows, a, b, pts, info, F, mask=None):
    """One shot's camera (frames a to b) from the frame-to-frame rows: its path, moves, how far the path goes outside
    them, shake and unresolved stretches, and the picture's evidence along the path (picture()), for the shot and for
    each move; `mask` as motion() takes it, the parts it leaves out not looked at. Steadiness from the path alone:
    locked with no move and the path staying within MOVE_MIN, handheld with either shake at SHAKE or more, else
    smooth; not measured with more than UNRESOLVED_MOST of the shot unresolved or too few fitted frames in a row.
    Returns (the record, the path: None when not measured)."""
    aspect = info["width"] / info["height"]
    if b - a < 3:  # a path needs four frames to tell its course from its shake
        n = b - a + 1
        return {"measured": False, "why": f"too short to measure: it holds {n} frame{'s' * (n > 1)}", "frames": n}, None
    dt = statistics.median(pts[k + 1] - pts[k] for k in range(a, b))
    path, known, unresolved = chain(rows, a, b, pts, aspect)
    measured = sum(1 for k in known if k)
    rec = {"measured": True, "unresolved": unresolved}
    if measured < 2:
        return dict(rec, measured=False, why="the fit follows the picture nowhere in the shot"), None
    got = measure(path, known, dt, aspect)
    ch = got[0]
    rec["scale"] = round(path[-1][0], 3)
    rec["turn"] = round(math.degrees(path[-1][1]), 2)
    rec["moves"] = moves(path, known, pts, a, dt, aspect, got)
    rec["outside"] = outside(ch, known, got[1] + [("z",) + q for q in got[2]])
    rec["shake"], rec["cadence"] = shake_of(ch, known, dt)
    W0, H0 = F.msizes[0]
    checks = picture_checks(F, a, path, known, aspect, dt, mask)
    for x in [rec] + rec["moves"]:
        x.pop("pieces", None)
        m0, m1 = x.pop("at", (0, len(path) - 1))
        x["picture"] = picture(checks, m0, m1, W0, H0)
        if x["picture"] is None:
            x["picture_why"] = NO_CHECK
    rec["unresolved_share"] = round(1 - measured / len(known), 2)
    shake = rec["shake"]
    if rec["unresolved_share"] > UNRESOLVED_MOST or shake["place"] is None:
        rec["steady"] = None
    elif max(shake["place"], shake["scale"]) >= SHAKE:
        rec["steady"] = "handheld"
    elif not rec["moves"] and max(rec["outside"].values()) <= MOVE_MIN:
        rec["steady"] = "locked"
    else:
        rec["steady"] = "smooth"
    return rec, path


# ----------------------------------------------------------------------------- in words
def piece_words(mv, c):
    """A move's piece of one channel in words: a push in or pull out (how many times larger or smaller, toward the
    point it grows about where it has one), or the camera's pan or tilt (the picture moves the other way; how much of
    the frame)."""
    if c == "z":
        s = mv["scale"]
        out = f"{'push in' if s > 1 else 'pull out'} {max(s, 1 / s):.2f}x"
        return out + (f" toward {mv['about'][0]:.2f},{mv['about'][1]:.2f}" if mv.get("toward") else "")
    v = mv["shift"]["xy".index(c)]
    return (
        f"pan {'right' if v < 0 else 'left'} {abs(v):.2f}"
        if c == "x"
        else f"tilt {'up' if v > 0 else 'down'} {abs(v):.2f}"
    )


def move_words(mv):
    """One move in words: each of its pieces (a push in or pull out toward its point, a pan, a tilt) with its own
    amount, and its own time where the pieces' times differ."""
    times = mv.get("times") or {c: [mv["from"], mv["to"]] for c in "z" * (mv["kind"] == "zoom") + mv.get("axes", "")}
    if len({tuple(t) for t in times.values()}) == 1:
        out = " and ".join(piece_words(mv, c) for c in times) + f" {fmt_t(mv['from'])}-{fmt_t(mv['to'])} s"
    else:
        out = " and ".join(f"{piece_words(mv, c)} {fmt_t(t0)}-{fmt_t(t1)} s" for c, (t0, t1) in times.items())
    if mv.get("partly_across"):
        out += " (partly measured end to end across an unresolved stretch)"
    return out


def move_size(mv):
    """How far a move moves the frame's content: its pan and tilt (shares of the frame) and its size change as how
    far it moves the frame's edges (EDGE times the scale's log), taken together."""
    dx, dy = (v if c in mv.get("axes", "") else 0.0 for v, c in zip(mv["shift"], "xy"))
    return math.sqrt(dx * dx + dy * dy + (EDGE * math.log(mv["scale"])) ** 2)


def shake_words(cam):
    sh, cad = cam["shake"], cam.get("cadence")
    out = f"shake {sh['place']:.4f} place, {sh['scale']:.4f} size"
    if cad:
        # a step that does not move the picture at all is a frame shown twice
        step = "a frame shown twice" if cad["ratio"] < 0.005 else f"a step {cad['ratio']:.2f}x the others"
        out += f"; frame-rate cadence: every {cad['period_s']:.3f} s {step}, {cad['steps']} of {cad['measured']} steps"
    return out


def outside_words(cam):
    """How far the path goes outside its moves, on each channel where that passes MOVE_MIN."""
    far = [(name, v) for name, v in cam["outside"].items() if v > MOVE_MIN]
    return "outside the moves the path ranges " + ", ".join(f"{n} {v:.4f}" for n, v in far) if far else ""


def camera_words(cam, most=None, what="camera (whole picture)"):
    """A shot's camera in a few words (the SHOTS line, a ledger item's summary): `what` was measured, its
    steadiness with both shakes, the moves in time order (the `most` largest), each with the shares of the
    picture's detail that move with the fit and that hold still while it moves, the picture's shares over the shot,
    how far the path goes outside the moves, the unresolved stretches."""
    if not cam or not cam.get("measured"):
        return f"{what} not measured" + (f": {cam['why']}" if cam and cam.get("why") else "")
    st = cam.get("steady")
    if st is None:
        why = (
            f"{cam['unresolved_share']:.2f} of the shot is unresolved"
            if cam["unresolved_share"] > UNRESOLVED_MOST
            else "too few fitted frames in a row to tell shake from moves"
        )
        head = f"steadiness not measured ({why})"
    else:
        head = f"{st} ({shake_words(cam)})"
    shown = cam["moves"]
    if most is not None and len(shown) > most:
        keep = set(id(mv) for mv in sorted(shown, key=move_size, reverse=True)[:most])
        shown = [mv for mv in shown if id(mv) in keep]
    parts = [head]
    for mv in shown:
        pic = mv.get("picture")
        ev = f"with the fit {pic['with']:.2f}, held {pic['held']:.2f}" if pic else "not checked"
        parts.append(f"{move_words(mv)} ({ev})")
    if len(shown) < len(cam["moves"]):
        parts.append("smaller moves in index.json")
    if outside_words(cam):
        parts.append(outside_words(cam))
    if cam.get("picture"):
        parts.append("picture " + picture_words(cam["picture"]))
    if cam["unresolved"]:
        parts.append(
            "unresolved "
            + ", ".join(
                f"{fmt_t(u['from'])}-{fmt_t(u['to'])} s" + (" (measured across)" if u.get("measured_across") else "")
                for u in cam["unresolved"]
            )
        )
    return f"{what} " + "; ".join(parts)


# ----------------------------------------------------------------------------- the scan's camera
def shot_spans(events, shots):
    """Each shot's first clean frame (after a gradual change's own frames) and last frame, and for each shot
    change (by its event's first frame) the frame before it and the shot's first clean frame."""
    cuts = {e["frame"]: e for e in events if e["kind"] == "cut"}
    spans, pairs = [], {}
    for sh in shots:
        s, e = sh["frames"]
        ce = cuts.get(s) if s > 0 else None
        first = min(e, ce["span_frames"][1] + 1) if ce and ce["onset"] == "gradual" else s
        spans.append((first, e))
        if ce and ce["span_frames"][0] >= 1:
            pairs[s] = (ce["span_frames"][0] - 1, first)
    return spans, pairs


def measure_camera(video, info, pts, events, shots, tmp):
    """The camera for a scan: {shot change's first frame: framing record} and a camera record per shot."""
    os.makedirs(tmp, exist_ok=True)
    spans, pairs = shot_spans(events, shots)
    F = decode(video, info, len(pts), [f for p in pairs.values() for f in p], tmp)
    framings = {}
    for s, (b, a) in pairs.items():
        if b in F.cut and a in F.cut:
            framings[s] = framing(F.cut[b], F.cut[a], F.csizes)
        else:
            framings[s] = {"same_framing": None, "why": "the frames either side were not decoded"}
    if F.motion is None:
        why = "decoding every frame for the camera gave a different frame count than the scan"
        return framings, [{"measured": False, "why": why} for _ in shots]
    rows = motion(F, pts, spans)
    return framings, [shot_camera(rows, a, b, pts, info, F)[0] for a, b in spans]


def camera_values(cam):
    """A shot's camera as (kind, name, value), for its ledger item, each amount with its direction: over the
    shot, the scale (over 1: larger) and the push in or pull out it makes (zoom_values); how far the path goes outside
    the moves on each channel, both shakes, the share unresolved when the steadiness is not measured for it, a
    frame-rate cadence's period, ratio, counts and chance, the picture's shares and boxes; each move's times, its scale,
    the point it grows about, its shift along its axes, signed (right and down positive) and named the camera's way
    (shift_values), and the shares that move with the fit and that hold still while it moves; each unresolved
    stretch's times. Every number camera_words prints is one of them."""
    if not cam or not cam.get("measured"):
        return [("count", "frames", cam["frames"])] if cam and "frames" in cam else []
    out = zoom_values("", cam["scale"], ("pushed in over the shot", "pulled out over the shot"))
    out += [
        ("share", "outside the moves x", cam["outside"]["x"]),
        ("share", "outside the moves y", cam["outside"]["y"]),
        ("share", "outside the moves size (log)", cam["outside"]["size"]),
        ("share", "shake (place)", cam["shake"]["place"]),
        ("share", "shake (size)", cam["shake"]["scale"]),
    ]
    if cam.get("steady") is None and cam["unresolved_share"] > UNRESOLVED_MOST:
        out.append(("share", "unresolved share", cam["unresolved_share"]))
    cad = cam.get("cadence")
    if cad:
        out += [
            ("time", "cadence period", cad["period_s"]),
            ("scale", "cadence: its step against the others", cad["ratio"]),
            ("count", "cadence steps", cad["steps"]),
            ("count", "steps measured", cad["measured"]),
            ("share", "cadence chance", cad["chance"]),
        ]
    if cam.get("picture"):
        out += picture_values(cam["picture"])
    for k, mv in enumerate(cam["moves"], 1):
        out += [("time", f"move {k} from", mv["from"]), ("time", f"move {k} to", mv["to"])]
        if mv["kind"] == "zoom":
            out += zoom_values(f"move {k} ", mv["scale"])
            if mv.get("toward"):
                out += [
                    ("share", f"move {k} toward x", mv["about"][0]),
                    ("share", f"move {k} toward y", mv["about"][1]),
                ]
        if mv.get("axes"):
            out += shift_values(f"move {k} ", *mv["shift"], axes=mv["axes"])
        times = mv.get("times") or {}
        if len({tuple(t) for t in times.values()}) > 1:  # each piece's own time, as the words give it
            for c, (t0, t1) in times.items():
                name = " ".join(piece_words(mv, c).split()[:2])  # push in, pull out, pan right, tilt up ...
                out += [("time", f"move {k} {name} from", t0), ("time", f"move {k} {name} to", t1)]
        if mv.get("picture"):
            out += [
                ("share", f"move {k} with the fit", mv["picture"]["with"]),
                ("share", f"move {k} held", mv["picture"]["held"]),
            ]
    for k, u in enumerate(cam["unresolved"], 1):
        out += [("time", f"unresolved {k} from", u["from"]), ("time", f"unresolved {k} to", u["to"])]
    return out
