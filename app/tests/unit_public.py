"""Offline checks of what the public address (Cloudflare Tunnel, app/ops/cloudflared.yml) may reach: the admin pages and
admin API never answer a request that came through Cloudflare (it carries cf-ray), but do over the SSH tunnel; the login
cookie is Secure over HTTPS and still works over plain http on 127.0.0.1. In-memory database, no engine.
usage: CUDA_VISIBLE_DEVICES= PYTHONPATH=app python app/tests/unit_public.py"""
import sys, time
from server import db
db.DB_PATH = ":memory:"
from fastapi.testclient import TestClient
from server import auth, main

FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)

db.conn()
for name, role in (("p_test", "participant"), ("a_test", "admin")):
    db.run("INSERT INTO users(username, pw_hash, role, created_at) VALUES(?,?,?,?)", (name, auth.hash_password("pw-" + name), role, time.time()))
CF = {"cf-ray": "8f0000000000-HKG", "cf-connecting-ip": "203.0.113.7"}

for base in ("https://testserver", "http://testserver"):
    c = TestClient(main.app, base_url=base, follow_redirects=False)
    r = c.post("/api/login", json={"username": "p_test", "password": "pw-p_test"})
    sc = r.headers.get("set-cookie", "").partition(";")[2]       # the attributes, not the token
    if base.startswith("https"): check("login over HTTPS (the public address): the cookie is Secure", r.status_code == 200 and "secure" in sc.lower(), sc.strip()[:90])
    else: check("login over plain http (SSH tunnel to 127.0.0.1): the cookie is not Secure, so it still works", r.status_code == 200 and "secure" not in sc.lower(), sc.strip()[:90])

c = TestClient(main.app, base_url="https://testserver", follow_redirects=False)
r = c.post("/api/login", json={"username": "a_test", "password": "pw-a_test"}, headers=CF)
check("an admin can sign in on the public address ...", r.status_code == 200, r.status_code)
for path in ("/admin", "/admin/", "/api/admin/overview", "/api/admin/participants", "/api/admin/export"):
    r = c.get(path, headers=CF)
    check("  ... but %s does not answer through Cloudflare" % path, r.status_code == 404, r.status_code)
anon = TestClient(main.app, base_url="https://testserver", follow_redirects=False)
for path, want in (("/", 200), ("/static/interview.js", 200), ("/api/support", 200)):
    r = anon.get(path, headers=CF)
    check("public: %s still answers through Cloudflare" % path, r.status_code == want, r.status_code)
r = c.get("/api/admin/overview")
check("over the SSH tunnel (no cf-ray) the admin API answers", r.status_code == 200, r.status_code)
r = c.get("/admin")
check("  ... and the admin page", r.status_code == 200, r.status_code)
r = c.post("/api/logout", headers=CF)
sc = r.headers.get("set-cookie", "").partition(";")[2]
check("logout over HTTPS clears the Secure cookie", r.status_code == 200 and "secure" in sc.lower() and ("max-age=0" in sc.lower() or "expires=" in sc.lower()), sc.strip()[:90])

print("%d failed: %s" % (len(FAILS), FAILS) if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
