"""Offline check of the follow-up limit: how many follow-ups one outline item may get before the guidance says move on,
the stronger guidance when the interviewer ignores that, guidance logging, the context the voice model is shown (past
interviewer turns as what they asked, the guidance last), and tracking a reply as soon as it is generated.
Replays the reported case (part 3, follow-up after follow-up) through the real tracking code, with stand-ins for the
engine and the text model. No engine, no GPU. usage: CUDA_VISIBLE_DEVICES= PYTHONPATH=app python app/tests/unit_followup.py"""
import asyncio, sys, time
from server import db
db.DB_PATH = ":memory:"                          # never the real database
from server import interview as I, llm, script

FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)

class Rec:
    def __init__(self): self.ev = []
    def event(self, kind, **k): self.ev.append((kind, k))

class Ad:
    def __init__(self): self.sent = []; self.cfg = {"extra_body": {}}
    async def set_instructions(self, text): self.sent.append((text, dict(self.cfg["extra_body"]))); return True, None

def session():
    uid = db.run("INSERT INTO users(username, pw_hash, role, created_at) VALUES(?,?,?,?)", ("u%f" % time.time(), "x", "participant", time.time()))
    ivid = db.run("INSERT INTO interviews(user_id, status, current_item, created_at) VALUES(?,?,?,?)", (uid, "in_progress", 2, time.time()))
    s = I.InterviewSession.__new__(I.InterviewSession)
    s.ivid, s.sid, s.rec, s.ad = ivid, 1, Rec(), Ad()
    s.resumed, s.resume_item, s.asked, s.answered = False, None, 2, True
    s.points_left, s.no_q, s.same_q, s.p_chars, s.p_last_end = [], 0, 1, 0, 0.0
    s.recent_i, s.name, s.concern, s.summary, s.finished, s.stopping = [], "乐阳", None, "", False, False
    s.dialog, s.asked_end, s.repeated, s.track_lock, s.track_seq = [], 0.0, False, asyncio.Lock(), 0
    async def send(obj): pass
    s._send = send
    return s

def tracker(item):
    async def chat_json(system, user, max_tokens=300, retries=1): return {"item": item, "closing": False}
    llm.chat_json = chat_json

def guidance_of(s): return s.ad.sent[-1][1]["history"][-1]["text"]      # the guidance is the last thing the model is shown

# the interviewer replies of the reported session, part 3
REPLIES = ["好的，乐阳。那接下来想请你讲讲自己性心理变化的过程，可以吗？",
           "你小时候就感觉和别的男孩不太一样，对吗？能再具体说说那种不一样的感觉是什么样的吗？",
           "你提到小时候就喜欢粉色，和别人不一样，那种异的感觉是让你觉得不舒服，还是只是单纯觉得不一样？",
           "你当时没觉得不舒服，但就是觉得奇怪，好像自己和别人不一样，对吗？后来有没有哪一刻让你开始更认真地去想这个问题？",
           "你后来大一些就开始主动去了解这方面的事了，对吗？那是在什么时候，是什么样的契机让你开始去了解的呢？",
           "你长大后开始想弄明白自己和别人不一样的原因，于是自己上网查资料，对吗？那在了解的过程中，有没有哪个信息或故事特别触动你？"]

async def reply(s, text, item, said=30):
    s.p_chars = said; s.recent_i = s.recent_i[-2:] + [text]; tracker(item)
    await s._track({"t0": 0.0, "end": 1.0}, text)

async def main():
    check("limit is 2 follow-ups", I.MAX_FOLLOWUPS == 2, I.MAX_FOLLOWUPS)
    s = session()
    await reply(s, REPLIES[0], 3)                       # part 3 asked
    g = guidance_of(s)
    check("part 3 asked: follow-up on a NEW sub-point, 2 left", s.asked == 3 and "换到其中一个还没谈到的要点" in g and "最多还能追问2次" in g, g[:90])
    await reply(s, REPLIES[1], 3)                       # follow-up 1
    g = guidance_of(s)
    check("after follow-up 1: 1 left", "最多还能追问1次" in g and "第4项" in g, s.same_q)
    await reply(s, REPLIES[2], 3)                       # follow-up 2
    g = guidance_of(s)
    check("after follow-up 2: told to move on to part 4", "已经聊得足够了，不要再追问" in g and "第4项【最在意的方面】" in g and "【必须】" not in g, g[:120])
    await reply(s, REPLIES[3], 3)                       # interviewer ignored it
    g = guidance_of(s)
    check("asked part 3 again anyway: must ask part 4 now", "【必须】" in g and "绝对不要再问任何和第3项有关的问题" in g and "第4项" in g, g[:120])
    await reply(s, REPLIES[4], 3)
    check("still part 3: the strong guidance stays", "【必须】" in guidance_of(s))
    await reply(s, "好的，谢谢你。那关于性别，你现在最在意的是哪个方面呢？", 4)
    g = guidance_of(s)
    check("moves to part 4: counting starts again", s.asked == 4 and s.same_q == 1 and "第4项" in g and "【必须】" not in g and "已经聊得足够了" not in g, g[:100])
    ev = [k for k, _ in s.rec.ev if k == "guidance"]
    check("every guidance change is in the session log", len(ev) >= 4, len(ev))

    # normal item (no sub-points): answered -> move on; at most 2 follow-ups as well
    s = session(); s.asked = 5; s.same_q = 1
    await reply(s, "你经历过哪些让你印象深刻的事情吗？", 5)
    check("part 5, follow-up 1: still may move on once answered", "如果对方已经回答了" in guidance_of(s), s.same_q)
    await reply(s, "那件事发生后你是怎么处理的？", 5)
    check("part 5, follow-up 2: told to move on to part 6", "已经聊得足够了" in guidance_of(s) and "第6项" in guidance_of(s), s.same_q)

    # a lone filler (嗯: no content characters) does not use up a follow-up; a short 对 is an answer and does
    s = session(); s.asked = 5; s.same_q = 1
    await reply(s, "不着急，你慢慢说。", 5, said=0)
    check("a re-ask after a lone 嗯 does not count", s.same_q == 1, s.same_q)
    s = session(); s.asked = 5; s.same_q = 1
    await reply(s, "好的。那后来呢？", 5, said=1)
    check("a reply to a short 对 counts as a follow-up", s.same_q == 2, s.same_q)

    # the context the voice model is shown: the reported replies restated the answer and asked 对吗 before (or instead of)
    # the next question; the model is shown only what each turn asked, and a turn that only asked for a confirmation is
    # left out together with the 对 that answered it
    check("question kept, restatement before it dropped", I.asked_part(REPLIES[3]) == "后来有没有哪一刻让你开始更认真地去想这个问题？", I.asked_part(REPLIES[3]))
    check("confirm-only turn: nothing asked", I.asked_part("你初中开始主动去了解了，是吗？") is None)
    check("a turn that asks nothing stays", I.asked_part("不着急，你慢慢说。") == "不着急，你慢慢说。")
    check("a request without a question mark stays", I.asked_part("好的。那接下来请你讲讲自己的经历，可以按自己的节奏说说。").startswith("好的"))
    s = session()
    for t, role, text in [(1, "assistant", REPLIES[0]), (2, "user", "小时候就不喜欢男孩子的玩具。"),
                          (3, "assistant", "你小时候就觉得和别人不一样，是吗？"), (4, "user", "嗯，对的。"),
                          (5, "assistant", REPLIES[4]), (6, "user", "嗯，对。高中的时候，我开始上网查资料。")]:
        s._add_turn(role, text, t)
    s._add_turn("user", "（迟到的转写）", 1.5)                         # transcripts can finish late: kept in time order
    ctx = s._context("【访谈指引】GUIDE")
    texts = [m["text"] for m in ctx]
    check("guidance is last, next to the answer", ctx[-1] == {"role": "user", "text": "【访谈指引】GUIDE"})
    check("no restatement or 对吗 is shown", not any("对吗" in t or "是吗" in t for t in texts), texts)
    check("the confirm turn and its 对 are left out", "嗯，对的。" not in "".join(texts), texts)
    check("an answer to a confirm turn with content is kept", any("高中的时候" in t for t in texts), texts)
    check("turns alternate", all(a["role"] != b["role"] for a, b in zip(ctx[:-2], ctx[1:-1])), [m["role"] for m in ctx])
    check("out-of-order transcript in time order", texts[1].startswith("（迟到的转写）"), texts[:2])
    s = session()
    for k in range(12): s._add_turn("assistant", "问题%d？" % k, 2 * k); s._add_turn("user", "回答%d。" % k, 2 * k + 1)
    ctx = s._context("G")
    check("at most HIST_EXCHANGES past answers", sum(1 for m in ctx[:-1] if m["role"] == "user") == I.HIST_EXCHANGES, len(ctx))

    # the closing item (additions and feedback in one question) is the last one: one closing question, then the goodbye
    N = script.N_ITEMS
    check("outline: one closing item, last", N == 13 and "补充" in script.ITEM[N]["intent"] and "反馈" in script.ITEM[N]["intent"], script.ITEM[N])
    g = script.guidance(N - 1)
    check("the item before it leads into the closing question", script.ITEM[N]["topic"] in g, g[-120:])
    g = script.guidance(N)
    check("after the closing question: goodbye, no further question", "不要再提任何问题" in g and "道别" in g, g[:60])

    # the reply that asks the closing item is tracked as soon as it is generated: the guidance for the answer (thank, say
    # goodbye, ask nothing) is in place while it still plays, not 5 s after it ends
    s = session(); s.asked = N - 1; s.same_q = 1
    r = {"t0": 0.0, "end": 30.0, "text": "今天你聊到了很多。最后还有什么想补充的，或者对这次访谈有什么反馈吗？"}
    tracker(N); s.p_chars = 10
    await s._track_reply(r)
    g = guidance_of(s)
    check("closing item known before the reply has played", s.asked == N and "不要再提任何问题" in g, (s.asked, g[:40]))
    check("the answer to it must come after it", s.asked_end == 30.0 and not s.answered)
    tracker(None)                                                    # cut off before the question: nothing asked was heard
    r["cut_at"] = 5.0
    await s._retrack(r, "今天你聊到了很多。")
    check("cut before the question: back to the item before, counted as a reply that asked nothing", s.asked == N - 1 and s.same_q == 1 and s.no_q == 1, (s.asked, s.same_q, s.no_q))

    # a reply cut off before it had been generated in full (no done yet): what was heard is shown to the model and tracked
    # (session 88: it was left out of both and logged with no item)
    s = session(); s.asked = 11; s.same_q = 1; s._add_turn("user", "现在在做激素治疗，大概一年了。", 1.0)
    r = {"t0": 2.0, "end": 9.0, "cut_at": 3.5, "scripted": None, "text": "那在找工作或面试的时候，你有没有遇到过身份证上的性别和外表不一致的情况？"}
    tracker(12); s.p_chars = 10
    await s._heard_part("rid1", r, "那在找工作或面试的时候，你有没有遇到过身份证")
    ctx = s._context("G")
    check("cut before done: the heard part is shown", any(m["role"] == "assistant" and m["text"].startswith("那在找工作") for m in ctx), ctx)
    check("cut before done: tracked from what was heard", s.asked == 12 and r.get("item") == 12 and r.get("tracked"), (s.asked, r.get("item")))
    check("cut before done: the answer must come after the cut", s.asked_end == 3.5 and not s.answered, (s.asked_end, s.answered))
    s = session(); s.asked = 11; s.same_q = 1
    r = {"t0": 2.0, "end": 9.0, "scripted": None, "text": "那在找工作或面试的时候，你有没有遇到过身份证上的性别和外表不一致的情况？"}
    s._add_turn("assistant", r["text"], 2.0, "rid2"); r["tracked"] = True
    tracker(12); s.p_chars = 10
    await s._track_reply(r)
    r["cut_at"] = 2.3; tracker(None)
    await s._heard_part("rid2", r, "那在")
    check("cut after done: the turn is replaced by what was heard", [m["text"] for m in s.dialog if m["role"] == "assistant"] == ["那在"], s.dialog)
    check("cut after done: tracked again from what was heard", s.asked == 11, s.asked)

    # the voice stopped before the end of its text (engine talker): the question at its end was never heard
    check("spoke less: a closing turn heard without its question", I.spoke_less("今天你谈到了性别认同、就医和生活中的困扰。最后还有没有想补充的，或者对这次访谈有什么反馈？", "今天你谈到了性别认同、就医和生活中的困扰。"))
    check("spoke less: transcript differences are not a stop", not I.spoke_less("那平时出门，你一般会用男厕还是女厕？住宿舍的话，是住男生宿舍还是女生宿舍？", "那平时出门你一般会用男厕还是女厕，住宿舍的话是住男生宿舍还是女生宿舍？"))
    s = session(); s.asked = N - 1; s.same_q = 1
    r = {"t0": 0.0, "end": 12.4, "scripted": None, "text": "今天你谈到了性别认同、就医和生活中的困扰。最后还有没有想补充的，或者对这次访谈有什么反馈？"}
    s._add_turn("assistant", r["text"], 0.0, "rid3"); r["tracked"] = True
    tracker(N); s.p_chars = 10
    await s._track_reply(r)
    tracker(None)
    await s._heard_part("rid3", r, "今天你谈到了性别认同、就医和生活中的困扰。")
    check("spoke less: the closing item does not count as asked, the next reply asks it", s.asked == N - 1 and script.ITEM[N]["topic"] in guidance_of(s), (s.asked, guidance_of(s)[-80:]))

    # playback: the jitter buffer starts PLAYOUT_DELAY_S ahead when the queue has run dry, else plays right after the queue
    s = session(); s.rec.now = lambda: 10.0
    s.play_cursor = 9.0
    check("new reply: starts PLAYOUT_DELAY_S ahead", abs(s._play_start() - (10.0 + I.PLAYOUT_DELAY_S)) < 1e-9, s._play_start())
    s.play_cursor = 10.2
    check("audio still queued: right after it, no gap", s._play_start() == 10.2)
    print("%d failed: %s" % (len(FAILS), FAILS) if FAILS else "all passed")

asyncio.run(main())
sys.exit(1 if FAILS else 0)
