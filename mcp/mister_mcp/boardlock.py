"""The lock on the MiSTer board: one owner at a time, with an expiry, and a queue of reservations.

State is ~/.mister/board_lock.json, so it survives a server restart. Nothing runs in the
background: every call first brings the state up to date (an expired lock ends, the head of the
queue gets the board). An owner is the name a caller gives; it is a convention between sessions,
not a credential.
"""
import json
import os
import threading
import time

from . import jobs as J
from .cores import ToolError

PATH = J.STATE / "board_lock.json"
MAX_MIN = 240                    # longest single lock, reservation or extension
CLAIM_MIN = 5                    # a reservation's turn is dropped if its owner makes no call in this time
_LOCK = threading.RLock()


def _load():
    try:
        s = json.loads(PATH.read_text(encoding="utf-8"))
        return {"holder": s.get("holder"), "queue": s.get("queue") or []}
    except FileNotFoundError:
        return {"holder": None, "queue": []}


def _save(s):
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, PATH)


def _holder(owner, purpose, minutes, now, claimed):
    return {"owner": owner, "purpose": purpose, "started": now, "expires": now + minutes * 60,
            "claimed": claimed}


def _current(now):
    """The state as of now, saved if it moved on."""
    s = _load()
    before = json.dumps(s)
    while True:
        h = s["holder"]
        if h and (now >= h["expires"] or (not h["claimed"] and now >= h["started"] + CLAIM_MIN * 60)):
            h = s["holder"] = None
        if h or not s["queue"]:
            break
        q = s["queue"].pop(0)
        s["holder"] = _holder(q["owner"], q["purpose"], q["minutes"], now, False)
    if json.dumps(s) != before:
        _save(s)
    return s


def _mins(t):
    return round(max(0, t) / 60, 1)


def _view(s, now):
    h = s["holder"]
    out = {"holder": None, "queue": []}
    if h:
        out["holder"] = {"owner": h["owner"], "purpose": h["purpose"], "minutes_left": _mins(h["expires"] - now),
                         "held_minutes": _mins(now - h["started"])}
        if not h["claimed"]:
            out["holder"]["claim_within_minutes"] = _mins(h["started"] + CLAIM_MIN * 60 - now)
    at = h["expires"] if h else now
    for i, q in enumerate(s["queue"], 1):
        out["queue"].append({"position": i, "owner": q["owner"], "purpose": q["purpose"], "minutes": q["minutes"],
                             "waiting_minutes": _mins(now - q["queued"]),
                             "expected_start_in_minutes": _mins(at - now)})
        at += q["minutes"] * 60
    return out


def _refusal(s, now):
    h = _view(s, now)["holder"]
    return (f"the board is locked by {h['owner']!r} for {h['purpose']!r}, {h['minutes_left']} min left, "
            f"{len(s['queue'])} waiting. If that is you, pass owner={h['owner']!r}; otherwise board_reserve "
            "a turn or wait. Do not work round it")


def _args(owner, purpose, minutes):
    owner = owner.strip()
    if not owner:
        raise ToolError("owner: a name for this session, the same in every call")
    if purpose is not None and not purpose.strip():
        raise ToolError("purpose: what the board is needed for")
    if not 1 <= minutes <= MAX_MIN:
        raise ToolError(f"minutes: 1 to {MAX_MIN}")
    return owner


def status():
    with _LOCK:
        now = time.time()
        return _view(_current(now), now)


def check(owner):
    """For a call that changes the board: refuse unless it is free or held by `owner`. Returns what
    the holder should know (its reservation came up, others are waiting), or None."""
    with _LOCK:
        now = time.time()
        s = _current(now)
        h = s["holder"]
        if not h:
            return None
        if h["owner"] != owner.strip():
            raise ToolError(_refusal(s, now))
        first = not h["claimed"]
        if first:
            h["claimed"] = True
            _save(s)
        if not first and not s["queue"]:
            return None
        v = _view(s, now)
        return dict(v, **({"note": "your reservation came up: the board is yours"} if first else {}))


def lock(owner, purpose, minutes):
    owner = _args(owner, purpose, minutes)
    with _LOCK:
        now = time.time()
        s = _current(now)
        h = s["holder"]
        if h and h["owner"] != owner:
            raise ToolError(_refusal(s, now))
        if h and not h["claimed"]:
            h["claimed"] = True              # its reservation's turn: the reserved time stands
        elif h:
            raise ToolError(f"{owner!r} already holds the board, {_mins(h['expires'] - now)} min left; board_extend adds time")
        else:
            s["holder"] = _holder(owner, purpose, minutes, now, True)
        _save(s)
        return _view(s, now)


def reserve(owner, purpose, minutes):
    owner = _args(owner, purpose, minutes)
    with _LOCK:
        now = time.time()
        s = _current(now)
        h = s["holder"]
        if not h:
            return dict(lock(owner, purpose, minutes), granted=True)
        if h["owner"] == owner:
            raise ToolError(f"{owner!r} holds the board now; board_extend adds time")
        mine = next((q for q in s["queue"] if q["owner"] == owner), None)
        if mine:
            mine.update(purpose=purpose, minutes=minutes)          # keeps its place
        else:
            s["queue"].append({"owner": owner, "purpose": purpose, "minutes": minutes, "queued": now})
        _save(s)
        v = _view(s, now)
        me = next(q for q in v["queue"] if q["owner"] == owner)
        return dict(v, granted=False, position=me["position"],
                    expected_start_in_minutes=me["expected_start_in_minutes"],
                    note=f"when your turn comes, call board_lock or any board tool with owner={owner!r} within "
                         f"{CLAIM_MIN} min, or the turn is dropped; nothing calls you")


def extend(owner, minutes):
    owner = _args(owner, None, minutes)
    with _LOCK:
        now = time.time()
        s = _current(now)
        h = s["holder"]
        if not h or h["owner"] != owner:
            raise ToolError(_refusal(s, now) if h else f"{owner!r} does not hold the board (it is free)")
        if h["expires"] + minutes * 60 > now + MAX_MIN * 60:
            raise ToolError(f"at most {MAX_MIN} min ahead; {_mins(h['expires'] - now)} min are left")
        h.update(claimed=True, expires=h["expires"] + minutes * 60)
        _save(s)
        return _view(s, now)


def release(owner="", force=False):
    """End `owner`'s lock, or withdraw its reservation; force ends whoever's lock it is."""
    owner = owner.strip()
    with _LOCK:
        now = time.time()
        s = _current(now)
        h = s["holder"]
        released = withdrawn = None
        if h and (force or h["owner"] == owner):
            released = h["owner"]
            s["holder"] = None
        elif any(q["owner"] == owner for q in s["queue"]):
            withdrawn = owner
            s["queue"] = [q for q in s["queue"] if q["owner"] != owner]
        elif h:
            raise ToolError(_refusal(s, now))
        _save(s)
        s = _current(now)
        return dict(_view(s, now), released=released, withdrawn=withdrawn)
