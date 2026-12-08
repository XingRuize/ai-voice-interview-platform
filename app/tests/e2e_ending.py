"""Ending test against the live platform: the interview resumes at the closing item (13: additions and feedback in one
question) for a test account, then
  E. the participant answers the closing question soon after it is asked (1 s) with an addition and feedback, and says
     "好的，谢谢，再见" over the goodbye. The closing question must be asked once, the interview must end on that first
     goodbye (no second one), the end page must follow the goodbye within about 1.5 s, and nothing may invite later contact.
usage: python app/tests/e2e_ending.py --user test_p5"""
import argparse, asyncio, json, re, sqlite3, struct, sys, time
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

NOTES = chr(10).join(["第2项（称呼）：小雨",
                      "第3项（性心理变化过程）：初中开始觉得自己和男生不一样，高中上网查资料，大学开始留长发。",
                      "第6项（告诉他人与父母）：最先告诉了室友，父母还不知道。",
                      "第11项（激素治疗与手术）：正在服用雌二醇，还没有做手术。"])
LATER = re.compile("以后|随时|再联系|联系我|下次|再聊")
CLOSING = re.compile("补充|反馈|感受|想说|想对")

async def run(a):
    assert a.user.startswith("test_"), "test accounts only"
    c = sqlite3.connect(DB)
    c.execute("UPDATE interviews SET status=?, current_item=13, summary=?, preferred_name=? WHERE user_id=(SELECT id FROM users WHERE username=?)",
              ("in_progress", NOTES, "小雨", a.user))
    c.commit(); c.close()
    S = dict(ready=None, ended=None, end_t=None, end_gap=None, epoch=0, play_end=0.0, item=1, audio=[], msgs=[])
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
                    elif d["t"] == "flush": S["epoch"] = d["e"]; S["play_end"] = time.time()
                    elif d["t"] == "end" and not S["ended"]:
                        S["end_t"] = time.time(); S["end_gap"] = S["end_t"] - S["play_end"]; S["ended"] = d.get("reason")
            S["ended"] = S["ended"] or "socket_closed"

        tasks = [asyncio.create_task(sender()), asyncio.create_task(receiver())]

        async def wait_start(t_from, limit=60):
            t = time.time()
            while time.time() - t < limit and not S["ended"]:
                x = [w for w, _, _ in S["audio"] if w > t_from]
                if x: return x[0]
                await asyncio.sleep(0.05)
            return None

        async def wait_done(quiet=1.2, limit=90):
            t = time.time()
            while time.time() - t < limit and not S["ended"]:
                if S["audio"] and time.time() > S["play_end"] + quiet: return
                await asyncio.sleep(0.05)

        async def say(name, *more):                                       # more clips follow after a 0.4 s pause
            x = load16(name)
            for m in more: x = np.concatenate([x, np.zeros(6400, np.float32), load16(m)]); name += "+" + m
            for i in range(0, len(x), 1600): frames.append(np.pad(x[i:i + 1600], (0, max(0, 1600 - len(x[i:i + 1600])))))
            t = time.time(); log("-> says %s (%.1fs)" % (name, len(x) / 16000))
            while frames and not S["ended"]: await asyncio.sleep(0.05)
            return t

        while not S["ready"] and not S["ended"]: await asyncio.sleep(0.1)
        await wait_done(limit=60)                                       # resume greeting
        t = await say("participant_01.wav")                             # ready to go on
        await wait_start(t); await wait_done(quiet=1.0)                 # closing question: answer soon (sentence pauses inside a reply reach 0.75 s)
        log("   item now %s" % S["item"])
        t_q = time.time()
        q_audio = sum(d for w, d, _ in S["audio"] if t < w < t_q)
        t_fb = await say("participant_13.wav", "participant_14.wav"); t_fb_end = time.time()
        g0 = await wait_start(t_fb_end)
        if g0:
            log("   goodbye began %.2fs after the participant stopped" % (g0 - t_fb_end))
            await asyncio.sleep(1.0); await say("bye.wav")
        t = time.time()
        while not S["ended"] and time.time() - t < 40: await asyncio.sleep(0.1)
        g_audio = sum(d for w, d, _ in S["audio"] if w > t_fb_end)
        check("E interview completes on the first goodbye", S["ended"] == "completed", "ended=%s" % S["ended"])
        gap = S["end_gap"]
        check("E end follows the goodbye promptly", gap is not None and gap < 1.5,
              ("end message %.2fs after the goodbye audio finished (negative: while it was still playing)" % gap) if gap is not None else "no end")
        st = await (await http.get(BASE + "/api/interview/state")).json()     # right after the end: must already be completed
        await asyncio.sleep(3)
        for t in tasks: t.cancel()
        if not ws.closed: await ws.close()
    check("E interview stored as completed", st.get("status") == "completed", "state %s" % st)
    c = sqlite3.connect(DB)
    sid, rd = c.execute("SELECT s.id, s.rec_dir FROM sessions s JOIN interviews i ON s.interview_id=i.id JOIN users u ON i.user_id=u.id WHERE u.username=? ORDER BY s.id DESC LIMIT 1", (a.user,)).fetchone()
    rows = c.execute("SELECT t_start, speaker, item, text FROM turns WHERE session_id=? ORDER BY t_start", (sid,)).fetchall()
    log("transcript of session %d:" % sid)
    for t, sp, it, tx in rows: print("   %6.1f %s [%s] %s" % (t, "P" if sp == "participant" else "I", it, tx))
    fb = [t for t, sp, _, tx in rows if sp == "participant" and "放松" in (tx or "")]
    after = [tx for t, sp, _, tx in rows if sp == "interviewer" and fb and t > fb[0]]
    before = [tx for t, sp, _, tx in rows if sp == "interviewer" and fb and t < fb[0]]
    check("E exactly one interviewer reply after the feedback", len(after) == 1, "%d replies: %s" % (len(after), after))
    q14 = before[-1] if before else ""
    log("   closing question: %.1f s of audio, %d chars" % (q_audio, len(q14)))
    asks = [x for x in before if CLOSING.search(x or "")]
    check("E the closing question is asked once and ends the turn", len(asks) == 1 and q14.rstrip().endswith(("？", "?")), asks)
    bad = [x for x in [q14] + after if LATER.search(x or "")]
    check("E no invitation to later contact", not bad, str(bad))
    ev = [json.loads(l).get("kind") for l in open(rd + "/events.jsonl", encoding="utf-8")]
    log("   events: closing=%s end_sent=%s" % ("closing" in ev, "end_sent" in ev))
    log("SUMMARY: %d/%d passed" % (sum(ok for _, ok in RESULTS), len(RESULTS)))

p = argparse.ArgumentParser(); p.add_argument("--user", required=True)
asyncio.run(run(p.parse_args()))
