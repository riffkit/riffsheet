"""States of a text region over a still picture: holds, the frames between them, and the layers on both sides.

Where the picture behind holds still, everything in the region holds too, so what holds cannot tell a drawn
layer from the picture. What tells them apart is the picture behind with no layer on it: per cell, the frame
of the stretch where the cell holds the least edge energy (a drawn layer adds strokes, so its least drawn
moment is the picture alone). A frame's layer is then the pixels that differ from that picture.

1. Holds: runs of frames that show one picture (fewer pixels than the smallest layer change change, and few
   move at all: a fade is no hold). The frames
   between two holds each differ from both neighbours: an entrance or exit animation, a word shown for a frame,
   or a blank.
2. Two holds are one display when their layers are the same (nothing gone, nothing new), or when the later
   layer is the earlier one moved, scaled or faded: the two layers keep one shape (the same aspect), the fit
   that takes one box onto the other correlates, and the later layer lies inside the earlier one carried by
   the fit (a word added beside it is no animation).
3. Each frame between two displays is measured against the layer of each: a frame whose layer lies inside
   the next display's layer (part of it: a wipe, a fade, a first frame) or is that layer carried by a fit is
   its arrival; the same against the display before is its departure. A frame with no layer is a blank. The
   departure runs on from the display before, the arrival back from the display after; a blank frame stops
   either, and the frames left between are displays of their own: a word shown for a frame, or a pose of an
   animation the fit did not match (its first frame, scaled far past the layer it brings); they are marked so
   the agent reads them."""

import math

from .util import _pc, above

CELL = 8  # side of the cells (analysis px) the picture behind is chosen in
EDGE_STEP = 24  # a gray step this large between neighbouring pixels counts toward a cell's edge energy
SAME_ASPECT = 1.25  # a layer moved, scaled or faded keeps its aspect within this factor
FIT_MIN = 0.7  # normalized correlation from which a layer carried by the fit is the same layer
FIT_SAME = 0.85  # ... and, where the fit hardly moves or scales it (under 10%, 2 px) yet strokes are new, from this
NEAR_SCALE = 1.1
FIT_POSE = 0.5  # ... and from which a frame between two holds is a pose of an animation, given nothing outside
OUTSIDE_MAX = 0.15  # a layer carried by the fit leaves at most this share of the other layer outside it
PART_MIN = 0.15  # a frame showing at least this share of a layer, and little else, shows part of it
FIT_POINTS = 240  # pixels of a layer, and around it, the fit correlates
FIT_REACH = 2  # ... reaching this many px past the layer
SCALE_STEP = 1.04  # scales tried around the one the boxes give
SCALE_TRIES = 3  # ... this many steps either way
SHIFT_TRIES = 2  # shifts (analysis px) tried around the one the boxes give
MOVE_MAX = 2  # a frame holds while fewer than this many times the smallest layer change of its pixels move at all
HOLDS_MIN = 3  # a still stretch holds again and again: at least this many holds
DRIFT_PX = 2  # two holds whose whole region differs by a shift of at most this many analysis px are one picture


def _ones(n):
    return int.from_bytes(b"\x01" * n, "big")


class StillStates:
    """The displays of a region over frames [s, e] of one still stretch. `G` are the region's gray frames at
    the analysis size (aw x ah), `hi` the per-frame masks of pixels that changed by more than the layer
    threshold from the frame before, `T` the smallest layer change in pixels."""

    def __init__(self, G, aw, ah, s, e, hi, lo, chg_t, T):
        self.G, self.aw, self.ah, self.s, self.e = G, aw, ah, s, e
        self.n = aw * ah
        self.hi, self.lo, self.T, self.chg_t = hi, lo, T, chg_t
        self.tab = above(chg_t)
        self.encache, self.bg = {}, None

    # ---- the picture behind and the layer
    def energy(self, f):
        if f not in self.encache:
            aw, ah, g = self.aw, self.ah, self.G[f]
            gc = (aw + CELL - 1) // CELL
            e = [0] * (gc * ((ah + CELL - 1) // CELL))
            for y in range(ah - 1):
                row, nxt, cy = g[y * aw : (y + 1) * aw], g[(y + 1) * aw : (y + 2) * aw], (y // CELL) * gc
                for x in range(aw - 1):
                    v = abs(row[x + 1] - row[x]) + abs(nxt[x] - row[x])
                    if v > EDGE_STEP:
                        e[cy + x // CELL] += v
            self.encache[f] = e
        return self.encache[f]

    def background(self):
        if self.bg is None:
            aw, ah = self.aw, self.ah
            gc = (aw + CELL - 1) // CELL
            frs = list(range(self.s, self.e + 1))
            mid = (self.s + self.e) // 2
            es = {f: self.energy(f) for f in frs}
            bg = bytearray(self.n)
            for c in range(len(es[frs[0]])):
                f = min(frs, key=lambda q: (es[q][c], abs(q - mid)))
                cy, cx = divmod(c, gc)
                x0, x1 = cx * CELL, min(aw, cx * CELL + CELL)
                for y in range(cy * CELL, min(ah, cy * CELL + CELL)):
                    bg[y * aw + x0 : y * aw + x1] = self.G[f][y * aw + x0 : y * aw + x1]
            self.bg = bytes(bg)
        return self.bg

    def layer(self, f):
        bg = self.background()
        return int.from_bytes(bytes(abs(p - q) for p, q in zip(self.G[f], bg)).translate(self.tab), "big")

    def differ(self, f0, f1):
        return int.from_bytes(bytes(abs(p - q) for p, q in zip(self.G[f0], self.G[f1])).translate(self.tab), "big")

    # ---- the fit of one layer onto another
    def box(self, M):
        mb = M.to_bytes(self.n, "big")
        ks = [k for k in range(self.n) if mb[k]]
        if not ks:
            return None
        ys = [k // self.aw for k in ks]
        xs = [k % self.aw for k in ks]
        return min(xs), min(ys), max(xs) + 1, max(ys) + 1

    def fit(self, L0, f0, L1, f1):
        """Layer L1 (frame f1) as layer L0 (frame f0) moved, scaled or faded: (correlation, scale, pixels of L1
        outside L0 carried by the fit), or None when the two do not keep one shape."""
        b0, b1 = self.box(L0), self.box(L1)
        if not b0 or not b1 or _pc(L0) < self.T or _pc(L1) < self.T:
            return None
        w0, h0, w1, h1 = b0[2] - b0[0], b0[3] - b0[1], b1[2] - b1[0], b1[3] - b1[1]
        if abs(math.log((w0 / h0) / (w1 / h1))) > math.log(SAME_ASPECT):
            return None
        aw, ah = self.aw, self.ah
        cx, cy = (b0[0] + b0[2]) / 2, (b0[1] + b0[3]) / 2
        s0 = math.sqrt((w1 * h1) / (w0 * h0))
        dx0, dy0 = round((b1[0] + b1[2]) / 2 - cx), round((b1[1] + b1[3]) / 2 - cy)
        mb = L0.to_bytes(self.n, "big")
        ks = [k for k in range(self.n) if mb[k]]
        # the layer's pixels and those around them: a layer of one level (an outline) has its contrast only
        # against what lies beside it
        near = bytearray(mb)
        for k in ks:
            y, x = divmod(k, aw)
            for yy in range(max(0, y - FIT_REACH), min(ah, y + FIT_REACH + 1)):
                near[yy * aw + max(0, x - FIT_REACH) : yy * aw + min(aw, x + FIT_REACH + 1)] = b"\x01" * (
                    min(aw, x + FIT_REACH + 1) - max(0, x - FIT_REACH)
                )
        kn = [k for k in range(self.n) if near[k]]
        step = max(1.0, len(kn) / FIT_POINTS)
        pts = [kn[int(i * step)] for i in range(int(len(kn) / step))]
        g0, g1 = self.G[f0], self.G[f1]
        tv = [g0[k] for k in pts]
        mt = sum(tv) / len(tv)
        st = math.sqrt(sum((v - mt) ** 2 for v in tv)) or 1.0
        rel = [(k % aw - cx, k // aw - cy) for k in pts]

        def score(sc, dx, dy):
            vals = []
            for x, y in rel:
                X, Y = round(cx + dx + sc * x), round(cy + dy + sc * y)
                if not (0 <= X < aw and 0 <= Y < ah):
                    return -1.0
                vals.append(g1[Y * aw + X])
            mv = sum(vals) / len(vals)
            sv = math.sqrt(sum((q - mv) ** 2 for q in vals))
            return sum((a - mt) * (b - mv) for a, b in zip(tv, vals)) / (st * sv) if sv > 1e-6 else 0.0

        best = (-1.0, s0, dx0, dy0)
        for k in range(-SCALE_TRIES, SCALE_TRIES + 1):
            sc = s0 * SCALE_STEP**k
            for dy in range(dy0 - SHIFT_TRIES, dy0 + SHIFT_TRIES + 1):
                for dx in range(dx0 - SHIFT_TRIES, dx0 + SHIFT_TRIES + 1):
                    v = score(sc, dx, dy)
                    if v > best[0]:
                        best = (v, sc, dx, dy)
        r, sc, dx, dy = best
        rad = max(1, math.ceil(sc))
        W = bytearray(self.n)
        for k in ks:
            X, Y = round(cx + dx + sc * (k % aw - cx)), round(cy + dy + sc * (k // aw - cy))
            x0, x1 = max(0, X - rad), min(aw, X + rad + 1)
            for yy in range(max(0, Y - rad), min(ah, Y + rad + 1)):
                if x1 > x0:
                    W[yy * aw + x0 : yy * aw + x1] = b"\x01" * (x1 - x0)
        return (
            r,
            sc,
            _pc(L1 & ~int.from_bytes(bytes(W), "big")),
            dx - dx0 + round((b1[0] + b1[2]) / 2 - cx),
            dy - dy0 + round((b1[1] + b1[3]) / 2 - cy),
        )

    def carried(self, r, L1):
        return r is not None and r[0] >= FIT_MIN and r[2] < max(self.T, OUTSIDE_MAX * _pc(L1))

    # ---- holds and displays
    def holds(self):
        fr = list(range(self.s, self.e + 1))
        moves = {t for t in fr[1:] if not quiet(self.hi[t], self.lo[t], self.T)}
        out, i = [], 0
        while i < len(fr):
            j = i
            while j + 1 < len(fr) and fr[j + 1] not in moves:
                j += 1
            if j > i:
                out.append((fr[i], fr[j]))
            i = j + 1
        return out

    def same(self, X, h):
        """Is hold h the display X continued? (same, why)"""
        xb, y0 = X["holds"][-1][1], h[0]
        LX, LY = self.layer(xb), self.layer(y0)
        gone, new = _pc(LX & self.differ(xb, y0)), _pc(LY & self.differ(y0, xb))
        if gone < self.T and new < self.T:
            # nothing gone or new since the hold before; nor since the display settled (a chain of small steps,
            # as a slow fade makes, adds up), unless no layer shows over the picture there at all
            ref = X["ref"]
            if ref == xb or _pc(self.layer(ref)) < self.T or _pc(LY & self.differ(y0, ref)) < self.T:
                return True, "the same layer"
        if self.shifted(xb, y0):
            return True, "the whole region moved a pixel or two (the camera drifting), the layer with it"
        r = self.fit(LX, xb, LY, y0)
        # a fit that hardly moves or scales the layer must match it closely to explain new strokes: another word
        # of the same length in the same place correlates too, only less
        near = r is not None and abs(math.log(r[1])) < math.log(NEAR_SCALE) and abs(r[3]) <= 2 and abs(r[4]) <= 2
        if self.carried(r, LY) and not (near and new >= self.T and r[0] < FIT_SAME):
            X["ref"] = y0
            return True, f"the layer moved, scaled or faded (correlation {r[0]:.2f}, scale {r[1]:.2f})"
        return False, f"{gone} px of the layer gone, {new} new"

    def shifted(self, f0, f1):
        """Does frame f1 show frame f0 moved as a whole by at most DRIFT_PX pixels (fewer than T pixels then
        differ past the layer threshold)? A camera that drifts moves everything; a layer that changes does not."""
        aw, ah, g0, g1 = self.aw, self.ah, self.G[f0], self.G[f1]
        m = DRIFT_PX
        for dy in range(-m, m + 1):
            for dx in range(-m, m + 1):
                if not (dx or dy):
                    continue
                bad = 0
                for y in range(m, ah - m):
                    r0 = g0[y * aw + m : (y + 1) * aw - m]
                    r1 = g1[(y + dy) * aw + m + dx : (y + dy + 1) * aw - m + dx]
                    bad += sum(1 for p, q in zip(r0, r1) if abs(p - q) > self.chg_t)
                    if bad >= self.T:
                        break
                if bad < self.T:
                    return True
        return False

    def classify(self, t, A, B):
        """'A' (shows the display before), 'B' (the display after), 'a'/'b' (a pose of either, weakly),
        'blank' (no layer) or 'own' for a frame t between two displays."""
        Lt = self.layer(t)
        n = _pc(Lt)
        if n < self.T:
            # no layer over the picture behind: a blank between two layers; next to a display that shows no
            # layer over it either (a caption that stays through the stretch is part of the picture chosen),
            # the same picture as that display
            for lab, d, rep in (("A", A, A and A["b"]), ("B", B, B and B["a"])):
                if d and _pc(self.layer(rep)) < self.T:
                    return lab
            return "blank"
        res = []
        for lab, d, rep in (("A", A, A and A["b"]), ("B", B, B and B["a"])):
            if not d:
                continue
            L = self.layer(rep)
            if _pc(L) < self.T:
                continue
            inside, outside = _pc(Lt & L), _pc(Lt & ~L)
            if outside < max(self.T, OUTSIDE_MAX * n) and inside >= PART_MIN * _pc(L):
                res.append((1.0 + inside / _pc(L), lab))
                continue
            r = self.fit(L, rep, Lt, t)
            if self.carried(r, Lt):
                res.append((r[0], lab))
            elif r is not None and r[0] >= FIT_POSE and r[2] < max(self.T, OUTSIDE_MAX * n):
                res.append((r[0] - 1.0, lab.lower()))
        return max(res)[1] if res else "own"

    def displays(self):
        """[(first, last, transition or None, kind, info)] over [s, e]: kind is 'hold' (a display that holds),
        'own' (shown between two holds only, matching neither) or 'blank' (no layer over the picture behind);
        info gives an 'own' or 'blank' display's layer px (the most over its frames) and the smallest change."""
        D = []
        for h in self.holds():
            if D:
                ok, _ = self.same(D[-1], h)
                if ok:
                    D[-1]["b"] = h[1]
                    D[-1]["holds"].append(h)
                    continue
            D.append({"a": h[0], "b": h[1], "holds": [h], "ref": h[1]})
        res = []
        sides = [None] + D + [None]
        for k in range(1, len(sides)):
            A, B = sides[k - 1], sides[k]
            g0 = A["b"] + 1 if A else self.s
            g1 = B["a"] - 1 if B else self.e
            cls = [[t, self.classify(t, A, B)] for t in range(g0, g1 + 1)]
            i = 0
            while i < len(cls) and cls[i][1] in ("A", "a"):
                i += 1
            j = len(cls)
            while j > i and cls[j - 1][1] in ("B", "b"):
                j -= 1
            m = j
            if A and i:
                res[-1][1] = cls[i - 1][0]
            q = i
            while q < (m if B else len(cls)):
                t, c = cls[q]
                kind = "blank" if c == "blank" else "own"
                if res and res[-1][3] == kind and res[-1][1] == t - 1 and _pc(self.hi[t]) < self.T:
                    res[-1][1] = t
                    res[-1][4]["layer_px"] = max(res[-1][4]["layer_px"], _pc(self.layer(t)))
                else:
                    res.append([t, t, None, kind, {"layer_px": _pc(self.layer(t)), "smallest_change_px": self.T}])
                q += 1
            if B:
                a0 = cls[m][0] if m < len(cls) else B["a"]
                tr = (a0, B["a"] - 1) if a0 < B["a"] else None
                res.append([a0, B["b"], tr, "hold", {}])
        return [tuple(r) for r in res]


def quiet(hi, lo, T):
    """A frame that holds: fewer than T pixels change past the layer threshold, and few move at all (a fade
    moves its pixels a little every frame; a picture that drifts, or water or a hand in a part of it, moves
    more than a layer settling does)."""
    return _pc(hi) < T and _pc(lo) < MOVE_MAX * T


def still_stretches(hi, lo, sel, cuts, T, n, gap_max, small_share, min_len):
    """Stretches of `sel` over which the picture behind holds still: holds (two or more frames that are
    `quiet`) joined by runs of at most `gap_max` changing frames that each move at most `small_share` of the
    region, never across a cut, at least `min_len` frames long and holding HOLDS_MIN times or more. `hi`, `lo` =
    per-frame masks of pixels that changed past the layer threshold, and that moved at all."""
    first, last = sel[0], sel[-1]
    q = {t: quiet(hi[t], lo[t], T) for t in range(first + 1, last + 1)}
    small = {t: _pc(lo[t]) <= small_share * n for t in range(first + 1, last + 1)}
    holds, t = [], first + 1
    while t <= last:
        if q[t] and t not in cuts:
            u = t
            while u + 1 <= last and q[u + 1] and u + 1 not in cuts:
                u += 1
            holds.append([t - 1, u])
            t = u + 1
        else:
            t += 1
    out = []
    for h in holds:
        if (
            out
            and h[0] - out[-1][1] <= gap_max + 1
            and all(small[q] and q not in cuts for q in range(out[-1][1] + 1, h[0] + 1))
        ):
            out[-1][1] = h[1]
            out[-1][2] += 1
        else:
            out.append([h[0], h[1], 1])
    # the picture is seen to hold again and again: two holds with a burst of motion between them are no such
    # evidence (a camera that drifts and pauses)
    return [(a, b) for a, b, k in out if b - a + 1 >= min_len and k >= HOLDS_MIN]
