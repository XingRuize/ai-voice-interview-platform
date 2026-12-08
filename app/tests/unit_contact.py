"""Offline checks of the emergency contact (main.py set_contact, the start page, the interview socket): no interview starts
without a valid e-mail address, the name this contact knows the participant by and consent; it is kept per account and
offered again on the start page; only the participant sets it; admins see it on the participant page.
In-memory database, no engine (the interview itself is a stand-in).
usage: CUDA_VISIBLE_DEVICES= PYTHONPATH=app python app/tests/unit_contact.py"""
import json, sys, time
from server import db
db.DB_PATH = ":memory:"
from fastapi.testclient import TestClient
from server import auth, main

FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)

db.conn()
for name, role in (("p1", "participant"), ("p2", "participant"), ("adm", "admin")):
    db.run("INSERT INTO users(username, pw_hash, role, created_at) VALUES(?,?,?,?)", (name, auth.hash_password("pw-" + name), role, time.time()))
def client(name):
    c = TestClient(main.app, base_url="http://testserver", follow_redirects=False)
    assert c.post("/api/login", json={"username": name, "password": "pw-" + name}).status_code == 200
    return c
def ec(name): return db.q1("SELECT ec_email, ec_name, ec_consent_at FROM users WHERE username=?", (name,))

class Started:                                    # stands in for the interview: says it started
    def __init__(self, ws, u): self.ws = ws
    async def run(self): await self.ws.send_text(json.dumps({"t": "started"}))
main.InterviewSession = Started

def first_message(c):
    with c.websocket_connect("/ws/interview", headers={"cookie": "fd_session=" + c.cookies.get("fd_session")}) as ws:
        return ws.receive_json()

p1, p2 = client("p1"), client("p2")
st = p1.get("/api/interview/state").json()
check("no contact yet: the start page gets none", st.get("contact") == {"email": None, "name": None}, st.get("contact"))
m = first_message(p1)
check("no interview without an emergency contact", m == {"t": "end", "reason": "contact"}, m)

BAD = [({"email": "not-an-address", "name": "小林", "consent": True}, "an invalid address"),
       ({"email": "a@b", "name": "小林", "consent": True}, "an address without a domain"),
       ({"email": "a@qq.com", "name": "  ", "consent": True}, "no name"),
       ({"email": "a@qq.com", "name": "林" * 31, "consent": True}, "a name over 30 characters"),
       ({"email": "a@qq.com", "name": "小林", "consent": False}, "consent not ticked"),
       ({"email": "a@qq.com", "name": "小林"}, "consent missing")]
for body, why in BAD:
    r = p1.post("/api/contact", json=body)
    check("refused: " + why, r.status_code == 400 and bool(r.json().get("error")), (r.status_code, r.json().get("error")))
check("nothing saved after refusals", ec("p1") == {"ec_email": None, "ec_name": None, "ec_consent_at": None}, ec("p1"))

t0 = time.time()
r = p1.post("/api/contact", json={"email": " friend@qq.com ", "name": " 小林 ", "consent": True})
e = ec("p1")
check("saved (trimmed), with the time of consent", r.status_code == 200 and e["ec_email"] == "friend@qq.com" and e["ec_name"] == "小林"
      and e["ec_consent_at"] >= t0, e)
check("offered again on the start page", p1.get("/api/interview/state").json()["contact"] == {"email": "friend@qq.com", "name": "小林"})
check("the interview starts with a contact", first_message(p1) == {"t": "started"})
check("kept per account: another participant has none", p2.get("/api/interview/state").json()["contact"]["email"] is None and first_message(p2)["reason"] == "contact")
p1.post("/api/contact", json={"email": "mum@163.com", "name": "宝贝", "consent": True})
check("changed before the next part", ec("p1")["ec_email"] == "mum@163.com" and ec("p1")["ec_name"] == "宝贝", ec("p1"))

adm = client("adm")
check("an admin cannot set a contact", adm.post("/api/contact", json={"email": "x@qq.com", "name": "x", "consent": True}).status_code == 403)
anon = TestClient(main.app, base_url="http://testserver")
check("nor can anyone not signed in", anon.post("/api/contact", json={"email": "x@qq.com", "name": "x", "consent": True}).status_code == 401)
ivid = db.q1("SELECT i.id FROM interviews i JOIN users u ON u.id=i.user_id WHERE u.username=?", ("p1",))["id"]
d = adm.get("/api/admin/interviews/%d" % ivid).json()
check("admins see it on the participant page", d.get("ec_email") == "mum@163.com" and d.get("ec_name") == "宝贝" and d.get("ec_consent_at"), {k: d.get(k) for k in ("ec_email", "ec_name")})
html = p1.get("/interview").text
check("the start page asks for it, with the consent", all(x in html for x in ('id="ecEmail"', 'id="ecName"', 'id="ecConsent"', "研究团队通过邮件通知这位联系人")))

print("\n%d failed: %s" % (len(FAILS), FAILS) if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
