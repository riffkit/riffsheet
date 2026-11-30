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


def item(id_, kind, time, summary, values=None):
    """One ledger item: its id, its kind, its time range in seconds [a, b] and a one-line summary; `values`, the
    numbers it measured by name, which a statement citing it as measured is checked against (the numbers left out:
    a value not measured, or not a number)."""
    a, b = time
    out = {"id": id_, "kind": kind, "time": [round(float(a), 3), round(float(b), 3)], "summary": summary}
    nums = {k: v for k, v in (values or {}).items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    if nums:
        out["values"] = nums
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
