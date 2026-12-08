"""Live check that leaving a resumed interview before the next question keeps the saved progress.
test_p1 is set to part 9 (then part 2), resumes, and leaves a few seconds in, by the end button and by a dropped
connection; the saved part must stay where it was, and the session record (admin list, export) must say it
reached that part. The interview row is restored after.
usage: python app/tests/e2e_resume.py   (about 1 minute; needs the system otherwise idle)"""
import asyncio, sqlite3, sys
import aiohttp
import e2e_queue as q
from e2e_queue import BASE, DB, Who, check, log, password

USER = "test_p1"


async def ended(con, ivid):           # wait until the session has saved
    for _ in range(60):
        if con.execute("SELECT COUNT(*) FROM sessions WHERE interview_id=? AND ended_at IS NULL", (ivid,)).fetchone()[0] == 0: return
        await asyncio.sleep(1)


async def once(P, con, ivid, item, how):
    con.execute("UPDATE interviews SET status=?, current_item=?, completed_at=NULL WHERE id=?", ("in_progress", item, ivid)); con.commit()
    for k in range(2):
        m = await P.interview()
        check("part %d, round %d: resumes at part %d" % (item, k + 1, item), m and m["t"] == "ready" and m["item"] == item and m["resumed"], m)
        await asyncio.sleep(4)
        if how == "end": await P.end_interview()
        else: await P.drop_interview()
        await ended(con, ivid)
        row = con.execute("SELECT status, current_item FROM interviews WHERE id=?", (ivid,)).fetchone()
        check("part %d, round %d: leaving (%s) keeps part %d" % (item, k + 1, how, item), row == ("in_progress", item), row)
        se = con.execute("SELECT start_item, end_item FROM sessions WHERE interview_id=? ORDER BY id DESC LIMIT 1", (ivid,)).fetchone()
        check("part %d, round %d: session record says parts %d to %d" % (item, k + 1, item, item), se == (item, item), se)
        if how == "drop": await P.http.post(BASE + "/api/queue/leave")     # give up the reconnect hold
    st = await P.state(); check("part %d: start page still offers to continue" % item, st["resume"] and st["item"] == item, st)


async def main():
    con = sqlite3.connect(DB, timeout=30)
    cols = "status, current_item, summary, preferred_name, started_at, completed_at, updated_at"
    uid, ivid = con.execute("SELECT u.id, i.id FROM users u JOIN interviews i ON i.user_id=u.id WHERE u.username=?", (USER,)).fetchone()
    saved = con.execute("SELECT %s FROM interviews WHERE id=?" % cols, (ivid,)).fetchone()
    try:
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as http:
            r = await http.post(BASE + "/api/login", json={"username": USER, "password": password(USER)})
            if r.status != 200: sys.exit("login failed")
            P = Who("P", http)
            st = await P.state()
            if st["busy"] or st["waiting"]: sys.exit("system not idle: %s" % st)
            await once(P, con, ivid, 9, "end")
            await once(P, con, ivid, 2, "end")
            await once(P, con, ivid, 9, "drop")
    finally:
        await ended(con, ivid)
        con.execute("UPDATE interviews SET %s WHERE id=?" % ", ".join(c.strip() + "=?" for c in cols.split(",")), (*saved, ivid))
        con.commit(); log("test account restored")
    log("%d failed: %s" % (len(q.FAILS), q.FAILS) if q.FAILS else "all passed")
    sys.exit(1 if q.FAILS else 0)

if __name__ == "__main__":
    asyncio.run(main())
