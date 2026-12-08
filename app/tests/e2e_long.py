"""Long and hesitant answers against the live platform: does the interviewer wait until the participant has finished, and
does it answer promptly and smoothly once they have? A simulated participant (frames with capture times, as the page sends
them) answers parts 1 and 2 normally, then gives one answer per case (clips from eval/make_long_clips.py):
  long70     a 70 s answer, pauses of 0.5-1.8 s between sentences
  fillers    嗯…… 这个…… 怎么说呢…… with pauses of 1.2-3.5 s, about 30 s
  halting    我…… 我那时候…… 因为…… with pauses of 4-8 s in mid-sentence (all under the 10 s check-in)
  slowstart  18 s of silence before the answer begins (the 10 s check-in is expected), then a hesitant answer
  pause13    a 13 s pause in mid-sentence (the continuer 嗯，你接着说 at 10 s is expected), then the rest of the answer
  long150    a 150 s answer
For each case, from the recording and the session data: what the interviewer said while the answer was under way (a free
reply counts as cutting in; a check-in or continuer only after 10 s of silence, as designed, counted from the end of the
last speech of either side), how long after the answer ended the reply started (prompt: within 3 s, or within the longest
pause of their own in the answer plus 1.5 s for someone who pauses longer: the interviewer waits that long by design), breaks
in that reply, and whether the whole answer was transcribed. The turn checks of the engine during each answer are listed
from its log. The interview row of the test account is restored after.
usage: python app/tests/e2e_long.py [--base URL] [--cases long70,fillers,halting,slowstart,pause13,long150] [--user test_p5]
       (about 12 minutes; needs the system otherwise idle)"""
import argparse, asyncio, json, os, re, sqlite3, sys, time
from datetime import datetime, timezone
import aiohttp, numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_storage import AUD, DB, FAILS, LOCAL, PROJ, Visit, bigram_recall, check, clip16, log, password, saved   # noqa: E402

ENGINE_LOG = PROJ + "/third_party/sophon-realtime/flash/logs/server_18000.log"
META = json.load(open(AUD + "long_texts.json", encoding="utf-8"))
CASES = ["long70", "fillers", "halting", "slowstart", "pause13", "long150"]
QUIET_LINES = ("continue", "silence10", "silence30", "silence50")   # allowed during an answer only after 10 s of silence
REPLY_OK_S = 3.0                                                       # a reply this soon after the answer ended is prompt ...
PAUSE_OK_S = 1.5                                                       # ... or this soon after their longest own pause in it


async def reply_after(v, k0, timeout=45):
    """Wait for the reply to the answer just given: at least 2.5 s of interviewer audio after it (a short line such as the
    continuer does not count), then until it has played out."""
    t = time.time()
    while v.ended is None and time.time() - t < timeout and sum(len(x) for x in v.recv[k0:]) < 2.5 * 24000:
        await asyncio.sleep(0.2)
    while v.ended is None and time.time() < v.play_end + 1.2 and time.time() - t < timeout + 60:
        await asyncio.sleep(0.2)


def engine_checks(wall0, t_from, t_to):
    """Turn checks and reply releases of the engine (its log, second resolution) between two recording times."""
    out = []
    a, b = wall0 + t_from - 1, wall0 + t_to + 1
    for line in open(ENGINE_LOG, encoding="utf-8", errors="replace"):
        if "turn check" not in line and "reply emitted" not in line and "reply released" not in line: continue
        m = re.search(r"INFO (\d\d-\d\d \d\d:\d\d:\d\d)", line)
        if not m: continue
        w = datetime.strptime("2026-" + m.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        if a <= w <= b:
            s = line.split("] ", 1)[-1].strip()
            out.append((w - wall0, re.sub(r"sophon (turn check|timing): ", "", s)[:110]))
    return out


async def main(a):
    base = a.base.rstrip("/"); cases = [c for c in a.cases.split(",") if c]
    con = sqlite3.connect(DB, timeout=30)
    cols = "status, current_item, summary, preferred_name, started_at, completed_at, updated_at"
    uid, ivid = con.execute("SELECT u.id, i.id FROM users u JOIN interviews i ON i.user_id=u.id WHERE u.username=?", (a.user,)).fetchone()
    keep = con.execute("SELECT %s FROM interviews WHERE id=?" % cols, (ivid,)).fetchone()
    last = con.execute("SELECT COALESCE(MAX(id), 0) FROM sessions").fetchone()[0]
    marks = {}
    try:
        con.execute("UPDATE interviews SET status=?, current_item=1, summary=?, preferred_name=NULL, started_at=NULL, completed_at=NULL WHERE id=?",
                    ("not_started", "", ivid)); con.commit()
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as http:
            r = await http.post(base + "/api/login", json={"username": a.user, "password": password(a.user)})
            if r.status != 200: sys.exit("login failed")
            st = await (await http.get(base + "/api/interview/state")).json()
            if st["busy"] or st["waiting"] or st["queue"]: sys.exit("system not idle: %s" % st)
            v = Visit(http, base); m = await v.open()
            if not m: sys.exit("no ready: %s" % v.ended)
            plan = [("participant_01.wav", None), ("participant_02.wav", None)] + [("long_%s.wav" % c, c) for c in cases]
            k0 = 0
            for name, case in plan:
                await reply_after(v, k0)
                if v.ended: log("interview ended early: %s" % v.ended); break
                x = clip16(name); i0 = len(v.sent) + len(v.frames)
                for i in range(0, len(x), 1600): v.frames.append(np.pad(x[i:i + 1600], (0, max(0, 1600 - len(x[i:i + 1600])))))
                if case: marks[case] = (i0, len(x))
                log("-> part %d: %s  %.1f s" % (v.item, name, len(x) / 16000))
                while v.frames and v.ended is None: await asyncio.sleep(0.1)
                k0 = len(v.recv)
            await reply_after(v, k0)
            await v.leave(); log("-> end button")
        sid = await saved(con, ivid, last)
    finally:
        await saved(con, ivid, last)
        con.execute("UPDATE interviews SET %s WHERE id=?" % ", ".join(c.strip() + "=?" for c in cols.split(",")), (*keep, ivid)); con.commit()
        log("test account restored")
    analyse(con, sid, v, marks)


def analyse(con, sid, v, marks):
    rd, dur = con.execute("SELECT rec_dir, duration_s FROM sessions WHERE id=?", (sid,)).fetchone()
    wall0 = json.load(open(os.path.join(rd, "meta.json")))["started_wall"]
    rec = np.fromfile(os.path.join(rd, "participant.pcm"), "<i2"); sent = np.concatenate(v.sent)
    off = int(np.flatnonzero(rec)[0] - np.flatnonzero(sent)[0])
    check("session %d: microphone track as captured (nothing inserted or shifted)" % sid,
          np.array_equal(rec[off:off + len(sent)], sent[:len(rec) - off]))
    ev = [json.loads(l) for l in open(os.path.join(rd, "events.jsonl"), encoding="utf-8")]
    line_of = {}
    for e in ev:
        if e["kind"] == "interviewer_turn": line_of.setdefault(e["text"], []).append(e)
    turns = con.execute("SELECT speaker, t_start, t_end, text, scripted FROM turns WHERE session_id=? ORDER BY t_start, id", (sid,)).fetchall()
    I = []
    for sp, t0, t1, text, scr in turns:
        if sp != "interviewer": continue
        e = line_of[text].pop(0) if line_of.get(text) else {}
        kind = e.get("line") or ("scripted" if scr else "reply")
        I.append(dict(t0=t0, t1=t1, text=text, kind=kind, stalls=e.get("stalls", 0), stall_ms=e.get("stall_ms", 0)))
    P = [(t0, t1, text) for sp, t0, t1, text, scr in turns if sp == "participant"]
    rows = []
    for case, (i0, n) in marks.items():
        meta = META["long_%s.wav" % case]; c0 = (off + i0 * 1600) / 16000
        speech = [(c0 + s, c0 + e, t) for s, e, t in meta["speech"]]
        a0, a1 = speech[0][0], speech[-1][1]
        log("== %s: answer %.1f-%.1f s in the recording (%.0f s, longest pause %.1f s)" % (case, a0, a1, a1 - a0, max(meta["pauses"] or [0])))
        bad, ok_lines = [], []
        for t in I:
            if not c0 + 0.1 < t["t0"] < a1 - 0.2: continue
            before = [e for s, e, _ in speech if e <= t["t0"]] + [u["t1"] for u in I if u["t1"] <= t["t0"]]
            quiet = t["t0"] - (max(before) if before else c0)       # the clip may start with silence: not a speech end
            said = "%+.1f s, after %.1f s of silence, %s: %s" % (t["t0"] - a0, quiet, t["kind"], t["text"][:40])
            (ok_lines if t["kind"] in QUIET_LINES and quiet >= 9.5 else bad).append(said)
        for s in ok_lines: log("   allowed during the answer: " + s)
        for s in bad: log("   CUT IN: " + s)
        cuts = [e for e in ev if e["kind"] == "barge_in" and c0 < e["t"] < a1]
        check("%s: the interviewer let the participant finish" % case, not bad, "%d cut-in(s), %d interrupted reply/replies" % (len(bad), len(cuts)))
        nxt = [t for t in I if t["t0"] >= a1 - 0.2]
        rep = nxt[0] if nxt else None
        lat = rep["t0"] - a1 if rep else None
        if rep: log("   next: %.1f s after the end, %s: %s" % (lat, rep["kind"], rep["text"][:60]))
        own = [b[0] - a[1] for a, b in zip(speech, speech[1:]) if b[0] - a[1] < 10]      # 10 s and more: the continuer asked
        ok_s = max(REPLY_OK_S, max(own + [0]) + PAUSE_OK_S)
        check("%s: a reply within %.1f s of the end" % (case, ok_s), rep is not None and rep["kind"] == "reply" and lat <= ok_s,
              "%s after %s s" % (rep and rep["kind"], lat is not None and round(lat, 1)))
        if rep and rep["kind"] == "reply":
            check("%s: the reply played without breaks" % case, rep["stall_ms"] < 150, "%d break(s), %d ms" % (rep["stalls"], rep["stall_ms"]))
        seg = [t for s, e, t in P if c0 - 0.5 <= s <= a1 + 1.0]
        r = bigram_recall(meta["spoken_text"], "".join(seg))
        check("%s: the whole answer transcribed (%.0f%% of character pairs, %d segment(s))" % (case, 100 * r, len(seg)), r >= 0.85)
        for t, s in engine_checks(wall0, c0, a1 + 3):
            log("   engine %+6.1f s  %s" % (t - a0, s))
        rows.append((case, a1 - a0, max(meta["pauses"] or [0]), len(bad), lat, rep and rep["kind"], rep and rep["stall_ms"], r))
    log("")
    log("case        answer  max pause  cut-ins  next turn after   breaks  words")
    for case, ln, mp, nb, lat, kind, sm, r in rows:
        log("%-10s %6.0fs %9.1fs %8d %7s %-9s %7s %5.0f%%" % (case, ln, mp, nb, "-" if lat is None else "%.1fs" % lat, kind or "-",
                                                          "-" if sm is None else "%dms" % sm, 100 * r))
    log("%d failed: %s" % (len(FAILS), FAILS) if FAILS else "all passed")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--base", default=LOCAL)
    p.add_argument("--cases", default=",".join(CASES))
    p.add_argument("--user", default="test_p5")
    asyncio.run(main(p.parse_args()))
