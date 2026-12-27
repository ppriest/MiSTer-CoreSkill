"""The lock on the MiSTer board: one owner at a time, with an expiry, and a queue of reservations.

State is ~/.mister/board_lock.json, so it survives a server restart. Nothing runs in the
background: every call first brings the state up to date (an expired lock ends, the head of the
queue gets the board). An owner is the name a caller gives; it is a convention between sessions,
not a credential. The exception is USER, who takes the board from the status page (take): no tool
call can use the board or end the lock while that holds.
"""
import json
import os
import threading
import time
from urllib.parse import quote

from . import jobs as J
from .cores import ToolError

PATH = J.STATE / "board_lock.json"
MAX_MIN = 240                    # longest single lock, reservation or extension
CLAIM_MIN = 5                    # a reservation's turn is dropped if its owner makes no call in this time
MISSED_MIN = 60                  # how long a dropped turn is still reported
USER = "the user"                 # holds the board only through take(); no session may use the name
_LOCK = threading.RLock()


def _load():
    try:
        s = json.loads(PATH.read_text(encoding="utf-8"))
        return {"holder": s.get("holder"), "queue": s.get("queue") or [],
                "missed": s.get("missed") or []}
    except FileNotFoundError:
        return {"holder": None, "queue": [], "missed": []}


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
        if h and not h["claimed"] and now >= min(h["expires"], h["started"] + CLAIM_MIN * 60):
            s["missed"].append({"owner": h["owner"], "purpose": h["purpose"], "turn": h["started"]})
            h = s["holder"] = None
        elif h and now >= h["expires"]:
            h = s["holder"] = None
        if h or not s["queue"]:
            break
        q = s["queue"].pop(0)
        s["holder"] = _holder(q["owner"], q["purpose"], q["minutes"], now, False)
    s["missed"] = [m for m in s["missed"] if now - m["turn"] < MISSED_MIN * 60]
    if json.dumps(s) != before:
        _save(s)
    return s


def wait_command(owner):
    """For a shell in the background: ends when `owner` has the board, or is no longer queued."""
    return (f"until curl -sf 'http://127.0.0.1:8770/api/board/turn?owner={quote(owner, safe='')}'; "
            "do sleep 5; done")


def turn(owner):
    """(over, text) for wait_command: whether the wait is over, and why."""
    v = status()
    if v["holder"] and v["holder"]["owner"] == owner:
        return True, (f"the board is yours: call board_lock with owner={owner!r} within "
                      f"{v['holder'].get('claim_within_minutes', CLAIM_MIN)} min")
    if any(q["owner"] == owner for q in v["queue"]):
        return False, "still queued"
    return True, f"{owner!r} is not queued" + (
        ": its turn came and was dropped, reserve again" if any(m["owner"] == owner for m in v.get("missed", [])) else "")


def _mins(t):
    return round(max(0, t) / 60, 1)


def _view(s, now):
    h = s["holder"]
    out = {"holder": None, "queue": []}
    if h:
        out["holder"] = {"owner": h["owner"], "purpose": h["purpose"], "minutes_left": _mins(h["expires"] - now),
                         "held_minutes": _mins(now - h["started"])}
        if h["owner"] == USER:
            out["holder"]["by_user"] = True
        if not h["claimed"]:
            out["holder"]["claim_within_minutes"] = _mins(min(h["expires"], h["started"] + CLAIM_MIN * 60) - now)
    at = h["expires"] if h else now
    for i, q in enumerate(s["queue"], 1):
        out["queue"].append({"position": i, "owner": q["owner"], "purpose": q["purpose"], "minutes": q["minutes"],
                             "waiting_minutes": _mins(now - q["queued"]),
                             "expected_start_in_minutes": _mins(at - now)})
        at += q["minutes"] * 60
    if s["missed"]:
        out["missed"] = [{"owner": m["owner"], "purpose": m["purpose"], "minutes_ago": _mins(now - m["turn"]),
                          "why": "no call from it in time after its turn came"} for m in s["missed"]]
    return out


def _refusal(s, now, owner=""):
    h = _view(s, now)["holder"]
    if h["owner"] == USER:
        lost = "from you " if owner and s["holder"].get("took_from") == owner else ""
        return (f"the user took the board {lost}on the status page (jobs using it were cancelled), {h['minutes_left']} min left, "
                f"{len(s['queue'])} waiting. No session can use or release it until then: board_reserve a turn. "
                "Do not work round it")
    return (f"the board is locked by {h['owner']!r} for {h['purpose']!r}, {h['minutes_left']} min left, "
            f"{len(s['queue'])} waiting. If that is you, pass owner={h['owner']!r}; otherwise board_reserve "
            "a turn or wait. Do not work round it")


def _args(owner, purpose, minutes):
    owner = owner.strip()
    if not owner:
        raise ToolError("owner: a name for this session, the same in every call")
    if owner.lower() == USER:
        raise ToolError(f"owner: {USER!r} is only for the status page; use your session's name")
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
        if h["owner"] == USER or h["owner"] != owner.strip():
            raise ToolError(_refusal(s, now, owner.strip()))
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
            raise ToolError(_refusal(s, now, owner))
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
        s["missed"] = [m for m in s["missed"] if m["owner"] != owner]       # it is queueing again
        if not h:
            _save(s)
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
                    wait_command=wait_command(owner),
                    note="run wait_command now with Bash run_in_background: it ends when your turn comes, which "
                         f"wakes you. Then call board_lock or any board tool with owner={owner!r} within "
                         f"{min(CLAIM_MIN, minutes)} min, or the turn is dropped and the next in the queue gets the board")


def extend(owner, minutes):
    owner = _args(owner, None, minutes)
    with _LOCK:
        now = time.time()
        s = _current(now)
        h = s["holder"]
        if not h or h["owner"] != owner:
            raise ToolError(_refusal(s, now, owner) if h else f"{owner!r} does not hold the board (it is free)")
        if h["expires"] + minutes * 60 > now + MAX_MIN * 60:
            raise ToolError(f"at most {MAX_MIN} min ahead; {_mins(h['expires'] - now)} min are left")
        h.update(claimed=True, expires=h["expires"] + minutes * 60)
        _save(s)
        return _view(s, now)


def take(minutes):
    """The status page's Take button: the board is the user's from now, whoever held it. A holder
    that had not taken up its turn goes back to the head of the queue; the queue is kept."""
    if not 1 <= minutes <= MAX_MIN:
        raise ToolError(f"minutes: 1 to {MAX_MIN}")
    with _LOCK:
        now = time.time()
        s = _current(now)
        h = s["holder"]
        if h and not h["claimed"]:
            s["queue"].insert(0, {"owner": h["owner"], "purpose": h["purpose"], "queued": h["started"],
                                  "minutes": round((h["expires"] - h["started"]) / 60)})
        s["holder"] = dict(_holder(USER, "in use by the user", minutes, now, True),
                           took_from=(h.get("took_from") if h["owner"] == USER else h["owner"]) if h else None)
        _save(s)
        return _view(s, now)


def release(owner="", force=False, page=False):
    """End `owner`'s lock, or withdraw its reservation; force ends whoever's lock it is, but the
    user's only from the status page (page)."""
    owner = owner.strip()
    with _LOCK:
        now = time.time()
        s = _current(now)
        h = s["holder"]
        released = withdrawn = None
        if h and (page or (h["owner"] != USER and (force or h["owner"] == owner))):
            released = h["owner"]
            s["holder"] = None
        elif any(q["owner"] == owner for q in s["queue"]):
            withdrawn = owner
            s["queue"] = [q for q in s["queue"] if q["owner"] != owner]
        elif h:
            raise ToolError(_refusal(s, now, owner))
        _save(s)
        s = _current(now)
        return dict(_view(s, now), released=released, withdrawn=withdrawn)
