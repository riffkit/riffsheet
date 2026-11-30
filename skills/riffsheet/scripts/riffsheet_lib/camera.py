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
    BLOCKS_MIN,
    EDGE_STEP,
    HALVES,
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
BRIDGE_MAX_S = 1.0  # an unresolved stretch up to this long is measured across, frame before to frame after
MOVE_MIN = 0.02  # a move goes at least this far, at any speed: share of the frame, or log of the scale ...
TURN = MOVE_MIN / 2  # ... one way: it ends where the path comes back from its farthest point by more than half the
# least move, or more than the path's own noise where that is larger (a turn back no larger than the path strays from
# its smoothed course cannot be told from its shake), across, down and in size each on its own ...
HOLD_S = 0.5  # ... or where it makes no progress past the path's own noise for this long
SHAKE = 0.0015  # how far the path strays from its smoothed course (robust spread; share of the frame for the place,
# the scale's log for the size), in either, from which the camera shakes
UNRESOLVED_MOST = 0.5  # with more than this share of a shot unresolved, its steadiness is not measured


CHANNELS = ("x", "y", "z")  # the frame's content across (a share of the width) and down (of the height), its size
SMOOTH_S = 0.25  # the path is smoothed over this long to find where it turns back and to tell shake from moves
EDGE = 0.5  # a change of the scale's log by z moves the frame's edges by z / 2 of the frame: the size's step is
# weighed against the place's by it where the two are taken together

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


# ----------------------------------------------------------------------------- path states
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


def channels(path, aspect):
    """The path as the frame's own content moves, the channels moves, shake and cadence are measured on: across and
    down, the frame-to-frame shifts of what is at the frame's center added up (relative(): a zoom or a turn about the
    center moves nothing there, however far the shot zoomed or turned before; the path state's own place is where the
    shot's first frame's center went, which a later zoom or turn swings like a lever once it lies far from the
    center), as shares of the frame's width and height; the size, the scale's log. {x, y, z}, a value per path
    index."""
    x, y = [0.0], [0.0]
    for p, q in zip(path, path[1:]):
        _, _, dx, dy = relative(p, q, aspect)
        x.append(x[-1] + dx)
        y.append(y[-1] + dy)
    return {"x": x, "y": y, "z": [math.log(p[0]) for p in path]}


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


def _box_words(b):
    return ",".join(f"{v:.2f}" for v in b)


def picture_words(pic):
    """The picture's shares, each with the box of its largest part."""
    return ", ".join(
        f"{label} {pic[name]:.2f}" + (f" ({_box_words(pic['box'][name])})" if pic["box"][name] else "")
        for label, name in (("held", "held"), ("with the fit", "with"), ("neither", "neither"))
    )


def picture_values(pic):
    """The picture's shares and the boxes of their largest parts, as the words print them."""
    out = []
    for label, name in (("held", "held"), ("with the fit", "with"), ("neither", "neither")):
        out.append(("share", label, pic[name]))
        for corner, v in zip(("x0", "y0", "x1", "y1"), pic["box"][name] or ()):
            out.append(("share", f"{label} box {corner}", v))
    return out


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
CADENCE_CHANCE = 0.001  # a cadence is found when steps with no cadence would stand apart as far, at some period and
# phase, at most this likely (each period and phase counted: a bound)
CADENCE_PERIOD_CHANCE = 0.05  # once a cadence is found, its period is the shortest its steps repeat over: steps one
# period apart that differ at most this likely by chance do not repeat (a choice among a few periods, not a finding: on
# a real walking shot the steps of a period of 2 differ every other period at z 3.1 to 3.8 by every entrance, the
# pattern every 4 frames that the frame differences show)
CADENCE_SPAN = 360  # the periods are looked for over the first this many measured steps, and the best ones found again
# over all of them: a long take's search costs about what a 15-second shot's does
CADENCE_TOP = 6  # ... this many of them
CADENCE_LAGS = 2  # the chance allows for the steps' own correlation up to this many frames apart: a picture that
# jitters about its course makes each step pull against the next (on 840 drawn paths with jitter, taking the steps as
# independent found a cadence on 18, each at a chance under 0.001; allowing for it, on 1 of 4,200)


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
    """How far the path (its channels: across, down, the scale's log) at m strays from its smooth course: the quadratic
    in time fitted over m-h .. m+h in each. Returns the deviations (across, down, log of the scale), or None."""
    out = [_quad_dev(t, v, m, h) for v in chans]
    return None if None in out else out


def step_ratios(ch, r0, r1):
    """Each step of a run of fitted steps (path indices r0 .. r1 of the channels ch) against the typical step around
    it (the median of the 9 steps around it, across, down and EDGE times the scale's log, each on its own): {step: the
    step's length along the typical step, in typical steps}, for the steps whose typical step moves the picture
    MEASURABLE_STEP or more."""
    x, y, z = ch["x"], ch["y"], ch["z"]
    V = [(x[i + 1] - x[i], y[i + 1] - y[i], EDGE * (z[i + 1] - z[i])) for i in range(r0, r1)]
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


def _classes(keys, rank, P0, P1, span, top):
    """The phase classes of the steps (path indices `keys`, their ranks `rank`) for each period from P0 to P1, tried so
    close that over `span` frames the steps they pick drift by at most CADENCE_DRIFT frames from one period to the
    next, and each phase: the steps within a frame of the phase in each period, by the rank-sum test against the
    others (Mann-Whitney's z, the steps taken as independent). Returns the `top` classes that stand apart most, as
    (z, period, phase), at most one for each period."""
    n = len(keys)
    best = []
    P = P0
    while P <= P1 + 1e-9:
        pos = sorted(((i - keys[0]) % P, r) for i, r in zip(keys, rank))
        xs = [x for x, _ in pos] + [x + P for x, _ in pos]
        cum = [0.0]
        for _, r in pos + pos:
            cum.append(cum[-1] + r)
        hi, here = 0, None
        for lo in range(n):
            if lo and xs[lo] - xs[lo - 1] < 1e-9:
                continue  # the steps at one phase are picked together
            hi = max(hi, lo)
            while hi < lo + n and xs[hi] < xs[lo] + 1 - 1e-9:
                hi += 1
            n1 = hi - lo
            if n1 < 2 or n - n1 < 2:
                continue
            z = (cum[hi] - cum[lo] - n1 * (n1 + 1) / 2 - n1 * (n - n1) / 2) / math.sqrt(n1 * (n - n1) * (n + 1) / 12)
            if here is None or abs(z) > abs(here[0]):
                here = (z, P, (keys[0] + xs[lo]) % P)
        if here:
            best = sorted(best + [here], key=lambda c: -abs(c[0]))[:top]
        P += CADENCE_DRIFT * P / span
    return best


def _z(keys, rank, member, groups=None):
    """The rank-sum z of the steps `member` picks (path indices `keys`, their ranks `rank`) against the others,
    allowing for the steps' own correlation: its variance is that of independent steps or, when larger, that of steps
    correlated as the ranks are with each other up to CADENCE_LAGS frames apart, once the pattern being tested is
    taken out: what is left of each rank after the mean of its group (`groups`, each step's: by default the two the
    test sets against each other; for a cadence, each frame of its period, so the rest of its pattern is not taken
    for correlation)."""
    n = len(keys)
    n1 = sum(member)
    n2 = n - n1
    if n1 < 2 or n2 < 2:
        return 0.0
    groups = member if groups is None else groups
    sums = {}
    for r, g in zip(rank, groups):
        t = sums.setdefault(g, [0.0, 0])
        t[0] += r
        t[1] += 1
    e = [r - sums[g][0] / sums[g][1] for r, g in zip(rank, groups)]
    w = [n2 / n if x else -n1 / n for x in member]
    at = {k: q for q, k in enumerate(keys)}
    g0 = sum(v * v for v in e)
    var = 1.0
    if g0 > 0:
        cw0 = sum(v * v for v in w)
        for h in range(1, CADENCE_LAGS + 1):
            pairs = [(q, at[k + h]) for q, k in enumerate(keys) if k + h in at]
            var += 2 * sum(e[p] * e[q] for p, q in pairs) / g0 * sum(w[p] * w[q] for p, q in pairs) / cw0
    d = sum(r for r, x in zip(rank, member) if x) - n1 * (n + 1) / 2
    return d / math.sqrt(n1 * n2 * (n + 1) / 12 * max(1.0, var))


def _tail(z):
    return 1 - statistics.NormalDist().cdf(abs(z))


def _repeats(keys, vals, Q, phase, m):
    """Whether the steps repeat every Q frames over m * Q: at each phase of Q (the steps within a frame of `phase`,
    and the others), the m groups they make at period m * Q are alike: none of them, against the others of its phase
    (_z), stands apart at a chance of at most CADENCE_PERIOD_CHANCE (twice the normal tail for each group tried)."""
    tries, z = 0, 0.0
    for mine in (True, False):
        group = [(i, v) for i, v in zip(keys, vals) if ((i - phase) % Q < 1 - 1e-9) == mine]
        gk = [i for i, _ in group]
        rank = _ranks([v for _, v in group])
        for j in range(m):
            tries += 1
            z = max(z, abs(_z(gk, rank, [int((i - phase) % (m * Q) // Q) == j for i in gk])))
    return 2 * tries * _tail(z) > CADENCE_PERIOD_CHANCE


def _period(keys, vals, P, phase):
    """The period a cadence found at P (its phase `phase`) repeats over, the same whichever of its steps stood apart
    most: P / m (m 2 or 3, down to CADENCE_PERIODS' shortest) when the steps repeat every P / m frames, else m * P (up
    to CADENCE_PERIODS' longest) when they do not repeat every P frames, else P (_repeats)."""
    lo, hi = CADENCE_PERIODS
    for m in (2, 3):
        if P / m >= lo - 1e-9 and _repeats(keys, vals, P / m, phase, m):
            return P / m
    for m in (2, 3):
        if m * P <= hi + 1e-9 and not _repeats(keys, vals, P, phase, m):
            return m * P
    return P


def cadence(ch, runs):
    """A frame-rate cadence in the runs of fitted steps: a picture made at one frame rate and shown at another moves
    on unevenly but regularly, one step in each period (a whole or a broken number of frames) longer or shorter than
    the others. Of the measurable steps (step_ratios), the classes of steps at one phase of one period that stand
    apart most (_classes: every period from CADENCE_PERIODS, over the first CADENCE_SPAN measured steps; then each
    such period tried again as closely over all of them) are taken again allowing for the steps' own correlation
    (_z), and the one that stands apart most is the cadence when the chance of a class standing apart as far is at
    most CADENCE_CHANCE: twice the normal tail at that z for each class the search over all the steps could try (a
    bound: the classes overlap). Its period is the one its steps repeat over (_period: the same frames give the same
    period whichever of their steps stand apart most). Returns {period (frames), ratio (the median of its steps
    against the others'), steps (how many of them are measured), measured (steps measured), chance} with `phase` and
    `pick` (whether a path index is one of its steps), or None."""
    ratios = {}
    for r0, r1 in runs:
        ratios.update(step_ratios(ch, r0, r1))
    keys = sorted(ratios)
    n = len(keys)
    if n < 4:
        return None
    vals = [ratios[i] for i in keys]
    rank = _ranks(vals)
    P0, P1 = CADENCE_PERIODS
    span = keys[-1] - keys[0] + 1
    head = keys[:CADENCE_SPAN]
    found = _classes(head, _ranks(vals[:CADENCE_SPAN]), P0, P1, head[-1] - head[0] + 1, CADENCE_TOP)
    if n > len(head):  # each period found again, as closely as all the steps need
        near = [P * CADENCE_DRIFT / (head[-1] - head[0] + 1) for _, P, _ in found]
        found = [_classes(keys, rank, P - d, P + d, span, 1)[0] for (_, P, _), d in zip(found, near)]
    if not found:
        return None
    tried = [
        (_z(keys, rank, [(i - ph) % P < 1 - 1e-9 for i in keys], [int((i - ph) % P) for i in keys]), P, ph)
        for _, P, ph in found
    ]
    z, P, phase = max(tried, key=lambda c: abs(c[0]))
    classes = n * (math.log(P1 / P0) / math.log(1 + CADENCE_DRIFT / span) + 1)
    chance = min(1.0, 2 * classes * _tail(z))
    if chance > CADENCE_CHANCE:
        return None
    other = _period(keys, vals, P, phase)
    if other != P:  # the steps repeat over another period: near it, the period and phase whose steps stand apart most
        d = other * CADENCE_DRIFT / span * max(other / P, P / other)
        _, P, phase = _classes(keys, rank, other - d, other + d, span, 1)[0]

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


def shake_of(ch, known, dt):
    """How far the path strays from its smooth course (a quadratic in time fitted over SMOOTH_S around each frame,
    which follows a move's easing), only where every step around the frame is fitted, as a robust spread (1.4826 x
    the median deviation, so a short burst such as a whip or the start of a fast zoom does not count): the place (a
    share of the frame) and the size (the scale's log). Each step takes a frame's time, but under a measured
    frame-rate cadence (cadence()) the cadence's steps take its ratio of one (the time the picture moved on in them);
    nowhere else is any unevenness allowed for. Returns (shake, cadence, with its period also in seconds)."""
    runs = runs_of(known, lambda k: k == "step")
    cad = cadence(ch, runs)
    h = max(5, int(round(SMOOTH_S / dt)) | 1) // 2
    dev_t, dev_z = [], []
    for r0, r1 in runs:
        t = [0.0]
        for i in range(r0, r1):
            t.append(t[-1] + (cad["ratio"] if cad and cad["pick"](i) else 1.0))
        chans = [ch[c][r0 : r1 + 1] for c in CHANNELS]
        for m in range(h, r1 - r0 + 1 - h):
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


# ----------------------------------------------------------------------------- frame to frame
def _union(a, b):
    """Two masks ([level 0, level 1] bytes, 1 = left out, or None) as one."""
    if a is None or b is None:
        return a or b
    return [bytes(x | y for x, y in zip(p, q)) for p, q in zip(a, b)]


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
        a, nb = agreement(imgs_b[0], W0, H0, PH, st, skb and skb[0], True)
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
    sk = _union(mask(i), mask(j)) if mask else None
    W0, H0 = sizes[0]
    pa = Picture(a_imgs, sizes, sk, halves=True)
    st = pyramid(b_imgs, sizes, pa.P, (1.0, 0.0) + pa.anchor, 1, sk)[0]
    tries = [(agreement(b_imgs[0], W0, H0, pa.PH, st, sk and sk[0], True), st)]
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


def moves(path, known, pts, a, dt, aspect):
    """The path cut into moves, in each stretch of measured steps: each channel (channels(): the frame's content
    across and down, its size) cut into one-way pieces on its own (one_way(): ended by a turn back or a hold of
    HOLD_S), then one rule for pieces of different channels: two that each make more than half of their change while
    the other goes on are one move (a piece no other one meets that way is a move of its own; a move holds at most one
    piece of each channel, since one channel's pieces do not overlap). Each piece keeps its own amount, the channel's
    change over its own time, and its own time: a move with a size piece is a zoom (scale), with the shift of the
    place pieces joined to it along their axes ("x", "y" or "xy"); one without is a place move. A zoom's toward point
    (`about`) is where the picture does not move during it: the point a zoom of its scale grows about to move the
    frame's center as far as the place channels go over the zoom's time, less what other moves' pieces make there
    (each change counted once). No move is left out. Each move: kind, axes, from and to (its pieces' first start and
    last end), scale, shift, about and toward (whether the words say the zoom toward that point), `times` (each
    piece's own, by channel), `at`, its first and last path index, and `pieces` (each piece's path indices, by
    channel)."""
    k = max(3, int(round(SMOOTH_S / dt)) | 1)
    hold = max(1, int(round(HOLD_S / dt)))
    chans = channels(path, aspect)
    found = []  # (channel, first, last path index)
    for r0, r1 in runs_of(known):
        for c in CHANNELS:
            found += [(c, r0 + i, r0 + j) for i, j in one_way(chans[c][r0 : r1 + 1], k, hold)]

    def made(c, i, j, o0, o1):  # how much the piece (c, i, j) changes from o0 to o1
        v = chans[c]
        lo, hi = max(i, o0), min(j, o1)
        return v[hi] - v[lo] if hi > lo else 0.0

    group = list(range(len(found)))

    def top(i):
        while group[i] != i:
            i = group[i]
        return i

    def most(c, i, j, o0, o1):  # the piece makes more than half of its change from o0 to o1
        return 2 * abs(made(c, i, j, o0, o1)) > abs(made(c, i, j, i, j))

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
        by = {c: (i, j) for c, i, j in parts}
        m0, m1 = min(i for i, _ in by.values()), max(j for _, j in by.values())
        axes = "".join(c for c in "xy" if c in by)
        mv = {"kind": "zoom" if "z" in by else "place", **({"axes": axes} if axes else {})}
        mv.update({"from": round(pts[a + m0], 3), "to": round(pts[a + m1], 3)})
        dz = made("z", *by["z"], *by["z"]) if "z" in by else 0.0
        mv["scale"] = round(math.exp(dz), 3)
        mv["shift"] = [round(made(c, *by[c], *by[c]), 4) if c in by else 0.0 for c in "xy"]
        if "z" in by:
            z0, z1 = by["z"]
            # the place change over the zoom's time that no other move makes: the zoom's own
            others = [(d, i, j) for d, i, j in found if d != "z" and by.get(d) != (i, j)]
            own = [made(c, z0, z1, z0, z1) - sum(made(d, i, j, z0, z1) for d, i, j in others if d == c) for c in "xy"]
            mv["about"] = [round(0.5 - v / dz, 3) for v in own]
            # said as one push or pull toward that point when it lies in the frame and the place pieces joined to the
            # zoom lie within its time (they change less than MOVE_MIN outside it): the point then says them
            inside = all(abs(made(c, *by[c], *by[c]) - made(c, *by[c], z0, z1)) < MOVE_MIN for c in axes)
            mv["toward"] = inside and all(0.0 <= v <= 1.0 for v in mv["about"])
        mv["times"] = {c: [round(pts[a + by[c][0]], 3), round(pts[a + by[c][1]], 3)] for c in "zxy" if c in by}
        mv["at"] = [m0, m1]
        mv["pieces"] = by
        if any(known[x] != "step" for x in range(m0, m1)):
            mv["partly_across"] = True
        out.append(mv)
    return sorted(out, key=lambda mv: (mv["from"], mv["kind"], mv.get("axes", "")))


def outside(ch, known, mvs):
    """How far the path goes outside its listed moves on each channel (channels()): the measured steps that no
    move's piece of that channel covers, added up in order, and the range they span; the place as a share of the
    frame, the size as the scale's log. A change no move accounts for (one the cutting does not find, or the stretches
    between moves) shows here. {x, y, size}."""
    out = {}
    for c, name in zip(CHANNELS, ("x", "y", "size")):
        v = ch[c]
        cov = set()
        for mv in mvs:
            if c in mv["pieces"]:
                cov.update(range(*mv["pieces"][c]))
        acc = lo = hi = 0.0
        for i in range(len(v) - 1):
            if known[i] and i not in cov:
                acc += v[i + 1] - v[i]
                lo, hi = min(lo, acc), max(hi, acc)
        out[name] = round(hi - lo, 4)
    return out


def toward(mv):
    """Whether a move's words say it as one push or pull toward its point (moves(): `toward`)."""
    return bool(mv.get("toward"))


# ----------------------------------------------------------------------------- shake
# ----------------------------------------------------------------------------- the picture's evidence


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
    ch = channels(path, aspect)
    rec["scale"] = round(path[-1][0], 3)
    rec["shift"] = [round(path[-1][2], 4), round(path[-1][3], 4)]
    rec["turn"] = round(math.degrees(path[-1][1]), 2)
    rec["range"] = {
        "scale": [round(math.exp(min(ch["z"])), 3), round(math.exp(max(ch["z"])), 3)],
        "x": [round(min(ch["x"]), 4), round(max(ch["x"]), 4)],
        "y": [round(min(ch["y"]), 4), round(max(ch["y"]), 4)],
    }
    rec["moves"] = moves(path, known, pts, a, dt, aspect)
    rec["outside"] = outside(ch, known, rec["moves"])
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
    """A move's piece of one channel in words: a push in or pull out (how many times larger or smaller), or the
    camera's pan or tilt (the picture moves the other way; how much of the frame)."""
    if c == "z":
        s = mv["scale"]
        return f"{'push in' if s > 1 else 'pull out'} {max(s, 1 / s):.2f}x"
    v = mv["shift"]["xy".index(c)]
    return (
        f"pan {'right' if v < 0 else 'left'} {abs(v):.2f}"
        if c == "x"
        else f"tilt {'up' if v > 0 else 'down'} {abs(v):.2f}"
    )


def move_words(mv):
    """One move in words: a push in or pull out toward the point it grows about (toward()), with its time; else each
    of its pieces (push in or pull out, pan, tilt) with its own amount, and its own time where the pieces' times
    differ."""
    times = mv.get("times") or {c: [mv["from"], mv["to"]] for c in "z" * (mv["kind"] == "zoom") + mv.get("axes", "")}
    if toward(mv):
        ab = mv["about"]
        out = f"{piece_words(mv, 'z')} toward {ab[0]:.2f},{ab[1]:.2f} {fmt_t(mv['from'])}-{fmt_t(mv['to'])} s"
    elif len({tuple(t) for t in times.values()}) == 1:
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
            if toward(mv):
                out += [
                    ("share", f"move {k} toward x", mv["about"][0]),
                    ("share", f"move {k} toward y", mv["about"][1]),
                ]
        if mv.get("axes"):
            out += shift_values(f"move {k} ", *mv["shift"], axes=mv["axes"])
        if not toward(mv) and len(mv.get("times") or ()) > 1:  # each piece's own time, as the words give it
            for c, (t0, t1) in mv["times"].items():
                name = piece_words(mv, c).rsplit(" ", 1)[0]
                out += [("time", f"move {k} {name} from", t0), ("time", f"move {k} {name} to", t1)]
        if mv.get("picture"):
            out += [
                ("share", f"move {k} with the fit", mv["picture"]["with"]),
                ("share", f"move {k} held", mv["picture"]["held"]),
            ]
    for k, u in enumerate(cam["unresolved"], 1):
        out += [("time", f"unresolved {k} from", u["from"]), ("time", f"unresolved {k} to", u["to"])]
    return out
