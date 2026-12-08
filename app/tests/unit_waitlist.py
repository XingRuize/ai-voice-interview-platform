"""Offline test of the waiting line (app/server/waitlist.py) with a simulated clock: order, estimates, holds, expiry.
usage: PYTHONPATH=app python app/tests/unit_waitlist.py"""
import asyncio, json, sys
from server import script, waitlist as W

FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail else ""), flush=True)
    if not ok: FAILS.append(name)

class Clock:
    t = 1000.0
    def time(self): return self.t
    def monotonic(self): return self.t
CLK = Clock(); W.time = CLK

class FakeWS:
    def __init__(self): self.got = []; self.gone = asyncio.get_running_loop().create_future()
    async def send_text(self, s): self.got.append(json.loads(s))
    async def receive_text(self): await self.gone; raise ConnectionError
    def last(self): return self.got[-1] if self.got else None

class FakeSession:
    def __init__(self, uid, asked=1): self.user = {"id": uid}; self.asked = asked; self.resume_item = None

async def settle(): await asyncio.sleep(0.01)

def start(uid, asked=1):
    ok = W.try_admit(uid)
    if ok: W.ACTIVE[uid] = FakeSession(uid, asked)
    return ok

async def main():
    W._dirty = asyncio.Event()
    per = W.FULL_INTERVIEW_S / script.N_ITEMS
    check("empty system: first participant starts", W.can_start(1) and start(1))
    check("second participant is refused while the slot is taken", not start(2) and not W.can_start(2))
    ws2 = FakeWS(); t2 = asyncio.create_task(W.serve(ws2, 2, True, script.N_ITEMS)); await settle()
    m = ws2.last(); exp = (script.N_ITEMS - 1) * per + per + W.CHANGEOVER_S
    check("joined: nobody ahead, one interview running", m["t"] == "queue" and m["ahead"] == 0 and m["busy"] == 1, m)
    check("estimate = rest of the running interview + changeover", abs(m["eta_s"] - exp) <= 2, (m["eta_s"], round(exp)))
    ws3 = FakeWS(); t3 = asyncio.create_task(W.serve(ws3, 3, True, 2)); await settle()
    m3 = ws3.last()
    check("third participant: one ahead", m3["ahead"] == 1, m3)
    check("estimate adds a full interview for the person ahead", abs(m3["eta_s"] - (exp + script.N_ITEMS * per + W.CHANGEOVER_S)) <= 2, (m3["eta_s"], round(exp + script.N_ITEMS * per + W.CHANGEOVER_S)))
    check("a waiting participant cannot jump the line", not start(3))
    CLK.t += 3 * per; W.ACTIVE[1].asked = 4; W._push(); await settle()
    check("estimate shrinks as the running interview moves on", ws2.last()["eta_s"] < m["eta_s"] - 2 * per, ws2.last())
    # participant 2 closes the waiting page: place kept for AWAY_KEEP_S
    ws2.gone.set_result(None); await settle()
    CLK.t += W.AWAY_KEEP_S - 5; W._pump()
    check("page gone under 10 min: place kept", W.status(2) is not None)
    CLK.t += 10; W._pump()
    check("page gone over 10 min: place dropped", W.status(2) is None)
    ws2b = FakeWS(); await W.serve(ws2b, 2, False, script.N_ITEMS)
    check("coming back after that: told the place lapsed", ws2b.last() == {"t": "none", "why": "away"}, ws2b.last())
    W._push(); await settle()
    check("the one behind moves up", ws3.last()["ahead"] == 0, ws3.last())
    # the interview ends normally: the next is called with a 2-minute hold
    W.ACTIVE.pop(1); W.released(1, "participant_exit", 11); W._pump(); W._push(); await settle()
    check("slot frees: next participant called with the hold", ws3.last() == {"t": "call", "hold_s": W.CALL_HOLD_S}, ws3.last())
    check("nobody else can take the called slot", not start(9))
    ok = start(3); await settle()
    check("the called participant starts", ok and ws3.last()["t"] == "started", ws3.last())
    # a dropped connection keeps the slot RECONNECT_HOLD_S
    W.ACTIVE.pop(3); W.released(3, "disconnected", 2)
    ws4 = FakeWS(); t4 = asyncio.create_task(W.serve(ws4, 4, True, script.N_ITEMS)); await settle()
    check("dropped connection: slot held, newcomer waits", ws4.last()["t"] == "queue" and W.status(3) == {"kind": "reconnect", "called": True}, ws4.last())
    CLK.t += W.RECONNECT_HOLD_S - 5; W._pump(); W._push(); await settle()
    check("hold not over yet: still waiting", ws4.last()["t"] == "queue")
    check("dropped participant comes back in time and resumes", start(3))
    W.ACTIVE.pop(3); W.released(3, "disconnected", 2); CLK.t += W.RECONNECT_HOLD_S + 1; W._pump(); W._push(); await settle()
    check("hold runs out: next participant called", ws4.last()["t"] == "call", ws4.last())
    # the called participant does not press start in time
    CLK.t += W.CALL_HOLD_S + 1; W._pump(); await settle()
    check("call runs out: told missed, place given up", ws4.last() == {"t": "missed"} and W.status(4) is None, ws4.last())
    ws4b = FakeWS(); await W.serve(ws4b, 4, False, script.N_ITEMS)
    check("coming back after a missed call: told missed", ws4b.last() == {"t": "missed"})
    # rejoin when the slot is free: called at once; leave
    ws4c = FakeWS(); t4c = asyncio.create_task(W.serve(ws4c, 4, True, script.N_ITEMS)); await settle()
    check("rejoin with a free slot: called at once", ws4c.last()["t"] == "call", ws4c.last())
    check("leave the line", W.leave(4) and W.status(4) is None); await settle()
    check("leaving tells the page", ws4c.last() == {"t": "none", "why": ""}, ws4c.last())
    # a dropped connection that turns out not resumable (safety stop / completed) frees the slot at once
    start(5); W.ACTIVE.pop(5); W.released(5, "disconnected", 3); W.cancel_hold(5)
    check("hold released when the interview cannot resume", W.status(5) is None and W.can_start(6))
    for t in (t2, t3, t4, t4c): t.cancel()
    print("\n%d failed" % len(FAILS) if FAILS else "\nall passed"); sys.exit(1 if FAILS else 0)

asyncio.run(main())
