"""End-to-end test of the waiting line against the live app: three test accounts, real interviews on the engine.
A holds the slot; B and C queue; B reloads its waiting page; A leaves -> B called and starts; the B connection drops ->
slot held for B, who comes back; B leaves -> C called, does not start -> place given up; C rejoins and leaves; A again,
A drops and does not come back -> C called once the reconnect hold runs out. The interview rows are restored after.
usage: python app/tests/e2e_queue.py   (about 6 minutes; needs the system otherwise idle)"""
import asyncio, json, sqlite3, sys, time
import aiohttp, numpy as np

PROJ = "/SMIIPdata3/lh449/full_duoplex"; BASE = "http://127.0.0.1:18100"; WSB = BASE.replace("http", "ws")
DB = PROJ + "/data/db/platform.sqlite3"
HOLD = 120                       # waitlist.CALL_HOLD_S and RECONNECT_HOLD_S
USERS = {"A": "test_p1", "B": "test_p3", "C": "test_p5"}
T0 = time.time(); FAILS = []
def log(*a): print("[%6.1f]" % (time.time() - T0), *a, flush=True)
def check(name, ok, detail=""):
    log(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)

def password(user):
    for line in open(PROJ + "/data/db/test_accounts.txt", encoding="utf-8"):
        f = line.rstrip("\n").split("\t")
        if len(f) == 3 and f[1] == user: return f[2]
    sys.exit("unknown test user " + user)


class Who:
    def __init__(self, tag, http): self.tag, self.http, self.q, self.iv = tag, http, None, None

    async def state(self): return await (await self.http.get(BASE + "/api/interview/state")).json()

    async def queue(self, join):
        if self.q is not None and not self.q.closed: await self.q.close()
        self.q = await self.http.ws_connect(WSB + "/ws/queue?join=%d" % join); self.qm = asyncio.Queue()
        asyncio.create_task(self._pump(self.q, self.qm, "queue"))

    async def interview(self):
        self.iv = await self.http.ws_connect(WSB + "/ws/interview", max_msg_size=0); self.im = asyncio.Queue()
        asyncio.create_task(self._pump(self.iv, self.im, "interview"))
        m = await self.next(self.im, ("ready", "busy", "duplicate", "end"), 60)
        if m and m["t"] == "ready": asyncio.create_task(self._silence(self.iv))
        return m

    async def _silence(self, ws):        # continuous silent microphone frames, as the browser sends
        z = np.zeros(1600, "<i2").tobytes()
        while not ws.closed:
            try: await ws.send_bytes(z)
            except Exception: return
            await asyncio.sleep(0.1)

    async def _pump(self, ws, out, what):
        async for m in ws:
            if m.type == aiohttp.WSMsgType.TEXT:
                d = json.loads(m.data)
                if d.get("t") not in ("speaking", "flush", "progress"): log("   %s %s <- %s" % (self.tag, what, d))
                await out.put(d)

    async def next(self, qq, kinds, timeout, want=None):
        end = time.time() + timeout
        while True:
            left = end - time.time()
            if left <= 0: return None
            try: m = await asyncio.wait_for(qq.get(), left)
            except asyncio.TimeoutError: return None
            if m["t"] in kinds and (want is None or want(m)): return m

    def drain(self, qq):                # forget messages already received
        while not qq.empty(): qq.get_nowait()

    async def end_interview(self):      # the participant presses the end button
        await self.iv.send_str(json.dumps({"t": "end"}))
        return await self.next(self.im, ("end",), 60)

    async def drop_interview(self):     # connection lost: the socket goes away without an end message
        await self.iv.close()


async def scenario(A, B, C):
    st = await A.state(); check("idle system: A can start", not st["busy"] and st["queue"] is None, st)
    m = await A.interview(); check("A starts an interview", m and m["t"] == "ready", m)
    st = await B.state(); check("B sees the system busy", st["busy"] and st["waiting"] == 0, st)
    m = await B.interview(); check("B pressing start is told busy", m and m["t"] == "busy", m)
    await B.queue(1); mb = await B.next(B.qm, ("queue",), 10)
    check("B joins: nobody ahead, one interview running", mb and mb["ahead"] == 0 and mb["busy"] == 1, mb)
    check("B estimate is a few minutes (A is on the last part)", mb and 120 <= mb["eta_s"] <= 600, mb and mb["eta_s"])
    await C.queue(1); mc = await C.next(C.qm, ("queue",), 10)
    check("C joins behind B", mc and mc["ahead"] == 1, mc)
    check("C estimate = B estimate + a full 30-minute interview", mc and 1700 <= mc["eta_s"] - mb["eta_s"] <= 1900, mc and mc["eta_s"] - mb["eta_s"])
    m = await C.interview(); check("C cannot start while B is ahead", m and m["t"] == "busy", m)
    st = await C.state(); check("state API reports C waiting, 2 in line", st["queue"] == {"kind": "wait", "called": False} and st["waiting"] == 2, st)
    await B.q.close(); await asyncio.sleep(2); await B.queue(0); m = await B.next(B.qm, ("queue",), 10)
    check("B reloads its waiting page: place kept", m and m["ahead"] == 0, m)
    C.drain(C.qm); t = time.time(); m = await C.next(C.qm, ("queue",), 15)
    check("waiting pages are refreshed without any change in line (every 10 s)", m is not None and time.time() - t <= 11, "%.1fs" % (time.time() - t))
    await asyncio.sleep(5); B.drain(B.qm); C.drain(C.qm)
    t = time.time(); m = await A.end_interview(); check("A ends the interview", m and m["reason"] == "exit", m)
    m = await B.next(B.qm, ("call",), 30)
    check("A gone: B is called with the 2-minute hold", m and m["hold_s"] >= 110, "%s after %.1fs" % (m, time.time() - t))
    m = await C.next(C.qm, ("queue",), 5, lambda x: x["ahead"] == 0); check("C moves up at once", m is not None, "after %.1fs" % (time.time() - t))
    m = await B.interview(); check("B starts", m and m["t"] == "ready", m)
    m = await B.next(B.qm, ("started",), 5); check("the B waiting page is told the interview started", m is not None)
    await asyncio.sleep(4)
    await B.drop_interview(); await asyncio.sleep(3)
    st = await B.state(); check("B connection drops: slot held for B", st["queue"] == {"kind": "reconnect", "called": True} and not st["busy"], st)
    st = await C.state(); check("C still waits during the B hold", st["busy"] and st["queue"]["called"] is False, st)
    m = await C.next(C.qm, ("call",), 15); check("C not called during the B hold", m is None, m)
    m = await B.interview(); check("B comes back within the hold and continues", m and m["t"] == "ready", m)
    await asyncio.sleep(4)
    t = time.time(); m = await B.end_interview(); check("B ends the interview", m and m["reason"] == "exit", m)
    m = await C.next(C.qm, ("call",), 30); check("B gone: C is called", m is not None, "after %.1fs" % (time.time() - t))
    t = time.time(); m = await C.next(C.qm, ("missed",), HOLD + 30)
    check("C does not press start: place given up after the hold", m is not None and HOLD - 5 <= time.time() - t <= HOLD + 15, "%.0fs" % (time.time() - t))
    await C.queue(0); m = await C.next(C.qm, ("missed", "none"), 10)
    check("the C page coming back is told the turn was missed", m == {"t": "missed"}, m)
    await C.queue(1); m = await C.next(C.qm, ("call",), 10); check("C rejoins with the slot free: called at once", m is not None, m)
    r = await C.http.post(BASE + "/api/queue/leave"); d = await r.json(); check("C leaves the line", d.get("left") is True, d)
    m = await C.next(C.qm, ("none",), 10); check("the C page is told it left", m is not None, m)
    m = await A.interview(); check("A starts again", m and m["t"] == "ready", m)
    await C.queue(1); m = await C.next(C.qm, ("queue",), 10); check("C waits behind A", m and m["ahead"] == 0, m)
    await asyncio.sleep(4)
    C.drain(C.qm); await A.drop_interview(); t = time.time()
    m = await C.next(C.qm, ("call",), HOLD + 40)
    check("A drops and does not come back: C called when the hold runs out", m is not None and HOLD - 5 <= time.time() - t <= HOLD + 20, "%.0fs" % (time.time() - t))
    r = await C.http.post(BASE + "/api/queue/leave"); await asyncio.sleep(1)
    st = await C.state(); check("system free again", not st["busy"] and st["queue"] is None and st["waiting"] == 0, st)


async def main():
    con = sqlite3.connect(DB, timeout=30)
    cols = "status, current_item, summary, preferred_name, started_at, completed_at, updated_at"
    uid = {u: con.execute("SELECT id FROM users WHERE username=?", (u,)).fetchone()[0] for u in USERS.values()}
    saved = {u: con.execute("SELECT %s FROM interviews WHERE user_id=?" % cols, (uid[u],)).fetchone() for u in USERS.values()}
    for u, (status, item) in (("test_p1", ("in_progress", 13)), ("test_p3", ("not_started", 1)), ("test_p5", ("in_progress", 13))):
        con.execute("UPDATE interviews SET status=?, current_item=?, completed_at=NULL WHERE user_id=?", (status, item, uid[u]))
    con.commit()
    jar = lambda: aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True))
    try:
        async with jar() as ha:
            async with jar() as hb:
                async with jar() as hc:
                    who = {"A": Who("A", ha), "B": Who("B", hb), "C": Who("C", hc)}
                    for k, u in USERS.items():
                        r = await who[k].http.post(BASE + "/api/login", json={"username": u, "password": password(u)})
                        if r.status != 200: sys.exit("login failed for " + u)
                    await scenario(who["A"], who["B"], who["C"])
    finally:
        ids = ",".join(str(uid[u]) for u in USERS.values())
        for _ in range(90):        # let the sessions save before putting the rows back
            n = con.execute("SELECT COUNT(*) FROM sessions s JOIN interviews i ON i.id=s.interview_id WHERE s.ended_at IS NULL AND i.user_id IN (%s)" % ids).fetchone()[0]
            if n == 0: break
            await asyncio.sleep(1)
        for u, row in saved.items():
            con.execute("UPDATE interviews SET status=?, current_item=?, summary=?, preferred_name=?, started_at=?, completed_at=?, updated_at=? WHERE user_id=?", (*row, uid[u]))
        con.commit(); log("test accounts restored")
    log("%d failed: %s" % (len(FAILS), FAILS) if FAILS else "all passed")
    sys.exit(1 if FAILS else 0)

if __name__ == "__main__":
    asyncio.run(main())
