"""The ledger: every measured item an analysis has to account for, with an id.

`scan` writes the first items (cuts, flashes, lines, loudness events, split layouts, sound windows); the
follow-up commands (`text`, `element`, `track`) add theirs. `build` lists the items the judgment does not yet
account for: an item is accounted for when a source mark cites its id, or the judgment lists it under `skip`
with a reason.

Ids name the kind and the item: `cut:3`, `flash:1`, `state:<region>:T4`, `line:L7`, `graphic:<name>`,
`loud:12`, `move:<name>:2`, `split:1`, `sound:5`, `camera:S2` (a shot's camera).
"""

import os

from .scandir import locked
from .util import read_json, write_json

LEDGER = "ledger.json"


def ledger_path(scan_dir):
    return os.path.join(scan_dir, LEDGER)


def load(scan_dir):
    """The ledger's items, in order; none when the scan wrote no ledger."""
    path = ledger_path(scan_dir)
    return read_json(path, "ledger") if os.path.exists(path) else []


# what a measured value is: a number of a measured statement is compared only with values of its own kind
VALUE_KINDS = (
    "time",  # seconds
    "db",  # a level or a step in dB
    "share",  # a fraction: of the frame's width or height (a place, a size, a shift), of a whole, an opacity
    "scale",  # how many times as large (a zoom), as SHOTS prints it with x
    "angle",  # degrees (a turn), clockwise positive where signed
    "count",  # a whole number: frames, pixels, words, hits
    "rate",  # per second
    "color",  # #RRGGBB
)
# how an amount with a direction keeps it: `signed`, its sign gives the direction, as its name says which way is
# positive (`picture shift x (right +)`); or `named`, a size with no sign, the direction in its name (`pan left`). A
# number written with a sign is compared only with signed amounts, one without a sign only with named ones (and
# each with every value that has no direction), so the value a number agrees with names the way that was measured
WAYS = ("signed", "named")


def item(id_, kind, time, summary, values=None):
    """One ledger item: its id, its kind, its time range in seconds [a, b] and a one-line summary; `values`, the
    numbers it measured, as (kind, name, value) or, for an amount with a direction, (kind, name, value, way) with
    way one of WAYS; kind one of VALUE_KINDS. A statement citing it as measured is checked against them. Kept as
    {"name", "kind", "value"} (and "way"), in order; a value not measured (not a number) is left out."""
    a, b = time
    out = {"id": id_, "kind": kind, "time": [round(float(a), 3), round(float(b), 3)], "summary": summary}
    vals = []
    for k, name, v, *way in values or ():
        if k not in VALUE_KINDS:
            raise ValueError(f"value {name!r} of {id_}: kind {k!r} is not one of {', '.join(VALUE_KINDS)}")
        if way and way[0] not in WAYS:
            raise ValueError(f"value {name!r} of {id_}: way {way[0]!r} is not one of {', '.join(WAYS)}")
        if isinstance(v, (int, float)) and not isinstance(v, bool) or k == "color" and isinstance(v, str):
            vals.append({"name": name, "kind": k, "value": v, **({"way": way[0]} if way else {})})
    if vals:
        out["values"] = vals
    return out


def replace(scan_dir, items):
    """Write the ledger anew (scan does this: a new scan starts the analysis over)."""
    write_json(ledger_path(scan_dir), list(items), indent=1, ensure_ascii=False)


def add(scan_dir, items, prefix=None):
    """Add a follow-up command's items. With `prefix`, the items whose id starts with it are first removed,
    so running the same command again on the same region replaces what it added before. Read, changed and
    written under a lock: agents run several follow-up commands at once on one scan folder."""
    with locked(ledger_path(scan_dir) + ".lock"):
        kept = [it for it in load(scan_dir) if prefix is None or not it["id"].startswith(prefix)]
        seen = {it["id"] for it in kept}
        for it in items:
            if it["id"] in seen:
                raise ValueError(f"ledger id given twice: {it['id']}")
            seen.add(it["id"])
            kept.append(it)
        replace(scan_dir, kept)
    return kept


def put(scan_dir, items, ids=()):
    """Add items, each replacing the item of the same id, after removing the items of `ids` (a follow-up
    command run again under the same name replaces its one item, or removes it when it measured nothing this
    time: a prefix would also take `graphic:card2` along with `graphic:card`)."""
    ids = set(ids) | {it["id"] for it in items}
    with locked(ledger_path(scan_dir) + ".lock"):
        kept = [it for it in load(scan_dir) if it["id"] not in ids] + list(items)
        replace(scan_dir, kept)
    return kept


def by_id(scan_dir):
    return {it["id"]: it for it in load(scan_dir)}
