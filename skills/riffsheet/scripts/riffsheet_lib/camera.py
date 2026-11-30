"""The camera within a shot, measured from the picture's motion: the picture fitted from each frame to the next
(scale, place, turn), with any parts the agent leaves out (boxes, each for a stretch of time) not looked at, the fits
chained into the picture's path, the path cut into moves (push in, pull out, pan, tilt), and the shake around it
measured. The scan fits the whole picture, which is the camera's motion only where the picture is the background;
which part of a picture is the background is the agent's call, so the scan adds evidence instead of a verdict: along
the path, the share of the picture's detail that holds still, that moves with the fit, and that does neither, and
where each lies. The `camera` command measures the same with the parts that are not background left out. Where the
fit explains too little of the picture (its content changes everywhere: motion blur, a graphic animating, light
changing) the stretch is unresolved, with the reason; a short one is measured across, from the frame before it to the
frame after it. The fits themselves are camfit's; the framing at each shot change is framing's.
"""

import math
import os
import statistics

from .camfit import (
    BLOCKS,
    BLOCKS_LONG,
    BLOCKS_MIN,
    EDGE_STEP,
    SPREAD_STEP,
    Picture,
    agreement,
    best_crop,
    block_sims,
    center,
    decode,
    edge_points,
    inverse,
    pyramid,
    spread_points,
)
from .framing import framing, shift_values, zoom_values
from .util import fmt_t

# ----------------------------------------------------------------------------- within a shot
FOLLOWS = 0.6  # agreement from which a frame-to-frame fit follows the picture (over BLOCKS_MIN blocks)
LEFT_OUT_BLOCKS = (8, 12)  # the blocks along the short and the long side when parts are left out: a strip of the
# picture between the boxes then still holds blocks of its own (a ceiling strip above a person: 6 blocks of a 4 x 6
# grid, 16 of an 8 x 12 one); the path is the same on either grid
BRIDGE_MAX_S = 1.0  # an unresolved stretch up to this long is measured across, frame before to frame after
SMOOTH_S = 0.25  # the path is smoothed over this long to find where it turns back and to tell shake from moves
MOVE_MIN = 0.02  # a move goes at least this far, at any speed: share of the frame, or log of the scale ...
TURN = MOVE_MIN / 2  # ... one way: it ends where the path comes back from its farthest point by more than half the
# least move, or more than the path's own noise where that is larger (a turn back no larger than the path strays from
# its smoothed course cannot be told from its shake), across, down and in size each on its own ...
HOLD_S = 0.5  # ... or where it makes no progress past the path's own noise for this long
SHAKE = 0.0015  # how far the path strays from its smoothed course (robust spread; share of the frame for the place,
# the scale's log for the size), in either, from which the camera shakes
EDGE = 0.5  # a change of the scale's log by z moves the frame's edges by z / 2 of the frame: the size's step is
# weighed against the place's by it where the two are taken together
UNRESOLVED_MOST = 0.5  # with more than this share of a shot unresolved, its steadiness is not measured
# a frame-rate cadence: a picture made at one frame rate and shown at another moves on unevenly but regularly, one
# step in each period longer or shorter than the others (a frame left out, or shown twice), the period a whole number
# of frames or between two (the two rates in no whole ratio). Each step is compared with the typical step around it
# (the median of the 9 around it) where that moves the picture MEASURABLE_STEP or more (share of the frame), and a
# period and a phase are looked for whose steps stand apart from the others in size
MEASURABLE_STEP = 0.001
CADENCE_PERIODS = (2.0, 6.0)  # the periods looked for, in frames: the common changes of rate repeat every 2 frames
# (30 shown at 60) to every 6 (25 shown at 30)
CADENCE_DRIFT = 1.0  # periods are tried so close together that, over the shot's steps, the frames they pick drift
# by at most this many frames from one period to the next
CADENCE_CHANCE = 0.001  # a cadence is found when steps that run in no order would stand apart as far, at some period
# and phase tried, at most this likely (each period and phase tried counted: a bound)
# the picture's evidence along the path: which part holds still, which moves with the fit, which does neither
CELL_PX = 8  # cells of a frame this many pixels across (at CAM_PX) are compared, small enough that most cells show
# either the background or what moves in front of it, ...
CELL_STEP = 2  # ... on pixels this far apart
CELL_MATCH = 0.9  # a cell is where it was (or where the path moved it) when it matches there this well ...
CELL_BETTER = 0.1  # ... and this much better than at the other place
SEPARATE_PX = 2.0  # a check runs from a frame to the first frame the path moves the frame's corners this many pixels,
# and each cell is told at the first frame the path moves it this far: where it was and where the path moved it are
# then this far apart
CHECK_EVERY_S = 0.25  # checks start at most this often
CELL_WITHIN_S = 3.0  # a cell the path moves less than SEPARATE_PX is told, within this long of its check's start (and
# no sooner than the check's end), at the frame the path moves it farthest: long enough for a still camera's slow
# drift to set it apart (on 21 real clips the shares are those of no limit to within 0.02; at 1 s, still shots lose
# up to 0.07 of their held share)


# ----------------------------------------------------------------------------- frame to frame
def _union(a, b):
    """Two masks ([level 0, level 1] bytes, 1 = left out, or None) as one."""
    if a is None or b is None:
        return a or b
    return [bytes(x | y for x, y in zip(p, q)) for p, q in zip(a, b)]


def step(F, i, prev, mask=None, blocks=(BLOCKS, BLOCKS_LONG)):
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
    PH = spread_points(imgs_a[:1], sizes[:1], anchor, SPREAD_STEP, ska and ska[0], blocks)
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


def bridge(F, i, j, mask=None, blocks=(BLOCKS, BLOCKS_LONG)):
    """Frame j fitted against frame i across a stretch the frame-to-frame fit does not follow: at its own size,
    the picture before as a crop of the picture after (it shrank), or the picture after as a crop of the picture
    before (it grew), what either frame's mask leaves out left out of both. (state from i to j at the motion size,
    agreement, blocks)."""
    sizes = F.msizes
    a_imgs = [F.motion[lv][i] for lv in range(2)]
    b_imgs = [F.motion[lv][j] for lv in range(2)]
    sk = _union(mask(i), mask(j)) if mask else None
    W0, H0 = sizes[0]
    pa = Picture(a_imgs, sizes, sk, blocks=blocks)
    st = pyramid(b_imgs, sizes, pa.P, (1.0, 0.0) + pa.anchor, 1, sk)[0]
    tries = [(agreement(b_imgs[0], W0, H0, pa.PH, st, sk and sk[0]), st)]
    a, nb, st = best_crop(pa, b_imgs, sk, 0.5)
    tries.append(((a, nb), st))
    pb = Picture(b_imgs, sizes, sk, blocks=blocks)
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
    leave out of frame i ([level 0, level 1] bytes, 1 = left out; None for nothing), and the agreement is then taken
    on LEFT_OUT_BLOCKS. Each row: s, turn (radians), dx, dy (where the frame's center goes, as shares of the frame's
    width and height), agreement, blocks; `bridged` [i, j] when it holds the stretch from frame i to frame j measured
    across (the rows inside it then hold `inside_bridge`)."""
    N = len(pts)
    rows = [None] * max(0, N - 1)
    if F.motion is None:
        return rows
    blocks = (BLOCKS, BLOCKS_LONG) if mask is None else LEFT_OUT_BLOCKS
    W0, H0 = F.msizes[0]
    anchor = center(F.msizes[0])
    for a, b in spans:
        prev = None
        for i in range(a, b):
            st, ag, nb = step(F, i, prev, mask, blocks)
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
                st, ag, nb = bridge(F, i, j + 1, mask, blocks)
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
def compose(path, row, aspect):
    """The path one step on: path = (S, turn, X, Y) says how large and turned the shot's first picture is shown
    and where its center lies (shares of the frame from the frame's center); `row` maps the frame before's
    points to the frame after's (aspect = width / height, to turn in true proportions)."""
    S, R, X, Y = path
    s, r = row["s"], row["turn"]
    c, sn = s * math.cos(r), s * math.sin(r)
    xp = X * aspect
    return S * s, R + r, (c * xp - sn * Y) / aspect + row["dx"], sn * xp + c * Y + row["dy"]


def relative(p, q, aspect):
    """The path state q as seen from the path state p: how the picture at p's frame is shown at q's (scale, turn,
    and where its center goes, shares of the frame)."""
    S0, R0, X0, Y0 = p
    S1, R1, X1, Y1 = q
    s, r = S1 / S0, R1 - R0
    c, sn = s * math.cos(r), s * math.sin(r)
    x0 = X0 * aspect
    return s, r, (X1 * aspect - (c * x0 - sn * Y0)) / aspect, Y1 - (sn * x0 + c * Y0)


def _reach(p, aspect):
    """How far (in frame heights) a path state moves the frame's corners at most."""
    S, R, X, Y = p
    c, sn = S * math.cos(R), S * math.sin(R)
    return max(
        math.hypot(c * u - sn * v + X * aspect - u, sn * u + c * v + Y - v)
        for u in (-aspect / 2, aspect / 2)
        for v in (-0.5, 0.5)
    )


def placed(p, x, y, aspect):
    """Where the path state p shows the point x, y of the shot's first picture (shares of the frame)."""
    S, R, X, Y = p
    c, sn = S * math.cos(R), S * math.sin(R)
    u, v = (x - 0.5) * aspect, y - 0.5
    return 0.5 + (c * u - sn * v + X * aspect) / aspect, 0.5 + sn * u + c * v + Y


def _why(r):
    if r is None:
        return "not fitted"
    if r["blocks"] < BLOCKS_MIN:
        return f"only {r['blocks']} block(s) with detail"
    return f"agreement {r['agreement']:.2f}"


def chain(rows, a, b, pts, aspect):
    """The path of frames a to b from their frame-to-frame rows: path[m] (frame a + m) as compose() gives it;
    known[m] for the step from m to m+1, "step" (fitted), "across" (inside a stretch measured across: only its two
    ends are known, and the path is spread evenly between them) or None (unresolved: the path holds still across
    it); and the unresolved stretches, with why."""
    path = [(1.0, 0.0, 0.0, 0.0)]
    known = []
    unresolved = []
    i = a
    while i < b:
        r = rows[i]
        if r is not None and "bridged" in r:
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


def runs_of(known, which=bool):
    """The stretches of steps `which` accepts: (r0, r1), path indices, steps r0 .. r1-1."""
    out, s = [], None
    for m in range(len(known) + 1):
        if m < len(known) and which(known[m]):
            s = m if s is None else s
        elif s is not None:
            out.append((s, m))
            s = None
    return out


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


CHANNELS = ("x", "y", "z")  # the path's place across (a share of the width), down (of the height), size (scale's log)


def channel(path, c):
    return [p[2] for p in path] if c == "x" else [p[3] for p in path] if c == "y" else [math.log(p[0]) for p in path]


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


def moves(path, known, pts, a, dt, aspect):
    """The path cut into moves, in each stretch of measured steps: each channel (the picture's place across and down,
    its size) cut into one-way pieces on its own (one_way(): ended by a turn back or a hold of HOLD_S), then one rule
    for pieces of different channels: two that each make more than half of their change while the other goes on are
    one move over both (its time from the first one's start to the last one's end); a piece no other one meets that
    way is a move of its own. A move with a size piece is a zoom (with the axes of the place pieces joined to it),
    one without is a place move of its axes ("x", "y" or "xy"). No move is left out. Each move: kind, axes, when, how
    it changes the picture (change()), and `at`, its first and last path index."""
    k = max(3, int(round(SMOOTH_S / dt)) | 1)
    hold = max(1, int(round(HOLD_S / dt)))
    chans = {c: channel(path, c) for c in CHANNELS}
    found = []  # (channel, first, last path index)
    for r0, r1 in runs_of(known):
        for c in CHANNELS:
            found += [(c, r0 + i, r0 + j) for i, j in one_way(chans[c][r0 : r1 + 1], k, hold)]

    def most(c, m0, m1, o0, o1):  # the piece makes more than half of its change from o0 to o1
        v = chans[c]
        return 2 * abs(v[o1] - v[o0]) > abs(v[m1] - v[m0])

    group = list(range(len(found)))

    def top(i):
        while group[i] != i:
            i = group[i]
        return i

    for i, (c, a0, a1) in enumerate(found):
        for j, (d, b0, b1) in enumerate(found[:i]):
            o0, o1 = max(a0, b0), min(a1, b1)
            if c != d and o1 > o0 and most(c, a0, a1, o0, o1) and most(d, b0, b1, o0, o1):
                group[top(i)] = top(j)
    joined = {}
    for i, f in enumerate(found):
        joined.setdefault(top(i), []).append(f)
    out = []
    for parts in joined.values():
        cs = {c for c, _, _ in parts}
        m0, m1 = min(p[1] for p in parts), max(p[2] for p in parts)
        axes = "".join(c for c in "xy" if c in cs)
        mv = {"kind": "zoom" if "z" in cs else "place", **({"axes": axes} if axes else {})}
        mv.update({"from": round(pts[a + m0], 3), "to": round(pts[a + m1], 3)})
        mv.update(change(path[m0], path[m1], aspect))
        mv["at"] = [m0, m1]
        if any(known[x] != "step" for x in range(m0, m1)):
            mv["partly_across"] = True
        out.append(mv)
    return sorted(out, key=lambda mv: (mv["from"], mv["kind"], mv.get("axes", "")))


def outside(path, known, mvs):
    """How far the path goes outside its listed moves on each channel: the measured steps that no move covers on
    that channel (a zoom covers the size and the axes joined to it, a place move its axes), added up in order, and
    the range they span; the place as a share of the frame, the size as the scale's log. A change no move accounts
    for (one the cutting does not find, or the stretches between moves) shows here. {x, y, size}."""
    out = {}
    for c, name in zip(CHANNELS, ("x", "y", "size")):
        v = channel(path, c)
        cov = set()
        for mv in mvs:
            if c in mv.get("axes", "") or (c == "z" and mv["kind"] == "zoom"):
                cov.update(range(*mv["at"]))
        acc = lo = hi = 0.0
        for i in range(len(path) - 1):
            if known[i] and i not in cov:
                acc += v[i + 1] - v[i]
                lo, hi = min(lo, acc), max(hi, acc)
        out[name] = round(hi - lo, 4)
    return out


def change(p0, p1, aspect):
    """How the picture changes from path state p0 to p1: its scale, the shift of what was at the frame's center
    (shares of the frame's width and height, right and down positive), and the point it grows or shrinks about
    (shares of the frame from its top left) when it changes size."""
    s, r = p1[0] / p0[0], p1[1] - p0[1]
    out = {"scale": round(s, 3), "shift": [round(p1[2] - p0[2], 4), round(p1[3] - p0[3], 4)]}
    if abs(math.log(s)) >= MOVE_MIN:
        # the point the step keeps in place (in heights from the frame's center): p1 = A p0 + t
        c, sn = s * math.cos(r), s * math.sin(r)
        x0, x1 = p0[2] * aspect, p1[2] * aspect
        tx, ty = x1 - (c * x0 - sn * p0[3]), p1[3] - (sn * x0 + c * p0[3])
        det = (1 - c) ** 2 + sn**2
        if det > 1e-9:
            fx = ((1 - c) * tx - sn * ty) / det
            fy = (sn * tx + (1 - c) * ty) / det
            out["about"] = [round(0.5 + fx / aspect, 3), round(0.5 + fy, 3)]
    return out


def _about_inside(mv):
    ab = mv.get("about")
    return bool(ab) and all(0.0 <= v <= 1.0 for v in ab)


# ----------------------------------------------------------------------------- shake
def _quad_dev(t, v, m, h):
    """How far v[m] lies from the quadratic in t fitted (least squares) to v[m-h .. m+h] (with t evenly spaced,
    Savitzky-Golay's center weights), or None where the times do not fix a quadratic."""
    S = [0.0] * 5
    B = [0.0] * 3
    for k in range(m - h, m + h + 1):
        x, q = t[k] - t[m], 1.0
        for e in range(5):
            S[e] += q
            if e < 3:
                B[e] += q * v[k]
            q *= x

    def det(a, b, c):  # of the 3 x 3 matrix with columns a, b, c
        x = a[0] * (b[1] * c[2] - b[2] * c[1]) - b[0] * (a[1] * c[2] - a[2] * c[1])
        return x + c[0] * (a[1] * b[2] - a[2] * b[1])

    D = det(S[0:3], S[1:4], S[2:5])
    if abs(D) <= 1e-9 * S[0] * S[2] * S[4]:
        return None
    return v[m] - det(B, S[1:4], S[2:5]) / D


def wobble(chans, t, m, h):
    """How far the path (X, Y, log of the scale) at m strays from its smooth course: the quadratic in time fitted over
    m-h .. m+h in each. Returns the deviations (x, y, log of the scale), or None."""
    out = [_quad_dev(t, v, m, h) for v in chans]
    return None if None in out else out


def step_ratios(path, r0, r1):
    """Each step of a run of fitted steps (path r0 .. r1) against the typical step around it (the median of the 9
    steps around it, across, down and EDGE times the scale's log, each on its own): {step: the step's length along
    the typical step, in typical steps}, for the steps whose typical step moves the picture MEASURABLE_STEP or more."""
    V = [
        (path[i + 1][2] - path[i][2], path[i + 1][3] - path[i][3], EDGE * math.log(path[i + 1][0] / path[i][0]))
        for i in range(r0, r1)
    ]
    out = {}
    for k in range(len(V)):
        typ = [statistics.median(c) for c in zip(*V[max(0, k - 4) : k + 5])]
        LL = sum(c * c for c in typ)
        if LL >= MEASURABLE_STEP**2:
            out[r0 + k] = sum(x * t for x, t in zip(V[k], typ)) / LL
    return out


def _ranks(vals):
    """Each value's rank among them, from 1, ties sharing their mean rank."""
    order = sorted(range(len(vals)), key=lambda k: vals[k])
    rank = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        for q in range(i, j + 1):
            rank[order[q]] = (i + j) / 2 + 1
        i = j + 1
    return rank


def cadence(path, runs):
    """A frame-rate cadence in the runs of fitted steps: a picture made at one frame rate and shown at another moves
    on unevenly but regularly, one step in each period (a whole or a broken number of frames) longer or shorter than
    the others. Of the measurable steps (step_ratios), for each period P from CADENCE_PERIODS (tried so close that
    the steps picked drift by at most CADENCE_DRIFT frames over the span from one to the next) and each phase: the
    steps within a frame of the phase in each period, against the others, by the rank-sum test (Mann-Whitney's z).
    The period and phase whose steps stand apart most are the cadence when the chance of standing apart as far is
    at most CADENCE_CHANCE: twice the normal tail at that z for each period and phase tried (a bound: the tries
    overlap). Returns {period (frames), ratio (the median of its steps against the others'), steps (how many of them
    are measured), measured (steps measured), chance} with `phase` and `pick` (whether a path index is one of its
    steps), or None."""
    ratios = {}
    for r0, r1 in runs:
        ratios.update(step_ratios(path, r0, r1))
    keys = sorted(ratios)
    n = len(keys)
    if n < 4:
        return None
    vals = [ratios[i] for i in keys]
    rank = _ranks(vals)
    span = keys[-1] - keys[0] + 1
    best, tried, P = None, 0, CADENCE_PERIODS[0]
    while P <= CADENCE_PERIODS[1] + 1e-9:
        pos = sorted(((i - keys[0]) % P, r) for i, r in zip(keys, rank))
        xs = [x for x, _ in pos] + [x + P for x, _ in pos]
        cum = [0.0]
        for _, r in pos + pos:
            cum.append(cum[-1] + r)
        hi = 0
        for lo in range(n):
            if lo and xs[lo] - xs[lo - 1] < 1e-9:
                continue  # the steps at one phase are picked together
            hi = max(hi, lo)
            while hi < lo + n and xs[hi] < xs[lo] + 1 - 1e-9:
                hi += 1
            n1 = hi - lo
            if n1 < 2 or n - n1 < 2:
                continue
            tried += 1
            z = (cum[hi] - cum[lo] - n1 * (n1 + 1) / 2 - n1 * (n - n1) / 2) / math.sqrt(n1 * (n - n1) * (n + 1) / 12)
            if best is None or abs(z) > abs(best[0]):
                best = (z, P, (keys[0] + xs[lo]) % P)
        P += CADENCE_DRIFT * P / span
    if best is None:
        return None
    z, P, phase = best
    chance = min(1.0, 2 * tried * (1 - statistics.NormalDist().cdf(abs(z))))
    if chance > CADENCE_CHANCE:
        return None

    def pick(i):
        return (i - phase) % P < 1 - 1e-9

    odd = [v for i, v in zip(keys, vals) if pick(i)]
    rest = [v for i, v in zip(keys, vals) if not pick(i)]
    return {
        "period": round(P, 3),
        "ratio": round(max(0.0, statistics.median(odd) / statistics.median(rest)), 2),
        "steps": len(odd),
        "measured": n,
        "chance": float(f"{chance:.2g}"),
        "phase": phase,
        "pick": pick,
    }


def shake_of(path, known, dt):
    """How far the path strays from its smooth course (a quadratic in time fitted over SMOOTH_S around each frame,
    which follows a move's easing), only where every step around the frame is fitted, as a robust spread (1.4826 x
    the median deviation, so a short burst such as a whip or the start of a fast zoom does not count): the place (a
    share of the frame) and the size (the scale's log). Each step takes a frame's time, but under a measured
    frame-rate cadence (cadence()) the cadence's steps take its ratio of one (the time the picture moved on in them);
    nowhere else is any unevenness allowed for. Returns (shake, cadence, with its period also in seconds)."""
    runs = runs_of(known, lambda k: k == "step")
    cad = cadence(path, runs)
    h = max(5, int(round(SMOOTH_S / dt)) | 1) // 2
    dev_t, dev_z = [], []
    for r0, r1 in runs:
        t = [0.0]
        for i in range(r0, r1):
            t.append(t[-1] + (cad["ratio"] if cad and cad["pick"](i) else 1.0))
        seg = path[r0 : r1 + 1]
        chans = ([p[2] for p in seg], [p[3] for p in seg], [math.log(p[0]) for p in seg])
        for m in range(h, len(seg) - h):
            w = wobble(chans, t, m, h)
            if w:
                dev_t.append(math.hypot(w[0], w[1]))
                dev_z.append(abs(w[2]))
    enough = len(dev_t) >= 3
    shake = {
        "place": round(1.4826 * statistics.median(dev_t), 5) if enough else None,
        "scale": round(1.4826 * statistics.median(dev_z), 5) if enough else None,
    }
    if cad:
        cad = {k: v for k, v in cad.items() if k not in ("phase", "pick")}
        cad["period_s"] = round(cad["period"] * dt, 3)
    return shake, cad


# ----------------------------------------------------------------------------- the picture's evidence
def cell_points(img, w, h, anchor):
    """The frame's pixels CELL_STEP apart, each with its cell (CELL_PX across), in the form block_sims takes."""
    return [
        (x - anchor[0], y - anchor[1], (y // CELL_PX) * w + x // CELL_PX, float(img[y * w + x]))
        for y in range(CELL_STEP // 2, h - 1, CELL_STEP)
        for x in range(CELL_STEP // 2, w - 1, CELL_STEP)
    ]


_TOUCHED = {}  # a mask's level-0 bytes -> the cells it touches


def _touched(m, w):
    """The cells (cell_points' numbering) a mask ([level 0, level 1] or None) touches."""
    if m is None:
        return set()
    if m[0] not in _TOUCHED:
        _TOUCHED[m[0]] = {(k // w // CELL_PX) * w + (k % w) // CELL_PX for k, v in enumerate(m[0]) if v}
    return _TOUCHED[m[0]]


def picture_checks(F, a, path, known, aspect, dt, mask=None):
    """The picture checked along the path, in each stretch of measured steps (never across one the path holds still
    over): a check starts at frame k and runs to the first frame j at which the path moves the frame's corners
    SEPARATE_PX pixels from where it put them at k, the next check starting at j or CHECK_EVERY_S after k, whichever
    is later. Each cell of frame k (cell_points) with detail and no part left out is compared, at the first frame
    the path has moved that cell itself SEPARATE_PX (a cell near the point the path turns or grows about moves less
    than the corners), or else at the frame the path moves it farthest up to CELL_WITHIN_S after k (and at least to
    j), with that frame where it was
    (here) and where the path moved it (there): it holds still when it matches as well as CELL_MATCH here and
    CELL_BETTER better than there, moves with the fit the other way round, and does neither when it matches as well
    as CELL_MATCH in neither place. Returns (k, j, cells with detail, held, with the fit, neither) per check, path
    indices and sets of cells."""
    W0, H0 = F.msizes[0]
    anchor = center(F.msizes[0])
    still = (1.0, 0.0) + anchor
    every = max(1, int(round(CHECK_EVERY_S / dt)))
    within = int(round(CELL_WITHIN_S / dt))
    half = CELL_PX / 2 - 0.5
    out = []
    for r0, r1 in runs_of(known):
        k = r0
        while k < r1:
            j = next(
                (
                    m
                    for m in range(k + 1, r1 + 1)
                    if _reach(relative(path[k], path[m], aspect), aspect) * H0 >= SEPARATE_PX
                ),
                None,
            )
            if j is None:
                break
            img_k = F.motion[0][a + k]
            P = cell_points(img_k, W0, H0, anchor)
            cells = set(block_sims(img_k, W0, H0, P, still)) - _touched(mask and mask(a + k), W0)
            # each cell's middle, from the anchor; then the first frame the path moves it SEPARATE_PX, or the frame
            # it moves it farthest within CELL_WITHIN_S
            mid = {c: ((c % W0) * CELL_PX + half - anchor[0], (c // W0) * CELL_PX + half - anchor[1]) for c in cells}
            far = {c: (0.0, j) for c in cells}
            at = {}
            for m in range(k + 1, min(r1, max(j, k + within)) + 1):
                if not far:
                    break
                s, r, x, y = relative(path[k], path[m], aspect)
                c, sn = s * math.cos(r), s * math.sin(r)
                tx, ty = x * W0, y * H0
                for q in list(far):
                    d = math.hypot((c - 1) * mid[q][0] - sn * mid[q][1] + tx, sn * mid[q][0] + (c - 1) * mid[q][1] + ty)
                    if d >= SEPARATE_PX:
                        at.setdefault(m, set()).add(q)
                        del far[q]
                    elif d > far[q][0]:
                        far[q] = (d, m)
            for q, (_, m) in far.items():
                at.setdefault(m, set()).add(q)
            held, moved, neither = set(), set(), set()
            for m, group in at.items():
                mm = mask and mask(a + m)
                group -= _touched(mm, W0)
                if not group:
                    continue
                Pm = [p for p in P if p[2] in group]
                img_m = F.motion[0][a + m]
                s, r, x, y = relative(path[k], path[m], aspect)
                here = block_sims(img_m, W0, H0, Pm, still)
                there = block_sims(img_m, W0, H0, Pm, (s, r, anchor[0] + x * W0, anchor[1] + y * H0), mm and mm[0])
                for q in group:
                    h_, t_ = here.get(q, -1.0), there.get(q, -1.0)
                    if h_ >= CELL_MATCH and h_ >= t_ + CELL_BETTER:
                        held.add(q)
                    elif t_ >= CELL_MATCH and t_ >= h_ + CELL_BETTER:
                        moved.add(q)
                    elif h_ < CELL_MATCH and t_ < CELL_MATCH:
                        neither.add(q)
            if cells:
                out.append((k, j, cells, held, moved, neither))
            k = max(j, k + every)
    return out


NO_CHECK = f"no check: the path moves the frame's corners less than {SEPARATE_PX:g} pixels"
SHARES = (("held", 3), ("with", 4), ("neither", 5))  # the picture's shares, and where picture_checks holds each


def _groups(cells, w, h):
    """The 4-connected groups of cells (cell_points' numbering): how many, and the largest one's box (shares of
    the frame)."""
    left = {(c % w, c // w) for c in cells}  # (column in pixels / CELL_PX, row)
    groups = []
    while left:
        stack = [left.pop()]
        g = []
        while stack:
            x, y = stack.pop()
            g.append((x, y))
            for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if q in left:
                    left.remove(q)
                    stack.append(q)
        groups.append(g)
    if not groups:
        return 0, None
    g = max(groups, key=lambda g: (len(g), -min(g)[1], -min(g)[0]))
    xs, ys = [x for x, _ in g], [y for _, y in g]
    box = (
        min(xs) * CELL_PX / w,
        min(ys) * CELL_PX / h,
        min(w, (max(xs) + 1) * CELL_PX) / w,
        min(h, (max(ys) + 1) * CELL_PX) / h,
    )
    return len(groups), [round(v, 2) for v in box]


def picture(checks, m0, m1, w, h):
    """The picture's shares over the stretch of path indices m0 .. m1: the means over the checks inside it (the
    checks it overlaps when none lies inside), of the cells that hold still, move with the fit and do neither, as
    shares of the cells with detail; and where each lies: the cells in that share in at least half of the checks
    where they had detail, as the box of their largest 4-connected group, and how many groups they make. None when
    no check lies there."""
    inside = [c for c in checks if m0 <= c[0] and c[1] <= m1] or [c for c in checks if c[0] < m1 and c[1] > m0]
    if not inside:
        return None
    out = {"checks": len(inside)}
    for name, at in SHARES:
        out[name] = round(sum(len(c[at]) / len(c[2]) for c in inside) / len(inside), 2)
    out["box"], out["groups"] = {}, {}
    seen = {}
    for c in inside:
        for x in c[2]:
            seen[x] = seen.get(x, 0) + 1
    for name, at in SHARES:
        hits = {}
        for c in inside:
            for x in c[at]:
                hits[x] = hits.get(x, 0) + 1
        out["groups"][name], out["box"][name] = _groups({x for x, n in hits.items() if 2 * n >= seen[x]}, w, h)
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
    lnS = [math.log(p[0]) for p in path]
    X = [p[2] for p in path]
    Y = [p[3] for p in path]
    rec["scale"] = round(path[-1][0], 3)
    rec["shift"] = [round(X[-1], 4), round(Y[-1], 4)]
    rec["turn"] = round(math.degrees(path[-1][1]), 2)
    rec["range"] = {
        "scale": [round(math.exp(min(lnS)), 3), round(math.exp(max(lnS)), 3)],
        "x": [round(min(X), 4), round(max(X), 4)],
        "y": [round(min(Y), 4), round(max(Y), 4)],
    }
    rec["moves"] = moves(path, known, pts, a, dt, aspect)
    rec["outside"] = outside(path, known, rec["moves"])
    rec["shake"], rec["cadence"] = shake_of(path, known, dt)
    W0, H0 = F.msizes[0]
    checks = picture_checks(F, a, path, known, aspect, dt, mask)
    for x in [rec] + rec["moves"]:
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
def move_words(mv):
    """One move in words: a push in or pull out (how much, toward the point it grows about when that point is in
    the frame; else, with the pan or tilt joined to it), or the camera's pan, tilt or both (the picture moves the
    other way; how much of the frame)."""
    dx, dy = mv["shift"]
    parts = []
    if mv["kind"] == "zoom":
        s = mv["scale"]
        where = f" toward {mv['about'][0]:.2f},{mv['about'][1]:.2f}" if _about_inside(mv) else ""
        parts.append(f"{'push in' if s > 1 else 'pull out'} {max(s, 1 / s):.2f}x{where}")
    if mv.get("axes") and not (mv["kind"] == "zoom" and _about_inside(mv)):
        if "x" in mv["axes"]:
            parts.append(f"pan {'right' if dx < 0 else 'left'} {abs(dx):.2f}")
        if "y" in mv["axes"]:
            parts.append(f"tilt {'up' if dy > 0 else 'down'} {abs(dy):.2f}")
    out = f"{' and '.join(parts)} {fmt_t(mv['from'])}-{fmt_t(mv['to'])} s"
    if mv.get("partly_across"):
        out += " (partly measured end to end across an unresolved stretch)"
    return out


def move_size(mv):
    """How much a move changes the picture: the log of its scale change, or its shift along its axes as a share of
    the frame."""
    if mv["kind"] == "zoom":
        return abs(math.log(mv["scale"]))
    return math.hypot(*(v for v, ax in zip(mv["shift"], "xy") if ax in mv["axes"]))


def _box_words(b):
    return ",".join(f"{v:.2f}" for v in b)


def picture_words(pic):
    """The picture's shares, each with the box of its largest part."""
    return ", ".join(
        f"{label} {pic[name]:.2f}" + (f" ({_box_words(pic['box'][name])})" if pic["box"][name] else "")
        for label, name in (("held", "held"), ("with the fit", "with"), ("neither", "neither"))
    )


def shake_words(cam):
    sh, cad = cam["shake"], cam.get("cadence")
    out = f"shake {sh['place']:.4f} place, {sh['scale']:.4f} size"
    if cad:
        out += (
            f"; frame-rate cadence: every {cad['period_s']:.3f} s a step {cad['ratio']:.2f}x the others, "
            f"{cad['steps']} of {cad['measured']} steps"
        )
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


def picture_values(pic):
    """The picture's shares and the boxes of their largest parts, as the words print them."""
    out = []
    for label, name in (("held", "held"), ("with the fit", "with"), ("neither", "neither")):
        out.append(("share", label, pic[name]))
        for corner, v in zip(("x0", "y0", "x1", "y1"), pic["box"][name] or ()):
            out.append(("share", f"{label} box {corner}", v))
    return out


def camera_values(cam):
    """A shot's camera as (kind, name, value), for its ledger item, each amount with its direction: over the
    shot, the scale (over 1: larger) and the push in or pull out it makes, and the picture's shift (signed, right
    and down positive) with the pan and tilt it makes, named the camera's way (zoom_values, shift_values); how far
    the path goes outside the moves on each channel, both shakes, the share unresolved when the steadiness is not
    measured for it, a frame-rate cadence's period, ratio, counts and chance, the picture's shares and boxes; each
    move's times, its scale, the point it grows about, its shift along its axes, and the shares that move with the
    fit and that hold still while it moves; each unresolved stretch's times. Every number camera_words prints is one
    of them."""
    if not cam or not cam.get("measured"):
        return [("count", "frames", cam["frames"])] if cam and "frames" in cam else []
    out = zoom_values("", cam["scale"], ("pushed in over the shot", "pulled out over the shot"))
    out += shift_values("", *cam["shift"])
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
            if _about_inside(mv):
                out += [
                    ("share", f"move {k} toward x", mv["about"][0]),
                    ("share", f"move {k} toward y", mv["about"][1]),
                ]
        if mv.get("axes"):
            out += shift_values(f"move {k} ", *mv["shift"], axes=mv["axes"])
        if mv.get("picture"):
            out += [
                ("share", f"move {k} with the fit", mv["picture"]["with"]),
                ("share", f"move {k} held", mv["picture"]["held"]),
            ]
    for k, u in enumerate(cam["unresolved"], 1):
        out += [("time", f"unresolved {k} from", u["from"]), ("time", f"unresolved {k} to", u["to"])]
    return out
