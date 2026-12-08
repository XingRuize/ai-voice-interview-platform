"""Offline checks of the floor and silence handling: where an interrupted reply falls silent (and the recording of it),
requests for time, the turn question the app asks (the same as the engine plugin), the turn-taking values sent to the
engine, 嗯，你说 after a brief interruption, the floor held after it, the silence clock (check-ins, the continuer and the
reply after it, the 60 s pause), and the pause that ends a long or halting answer (a reply talked over at its start is not a
turn). Stand-ins for the engine, the recognizer and the clock.
usage: CUDA_VISIBLE_DEVICES= PYTHONPATH=app python app/tests/unit_floor.py"""
import asyncio, re, shutil, sys, tempfile, time, types
from collections import deque
import numpy as np
from server import db
db.DB_PATH = ":memory:"
from server import interview as I, lines, recorder, script, turnq
from server.config import PROJ, SR_OUT

FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)

def speechlike(sec, seed=0):
    """Noise with syllable-like loudness changes that never come near silence (no pause between words in it)."""
    rng = np.random.default_rng(seed); n = int(sec * SR_OUT); t = np.arange(n) / SR_OUT
    return np.clip(rng.standard_normal(n) * 0.25 * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t) ** 2), -1, 1).astype(np.float32)

def gap(x, a, b): y = x.copy(); y[int(a * SR_OUT):int(b * SR_OUT)] = 0.0; return y

# ---------- 1. where an interrupted reply falls silent ----------
x = gap(speechlike(2.0), 1.25, 1.31); e = recorder.fade_end(x, SR_OUT, SR_OUT)
check("a pause between words 0.25 s after the interruption: falls silent in it", 1.25 * SR_OUT <= e <= 1.31 * SR_OUT, e / SR_OUT)
e = recorder.fade_end(speechlike(2.0), SR_OUT, SR_OUT)
check("no pause in reach: at the quietest moment 0.1-0.4 s after it", 1.1 * SR_OUT <= e <= 1.4 * SR_OUT, e / SR_OUT)
x = gap(gap(speechlike(2.0), 1.03, 1.08), 1.30, 1.36); e = recorder.fade_end(x, SR_OUT, SR_OUT)
check("a pause within the first 0.1 s is too soon: the next one", 1.30 * SR_OUT <= e <= 1.36 * SR_OUT, e / SR_OUT)
x = speechlike(1.05); e = recorder.fade_end(x, SR_OUT, SR_OUT)
check("the reply ends within 0.1 s anyway: it plays out", e == len(x), e)

tmp = tempfile.mkdtemp(dir=str(PROJ / "tmp"))
try:
    rec = recorder.Recorder(tmp); x = gap(speechlike(2.0), 1.25, 1.31); rec.interviewer(x, 0.0)
    end = rec.fade_cut(1.0); rec.fi.flush()
    y = np.fromfile(rec.fi.name, "<i2").astype(np.float32) / 32768
    check("recording: cut where the browser falls silent", 1.25 <= end <= 1.31 and len(y) == int(round(end * SR_OUT)), (end, len(y)))
    r0 = int((end - recorder.FADE_S) * SR_OUT)
    check("  ... unchanged before the fade", np.abs(y[SR_OUT:r0] - x[SR_OUT:r0]).max() < 1e-3)
    check("  ... faded out over the last 0.2 s", np.abs(y[r0:]).mean() < 0.6 * np.abs(x[r0:int(end * SR_OUT)]).mean() + 1e-6 and np.abs(y[-24:]).max() < 0.05)
    check("  ... nothing after the end of what was written: unchanged", rec.fade_cut(5.0) == 5.0 and rec.i_samples == len(y))
    rec.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------- 2. requests for time ----------
for t, want in (("让我想想。", True), ("嗯……让我想一想", True), ("等一下", True), ("我想一想吧", True), ("这个问题我得想一想", True),
                ("稍等哈", True), ("我想想办法", False), ("等下我再说", False), ("我小时候想过很多", False), ("对", False), ("", False)):
    check("request for time? %s -> %s" % (t or "(nothing)", want), I.wait_request(t) == want)

# ---------- 3. the turn question is the one the engine plugin asks ----------
src = open(str(PROJ / "third_party/sophon-realtime/flash/plugin/sophon_realtime/duplex.py"), encoding="utf-8").read()
check("turn question: same wording and options as the plugin", turnq.Q in src and all(o in src for o in turnq.OPTS) and all(p in src for p in turnq.TPL))
ns = {}; exec("import hashlib, random\n" + re.search(r"def perm_of\(.*?\n(?=\n)", src, re.S).group(0), ns)
check("  ... and the same option order", ns["perm_of"]("turn", turnq.OPTS) == turnq.perm_of("turn", turnq.OPTS))

# ---------- 4. line clips ----------
check("every fixed line has a kind", set(t for v in I.LINE_TEXTS.values() for t in v) == set(script.ALL_LINES))
check("a take counts if the recognizer heard the line (fillers aside)", lines.heard_right("恩你说", "嗯，你说。") and lines.heard_right("好不着急你慢慢想", script.WAIT_LINE))
check("  ... not if it heard something else", not lines.heard_right("你说完了吗", "嗯，你说。") and not lines.heard_right("", "嗯，你说。"))
check("pausing for silence shows the participant the saved-progress page", I.CLIENT_REASON["silence_pause"] == "exit")

# ---------- 5. turn-taking values for the engine ----------
q = "你最早是什么时候开始有这种感觉的？"; st = "谢谢你愿意分享这些。"
def tv(**k):
    o = dict(nudge=None, mid_reply=False, fb_text=q, turn_speech=0.0, hold=False, ans_pause=0.0); o.update(k)
    ns = types.SimpleNamespace(**o); ns._release_wait = lambda: I.InterviewSession._release_wait(ns)
    return I.InterviewSession._turn_values(ns)
check("after a question: no reply on its own while the participant seems unfinished", tv() == (I.FALLBACK_OFF, 1.0, 1.5), tv())
check("after a statement, a brief 对: goes on after 2 s", tv(fb_text=st, turn_speech=0.6)[0] == I.FALLBACK_STATEMENT)
check("after a statement, a longer answer: no reply on its own either", tv(fb_text=st, turn_speech=2.0)[0] == I.FALLBACK_OFF)
check("short answer: reply now", tv(nudge=1.0)[0] == I.NUDGE_FALLBACK_S)
check("continuer said: reply at 20 s of silence", tv(mid_reply=True)[0] == I.MID_ANSWER_REPLY_S)
check("floor handed back: every reply held until they speak", tv(hold=True)[1:] == (I.HOLD_S, 0.0))
check("an answer under way: the pause before a reply is counted here (the engine counts again after a cut reply)",
      tv(turn_speech=2.0)[1:] == (1.0, 0.0), tv(turn_speech=2.0))
check("a long answer: a longer pause ends it (15 s: 2 s, 60 s: 2.5 s)", tv(turn_speech=15.0)[1] == 2.0 and tv(turn_speech=60.0)[1] == 2.5,
      (tv(turn_speech=15.0), tv(turn_speech=60.0)))
check("went on after a 3 s pause: a pause ends the answer after 3.75 s", tv(turn_speech=4.0, ans_pause=3.0)[1] == 3.75, tv(turn_speech=4.0, ans_pause=3.0))
check("  ... never more than 6 s", tv(turn_speech=4.0, ans_pause=8.0)[1] == I.RELEASE_MAX_S)

# ---------- stand-ins ----------
T0 = time.monotonic()
class Rec:
    def __init__(self): self.ev = []; self.t = None
    def now(self): return (time.monotonic() - T0) if self.t is None else self.t[0]
    def event(self, kind, **k): self.ev.append((kind, k))
    def interviewer(self, pcm, t): pass
    def fade_cut(self, t): return t + 0.25
class Gate:
    speech = audible = False
    def history(self, n): return None
class Ad:
    def __init__(self): self.cfg = {"extra_body": dict(I.TURN_TAKING)}; self.sent = []; self.said_texts = []
    async def set_instructions(self, text): self.sent.append(dict(self.cfg["extra_body"])); return True, None
    async def said(self, text): self.said_texts.append(text); return True
HEARD = {}; STATE = {}
async def fake_transcribe(a): return HEARD.get(round(float(a.max()), 2), "")
async def fake_state(a, said=""): return STATE.get(round(float(a.max()), 2))
I.asr.transcribe = fake_transcribe; I.turnq.state = fake_state

def session():
    s = I.InterviewSession.__new__(I.InterviewSession)
    s.rec, s.gate, s.ad, s.bg = Rec(), Gate(), Ad(), set()
    s.resp, s.order, s.play_cursor = {}, [], 0.0
    s.finished = s.stopping = s.closing = s.end_sent = False
    s.recent_audio = deque(maxlen=80); s.u_start = None; s.u_last = 0.0; s.u_frames = 0; s.engine_speech = deque(maxlen=8)
    s.nudge = None; s.replay = None; s.fb_text = q
    s.resumed, s.resume_item, s.asked, s.answered, s.same_q, s.no_q = False, None, 3, True, 1, 0
    s.points_left, s.recent_i, s.name, s.concern, s.summary, s.repeated = [], [], "", None, "", False
    s.pending_t = {}; s.pending_text = {}; s.expect_scripted = []; s.pbuf = []
    s.dialog, s.asked_end, s.track_lock, s.track_seq = [], 0.0, asyncio.Lock(), 0
    s.hold = s.mid_reply = s.waiting = s.wait_said = False; s.turn_speech = 0.0; s.turn_texts = []; s.ignore_rids = set()
    s.ack_cut = None; s.cut_said = ""; s.p_speech_t = s.last_ai_end = 0.0; s.sil_ref = None; s.sil_step = 0; s.last_line = {}
    s.ans_pause = s.sp_end = s.au_end = 0.0; s.u_last_at = s.u_pause = None; s.u_pending = 0
    s.said = []
    async def play_line(kind): s.said.append(kind); return None
    s._play_line = play_line
    return s

async def utterance(s, level, text, start, end, state=None, heard_by_engine=True):
    HEARD[level] = text; STATE[level] = state
    if heard_by_engine: s.engine_speech.append([start, end + 0.5])
    await s._utterance_end([np.full(1600, level, np.float32)], start, end, None)

def probs(**k): p = dict(finished=0.0, unfinished=0.0, backchannel=0.0, wait=0.0); p.update(k); return p

async def floor_checks():
    # 6. a brief interruption that stops again
    s = session(); now = s.rec.now(); s.ack_cut = now - 0.9
    await utterance(s, 0.51, "其实我觉得", now - 1.6, now - 0.3, probs(unfinished=0.8, finished=0.1))
    check("brief interruption, not finished: 嗯，你说", s.said == ["ack"], s.said)
    check("  ... and the engine holds any reply until they speak", s.hold and s.ad.cfg["extra_body"]["min_release_s"] == I.HOLD_S)
    s.play_cursor = 0.0; s.gate.speech = s.gate.audible = True; s._track_utterance(np.zeros(1600, np.float32))
    check("  ... they speak again: normal turn-taking", not s.hold and s.ad.cfg["extra_body"]["min_release_s"] == 1.0)
    s = session(); s.hold = True
    check("a reply the engine released just before the hold: not played", s._new_response("x") is None and "x" in s.ignore_rids)
    for p, what in ((probs(finished=0.9), "a complete question (能再说一遍吗)"), (probs(backchannel=0.7, unfinished=0.3), "a back-channel"), (None, "no answer from the engine")):
        s = session(); now = s.rec.now(); s.ack_cut = now - 0.9
        await utterance(s, 0.52, "能再说一遍吗", now - 1.6, now - 0.3, p)
        check("brief interruption, %s: no 嗯，你说" % what, s.said == [] and not s.hold, s.said)
    s = session(); now = s.rec.now(); s.ack_cut = now - 3.0
    await utterance(s, 0.53, "其实我觉得那个时候", now - 3.6, now - 0.3, probs(unfinished=0.9))
    check("an interruption that went on for seconds: no 嗯，你说", s.said == [])
    s = session(); now = s.rec.now(); s.ack_cut = now - 0.9; s.resp["r"] = {"t0": now - 0.1}
    await utterance(s, 0.54, "其实我觉得", now - 1.6, now - 0.3, probs(unfinished=0.9))
    check("the engine replied meanwhile: no 嗯，你说", s.said == [])
    # 7. requests for time
    s = session(); now = s.rec.now()
    await utterance(s, 0.55, "让我想想。", now - 1.0, now - 0.3)
    check("让我想想: 好，不着急，你慢慢想, and no 10 s check-in", s.said == ["wait"] and s.waiting and s.hold, s.said)
    check("  ... not counted as an answer", s.turn_texts == [])
    s.hold = False
    await utterance(s, 0.56, "等一下。", now - 0.5, now - 0.2)
    check("  ... asked again on the same question: said only once", s.said == ["wait"] and s.waiting)
    await utterance(s, 0.57, "我觉得应该是初中的时候吧", now - 0.2, now)
    check("  ... then an answer: it counts, and the check-in is back", s.turn_texts == ["我觉得应该是初中的时候吧"] and not s.waiting)
    s = session(); now = s.rec.now(); s.play_cursor = now + 2.0
    await utterance(s, 0.58, "让我想想", now - 1.0, now - 0.3)
    check("让我想想 said over the interviewer: no line over it, but no 10 s check-in", s.said == [] and s.waiting)
    s = session(); now = s.rec.now()
    await utterance(s, 0.59, "我小时候", now - 1.0, now - 0.3, heard_by_engine=False)
    check("words the engine never heard (held back by the gate) are not an answer under way", s.turn_texts == [])

async def ladder(setup=None, hook=None, until=120):
    """Run the silence clock on a fake clock from the end of an interviewer reply (t = 0); returns [(t, line)]."""
    s = session(); clock = [100.0]; s.rec.t = clock; s.last_ai_end = 100.0
    out = []; real_sleep = asyncio.sleep
    async def play_line(kind):
        out.append((round(clock[0] - 100), kind, s.ad.cfg["extra_body"]["turn_fallback_s"])); return None
    async def pause(): out.append((round(clock[0] - 100), "pause", None)); return True
    s._play_line, s._pause_for_silence = play_line, pause
    if setup: setup(s)
    async def fake_sleep(d):
        clock[0] += d
        if hook: hook(s, clock[0] - 100)
        if clock[0] - 100 > until: s.finished = True
        await real_sleep(0)
    asyncio.sleep = fake_sleep
    try: await s._silence_loop()
    finally: asyncio.sleep = real_sleep
    return [(t, k) for t, k, _ in out], out, s

async def silence_checks():
    got, _, _ = await ladder()
    check("no answer: check-ins at 10, 30 and 50 s, paused at 60 s", got == [(10, "silence10"), (30, "silence30"), (50, "silence50"), (60, "pause")], got)
    def mid(s): s.turn_texts = ["我第一次意识到是在初中"]
    def reply(s, t):
        if 20.4 <= t < 20.6:          # the engine replies at 20 s of silence and the reply plays for 4.5 s
            s.turn_texts = []; s.mid_reply = False; s.play_cursor = 125.0; s.last_ai_end = 125.0
    got, raw, s = await ladder(mid, reply)
    check("stopped in the middle of an answer: a continuer at 10 s", got[:1] == [(10, "continue")], got)
    check("  ... the engine is told to reply at 20 s of silence", raw[0][2] == I.MID_ANSWER_REPLY_S, raw[0])
    check("  ... after that reply, the clock starts again", got[1:3] == [(35, "silence10"), (55, "silence30")], got)
    got, _, _ = await ladder(lambda s: setattr(s, "waiting", True))
    check("asked for time: no 10 s check-in, the rest as usual", got == [(30, "silence30"), (50, "silence50"), (60, "pause")], got)
    def speaks(s, t):
        if 24.9 <= t < 25.1: s.p_speech_t = 125.0
    got, _, _ = await ladder(None, speaks)
    check("any speech restarts the clock (the check-ins do not)", got[:3] == [(10, "silence10"), (35, "silence10"), (55, "silence30")], got)
    def writing(s, t): s.u_pending = 1 if 9.0 <= t < 11.0 else 0
    got, _, _ = await ladder(None, writing)
    check("  ... not while an utterance that has ended is being transcribed", got[:1] == [(11, "silence10")], got)
    got, _, _ = await ladder(lambda s: setattr(s, "last_ai_end", 0.0), until=80)
    check("nothing before the opening has played", got == [], got)
    got, _, _ = await ladder(lambda s: setattr(s, "expect_scripted", ["x"]), until=80)
    check("nothing while a scripted line is on its way", got == [], got)
    for spoke, want in ((False, True), (True, False)):        # the pause itself
        s = session(); clock = [100.0]; s.rec.t = clock; fin = []
        async def play_pause(kind, clock=clock): return {"end": clock[0] + 5.0}
        async def finish(reason, client_reason=None, s=s, fin=fin): fin.append((reason, client_reason)); s.finished = True
        s._play_line, s._finish = play_pause, finish
        real_sleep = asyncio.sleep
        async def fake_sleep(d, s=s, clock=clock, spoke=spoke):
            clock[0] += d
            if spoke and clock[0] > 102: s.p_speech_t = clock[0]
            await real_sleep(0)
        asyncio.sleep = fake_sleep
        try: r = await s._pause_for_silence()
        finally: asyncio.sleep = real_sleep
        if want: check("60 s: the pause line plays out, then paused like leaving", r and fin == [("silence_pause", "exit")], fin)
        else: check("  ... not if they speak up while it is said", not r and fin == [], fin)

async def clock_checks():
    """Where the silence clock starts after a reply: at its end as soon as its audio is queued (also while nothing is
    queued for a moment), and where it fell silent if it was cut off."""
    s = session(); clock = [100.0]; s.rec.t = clock; s.p_speech_t = 100.0; s.last_ai_end = 90.0
    class WS:
        async def send_bytes(self, b): pass
    async def nothing(*a, **k): pass
    s.ws, s.epoch, s._send, s.pending_text, s.end_reason = WS(), 0, nothing, {}, None
    s.ad.q = asyncio.Queue()
    s.ad.q.put_nowait({"t": "audio", "rid": "r1", "pcm": np.zeros(SR_OUT * 20, np.float32), "sr": SR_OUT})
    s.ad.q.put_nowait({"t": "error", "message": "connection closed"})
    await s._engine_loop(); end = s.resp["r1"]["end"]
    check("a reply queued for 20 s: the clock starts at its end, not after it has played", abs(s.last_ai_end - end) < 1e-6 and end > 120, (s.last_ai_end, end))
    clock[0] = 105.0; cut, fell = s._cut_playback()
    check("  ... cut off at 105 s: the clock starts where it fell silent", s.last_ai_end == fell == 105.25, (s.last_ai_end, fell))
    def late_chunks(s):                  # the reply of the live run: 14 s of audio, nothing queued for a moment at its end
        s.p_speech_t = 82.0; s.last_ai_end = 114.0
    def gap(s, t):
        s.play_cursor = 100.0 + min(t, 13.9)
    got, _, _ = await ladder(late_chunks, gap, until=30)
    check("nothing queued for a moment as a reply ends: no check-in then (the clock counts from the end of the reply)",
          got == [(24, "silence10")], got)

async def line_checks():
    """Which fixed lines end the turn of the participant: the request for time and the check-ins answer what was said before
    them (the engine is told, their words before the line become a turn of their own, then the line); 嗯，你说 and 嗯，你接着说
    are said inside their turn (the engine goes on listening to the same turn, the model is not shown them)."""
    real_get = lines.get; lines.get = lambda text: np.zeros(SR_OUT // 2, np.float32)
    class WS:
        async def send_bytes(self, b): pass
    async def nothing(*a, **k): pass
    try:
        for kind, own in (("wait", True), ("silence10", True), ("silence30", True), ("ack", False), ("continue", False)):
            s = session(); del s._play_line
            s.ws, s.epoch, s.p_unchecked, s.segs = WS(), 0, 0, []
            s._play_start = lambda s=s: s.rec.now() + 0.3
            s._send = s._after_reply = s._push_guidance = nothing
            async def turn(a, t0, s=s): s.segs.append(len(a)); s.p_unchecked -= 1
            s._participant_turn = turn
            s.pbuf, s.pbuf_t0 = [np.full(16000, 0.6, np.float32)], s.rec.now() - 1.0
            r = await s._play_line(kind); await asyncio.sleep(0.01)
            text = r["text"]; shown = [m["text"] for m in s.dialog if m["role"] == "assistant"]
            if own:
                check("%s (%s) answers what was said before it: engine told, their words a turn of their own, then the line"
                      % (kind, text), s.ad.said_texts == [text] and s.segs == [16000] and not s.pbuf and shown == [text],
                      (s.ad.said_texts, s.segs, shown))
            else:
                check("%s (%s) inside their turn: engine not told, their speech goes on, not shown to the model" % (kind, text),
                      s.ad.said_texts == [] and s.segs == [] and len(s.pbuf) == 1 and shown == [], (s.ad.said_texts, s.segs, shown))
    finally:
        lines.get = real_get

def frames(s, t0, sec, speech, audible, level=0.0):
    """sec of 100 ms frames from t0 (recording time)."""
    s.gate.speech, s.gate.audible = speech, audible
    for i in range(int(round(sec * 10))):
        s.rec.t = [t0 + 0.1 * (i + 1)]; s._track_utterance(np.full(1600, level, np.float32), t0 + 0.1 * i)
def talk(s, t0, sec, level=0.0): frames(s, t0, sec, True, True, level)       # speech
def soft(s, t0, sec, level=0.0): frames(s, t0, sec, False, True, level)           # audible, not speech to the detector (soft 嗯, noise)
def quiet(s, t0, sec): frames(s, t0, sec, False, False)

async def patience_checks():
    eb = lambda s: s.ad.cfg["extra_body"]
    s = session(); talk(s, 100.0, 2.0)
    check("2 s into an answer: the engine waits min_release_s whatever it counted itself", (eb(s)["min_release_s"], eb(s)["min_release_after_s"]) == (1.0, 0.0), eb(s))
    quiet(s, 102.0, 3.0); talk(s, 105.0, 1.0)
    check("went on after a 3 s pause: a pause ends the answer only after 3.75 s", abs(s.ans_pause - 3.0) < 1e-6 and eb(s)["min_release_s"] == 3.75, (s.ans_pause, eb(s)))
    s = session(); talk(s, 100.0, 2.0); quiet(s, 102.0, 1.6); soft(s, 103.6, 0.2); talk(s, 103.8, 1.0)
    check("a word is audible before the detector calls it speech: the pause runs to where it began", abs(s.ans_pause - 1.6) < 1e-6, s.ans_pause)
    s = session(); talk(s, 100.0, 2.0); quiet(s, 102.0, 5.0)
    s.resp["l1"] = {"t0": 104.0, "end": 105.5, "line": "continue", "text": "嗯，你接着说。"}; s.order.append("l1")
    talk(s, 107.0, 1.0)
    check("went on after a check-in: not a pause of their own", s.ans_pause == 0.0 and eb(s)["min_release_s"] == 1.0, s.ans_pause)
    s = session(); talk(s, 100.0, 2.0); quiet(s, 102.0, 5.0)
    s.resp["r1"] = {"t0": 103.0, "end": 106.0, "text": "你提到小时候的那种感觉，能再多说一点吗？"}; s.order.append("r1")
    talk(s, 107.0, 1.0)
    check("answers a reply heard in full: not a pause of their own", s.ans_pause == 0.0, s.ans_pause)
    s = session(); talk(s, 100.0, 2.0); quiet(s, 102.0, 3.0)
    s.resp["r1"] = {"t0": 103.0, "end": 104.2, "text": "好的。"}; s.order.append("r1")
    talk(s, 105.0, 1.0)
    check("answers a short reply played out: not a pause of their own", s.ans_pause == 0.0, s.ans_pause)
    s = session(); s.resp["r0"] = {"t0": 95.0, "end": 101.2, "text": "你最早是什么时候开始有这种感觉的？"}; s.order.append("r0")
    talk(s, 100.0, 0.8); quiet(s, 100.8, 6.0); talk(s, 106.8, 1.0)
    check("first word just before the reply ends on the server timeline, 6 s, then on: that pause counts", abs(s.ans_pause - 6.0) < 0.01, s.ans_pause)
    HEARD[0.53] = "嗯"; HEARD[0.54] = ""
    s = session(); talk(s, 100.0, 2.0); quiet(s, 102.0, 1.0); soft(s, 103.0, 0.3, 0.53); quiet(s, 103.3, 2.5); await asyncio.sleep(0.05)
    talk(s, 105.8, 1.0)
    check("a soft 嗯 (written down, missed by the speech detector), 2.5 s, then on: that pause counts", abs(s.ans_pause - 2.5) < 0.01, s.ans_pause)
    s = session(); talk(s, 100.0, 2.0); quiet(s, 102.0, 1.0); soft(s, 103.0, 0.3, 0.54); quiet(s, 103.3, 2.5); await asyncio.sleep(0.05)
    talk(s, 105.8, 1.0)
    check("a noise (nothing written down), then speech: where the pause began is not known, not counted", s.ans_pause == 0.0, s.ans_pause)
    s = session(); talk(s, 100.0, 2.0); quiet(s, 102.0, 8.0); soft(s, 110.0, 0.6, 0.53); quiet(s, 110.6, 0.5); await asyncio.sleep(0.05)
    check("a soft 嗯 the speech detector missed restarts the silence clock (no continuer 2 s later)", abs(s.p_speech_t - 110.6) < 0.01, s.p_speech_t)
    s = session(); talk(s, 100.0, 2.0); quiet(s, 102.0, 8.0); soft(s, 110.0, 0.6, 0.54); quiet(s, 110.6, 0.5); await asyncio.sleep(0.05)
    check("  ... a noise does not", abs(s.p_speech_t - 102.0) < 0.01, s.p_speech_t)
    s = session(); talk(s, 100.0, 8.0); quiet(s, 108.0, 0.6)                 # a reply talked over at its start
    older = "那我们先从你最早的感受聊起好吗？"; cut_text = "你刚才提到小时候的那种感觉，能再多说一点吗？"
    s._set_avoid(older)
    r = s._new_response("r1"); r["text"] = cut_text; s._set_avoid(cut_text); s.fb_text = cut_text
    s._add_turn("assistant", cut_text, r["t0"], "r1")
    check("a reply starts: the answer is over for now", s.turn_speech == 0.0)
    s.play_cursor = r["end"] = r["t0"] + 3.0; talk(s, r["t0"] + 0.4, 0.5)    # over the reply: not counted
    r["cut_at"] = r["end"] = s.play_cursor = r["t0"] + 0.8
    s._went_on_over("r1", r); talk(s, r["t0"] + 0.9, 1.0)
    check("  ... talked over within its first 2 s: not a turn, the answer goes on (speech counted on)",
          abs(s.turn_speech - 9.0) < 0.01 and r.get("went_on"), s.turn_speech)
    check("  ... the pause before it was theirs", abs(s.ans_pause - (r["t0"] + 0.4 - 108.0)) < 0.01, s.ans_pause)
    check("  ... the model is not shown it", not any(m.get("rid") == "r1" for m in s.dialog), s.dialog)
    check("  ... its words are free again (the reply before it is still banned)",
          not any(w in cut_text for w in eb(s)["avoid"]) and any(w in older for w in eb(s)["avoid"]), eb(s)["avoid"][:3])
    check("  ... what the interviewer said last is the reply before it again", s.fb_text == q, s.fb_text)
    await s._heard_part("r1", r, "你刚才提到")
    check("  ... and its heard part is neither shown nor counted for the outline", not s.dialog and not r.get("tracked"), s.dialog)

async def main():
    await floor_checks(); await silence_checks(); await clock_checks(); await line_checks(); await patience_checks()
    print("%d failed: %s" % (len(FAILS), FAILS) if FAILS else "all passed")

asyncio.run(main())
sys.exit(1 if FAILS else 0)
