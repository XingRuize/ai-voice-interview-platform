"""Offline check of short answers and repeats: a short 对 / 没问题 makes the engine reply at once, a lone 嗯 does not, nor does
the start of a sentence followed by a pause (我觉得最大的困难是……, which the turn question judges unfinished); a short
word the engine did not hear (said over the end of the interviewer, or turned down by the gate as noise) is passed
on once the transcript shows it is words; noise is not; going on talking cancels the nudge, a knock does not; the next reply
may not repeat stretches of the previous one; a reply that repeats in other words counts as a stall; which reply is a scripted
line is told by its words. Stand-ins for the engine, the recognizer and the gate.
usage: CUDA_VISIBLE_DEVICES= PYTHONPATH=app python app/tests/unit_short.py"""
import asyncio, sys, time
from collections import deque
import numpy as np
from server import db
db.DB_PATH = ":memory:"
from server import interview as I, script

FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)

T0 = time.monotonic()
class Rec:
    def __init__(self): self.ev = []
    def now(self): return time.monotonic() - T0
    def event(self, kind, **k): self.ev.append((kind, k))
class Gate:
    def __init__(self):
        self.speech = self.audible = False; self.stats = {"dropped": 0, "interrupt": 0, "muted_frames": 0}
        self.score = 0.6                  # what Silero gives the sound when scored again (rescore)
    def history(self, frames): return self.score
I.rescore = lambda snap: snap
HOW = {"passed": (True, True, True),      # (Silero speech, audible, the engine hears it): the usual case
       "held": (True, True, False),       # speech over the interviewer, held back (a back-channel, or a word at the line end)
       "tail": (True, True, False),       # the gate opened late: only the end passed, too little for the engine to hear
       "muted": (False, True, False),     # above the level threshold but Silero not sure: turned down
       "quiet": (False, False, False)}
def frame(s, level, how):
    s.gate.speech, s.gate.audible = HOW[how][:2]; s._track_utterance(np.full(1600, level, np.float32))
class Ad:
    def __init__(self): self.cfg = {"extra_body": dict(I.TURN_TAKING)}; self.sent = []; self.log = []
    async def set_instructions(self, text): self.sent.append((text, dict(self.cfg["extra_body"]))); self.log.append("update"); return True, None
    async def send_audio(self, a): self.log.append("audio")

async def passed_on(s):
    """A short answer the engine did not hear is passed on: with the next frame its audio goes to the engine, and only
    after it the turn-taking values that ask for the reply now (the other way round the engine answered what it had)."""
    if s.replay is None or s.nudge is not None: return False
    s.ad.log.clear(); await s._send_replay(); await asyncio.sleep(0.05)
    log = s.ad.log
    return s.nudge is not None and "audio" in log and "update" in log and log.index("update") > max(i for i, x in enumerate(log) if x == "audio")

HEARD = {}
async def fake_transcribe(a): return HEARD.get(round(float(a.max()), 2), "")
I.asr.transcribe = fake_transcribe
STATE = {}                                # the turn question (turnq): None (no answer) unless set
async def fake_state(a, said=""): return STATE.get(round(float(a.max()), 2))
I.turnq.state = fake_state
def probs(**k): p = dict(finished=0.0, unfinished=0.0, backchannel=0.0, wait=0.0); p.update(k); return p

def session():
    s = I.InterviewSession.__new__(I.InterviewSession)
    s.rec, s.gate, s.ad, s.bg = Rec(), Gate(), Ad(), set()
    s.resp, s.order, s.play_cursor = {}, [], 0.0
    s.finished = s.stopping = s.closing = False
    s.recent_audio = deque(maxlen=80); s.u_start = None; s.u_last = 0.0; s.u_frames = 0; s.engine_speech = deque(maxlen=8)
    s.nudge = None; s.replay = None; s.fb_text = "你最早是什么时候开始有这种感觉的？"
    s.resumed, s.resume_item, s.asked, s.answered, s.same_q, s.no_q = False, None, 3, True, 1, 0
    s.points_left, s.recent_i, s.name, s.concern, s.summary, s.repeated = [], [], "", None, "", False
    s.pending_t = {}; s.pending_text = {}; s.expect_scripted = []; s.pbuf = []
    s.dialog, s.asked_end, s.track_lock, s.track_seq = [], 0.0, asyncio.Lock(), 0
    s.hold = s.mid_reply = s.waiting = s.wait_said = False; s.turn_speech = 0.0; s.turn_texts = []; s.ignore_rids = set()
    s.ack_cut = None; s.cut_said = ""; s.p_speech_t = s.last_ai_end = 0.0; s.sil_ref = None; s.sil_step = 0; s.last_line = {}
    s.ans_pause = s.sp_end = s.au_end = 0.0; s.u_last_at = s.u_pause = None; s.u_pending = 0
    return s

async def speak(s, level, seconds, how="passed"):
    """level marks the clip for the fake recognizer; frames of 100 ms, then silence until the short-answer check has run."""
    if HOW[how][2]: s.engine_speech.append([s.rec.now(), None])           # the engine reports speech_started ...
    for _ in range(int(seconds * 10)):
        frame(s, level, how); await asyncio.sleep(0.1)
    if HOW[how][2]: s.engine_speech[-1][1] = s.rec.now() + 0.5            # ... and speech_stopped after its 500 ms of silence
    for _ in range(8):
        frame(s, 0.0, "quiet"); await asyncio.sleep(0.1)
def interviewer_line(s, text, ends_in, scripted=None):
    s.resp["r0"] = {"t0": s.rec.now() - 6, "audio": [], "text": text, "done": True, "scripted": scripted}
    s.order.append("r0"); s.play_cursor = s.rec.now() + ends_in

def last_guidance(s): return s.ad.sent[-1][1]["history"][-1]["text"] if s.ad.sent else ""   # shown last, next to the answer

async def main():
    # 1. a short answer after the interviewer has finished: reply at once, with the note
    s = session(); HEARD[0.3] = "对。"; STATE[0.3] = probs(backchannel=1.0)
    await speak(s, 0.3, 0.5)
    check("对 after a question: engine told to reply now", s.ad.cfg["extra_body"]["turn_fallback_s"] == I.NUDGE_FALLBACK_S, s.ad.cfg["extra_body"])
    check("  ... and nothing is added to the prompt", last_guidance(s) == s._guidance(), last_guidance(s)[:60])
    s._new_response("r1")
    check("  ... the reply starts: back to the normal wait", s.ad.cfg["extra_body"]["turn_fallback_s"] == I.FALLBACK_OFF and s.nudge is None)
    # 2. 没问题 too
    s = session(); HEARD[0.31] = "没问题。"
    await speak(s, 0.31, 0.8)
    check("没问题: engine told to reply now", s.nudge is not None)
    # 2b. the start of a sentence before a pause (我觉得最大的困难是……): the turn model judges it unfinished, no nudge
    for lv, words, p in ((0.45, "我觉得最大的困难是", probs(unfinished=1.0)), (0.46, "这个", probs(unfinished=0.27, wait=0.72))):
        s = session(); HEARD[lv] = words; STATE[lv] = p
        await speak(s, lv, 1.0)
        check("%s…… then a pause: not a short answer, no nudge" % words, s.nudge is None and not s.ad.sent, s.rec.ev)
    s = session(); HEARD[0.47] = "其实挺难受的。"; STATE[0.47] = probs(finished=1.0)
    await speak(s, 0.47, 1.5)
    check("a complete short sentence (其实挺难受的。): nudge", s.nudge is not None)
    s = session(); HEARD[0.48] = "うん。"; STATE[0.48] = probs(backchannel=1.0)
    await speak(s, 0.48, 0.4)
    check("嗯 written by the recognizer as うん: a filler, no nudge", s.nudge is None and not s.ad.sent, s.rec.ev)
    # 3. a lone filler: no nudge
    s = session(); HEARD[0.32] = "嗯。"
    await speak(s, 0.32, 0.4)
    check("lone 嗯: no nudge (may be thinking)", s.nudge is None and not s.ad.sent)
    # 4. a long answer: left to the normal turn-taking
    s = session(); HEARD[0.33] = "对"
    await speak(s, 0.33, 3.0)
    check("long answer: not treated as a short answer", s.nudge is None)
    # 5. goes on talking after a nudge: nudge cancelled at once
    s = session(); HEARD[0.34] = "对，"
    await speak(s, 0.34, 0.5)
    frame(s, 0.5, "passed")
    check("goes on talking: nudge cancelled", s.nudge is None and s.ad.cfg["extra_body"]["turn_fallback_s"] == I.FALLBACK_OFF)
    s = session(); HEARD[0.341] = "对。"
    await speak(s, 0.341, 0.5); frame(s, 0.2, "muted")
    check("a knock (not speech) after a nudge does not cancel it", s.nudge is not None)
    # 6. 对 said over a statement and held back by the gate: passed on after the interviewer finished
    s = session(); HEARD[0.35] = "对。"
    interviewer_line(s, "你小时候就发现自己和男生朋友的兴趣不同。", 1.0)
    await speak(s, 0.35, 0.5, "held")
    for _ in range(40):
        if s.replay is not None or s.nudge is not None: break
        frame(s, 0.0, "quiet"); await asyncio.sleep(0.1)
    check("对 over a statement: passed on to the engine after it finished", await passed_on(s) and s.rec.now() >= s.play_cursor)
    # 7. the same at the end of a question (对 to "...对吗？"): passed on as well
    s = session(); HEARD[0.36] = "对。"
    interviewer_line(s, "那时候你是怎么想的呢？", 1.0)
    await speak(s, 0.36, 0.5, "held")
    await asyncio.sleep(2.5)
    check("对 at the end of a question: passed on to the engine as well", await passed_on(s))
    # 7e. ... and at the end of the opening (a scripted line ending in a request to say when ready)
    s = session(); HEARD[0.361] = "好的。"
    interviewer_line(s, script.INTRO, 1.0, scripted=script.INTRO)
    await speak(s, 0.361, 0.5, "held")
    await asyncio.sleep(2.5)
    check("好的 at the end of the opening: passed on to the engine", await passed_on(s))
    # 7f. 对 after the interviewer finished, turned down by the gate (Silero not sure of so short a word): passed on at once
    s = session(); HEARD[0.37] = "对。"
    interviewer_line(s, "你希望我怎么称呼你呢", -1.2)
    t_said = s.rec.now(); await speak(s, 0.37, 0.4, "muted")
    check("对 turned down as noise: passed on to the engine at once", await passed_on(s) and s.rec.now() - t_said < 1.5,
          "%.1fs" % (s.rec.now() - t_said))
    check("  ... logged as not heard by the engine, with its speech score", ("short_answer", {"text": "对。", "engine_heard": False, "speech": 0.6, "state": None}) in s.rec.ev, s.rec.ev)
    s = session(); HEARD[0.372] = "对。"
    interviewer_line(s, "你希望我怎么称呼你呢", -1.2)
    await speak(s, 0.372, 0.4, "tail")
    check("对 the gate let through too late for the engine to hear: passed on", await passed_on(s), s.rec.ev)
    s = session(); HEARD[0.371] = "好。"; s.gate.score = 0.05
    interviewer_line(s, "你希望我怎么称呼你呢", -1.2)
    await speak(s, 0.371, 0.2, "muted")
    check("a knock the recognizer takes for 好 but Silero scores low: left alone", s.replay is None and s.nudge is None, s.rec.ev)
    # 7g. noise turned down by the gate: the transcript has no words, left alone
    for lvl, heard, what in ((0.38, "", "a knock (nothing in the transcript)"), (0.39, "嗯。", "a lone 嗯")):
        s = session(); HEARD[lvl] = heard
        interviewer_line(s, "你希望我怎么称呼你呢", -1.2)
        await speak(s, lvl, 0.3, "muted")
        check("%s turned down by the gate: left alone" % what, s.replay is None and s.nudge is None and not s.rec.ev, s.rec.ev)
    # 7h. a long sound turned down (rustling): not a short answer, not transcribed
    s = session(); HEARD[0.40] = "对。"
    interviewer_line(s, "你希望我怎么称呼你呢", -1.2)
    await speak(s, 0.40, 3.0, "muted")
    check("a long sound turned down: not checked", s.replay is None and s.nudge is None and not s.rec.ev)
    # 8. banned stretches of the previous reply
    s = session(); prev = "你提到小时候就发现自己和男生朋友的兴趣不同，比如他们喜欢变形金刚、开车，而你更喜欢过家家。"
    s._set_avoid(prev); av = s.ad.cfg["extra_body"]["avoid"]
    check("the next reply may not repeat 8-character stretches of the previous one", 30 <= len(av) <= 60 and all(w in prev and len(w) == 8 for w in av), len(av))
    # 9. repeats in other words
    r69 = "你提到小时候就发现自己和男生朋友的兴趣不同，比如他们喜欢变形金刚、开车，而你更喜欢过家家。这种差异让你开始注意到自己和别人不一样。"
    para = "你说小时候就觉得自己和男生朋友兴趣不一样，他们喜欢变形金刚、开车，你更喜欢过家家，这种差异让你注意到自己和别人不同。"
    check("same reply again: a repeat", I._similar(r69, r69))
    check("the same in other words: a repeat", I._similar(para, r69))
    check("a different follow-up: not a repeat", not I._similar("那后来有没有哪件事，让你开始更认真地想这个问题？", r69))
    s = session(); s.repeated = True; g = s._guidance()
    check("after a repeat: told to move on", "已经聊得足够了" in g, g[:80])
    # 12. which response is a say is told by its words, not by the order responses arrive in
    s = session(); s.expect_scripted = [script.INTRO]
    s.pending_text["f1"] = "你好，我是研究访谈员，可以帮你记录"; s._new_response("f1")
    check("a free reply arriving before the intro is not taken for it", s.resp["f1"]["scripted"] is None and s.expect_scripted == [script.INTRO])
    s.pending_text["s1"] = script.INTRO[:6]; s._new_response("s1")
    check("  ... the intro after it is", s.resp["s1"]["scripted"] == script.INTRO and not s.expect_scripted)
    s.resp["s1"]["text"] = script.INTRO[:20]; s._label_scripted(s.resp["s1"])
    check("  ... and stays so as its words come", s.resp["s1"]["scripted"] == script.INTRO and s.resp["s1"].get("label_final"))
    s = session(); s.expect_scripted = [script.INTRO]
    s._new_response("f2"); s._new_response("s2")
    check("no words yet when the audio starts: the first response is taken for the intro for now", s.resp["f2"]["scripted"] == script.INTRO and s.resp["s2"]["scripted"] is None)
    s.resp["s2"]["text"] = script.INTRO[:8]
    s.resp["f2"]["text"] = "你好，我是研究访谈员"; s._label_scripted(s.resp["f2"])
    check("  ... its words differ: it is a free reply, and the next response is the intro", s.resp["f2"]["scripted"] is None and s.resp["s2"]["scripted"] == script.INTRO and not s.expect_scripted)
    s = session(); s.expect_scripted = [script.RESUME]
    s.pending_text["r1"] = "欢迎回来"; s._new_response("r1"); r1_first = s.resp["r1"]["scripted"]
    s.resp["r1"]["text"] = "欢迎回来，我们继续上次的话题吧"; s._label_scripted(s.resp["r1"])
    check("a free reply that starts like the resume message is told apart once its words differ", r1_first == script.RESUME and s.resp["r1"]["scripted"] is None and s.expect_scripted == [script.RESUME])
    # 7b. 是的 held back while the line was still being written (it ends with a question): judged once the line has ended
    s = session(); HEARD[0.38] = "是的。"
    s.resp["r0"] = {"t0": s.rec.now() - 1, "audio": [], "text": "你提到声音和喉结是让你最在意的地方。", "done": False, "scripted": None}
    s.order.append("r0"); s.play_cursor = s.rec.now() + 1.5
    await speak(s, 0.38, 0.5, "held")
    s.resp["r0"]["text"] += "那在你生活中有没有发生过让你印象特别深刻的事情呢？"; s.resp["r0"]["done"] = True
    await asyncio.sleep(3.5)
    check("held-back 是的 while the line was still being written: passed on once it ended", await passed_on(s))
    # 7c. 对 held back early in a long statement (the line went on for seconds after it): not the answer to it
    s = session(); HEARD[0.39] = "对。"
    s.resp["r0"] = {"t0": s.rec.now() - 1, "audio": [], "text": "你小时候就发现自己和男生朋友的兴趣不同。", "done": True, "scripted": None}
    s.order.append("r0"); s.play_cursor = s.rec.now() + 4.0
    await speak(s, 0.39, 0.5, "held")
    await asyncio.sleep(5.0)
    check("held-back 对 early in a long statement: not passed on", s.replay is None and s.nudge is None)
    # 7d. the same early in a long question: not passed on
    s = session(); HEARD[0.41] = "对。"
    s.resp["r0"] = {"t0": s.rec.now() - 1, "audio": [], "text": "那时候你是怎么想的呢？", "done": True, "scripted": None}
    s.order.append("r0"); s.play_cursor = s.rec.now() + 4.0
    await speak(s, 0.41, 0.5, "held")
    await asyncio.sleep(5.0)
    check("held-back 对 early in a long question: not passed on", s.replay is None and s.nudge is None)
    # 10. the reply before the last one is banned too (no A-B-A), but not the one three back
    s = session(); older = "那在你现在的生活中，关于性别，你最在意的是哪一方面呢？比如身体特征、声音、外貌。"
    s._set_avoid(older); s._set_avoid(prev); av = s.ad.cfg["extra_body"]["avoid"]
    check("stretches of the last two replies are banned", len(av) <= I.AVOID_MAX and all(w in prev or w in older for w in av)
          and all(any(w in older[i:i + 9] for w in av) for i in range(len(older) - 8)), len(av))
    s._set_avoid("好的，谢谢你愿意分享。那我们接下来聊聊家里人知道这件事以后的反应吧。")
    check("  ... but not the reply three back", not any(w in older for w in s.ad.cfg["extra_body"]["avoid"]))
    # 11. a short answer, but the participant is already talking again when it has been transcribed: no nudge
    s = session(); HEARD[0.37] = "对。"; s.u_start = s.rec.now()
    s.engine_speech.append([s.rec.now() - 1.0, None])
    await s._short_answer("对。", [np.full(1600, 0.37, np.float32)], s.rec.now() - 0.7, s.rec.now() - 0.5)
    check("short answer, but already talking again: normal turn-taking", s.nudge is None and not s.ad.sent)
    print("%d failed: %s" % (len(FAILS), FAILS) if FAILS else "all passed")

asyncio.run(main())
sys.exit(1 if FAILS else 0)
