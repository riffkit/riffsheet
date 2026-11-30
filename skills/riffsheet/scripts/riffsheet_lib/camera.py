"""The camera, measured from the picture's motion with `track`'s similarity fit (track.fit).

At each shot change: whether the picture after is the picture before shown larger (a crop of it: the same
framing pushed in), shown smaller (pulled out) or at its own size, or another picture. Both ways round are
fitted: the frame after as a crop of the frame before, and the frame before as a crop of the frame after.

Within a shot (or a window of one): the picture fitted from each frame to the next (scale, place, turn), with any
parts the agent leaves out (boxes, each for a stretch of time) not looked at, the fits chained into the picture's
path, the path cut into moves (push in, pull out, pan, tilt), and the shake around it measured. The scan fits the
whole picture, which is the camera's motion only where the picture is the background; which part of a picture is
the background is the agent's call, so the scan adds evidence instead of a verdict: along the path, the share of the
picture's detail that holds still, that moves with the fit, and that does neither, and where each lies. The
`camera` command measures the same with the parts that are not background left out. Where the fit explains too
little of the picture (its content changes everywhere: motion blur, a graphic animating, light changing) the
stretch is unresolved, with the reason; a short one is measured across, from the frame before it to the frame after
it.

How well a fit explains the picture is measured block by block: the frame is cut into blocks (BLOCKS across
the short side, BLOCKS_LONG along the long one; LEFT_OUT_BLOCKS when parts are left out), the similarity of each
block with detail is taken where the fit places it, and the median over the blocks is the fit's agreement.
Something that moves on its own or covers part of the picture (a person, a caption that changes at the cut)
lowers a few blocks, not the median.

Everything runs on small gray pictures from one ffmpeg run: every frame at CAM_PX (and half that) for the
motion; the frames either side of each shot change at CUT_PX and three halvings for the shot changes.
"""

import math
import os
import statistics
import threading

from . import track as T
from .constants import HOLD_T
from .media import run, select_graph
from .util import die, fmt_t, write_text

# ----------------------------------------------------------------------------- sizes and blocks
CAM_PX = 96  # the frame's shorter side for the frame-to-frame motion: one pixel is about 1% of the frame,
# and the fit places the picture to a few hundredths of a pixel
CUT_PX = 192  # ... for the fits across a shot change, with 96, 48 and 24 (blurred) below it
CUT_LEVELS = 4
CUT_EDGE_STEP = 8  # the grid edge points are looked for on at CUT_PX (half that at each level above)
CUT_SPREAD_STEP = 4  # ... and the spread pixels' grid
EDGE_STEP = 6  # edge points are looked for on a grid this many pixels apart (at the larger size)
SPREAD_STEP = 4  # the agreement is measured on pixels this far apart
BLOCKS, BLOCKS_LONG = 4, 6  # blocks across the frame's short side and along its long side
BLOCK_MIN_PX = 6  # a block counts with at least this many of its pixels compared ...
BLOCK_FLAT = 3.0  # ... spreading over more than this many gray levels (standard deviation): a flat block (sky,
# a wall, black) matches anything

# ----------------------------------------------------------------------------- across a shot change
CROP_MIN = 0.4  # crops are looked for from 1x to 2.5x: the tighter picture shown down to 0.4 of its size
CROP_STEP = 1.06  # sizes the search tries, apart
CROP_INSIDE = 0.03  # a crop lies inside the wider picture to within this share of the frame each side
SEARCH_KEEP = 6  # the best places of the search that are fitted fully
SEARCH_POINTS = 64  # edge points (spread over the picture) the search scores each place with
ORIENT_BINS = 8  # edge directions the search tells apart
SCALE_SAME = 0.03  # a scale this close to 1 (log) is no push in or pull out
FIT_FLOOR = 0.7  # agreement under which the two pictures are taken as different without the closer test
LINE_REACH = 3  # the closer test: each block is matched within this many pixels of where the fit places it ...
LINE_MATCH = 0.9  # ... it counts when it matches there this well ...
LINE_SHARP = 0.3  # ... and matches this much worse LINE_REACH pixels away (its detail pins its place) ...
LINE_TOL = 0.35  # ... and lines up when one similarity places it to within this many pixels (of CUT_PX)
LINE_MIN = 5  # the same framing lines up at least this many blocks (any similarity fits two exactly) ...
LINE_MARGIN = 3  # ... and this many more than the same test lines up against the frame turned upside down
PLACE_BLOCKS = (8, 14)  # the parts in place (in_place) are tested on blocks this many along the short side and the
# long side: a person in the middle of a 4 x 6 grid leaves few blocks of the background without part of the person
PLACE_ROWS = 5  # ... and line up in at least this many rows of blocks: a caption, a bar or a logo drawn over two
# other pictures holds in place too, in one row or two (on real clips: 1 to 4 rows, against 7 to 14 for the same
# framing with a new outfit or a jump cut)

# ----------------------------------------------------------------------------- within a shot
FOLLOWS = 0.6  # agreement from which a frame-to-frame fit follows the picture ...
BLOCKS_MIN = 6  # ... over at least this many blocks with detail
LEFT_OUT_BLOCKS = (8, 12)  # the blocks along the short and the long side when parts are left out: a strip of the
# picture between the boxes then still holds blocks of its own (a ceiling strip above a person: 6 blocks of a 4 x 6
# grid, 16 of an 8 x 12 one); the path is the same on either grid
BRIDGE_MAX_S = 1.0  # an unresolved stretch up to this long is measured across, frame before to frame after
SMOOTH_S = 0.25  # the path is smoothed over this long to find where it turns back and to tell shake from moves
MOVE_MIN = 0.02  # a move goes at least this far, at any speed: share of the frame, or log of the scale ...
TURN = MOVE_MIN / 2  # ... one way: it ends where the path comes back from its farthest point by more than half the
# least move (across, down and in size, each on its own) ...
HOLD_S = 0.5  # ... or where it makes no progress past the path's own noise for this long
SHAKE = 0.0015  # how far the path strays from its smoothed course (robust spread; share of the frame for the place,
# the scale's log for the size), in either, from which the camera shakes
EDGE = 0.5  # a change of the scale's log by z moves the frame's edges by z / 2 of the frame: the size's step is
# weighed against the place's by it where the two are taken together
UNRESOLVED_MOST = 0.5  # with more than this share of a shot unresolved, its steadiness is not measured
# a frame-rate cadence: a picture shown at another frame rate moves on unevenly but regularly (a step twice as long,
# or a frame shown twice, every few frames); each step is compared with the typical step around it (the median of
# the 9 around it) ...
MEASURABLE_STEP = 0.001  # ... where that moves the picture this much (share of the frame) ...
LONG_STEP = (1.6, 2.4)  # ... and is long within these times the typical step ...
REPEATED_STEP = 0.4  # ... repeated within this ...
NORMAL_STEP = (0.6, 1.4)  # ... and normal within these. A cadence is found with at least CADENCE_STEPS measurable
CADENCE_STEPS = 12  # steps, half of them or more normal, at least CADENCE_MIN long (or repeated) ones and
CADENCE_MIN = 3  # CADENCE_SHARE of the measurable steps (a cadence comes every few frames: 3 long steps 78 frames
CADENCE_SHARE = 0.1  # apart on a real clip are none), ...
CADENCE_RECUR = 0.5  # ... at least this share of as many as one every median gap would make over the measurable
# steps (a cadence recurs through the shot: on real clips bursts of 4 or 5 uneven steps in one stretch stay out) ...
CADENCE_REGULAR = 2 / 3  # ... and this share of the gaps between successive ones within a frame of their median gap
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


class Frames:
    """The decoded frames: `motion[lv][i]` at CAM_PX (lv 0) and half that (lv 1) for every frame, `cut[i]` (a
    list by level) at CUT_PX and its halvings for the frames either side of each shot change."""


def _size(W, H, short):
    k = min(1.0, short / min(W, H))
    return max(8, int(round(W * k / 4)) * 4), max(8, int(round(H * k / 4)) * 4)


def decode(video, info, n, cut_frames, tmp, window=None):
    """One ffmpeg run over the video: every frame (or only the frames `window` lists, by decoder frame number) at
    the motion sizes, the chosen frames at the cut sizes. A stream that gives other than the frames asked for
    leaves that part None."""
    W, H = info["width"], info["height"]
    mw, mh = _size(W, H, CAM_PX)
    msizes = [(mw, mh), (mw // 2, mh // 2)]
    cw, ch = _size(W, H, CUT_PX)
    csizes = [(cw >> lv, ch >> lv) for lv in range(CUT_LEVELS)]
    cut_frames = sorted(set(cut_frames))
    count = n if window is None else len(window)
    g = "[0:v]split=2[all][sel];[all]" if window is None else select_graph(window) + ","
    g += "split=2[m0][m1];"
    g += f"[m0]scale={mw}:{mh}:flags=area,format=gray[o0];[m1]scale={mw // 2}:{mh // 2}:flags=area,format=gray[o1]"
    outs = [("o0", mw * mh, count), ("o1", mw * mh // 4, count)]
    if cut_frames:
        sel = select_graph(cut_frames)
        g += ";[sel]" + sel[len("[0:v]") :] + f",split={CUT_LEVELS}" + "".join(f"[c{k}]" for k in range(CUT_LEVELS))
        for lv, (sw, sh) in enumerate(csizes):
            blur = f",gblur=sigma={T.COARSE_BLUR}" if lv == CUT_LEVELS - 1 else ""
            g += f";[c{lv}]scale={sw}:{sh}:flags=area,format=gray{blur}[p{lv}]"
            outs.append((f"p{lv}", sw * sh, len(cut_frames)))
    elif window is None:
        g += ";[sel]nullsink"
    script = os.path.join(tmp, "camera_x.txt")
    write_text(script, g)
    args = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-i", video, "-an"]
    args += ["-/filter_complex", script]
    paths = []
    for tag, _, cnt in outs:
        p = os.path.join(tmp, f"camera_{tag}.raw")
        paths.append(p)
        args += ["-map", f"[{tag}]", "-fps_mode", "passthrough", "-frames:v", str(cnt), "-f", "rawvideo", p]
    r = run(args)
    if r.returncode != 0:
        die("decoding the frames for the camera failed: " + r.stderr.decode("utf-8", "ignore")[-400:])
    got = []
    for (_, size, cnt), p in zip(outs, paths):
        with open(p, "rb") as f:
            raw = f.read()
        fr = [raw[i : i + size] for i in range(0, len(raw) - size + 1, size)]
        got.append(fr if len(fr) == cnt else None)
    F = Frames()
    F.msizes, F.csizes = msizes, csizes
    F.motion = got[:2] if got[0] is not None and got[1] is not None else None
    F.cut = {}
    if cut_frames and all(x is not None for x in got[2:]):
        F.cut = {f: [got[2 + lv][k] for lv in range(CUT_LEVELS)] for k, f in enumerate(cut_frames)}
    return F


# ----------------------------------------------------------------------------- points and agreement
def center(size):
    """The middle of a level-0 picture in its pixel coordinates (pixel centers at integers)."""
    return (size[0] - 1) / 2, (size[1] - 1) / 2


def edge_points(img, w, h, lv, anchor, step, skip=None):
    """The pixels with an edge (track.GRAD_MIN) on a grid `step` apart at level lv, in the form track.fit takes:
    offset from the anchor (a level-0 point, here at level lv), gray value, the fit's steepest-descent terms."""
    ax, ay = T.to_level(anchor[0], lv), T.to_level(anchor[1], lv)
    pts = []
    for y in range(1, h - 1, step):
        row = y * w
        for x in range(1 + (y // step) % 2 * (step // 2), w - 1, step):
            k = row + x
            if skip is not None and skip[k]:
                continue
            gx = (img[k + 1] - img[k - 1]) * 0.5
            gy = (img[k + w] - img[k - w]) * 0.5
            if abs(gx) + abs(gy) < T.GRAD_MIN:
                continue
            px, py = x - ax, y - ay
            a, b = gx * px + gy * py, gy * px - gx * py
            pts.append(
                (px, py, float(img[k]), a, b, gx, gy)
                + (a * a, a * b, a * gx, a * gy, b * b, b * gx, b * gy, gx * gx, gx * gy, gy * gy)
            )
    return pts


def blocks_across(w, h, grid=(BLOCKS, BLOCKS_LONG)):
    """How many blocks the frame has across and down: `grid` gives them along its short side and its long side."""
    return (grid[0], grid[1]) if h >= w else (grid[1], grid[0])


def block_of(x, y, w, h, grid=(BLOCKS, BLOCKS_LONG)):
    bx, by = blocks_across(w, h, grid)
    return min(bx - 1, int(x * bx // w)) + bx * min(by - 1, int(y * by // h))


_GRIDS = {}  # (sizes, anchor, step, blocks) -> the grid spread_points samples: the same for every frame of those sizes


def _grid(sizes, anchor, step, blocks):
    """The grid of spread_points: each point's offset from the anchor, block, index at level 0, and for each level
    above, where it samples (index, row length, the bilinear weights)."""
    key = (tuple(sizes), anchor, step, blocks)
    if key not in _GRIDS:
        w, h = sizes[0]
        grid = []
        for y in range(step // 2, h - 1, step):
            for x in range(step // 2, w - 1, step):
                at = []
                for lv in range(1, len(sizes)):
                    lw, lh = sizes[lv]
                    qx = min(lw - 1.0001, max(0.0, T.to_level(x, lv)))
                    qy = min(lh - 1.0001, max(0.0, T.to_level(y, lv)))
                    xi, yi = int(qx), int(qy)
                    at.append((yi * lw + xi, lw, qx - xi, qy - yi))
                grid.append((x - anchor[0], y - anchor[1], block_of(x, y, w, h, blocks), y * w + x, at))
        _GRIDS[key] = grid
    return _GRIDS[key]


def spread_points(imgs, sizes, anchor, step, skip=None, blocks=(BLOCKS, BLOCKS_LONG)):
    """Pixels of level 0 on a grid `step` apart (edges or not): offset from the anchor, block (of `blocks` along
    the short and the long side), and the picture's value there at each level given (a picture shown smaller is
    compared with its own softer level, as track.measure does)."""
    pts = []
    img0 = imgs[0]
    for px, py, b, k0, at in _grid(sizes[: len(imgs)], anchor, step, blocks):
        if skip is not None and skip[k0]:
            continue
        vals = [img0[k0]]
        for lv, (k, lw, fx, fy) in enumerate(at, 1):
            im = imgs[lv]
            top = im[k] + (im[k + 1] - im[k]) * fx
            bot = im[k + lw] + (im[k + lw + 1] - im[k + lw]) * fx
            vals.append(top + (bot - top) * fy)
        pts.append((px, py, b) + tuple(vals))
    return pts


def _placed(PH, state):
    """Each spread point where a fit places it, with the reference's value at the matching softness."""
    s, r, x0, y0 = state
    c, sn = s * math.cos(r), s * math.sin(r)
    nlev = len(PH[0]) - 3 if PH else 1
    blur = min(nlev - 1.0, max(0.0, math.log2(1.0 / s))) if s > 0 else 0.0
    lo = int(blur)
    hi = min(nlev - 1, lo + 1)
    t = blur - lo
    for p in PH:
        yield (
            c * p[0] - sn * p[1] + x0,
            sn * p[0] + c * p[1] + y0,
            p[2],
            p[3 + lo] + (p[3 + hi] - p[3 + lo]) * t if hi != lo else p[3 + lo],
        )


def _sample(img, w, h, X, Y, skip):
    """The frame's value at (X, Y) (bilinear), or None outside it or where it is left out."""
    if not (0.0 <= X < w - 1.0001 and 0.0 <= Y < h - 1.0001):
        return None
    xi, yi = int(X), int(Y)
    k = yi * w + xi
    if skip is not None and skip[k]:
        return None
    fx, fy = X - xi, Y - yi
    a = img[k]
    top = a + (img[k + 1] - a) * fx
    b = img[k + w]
    return top + (b + (img[k + w + 1] - b) * fx - top) * fy


def _ncc(n, se, sv, see, sev, svv):
    vee, vvv = see / n - (se / n) ** 2, svv / n - (sv / n) ** 2
    return (sev / n - se * sv / n / n) / math.sqrt(vee * vvv) if vee > 1e-9 and vvv > 1e-9 else 0.0


def block_sims(img, w, h, PH, state, skip=None):
    """The similarity, block by block (the blocks with detail), of the reference's pixels PH to the frame `img`
    (level 0) where a fit (state at level 0) places them."""
    acc = {}
    s, r, x0, y0 = state
    c, sn = s * math.cos(r), s * math.sin(r)
    nlev = len(PH[0]) - 3 if PH else 1
    blur = min(nlev - 1.0, max(0.0, math.log2(1.0 / s))) if s > 0 else 0.0
    lo = int(blur)
    hi = min(nlev - 1, lo + 1)
    t = blur - lo
    xmax, ymax = w - 1.0001, h - 1.0001
    for p in PH:  # _placed and _sample written out: this loop runs for every point of every frame
        X = c * p[0] - sn * p[1] + x0
        Y = sn * p[0] + c * p[1] + y0
        if not (0.0 <= X < xmax and 0.0 <= Y < ymax):
            continue
        xi, yi = int(X), int(Y)
        k = yi * w + xi
        if skip is not None and skip[k]:
            continue
        fx, fy = X - xi, Y - yi
        a = img[k]
        top = a + (img[k + 1] - a) * fx
        bb = img[k + w]
        v = top + (bb + (img[k + w + 1] - bb) * fx - top) * fy
        b = p[2]
        e = p[3 + lo] + (p[3 + hi] - p[3 + lo]) * t if hi != lo else p[3 + lo]
        q = acc.get(b)
        if q is None:
            q = acc[b] = [0, 0.0, 0.0, 0.0, 0.0, 0.0]
        q[0] += 1
        q[1] += e
        q[2] += v
        q[3] += e * e
        q[4] += e * v
        q[5] += v * v
    return {
        b: _ncc(*q) for b, q in acc.items() if q[0] >= BLOCK_MIN_PX and q[3] / q[0] - (q[1] / q[0]) ** 2 > BLOCK_FLAT**2
    }


def agreement(img, w, h, PH, state, skip=None):
    """How well a fit explains the frame: the median of block_sims, and how many blocks that is."""
    sims = block_sims(img, w, h, PH, state, skip)
    return (statistics.median(sims.values()) if sims else 0.0), len(sims)


def pyramid(imgs, sizes, P, state, top, skips=None, iters=8):
    """track.fit from level `top` down to level 0, each level starting where the one above ended: the state, and
    whether the fit steered at any level (where it cannot, too little of the picture matches the points there, and
    the state stays where it started)."""
    steered = False
    for lv in range(top, -1, -1):
        if len(P[lv]) < 8:
            continue
        w, h = sizes[lv]
        st, moved, _ = T.fit(imgs[lv], w, h, P[lv], lv, state, iters, None, skips[lv] if skips else None)
        if moved:
            state, steered = st, True
    return state, steered


def inverse(st, anchor):
    """The fit the other way round: state (s, r, x, y) maps a reference point p (offset from the anchor) to
    s R p + (x, y); its inverse maps the frame's points back."""
    s, r, x, y = st
    tx, ty = x - anchor[0], y - anchor[1]
    c, sn = math.cos(-r) / s, math.sin(-r) / s
    return 1 / s, -r, anchor[0] - (c * tx - sn * ty), anchor[1] - (sn * tx + c * ty)


# ----------------------------------------------------------------------------- crops
def held(a, b):
    """1 where two frames hold within HOLD_T (a caption or logo over both, flat areas). A picture shown at
    another size holds nowhere but by chance, so a crop's fit leaves these pixels out."""
    tab = bytes(1 if d <= HOLD_T else 0 for d in range(256))
    return bytes(tab[abs(x - y)] for x, y in zip(a, b))


def upside_down(img, w, h):
    return b"".join(img[(h - 1 - y) * w : (h - y) * w] for y in range(h))


def _bin(gx, gy):
    return int((math.atan2(gy, gx) + math.pi) / (2 * math.pi) * ORIENT_BINS) % ORIENT_BINS


def _orient(img, w, h, skip):
    """Each pixel's edge direction (one of ORIENT_BINS; 255 where it has no edge or is left out)."""
    out = bytearray(b"\xff" * (w * h))
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            k = y * w + x
            if skip is not None and skip[k]:
                continue
            gx, gy = img[k + 1] - img[k - 1], img[k + w] - img[k - w]
            if abs(gx) + abs(gy) >= T.GRAD_MIN:
                out[k] = _bin(gx, gy)
    return out


def search_crops(P, oth, w, h, lv, skip, smin=CROP_MIN, smax=1.0):
    """Where the reference picture lies in the other frame shown at each size from smin to smax and inside it
    (to within CROP_INSIDE): each size and place is scored by the share of the reference's edge points (level lv)
    that land on an edge of the same direction (blind to what covers part of either frame). The best
    SEARCH_KEEP, as level-0 states."""
    om = _orient(oth, w, h, skip)
    ok = [frozenset((b + d) % ORIENT_BINS for d in (-1, 0, 1)) for b in range(ORIENT_BINS)]
    if len(P) > SEARCH_POINTS:
        P = [P[int(k * len(P) / SEARCH_POINTS)] for k in range(SEARCH_POINTS)]
    Q0 = [(p[0], p[1], ok[_bin(p[5], p[6])]) for p in P]
    cx0, cy0 = (w - 1) / 2 + 0.5, (h - 1) / 2 + 0.5
    found = []
    s = smin
    while s <= smax * 1.0001:
        Q = [(s * px, s * py, good) for px, py, good in Q0]
        nx = max(0, int((w - s * w) / 2 + CROP_INSIDE * w))
        ny = max(0, int((h - s * h) / 2 + CROP_INSIDE * h))
        for oy in range(-ny, ny + 1):
            ty = cy0 + oy
            for ox in range(-nx, nx + 1):
                tx = cx0 + ox
                hit = 0
                for qx, qy, good in Q:
                    xi, yi = int(qx + tx), int(qy + ty)
                    if 0 <= xi < w and 0 <= yi < h and om[yi * w + xi] in good:
                        hit += 1
                found.append((hit, s, ox, oy))
        s *= CROP_STEP
    found.sort(key=lambda f: -f[0])
    keep = []
    for f in found:
        if all(abs(f[1] - k[1]) > 0.05 or abs(f[2] - k[2]) + abs(f[3] - k[3]) > 2 for k in keep):
            keep.append(f)
        if len(keep) >= SEARCH_KEEP:
            break
    return [(s, 0.0, T.from_level((w - 1) / 2 + ox, lv), T.from_level((h - 1) / 2 + oy, lv)) for _, s, ox, oy in keep]


class Picture:
    """A frame as the picture fitted: its edge points at every level and its spread pixels (with their values at
    the first `soft` levels, in blocks of `blocks`), the pixels of `skip` (by level) left out."""

    def __init__(
        self, imgs, sizes, skip=None, step=EDGE_STEP, spread=SPREAD_STEP, soft=None, blocks=(BLOCKS, BLOCKS_LONG)
    ):
        self.imgs, self.sizes = imgs, sizes
        self.anchor = center(sizes[0])
        sk = skip or [None] * len(sizes)
        self.P = [
            edge_points(imgs[lv], sizes[lv][0], sizes[lv][1], lv, self.anchor, max(1, step >> lv), sk[lv])
            for lv in range(len(sizes))
        ]
        n = soft or len(sizes)
        self.PH = spread_points(imgs[:n], sizes[:n], self.anchor, spread, sk[0], blocks)


def best_crop(ref, oth, skips, smin=CROP_MIN, smax=1.0):
    """The best fit of the reference picture as a crop of the other frame: (agreement, blocks, state). The
    search's best places are fitted down to level 1 and ranked on every third spread pixel; the best two are
    fitted to level 0 and measured fully."""
    top = len(ref.sizes) - 1
    w, h = ref.sizes[top]
    W0, H0 = ref.sizes[0]
    sk0 = skips[0] if skips else None
    ranked = []
    for st in search_crops(ref.P[top], oth[top], w, h, top, skips[top] if skips else None, smin, smax):
        if top >= 2:  # fitted on the levels above level 0 (shifted down one, with the state)
            st = _up(pyramid(oth[1:], ref.sizes[1:], ref.P[1:], _down(st), top - 2, skips[1:] if skips else None)[0])
        ranked.append((agreement(oth[0], W0, H0, ref.PH[::3], st, sk0)[0], st))
    ranked.sort(key=lambda x: -x[0])
    best = (0.0, 0, (1.0, 0.0) + ref.anchor)
    for _, st in ranked[:2]:
        st = pyramid(oth, ref.sizes, ref.P, st, 0, skips)[0]
        a, nb = agreement(oth[0], W0, H0, ref.PH, st, sk0)
        if a > best[0]:
            best = (a, nb, st)
    return best


def _down(st):
    """A level-0 state in level 1's coordinates: the levels above level 0 fitted as if level 1 were level 0."""
    return st[0], st[1], T.to_level(st[2], 1), T.to_level(st[3], 1)


def _up(st):
    return st[0], st[1], T.from_level(st[2], 1), T.from_level(st[3], 1)


def lined_up(img, w, h, PH, state, skip=None):
    """The closer test of a fit: each block with sharp detail (it matches the frame at least LINE_MATCH within
    LINE_REACH pixels of where the fit places it, and LINE_SHARP worse that far away) is placed to a tenth of a
    pixel; the largest set of them one similarity places to within LINE_TOL pixels. Returns (that set's blocks, how
    many blocks have sharp detail, and how far that set lies on average from where the fit placed it, in pixels)."""
    blocks = {}
    for X, Y, b, e in _placed(PH, state):
        blocks.setdefault(b, []).append((X, Y, e))
    D = {}
    sharp = 0
    for b, pts in blocks.items():
        if len(pts) < BLOCK_MIN_PX:
            continue
        grid = {}
        for dy in range(-LINE_REACH, LINE_REACH + 1):
            for dx in range(-LINE_REACH, LINE_REACH + 1):
                n = 0
                se = sv = see = sev = svv = 0.0
                for X, Y, e in pts:
                    v = _sample(img, w, h, X + dx, Y + dy, skip)
                    if v is None:
                        continue
                    n += 1
                    se += e
                    sv += v
                    see += e * e
                    sev += e * v
                    svv += v * v
                if n >= BLOCK_MIN_PX:
                    grid[(dx, dy)] = _ncc(n, se, sv, see, sev, svv)
        if (0, 0) not in grid:
            continue
        best = max(grid, key=grid.get)
        sim = grid[best]
        far = min((v for (dx, dy), v in grid.items() if max(abs(dx), abs(dy)) == LINE_REACH), default=sim)
        if sim < LINE_MATCH or sim - far < LINE_SHARP or LINE_REACH in (abs(best[0]), abs(best[1])):
            continue
        sharp += 1
        dx = best[0] + _peak(grid.get((best[0] - 1, best[1]), sim), sim, grid.get((best[0] + 1, best[1]), sim))
        dy = best[1] + _peak(grid.get((best[0], best[1] - 1), sim), sim, grid.get((best[0], best[1] + 1), sim))
        mx = sum(p[0] for p in pts) / len(pts)
        my = sum(p[1] for p in pts) / len(pts)
        D[b] = ((mx, my), (dx, dy))
    inl = consensus(D, LINE_TOL)
    off = tuple(sum(D[b][1][c] for b in inl) / len(inl) for c in (0, 1)) if inl else (0.0, 0.0)
    return inl, sharp, off


def _peak(m, z, p):
    """Where a parabola through three values one apart (minus, middle, plus) peaks, from the middle."""
    den = m - 2 * z + p
    return 0.0 if den >= 0 else 0.5 * (m - p) / den


def consensus(D, tol):
    """The largest set of blocks whose displacements D one small similarity (scale, turn, shift) explains to
    within `tol` pixels: each pair of blocks proposes one, and the one most blocks agree with is refitted on them."""
    keys = list(D)
    if len(keys) < 2:
        return keys

    def solve(use):
        n = len(use)
        cx = sum(D[b][0][0] for b in use) / n
        cy = sum(D[b][0][1] for b in use) / n
        ss = sxx = sxy = sdx = sdy = 0.0
        for b in use:
            (x, y), (dx, dy) = D[b]
            u, v = x - cx, y - cy
            ss += u * u + v * v
            sxx += u * dx + v * dy
            sxy += u * dy - v * dx
            sdx += dx
            sdy += dy
        a = sxx / ss if ss > 1e-9 else 0.0
        bb = sxy / ss if ss > 1e-9 else 0.0
        tx, ty = sdx / n, sdy / n

        def res(k):
            (x, y), (dx, dy) = D[k]
            u, v = x - cx, y - cy
            return math.hypot(dx - (a * u - bb * v + tx), dy - (bb * u + a * v + ty))

        return [k for k in keys if res(k) <= tol]

    best = []
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            inl = solve([keys[i], keys[j]])
            if len(inl) > len(best):
                best = inl
    while True:
        inl = solve(best)
        if len(inl) <= len(best):
            return best
        best = inl


def framing(before, after, sizes):
    """Whether the frame after a shot change shows the frame before's picture shown larger (the after a crop of
    the before: pushed in), smaller (pulled out) or at its own size, or another picture. `before`, `after`: the
    two frames at the cut sizes (a list by level). The whole picture is fitted (fitted_framing); where that finds
    another picture, the parts that stay in place are tested on their own (in_place). Returns the record."""
    rec = fitted_framing(before, after, sizes)
    return in_place(before, after, sizes, rec) if rec["same_framing"] is False else rec


def in_place(before, after, sizes, rec):
    """The same framing at its own size where much of the picture changes (a new outfit on the same person in the
    same place, the light changed): the whole-picture fit's agreement falls with what changed, so the parts that stay
    in place are tested alone, on smaller blocks (PLACE_BLOCKS) so most show either what stays or what changed. The
    frame after's blocks with sharp detail are looked for where they were in the frame before (lined_up with no
    motion), and the test is made against the frame turned upside down. The same framing when LINE_MIN or more line
    up, LINE_MARGIN more than by chance, in PLACE_ROWS rows of blocks or more; `rec` (the fitted test's record) then
    gives way to it, else it gains the reason."""
    W0, H0 = sizes[0]
    anchor = center(sizes[0])
    PH = spread_points(after[:1], sizes[:1], anchor, CUT_SPREAD_STEP, None, PLACE_BLOCKS)
    still = (1.0, 0.0) + anchor
    inl, sharp, (dx, dy) = lined_up(before[0], W0, H0, PH, still)
    n, across = len(inl), blocks_across(W0, H0, PLACE_BLOCKS)[0]
    test = {"lined_up": n, "sharp_blocks": sharp, "rows": len({b // across for b in inl})}
    if n >= LINE_MIN:
        test["chance"] = len(lined_up(upside_down(before[0], W0, H0), W0, H0, PH, still)[0])
    if n < LINE_MIN or n < test["chance"] + LINE_MARGIN or test["rows"] < PLACE_ROWS:
        why = f"in place, {n} of its {sharp} blocks with sharp detail line up, in {test['rows']} row(s) of blocks"
        why += f", and {test['chance']} against the frame turned upside down" if "chance" in test else ""
        return dict(rec, in_place=test, why=f"{rec['why']}; {why}")
    # the frame after's blocks lie (dx, dy) from where they were in the frame before: the frame before's picture lies
    # the other way in the frame after
    cx, cy = 0.5 - dx / W0, 0.5 - dy / H0
    return {
        "agreement": rec["agreement"],
        "blocks": rec["blocks"],
        "same_framing": True,
        "change": "same size",
        "scale": 1.0,
        "crop": [round(v, 4) for v in (cx - 0.5, cy - 0.5, cx + 0.5, cy + 0.5)],
        "offset": [round(cx - 0.5, 4), round(cy - 0.5, 4)],
        "turn": 0.0,
        "in_place": test,
    }


def fitted_framing(before, after, sizes):
    """framing() by a fit of the whole picture: the frame after as a crop of the frame before, the frame before as
    a crop of the frame after, and the two at the same size; the best fit, when it agrees (FIT_FLOOR), has the
    closer test (lined_up) against the frame turned upside down."""
    W0, H0 = sizes[0]
    sk = [held(before[lv], after[lv]) for lv in range(len(sizes))]
    tries = []
    for way, ref_imgs, oth in (("in", after, before), ("out", before, after)):
        ref = Picture(ref_imgs, sizes, sk, CUT_EDGE_STEP, CUT_SPREAD_STEP, 3)
        a, nb, st = best_crop(ref, oth, sk)
        tries.append((a, nb, st, way, ref, oth, sk))
    # at its own size (a jump cut): nothing left out, the pixels that hold are the evidence
    ref = Picture(after, sizes, None, CUT_EDGE_STEP, CUT_SPREAD_STEP, 3)
    st = pyramid(before, sizes, ref.P, (1.0, 0.0) + ref.anchor, len(sizes) - 2)[0]
    if abs(math.log(st[0])) < SCALE_SAME:
        a, nb = agreement(before[0], W0, H0, ref.PH, st)
        tries.append((a, nb, st, "same", ref, before, None))
    a, nb, st, way, ref, oth, skips = max(tries, key=lambda x: x[0])
    rec = {"agreement": round(a, 2), "blocks": nb}
    if nb < BLOCKS_MIN:
        return dict(rec, same_framing=None, why=f"only {nb} block(s) of the picture have detail to compare")
    if a < FIT_FLOOR:
        return dict(rec, same_framing=False, why=f"the best fit's agreement is {a:.2f}, under {FIT_FLOOR}")
    skip0 = skips[0] if skips else None
    inl, sharp, _ = lined_up(oth[0], W0, H0, ref.PH, st, skip0)
    n = len(inl)
    rec.update(lined_up=n, sharp_blocks=sharp)
    if n < LINE_MIN:
        return dict(
            rec,
            same_framing=False,
            why=f"{n} of its {sharp} blocks with sharp detail line up under one similarity; the same framing lines "
            f"up {LINE_MIN} or more",
        )
    # the same test against the frame turned upside down: a different picture with the same detail
    flipped = [upside_down(oth[lv], *sizes[lv]) for lv in range(len(sizes))]
    fsk = [upside_down(skips[lv], *sizes[lv]) for lv in range(len(sizes))] if skips else None
    if way == "same":
        st0 = pyramid(flipped, sizes, ref.P, (1.0, 0.0) + ref.anchor, len(sizes) - 2)[0]
    else:
        st0 = best_crop(ref, flipped, fsk)[2]
    chance = len(lined_up(flipped[0], W0, H0, ref.PH, st0, fsk[0] if fsk else None)[0])
    rec["chance"] = chance
    if n < chance + LINE_MARGIN:
        return dict(
            rec,
            same_framing=False,
            why=f"{n} blocks line up, and {chance} line up against the frame turned upside down",
        )
    s = st[0]
    if abs(math.log(s)) < SCALE_SAME:
        way = "same"
    if way == "in":  # the fit placed the frame after (the crop) in the frame before
        size, cx, cy = s, (st[2] + 0.5) / W0, (st[3] + 0.5) / H0
    elif way == "out":  # ... the frame before (the crop) in the frame after
        size, cx, cy = s, (st[2] + 0.5) / W0, (st[3] + 0.5) / H0
    else:  # where the frame before's picture lies in the frame after, at its own size
        st_inv = inverse(st, ref.anchor) if ref.imgs is after else st
        size, cx, cy = 1.0, (st_inv[2] + 0.5) / W0, (st_inv[3] + 0.5) / H0
    rec.update(
        same_framing=True,
        change={"in": "pushed in", "out": "pulled out", "same": "same size"}[way],
        # the picture after's size against the picture before's
        scale=round(1 / s if way == "in" else s if way == "out" else 1.0, 3),
        # the tighter picture's box in the wider frame (the frame before when pushed in, the frame after when
        # pulled out); at the same size, where the frame before's picture lies in the frame after
        crop=[round(v, 4) for v in (cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2)],
        offset=[round(cx - 0.5, 4), round(cy - 0.5, 4)],
        turn=round(math.degrees(st[1]), 2),
    )
    return rec


def framing_words(rec):
    """A shot change's framing, in a few words for the SHOTS line."""
    if not rec:
        return ""
    if rec.get("same_framing") is None:
        return "framing not measured: " + rec.get("why", "")
    if not rec["same_framing"]:
        return "another picture"
    if rec.get("in_place"):
        n = rec["in_place"]["lined_up"]
        return f"same framing, same size, {n} blocks in place while much of the picture changed"
    if rec["change"] == "same size":
        return "same framing, same size"
    return f"same framing {rec['change']} {max(rec['scale'], 1 / rec['scale']):.2f}x"


# ----------------------------------------------------------------------------- frame to frame
def _union(a, b):
    """Two masks ([level 0, level 1] bytes, 1 = left out, or None) as one."""
    if a is None or b is None:
        return a or b
    return [bytes(x | y for x, y in zip(p, q)) for p, q in zip(a, b)]


def step(F, i, prev, mask=None, blocks=(BLOCKS, BLOCKS_LONG)):
    """The picture of frame i+1 fitted against frame i, with what mask(i) leaves out of frame i and mask(i+1) of
    frame i+1 not looked at: (state relative to frame i at the motion size, agreement, blocks, stuck). Starts from
    `prev` (the step before) and, when that does not follow, from no motion. A fit started from the step before that
    cannot steer (too little of the picture there matches it) measures nothing: it comes back with agreement 0 and
    stuck, so the step is unresolved and a short stretch of such steps is measured across (bridge); taken as it is,
    the step before would be repeated, and over a flat picture its zoom run on frame after frame."""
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
        a, nb = agreement(imgs_b[0], W0, H0, PH, st, skb and skb[0])
        if start is prev and not steered:
            return st, 0.0, nb, True
        if best is None or a > best[1]:
            best = (st, a, nb, False)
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
    width and height), agreement, blocks, `stuck` when the fit started from the step before could not steer;
    `bridged` [i, j] when it holds the stretch from frame i to frame j measured across (the rows inside it then hold
    `inside_bridge`)."""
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
            st, ag, nb, stuck = step(F, i, prev, mask, blocks)
            rows[i] = _row(st, ag, nb, anchor, W0, H0)
            if stuck:
                rows[i]["stuck"] = True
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
    if r.get("stuck"):
        return "the fit could not steer from the step before"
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
def pieces(v, near, hold):
    """The values v cut into pieces that each go one way: a piece takes its direction where the values leave its
    start by more than `near`; its farthest point advances while they go on that way, and it ends there once they
    come back from it by more than TURN (a turn back) or make no progress of more than `near` for `hold` values (a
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
            if pf - p > TURN or k - g >= hold:
                nxt = f
                break
        if d:
            out.append((s, f))
        if nxt is None:
            break
        s = nxt
    return out


def moves(path, known, pts, a, dt, aspect):
    """The path cut into moves, in each stretch of measured steps, each of the picture's place across (X, a share of
    the width), its place down (Y, of the height) and its size (the log of its scale) on its own: smoothed over
    SMOOTH_S, cut into pieces that go one way (pieces(): ended by a turn back or a hold of HOLD_S), each piece timed
    from the last frame the path is still at its start to the first it reaches its end (to within the path's own
    noise: three times the robust spread of the path around its smoothed course, and at least a tenth of MOVE_MIN)
    and a move when it goes at least MOVE_MIN, at any speed, over its piece and over those times. An across move and
    a down move that each overlap the other by more than half of their own length are one place move (axes "xy")
    over both; otherwise each is a place move of its own axis. A place move that mostly lies inside a zoom about a
    point in the frame is that zoom's own shift and is left out. Each move: kind, axes (a place move), when, how it
    changes the picture (change()), and `at`, its first and last path index."""
    k = max(3, int(round(SMOOTH_S / dt)) | 1)
    hold = max(1, int(round(HOLD_S / dt)))
    found = []
    for r0, r1 in runs_of(known):
        for axis in ("x", "y", "z"):
            raw = [p[2] if axis == "x" else p[3] if axis == "y" else math.log(p[0]) for p in path[r0 : r1 + 1]]
            sm = smooth(raw, k)
            noise = 1.4826 * statistics.median(abs(p - q) for p, q in zip(raw, sm))
            near = max(MOVE_MIN / 10, 3 * noise)
            for i, j in pieces(sm, near, hold):
                L = raw[j] - raw[i]
                if abs(L) < MOVE_MIN:
                    continue
                gone = [(raw[q] - raw[i]) * (1 if L > 0 else -1) for q in range(i, j + 1)]
                st = max(q for q in range(len(gone)) if gone[q] <= near)
                en = min(q for q in range(st, len(gone)) if gone[q] >= abs(L) - near or q == len(gone) - 1)
                if en > st and gone[en] - gone[st] >= MOVE_MIN:  # over its own times, too
                    found.append((axis, r0 + i + st, r0 + i + en))
    xs = [f[1:] for f in found if f[0] == "x"]
    ys = [f[1:] for f in found if f[0] == "y"]
    spans = [("zoom", None) + f[1:] for f in found if f[0] == "z"]
    paired = set()  # the down moves paired with an across move
    for x0, x1 in xs:
        for n, (y0, y1) in enumerate(ys):
            ov = min(x1, y1) - max(x0, y0)
            if n not in paired and 2 * ov > x1 - x0 and 2 * ov > y1 - y0:
                paired.add(n)
                spans.append(("place", "xy", min(x0, y0), max(x1, y1)))
                break
        else:
            spans.append(("place", "x", x0, x1))
    spans += [("place", "y", y0, y1) for n, (y0, y1) in enumerate(ys) if n not in paired]
    out = []
    for kind, axes, m0, m1 in spans:
        mv = {
            "kind": kind,
            **({"axes": axes} if axes else {}),
            "from": round(pts[a + m0], 3),
            "to": round(pts[a + m1], 3),
        }
        mv.update(change(path[m0], path[m1], aspect))
        mv["at"] = [m0, m1]
        if any(known[x] != "step" for x in range(m0, m1)):
            mv["partly_across"] = True
        out.append(mv)
    zooms = [mv for mv in out if mv["kind"] == "zoom" and _about_inside(mv)]

    def inside_zoom(mv):
        m, q = mv["at"]
        return any(sum(1 for x in range(m, q) if z["at"][0] <= x < z["at"][1]) * 2 > q - m for z in zooms)

    out = [mv for mv in out if mv["kind"] == "zoom" or not inside_zoom(mv)]
    return sorted(out, key=lambda mv: (mv["from"], mv["kind"], mv.get("axes", "")))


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
def _quad_dev(v, m, h):
    """How far v[m] lies from the quadratic fitted (least squares) to v[m-h .. m+h]: Savitzky-Golay's center
    weights."""
    den = (2 * h - 1) * (2 * h + 1) * (2 * h + 3)
    fit = sum((3 * (3 * h * h + 3 * h - 1) - 15 * j * j) * v[m + j] for j in range(-h, h + 1)) / den
    return v[m] - fit


def wobble(chans, m, h):
    """How far the path (X, Y, log of the scale) at m strays from its smooth course: the quadratic fitted over
    m-h .. m+h in each. Returns the deviations (x, y, log of the scale)."""
    return [_quad_dev(v, m, h) for v in chans]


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


def cadence(path, runs):
    """A frame-rate cadence in the runs of fitted steps: a picture made at one frame rate and shown at another moves
    on unevenly but regularly, by a step about twice as long (a frame left out) or by none (a frame shown twice)
    every few frames. Found when, of the measurable steps (step_ratios; at least CADENCE_STEPS), at least half are
    normal (NORMAL_STEP), at least CADENCE_MIN and CADENCE_SHARE of them are long (LONG_STEP) or repeated (within
    REPEATED_STEP of none), as many as CADENCE_RECUR of one every median gap would make or more, and CADENCE_REGULAR
    of the gaps between successive ones lie within a frame of their median gap. Returns {kind: "long" or "repeated",
    every: that gap in frames, steps: how many, measured: how many steps were measurable} with `at`, the steps' path
    indices, or None."""
    per_run = [step_ratios(path, r0, r1) for r0, r1 in runs]
    ratios = {i: r for rr in per_run for i, r in rr.items()}
    n = len(ratios)
    if n < CADENCE_STEPS or sum(1 for r in ratios.values() if NORMAL_STEP[0] <= r <= NORMAL_STEP[1]) < n / 2:
        return None
    for kind, odd in (
        ("long", lambda r: LONG_STEP[0] <= r <= LONG_STEP[1]),
        ("repeated", lambda r: abs(r) <= REPEATED_STEP),
    ):
        at = sorted(i for i, r in ratios.items() if odd(r))
        gaps = []
        for rr in per_run:
            mine = sorted(i for i, r in rr.items() if odd(r))
            gaps += [y - x for x, y in zip(mine, mine[1:])]
        if len(at) < max(CADENCE_MIN, CADENCE_SHARE * n) or not gaps:
            continue
        mid = statistics.median(gaps)
        recurs = len(at) >= CADENCE_RECUR * n / mid
        if recurs and sum(1 for g in gaps if abs(g - mid) <= 1) >= CADENCE_REGULAR * len(gaps):
            return {"kind": kind, "every": int(mid + 0.5), "steps": len(at), "measured": n, "at": set(at)}
    return None


def retimed(path, r0, r1, cad):
    """A run of the path (r0 .. r1) with its frame-rate cadence taken out: at each long step the frame left out put
    back (halfway in place, the geometric mean in size), at each repeated step the second frame dropped. Returns
    (state, put back) pairs."""
    seq = [(path[r0], False)]
    for i in range(r0, r1):
        if cad and i in cad["at"]:
            if cad["kind"] == "repeated":
                continue
            p, q = path[i], path[i + 1]
            seq.append(((math.sqrt(p[0] * q[0]),) + tuple((p[c] + q[c]) / 2 for c in (1, 2, 3)), True))
        seq.append((path[i + 1], False))
    return seq


def shake_of(path, known, dt):
    """How far the path strays from its smooth course (a quadratic fitted over SMOOTH_S around each frame, which
    follows a move's easing), only where every step around the frame is fitted, as a robust spread (1.4826 x the
    median deviation, so a short burst such as a whip or the start of a fast zoom does not count): the place (a
    share of the frame) and the size (the scale's log). A measured frame-rate cadence (cadence()) is taken out first
    (retimed(), the frames put back not counted); nowhere else is any unevenness allowed for. Returns (shake,
    cadence)."""
    runs = runs_of(known, lambda k: k == "step")
    cad = cadence(path, runs)
    h = max(5, int(round(SMOOTH_S / dt)) | 1) // 2
    dev_t, dev_z = [], []
    for r0, r1 in runs:
        seq = retimed(path, r0, r1, cad)
        X = [p[2] for p, _ in seq]
        Y = [p[3] for p, _ in seq]
        Z = [math.log(p[0]) for p, _ in seq]
        for m in range(h, len(seq) - h):
            if seq[m][1]:
                continue
            rx, ry, rz = wobble((X, Y, Z), m, h)
            dev_t.append(math.hypot(rx, ry))
            dev_z.append(abs(rz))
    enough = len(dev_t) >= 3
    shake = {
        "place": round(1.4826 * statistics.median(dev_t), 5) if enough else None,
        "scale": round(1.4826 * statistics.median(dev_z), 5) if enough else None,
    }
    if cad:
        cad = {k: v for k, v in cad.items() if k != "at"}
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
    than the corners), or else at the frame of the stretch the path moves it farthest, with that frame where it was
    (here) and where the path moved it (there): it holds still when it matches as well as CELL_MATCH here and
    CELL_BETTER better than there, moves with the fit the other way round, and does neither when it matches as well
    as CELL_MATCH in neither place. Returns (k, j, cells with detail, held, with the fit, neither) per check, path
    indices and sets of cells."""
    W0, H0 = F.msizes[0]
    anchor = center(F.msizes[0])
    still = (1.0, 0.0) + anchor
    every = max(1, int(round(CHECK_EVERY_S / dt)))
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
            # it moves it farthest
            mid = {c: ((c % W0) * CELL_PX + half - anchor[0], (c // W0) * CELL_PX + half - anchor[1]) for c in cells}
            far = {c: (0.0, j) for c in cells}
            at = {}
            for m in range(k + 1, r1 + 1):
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
    """One shot's camera (frames a to b) from the frame-to-frame rows: its path, moves, shake and unresolved
    stretches, and the picture's evidence along the path (picture()), for the shot and for each move; `mask` as
    motion() takes it, the parts it leaves out not looked at. Steadiness from the path alone: locked with no move and
    the path staying within MOVE_MIN, handheld with either shake at SHAKE or more, else smooth; not measured with
    more than UNRESOLVED_MOST of the shot unresolved or too few fitted frames in a row."""
    aspect = info["width"] / info["height"]
    if b - a < 3:  # a path needs four frames to tell its course from its shake
        n = b - a + 1
        return {"measured": False, "why": f"too short to measure: it holds {n} frame{'s' * (n > 1)}", "frames": n}
    dt = statistics.median(pts[k + 1] - pts[k] for k in range(a, b))
    path, known, unresolved = chain(rows, a, b, pts, aspect)
    measured = sum(1 for k in known if k)
    rec = {"measured": True, "unresolved": unresolved}
    if measured < 2:
        return dict(rec, measured=False, why="the fit follows the picture nowhere in the shot")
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
    rec["shake"], rec["cadence"] = shake_of(path, known, dt)
    spread = max(max(X) - min(X), max(Y) - min(Y), max(lnS) - min(lnS))
    rec["drift"] = round(spread, 4)  # the most the picture's place (share) or size (log) ranges over the shot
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
    elif not rec["moves"] and spread <= MOVE_MIN:
        rec["steady"] = "locked"
    else:
        rec["steady"] = "smooth"
    return rec


# ----------------------------------------------------------------------------- in words
def move_words(mv):
    """One move in words: a push in or pull out (how much, toward the point it grows about when that point is in
    the frame), or the camera's pan, tilt or both (the picture moves the other way; how much of the frame)."""
    if mv["kind"] == "zoom":
        s = mv["scale"]
        where = f" toward {mv['about'][0]:.2f},{mv['about'][1]:.2f}" if _about_inside(mv) else ""
        what = f"{'push in' if s > 1 else 'pull out'} {max(s, 1 / s):.2f}x{where}"
    else:
        dx, dy = mv["shift"]
        parts = []
        if "x" in mv["axes"]:
            parts.append(f"pan {'right' if dx < 0 else 'left'} {abs(dx):.2f}")
        if "y" in mv["axes"]:
            parts.append(f"tilt {'up' if dy > 0 else 'down'} {abs(dy):.2f}")
        what = " and ".join(parts)
    out = f"{what} {fmt_t(mv['from'])}-{fmt_t(mv['to'])} s"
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
        what = "a step twice as long" if cad["kind"] == "long" else "a repeated frame"
        out += f"; frame-rate cadence: {what} every {cad['every']} frames, {cad['steps']} of {cad['measured']} steps"
    return out


def camera_words(cam, most=None, what="camera (whole picture)"):
    """A shot's camera in a few words (the SHOTS line, a ledger item's summary): `what` was measured, its
    steadiness with both shakes, the moves in time order (the `most` largest), each with the shares of the
    picture's detail that move with the fit and that hold still while it moves, the picture's shares over the shot,
    the unresolved stretches."""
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
    elif st == "smooth" and not cam["moves"]:
        head = f"smooth (drift {cam['drift']:.2f} without a move; {shake_words(cam)})"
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


class Background:
    """A function run in a thread: its Python work goes on while the caller waits on ffmpeg. result() waits for
    it and raises what it raised (an error it stopped on included)."""

    def __init__(self, fn, *args):
        self.out, self.err = None, None

        def go():
            try:
                self.out = fn(*args)
            except BaseException as e:  # noqa: BLE001  (handed to the caller as it is)
                self.err = e

        self.thread = threading.Thread(target=go, daemon=True)
        self.thread.start()

    def result(self):
        self.thread.join()
        if self.err is not None:
            raise self.err
        return self.out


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
    return framings, [shot_camera(rows, a, b, pts, info, F) for a, b in spans]


def zoom_values(name, s, words=("push in", "pull out")):
    """A change of size as two values: the scale itself (over 1: larger) and how many times larger or smaller,
    named by its direction (`push in` 1.56x, `pull out` 1.56x), so a number given with the wrong direction is
    told by the name it agrees with."""
    way = words[0] if s > 1 else words[1]
    return [("scale", f"{name}scale (over 1: larger)", s), ("scale", f"{name}{way}", round(max(s, 1 / s), 3))]


def shift_values(name, dx, dy, camera=True, axes="xy"):
    """The picture's shift as values: signed (right and down positive) and, as the words give it, each amount named
    by its direction: the camera's way (the picture moving left is a pan right, moving down a tilt up), or the
    offset's own (right, left, down, up) when `camera` is False; only along `axes` (x across, y down). Each carries
    its way (ledger.WAYS): a number written with a sign is compared only with the signed ones, one without only
    with the named ones."""
    if camera:
        side, vert = ("pan right" if dx < 0 else "pan left"), ("tilt up" if dy > 0 else "tilt down")
    else:
        side, vert = ("right" if dx >= 0 else "left"), ("down" if dy >= 0 else "up")
    signed = [
        ("share", f"{name}picture shift x (right +)" if camera else f"{name}x (right +)", dx, "signed"),
        ("share", f"{name}picture shift y (down +)" if camera else f"{name}y (down +)", dy, "signed"),
    ]
    named = [("share", f"{name}{side}", abs(dx), "named"), ("share", f"{name}{vert}", abs(dy), "named")]
    return [v for v, ax in zip(signed + named, "xyxy") if ax in axes]


def framing_values(rec):
    """A shot change's framing as (kind, name, value), for its ledger item: whether it is the same framing, the
    picture after's scale against the picture before's with how many times larger or smaller named by its
    direction (`pushed in` 1.56, `pulled out` 1.56, `same size` 1), the crop box and its offset from the frame's
    middle (signed, and each amount named by its direction); found by the parts in place, how many blocks are; not
    measured for too few blocks with detail, how many there are."""
    if not rec or rec.get("same_framing") is None:
        return [("count", "blocks with detail", rec["blocks"])] if rec and "blocks" in rec else []
    out = [("count", "same framing", 1 if rec["same_framing"] else 0)]
    if rec["same_framing"] and rec.get("in_place"):
        out.append(("count", "blocks in place", rec["in_place"]["lined_up"]))
    if rec["same_framing"]:
        s = rec["scale"]
        out.append(("scale", "scale (the picture after against before; over 1: pushed in)", s))
        out.append(("scale", rec["change"], round(max(s, 1 / s), 3)))
        out += [("share", name, v) for name, v in zip(("crop x0", "crop y0", "crop x1", "crop y1"), rec["crop"])]
        out += shift_values("offset ", *rec["offset"], camera=False)
    return out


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
    and down positive) with the pan and tilt it makes, named the camera's way (zoom_values, shift_values); the
    drift, both shakes, the share unresolved when the steadiness is not measured for it, a frame-rate cadence's
    counts, the picture's shares and boxes; each move's times, its scale or its shift along its axes, the point it
    grows about, and the shares that move with the fit and that hold still while it moves; each unresolved
    stretch's times. Every number camera_words prints is one of them."""
    if not cam or not cam.get("measured"):
        return [("count", "frames", cam["frames"])] if cam and "frames" in cam else []
    out = zoom_values("", cam["scale"], ("pushed in over the shot", "pulled out over the shot"))
    out += shift_values("", *cam["shift"])
    out += [
        ("share", "drift", cam["drift"]),
        ("share", "shake (place)", cam["shake"]["place"]),
        ("share", "shake (size)", cam["shake"]["scale"]),
    ]
    if cam.get("steady") is None and cam["unresolved_share"] > UNRESOLVED_MOST:
        out.append(("share", "unresolved share", cam["unresolved_share"]))
    cad = cam.get("cadence")
    if cad:
        out += [
            ("count", f"cadence: frames between {cad['kind']} steps", cad["every"]),
            ("count", f"{cad['kind']} steps", cad["steps"]),
            ("count", "steps measured", cad["measured"]),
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
        else:
            out += shift_values(f"move {k} ", *mv["shift"], axes=mv["axes"])
        if mv.get("picture"):
            out += [
                ("share", f"move {k} with the fit", mv["picture"]["with"]),
                ("share", f"move {k} held", mv["picture"]["held"]),
            ]
    for k, u in enumerate(cam["unresolved"], 1):
        out += [("time", f"unresolved {k} from", u["from"]), ("time", f"unresolved {k} to", u["to"])]
    return out
