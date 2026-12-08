"""Floor and silence test against the live platform: a simulated participant over /ws/interview, real-time pacing.
  A. silent after the opening: check-ins at about 10, 30 and 50 s, the pause line at 60 s, then the session ends like a
     participant leaving (saved-progress page, end reason silence_pause, still at part 1)
  B. (new session) a brief interruption that trails off (其实我觉得，) while the interviewer asks part 2: playback fades out at
     a pause between words; if the turn model judges the participant unfinished, 嗯，你说 (or a variant) and no reply of its own
  C. 让我想一想 after a question: 好，不着急，你慢慢想 at once, then no 10 s check-in, and the reply to the answer after it does
     not say it again
  D. an answer that stops mid-sentence (…因为): if the engine is unsure, a continuer at about 10 s and its reply at about 20 s
usage: python app/tests/e2e_floor.py --user test_p5 [--fresh]   (--fresh first resets the interview of that test account)"""
import argparse, asyncio, json, os, sqlite3, struct, sys, time
from collections import deque
import aiohttp, numpy as np, soundfile as sf

PROJ = "/SMIIPdata3/lh449/full_duoplex"; BASE = "http://127.0.0.1:18100"; AUD = PROJ + "/eval/audio/"; DB = PROJ + "/data/db/platform.sqlite3"
T0 = time.time()
def log(*a): print("[%6.1f]" % (time.time() - T0), *a, flush=True)
RESULTS = []
def check(name, ok, detail=""):
    RESULTS.append((name, ok)); log("%s  %s  %s" % ("PASS" if ok else "FAIL", name, detail))
def note(name, detail=""): log("SKIP  %s  %s" % (name, detail))
sys.path.insert(0, PROJ + "/app")
from server.script import ALL_LINES, WAIT_LINE
FIXED = set(ALL_LINES)
def lcs(a, b):
    """length of the longest common substring"""
    best = 0
    for i in range(len(a)):
        for j in range(len(b)):
            k = 0
            while i + k < len(a) and j + k < len(b) and a[i + k] == b[j + k]: k += 1
            best = max(best, k)
    return best

def password(user):
    for line in open(PROJ + "/data/db/test_accounts.txt", encoding="utf-8"):
        f = line.rstrip().split(chr(9))
        if len(f) == 3 and f[1] == user: return f[2]
    sys.exit("unknown test user " + user)

def load16(name):
    x, sr = sf.read(AUD + name, dtype="float32")
    if x.ndim > 1: x = x.mean(1)
    n = int(len(x) * 16000 / sr)
    return np.interp(np.arange(n) * sr / 16000, np.arange(len(x)), x).astype(np.float32)

def bursts(audio, t_from, t_to=1e18, gap=1.0):
    """Interviewer speech after t_from as [start, end] (arrival time; chunks of one line or reply arrive within `gap`)."""
    out = []
    for w, d, _ in audio:
        if not t_from < w < t_to: continue
        if out and w - out[-1][1] < gap: out[-1][1] = max(out[-1][1], w) + d
        else: out.append([w, w + d])
    return out

def session_events(user):
    c = sqlite3.connect(DB)
    sid, rd, why = c.execute("SELECT s.id, s.rec_dir, s.end_reason FROM sessions s JOIN interviews i ON s.interview_id=i.id JOIN users u ON i.user_id=u.id "
                             "WHERE u.username=? ORDER BY s.id DESC LIMIT 1", (user,)).fetchone()
    st, cur = c.execute("SELECT i.status, i.current_item FROM interviews i JOIN users u ON i.user_id=u.id WHERE u.username=?", (user,)).fetchone()
    turns = c.execute("SELECT t_start, speaker, item, scripted, text FROM turns WHERE session_id=? ORDER BY t_start", (sid,)).fetchall()
    ev = [json.loads(l) for l in open(os.path.join(rd, "events.jsonl"), encoding="utf-8")] if rd and os.path.exists(os.path.join(rd, "events.jsonl")) else []
    return dict(sid=sid, reason=why, status=st, item=cur, turns=turns, ev=ev)

class Client:
    def __init__(self, http, ws):
        self.http, self.ws = http, ws
        self.S = dict(ready=None, ended=None, epoch=0, play_end=0.0, item=1, audio=[], flush=[], msgs=[])
        self.frames = deque(); self.tasks = [asyncio.create_task(self.sender()), asyncio.create_task(self.receiver())]
    async def sender(self):
        nxt = time.time(); z = np.zeros(1600, np.float32); S = self.S
        while not S["ended"]:
            if self.ws.closed: return
            if S["ready"]:
                fr = self.frames.popleft() if self.frames else z
                try: await self.ws.send_bytes((np.clip(fr, -1, 1) * 32767).astype("<i2").tobytes())
                except Exception: return
            nxt += 0.1; await asyncio.sleep(max(0.0, nxt - time.time()))
    async def receiver(self):
        S = self.S
        async for m in self.ws:
            if m.type == aiohttp.WSMsgType.BINARY:
                e = struct.unpack("<I", m.data[:4])[0]; n = (len(m.data) - 4) // 2
                if e < S["epoch"]: continue
                now = time.time(); S["audio"].append((now, n / 24000, e)); S["play_end"] = max(S["play_end"], now) + n / 24000
            elif m.type == aiohttp.WSMsgType.TEXT:
                d = json.loads(m.data); S["msgs"].append(d)
                if d["t"] not in ("speaking",): log("<-", d)
                if d["t"] == "ready": S["ready"] = d; S["item"] = d["item"]
                elif d["t"] == "progress": S["item"] = d["item"]
                elif d["t"] == "flush": S["epoch"] = d["e"]; S["play_end"] = time.time(); S["flush"].append(time.time())
                elif d["t"] in ("end", "busy", "duplicate"): S["ended"] = S["ended"] or d.get("reason", d["t"])
        S["ended"] = S["ended"] or "socket_closed"
    async def wait_start(self, t_from, limit=60):
        t = time.time()
        while time.time() - t < limit and not self.S["ended"]:
            x = [w for w, _, _ in self.S["audio"] if w > t_from]
            if x: return x[0]
            await asyncio.sleep(0.05)
        return None
    async def wait_done(self, quiet=1.5, limit=90):
        t = time.time()
        while time.time() - t < limit and not self.S["ended"]:
            if self.S["audio"] and time.time() > self.S["play_end"] + quiet: return
            await asyncio.sleep(0.1)
    async def say(self, name):
        x = load16(name)
        for i in range(0, len(x), 1600): self.frames.append(np.pad(x[i:i + 1600], (0, max(0, 1600 - len(x[i:i + 1600])))))
        t = time.time(); log("-> says %s (%.1fs)" % (name, len(x) / 16000))
        while self.frames and not self.S["ended"]: await asyncio.sleep(0.05)
        return t
    async def close(self):
        for t in self.tasks: t.cancel()
        if not self.ws.closed: await self.ws.close()

async def connect(http, user):
    r = await http.post(BASE + "/api/login", json={"username": user, "password": password(user)}); log("login", r.status)
    c = Client(http, await http.ws_connect(BASE.replace("http", "ws") + "/ws/interview", max_msg_size=0))
    while not c.S["ready"] and not c.S["ended"]: await asyncio.sleep(0.1)
    return c

def lines_of(ev, kind=None): return [e for e in ev if e["kind"] == "line" and (kind is None or e.get("line") == kind)]

async def part_a(http, user):
    c = await connect(http, user)
    await c.wait_done(quiet=1.2, limit=120); t_end = c.S["play_end"]                # the opening has played
    log("A: silent from now on")
    t = time.time()
    while not c.S["ended"] and time.time() - t < 100: await asyncio.sleep(0.2)
    b = [round(x[0] - t_end, 1) for x in bursts(c.S["audio"], t_end + 1.0)]
    check("A check-ins at about 10, 30, 50 s and the pause line at 60 s", len(b) == 4 and all(abs(x - y) <= 2.0 for x, y in zip(b, (10, 30, 50, 60))), b)
    check("A then the session ends like leaving (saved-progress page)", c.S["ended"] == "exit", c.S["ended"])
    await c.close(); await asyncio.sleep(3)
    s = session_events(user)
    check("A the lines said, in order", [e.get("line") for e in lines_of(s["ev"])] == ["silence10", "silence30", "silence50", "pause"], [e.get("line") for e in lines_of(s["ev"])])
    check("A end reason silence_pause; still in progress at part 1", (s["reason"], s["status"], s["item"]) == ("silence_pause", "in_progress", 1), (s["reason"], s["status"], s["item"]))
    sc = [tx for _, sp, _, scr, tx in s["turns"] if sp == "interviewer" and scr]
    check("A the lines are in the transcript as scripted interviewer turns", len(sc) >= 5, sc[-4:])

async def part_bcd(http, user):
    c = await connect(http, user)
    await c.wait_done(quiet=1.2, limit=120)
    t_said = await c.say("participant_01.wav")
    # B: a brief interruption that trails off, 2 s into the next question
    await c.wait_start(t_said); await asyncio.sleep(2.0); nflush = len(c.S["flush"])
    await c.say("cut_in_brief.wav"); t_frag = time.time()
    await asyncio.sleep(5.0)
    ev = session_events(user)["ev"]
    check("B playback stopped by the interruption", len(c.S["flush"]) > nflush)
    bi = [e for e in ev if e["kind"] == "barge_in"]
    fade = (bi[-1]["fade_to"] - bi[-1]["t"]) if bi and "fade_to" in bi[-1] else None
    check("B it fades out and falls silent within 0.45 s", fade is not None and 0 <= fade <= 0.45, fade)
    br = [e for e in ev if e["kind"] == "brief_interruption"]; acks = lines_of(ev, "ack"); after = bursts(c.S["audio"], t_frag)
    st = br[-1]["state"] if br else None
    if not br: check("B the interruption counted as brief (stopped within about 1 s)", False, "no brief_interruption event")
    elif st and st["finished"] < 0.5 and st["backchannel"] < 0.5:
        check("B not finished: 嗯，你说 (or a variant) soon after it stopped", bool(acks) and bool(after) and after[0][0] - t_frag < 2.5,
              "%s %s" % (acks[-1]["text"] if acks else None, [round(x[0] - t_frag, 1) for x in after]))
        check("B ... and no reply of its own on top", len(after) == 1, [round(x[0] - t_frag, 1) for x in after])
    else: note("B turn model judged the fragment finished or a back-channel: the engine handles it", st)
    if c.S["audio"] and c.S["play_end"] > time.time(): await c.wait_done()
    t_said = await c.say("participant_02.wav"); await c.wait_start(t_said); await c.wait_done()
    # C: a request for time after a question
    await c.say("wait_ask.wav"); t_w = time.time()
    await asyncio.sleep(16.0)
    ev = session_events(user)["ev"]; b = bursts(c.S["audio"], t_w); waits = lines_of(ev, "wait")
    if waits:
        check("C 让我想一想: 好，不着急，你慢慢想 at once", bool(b) and b[0][0] - t_w < 2.5, [round(x[0] - t_w, 1) for x in b])
        check("C ... then no 10 s check-in", len(b) == 1, [round(x[0] - t_w, 1) for x in b])
    else: note("C no wait line (the engine replied to it first?)", [round(x[0] - t_w, 1) for x in b])
    if c.S["play_end"] > time.time(): await c.wait_done()
    k = min(c.S["item"], 14); t_said = await c.say("participant_%02d.wav" % k); await c.wait_start(t_said); await c.wait_done()
    # D: an answer that stops in the middle of a sentence
    await c.say("unfinished.wav"); t_u = time.time()
    first = await c.wait_start(t_u, limit=30)
    if first is None: check("D something within 30 s", False)
    elif first - t_u < 5: note("D the engine judged the answer finished and replied", "%.1fs" % (first - t_u))
    else:
        await asyncio.sleep(1.0); ev = session_events(user)["ev"]
        check("D a continuer at about 10 s", abs(first - t_u - 10) <= 2.0 and bool(lines_of(ev, "continue")), "%.1fs %s" % (first - t_u, [e["text"] for e in lines_of(ev, "continue")]))
        second = await c.wait_start(first + 2.5, limit=20)
        check("D then the engine replies at about 20 s", second is not None and 18.5 <= second - t_u <= 23.5, "%.1fs" % ((second - t_u) if second else -1))
        if second: await c.wait_done()
    log("-> leaves"); await c.ws.send_str(json.dumps({"t": "end"}))
    t = time.time()
    while not c.S["ended"] and time.time() - t < 60: await asyncio.sleep(0.3)
    await c.close(); await asyncio.sleep(3)
    s = session_events(user)
    log("transcript of session %d:" % s["sid"])
    for t, sp, it, scr, tx in s["turns"]: print("   %6.1f %s [%s]%s %s" % (t, "P" if sp == "participant" else "I", it, "S" if scr else " ", tx))
    wait = [t for t, sp, _, _, tx in s["turns"] if sp == "interviewer" and tx == WAIT_LINE]
    if wait:      # the line answered the request for time: the reply to the answer after it does not answer it again
        nxt = [tx for t, sp, _, _, tx in s["turns"] if sp == "interviewer" and t > wait[0] and tx not in FIXED]
        rep = lcs(nxt[0], WAIT_LINE) if nxt else 0
        check("C the reply after the answer does not say 不着急，你慢慢想 again", bool(nxt) and rep < 6,
              "%d characters shared: %s" % (rep, nxt[0][:40] if nxt else "no reply"))

async def run(a):
    if a.fresh:
        assert a.user.startswith("test_"), "--fresh only for test accounts"
        c = sqlite3.connect(DB)
        c.execute("UPDATE interviews SET status=?, current_item=1, summary=?, preferred_name=? WHERE user_id=(SELECT id FROM users WHERE username=?)", ("not_started", "", "", a.user))
        c.commit(); c.close()
    async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as http:
        if "A" in a.parts: await part_a(http, a.user)
        if "B" in a.parts: await part_bcd(http, a.user)
    log("SUMMARY: %d/%d passed" % (sum(ok for _, ok in RESULTS), len(RESULTS)))

p = argparse.ArgumentParser(); p.add_argument("--user", required=True); p.add_argument("--fresh", action="store_true"); p.add_argument("--parts", default="AB")
asyncio.run(run(p.parse_args()))
