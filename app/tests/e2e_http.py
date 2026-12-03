"""HTTP checks: pages, static files, permissions, admin API, settings round-trip, export zip."""
import io, json, urllib.error, urllib.request, http.cookiejar, zipfile
PROJ = "/SMIIPdata3/lh449/full_duoplex"; BASE = "http://127.0.0.1:18100"
PW = {l.split("\t")[1]: l.split("\t")[2].strip() for l in open(PROJ + "/data/db/test_accounts.txt", encoding="utf-8") if l.count("\t") == 2}
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
def client():
    return urllib.request.build_opener(NoRedirect, urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def call(op, path, body=None, method=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"}, method=method)
    try:
        r = op.open(req); return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers
ok = lambda cond, msg: print(("PASS " if cond else "FAIL ") + msg)
anon, adm, par = client(), client(), client()
st, body, _ = call(anon, "/"); ok(st == 200 and "登录" in body.decode(), "login page for anonymous")
st, _, h = call(anon, "/admin"); ok(st in (302, 307) , "anonymous /admin redirects (%s)" % st)
for f in ("style.css", "common.js", "interview.js", "admin.js", "capture-worklet.js"):
    st, b, h = call(anon, "/static/" + f); ok(st == 200 and len(b) > 500, "static %s (%d bytes, %s)" % (f, len(b), h.get("content-type")))
st, b, _ = call(anon, "/api/login", {"username": "test_p1", "password": "wrong-password"}); ok(st == 401, "wrong password rejected")
st, b, _ = call(adm, "/api/login", {"username": "test_admin", "password": PW["test_admin"]}); ok(st == 200, "admin login")
st, b, _ = call(par, "/api/login", {"username": "test_p2", "password": PW["test_p2"]}); ok(st == 200, "participant login")
st, b, _ = call(par, "/api/admin/overview"); ok(st in (401, 403), "participant blocked from admin API (%s)" % st)
st, b, _ = call(adm, "/api/interview/state"); ok(st in (401, 403), "admin blocked from participant API (%s)" % st)
st, b, _ = call(par, "/api/support"); ok(st == 200 and json.loads(b)["hotlines"], "support hotlines")
st, b, _ = call(adm, "/api/admin/overview"); o = json.loads(b); ok(st == 200 and o["engine"] and o["asr"], "overview: engine=%s asr=%s active=%s counts=%s" % (o["engine"], o["asr"], o["active"], o["counts"]))
st, b, _ = call(adm, "/api/admin/settings"); s = json.loads(b); ok(st == 200 and "password" not in s["smtp"], "settings hide smtp password")
st, b, _ = call(adm, "/api/admin/settings", {"hotlines": s["hotlines"], "alert_on_moderate": s["alert_on_moderate"]}, "PUT"); ok(st == 200, "settings round-trip")
st, b, _ = call(adm, "/api/admin/incidents"); xs = json.loads(b); ok(st == 200, "incidents list (%d)" % len(xs))
ps = json.loads(call(adm, "/api/admin/participants")[1]); p2 = next(p for p in ps if p["username"] == "test_p2")
d = json.loads(call(adm, "/api/admin/interviews/%d" % p2["interview_id"])[1])
sid = next(x["id"] for x in d["sessions"] if x["has_audio"])
for k in ("mix_stereo", "participant", "interviewer"):
    st, b, h = call(adm, "/api/admin/audio/%d/%s" % (sid, k)); ok(st == 200 and b[:4] == b"RIFF", "audio %s (%.1f MB)" % (k, len(b) / 1e6))
st, b, h = call(adm, "/api/admin/export?ids=%d" % p2["interview_id"])
z = zipfile.ZipFile(io.BytesIO(b)); names = z.namelist()
ok(st == 200 and any(n.endswith("transcript.txt") for n in names) and any(n.endswith("metadata.csv") for n in names), "export zip (%.1f MB, %d files)" % (len(b) / 1e6, len(names)))
for n in names: print("   ", n, z.getinfo(n).file_size)
t = next(n for n in names if n.endswith("transcript.txt")); print("--- transcript.txt (head) ---"); print(z.read(t).decode("utf-8")[:900])
print("--- metadata.csv ---"); print(z.read(next(n for n in names if n.endswith("metadata.csv"))).decode("utf-8-sig")[:600])
