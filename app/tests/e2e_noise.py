"""Background-noise test against the live platform: a simulated participant over /ws/interview, real-time pacing.
  D. 1 s into the reply that asks item 2, 21 s of real background noise without speech (eval/audio/noise.wav: a burst,
     rustling, knocks; eval/make_noise_clip.py): the interviewer finishes its reply without being stopped, says nothing
     more while only noise is heard, and answers promptly once the participant then speaks.
usage: python app/tests/e2e_noise.py --user test_p5 --fresh"""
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

        # D: background noise while the interviewer asks item 2
        await wait_start(t_said); await asyncio.sleep(1.0); nflush = len(S["flush"])
        task = asyncio.create_task(say("noise.wav"))
        await wait_done(quiet=1.5); t_done = S["play_end"]
        check("D noise does not stop the interviewer", len(S["flush"]) == nflush, "flushes during the reply: %d" % (len(S["flush"]) - nflush))
        await task; t_noise_end = time.time()
        extra = [w for w, _, _ in S["audio"] if t_done + 0.5 < w < t_noise_end]
        check("D noise alone gets no reply", not extra, "%d audio chunks after the reply while only noise was heard (%.1f s of it)" % (len(extra), t_noise_end - t_done))
        await say("participant_02.wav"); t_stop = time.time()
        first = await wait_start(t_noise_end)           # first interviewer audio after the noise: must be the reply to the answer
        dt = (first - t_stop) if first else None
        check("D answer after the noise gets a prompt reply", dt is not None and -0.2 < dt < 2.5,
              "first interviewer audio after the noise came %s the participant stopped" % (("%.2fs after" % dt) if dt is not None and dt >= 0 else (("%.2fs before" % -dt) if dt is not None else "never, after")))
        await wait_done()
        t = time.time()
        while S["item"] < 3 and time.time() - t < 5: await asyncio.sleep(0.1)   # progress follows transcription of the question
        check("D the interview moves on", S["item"] >= 3, "item now %s" % S["item"])
        log("-> leaves"); await ws.send_str(json.dumps({"t": "end"}))
        t = time.time()
        while not S["ended"] and time.time() - t < 60: await asyncio.sleep(0.3)
        for t in tasks: t.cancel()
        if not ws.closed: await ws.close()
    await asyncio.sleep(2)
    c = sqlite3.connect(DB)
    sid = c.execute("SELECT s.id FROM sessions s JOIN interviews i ON s.interview_id=i.id JOIN users u ON i.user_id=u.id WHERE u.username=? ORDER BY s.id DESC LIMIT 1", (a.user,)).fetchone()[0]
    log("transcript of session %d:" % sid)
    for t, sp, it, tx in c.execute("SELECT t_start, speaker, item, text FROM turns WHERE session_id=? ORDER BY t_start", (sid,)):
        print("   %6.1f %s [%s] %s" % (t, "P" if sp == "participant" else "I", it, tx))
    log("SUMMARY: %d/%d passed" % (sum(ok for _, ok in RESULTS), len(RESULTS)))

p = argparse.ArgumentParser(); p.add_argument("--user", required=True); p.add_argument("--fresh", action="store_true")
asyncio.run(run(p.parse_args()))
