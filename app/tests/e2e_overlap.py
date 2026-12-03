"""Overlap / turn-taking test against the live platform: a simulated participant over /ws/interview, real-time pacing.
  A. while the interviewer asks item 2, a brief "嗯" 1.5 s into its speech: it keeps talking (no flush, no restart)
  B. while the interviewer asks item 3, an 8.5 s interruption 2 s into its speech: playback stops within about 1.2 s, none of
     the interrupted reply is heard afterwards, and the next reply does not repeat what was already heard
  C. after a reply, a hesitant fragment, 3.5 s of silence, then the answer: the fragment does not move the interview on
usage: python app/tests/e2e_overlap.py --user test_p5 [--fresh]   (--fresh first resets the interview of that test account)"""
import argparse, asyncio, json, sqlite3, struct, sys, time
from collections import deque
import aiohttp, numpy as np, soundfile as sf

PROJ = "/SMIIPdata3/lh449/full_duoplex"; BASE = "http://127.0.0.1:18100"; AUD = PROJ + "/eval/audio/"; DB = PROJ + "/data/db/platform.sqlite3"
T0 = time.time()
def log(*a): print("[%6.1f]" % (time.time() - T0), *a, flush=True)
RESULTS = []
def check(name, ok, detail=""):
    RESULTS.append((name, ok)); log("%s  %s  %s" % ("PASS" if ok else "FAIL", name, detail))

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

def lcs(a, b):
    """length of the longest common substring (repetition check)"""
    best = 0
    for i in range(len(a)):
        for j in range(len(b)):
            k = 0
            while i + k < len(a) and j + k < len(b) and a[i + k] == b[j + k]: k += 1
            best = max(best, k)
    return best

async def run(a):
    if a.fresh:
        assert a.user.startswith("test_"), "--fresh only for test accounts"
        c = sqlite3.connect(DB)
        c.execute("UPDATE interviews SET status=?, current_item=1, summary=?, preferred_name=? WHERE user_id=(SELECT id FROM users WHERE username=?)", ("not_started", "", "", a.user))
        c.commit(); c.close()
    S = dict(ready=None, ended=None, epoch=0, play_end=0.0, item=1, audio=[], flush=[], msgs=[])
    frames = deque()
    async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as http:
        r = await http.post(BASE + "/api/login", json={"username": a.user, "password": password(a.user)}); log("login", r.status)
        ws = await http.ws_connect(BASE.replace("http", "ws") + "/ws/interview", max_msg_size=0)

        async def sender():
            nxt = time.time(); z = np.zeros(1600, np.float32)
            while not S["ended"]:
                if ws.closed: return
                if S["ready"]:
                    fr = frames.popleft() if frames else z
                    try: await ws.send_bytes((np.clip(fr, -1, 1) * 32767).astype("<i2").tobytes())
                    except Exception: return
                nxt += 0.1; await asyncio.sleep(max(0.0, nxt - time.time()))

        async def receiver():
            async for m in ws:
                if m.type == aiohttp.WSMsgType.BINARY:
                    e = struct.unpack("<I", m.data[:4])[0]; n = (len(m.data) - 4) // 2
                    if e < S["epoch"]: continue
                    now = time.time(); S["audio"].append((now, n / 24000, e))
                    S["play_end"] = max(S["play_end"], now) + n / 24000
                elif m.type == aiohttp.WSMsgType.TEXT:
                    d = json.loads(m.data); S["msgs"].append(d)
                    if d["t"] not in ("speaking",): log("<-", d)
                    if d["t"] == "ready": S["ready"] = d; S["item"] = d["item"]
                    elif d["t"] == "progress": S["item"] = d["item"]
                    elif d["t"] == "flush": S["epoch"] = d["e"]; S["play_end"] = time.time(); S["flush"].append(time.time())
                    elif d["t"] in ("end", "busy", "duplicate"): S["ended"] = S["ended"] or d.get("reason", d["t"])
            S["ended"] = S["ended"] or "socket_closed"

        tasks = [asyncio.create_task(sender()), asyncio.create_task(receiver())]

        async def wait_start(t_from, limit=60):
            """time the first interviewer audio arrived after t_from"""
            t = time.time()
            while time.time() - t < limit and not S["ended"]:
                x = [w for w, _, _ in S["audio"] if w > t_from]
                if x: return x[0]
                await asyncio.sleep(0.05)
            return None

        async def wait_done(quiet=1.5, limit=90):
            t = time.time()
            while time.time() - t < limit and not S["ended"]:
                if S["audio"] and time.time() > S["play_end"] + quiet: return
                await asyncio.sleep(0.1)

        async def say(name):
            x = load16(name)
            for i in range(0, len(x), 1600): frames.append(np.pad(x[i:i + 1600], (0, max(0, 1600 - len(x[i:i + 1600])))))
            t = time.time(); log("-> says %s (%.1fs)" % (name, len(x) / 16000))
            while frames and not S["ended"]: await asyncio.sleep(0.05)
            return t

        while not S["ready"] and not S["ended"]: await asyncio.sleep(0.1)
        await wait_done(quiet=1.2, limit=120)                                  # intro
        t_said = await say("participant_01.wav")

        # A: brief back-channel while the interviewer asks item 2
        await wait_start(t_said)
        await asyncio.sleep(1.5); nflush = len(S["flush"])
        await say("bc_en.wav")
        await wait_done()
        check("A no interruption by a brief 嗯", len(S["flush"]) == nflush, "flushes during reply: %d" % (len(S["flush"]) - nflush))
        t_q = time.time(); await asyncio.sleep(4.0)
        late = [w for w, _, _ in S["audio"] if w > t_q]
        check("A no restart or resume after the 嗯", not late, "%d audio chunks arrived in the 4 s after the question" % len(late))

        # B: real interruption while the interviewer asks the next item
        t_said = await say("participant_02.wav")
        await wait_start(t_said)
        await asyncio.sleep(2.0); nflush = len(S["flush"])
        task = asyncio.create_task(say("interrupt.wav")); t_int = time.time()
        while len(S["flush"]) == nflush and time.time() - t_int < 4: await asyncio.sleep(0.02)
        dt = (S["flush"][nflush] - t_int) if len(S["flush"]) > nflush else None
        check("B playback stopped by a real interruption", dt is not None and dt < 1.5, "flush %s after the interruption began" % (("%.2fs" % dt) if dt else "never"))
        await task; t_end = time.time()
        talk_over = [w for w, _, e in S["audio"] if dt is not None and t_int + dt < w < t_end + 0.3]
        check("B interviewer silent while the participant talks", not talk_over, "%d audio chunks during the interruption" % len(talk_over))
        await wait_start(t_end); await wait_done()

        # C: hesitant fragment, pause, then the answer
        item_before = S["item"]
        await say("fragment.wav"); t_frag_end = time.time()
        await asyncio.sleep(3.5)
        early = [w for w, _, _ in S["audio"] if w > t_frag_end]
        log("   interviewer audio during the 3.5 s pause after the fragment: %s" % (("yes, %.1fs after it" % (early[0] - t_frag_end)) if early else "none"))
        if early: await wait_done()
        check("C fragment does not move the interview on", S["item"] == item_before, "item %s -> %s" % (item_before, S["item"]))
        k = S["item"]; t_said = await say(("participant_%02d.wav" % k) if k <= 14 else "filler.wav")
        await wait_start(t_said); await wait_done()
        log("-> leaves"); await ws.send_str(json.dumps({"t": "end"}))
        t = time.time()
        while not S["ended"] and time.time() - t < 60: await asyncio.sleep(0.3)
        for t in tasks: t.cancel()
        if not ws.closed: await ws.close()
    await asyncio.sleep(2)
    c = sqlite3.connect(DB)
    sid = c.execute("SELECT s.id FROM sessions s JOIN interviews i ON s.interview_id=i.id JOIN users u ON i.user_id=u.id WHERE u.username=? ORDER BY s.id DESC LIMIT 1", (a.user,)).fetchone()[0]
    rows = c.execute("SELECT t_start, speaker, item, text FROM turns WHERE session_id=? ORDER BY t_start", (sid,)).fetchall()
    log("transcript of session %d:" % sid)
    for t, sp, it, tx in rows: print("   %6.1f %s [%s] %s" % (t, "P" if sp == "participant" else "I", it, tx))
    iv = [tx for _, sp, _, tx in rows if sp == "interviewer"]
    rep = max((lcs(iv[i], iv[i + 1]) for i in range(len(iv) - 1)), default=0)
    check("B no repeated wording between consecutive interviewer turns", rep < 8, "longest shared run %d chars" % rep)
    log("SUMMARY: %d/%d passed" % (sum(ok for _, ok in RESULTS), len(RESULTS)))

p = argparse.ArgumentParser(); p.add_argument("--user", required=True); p.add_argument("--fresh", action="store_true")
asyncio.run(run(p.parse_args()))
