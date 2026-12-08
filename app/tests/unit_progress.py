"""Offline check of what a session saves when it ends: the interview progress (current_item) and the session record
(start_item / end_item), for normal, resumed and safety-stopped sessions. Uses an in-memory database; no engine, no GPU.
usage: CUDA_VISIBLE_DEVICES= PYTHONPATH=app python app/tests/unit_progress.py"""
import asyncio, sys, time
from server import db
db.DB_PATH = ":memory:"                          # never the real database
from server import interview as I, script

N = script.N_ITEMS; FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)

class Nothing:
    stats = {}
    def event(self, *a, **k): pass
    def close(self): return 0.0
    async def aclose(self): pass

class FakeWS:
    async def close(self): pass

class FakeAd:
    async def close(self): pass

def session(start, asked, answered, safety=False):
    """A session that started at part `start` (resumed when start > 1) and has got to `asked`."""
    uid = db.run("INSERT INTO users(username, pw_hash, role, created_at) VALUES(?,?,?,?)", ("u%f" % time.time(), "x", "participant", time.time()))
    ivid = db.run("INSERT INTO interviews(user_id, status, current_item, created_at) VALUES(?,?,?,?)", (uid, "in_progress", start, time.time()))
    sid = db.run("INSERT INTO sessions(interview_id, started_at, start_item) VALUES(?,?,?)", (ivid, time.time(), start))
    s = I.InterviewSession.__new__(I.InterviewSession)
    s.user = {"id": uid}; s.ivid, s.sid = ivid, sid
    s.resumed = start > 1; s.resume_item = start if s.resumed else None
    s.asked, s.answered, s.safety_hit = asked, answered, safety
    s.finished, s.end_sent, s.pbuf, s.guard_task, s.bg = False, True, None, None, []
    s.ad, s.ws, s.rec, s.gate = FakeAd(), FakeWS(), Nothing(), Nothing()
    s.summary, s.name, s.closed_evt = "", "", asyncio.Event()
    return s

async def ends(label, start, asked, answered, reason, want_status, want_item, want_end, safety=False):
    s = session(start, asked, answered, safety)
    await s._finish(reason)
    iv = db.q1("SELECT status, current_item FROM interviews WHERE id=?", (s.ivid,))
    se = db.q1("SELECT start_item, end_item FROM sessions WHERE id=?", (s.sid,))
    got = (iv["status"], iv["current_item"], se["start_item"], se["end_item"])
    check(label, got == (want_status, want_item, start, want_end), "status, progress, session parts = %s" % (got,))

async def main():
    # fresh sessions (never resumed): unchanged behaviour
    await ends("fresh, leaves on part 6 unanswered: progress 6", 1, 6, False, "participant_exit", "in_progress", 6, 6)
    await ends("fresh, leaves after answering part 6: progress 7", 1, 6, True, "participant_exit", "in_progress", 7, 6)
    await ends("fresh, leaves during the opening: progress 1", 1, 1, False, "participant_exit", "in_progress", 1, 1)
    await ends("fresh, safety stop on part 6: progress 6", 1, 6, True, "safety_stop", "stopped_safety", 6, 6)
    await ends("fresh, completed", 1, N, True, "completed", "completed", N, N)
    # resumed at part 9, before the next question (asked is still the part before)
    await ends("resumed at 9, leaves at once: progress 9, parts 9 to 9", 9, 8, False, "participant_exit", "in_progress", 9, 9)
    await ends("resumed at 9, says ready then leaves: progress 9", 9, 8, True, "participant_exit", "in_progress", 9, 9)
    await ends("resumed at 9, connection drops at once: progress 9", 9, 8, False, "disconnected", "in_progress", 9, 9)
    await ends("resumed at 9, safety stop before the next question: progress 9, parts 9 to 9", 9, 8, False, "safety_stop", "stopped_safety", 9, 9)
    await ends("resumed at 9, risk found while leaving: progress 9", 9, 8, False, "participant_exit", "stopped_safety", 9, 9, safety=True)
    await ends("resumed at 2, leaves at once: progress 2 (still offered to continue)", 2, 1, False, "participant_exit", "in_progress", 2, 2)
    await ends("resumed at 2, safety stop at once: progress 2", 2, 1, False, "safety_stop", "stopped_safety", 2, 2)
    # resumed and the interview moved on: unchanged behaviour
    await ends("resumed at 9, asked 10, answered, leaves: progress 11, parts 9 to 10", 9, 10, True, "participant_exit", "in_progress", 11, 10)
    await ends("resumed at 9, asked 10, safety stop: progress 10", 9, 10, True, "safety_stop", "stopped_safety", 10, 10)
    print("%d failed: %s" % (len(FAILS), FAILS) if FAILS else "all passed")

asyncio.run(main())
sys.exit(1 if FAILS else 0)
