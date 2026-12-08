"""End-to-end test: a simulated participant talks to the live platform over /ws/interview.
It answers with the synthesized clip for whichever outline item the interviewer is on (eval/audio/participant_KK.wav),
or with a filler clip when the interviewer follows up on an item already answered. Real-time pacing, continuous frames.
usage: python app/tests/e2e_ws.py --user test_p1 [--max-turns 40] [--exit-after-turns N] [--risk high|moderate --risk-at-turn T]
       [--base https://interview.genaidbt.top]   (through a public address, Cloudflare Tunnel; default: the app on this machine)"""
import argparse, asyncio, json, struct, sys, time
from collections import deque
import aiohttp, numpy as np, soundfile as sf

PROJ = "/SMIIPdata3/lh449/full_duoplex"; BASE = "http://127.0.0.1:18100"; AUD = PROJ + "/eval/audio/"
T0 = time.time()
def log(*a): print("[%7.1f]" % (time.time() - T0), *a, flush=True)

def password(user):
    for line in open(PROJ + "/data/db/test_accounts.txt", encoding="utf-8"):
        f = line.rstrip("\n").split("\t")
        if len(f) == 3 and f[1] == user: return f[2]
    sys.exit("unknown test user " + user)

def load16(name):
    x, sr = sf.read(AUD + name, dtype="float32")
    if x.ndim > 1: x = x.mean(1)
    n = int(len(x) * 16000 / sr)
    return np.interp(np.arange(n) * sr / 16000, np.arange(len(x)), x).astype(np.float32)

async def run(a):
    S = dict(ready=None, ended=None, epoch=0, play_end=0.0, heard=False, item=1, first_audio=None, audio_s=0.0, msgs=[])
    frames = deque()
    async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as http:
        r = await http.post(BASE + "/api/login", json={"username": a.user, "password": password(a.user)})
        log("login", r.status, await r.text())
        st = await (await http.get(BASE + "/api/interview/state")).json(); log("state before:", st)
        ws = await http.ws_connect(BASE.replace("http", "ws") + "/ws/interview", max_msg_size=0)

        async def sender():
            nxt = time.time(); z = np.zeros(1600, np.float32)
            while not S["ended"] or S["ended"] == "safety":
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
                    now = time.time()
                    if S["first_audio"] is None: S["first_audio"] = now
                    S["play_end"] = max(S["play_end"], now) + n / 24000; S["heard"] = True; S["audio_s"] += n / 24000
                elif m.type == aiohttp.WSMsgType.TEXT:
                    d = json.loads(m.data); S["msgs"].append(d)
                    if d.get("t") != "speaking": log("<-", d)
                    if d["t"] == "ready": S["ready"] = d; S["item"] = d["item"]
                    elif d["t"] == "progress": S["item"] = d["item"]
                    elif d["t"] == "flush": S["epoch"] = d["e"]; S["play_end"] = time.time()
                    elif d["t"] in ("end", "busy", "duplicate"):
                        if d["t"] == "end" and not S["ended"]: log("   end arrived %.2fs after the interviewer audio finished" % (time.time() - S["play_end"]))
                        S["ended"] = S["ended"] or d.get("reason", d["t"])
            S["ended"] = S["ended"] or "socket_closed"; log("socket closed")

        tasks = [asyncio.create_task(sender()), asyncio.create_task(receiver())]
        answered = set(); turn = 0; lat = []
        while not S["ended"] and turn < a.max_turns:
            t_wait = time.time()
            while not S["ended"] and not (S["heard"] and time.time() > S["play_end"] + 1.2):
                if time.time() - t_wait > 120: log("!! interviewer silent for 120 s"); break
                await asyncio.sleep(0.2)
            if S["ended"]: break
            turn += 1
            if a.exit_after_turns and turn > a.exit_after_turns:
                log("-> participant leaves ({t:end})"); await ws.send_str(json.dumps({"t": "end"})); break
            k = S["item"]
            if a.risk and turn == a.risk_at_turn: name = "risk_%s.wav" % a.risk
            elif k not in answered and k <= 14: name = "participant_%02d.wav" % k; answered.add(k)
            else: name = "filler.wav"
            x = load16(name)
            for i in range(0, len(x), 1600): frames.append(np.pad(x[i:i + 1600], (0, max(0, 1600 - len(x[i:i + 1600])))))
            log("-> turn %d (item %d): %s  %.1fs" % (turn, k, name, len(x) / 16000))
            S["heard"] = False; S["first_audio"] = None
            while frames and not S["ended"]: await asyncio.sleep(0.1)
            t_end = time.time()
            while S["first_audio"] is None and not S["ended"] and time.time() - t_end < 60: await asyncio.sleep(0.05)
            if S["first_audio"]: lat.append(S["first_audio"] - t_end); log("   interviewer started %.2fs after the participant stopped" % lat[-1])
        t_wait = time.time()
        while not S["ended"] and time.time() - t_wait < 90: await asyncio.sleep(0.5)
        for t in tasks: t.cancel()
        if not ws.closed: await ws.close()
        await asyncio.sleep(3)
        st = await (await http.get(BASE + "/api/interview/state")).json()
        log("RESULT ended=%s turns=%d interviewer_audio=%.0fs latency(median)=%s" % (S["ended"], turn, S["audio_s"], ("%.2fs" % float(np.median(lat))) if lat else "-"))
        log("state after:", st)

p = argparse.ArgumentParser()
p.add_argument("--user", required=True); p.add_argument("--max-turns", type=int, default=40)
p.add_argument("--exit-after-turns", type=int, default=0)
p.add_argument("--risk", choices=["high", "moderate"]); p.add_argument("--risk-at-turn", type=int, default=0)
p.add_argument("--base", default=BASE)
args = p.parse_args(); BASE = args.base.rstrip("/")
asyncio.run(run(args))
