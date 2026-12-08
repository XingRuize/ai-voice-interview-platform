"""Web server: pages, participant API, live interview websocket, admin API."""
import asyncio, csv, io, json, logging, os, re, time, zipfile
from pathlib import Path
from fastapi import Body, Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from . import auth, backup, db, lines, mailer, script, waitlist
from .asr import asr
from .config import EXPORT_DIR, LOG_DIR, MAX_CONCURRENT_INTERVIEWS, SESSION_COOKIE, SESSION_TTL_S, WEB_DIR
from .interview import ACTIVE, InterviewSession, get_or_create_interview
from .recorder import finalize

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                    handlers=[logging.FileHandler(LOG_DIR / "app.log"), logging.StreamHandler()])
log = logging.getLogger("app")
app = FastAPI(title="访谈平台", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")
STATUS_ZH = {"not_started": "未开始", "in_progress": "进行中", "completed": "已完成", "stopped_safety": "已因安全原因终止"}
ADMIN_PATHS = ("/admin", "/api/admin")


@app.middleware("http")
async def admin_not_public(request: Request, call_next):
    """The admin pages are not served on the public address (https://interview.ai4psy.cc, Cloudflare Tunnel; the tunnel
    blocks them too, app/ops/cloudflared.yml). Every request that came through Cloudflare carries cf-ray; admins use the
    SSH tunnel to 127.0.0.1:18100, which does not."""
    p = request.url.path
    if "cf-ray" in request.headers and any(p == a or p.startswith(a + "/") for a in ADMIN_PATHS):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return await call_next(request)


def secure(request):
    """Cookies only over HTTPS on the public address. Behind the tunnel the scheme comes from X-Forwarded-Proto (uvicorn
    trusts the forwarding headers from 127.0.0.1, where cloudflared runs); over the SSH tunnel it is plain http."""
    return request.url.scheme == "https"


@app.on_event("startup")
async def startup():
    db.conn()
    for s in db.q("SELECT id, rec_dir FROM sessions WHERE ended_at IS NULL"):       # sessions cut by a crash / restart
        dur = None
        try:
            if s["rec_dir"] and os.path.isdir(s["rec_dir"]): dur = await asyncio.to_thread(finalize, s["rec_dir"])
        except Exception: log.exception("finalize %s", s["rec_dir"])
        db.run("UPDATE sessions SET ended_at=?, end_reason=?, duration_s=? WHERE id=?", (time.time(), "server_error", dur, s["id"]))
    if db.get_setting("hotlines") is None: db.set_setting("hotlines", script.DEFAULT_HOTLINES)
    asyncio.get_event_loop().run_in_executor(None, asr.load)
    asyncio.get_event_loop().create_task(waitlist.loop())
    asyncio.get_event_loop().create_task(backup.loop(lambda: bool(ACTIVE)))   # hourly and nightly backups (backup.py)
    mailer.resend_pending()                    # alerts that had not gone out when the app stopped
    lines.ensure_soon(script.ALL_LINES)        # clips of the fixed lines, made once per voice (lines.py)


def page(name): return FileResponse(WEB_DIR / name, headers={"Cache-Control": "no-store"})


@app.get("/")
def root(request: Request):
    u = auth.read_token(request.cookies.get(SESSION_COOKIE))
    if not u: return page("login.html")
    return RedirectResponse("/admin" if u["role"] == "admin" else "/interview")


@app.get("/interview")
def interview_page(request: Request):
    u = auth.read_token(request.cookies.get(SESSION_COOKIE))
    return page("interview.html") if u and u["role"] == "participant" else RedirectResponse("/")


@app.get("/admin")
def admin_page(request: Request):
    u = auth.read_token(request.cookies.get(SESSION_COOKIE))
    return page("admin.html") if u and u["role"] == "admin" else RedirectResponse("/")


# ---------------- auth ----------------
_fails = {}


@app.post("/api/login")
def login(request: Request, body: dict = Body(...)):
    ip = request.client.host if request.client else "?"
    recent = [t for t in _fails.get(ip, []) if time.time() - t < 300]
    if len(recent) >= 8: raise HTTPException(429, "尝试次数过多，请5分钟后再试")
    u = db.q1("SELECT * FROM users WHERE username=?", ((body.get("username") or "").strip(),))
    if not u or not u["active"] or not auth.check_password(body.get("password") or "", u["pw_hash"]):
        _fails[ip] = recent + [time.time()]; raise HTTPException(401, "账号或密码不正确")
    db.run("UPDATE users SET last_login=? WHERE id=?", (time.time(), u["id"]))
    r = JSONResponse({"role": u["role"]})
    r.set_cookie(SESSION_COOKIE, auth.make_token(u["id"], u["role"]), max_age=SESSION_TTL_S, httponly=True, samesite="strict",
                 secure=secure(request))
    return r


@app.post("/api/logout")
def logout(request: Request):
    r = JSONResponse({"ok": True}); r.delete_cookie(SESSION_COOKIE, httponly=True, samesite="strict", secure=secure(request)); return r


@app.post("/api/password")
def change_password(body: dict = Body(...), u=Depends(auth.current_user)):
    row = db.q1("SELECT pw_hash FROM users WHERE id=?", (u["id"],))
    if not auth.check_password(body.get("old") or "", row["pw_hash"]): raise HTTPException(400, "原密码不正确")
    if len(body.get("new") or "") < 8: raise HTTPException(400, "新密码至少8位")
    db.run("UPDATE users SET pw_hash=? WHERE id=?", (auth.hash_password(body["new"]), u["id"])); return {"ok": True}


# ---------------- participant ----------------
@app.get("/api/interview/state")
async def interview_state(u=Depends(auth.require_participant)):     # async: the waiting line lives on the event loop
    iv = get_or_create_interview(u["id"])
    ec = db.q1("SELECT ec_email, ec_name FROM users WHERE id=?", (u["id"],))
    return {"status": iv["status"], "item": iv["current_item"], "total": script.N_ITEMS,
            "contact": {"email": ec["ec_email"], "name": ec["ec_name"]},
            "can_start": iv["status"] in ("not_started", "in_progress"), "resume": iv["status"] == "in_progress" and iv["current_item"] > 1,
            "busy": u["id"] not in ACTIVE and not waitlist.can_start(u["id"]), "queue": waitlist.status(u["id"]),
            "waiting": waitlist.n_waiting(), "engine_ready": asr._model is not None}


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s.]+$")


@app.post("/api/contact")
def set_contact(body: dict = Body(...), u=Depends(auth.require_participant)):
    """The emergency contact, entered on the start page before every part (required, with consent): e-mailed on a
    high-risk incident of this participant only (mailer.py)."""
    email, name = (body.get("email") or "").strip(), (body.get("name") or "").strip()
    if len(email) > 254 or not EMAIL_RE.match(email): raise HTTPException(400, "请填写有效的邮箱地址")
    if not name or len(name) > 30: raise HTTPException(400, "请填写这位联系人平时怎么称呼你（30 字以内）")
    if body.get("consent") is not True: raise HTTPException(400, "请勾选同意在紧急情况下通知这位联系人")
    db.run("UPDATE users SET ec_email=?, ec_name=?, ec_consent_at=? WHERE id=?", (email, name, time.time(), u["id"]))
    return {"ok": True}


@app.post("/api/queue/leave")
async def queue_leave(u=Depends(auth.require_participant)): return {"left": waitlist.leave(u["id"])}


@app.get("/api/support")
def support(): return {"hotlines": db.get_setting("hotlines", script.DEFAULT_HOTLINES)}


@app.websocket("/ws/interview")
async def ws_interview(ws: WebSocket):
    u = auth.read_token(ws.cookies.get(SESSION_COOKIE))
    if not u or u["role"] != "participant": await ws.close(code=4401); return
    iv = get_or_create_interview(u["id"])
    await ws.accept()
    if iv["status"] not in ("not_started", "in_progress"):
        await ws.send_text(json.dumps({"t": "end", "reason": "closed"})); await ws.close(); return
    ec = db.q1("SELECT ec_email, ec_consent_at FROM users WHERE id=?", (u["id"],))
    if not (ec["ec_email"] and ec["ec_consent_at"]):       # no interview without an emergency contact (set_contact)
        await ws.send_text(json.dumps({"t": "end", "reason": "contact"})); await ws.close(); return
    sess = InterviewSession(ws, u)
    try:
        await sess.run()
    except Exception:
        log.exception("interview session crashed")
        try: await ws.close()
        except Exception: pass
    finally:
        if ACTIVE.get(u["id"]) is sess:      # crashed before saving: save what we have and free the slot for the line
            try: await sess._finish("server_error", client_reason="error")
            except Exception: log.exception("finish after crash")
            if ACTIVE.get(u["id"]) is sess:
                ACTIVE.pop(u["id"], None); waitlist.released(u["id"], "server_error", script.N_ITEMS)


@app.websocket("/ws/queue")
async def ws_queue(ws: WebSocket, join: int = 0):
    """Waiting page: place in line, estimated wait, and the call when it is this participant's turn (waitlist.py)."""
    u = auth.read_token(ws.cookies.get(SESSION_COOKIE))
    if not u or u["role"] != "participant": await ws.close(code=4401); return
    iv = get_or_create_interview(u["id"])
    await ws.accept()
    try:
        if iv["status"] not in ("not_started", "in_progress"): await ws.send_text(json.dumps({"t": "closed"}))
        elif u["id"] in ACTIVE: await ws.send_text(json.dumps({"t": "duplicate"}))
        else: await waitlist.serve(ws, u["id"], bool(join), waitlist.items_left(iv))
    except Exception:
        log.exception("waiting page")
    try: await ws.close()
    except Exception: pass


# ---------------- admin ----------------
PARTICIPANTS_SQL = """SELECT u.id, u.username, u.code, u.age, u.notes, u.active, u.test_kind, u.created_at, u.last_login,
       i.id AS interview_id, i.status, i.current_item, i.started_at, i.completed_at, i.updated_at,
       (SELECT COUNT(*) FROM sessions s WHERE s.interview_id=i.id) AS n_sessions,
       (SELECT COALESCE(SUM(duration_s),0) FROM sessions s WHERE s.interview_id=i.id) AS total_s,
       (SELECT COUNT(*) FROM incidents x WHERE x.interview_id=i.id) AS n_incidents,
       (SELECT COUNT(*) FROM incidents x WHERE x.interview_id=i.id AND x.reviewed_at IS NULL) AS n_unreviewed
       FROM users u LEFT JOIN interviews i ON i.user_id=u.id WHERE u.role=? ORDER BY u.id"""


def _participants(): return db.q(PARTICIPANTS_SQL, ("participant",))


@app.get("/api/admin/overview")
async def overview(a=Depends(auth.require_admin)):
    import aiohttp
    from .config import SOPHON_HTTP
    engine = False
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=3)) as s:
            async with s.get(SOPHON_HTTP + "/health") as r: engine = r.status == 200
    except Exception: pass
    ps = _participants()
    return {"me": a["username"], "engine": engine, "asr": asr._model is not None, "active": len(ACTIVE), "capacity": MAX_CONCURRENT_INTERVIEWS, "waiting": waitlist.n_waiting(),
            "counts": {k: sum(1 for p in ps if (p["status"] or "not_started") == k) for k in STATUS_ZH},
            "participants": len(ps), "backup": backup.summary(), "unreviewed": db.q1("SELECT COUNT(*) AS n FROM incidents WHERE reviewed_at IS NULL")["n"]}


@app.get("/api/admin/participants")
def list_participants(a=Depends(auth.require_admin)): return [dict(p, n_items=script.N_ITEMS) for p in _participants()]


@app.post("/api/admin/participants")
def create_participants(body: dict = Body(...), a=Depends(auth.require_admin)):
    kind = _test_kind(body.get("test_kind"))
    n = max(1, min(200, int(body.get("count") or 1))); prefix = (body.get("prefix") or "P").strip()[:10] or "P"
    out = []
    with db.tx() as c:
        start = (c.execute("SELECT COUNT(*) FROM users WHERE role=?", ("participant",)).fetchone()[0]) + 1
        for k in range(n):
            code = body.get("code") if n == 1 and body.get("code") else "%s%03d" % (prefix, start + k)
            username = body.get("username") if n == 1 and body.get("username") else code.lower()
            if c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone(): raise HTTPException(400, "账号已存在：" + username)
            pw = auth.random_password()
            uid = c.execute("INSERT INTO users(username,pw_hash,role,code,age,notes,test_kind,created_at) VALUES(?,?,?,?,?,?,?,?)",
                            (username, auth.hash_password(pw), "participant", code, body.get("age") if n == 1 else None,
                             body.get("notes") if n == 1 else None, kind, time.time())).lastrowid
            c.execute("INSERT INTO interviews(user_id, created_at) VALUES(?,?)", (uid, time.time()))
            out.append({"username": username, "password": pw, "code": code})
    db.audit(a["username"], "create_participants", ",".join(x["username"] for x in out))
    return {"created": out}


def _test_kind(v):
    """users.test_kind: None (participant), manual (a person testing), auto (automated tests): mailer.py."""
    if v not in (None, "", "manual", "auto"): raise HTTPException(400, "账号类型无效")
    return v or None


@app.patch("/api/admin/participants/{uid}")
def edit_participant(uid: int, body: dict = Body(...), a=Depends(auth.require_admin)):
    if "test_kind" in body: body["test_kind"] = _test_kind(body["test_kind"])
    for k in ("code", "age", "notes", "active", "test_kind"):
        if k in body: db.run("UPDATE users SET %s=? WHERE id=? AND role=?" % k, (body[k], uid, "participant"))
    db.audit(a["username"], "edit_participant", json.dumps({"id": uid, **body}, ensure_ascii=False)); return {"ok": True}


@app.post("/api/admin/participants/{uid}/reset_password")
def reset_password(uid: int, a=Depends(auth.require_admin)):
    pw = auth.random_password()
    db.run("UPDATE users SET pw_hash=? WHERE id=? AND role=?", (auth.hash_password(pw), uid, "participant"))
    db.audit(a["username"], "reset_password", str(uid)); return {"password": pw}


@app.post("/api/admin/interviews/{ivid}/reopen")
def reopen(ivid: int, a=Depends(auth.require_admin)):
    db.run("UPDATE interviews SET status=? WHERE id=? AND status=?", ("in_progress", ivid, "stopped_safety"))
    db.audit(a["username"], "reopen_interview", str(ivid)); return {"ok": True}


def _interview_detail(ivid):
    iv = db.q1("SELECT i.*, u.username, u.code, u.age, u.notes, u.test_kind, u.ec_email, u.ec_name, u.ec_consent_at FROM interviews i JOIN users u ON u.id=i.user_id WHERE i.id=?", (ivid,))
    if not iv: raise HTTPException(404, "not found")
    sessions = db.q("SELECT * FROM sessions WHERE interview_id=? ORDER BY id", (ivid,))
    for s in sessions:
        s["turns"] = db.q("SELECT speaker, t_start, t_end, text, item, scripted FROM turns WHERE session_id=? ORDER BY t_start, id", (s["id"],))
        s["has_audio"] = bool(s["rec_dir"]) and os.path.exists(os.path.join(s["rec_dir"], "mix_stereo.wav"))
    iv["sessions"] = sessions
    iv["incidents"] = [dict(x, test_kind=iv["test_kind"]) for x in db.q("SELECT * FROM incidents WHERE interview_id=? ORDER BY id", (ivid,))]
    iv["outline"] = [{"id": x["id"], "topic": x["topic"]} for x in script.OUTLINE]
    return iv


@app.get("/api/admin/interviews/{ivid}")
def interview_detail(ivid: int, a=Depends(auth.require_admin)): return _interview_detail(ivid)


@app.get("/api/admin/audio/{sid}/{kind}")
def audio(sid: int, kind: str, a=Depends(auth.require_admin)):
    if kind not in ("mix_stereo", "participant", "interviewer"): raise HTTPException(404)
    s = db.q1("SELECT rec_dir FROM sessions WHERE id=?", (sid,))
    p = Path(s["rec_dir"]) / (kind + ".wav") if s and s["rec_dir"] else None
    if not p or not p.exists(): raise HTTPException(404, "录音不存在")
    return FileResponse(p, media_type="audio/wav")


@app.get("/api/admin/incidents")
def incidents(a=Depends(auth.require_admin)):
    return db.q("SELECT x.*, u.code, u.username, u.test_kind FROM incidents x JOIN interviews i ON i.id=x.interview_id JOIN users u ON u.id=i.user_id ORDER BY x.id DESC")


@app.post("/api/admin/incidents/{iid}/review")
def review(iid: int, body: dict = Body(...), a=Depends(auth.require_admin)):
    db.run("UPDATE incidents SET reviewed_by=?, reviewed_at=?, review_notes=? WHERE id=?", (a["username"], time.time(), body.get("notes", ""), iid))
    db.audit(a["username"], "review_incident", str(iid)); return {"ok": True}


@app.get("/api/admin/settings")
def get_settings(a=Depends(auth.require_admin)):
    smtp = dict(db.get_setting("smtp") or {}); smtp["password_set"] = bool(smtp.pop("password", ""))
    return {"smtp": smtp, "alert_recipients": db.get_setting("alert_recipients") or [],
            "alert_on_moderate": db.get_setting("alert_on_moderate", False), "hotlines": db.get_setting("hotlines", script.DEFAULT_HOTLINES)}


@app.put("/api/admin/settings")
def put_settings(body: dict = Body(...), a=Depends(auth.require_admin)):
    if "smtp" in body:
        old = db.get_setting("smtp") or {}; new = {k: body["smtp"].get(k) for k in ("host", "port", "security", "username", "sender")}
        new["password"] = body["smtp"].get("password") or old.get("password", "")
        db.set_setting("smtp", new)
    if "alert_recipients" in body: db.set_setting("alert_recipients", [x.strip() for x in body["alert_recipients"] if x.strip()])
    if "alert_on_moderate" in body: db.set_setting("alert_on_moderate", bool(body["alert_on_moderate"]))
    if "hotlines" in body: db.set_setting("hotlines", body["hotlines"])
    db.audit(a["username"], "settings", ",".join(body.keys())); return {"ok": True}


@app.post("/api/admin/settings/test_email")
async def test_email(body: dict = Body(...), a=Depends(auth.require_admin)):
    try: await mailer.send_test(body.get("to"))
    except Exception as e: raise HTTPException(400, "发送失败：" + repr(e)[:200])
    return {"ok": True}


@app.get("/api/admin/export")
async def export_zip(ids: str = "all", a=Depends(auth.require_admin)):
    from . import export
    rows = db.q("SELECT id FROM interviews ORDER BY id")
    want = [r["id"] for r in rows] if ids == "all" else [int(x) for x in ids.split(",") if x.strip().isdigit()]
    name = time.strftime("interviews_%Y%m%d_%H%M%S.zip")
    path = await asyncio.to_thread(export.build, [_interview_detail(i) for i in want], name)
    db.audit(a["username"], "export", ids)
    return FileResponse(path, filename=name, media_type="application/zip")


@app.exception_handler(HTTPException)
async def http_err(request, exc): return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
