"""The views a `seen` source mark cites: the tool's pictures of moments and windows, by the names the tool prints.

A `zoom` page and a shot frame show moments; a `frames`, `mouth`, `text`, `track` or `camera` sheet shows a window.
The marks themselves, and what `build` checks of them, are in sources.py."""

import os

from .util import read_json


def view_name(path):
    """A view's name: its file name without a trailing `.jpg`. Not os.path.splitext: the name carries times
    and boxes (`zoom_3.80_30-70-60-100`), so its last dot is not an extension."""
    name = os.path.basename(path.strip())
    return name[:-4] if name.lower().endswith(".jpg") else name


def confirm_views(idx, pts, d=None):
    """The views this scan folder holds, by name: zoom pages (each with its own moments), shot frames (their
    frame's moment), and `frames`, `mouth`, `text`, `track` and `camera` sheets (the window they show; a page of a
    `camera` sheet, the times of its own frames)."""
    views = {}
    for f in idx.get("followups", []):
        if f.get("cmd") != "zoom":
            continue
        cell = f.get("cell")
        times = f.get("times") or [pts[i] for i in f.get("frames", []) if 0 <= i < len(pts)]
        for im in f.get("images", []):  # a page shows only its own moments (older scans: all of them)
            views[view_name(im["path"])] = {
                "image": im["path"],
                "times": im.get("times") or times,
                "box": f.get("box"),
                "long_side": max(cell) if cell else None,
            }
    for sh in idx.get("shots", []):
        if sh.get("image"):
            views[view_name(sh["image"])] = {
                "image": sh["image"],
                "times": [sh["rep_t"]],
                "box": None,
                "long_side": None,
            }
    for f in idx.get("followups", []):  # every frame of a window, or each word and pause of one
        span = f.get("window")
        if f.get("cmd") == "text" and d and f.get("json"):
            p = os.path.join(d, f["json"])
            span = read_json(p, "region file").get("window") if os.path.exists(p) else None
        if f.get("cmd") in ("frames", "mouth", "text", "track", "camera") and span:
            for im in f.get("images", []):  # a `camera` page spans only its own frames
                views[view_name(im["path"])] = {
                    "image": im["path"],
                    "span": [round(x, 3) for x in im.get("span") or span],
                    "box": f.get("box"),
                    "sheet": f["cmd"],
                }
    return views
