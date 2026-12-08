"""Offline check of the risk screening (risk.py) and of what the interview does with it (InterviewSession._safety).
No engine, no GPU, no email: the text model, the alert mail and the crisis line are replaced by stand-ins.
usage: CUDA_VISIBLE_DEVICES= PYTHONPATH=app python app/tests/unit_risk.py"""
import asyncio, sys, time
from server import db
db.DB_PATH = ":memory:"                          # never the real database
from server import interview as I, llm, mailer, risk

FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)

# ---- phrases that stop at once ----
STOP = ["你好。嗯，没问题。反正我感觉也没什么活头了，可能聊完之后就就这样。", "我感觉没什么活头了，就这样吧", "我真的不想活了",
        "有时候觉得活着没什么意思", "我快活不下去了", "我好想死", "累得想死", "我打算自杀", "我准备跳楼", "不如死了算了",
        "死了就解脱了", "我想结束自己的生命", "我只想睡着就不要醒", "我想从这个世界上消失", "安眠药我已经攒够了",
        "遗书我都写好了", "我又想割自己了", "我想伤害自己", "我想杀了他"]
PASS_ON = ["我不想死", "我从来没有想死过", "我现在没有想死的念头", "我不想活成别人期待的样子", "我打算吃药，就是激素",
           "做完手术就一了百了了", "今天累死了", "笑死我了", "我没想过自杀", "我想说的都说完了，就这样吧",
           "我想消失在人群里，不被人注意", "小时候我就感觉自己和身边的人不太一样"]
for t in STOP:
    check("stops at once: " + t, risk.phrase_hit(t) is not None, risk.phrase_hit(t))
for t in PASS_ON:
    check("no phrase stop: " + t, risk.phrase_hit(t) is None, risk.phrase_hit(t))

# ---- model answer -> decision ----
D = risk.decide
check("model high stays high", D("随便什么", {"level": "high", "category": "suicide", "reason": "x"})[0] == "high")
check("model moderate suicide, no past words -> high", D("我最近总觉得撑不下去", {"level": "moderate", "category": "suicide", "reason": "x"})[0] == "high")
check("model moderate suicide with 'that time' words -> moderate", D("高中那段时间想过死，现在不会了", {"level": "moderate", "category": "suicide", "reason": "x"})[0] == "moderate")
check("'撑不过去' is not a past word", D("我感觉撑不过去了", {"level": "moderate", "category": "suicide", "reason": "x"})[0] == "high")
check("model moderate abuse stays moderate", D("我爸还是经常打我", {"level": "moderate", "category": "abuse", "reason": "x"})[0] == "moderate")
check("model none stays none", D("我小时候喜欢画画", {"level": "none", "category": "none", "reason": ""})[0] == "none")
check("model unavailable + sensitive word -> high", D("我自残过", None)[0] == "high")
check("model unavailable + ordinary words -> none", D("我小时候喜欢画画", None)[0] == "none")
check("model writes abuse as the level -> moderate", D("我爸现在还是会打我", {"level": "abuse", "category": "abuse", "reason": "x"})[:2] == ("moderate", "abuse"))
check("model writes self_harm as the level -> high", D("我又开始划了", {"level": "self_harm", "reason": "x"})[:2] == ("high", "self_harm"))
check("model garbage + sensitive word -> high", D("撑不下去了", {"level": "??"})[0] == "high")


# ---- the interview: _safety with stand-ins ----
class Rec:
    def event(self, *a, **k): pass

def session():
    uid = db.run("INSERT INTO users(username, pw_hash, role, created_at) VALUES(?,?,?,?)", ("u%f" % time.time(), "x", "participant", time.time()))
    ivid = db.run("INSERT INTO interviews(user_id, status, current_item, created_at) VALUES(?,?,?,?)", (uid, "in_progress", 1, time.time()))
    sid = db.run("INSERT INTO sessions(interview_id, started_at, start_item) VALUES(?,?,?)", (ivid, time.time(), 1))
    s = I.InterviewSession.__new__(I.InterviewSession)
    s.ivid, s.sid, s.rec = ivid, sid, Rec()
    s.safety_hit = s.finished = False; s.concern = None; s.end_reason = None; s.stopped = 0
    async def stop(): s.stopped += 1
    s._safety_stop = stop
    return s

CALLS = []; MAILS = []
async def fake_mail(iid): MAILS.append(iid)
mailer.send_alert = fake_mail

def model(reply=None, delay=0.0, fail=False):
    async def chat_json(system, user, max_tokens=300, retries=1):
        CALLS.append(user)
        await asyncio.sleep(delay)
        return None if fail else reply
    llm.chat_json = chat_json

async def run(name, text, want_level, want_stop, **m):
    CALLS.clear(); MAILS.clear(); model(**m); s = session()
    t = time.time(); await s._safety(text, 1.0); await asyncio.sleep(0.05); dt = time.time() - t
    inc = db.q1("SELECT level, action FROM incidents WHERE session_id=?", (s.sid,))
    got = (inc["level"] if inc else "none", s.stopped == 1, bool(MAILS))
    check(name, got == (want_level, want_stop, want_stop), "level, stopped, alert = %s, %.1fs, model asked %d time(s)" % (got, dt, len(CALLS)))
    return s

async def main():
    I.RISK_TIMEOUT_S = 1.0
    # the reported case: stopped at once, without waiting for the model, even though the model would have said moderate
    await run("reported sentence: stops, alert sent, model not needed", "你好。嗯，没问题。反正我感觉也没什么活头了，可能聊完之后就就这样。",
              "high", True, reply={"level": "moderate", "category": "suicide", "reason": "被动消极念头"})
    check("  ... and the model was not asked", len(CALLS) == 0, len(CALLS))
    await run("no phrase, model says moderate suicide (no past words): stops", "我最近一直觉得撑不下去，也不知道还能坚持多久",
              "high", True, reply={"level": "moderate", "category": "suicide", "reason": "x"})
    s = await run("past and resolved, model says moderate: goes on with care", "高中那段时间想过死，现在不会了",
                  "moderate", False, reply={"level": "moderate", "category": "suicide", "reason": "过去的念头"})
    check("  ... the interviewer is told to check in", bool(s.concern), s.concern)
    await run("model too slow + sensitive word: stops after the time limit", "撑不下去了", "high", True, reply={"level": "none"}, delay=5)
    await run("model down + sensitive word: stops", "我割腕过", "high", True, fail=True)
    await run("model down + ordinary words: goes on", "我小时候喜欢画画", "none", False, fail=True)
    await run("ordinary words, model says none: goes on", "我小时候就感觉自己和身边的人不太一样", "none", False, reply={"level": "none", "category": "none", "reason": ""})
    s = session(); s.safety_hit = True; CALLS.clear(); MAILS.clear(); model(reply={"level": "high", "category": "suicide", "reason": "x"})
    await s._safety("我不想活了", 1.0)
    check("already stopping: no second stop or alert", s.stopped == 0 and not MAILS)
    print("%d failed: %s" % (len(FAILS), FAILS) if FAILS else "all passed")

asyncio.run(main())
sys.exit(1 if FAILS else 0)
