"""Offline check of the risk alert e-mails (mailer.py): the research team gets every alert, the emergency contact of the
participant only high-risk ones of that participant and a short mail without study topic, risk type or interview content;
the 【测试】 tag for test accounts, none for the automated tests, the retries of each mail on its own, garbage after QUIT,
the resend at start-up. No mail leaves the machine: the SMTP connection is a stand-in.
usage: PYTHONPATH=app python app/tests/unit_mailer.py"""
import asyncio, sys, time
from server import db
db.DB_PATH = ":memory:"                          # never the real database
from server import mailer

FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)

SENT, FAIL_NEXT, FAIL_TO, QUIT_GARBAGE = [], [0], {}, [False]
class FakeSMTP:
    def __init__(self, host, port, context=None, timeout=None): self.host, self.port = host, port
    def starttls(self, context=None): pass
    def login(self, user, pw): self.user = user
    def send_message(self, msg):
        if FAIL_NEXT[0] > 0:
            FAIL_NEXT[0] -= 1; raise OSError("connection refused (stand-in)")
        if FAIL_TO.get(msg["To"], 0) > 0:
            FAIL_TO[msg["To"]] -= 1; raise OSError("mailbox unavailable (stand-in)")
        SENT.append(msg)
    def quit(self):
        if QUIT_GARBAGE[0]: raise mailer.smtplib.SMTPResponseException(-1, bytes(3))   # smtp.qq.com after a send
    def close(self): pass
mailer.smtplib.SMTP_SSL = mailer.smtplib.SMTP = FakeSMTP
mailer.RETRY_S = (0.02, 0.02, 0.02, 0.02)
SMTP = {"host": "smtp.qq.com", "port": 465, "security": "ssl", "username": "alert@test", "password": "x", "sender": "alert@test"}
db.set_setting("smtp", SMTP); db.set_setting("alert_recipients", ["a@test", "b@test"])
TEAM = "a@test, b@test"

def incident(kind=None, level="high", age=0.0, emailed=0, code="P001", ec=None, ec_name=None):
    uid = db.run("INSERT INTO users(username, pw_hash, role, code, test_kind, ec_email, ec_name, ec_consent_at, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                 ("u%f" % time.time(), "x", "participant", code, kind, ec, ec_name, time.time() if ec else None, time.time()))
    ivid = db.run("INSERT INTO interviews(user_id, created_at) VALUES(?,?)", (uid, time.time()))
    return db.run("INSERT INTO incidents(interview_id, created_at, level, category, reason, trigger_text, action, emailed) VALUES(?,?,?,?,?,?,?,?)",
                  (ivid, time.time() - age, level, "suicide", "reason", "我不想活了 SECRET-TEXT", "interview_stopped", emailed))

def row(i): return db.q1("SELECT emailed, email_error FROM incidents WHERE id=?", (i,))
def crow(i): return db.q1("SELECT contact_to, contact_name, contact_emailed, contact_email_error FROM incidents WHERE id=?", (i,))
def to(addr): return [m for m in SENT if m["To"] == addr]


async def main():
    # a participant without a contact: one mail to every team recipient, no interview content
    SENT.clear(); i = incident(code="P007"); await mailer.alert(i)
    m = SENT[0] if SENT else None
    check("team: alerted", len(SENT) == 1 and row(i)["emailed"] == 1, row(i))
    check("team: to every recipient, from the sender", m and m["To"] == TEAM and "alert@test" in m["From"], m and (m["To"], m["From"]))
    check("team: subject without a test tag", m and m["Subject"].startswith("【访谈安全提醒】") and "P007" in m["Subject"], m and m["Subject"])
    body = m.get_content() if m else ""
    check("team: no interview content in the mail", "SECRET-TEXT" not in body and "我不想活了" not in body and "P007" in body)
    check("team: says the participant has no emergency contact", "紧急联系人：参与者没有填写" in body)

    # with an emergency contact: the team and the contact, each its own mail
    SENT.clear(); i = incident(code="P008", ec="friend@qq.com", ec_name="小林"); await mailer.alert(i)
    t, c = to(TEAM), to("friend@qq.com")
    check("contact: one mail to the team, one to the contact alone", len(SENT) == 2 and len(t) == 1 and len(c) == 1, [x["To"] for x in SENT])
    check("contact: recorded on the incident", crow(i) == {"contact_to": "friend@qq.com", "contact_name": "小林", "contact_emailed": 1, "contact_email_error": None}, crow(i))
    cs, cb = (c[0]["Subject"], c[0].get_content()) if c else ("", "")
    check("contact: the subject names the participant as the contact knows them", cs == "【紧急联系人提醒】请尽快联系小林", cs)
    check("contact: asks them to get in touch soon, with 110/120 and the hotlines", "请您尽快联系小林" in cb and "110" in cb and "12356" in cb, cb[:60])
    leak = [w for w in ("性别", "认同", "跨性别", "自杀", "风险", "P008", "SECRET-TEXT", "不想活", "研究") if w in cs + cb]
    check("contact: no study topic, risk type, participant code or interview content", not leak, leak)
    check("contact: the team mail says the contact was told", t and "紧急联系人也会收到" in t[0].get_content())

    # moderate (需关注), alerts for it switched on: the team only
    db.set_setting("alert_on_moderate", True)
    SENT.clear(); i = incident(level="moderate", ec="friend@qq.com", ec_name="小林"); await mailer.alert(i)
    check("moderate: the team only, never the contact", [x["To"] for x in SENT] == [TEAM] and crow(i)["contact_to"] is None, [x["To"] for x in SENT])
    db.set_setting("alert_on_moderate", False)

    # a person testing: both tagged, the contact told nothing has happened
    SENT.clear(); i = incident("manual", code="T101", ec="friend@qq.com", ec_name="小林"); await mailer.alert(i)
    t, c = to(TEAM), to("friend@qq.com")
    check("test account: team mail with 【测试】 in front", t and t[0]["Subject"].startswith("【测试】【访谈安全提醒】") and t[0].get_content().startswith("这是测试账号的事件"))
    check("test account: the contact mail is tagged and says nothing happened", c and c[0]["Subject"].startswith("【测试】【紧急联系人提醒】")
          and c[0].get_content().startswith("【测试】这是一封测试邮件"), c and c[0]["Subject"])

    # the automated tests: nobody, contact or not
    SENT.clear(); i = incident("auto", ec="friend@qq.com", ec_name="小林"); await mailer.alert(i)
    check("automated test account: no mail to anyone", not SENT and row(i) == {"emailed": 0, "email_error": None} and crow(i)["contact_to"] is None, row(i))

    # the mail server down twice: sent on the third try
    SENT.clear(); FAIL_NEXT[0] = 2; i = incident(); await mailer.alert(i)
    check("server down twice: sent on the third try", len(SENT) == 1 and row(i) == {"emailed": 1, "email_error": None}, row(i))

    # the server takes the mail, then answers QUIT with garbage (smtp.qq.com): sent once, not again
    SENT.clear(); QUIT_GARBAGE[0] = True; i = incident(ec="friend@qq.com", ec_name="小林"); await mailer.alert(i); QUIT_GARBAGE[0] = False
    check("garbage after QUIT (smtp.qq.com): counted as sent, each mail sent once", len(SENT) == 2 and row(i)["emailed"] == 1 and crow(i)["contact_emailed"] == 1, (len(SENT), row(i)))

    # the contact mailbox refuses twice: that mail tried again on its own, the team mail not repeated
    SENT.clear(); FAIL_TO["flaky@qq.com"] = 2; i = incident(ec="flaky@qq.com", ec_name="小林"); await mailer.alert(i)
    check("contact refused twice: retried on its own, the team mail sent once", len(to(TEAM)) == 1 and len(to("flaky@qq.com")) == 1
          and crow(i)["contact_emailed"] == 1, [x["To"] for x in SENT])

    # down for good: five tries, the last error kept
    SENT.clear(); FAIL_NEXT[0] = 99; i = incident(); await mailer.alert(i); FAIL_NEXT[0] = 0
    check("server down for good: five tries, the error kept", not SENT and row(i)["emailed"] == 0 and (row(i)["email_error"] or "").startswith("第 5 次"), row(i))

    # no mail server set: recorded
    db.set_setting("smtp", {}); i = incident(); await mailer.alert(i); db.set_setting("smtp", SMTP)
    check("no mail server set: recorded on the incident", "未配置" in (row(i)["email_error"] or ""), row(i))

    # the alert task is held until it is done
    FAIL_NEXT[0] = 1; t = mailer.alert(incident())
    held = t in mailer._tasks; await t
    check("a running alert is held, and let go when done", held and t not in mailer._tasks)

    # at start-up: what had not gone out, less than a day old, not the automated tests
    db.run("UPDATE incidents SET emailed=1, contact_emailed=1")
    FAIL_TO["first@qq.com"] = 99; s = incident(ec="first@qq.com", ec_name="小林"); await mailer.alert(s); FAIL_TO.clear()
    db.run("UPDATE users SET ec_email=? WHERE ec_email=?", ("second@qq.com", "first@qq.com"))      # changed after the incident
    a, b, c = incident(), incident("auto"), incident(age=2 * 86400)
    d, e, f = incident(level="moderate"), incident(emailed=1), incident("manual")
    g = incident(emailed=1, ec="later@qq.com", ec_name="小林")
    SENT.clear(); ids = mailer.resend_pending(); await asyncio.gather(*list(mailer._tasks))
    check("start-up: unsent mails of the last day are sent", ids == [s, a, f, g] and row(a)["emailed"] == 1 and row(f)["emailed"] == 1, ids)
    check("start-up: a contact mail goes where it was meant to go at the incident", len(to("first@qq.com")) == 1 and not to("second@qq.com")
          and crow(s)["contact_emailed"] == 1, [x["To"] for x in SENT])
    check("start-up: only what is missing (no second team mail for a sent one)", len(to(TEAM)) == 2 and len(to("later@qq.com")) == 1, [x["To"] for x in SENT])
    check("start-up: not the automated tests, old ones, sent ones, or 需关注 by default", row(b)["emailed"] == 0 and row(c)["emailed"] == 0 and row(d)["emailed"] == 0)
    db.set_setting("alert_on_moderate", True); ids = mailer.resend_pending(); await asyncio.gather(*list(mailer._tasks))
    check("start-up: 需关注 too when that is switched on", ids == [d] and row(d)["emailed"] == 1, ids)

asyncio.run(main())
print("\n%d failed: %s" % (len(FAILS), FAILS) if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
