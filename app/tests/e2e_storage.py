"""Live check that an interview over a public address stores everything, also when the connection drops.
test_p1 starts a fresh interview through the public address (Cloudflare), answers a few parts, loses its connection: the
socket is torn down without a close message. It comes back within the reconnect hold, answers a few more parts and presses
the end button. Then, for both sessions: the session rows (end reason, parts, duration), the recording files (format,
length), the microphone audio sample for sample against what was sent, the interviewer audio against what the browser
received, the transcript (both speakers, times inside the recording, participant words against the clip scripts), the saved
progress, the admin detail and audio on the SSH-tunnel address, an export zip of the two sessions, and that no admin path
answers on the public address, even with an admin cookie. The interview row is restored after; the two sessions stay.
The simulated page sends what the real one does: the mic hello, then each 100 ms frame with its capture time. --stall S D
holds the frames of the second visit for D s, S s after it starts, then sends them in a burst (a network stall: the stored
microphone track must not shift; before capture times, stalls of 2.5-4.7 s through Cloudflare shifted it by that much).
usage: python app/tests/e2e_storage.py [--base https://interview.genaidbt.top] [--turns 4 3] [--stall 20 3]
       (about 6 minutes; needs the system otherwise idle)"""
import argparse, asyncio, csv, io, json, os, re, sqlite3, struct, sys, time, zipfile
from collections import deque
import aiohttp, numpy as np, soundfile as sf

PROJ = "/SMIIPdata3/lh449/full_duoplex"; LOCAL = "http://127.0.0.1:18100"; AUD = PROJ + "/eval/audio/"
DB = PROJ + "/data/db/platform.sqlite3"; USER = "test_p1"; ADMIN = "test_admin"
sys.path.insert(0, PROJ + "/app")
from server import script                    # noqa: E402
T0 = time.time(); FAILS = []
TEXTS = {**json.load(open(AUD + "participant_texts.json", encoding="utf-8")), **json.load(open(AUD + "extra_texts.json", encoding="utf-8"))}


def log(*a): print("[%6.1f]" % (time.time() - T0), *a, flush=True)


def check(name, ok, detail=""):
    log(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)


def password(user):
    for line in open(PROJ + "/data/db/test_accounts.txt", encoding="utf-8"):
        f = line.rstrip("\n").split("\t")
        if len(f) == 3 and f[1] == user: return f[2]
    sys.exit("unknown test user " + user)


def clip16(name):           # the clip as the browser sends it: 16 kHz int16
    x, sr = sf.read(AUD + name, dtype="float32")
    if x.ndim > 1: x = x.mean(1)
    n = int(len(x) * 16000 / sr)
    x = np.interp(np.arange(n) * sr / 16000, np.arange(len(x)), x)
    return (np.clip(x, -1, 1) * 32767).astype("<i2")


def bigram_recall(want, got):
    norm = lambda s: re.sub(r"[\W_]+", "", s)
    w, g = norm(want), norm(got)
    a = [w[i:i + 2] for i in range(len(w) - 1)]; b = {}
    for i in range(len(g) - 1): b[g[i:i + 2]] = b.get(g[i:i + 2], 0) + 1
    hit = 0
    for x in a:
        if b.get(x): b[x] -= 1; hit += 1
    return hit / max(1, len(a))


class Visit:
    """One connection to /ws/interview, as the browser: 100 ms microphone frames from ready on, interviewer audio by epoch."""
    def __init__(self, http, base, stall=None):
        self.http, self.base = http, base
        self.stall = stall                    # (s after ready, s): frames held back that long, then sent in a burst (a network stall)
        self.sent = []; self.clips = []; self.recv = []; self.flushes = 0
        self.ready = None; self.ended = None; self.item = 1; self.epoch = 0
        self.play_end = 0.0; self.heard = False; self.frames = deque()

    async def open(self):
        self.ws = await self.http.ws_connect(self.base.replace("http", "ws", 1) + "/ws/interview", max_msg_size=0)
        await self.ws.send_str(json.dumps({"t": "mic", "v": 2}))       # frames carry their capture time, as the page sends them
        self.tasks = [asyncio.create_task(self._send()), asyncio.create_task(self._recv())]
        t = time.time()
        while self.ready is None and self.ended is None and time.time() - t < 60: await asyncio.sleep(0.1)
        return self.ready

    async def _send(self):
        nxt = time.time(); z = np.zeros(1600, "<i2"); held = []; t_ready = None
        while not self.ws.closed and self.ended is None:
            if self.ready:
                t_ready = t_ready or nxt
                fr = self.frames.popleft() if self.frames else z
                held.append(struct.pack("<d", nxt + 0.1) + fr.tobytes()); self.sent.append(fr)
                if self.stall and t_ready + self.stall[0] <= nxt < t_ready + self.stall[0] + self.stall[1]:
                    if len(held) == 1: log("   (network stall: frames held back for %.0f s)" % self.stall[1])
                else:
                    try:
                        for b in held: await self.ws.send_bytes(b)
                    except Exception: return
                    held = []
            nxt += 0.1; await asyncio.sleep(max(0.0, nxt - time.time()))

    async def _recv(self):
        try:
            async for m in self.ws:
                if m.type == aiohttp.WSMsgType.BINARY:
                    e = struct.unpack("<I", m.data[:4])[0]; x = np.frombuffer(m.data[4:], "<i2")
                    self.recv.append(x)
                    if e < self.epoch: continue
                    self.play_end = max(self.play_end, time.time()) + len(x) / 24000; self.heard = True
                elif m.type == aiohttp.WSMsgType.TEXT:
                    d = json.loads(m.data)
                    if d.get("t") != "speaking": log("   <-", d)
                    if d["t"] == "ready": self.ready = d; self.item = d["item"]
                    elif d["t"] == "progress": self.item = d["item"]
                    elif d["t"] == "flush": self.epoch = d["e"]; self.flushes += 1; self.play_end = time.time()
                    elif d["t"] in ("end", "busy", "duplicate"): self.ended = self.ended or d.get("reason", d["t"])
        except Exception as ex:
            log("   socket error", repr(ex))
        self.ended = self.ended or "socket_closed"

    async def talk(self, turns, answered):
        for turn in range(turns):
            t = time.time()
            while self.ended is None and not (self.heard and time.time() > self.play_end + 1.2):
                if time.time() - t > 120: log("WARN interviewer silent for 120 s"); break
                await asyncio.sleep(0.2)
            if self.ended: return
            k = self.item
            name = "participant_%02d.wav" % k if k not in answered and k <= 14 else "filler.wav"; answered.add(k)
            x = clip16(name); self.clips.append(name)
            for i in range(0, len(x), 1600): self.frames.append(np.pad(x[i:i + 1600], (0, max(0, 1600 - len(x[i:i + 1600])))))
            log("-> turn %d (part %d): %s  %.1fs" % (turn + 1, k, name, len(x) / 16000))
            self.heard = False
            while self.frames and self.ended is None: await asyncio.sleep(0.1)
        t = time.time()                               # the reply to the last answer plays out
        while self.ended is None and not (self.heard and time.time() > self.play_end + 1.2) and time.time() - t < 90:
            await asyncio.sleep(0.2)

    async def drop(self):       # the network goes away: the TCP connection is torn down, no close message
        self.ws._conn.transport.abort()
        await asyncio.sleep(0.5)
        for t in self.tasks: t.cancel()

    async def leave(self):      # the end button
        await self.ws.send_str(json.dumps({"t": "end"}))
        t = time.time()
        while self.ended is None and time.time() - t < 60: await asyncio.sleep(0.2)
        while not self.ws.closed and time.time() - t < 60: await asyncio.sleep(0.2)
        for t in self.tasks: t.cancel()


async def saved(con, ivid, after_sid):
    for _ in range(120):
        r = con.execute("SELECT id FROM sessions WHERE interview_id=? AND id>? AND ended_at IS NOT NULL ORDER BY id DESC LIMIT 1",
                        (ivid, after_sid)).fetchone()
        if r and not con.execute("SELECT COUNT(*) FROM sessions WHERE interview_id=? AND ended_at IS NULL", (ivid,)).fetchone()[0]:
            return r[0]
        await asyncio.sleep(1)
    return None


def nz(x): return x[x != 0]


def verify(con, sid, v, reason, start_item, opening, dropped):
    tag = "session %d" % sid
    s = dict(zip(("started_at", "ended_at", "end_reason", "start_item", "end_item", "duration_s", "rec_dir", "client"),
                 con.execute("SELECT started_at, ended_at, end_reason, start_item, end_item, duration_s, rec_dir, client FROM sessions WHERE id=?",
                             (sid,)).fetchone()))
    check("%s: saved, end reason %s" % (tag, reason), s["ended_at"] and s["end_reason"] == reason, s["end_reason"])
    check("%s: starts at part %d, reached part %s" % (tag, start_item, s["end_item"]), s["start_item"] == start_item and (s["end_item"] or 0) >= start_item)
    check("%s: browser recorded (user agent)" % tag, bool(s["client"]), s["client"])
    d = s["rec_dir"]
    for f in ("participant.pcm", "interviewer.pcm", "events.jsonl", "meta.json"):
        check("%s: %s kept" % (tag, f), os.path.exists(os.path.join(d, f)))
    info = {}
    for f, sr, ch in (("participant.wav", 16000, 1), ("interviewer.wav", 24000, 1), ("mix_stereo.wav", 24000, 2)):
        p = os.path.join(d, f)
        info[f] = sf.info(p) if os.path.exists(p) else None
        check("%s: %s, %d Hz, %d channel(s)" % (tag, f, sr, ch), info[f] and info[f].samplerate == sr and info[f].channels == ch,
              info[f] and "%.1f s" % info[f].duration)
    mix = info["mix_stereo.wav"]
    check("%s: recording length = saved duration" % tag, mix and abs(mix.duration - (s["duration_s"] or 0)) < 0.05,
          "%.2f s vs %.2f s" % (mix.duration if mix else -1, s["duration_s"] or 0))
    rec = np.fromfile(os.path.join(d, "participant.pcm"), "<i2"); sent = np.concatenate(v.sent) if v.sent else np.zeros(0, "<i2")
    off = int(np.flatnonzero(rec)[0] - np.flatnonzero(sent)[0]) if rec.any() and sent.any() else -1
    n = len(rec) - off
    check("%s: microphone track = what was captured, nothing inserted or shifted (%.2f s before the first frame, %.1f s of %.1f s sent stored)"
          % (tag, off / 16000, n / 16000, len(sent) / 16000),
          off >= 0 and n <= len(sent) and np.array_equal(rec[off:], sent[:n]) and len(sent) - n <= 1.5 * 16000)   # frames still on
          # their way when the connection dropped, or sent after the end button (the server stops reading then), are not stored
    rn, sn = nz(rec), nz(sent)
    same = np.array_equal(rn, sn[:len(rn)]) and (len(rn) == len(sn) or dropped and len(sn) - len(rn) <= 16000)
    check("%s: microphone audio stored sample for sample as sent (%d speech samples sent, %d stored; %.1f s silence padded for late frames)"
          % (tag, len(sn), len(rn), max(0, len(rec) - len(sent)) / 16000), same)

    irec = np.fromfile(os.path.join(d, "interviewer.pcm"), "<i2"); got = np.concatenate(v.recv) if v.recv else np.zeros(0, "<i2")
    a, b = nz(irec), nz(got)
    if v.flushes == 0:
        ok = np.array_equal(b, a[:len(b)]) and (len(a) == len(b) or dropped)
        check("%s: interviewer audio stored = what the browser received (%.1f s received, %.1f s stored%s)"
              % (tag, len(b) / 24000, len(a) / 24000, ", the rest was sent after the drop" if len(a) > len(b) else ""), ok)
    else:
        check("%s: interviewer audio stored ~ received (%d interruptions: cut replies fade differently, length compared only)"
              % (tag, v.flushes), abs(len(a) - len(b)) < 0.1 * max(1, len(b)), "%.1f s vs %.1f s" % (len(a) / 24000, len(b) / 24000))

    ev = []
    for line in open(os.path.join(d, "events.jsonl"), encoding="utf-8"):
        try: ev.append(json.loads(line))
        except Exception: ev.append(None)
    kinds = [e["kind"] for e in ev if e]
    check("%s: events.jsonl, %d events, every line readable, session_start first, gate counts last" % (tag, len(ev)),
          ev and None not in ev and kinds[0] == "session_start" and kinds[-1] == "gate")
    if reason == "participant_exit": check("%s: the end button is in the events" % tag, "participant_exit" in kinds)

    turns = con.execute("SELECT speaker, t_start, t_end, text, item, scripted FROM turns WHERE session_id=? ORDER BY t_start, id", (sid,)).fetchall()
    P = [t for t in turns if t[0] == "participant"]; I = [t for t in turns if t[0] == "interviewer"]
    check("%s: transcript has %d participant and %d interviewer turns" % (tag, len(P), len(I)), len(P) >= 1 and len(I) >= 2)
    check("%s: first interviewer turn is the scripted %s" % (tag, "resume message" if opening is script.RESUME else "opening"),
          I and I[0][5] == 1 and (I[0][3] or "")[:12] == opening[:12], I and I[0][3][:30])
    dur = s["duration_s"] or 0
    bad = [t for t in turns if not t[3] or t[1] is None or t[1] < 0 or t[1] > dur + 0.5 or (t[2] is not None and (t[2] < t[1] or t[2] > dur + 0.5))]
    check("%s: every turn has text and times inside the recording" % tag, not bad, bad[:3])
    want = "".join(TEXTS[n]["spoken_text"] for n in v.clips if n in TEXTS); heard = "".join(t[3] for t in P)
    r = bigram_recall(want, heard)
    check("%s: participant transcript matches the clip scripts (character pairs found: %.0f%%)" % (tag, 100 * r), r >= 0.8)
    pw, _ = sf.read(os.path.join(d, "participant.wav"), dtype="float32")
    on = [t for t in P if t[2] and t[2] > t[1] and float(np.sqrt(np.mean(pw[int(t[1] * 16000):int(t[2] * 16000)] ** 2))) > 0.01]
    check("%s: participant turns sit on participant speech in the recording (%d of %d)" % (tag, len(on), len(P)), len(on) == len(P))
    iw, _ = sf.read(os.path.join(d, "interviewer.wav"), dtype="float32")
    on = [t for t in I if float(np.sqrt(np.mean(iw[int(t[1] * 24000):int((t[2] or t[1] + 2) * 24000)] ** 2))) > 0.003]
    check("%s: interviewer turns sit on interviewer speech in the recording (%d of %d)" % (tag, len(on), len(I)), len(on) == len(I))
    return s, turns


async def admin_checks(base, ivid, sids, turns_by_sid):
    async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as http:
        r = await http.post(LOCAL + "/api/login", json={"username": ADMIN, "password": password(ADMIN)})
        check("admin login on the SSH-tunnel address", r.status == 200, r.status)
        tok = r.cookies.get("fd_session").value
        det = await (await http.get(LOCAL + "/api/admin/interviews/%d" % ivid)).json()
        ss = {s["id"]: s for s in det["sessions"]}
        for sid in sids:
            s = ss.get(sid)
            check("admin detail: session %d with %d turns and its audio" % (sid, len(turns_by_sid[sid])),
                  s and len(s["turns"]) == len(turns_by_sid[sid]) and s["has_audio"])
            for kind in ("mix_stereo", "participant", "interviewer"):
                r = await http.get(LOCAL + "/api/admin/audio/%d/%s" % (sid, kind)); body = await r.read()
                size = os.path.getsize(os.path.join(s["rec_dir"], kind + ".wav"))
                check("admin audio: session %d %s.wav plays (%d bytes)" % (sid, kind, size), r.status == 200 and len(body) == size)
        from server import export
        det["sessions"] = [ss[x] for x in sids]; det["incidents"] = [x for x in det["incidents"] if x["session_id"] in sids]
        path = export.build([det], "storage_test_%d.zip" % int(time.time()))
        try:
            z = zipfile.ZipFile(path); names = set(z.namelist())
            folder = "interview_%04d_%s" % (ivid, det["code"] or det["username"])
            for sid in sids:
                rd = ss[sid]["rec_dir"]
                for f in ("mix_stereo.wav", "participant.wav", "interviewer.wav", "events.jsonl"):
                    n = "%s/session_%04d/%s" % (folder, sid, f)
                    check("export: %s" % n, n in names and z.getinfo(n).file_size == os.path.getsize(os.path.join(rd, f)))
            tr = z.read(folder + "/transcript.txt").decode("utf-8")
            nlines = sum(1 for l in tr.splitlines() if re.match(r"\[\d\d:\d\d:\d\d\] \S+?\uff1a", l))
            check("export: transcript.txt has both sessions and all %d turns" % sum(len(turns_by_sid[x]) for x in sids),
                  all("session_%04d" % x in tr for x in sids) and nlines == sum(len(turns_by_sid[x]) for x in sids), nlines)
            rows = list(csv.DictReader(io.StringIO(z.read("metadata.csv").decode("utf-8-sig"))))
            check("export: metadata.csv has a row per session", sorted(int(r["session_id"]) for r in rows) == sorted(sids), len(rows))
            js = json.loads(z.read(folder + "/interview.json"))
            check("export: interview.json has the sessions with their turns", [len(s["turns"]) for s in js["sessions"]] == [len(turns_by_sid[x]) for x in sids])
        finally:
            os.remove(path); log("   (test export removed)")
    if base.startswith("https://"):
        async with aiohttp.ClientSession() as pub:
            for p in ("/admin", "/api/admin/overview", "/api/admin/interviews/%d" % ivid, "/api/admin/audio/%d/mix_stereo" % sids[0],
                      "/api/admin/export?ids=%d" % ivid, "/api/admin/participants"):
                r = await pub.get(base + p, headers={"Cookie": "fd_session=" + tok}, allow_redirects=False)
                check("public address, admin cookie: %s answers 404" % p.split("?")[0], r.status == 404, r.status)


async def main(a):
    base = a.base.rstrip("/")
    con = sqlite3.connect(DB, timeout=30)
    cols = "status, current_item, summary, preferred_name, started_at, completed_at, updated_at"
    uid, ivid = con.execute("SELECT u.id, i.id FROM users u JOIN interviews i ON i.user_id=u.id WHERE u.username=?", (USER,)).fetchone()
    keep = con.execute("SELECT %s FROM interviews WHERE id=?" % cols, (ivid,)).fetchone()
    last = con.execute("SELECT COALESCE(MAX(id), 0) FROM sessions").fetchone()[0]
    answered = set(); held = False
    try:
        con.execute("UPDATE interviews SET status=?, current_item=1, summary=?, preferred_name=NULL, started_at=NULL, completed_at=NULL WHERE id=?",
                    ("not_started", "", ivid)); con.commit()
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as http:
            r = await http.post(base + "/api/login", json={"username": USER, "password": password(USER)})
            sc = r.headers.get("set-cookie", "").lower()
            check("participant login on %s" % base, r.status == 200, r.status)
            if base.startswith("https://"):
                check("session cookie is Secure, HttpOnly, SameSite=Strict", all(x in sc for x in ("secure", "httponly", "samesite=strict")))
            st = await (await http.get(base + "/api/interview/state")).json()
            if st["busy"] or st["waiting"] or st["queue"]: sys.exit("system not idle: %s" % st)

            v1 = Visit(http, base); m = await v1.open()
            check("first visit: a new interview starts at part 1", m and m["item"] == 1 and not m["resumed"], m)
            await v1.talk(a.turns[0], answered)
            await v1.drop(); held = True; log("-> connection dropped (no close message)")
            sid1 = await saved(con, ivid, last)
            check("dropped connection: session saved", sid1 is not None, sid1)
            row = con.execute("SELECT status, current_item, preferred_name FROM interviews WHERE id=?", (ivid,)).fetchone()
            check("dropped connection: progress kept (part %d, name %s)" % (row[1], row[2]), row[0] == "in_progress" and row[1] >= 2)
            st = await (await http.get(base + "/api/interview/state")).json()
            check("dropped connection: the slot is held for this participant", st["queue"] == {"kind": "reconnect", "called": True}, st["queue"])

            v2 = Visit(http, base, stall=(a.stall[0], a.stall[1])); m = await v2.open(); held = False
            check("back within the hold: resumes at part %d" % row[1], m and m["resumed"] and m["item"] == row[1], m)
            await v2.talk(a.turns[1], answered)
            await v2.leave(); log("-> end button")
            check("end button: the browser is told", v2.ended == "exit", v2.ended)
            sid2 = await saved(con, ivid, sid1)
            row2 = con.execute("SELECT status, current_item FROM interviews WHERE id=?", (ivid,)).fetchone()
            check("after the end button: progress kept (part %d)" % row2[1], row2[0] == "in_progress" and row2[1] >= row[1])
        s1, t1 = verify(con, sid1, v1, "disconnected", 1, script.INTRO, True)
        s2, t2 = verify(con, sid2, v2, "participant_exit", row[1], script.RESUME, False)
        await admin_checks(base, ivid, [sid1, sid2], {sid1: t1, sid2: t2})
    finally:
        if held:
            try:
                async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as http:
                    await http.post(base + "/api/login", json={"username": USER, "password": password(USER)})
                    await http.post(base + "/api/queue/leave")
            except Exception: pass
        await saved(con, ivid, last)
        con.execute("UPDATE interviews SET %s WHERE id=?" % ", ".join(c.strip() + "=?" for c in cols.split(",")), (*keep, ivid)); con.commit()
        log("test account restored")
    log("%d failed: %s" % (len(FAILS), FAILS) if FAILS else "all passed")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="https://interview.genaidbt.top")
    p.add_argument("--turns", type=int, nargs=2, default=[4, 3])
    p.add_argument("--stall", type=float, nargs=2, default=[20, 3], help="second visit: frames held back at S s after ready for D s")
    asyncio.run(main(p.parse_args()))
