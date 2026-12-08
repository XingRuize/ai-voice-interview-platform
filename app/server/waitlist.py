"""Waiting line for interviews.

Only MAX_CONCURRENT_INTERVIEWS interviews run at once (1: the voice engine serves one conversation smoothly). A participant
who presses start while the slot is taken waits on the waiting page (websocket /ws/queue), which shows how many people are
ahead and an estimated wait, refreshed whenever the line moves and at least every PUSH_EVERY_S seconds. When the slot frees,
the first in line is called and has CALL_HOLD_S to press start; after that the slot passes to the next person. If an
interview connection drops (not when the participant ends it), the slot is held RECONNECT_HOLD_S for that participant to
come back. A waiting page that goes away (closed, reloaded, phone locked) keeps its place for AWAY_KEEP_S.
The line lives in memory: restarting the web app empties it (open waiting pages rejoin by themselves).

Waiting page protocol (/ws/queue?join=1 joins the line; join=0 only follows a place already held):
  server -> page  {"t":"queue","ahead":n,"busy":k,"eta_s":s}   n people waiting ahead, k slots in use, s seconds estimated
                  {"t":"call","hold_s":s}         your turn: press start within s seconds
                  {"t":"missed"}                  the call ran out and the place was given up
                  {"t":"none","why":"away"|""}    not in the line (left, or the page was gone longer than AWAY_KEEP_S)
                  {"t":"started"}                 this participant's interview started (in this or another tab)
Leaving the line: POST /api/queue/leave.
"""
import asyncio, heapq, json, logging, time
from . import script
from .config import MAX_CONCURRENT_INTERVIEWS

log = logging.getLogger("waitlist")
CALL_HOLD_S = 120                 # a called participant has this long to press start
RECONNECT_HOLD_S = 120            # a participant whose interview connection dropped has this long to come back
RECONNECT_REASONS = ("disconnected", "server_error")
AWAY_KEEP_S = 600                 # a waiting page that went away keeps its place this long
FULL_INTERVIEW_S = 30 * 60        # assumed length of a full interview (all script.N_ITEMS parts; wait estimate)
CHANGEOVER_S = 30                 # from one interview ending to the next one starting (wait estimate)
PUSH_EVERY_S = 10                 # waiting pages get a fresh estimate at least this often

ACTIVE: dict = {}                 # user_id -> running InterviewSession (filled and emptied by interview.py)
LINE: list = []                   # Entry, front first: called entries, then waiting ones in order of arrival
_gone: dict = {}                  # user_id -> (when, "missed" | "away"): a page that comes back is told why
_item_seen: dict = {}             # user_id -> (item, when the running interview reached it)
_dirty = None                     # asyncio.Event: the line changed, push to the waiting pages now
_tasks = set()


class Entry:
    def __init__(self, uid, kind, items_left):
        self.uid, self.kind, self.items_left = uid, kind, items_left     # kind: "wait" | "reconnect"
        self.joined, self.called_at, self.hold_s = time.time(), None, 0
        self.conns, self.away_since = set(), None

    @property
    def called(self): return self.called_at is not None

    def hold_left(self, now): return max(0, int(round(self.hold_s - (now - self.called_at))))


def items_left(iv):
    """Outline items still to do for an interview row (a resumed interview has fewer)."""
    return script.N_ITEMS - iv["current_item"] + 1 if iv["status"] == "in_progress" else script.N_ITEMS


def _find(uid): return next((e for e in LINE if e.uid == uid), None)


def _changed():
    if _dirty is not None: _dirty.set()


def _send(ws, obj):
    async def go():
        try: await asyncio.wait_for(ws.send_text(json.dumps(obj)), 5)
        except Exception: pass
    t = asyncio.get_running_loop().create_task(go()); _tasks.add(t); t.add_done_callback(_tasks.discard)


def _free_slots(): return MAX_CONCURRENT_INTERVIEWS - len(ACTIVE) - sum(1 for e in LINE if e.called)


def _call(e, hold_s):
    e.called_at, e.hold_s = time.time(), hold_s
    log.info("calling user %s (%s): %ss to start", e.uid, e.kind, hold_s)


def _pump():
    """Drop calls that ran out and pages gone too long, then call the first waiting into each free slot."""
    now = time.time()
    for e in list(LINE):
        if e.called and now - e.called_at > e.hold_s:
            LINE.remove(e); _gone[e.uid] = (now, "missed")
            log.info("user %s did not start in time (%s): place given up", e.uid, e.kind)
            for ws in list(e.conns): _send(ws, {"t": "missed"})
        elif not e.called and not e.conns and e.away_since and now - e.away_since > AWAY_KEEP_S:
            LINE.remove(e); _gone[e.uid] = (now, "away")
            log.info("user %s left the line (waiting page gone over %ss)", e.uid, AWAY_KEEP_S)
    for uid in [u for u, (t, _) in _gone.items() if now - t > 3600]: _gone.pop(uid)
    free = _free_slots()
    for e in LINE:
        if free <= 0: break
        if not e.called: _call(e, CALL_HOLD_S); free -= 1


# ---------- used by interview.py / main.py (all on the event loop: no locking needed) ----------
def try_admit(uid):
    """Right before an interview takes a slot (no await in between). True: start now; False: the participant must wait."""
    _pump()
    e = _find(uid)
    if e is not None:
        if not e.called: return False
        LINE.remove(e)
        for ws in list(e.conns): _send(ws, {"t": "started"})
    elif _free_slots() <= 0: return False     # after _pump, a free slot means nobody is waiting
    _changed(); return True


def can_start(uid):
    e = _find(uid)
    if e is not None: return e.called
    return _free_slots() > 0 and all(x.called for x in LINE)


def status(uid):
    e = _find(uid)
    return None if e is None else {"kind": e.kind, "called": e.called}


def n_waiting(): return sum(1 for e in LINE if not e.called)


def released(uid, reason, left):
    """An interview gave up its slot (called right after it leaves ACTIVE). A dropped connection keeps the slot a while."""
    _item_seen.pop(uid, None)
    if reason in RECONNECT_REASONS and RECONNECT_HOLD_S > 0 and _find(uid) is None:
        e = Entry(uid, "reconnect", left); _call(e, RECONNECT_HOLD_S); LINE.insert(0, e)
    _changed()


def cancel_hold(uid):
    """The interview cannot be resumed after all (completed or stopped for safety): release its reconnect hold."""
    e = _find(uid)
    if e is not None and e.kind == "reconnect": LINE.remove(e); _changed()


def leave(uid):
    e = _find(uid)
    if e is None: return False
    LINE.remove(e); log.info("user %s left the line", uid); _changed()
    for ws in list(e.conns): _send(ws, {"t": "none", "why": ""})
    return True


# ---------- wait estimate ----------
def _remaining(s, now, per):
    """Seconds a running interview probably still needs: the items after the current one, plus what is left of it."""
    uid = s.user["id"]
    item = max(1, int(getattr(s, "asked", 1) or 1), int(getattr(s, "resume_item", 1) or 1))
    seen = _item_seen.get(uid)
    if not seen or seen[0] != item: seen = _item_seen[uid] = (item, now)
    return (script.N_ITEMS - item) * per + max(0.25 * per, per - (now - seen[1]))


def _estimates(now):
    """(user_id -> estimated seconds until that waiting participant can start, slots in use)."""
    per = FULL_INTERVIEW_S / script.N_ITEMS
    busy = [_remaining(s, now, per) for s in list(ACTIVE.values())]
    busy += [CHANGEOVER_S + e.items_left * per for e in LINE if e.called]
    used = len(busy)
    busy += [0.0] * max(0, MAX_CONCURRENT_INTERVIEWS - used)
    heapq.heapify(busy); out = {}
    for e in LINE:
        if e.called: continue
        start = heapq.heappop(busy) + CHANGEOVER_S
        out[e.uid] = start; heapq.heappush(busy, start + e.items_left * per)
    return out, used


def _push(only=None):
    now = time.time(); etas, used = _estimates(now); ahead = 0
    for e in list(LINE):
        if e.called: view = {"t": "call", "hold_s": e.hold_left(now)}
        else: view = {"t": "queue", "ahead": ahead, "busy": used, "eta_s": int(etas.get(e.uid, 0))}; ahead += 1
        if only is None or e is only:
            for ws in list(e.conns): _send(ws, view)


async def loop():
    """Background task (started with the app): keeps the line moving and the waiting pages current."""
    global _dirty
    _dirty = asyncio.Event(); last = 0.0
    while True:
        try: await asyncio.wait_for(_dirty.wait(), 1.0)
        except asyncio.TimeoutError: pass
        try:
            before = [(e.uid, e.called) for e in LINE]
            _pump()
            if _dirty.is_set() or before != [(e.uid, e.called) for e in LINE] or time.monotonic() - last >= PUSH_EVERY_S:
                _dirty.clear(); last = time.monotonic(); _push()
        except Exception:
            log.exception("waitlist loop")


async def serve(ws, uid, join, left):
    """One waiting page (websocket already accepted). Returns when the page goes away."""
    e = _find(uid)
    if e is None:
        if not join:
            why = _gone.get(uid, (0, ""))[1]
            await ws.send_text(json.dumps({"t": "missed"} if why == "missed" else {"t": "none", "why": why})); return
        _gone.pop(uid, None); e = Entry(uid, "wait", left); LINE.append(e)
        log.info("user %s joined the line (%d waiting)", uid, n_waiting())
    e.conns.add(ws); e.away_since = None
    _pump(); _push(only=e); _changed()
    try:
        while True: await ws.receive_text()      # the page sends nothing: this ends when it goes away
    except Exception:
        pass
    finally:
        e.conns.discard(ws)
        if not e.conns: e.away_since = time.time()
