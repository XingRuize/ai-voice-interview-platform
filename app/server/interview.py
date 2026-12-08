"""One live interview session: browser to this server to Sophon (/v1/realtime).

Browser protocol (websocket /ws/interview):
  browser to server: text   = {"t":"mic","v":2} first: from then on each frame starts with its capture time
                     binary = 8-byte LE float64 capture time of the end of the frame (s, page clock), then int16 LE mono
                              16 kHz microphone audio (frames of about 100 ms, continuous, silence included). Without the
                              mic message (pages loaded before 2026-12-08) only the int16 audio (Recorder.participant).
                     text   = {"t":"end"} participant leaves (progress is saved)
  server to browser: binary = 4-byte LE uint32 output epoch + int16 LE mono 24 kHz interviewer speech
                     text   = {"t":"ready","item":k,"total":N,"resumed":bool}     N = script.N_ITEMS (13)
                              {"t":"flush","e":epoch}            stop playback, fading out to a pause between words (barge-in / safety stop)
                              {"t":"progress","item":k,"total":N}
                              {"t":"speaking","on":bool}
                              {"t":"end","reason":"completed"|"safety"|"exit"|"error"}
                              {"t":"busy"}  the interview slot is taken: wait in line (waitlist.py, /ws/queue)
                              {"t":"duplicate"}  this participant already has an interview running
"""
import asyncio, json, logging, math, random, re, struct, sys, time
from collections import deque
import numpy as np
from fastapi import WebSocket
from . import db, lines, llm, mailer, risk, script, turnq, waitlist
from .asr import asr, resample, trim_silence
from .bargein import BargeInGate, P_SHORT, rescore
from .config import PROJ, REC_DIR, SOPHON_WS, SOPHON_BRIDGE, SOPHON_VOICE, SR_IN, SR_OUT, PLAYOUT_DELAY_S
from .recorder import Recorder
from .waitlist import ACTIVE     # user_id -> InterviewSession

sys.path.insert(0, str(PROJ / "third_party" / "sophon-realtime" / "live"))
from sophon_live.adapters import VllmOmniAdapter  # noqa: E402

log = logging.getLogger("interview")
TEXT_SEM = asyncio.Semaphore(2)         # text-model calls share the voice engine: keep them few
RISK_TIMEOUT_S = 12                     # risk check: without a model answer by then, the fail-safe rules decide
# After >=1.5 s of speech the engine replies only after a >=1.0 s pause, once its turn model judges the participant finished.
# While it judges them not finished it does not reply on its own (FALLBACK_OFF): someone thinking in the middle of an answer is
# not cut off. The app handles long silences instead (_silence_loop): at 10 s a continuer (嗯，你接着说), after which the engine
# replies at MID_ANSWER_REPLY_S of silence (they may have finished). One exception: after a statement, a brief sound (under
# BRIEF_SPEECH_S of speech, e.g. 对的) means go on, after FALLBACK_STATEMENT. Kept up to date by _sync_turn.
FALLBACK_STATEMENT, FALLBACK_OFF, BRIEF_SPEECH_S, MID_ANSWER_REPLY_S = 2.0, 3600.0, 1.5, 20.0
HOLD_S = 3600.0         # floor handed back (嗯，你说 / 你慢慢想): the engine holds any reply to what was said until the participant speaks
ACK_WITHIN_S = 1.3      # an interruption whose speech ends within about 1 s of the cut (plus the 0.3 s the gate keeps a sound open
                        # after it) may get 嗯，你说, if the participant had not finished
SILENCE_STEPS = (10, 30, 50, 60)   # seconds of participant silence: check-ins, then the interview pauses (_silence_loop)
TURN_KEYS = ("turn_fallback_s", "min_release_s", "min_release_after_s")
WAIT_WORDS = ("慢慢", "接着说", "继续说", "不着急", "说一声")      # invitations to go on count as questions
def _question(text, anywhere=False):
    """The interviewer asked something (a question mark near the end, or anywhere)."""
    t = (text or "").strip().rstrip("。.！!…~ ")
    q = t if anywhere else t[-12:]
    return "？" in q or "?" in q or t.endswith(("吗", "呢"))


def _asks(text):
    """Asked something or invited the participant to go on (sets how long to wait in silence; not for goodbyes: 慢慢来 is
    common in a goodbye)."""
    return _question(text) or any(k in (text or "") for k in WAIT_WORDS)


WAIT_RE = re.compile("(让我|我再|我先|容我)?(想想|想一想|想一下|思考一下)|等一下|等下|等等|稍等")


def wait_request(text):
    """The participant asks for time (让我想想 / 等一下 / 我想一想吧) at the end of what they said; not 我想想办法 or 等下我再说."""
    t = "".join(ch for ch in (text or "") if ch.isalnum() and ch not in FILLERS)
    m = list(WAIT_RE.finditer(t))
    return bool(m) and len(t) - m[-1].end() <= 1


def _norm(t):
    return "".join((t or "").split())


def _similar(a, b, thr=0.5):
    """Two replies say much the same (overlap of character pairs), e.g. the interviewer repeating itself in other words."""
    a = "".join(ch for ch in (a or "") if ch.isalnum()); b = "".join(ch for ch in (b or "") if ch.isalnum())
    pa = {a[i:i + 2] for i in range(len(a) - 1)}; pb = {b[i:i + 2] for i in range(len(b) - 1)}
    return bool(pa and pb) and len(pa & pb) / len(pa | pb) >= thr


def spoke_less(generated, heard):
    """The voice stopped well before the end of the text it was given: the engine talker sometimes ends a long reply early
    (on replies of about 90 characters, after 12-16 s), so a question at its end is never heard (tmp/sim/say_trunc_probe.py)."""
    g = sum(1 for ch in generated or "" if ch.isalnum()); h = sum(1 for ch in heard or "" if ch.isalnum())
    return g >= 15 and 0 < h < 0.8 * g                    # nothing at all: the recognizer failed, not the voice


def asked_part(text):
    """What an interviewer turn asked, for the context the voice model is shown: its question sentences from the first real
    one on (an acknowledgement or restatement before it, and questions that only ask to confirm a restatement, left out).
    A turn that asks nothing stays as it is (a goodbye, an invitation to go on); None if it only asked for a confirmation."""
    sents = [s.strip() for s in SENT_RE.findall(text or "") if s.strip()]
    keep = []
    for s in sents:
        q = s.endswith(("？", "?"))
        if q and CONFIRM_RE.search(s): continue
        if keep or q: keep.append(s)
    if keep: return "".join(keep)
    return None if any(CONFIRM_RE.search(s) for s in sents) else (text or "").strip()


TURN_TAKING = {"min_release_s": 1.0, "min_release_after_s": 1.5, "turn_fallback_s": FALLBACK_OFF}
# The pause that ends an answer grows as the answer goes on (_release_wait): the turn model of the engine judges every complete
# sentence finished, so in a long story it replied at the pauses between sentences (a 3-minute answer was cut into 14 times),
# and after a hesitation as soon as the next sentence ended.
REPLY_HEARD_S = 2.0                     # a reply talked over within its first 2 s was not a turn: the participant went on
RELEASE_LONG = (5.0, 0.1, 2.5)          # past 5 s of speech in one answer, 0.1 s more per second of speech, up to 2.5 s ...
PAUSE_MARGIN_S = 0.8                    # ... and at least the longest pause in it they went on after, plus this
RELEASE_MAX_S = 6.0
TALK_IN_PAUSE_S = 0.6                   # interviewer audio in a pause shorter than this does not end it: the browser hears and
                                        # captures a few tenths of a second off the server timeline (a first word said just as a
                                        # reply ends falls before its end here)
FAREWELL_RE = re.compile("再见|保重|祝你|拜拜")      # an explicit goodbye
CONFIRM_RE = re.compile("(对吗|是吗|对吧|是这样吗|是这样吧|对不对|没错吧|是不是这样)[？?]")   # asks to confirm a restatement
SENT_RE = re.compile("[^。！？!?]*[。！？!?]?")
HIST_EXCHANGES = 8                      # past exchanges the voice model is shown (as many as the engine itself used to keep)
UNDERRUN_S = 0.03                       # less than this queued: playback restarts PLAYOUT_DELAY_S ahead (browser and timeline here)
SHORT_END_S = 0.45                      # a short utterance has ended after this much non-speech ...
SHORT_MAX_S = 2.5                       # ... utterances up to this long are transcribed at once: the engine takes a lone 对 / 没问题
NUDGE_FALLBACK_S = 0.2                  # for a back-channel and waits out its fallback; with content, it is told to reply after this
AVOID_LEN = 8                           # the next reply may not repeat any stretch this long (characters) of the previous two
AVOID_MAX = 100                         # at most this many banned stretches per reply (engine limit 100, vLLM 128)
HELD_END_S = 2.0                        # a short answer said over the interviewer is passed on only if said this close to the line end
SCRIPT_MATCH_CHARS = 12                 # a response whose first this many characters are a pending say's is that say
MAX_FOLLOWUPS = 2                       # follow-up questions on one outline item before the interviewer must move on
FILLERS = set("嗯啊哦呃额唔噢哎诶欸呀哈")      # not counted as content when deciding whether the participant really answered
def _word(ch):
    """A character of a word: Chinese, or a Latin letter or digit, and not a filler sound. The recognizer sometimes writes a
    filler sound in another script (嗯 as うん): that is not a word either."""
    return ch not in FILLERS and ("一" <= ch <= "鿿" or "㐀" <= ch <= "䶿" or (ch.isascii() and ch.isalnum()))
REPLY_MAX_TOKENS = 320                  # the engine caps each spoken reply at 120 tokens unless told otherwise (cut replies mid-sentence)
CLIENT_REASON = {"completed": "completed", "safety_stop": "safety", "participant_exit": "exit", "silence_pause": "exit"}
LINE_TEXTS = {"ack": script.ACK_LINES, "continue": script.CONTINUE_LINES, "wait": (script.WAIT_LINE,), "pause": (script.PAUSE_LINE,),
              **{"silence%d" % k: (v,) for k, v in script.SILENCE_LINES.items()}}
BACKCHANNEL_LINES = ("ack", "continue")   # said inside the turn of the participant (the rest are turns of their own: _play_line)


def get_or_create_interview(user_id):
    iv = db.q1("SELECT * FROM interviews WHERE user_id=?", (user_id,))
    if not iv:
        db.run("INSERT INTO interviews(user_id, created_at) VALUES(?,?)", (user_id, time.time()))
        iv = db.q1("SELECT * FROM interviews WHERE user_id=?", (user_id,))
    return iv


class InterviewSession:
    def __init__(self, ws: WebSocket, user: dict):
        self.ws, self.user = ws, user
        self.iv = get_or_create_interview(user["id"])
        self.ivid = self.iv["id"]
        self.summary, self.name = self.iv["summary"] or "", self.iv["preferred_name"] or ""
        self.item_notes = script.parse_notes(self.summary)      # outline item -> short note
        self.resumed = self.iv["status"] == "in_progress" and self.iv["current_item"] > 1
        self.resume_item = min(self.iv["current_item"], script.N_ITEMS) if self.resumed else None   # rows saved when the outline had 14 items
        self.asked = (self.resume_item - 1) if self.resumed else 1   # last item the interviewer asked
        self.answered = False                   # participant spoke since `asked` was asked
        self.points_left = list(script.ITEM[3]["points"]) if self.asked < 3 else []
        self.concern = None
        self.epoch = 0; self.play_cursor = 0.0
        self.resp = {}; self.order = []         # rid: {"t0", "audio": [f32], "text", "done", "scripted"}
        self.expect_scripted = []               # texts of pending say() calls, matched to the next new responses
        self.ignore_rids = set()
        self.pbuf = []; self.pbuf_t0 = 0.0      # participant audio since the interviewer last started talking
        self.mic_clock = False                  # the browser sends capture times with its frames (Recorder.participant)
        self.stopping = False; self.finished = False; self.end_reason = None
        self.turns_since_notes = 0
        self.bg = set()
        self.safety_hit = False
        self.closed_evt = asyncio.Event()       # set once the browser has been told how the session ended
        self.guard_task = None                  # closes the session if the crisis message never plays
        self.no_q = 0; self.same_q = 0          # replies without a question in a row; replies on the current item
        self.pending_text = {}                  # response id -> text streamed before its first audio
        self.pending_t = {}                     # response id -> time its first text arrived (reply on its way, no audio yet)
        self.gate = BargeInGate()               # brief sounds never cut the interviewer off; real interruptions stop playback at once
        self.recent_i = []                      # the last few interviewer replies (repetition check)
        self.dialog = []                        # the conversation as transcribed: {"role": "user"|"assistant", "text", "t", "rid"}
        self.track_lock = asyncio.Lock(); self.track_seq = 0   # replies are matched to outline items one at a time, in order
        self.asked_end = 0.0                    # when the reply that asked item `asked` ends (an answer comes after it)
        self.repeated = False                   # the last reply said much the same as the one before
        self.u_start = None; self.u_last = 0.0; self.u_frames = 0   # current utterance (short-answer check)
        self.engine_speech = deque(maxlen=8)    # [start, stop or None]: when the engine itself (its VAD) heard the participant
        self.recent_audio = deque(maxlen=80)    # the last ~8 s of microphone frames
        self.nudge = None; self.replay = None; self.fb_text = ""
        self.p_chars = 0                        # content characters the participant said since the interviewer last replied
        self.p_last_end = 0.0                   # recording time the last transcribed participant speech ended
        self.p_unchecked = 0                    # participant segments not yet through the risk check
        self.closing = False                    # the goodbye is under way: the engine hears nothing more
        self.end_sent = False                   # the browser has already been told the interview is complete
        self.hold = False                       # floor handed back (嗯，你说 / 你慢慢想): no engine reply until the participant speaks
        self.mid_reply = False                  # the continuer was said: the engine replies to the open answer at MID_ANSWER_REPLY_S
        self.turn_speech = 0.0                  # participant speech (s) since the interviewer last replied
        self.turn_texts = []                    # what they said since then that the engine heard (requests for time left out)
        self.ans_pause = 0.0                    # the longest pause in this answer that they went on after (s, _voice)
        self.sp_end = 0.0                       # where their voice last ended (recording time, capture clock; _voice)
        self.au_end = 0.0                       # where their last audible sound ended (voice or not)
        self.u_last_at = None; self.u_pause = None   # the current utterance: where it has got to, the pause before it (_voice)
        self.waiting = False; self.wait_said = False    # they asked for time (no 10 s check-in); 好，不着急 said on this question
        self.ack_cut = None; self.cut_said = ""  # the last interruption, while it may still get 嗯，你说; what was heard of the cut reply
        self.p_speech_t = 0.0; self.last_ai_end = 0.0   # silence clock: last participant voice, end of the engine reply audio
        self.u_pending = 0                               # utterances that have ended and are being transcribed
        self.sil_ref = None; self.sil_step = 0  # where the silence clock started, and how many of SILENCE_STEPS are done
        self.last_line = {}                     # line kind -> the variant said last (variants alternate)

    # ---------- lifecycle ----------
    async def run(self):
        if self.user["id"] in ACTIVE:
            await self._send({"t": "duplicate"}); return
        if not waitlist.try_admit(self.user["id"]):     # slot taken, or others are waiting first
            await self._send({"t": "busy"}); return
        ACTIVE[self.user["id"]] = self                  # no await since try_admit: the slot is ours
        now = time.time(); start_item = self.resume_item or 1
        self.sid = db.run("INSERT INTO sessions(interview_id, started_at, start_item, client) VALUES(?,?,?,?)",
                          (self.ivid, now, start_item, self.ws.headers.get("user-agent", "")[:200]))
        rec_dir = REC_DIR / ("interview_%04d" % self.ivid) / ("session_%04d" % self.sid)
        db.run("UPDATE sessions SET rec_dir=? WHERE id=?", (str(rec_dir), self.sid))
        db.run("UPDATE interviews SET status=?, started_at=COALESCE(started_at,?), updated_at=? WHERE id=?", ("in_progress", now, now, self.ivid))
        self.rec = Recorder(str(rec_dir))
        self.ad = VllmOmniAdapter(SOPHON_WS, SOPHON_BRIDGE)
        try:
            await self.ad.start(instructions=self._instructions(), voice=SOPHON_VOICE, lang="zh", tools=[],
                                history=self._context(self._guidance()), extra={"client_history": True})
            self.ad.cfg["extra_body"].update(TURN_TAKING)
            await self.ad.ws.send(json.dumps({"type": "session.update", "session": {"max_response_output_tokens": REPLY_MAX_TOKENS,
                                                                                  "extra_body": self.ad.cfg["extra_body"]}}))
        except Exception:
            log.exception("engine start failed"); await self._finish("server_error", client_reason="error"); return
        await self._send({"t": "ready", "item": start_item, "total": script.N_ITEMS, "resumed": self.resumed, "delay": PLAYOUT_DELAY_S})
        self.rec.event("session_start", item=start_item, resumed=self.resumed)
        tasks = [asyncio.create_task(self._browser_loop()), asyncio.create_task(self._engine_loop())]
        self._bg(self._silence_loop())
        await asyncio.sleep(0.8)
        await self._say(script.RESUME if self.resumed else script.INTRO)
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in tasks: t.cancel()
        if not self.finished:   # the browser may leave as soon as it has been told the interview is complete
            await self._finish("completed" if self.end_sent else (self.end_reason or "disconnected"))
        else:   # a reply task is already finishing (goodbye or crisis message): keep the socket open until it has told the browser
            try: await asyncio.wait_for(self.closed_evt.wait(), 90)
            except asyncio.TimeoutError: pass

    def _resume_pointer(self):
        if self.asked <= 1: p = 2 if self.answered else 1
        else: p = min(script.N_ITEMS, self.asked + 1) if self.answered else self.asked
        return max(p, self.resume_item or 1)      # leaving a resumed interview before the next question never moves progress back

    async def _finish(self, reason, client_reason=None):
        if self.finished: return
        self.finished = True; self.end_reason = reason
        ACTIVE.pop(self.user["id"], None)
        waitlist.released(self.user["id"], reason, script.N_ITEMS - self._resume_pointer() + 1)   # a dropped connection keeps the slot a while
        try: await self.ad.close()
        except Exception: pass
        if self.pbuf: self._close_participant_segment()
        if self.guard_task and self.guard_task is not asyncio.current_task(): self.guard_task.cancel()
        pending = [t for t in self.bg if t is not asyncio.current_task()]
        if pending: await asyncio.wait(pending, timeout=25)   # let transcription / risk checks of the last turns finish (bounded in total)
        if self.safety_hit: reason = self.end_reason = "safety_stop"
        self.rec.event("gate", **self.gate.stats)
        dur = await asyncio.to_thread(self.rec.close)
        now = time.time()
        reached = max(self.asked, self.resume_item or 1)      # part reached: a resumed session starts at resume_item
        if reason == "completed": status, cur = "completed", script.N_ITEMS
        elif reason == "safety_stop": status, cur = "stopped_safety", reached
        else: status, cur = "in_progress", self._resume_pointer()
        if status != "in_progress": waitlist.cancel_hold(self.user["id"])
        db.run("UPDATE sessions SET ended_at=?, end_reason=?, end_item=?, duration_s=? WHERE id=?", (now, reason, reached, dur, self.sid))
        db.run("UPDATE interviews SET status=?, current_item=?, summary=?, preferred_name=?, updated_at=? WHERE id=?",
               (status, cur, self.summary, self.name, now, self.ivid))
        if status == "completed": db.run("UPDATE interviews SET completed_at=? WHERE id=?", (now, self.ivid))
        log.info("session %s finished: %s (item %s)", self.sid, reason, reached)
        if not self.end_sent: await self._send({"t": "end", "reason": client_reason or CLIENT_REASON.get(reason, "error")})
        try: await self.ws.close()
        except Exception: pass
        self.closed_evt.set()
        lines.ensure_soon(script.ALL_LINES)       # clips not made yet: the engine is free now

    # ---------- browser ----------
    async def _send(self, obj):
        try: await self.ws.send_text(json.dumps(obj, ensure_ascii=False))
        except Exception: pass

    async def _browser_loop(self):
        while True:
            m = await self.ws.receive()
            if m["type"] == "websocket.disconnect":
                self.end_reason = self.end_reason or "disconnected"; return
            if m.get("bytes") is not None:
                b = m["bytes"]; cap = None
                if self.mic_clock and len(b) >= 8:
                    cap = struct.unpack_from("<d", b)[0]; b = b[8:]
                    if not math.isfinite(cap): cap = None
                if len(b) % 2: b = b[:-1]
                at = self.rec.participant(b, cap)                 # where it lies in participant.wav: turn times use it
                f32 = np.frombuffer(b, "<i2").astype(np.float32) / 32768
                if not self.pbuf: self.pbuf_t0 = at
                self.pbuf.append(f32)
                if self.stopping or self.closing:
                    await self.ad.send_audio(np.zeros_like(f32)); continue
                out, interrupt = self.gate.feed(f32, self._interviewer_has_floor())
                if interrupt: await self._interrupt()
                if self.replay: await self._send_replay()    # a short answer held back while the interviewer spoke
                for a in out: await self.ad.send_audio(a)
                self._track_utterance(f32, at)
            elif m.get("text"):
                d = json.loads(m["text"])
                if d.get("t") == "mic": self.mic_clock = d.get("v") == 2
                if d.get("t") == "end" and not self.stopping:
                    self.rec.event("participant_exit"); self.end_reason = "participant_exit"; return

    # ---------- engine ----------
    async def _engine_loop(self):
        while True:
            e = await self.ad.q.get(); t = e["t"]; rid = e.get("rid")
            if t == "audio":
                if rid in self.ignore_rids: continue
                r = self.resp.get(rid) or self._new_response(rid)
                if r is None: continue
                if not r["audio"]: await self._send({"t": "speaking", "on": True})
                start = self._play_start() if r["audio"] else r["t0"]
                if r["audio"] and start > self.play_cursor + 0.001:   # ran dry mid-reply: the engine was late (kept per reply)
                    r["stalls"] = r.get("stalls", 0) + 1; r["stall_s"] = r.get("stall_s", 0.0) + start - self.play_cursor
                x = e["pcm"] if e["sr"] == SR_OUT else resample(e["pcm"], e["sr"], SR_OUT)
                self.rec.interviewer(x, start); self.play_cursor = start + len(x) / SR_OUT
                r["audio"].append(x); r["end"] = self.play_cursor; self.last_ai_end = max(self.last_ai_end, self.play_cursor)
                try: await self.ws.send_bytes(struct.pack("<I", self.epoch) + (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
                except Exception: pass
            elif t == "text":                         # text alone opens no turn: the engine streams speculative drafts during pauses
                if rid in self.ignore_rids: continue
                if rid in self.resp: self.resp[rid]["text"] += e["delta"]; self._label_scripted(self.resp[rid])
                else:
                    self.pending_text[rid] = self.pending_text.get(rid, "") + e["delta"]
                    self.pending_t.setdefault(rid, time.monotonic())
            elif t == "done":
                r = self.resp.get(rid); self.pending_text.pop(rid, None); self.pending_t.pop(rid, None)
                if r and not r["done"]:
                    r["done"] = True; self._label_scripted(r)
                    if r["scripted"] is None and self.asked >= script.N_ITEMS and not self.stopping:
                        if _question(r["text"], True): self.closing = False         # it asks something after all: listen again
                        else: r["gb"] = asyncio.create_task(self._goodbye_check(r))   # likely the goodbye: know it before it has played
                    if r["scripted"] is None: self._set_avoid(r["text"])
                    self._add_turn("assistant", r["scripted"] or r["text"], r["t0"], rid)
                    if r["scripted"] is None and not self.stopping: r["tracked"] = True; self._bg(self._track_reply(r))
                    self._bg(self._after_reply(rid)); self._set_fallback(r["text"], force=r["scripted"] is None)
            elif t == "speech":
                now = self.rec.now()
                if e["on"]: self.engine_speech.append([now, None])
                elif self.engine_speech and self.engine_speech[-1][1] is None: self.engine_speech[-1][1] = now
            elif t == "cancel":                       # participant talked over the interviewer
                cut, end = self._cut_playback(); self.rec.event("barge_in", by="engine", fade_to=round(end, 3))
                for r in self.resp.values():
                    if r.get("end", 0) > cut: r["cut_at"] = max(r["t0"], min(end, r["end"]))
                await self._send({"t": "flush", "e": self.epoch})
            elif t == "error":
                log.warning("engine error: %s", e.get("message"))
                if "connection closed" in (e.get("message") or ""):
                    self.end_reason = "server_error"; return

    def _play_start(self):
        """Where the next chunk of interviewer speech plays on the timeline (the browser schedules it the same way): right after
        what is queued, or, when the queue has run dry (a new reply, or the engine was late), PLAYOUT_DELAY_S from now. That
        delay is the jitter buffer: a chunk may arrive up to that much after the audio before it has finished playing.
        (Before, playback started 0.06-0.12 s ahead but restarted whenever a chunk arrived less than that ahead of its time, so
        there was no margin at all: the first chunks of a reply (0.16 s, 0.32 s, 0.64 s ...) often come 50-150 ms after the
        one before has played, and 70% of replies broke off briefly in their first second.)"""
        now = self.rec.now()
        return self.play_cursor if self.play_cursor >= now + UNDERRUN_S else now + PLAYOUT_DELAY_S

    def _new_response(self, rid):
        self.pending_t.pop(rid, None)
        if self.hold:       # the floor was handed back (嗯，你说 / 你慢慢想) and the participant has not spoken since: a reply the
            self.ignore_rids.add(rid); self.pending_text.pop(rid, None)   # engine had released just before it was held stays unsaid
            self.rec.event("reply_dropped", reason="floor handed back"); return None
        r = {"t0": self._play_start(), "audio": [], "text": self.pending_text.pop(rid, ""), "done": False, "scripted": None,
             "answer": (self.turn_speech, self.turn_texts, self.mid_reply, self.waiting, self.wait_said, self.ans_pause,
                        self.fb_text)}           # put back if it turns out not to have been a turn (_went_on_over)
        self.turn_speech = 0.0; self.turn_texts = []; self.mid_reply = False; self.waiting = self.wait_said = False
        self.ans_pause = 0.0
        self.resp[rid] = r; self.order.append(rid)
        self._label_scripted(r)
        self._close_participant_segment()
        if self.nudge: self._unnudge()
        if r["scripted"] is None and self.asked >= script.N_ITEMS and not self.stopping:
            self.closing = True       # after the last question every reply is meant to be the goodbye: a 再见 said over it must not cut it
        return r

    def _label_scripted(self, r):
        """Which response is a say is told by its words (a say is spoken exactly as written), not by the order responses arrive
        in: a reply already on its way when a say was queued must not be taken for it, or the transcript gets the scripted text
        for words never said and the say itself as a free reply."""
        if r.get("label_final"): return
        t = _norm(r["text"])
        if r["scripted"] is None:
            if self.expect_scripted and _norm(self.expect_scripted[0]).startswith(t):
                r["scripted"] = self.expect_scripted.pop(0)          # the words so far are the script's (or none have come yet)
            else:
                r["label_final"] = True; return                       # a free reply
        if not _norm(r["scripted"]).startswith(t):                   # the words are not the script's: a free reply after all
            self.expect_scripted.insert(0, r["scripted"]); r["scripted"] = None; r["label_final"] = True
            for rid in self.order:                                    # a later response may be the say
                o = self.resp.get(rid)
                if o is not None and o is not r and o["scripted"] is None and not o.get("logged"):
                    o.pop("label_final", None); self._label_scripted(o)
        elif len(t) >= SCRIPT_MATCH_CHARS or r["done"]:
            r["label_final"] = True

    def _set_fallback(self, text, force=False):
        """How long the engine waits in silence when the participant seems unfinished depends on what the interviewer just said."""
        self.fb_text = text or ""; self._sync_turn(force)

    def _turn_values(self):
        """Turn-taking values for the engine now (TURN_KEYS)."""
        if self.nudge: fb = NUDGE_FALLBACK_S
        elif self.mid_reply: fb = MID_ANSWER_REPLY_S
        elif not _asks(self.fb_text) and self.turn_speech < BRIEF_SPEECH_S: fb = FALLBACK_STATEMENT
        else: fb = FALLBACK_OFF
        if self.hold: return fb, HOLD_S, 0.0
        if self.turn_speech < TURN_TAKING["min_release_after_s"]:
            return fb, TURN_TAKING["min_release_s"], TURN_TAKING["min_release_after_s"]
        return fb, self._release_wait(), 0.0      # speech counted here: the engine starts counting again after a reply cut at its start

    def _release_wait(self):
        """How long a pause ends the answer under way (min_release_s: the engine replies only after it, even when its turn model
        judges them finished). Longer the longer they have talked in it (RELEASE_LONG), and at least the longest pause in it
        that they went on after, plus PAUSE_MARGIN_S: someone who has just paused 3 s inside their answer is not done after a
        1 s pause. In steps of 0.25 s (each change is sent to the engine)."""
        base = TURN_TAKING["min_release_s"]; s0, per, top = RELEASE_LONG
        w = max(base, min(top, base + per * (self.turn_speech - s0)), self.ans_pause + PAUSE_MARGIN_S)
        return min(RELEASE_MAX_S, round(w * 4) / 4)

    def _sync_turn(self, force=False):
        """Send the turn-taking values to the engine if they changed (it applies them at once; force: push the guidance anyway)."""
        eb = self.ad.cfg["extra_body"]; v = self._turn_values()
        if force or tuple(eb.get(k) for k in TURN_KEYS) != v:
            eb.update(zip(TURN_KEYS, v)); self._bg(self._push_guidance())

    def _set_avoid(self, text, drop=False):
        """The next reply may not repeat any AVOID_LEN-character stretch of this one (sampling-level ban in the engine): the voice
        model otherwise sometimes answers a short 对 by saying its previous reply again, word for word. drop: that reply was
        not a turn after all (_went_on_over): its words are free again, the two replies before it are banned."""
        t = "".join((text or "").split()); src = getattr(self, "avoid_src", [])
        self.avoid_src = [x for x in src if x != t] if drop else (src + [t])[-3:]
        wins = []
        for k, t in enumerate(reversed(self.avoid_src[-2:])):   # the last reply first, with denser windows; then the one before
            step = (1 if len(t) <= 60 + AVOID_LEN else 2) + k
            wins += [t[i:i + AVOID_LEN] for i in range(0, max(0, len(t) - AVOID_LEN + 1), step)]
        self.ad.cfg["extra_body"]["avoid"] = list(dict.fromkeys(wins))[:AVOID_MAX]

    def _track_utterance(self, f32, at=None):
        """The speech of the participant as the app follows it, frame by frame: the silence clock, the state of their turn that
        the turn-taking of the engine depends on (brief or not, floor handed back), and the end of each utterance, transcribed
        then (_utterance_end). The turn model of the engine takes a lone 对 / 没问题 for a back-channel, and the gate keeps some
        short words from the engine altogether (said over the interviewer, or too short for Silero to be sure of): short
        utterances get a reply from there. at: where the frame lies in the recording (pauses are measured on it, _voice)."""
        now = self.rec.now(); self.recent_audio.append((now, f32))
        if self.u_start is not None: self.u_frames += 1
        floor = self._interviewer_has_floor()
        if self.gate.audible and self.u_start is None and at is not None:      # an utterance starts: the pause before it counts
            self.u_pause = (self.sp_end, at, self.au_end <= self.sp_end + 0.3)  # once it turns out to be voice (_voice)
        if self.gate.speech:
            if at is not None: self._voice(at + len(f32) / SR_IN, self.u_pause); self.u_pause = None
            self.p_speech_t = now                                    # their voice restarts the silence clock (also _utterance_end)
            if self.ack_cut is not None and now - self.ack_cut > ACK_WITHIN_S: self.ack_cut = None   # they went on: just listen
            if not floor:
                if self.hold: self.hold = False; self._sync_turn()   # they speak again after the floor was handed back
                self.turn_speech += len(f32) / SR_IN; self._sync_turn()      # sent only when the values change
        if self.gate.audible:
            if self.u_start is None: self.u_start, self.u_frames = now, 1
            self.u_last = now
            if at is not None: self.au_end = self.u_last_at = at + len(f32) / SR_IN
            if self.nudge and self.gate.speech: self._unnudge()     # the participant goes on talking: normal turn-taking again
        elif self.u_start is not None and now - self.u_last >= SHORT_END_S:
            start, end, end_at, pause = self.u_start, self.u_last, self.u_last_at, self.u_pause; self.u_start = self.u_pause = None
            if not self.stopping and not self.closing and not self.finished:
                seg = [a for t, a in self.recent_audio if start - 0.3 <= t <= end + 0.15]
                snap = self.gate.history(self.u_frames + 3) if end - start <= SHORT_MAX_S else None   # to score a short one again
                if seg: self._bg(self._utterance_end(seg, start, end, snap, end_at, pause))

    def _engine_heard(self, start):
        """The engine itself started hearing the participant since start (its VAD needs 250 ms of speech at full level): it has
        the utterance. The gate passing some of it is not enough: of a word as short as 对 only the end may pass."""
        return any(b is None or b >= start for a, b in self.engine_speech)

    def _replied_since(self, t):
        return any(r["t0"] > t for r in self.resp.values() if "line" not in r)      # fixed lines are not replies

    def _voice(self, end, pause=None):
        """Their voice until end (recording time, on the capture clock of the browser: a network stall makes no pause): speech,
        or an utterance the recognizer wrote down (a soft 嗯…… or 我…… the speech detector missed, _utterance_end). pause, at
        the first sign of voice in an utterance: (end of their voice before it, its start, no other sound between). After a
        pause of their own inside the answer, the longest such pause sets how long a pause ends it (_release_wait). Not
        counted when a sound that was not voice came between (noise, or not transcribed yet): where it began is not known."""
        if pause:
            a, b, clean = pause; gap = b - a
            if clean and 0.05 < gap < SILENCE_STEPS[0] and gap > self.ans_pause and self._own_pause(a, b):
                self.ans_pause = gap; self._sync_turn()
        if end > self.sp_end: self.sp_end = end

    def _own_pause(self, a, b):
        """Was the silence from a to b a pause of their own inside the answer? Not if the interviewer said a fixed line in it (a
        check-in asked them to go on, 嗯，你说 handed the floor back), or a reply they heard (played out, or REPLY_HEARD_S or
        more of it: they are answering it now). A reply they talk over at its start does not end the answer, nor does
        interviewer audio of under TALK_IN_PAUSE_S in it (a reply ending just after their first word)."""
        for rid in reversed(self.order[-4:]):
            r = self.resp.get(rid)
            if r is None: continue
            stop = min(r.get("cut_at", math.inf), r.get("end", math.inf), b)      # it played until here (or is playing at b)
            if stop < a: break
            if stop - max(a, r["t0"]) < TALK_IN_PAUSE_S: continue
            played_out = "cut_at" not in r and r.get("end", math.inf) <= b
            if "line" in r or played_out or stop - r["t0"] >= REPLY_HEARD_S: return False
        return True

    def _last_said(self):
        """What the participant last heard the interviewer say (the turn question is asked with it)."""
        return next((m["text"] for m in reversed(self.dialog) if m["role"] == "assistant"), "")

    async def _utterance_end(self, frames, start, end, snap, end_at=None, pause=None):
        """A participant utterance has ended (SHORT_END_S of quiet): transcribe it. A brief interruption that stopped again gets
        嗯，你说 if the turn model of the engine judges they had not finished; a request for time (让我想想) gets
        好，不着急，你慢慢想; a short answer gets a reply at once (_short_answer)."""
        audio = np.concatenate(frames)
        brief = self.ack_cut is not None and start <= self.ack_cut and end <= self.ack_cut + ACK_WITHIN_S
        st = (asyncio.create_task(turnq.state(audio, self.cut_said if brief else self._last_said()))
              if brief or snap is not None else None)    # asked while it is transcribed
        self.u_pending += 1
        try: text = await asr.transcribe(audio)
        finally: self.u_pending -= 1
        if text:                                                          # their voice, also if too soft for the speech detector:
            self.p_speech_t = max(self.p_speech_t, end)                   # it restarts the silence clock
            if end_at is not None: self._voice(end_at, pause)             # and the pause before it counts
        if not text or self.stopping or self.finished or self.closing or self._replied_since(end):
            if st: st.cancel()
            return
        req = wait_request(text)
        if not req and any(_word(ch) for ch in text) and self._engine_heard(start):
            self.turn_texts.append(text); self.waiting = False          # an answer is under way
        p = await st if st is not None else None
        if brief:
            self.ack_cut = None
            self.rec.event("brief_interruption", text=text, state={k: round(v, 2) for k, v in p.items()} if p else None)
            if p and p["finished"] < 0.5 and p["backchannel"] < 0.5 and p["unfinished"] + p["wait"] > 0.5:
                await self._yield_floor("ack", end); return
        if req: await self._yield_floor("wait", end); return
        if snap is not None: await self._short_answer(text, frames, start, end, snap, p)

    async def _short_answer(self, text, frames, start, end, snap=None, state=None):
        """A short utterance has ended. If it has words (not just 嗯) and the turn model of the engine, asked about it (state,
        turnq), does not judge it unfinished or a search for words, it is an answer: have the engine reply now. (The start of a
        sentence before a pause, 我…… or 那个时候……, has words too: replied to at once, the participant was cut off.) If the engine
        did not hear it (the gate held it back while the interviewer spoke, or turned it down because Silero was not sure of
        a word that short), pass it on first, if both judges agree it was a word: the transcript has words and Silero, scored
        again over the whole sound wherever it fell on the 32 ms grid, rates it P_SHORT or more. Each alone fails on very
        short sounds: Silero on words like 对, the recognizer on knocks it takes for 好."""
        if not any(_word(ch) for ch in text): return
        if self.stopping or self.finished or self.closing or self._replied_since(end): return
        st = {k: round(v, 2) for k, v in state.items()} if state else None
        if state and state["unfinished"] + state["wait"] >= 0.5:
            self.rec.event("short_answer", text=text, state=st, unfinished=True); return
        if self._engine_heard(start):
            self.rec.event("short_answer", text=text, engine_heard=True, state=st)
            if self.u_start is None: self._nudge()     # unless the participant is already talking again
            return
        score = await asyncio.to_thread(rescore, snap)
        self.rec.event("short_answer", text=text, engine_heard=False, speech=round(score, 2), state=st)
        if score < P_SHORT: return
        r = self.resp.get(self.order[-1]) if self.order else None
        if r is None: return
        while (not r["done"] or self.play_cursor > self.rec.now()) and not self.finished:
            await asyncio.sleep(0.1)
        # said over the interviewer it counts only at the end of the line (a question such as "...对吗？" as much as a
        # statement): a word said early in a long line was not the answer to it
        if self.play_cursor - end > HELD_END_S: return
        # let playback in the browser finish (0.6 s after the line) and stay out of the 2 s merge window of the engine
        now = self.rec.now()
        await asyncio.sleep(max(0.0, 0.6 - (now - self.play_cursor), 2.5 - (now - r["t0"])))
        if self.finished or self.stopping or self.u_start is not None or self._replied_since(end): return
        self.replay = list(frames) + [np.zeros(1600, np.float32)] * 3     # passed on with the next frame (_send_replay)

    async def _send_replay(self):
        """Pass on a short answer the engine did not hear (_short_answer), then ask for the reply. Not the other way round:
        the nudge went out at once and the audio with the next frame, so an engine that had part of the word after all (its
        turn logic starts on 100 ms of voice, the speech event the app goes by needs 250 ms) replied to that, then took the
        audio for the participant going on, dropped its reply and wrote another: 3 s later."""
        rp, self.replay = self.replay, None
        for a in rp: await self.ad.send_audio(a)
        self._nudge()

    def _nudge(self):
        """Have the engine reply now (NUDGE_FALLBACK_S); back to normal after 4 s if no reply came, or once the participant
        goes on talking (_track_utterance)."""
        self.nudge = mark = time.monotonic(); self._sync_turn(); self._bg(self._nudge_expire(mark))

    async def _nudge_expire(self, mark):
        await asyncio.sleep(4.0)
        if self.nudge == mark: self._unnudge()

    def _unnudge(self):
        self.nudge = None; self._sync_turn()

    def _interviewer_has_floor(self):
        """Interviewer speech is still playing in the browser, or a reply has started arriving and its audio is about to."""
        if self.play_cursor - self.rec.now() > 0.05: return True
        t = time.monotonic()
        return any(t - t0 < 1.8 for t0 in self.pending_t.values())

    def _cut_playback(self):
        """Interviewer speech stops now: it fades out and falls silent at the next pause between words (recorder.fade_end; the
        browser fades out the same way on the flush). Returns (now, the time it falls silent)."""
        self.epoch += 1; cut = self.rec.now(); end = self.rec.fade_cut(cut); self.play_cursor = cut
        self.last_ai_end = min(self.last_ai_end, end)
        return cut, end

    async def _interrupt(self):
        """The participant clearly started talking over the interviewer. The engine voids the rest of that reply at this
        same moment (it later continues it from the point heard, or answers anew), so playback stops now (fading out to the
        next pause between words): otherwise the participant hears the voided audio and then the same words again. If they
        stop again within ACK_WITHIN_S, _utterance_end may hand the floor back to them (嗯，你说)."""
        cut, end = self._cut_playback(); self.rec.event("barge_in", fade_to=round(end, 3))
        await self._send({"t": "flush", "e": self.epoch})
        said = ""
        for rid, r in list(self.resp.items()):
            if r["done"] and r.get("end", 0) <= cut: continue
            if r["t0"] < cut < r.get("end", 0):           # what was heard of it, roughly (the turn question is asked with it)
                said = r["text"][: int(len(r["text"]) * (cut - r["t0"]) / (r["end"] - r["t0"]))]
            r["cut_at"] = max(r["t0"], min(end, r.get("end", end))); self.ignore_rids.add(rid)
            if not r["done"]:                     # nothing more of it will be played: log what was heard now
                r["done"] = True; self._bg(self._after_reply(rid))
        self.ack_cut, self.cut_said = cut, said
        if self.hold: self.hold = False; self._sync_turn()

    async def _yield_floor(self, kind, end):
        """Hand the floor back to the participant with a fixed line: 嗯，你说 after a brief interruption that stopped before they
        had finished, 好，不着急，你慢慢想 when they ask for time (once per question). Not if they are talking again, or the
        interviewer is speaking or has replied since. The engine holds any reply to what they said until they speak again."""
        if kind == "wait":
            self.waiting = True                       # no 10 s check-in while they think
            if self.wait_said: return
        if self.u_start is not None or self._replied_since(end) or self.play_cursor > self.rec.now() + 0.05: return
        if kind == "wait": self.wait_said = True
        self.hold = True; self._sync_turn()
        await self._play_line(kind)

    async def _play_line(self, kind):
        """Say a fixed line (LINE_TEXTS; variants alternate) from its clip, at once. It is kept like an interviewer turn
        (transcript, recording) but it is not a reply: not matched to the outline, no follow-up counted, the silence clock goes
        on. Returns its record (None if the engine had to say it because the clip has not been made yet).
        嗯，你说 and 嗯，你接着说 are said inside the turn of the participant: the engine goes on listening to the same turn (what
        they said before the line is the start of what it will answer) and the model is not shown them. Every other line
        (好，不着急，你慢慢想, the check-ins) is a turn of its own: it answers what was said before it, for the engine (which
        otherwise answered a 让我想想 a second time in its next reply: 不着急，你慢慢想。那我们...) as for the record and the
        context of the model (their words before it, then the line)."""
        opts = LINE_TEXTS[kind]
        text = random.choice([t for t in opts if t != self.last_line.get(kind)] or list(opts)); self.last_line[kind] = text
        pcm = lines.get(text); self.rec.event("line", line=kind, text=text, clip=pcm is not None)
        if pcm is None:                           # a say answers the open turn of the engine: no hold needed
            if self.hold: self.hold = False; self._sync_turn()
            await self._say(text); return None
        rid = "line%d" % len(self.order); start = self._play_start(); end = start + len(pcm) / SR_OUT
        r = {"t0": start, "audio": [pcm], "text": text, "done": True, "scripted": text, "label_final": True, "line": kind, "end": end}
        self.resp[rid] = r; self.order.append(rid)
        self.rec.interviewer(pcm, start); self.play_cursor = end
        if kind not in BACKCHANNEL_LINES:
            self._bg(self.ad.said(text)); self._close_participant_segment(); self._add_turn("assistant", text, start, rid)
        await self._send({"t": "speaking", "on": True})
        b = (np.clip(pcm, -1, 1) * 32767).astype("<i2"); e = self.epoch
        for i in range(0, len(b), SR_OUT // 2):
            if self.epoch != e: break                 # cut off meanwhile
            try: await self.ws.send_bytes(struct.pack("<I", e) + b[i:i + SR_OUT // 2].tobytes())
            except Exception: break
        if kind not in BACKCHANNEL_LINES: self._bg(self._push_guidance())
        self._bg(self._after_reply(rid))
        return r

    def _answering(self):
        """The participant has said something (more than fillers or a request for time) since the interviewer last replied."""
        return any(_word(ch) for t in self.turn_texts for ch in t)

    async def _silence_loop(self):
        """Long silences. The clock counts the silence of the participant: it starts when an engine reply has played out, their
        voice restarts it (speech, or a sound the recognizer wrote down: a soft 嗯 is too soft for the speech detector; it waits
        while an utterance is being transcribed), the fixed lines do not. Where the reply ends is known as soon as its audio is queued
        (last_ai_end, moved back to where it fell silent if it is cut off): before, it was set only after playback, and a
        moment when nothing was queued (the reply just ended, or its next chunk came late) measured the silence from their
        previous answer, so the check-in came right after a reply.
        At 10 s a check-in: 不着急，可以慢慢想 if they have not started to answer; a continuer (嗯，你接着说) if they stopped
        in the middle of an answer, after which the engine replies to it at
        MID_ANSWER_REPLY_S (they may have finished; the clock starts again after that reply); nothing if they asked for time.
        At 30 s and 50 s further check-ins; after 60 s the interview pauses like a participant leaving (_pause_for_silence).
        The lines never move the outline on: the interviewer never skips a question on its own."""
        while not self.finished:
            await asyncio.sleep(0.2)
            if self.stopping or self.closing or self.end_sent or self.expect_scripted or not self.last_ai_end: continue
            now = self.rec.now()
            if self.u_start is not None or self.u_pending or self.play_cursor > now: continue   # someone is talking (or what they said is being written down)
            ref = max(self.p_speech_t, self.last_ai_end)
            if ref != self.sil_ref: self.sil_ref, self.sil_step = ref, 0
            if self.sil_step >= len(SILENCE_STEPS) or now - ref < SILENCE_STEPS[self.sil_step]: continue
            step = SILENCE_STEPS[self.sil_step]; self.sil_step += 1
            self.rec.event("silence", seconds=step, answering=self._answering(), waiting=self.waiting)
            if step == SILENCE_STEPS[0]:
                if self.waiting: continue
                if self._answering():
                    self.mid_reply = True; self.hold = False; self._sync_turn(); await self._play_line("continue")
                else: await self._play_line("silence%d" % step)
            elif step != SILENCE_STEPS[-1]: await self._play_line("silence%d" % step)
            elif await self._pause_for_silence(): return

    async def _pause_for_silence(self):
        """60 s without a word: say so, then pause the interview the way a participant leaving does (progress saved, the same
        question again next time, the browser shows its 进度已保存 page). Not if they speak up meanwhile."""
        t0 = self.rec.now(); r = await self._play_line("pause"); t_end = time.monotonic() + 30
        while not self.finished and time.monotonic() < t_end:
            if r is not None and self.rec.now() > r["end"] + 0.6: break
            if r is None and not self.expect_scripted and self.play_cursor + 0.6 < self.rec.now(): break
            await asyncio.sleep(0.1)
        if self.finished or self.p_speech_t > t0 or (r is not None and "cut_at" in r): return False
        self.rec.event("silence_pause"); await self._finish("silence_pause", client_reason="exit")
        return True

    async def _say(self, text):
        self.expect_scripted.append(text)
        ok = await self.ad.say(text)
        if not ok:
            if text in self.expect_scripted: self.expect_scripted.remove(text)
            log.warning("say failed")
        return ok

    def _bg(self, coro):
        t = asyncio.create_task(coro); self.bg.add(t); t.add_done_callback(self.bg.discard); return t

    # ---------- turns ----------
    def _close_participant_segment(self):
        if not self.pbuf: return
        a = np.concatenate(self.pbuf); t0 = self.pbuf_t0; self.pbuf = []
        self.p_unchecked += 1; self._bg(self._participant_turn(a, t0))

    async def _participant_turn(self, a, t0):
        try: text, item = await self._log_participant(a, t0)
        finally: self.p_unchecked -= 1
        if not text or self.stopping or self.finished: return
        await self._update_notes(text, item)
        await self._push_guidance()

    async def _log_participant(self, a, t0):
        """Transcribe, store and risk-check one participant segment. Returns (text, item) when the interview goes on."""
        seg, off = trim_silence(a, SR_IN)
        if seg.size == 0: return None, None
        text = await asr.transcribe(seg)
        if not text: return None, None
        item = self.asked; t1 = t0 + off + seg.size / SR_IN
        self.p_last_end = max(self.p_last_end, t1)
        db.run("INSERT INTO turns(session_id,speaker,t_start,t_end,text,item,created_at) VALUES(?,?,?,?,?,?,?)",
               (self.sid, "participant", round(t0 + off, 2), round(t1, 2), text, item, time.time()))
        self.rec.event("participant_turn", text=text, item=item)
        if self.stopping or self.finished: return None, None
        if t1 > self.asked_end: self.answered = True          # said after the question was asked (not over it)
        self.p_chars += sum(1 for ch in text if _word(ch))
        self._add_turn("user", text, t0 + off)
        await self._safety(text, t0 + off)
        return text, item

    async def _after_reply(self, rid):
        r = self.resp[rid]; pre = "gb" in r
        while self.rec.now() < r.get("end", 0) and "cut_at" not in r and not self.finished:   # until played out or cut off
            if pre and self.closing and r.get("end", 0) - self.rec.now() < 1.0:   # risk-check what was said over the
                pre = False; self._close_participant_segment()                    # goodbye while its last second plays
            await asyncio.sleep(0.1)
        if "cut_at" in r and r["scripted"] is None and "line" not in r and r["cut_at"] - r["t0"] < REPLY_HEARD_S:
            self._went_on_over(rid, r)
        await self._send({"t": "speaking", "on": False})
        if "gb" in r and await r["gb"] and "cut_at" not in r and not self.stopping:   # the goodbye has played out
            r["closing_reply"] = True; await self._end_early()
        audio = np.concatenate(r["audio"]) if r["audio"] else np.zeros(0, np.float32)
        if "cut_at" in r: audio = audio[: max(0, int((r["cut_at"] - r["t0"]) * SR_OUT))]
        r["logged"] = True
        if r["scripted"] and "cut_at" not in r: text = r["scripted"]
        elif audio.size: text = await asr.transcribe(resample(audio, SR_OUT, SR_IN))
        else: text = r["text"]
        if "cut_at" in r or (r["scripted"] is None and spoke_less(r["text"], text)): await self._heard_part(rid, r, text)
        db.run("INSERT INTO turns(session_id,speaker,t_start,t_end,text,item,scripted,created_at) VALUES(?,?,?,?,?,?,?,?)",
               (self.sid, "interviewer", round(r["t0"], 2), round(r.get("end", r["t0"]), 2), text, r.get("item", self.asked), int(bool(r["scripted"])), time.time()))
        self.rec.event("interviewer_turn", text=text, item=r.get("item"), scripted=bool(r["scripted"]), line=r.get("line"),
                       stalls=r.get("stalls", 0), stall_ms=round(1000 * r.get("stall_s", 0.0)))
        if self.stopping and r["scripted"] == script.CRISIS:
            await asyncio.sleep(1.0); await self._finish("safety_stop"); return
        if r.get("closing_reply") and not self.stopping:
            await self._end_early()
            if not self.stopping: await self._finish("completed")

    def _went_on_over(self, rid, r):
        """The participant talked over the start of this reply (less than REPLY_HEARD_S of it played) and went on with their
        answer: it was not a turn. The answer goes on as one (its speech, pauses and words count with what they say next), the
        model is not shown the reply (shown such stubs, 你刚才提到。, it began to copy them: 你刚才说：“你刚才说你。”), the
        outline does not count it (_heard_part) and its words are not banned from the next reply. The transcript keeps it."""
        r["went_on"] = True
        ts, tt, mr, w, ws, ap, fb = r.pop("answer", (0.0, [], False, False, False, 0.0, self.fb_text))
        self.turn_speech += ts; self.turn_texts = tt + self.turn_texts; self.mid_reply |= mr
        self.waiting |= w; self.wait_said |= ws; self.ans_pause = max(self.ans_pause, ap)
        if self.fb_text == r["text"]: self.fb_text = fb
        self._set_avoid(r["text"], drop=True); self._set_turn_text(rid, "", r["t0"])
        self.rec.event("reply_not_a_turn", heard=round(r["cut_at"] - r["t0"], 2), text=r["text"])
        self._sync_turn(force=True)

    async def _heard_part(self, rid, r, text):
        """Only part of a reply was heard (the participant cut it off, or the voice stopped before the end of its text): the
        model is shown, and the outline counts, only what was heard. A reply cut before it had been generated in full (the
        participant spoke within its first second or so) was neither shown nor tracked yet."""
        if r.get("line") in BACKCHANNEL_LINES: return
        if r.get("went_on"): text = ""                       # not a turn (_went_on_over)
        self._set_turn_text(rid, text, r["t0"])
        if r["scripted"] is not None or self.stopping: return
        if r.get("tracked"): await self._retrack(r, text)
        elif text: r["tracked"] = True; await self._track_reply(r, text)

    async def _track_reply(self, r, text=None):
        """Which outline item a reply asks is decided from its text as soon as it has been generated, well before it has
        played, so the guidance for the answer to it is in place before the participant can answer. (Decided after playback,
        a transcript and the tracker call, it came 5 s after the end of a long reply; the participant answered within that
        time and the reply to the answer was generated under the guidance of the turn before: it asked for feedback again.)"""
        text = r["text"] if text is None else text
        async with self.track_lock:
            if self.stopping or self.finished: return
            self.track_seq += 1; r["track_seq"] = self.track_seq
            r["pre_track"] = (self.asked, self.answered, self.asked_end, self.no_q, self.same_q, list(self.points_left),
                              self.p_chars, self.repeated, list(self.recent_i))
            self.repeated = any(_similar(text, p) for p in self.recent_i[-2:])
            self.recent_i = self.recent_i[-2:] + [text or ""]
            await self._track(r, text)

    async def _retrack(self, r, heard):
        """The participant cut the reply off: only what was heard counts (unless a later reply has been tracked since)."""
        async with self.track_lock:
            if r.get("track_seq") != self.track_seq or "pre_track" not in r or self.stopping: return
            asked0 = self.asked
            (self.asked, self.answered, self.asked_end, self.no_q, self.same_q, pts, said, self.repeated, rec) = r.pop("pre_track")
            self.points_left = pts; self.p_chars += said; self.recent_i = rec
            r.pop("item", None)
            if heard:
                self.repeated = any(_similar(heard, p) for p in self.recent_i[-2:])
                self.recent_i = self.recent_i[-2:] + [heard]
                await self._track(r, heard)
            else: r["item"] = self.asked; await self._push_guidance()      # none of it was heard: as if never said
            if self.asked != asked0:                       # the item it asked was not heard after all
                db.run("UPDATE interviews SET current_item=?, updated_at=? WHERE id=?", (self.asked, time.time(), self.ivid))
                await self._send({"t": "progress", "item": self.asked, "total": script.N_ITEMS})

    async def _track(self, r, heard):
        said, self.p_chars = self.p_chars, 0
        if self.asked >= script.N_ITEMS:                      # after the last question, a goodbye ends the interview
            r["item"] = script.N_ITEMS
            if (not r.get("closing_reply") and "gb" not in r and "cut_at" not in r and not _question(heard, True)
                    and await self._says_goodbye(heard)):
                r["closing_reply"] = True
            return
        if not (heard or "").strip():
            r["item"] = self.asked; return
        async with TEXT_SEM:
            out = await llm.chat_json(script.TRACKER_SYS, "访谈员说：" + heard[-400:], max_tokens=60)
        item = out.get("item") if isinstance(out, dict) else None
        if isinstance(item, int) and self.asked < item <= self.asked + 1:      # one step forward at a time, never back
            self.asked_end = r.get("cut_at", r.get("end", r["t0"]))
            self.asked = item; self.answered = self.p_last_end > self.asked_end; r["item"] = item; self.no_q = 0; self.same_q = 1
            if item == 3 and not self.points_left: self.points_left = list(script.ITEM[3]["points"])
            db.run("UPDATE interviews SET current_item=?, updated_at=? WHERE id=?", (item, time.time(), self.ivid))
            await self._send({"t": "progress", "item": item, "total": script.N_ITEMS})
            self.rec.event("item_asked", item=item)
            if item == script.N_ITEMS and FAREWELL_RE.search(heard) and not _question(heard, True):   # said goodbye already, asked nothing
                r["closing_reply"] = True
        else:
            r["item"] = self.asked
            if said >= 1:                       # waiting through silence or a filler sound is not stalling: only replies to an answer count
                if isinstance(item, int) and item == self.asked: self.no_q = 0; self.same_q += 1
                else: self.no_q += 1
        await self._push_guidance()

    async def _says_goodbye(self, text):
        """Is the interviewer saying goodbye? Asked of the text model; if it is unavailable, a reply that asks nothing counts."""
        if not (text or "").strip(): return False
        async with TEXT_SEM:
            out = await llm.chat_json(script.TRACKER_SYS, "访谈员说：" + text[-400:], max_tokens=60)
        return bool(out.get("closing")) if isinstance(out, dict) else True

    async def _goodbye_check(self, r):
        """Runs as soon as a reply after the last question has been generated. While it plays the engine does not hear the
        participant (set when the reply began), so a "再见" said over it neither cuts it nor gets a second goodbye. If the
        reply is not a goodbye after all, listening resumes."""
        ok = await self._says_goodbye(r["text"])
        if ok and "cut_at" not in r and not self.stopping:
            self.closing = True; self.rec.event("closing")
        elif not self.end_sent:
            self.closing = False
        return ok

    async def _end_early(self):
        """The goodbye has played: tell the browser now (it shows the end page once its own playback has finished) and save
        afterwards. Anything said during the goodbye is risk-checked first, so a safety stop still shows the support page."""
        if self.end_sent: return
        self.closing = True; self._close_participant_segment()
        t_end = time.monotonic() + 6
        while self.p_unchecked > 0 and not self.stopping and time.monotonic() < t_end:
            await asyncio.sleep(0.05)
        if self.stopping or self.safety_hit: return
        db.run("UPDATE interviews SET status=?, current_item=?, updated_at=? WHERE id=?",   # stored before the browser knows:
               ("completed", script.N_ITEMS, time.time(), self.ivid))                     # a reload must not offer to resume
        self.end_sent = True; self.rec.event("end_sent")
        await self._send({"t": "end", "reason": "completed"})

    def _guidance(self):
        if self.resumed and self.resume_item and self.asked == self.resume_item - 1 and not self.answered:
            g = "【访谈指引】这是中断后继续进行的访谈。等对方表示准备好后，简短回应，然后自然地引出" + script._item_line(self.resume_item)
        else:
            overdue = self.same_q >= MAX_FOLLOWUPS + 2          # was told to move on, and asked about this item again
            stalled = overdue or self.no_q >= 2 or self.same_q >= MAX_FOLLOWUPS + 1 or getattr(self, "repeated", False)
            g = script.guidance(self.asked, None if stalled else (self.points_left if self.asked == 3 else None), stalled,
                                overdue, MAX_FOLLOWUPS + 1 - self.same_q)
        if self.concern: g = script.CONCERN_NOTE.format(reason=self.concern) + "\n" + g
        return g

    def _instructions(self):
        return script.system_prompt(self.summary, self.name)

    def _add_turn(self, role, text, t, rid=None):
        if not (text or "").strip(): return
        k = len(self.dialog)
        while k and self.dialog[k - 1]["t"] > t: k -= 1           # transcripts can come in out of order
        self.dialog.insert(k, {"role": role, "text": text.strip(), "t": t, "rid": rid})

    def _set_turn_text(self, rid, text, t):
        """What was heard of a reply that was cut off (added now if it had not been generated in full when it was cut)."""
        if not any(m.get("rid") == rid for m in self.dialog): return self._add_turn("assistant", text, t, rid)
        self.dialog = [dict(m, text=(text or "").strip()) if m.get("rid") == rid else m for m in self.dialog]
        self.dialog = [m for m in self.dialog if m["text"]]

    def _context(self, guidance):
        """What the voice model is shown of the conversation (with client_history the engine shows it nothing else): the
        participant turns as transcribed, the interviewer turns as what they asked, and the guidance for this reply last,
        next to the answer it is about. The model copies the form of its own past turns far more than it follows the
        instructions: shown its replies verbatim, one restatement ending in 对吗 became the pattern of nearly every later reply
        (in replays of a real session 100% with full replies, 20% with only what they asked), and guidance at the top of the
        context lost against the momentum of the conversation (moved on when told to 40%, with the guidance last 80-90%).
        See tmp/sim/restate_ab.py."""
        out, drop = [], False
        for m in self.dialog:
            text = m["text"]
            if m["role"] == "assistant":
                text = asked_part(text); drop = text is None       # it only asked to confirm a restatement: neither it
                if drop: continue                                  # nor the 对 that answered it is shown
            elif drop:
                drop = False
                if sum(1 for ch in text if _word(ch)) <= 6: continue
            if out and out[-1]["role"] == m["role"]: out[-1] = {"role": m["role"], "text": out[-1]["text"] + text}
            else: out.append({"role": m["role"], "text": text})
        users = [i for i, m in enumerate(out) if m["role"] == "user"]
        if len(users) > HIST_EXCHANGES: out = out[users[-HIST_EXCHANGES]:]
        return out + [{"role": "user", "text": guidance}]

    async def _push_guidance(self):
        if self.finished: return
        g = self._guidance()
        if g != getattr(self, "last_g", None):              # kept in the session log, to see later what the interviewer was told
            self.last_g = g; self.rec.event("guidance", item=self.asked, same_q=self.same_q, text=g)
        self.ad.cfg["extra_body"]["history"] = self._context(g)
        ok, err = await self.ad.set_instructions(self._instructions())
        if not ok: log.warning("set_instructions failed: %s", err)

    async def _update_notes(self, answer, item):
        """Update the note of the item this answer belongs to; notes of other items are never touched."""
        row = db.q1("SELECT text FROM turns WHERE session_id=? AND speaker=? ORDER BY id DESC LIMIT 1", (self.sid, "interviewer"))
        last_q = (row["text"] if row else "") or ""
        pts = script.ITEM[3]["points"]
        k = item if item in script.ITEM else 0
        user = ("当前提纲项：第%d项【%s】" % (k, script.ITEM[k]["topic"])) if k else "当前提纲项：开场"
        if k == 3: user += "，要点：" + "；".join("%d.%s" % (i + 1, p) for i, p in enumerate(pts))
        user += "\n这一项已有记录：" + (self.item_notes.get(k) or "（无）")
        user += "\n访谈员：" + last_q[-300:] + "\n参与者：" + answer
        async with TEXT_SEM:
            out = await llm.chat_json(script.NOTES_SYS, user, max_tokens=300)
        if not isinstance(out, dict): return
        note, name, cov = out.get("note"), out.get("name"), out.get("points_covered")
        if k and isinstance(note, str) and note.strip(): self.item_notes[k] = note.strip()[:160]
        self.summary = script.compose_notes(self.item_notes)
        if isinstance(name, str) and name.strip() and self.asked <= 3: self.name = name.strip()[:20]
        if k == 3 and isinstance(cov, list):
            covered = {pts[i - 1] for i in cov if isinstance(i, int) and 1 <= i <= len(pts)}
            self.points_left = [p for p in self.points_left if p not in covered]
        db.run("UPDATE interviews SET summary=?, preferred_name=?, updated_at=? WHERE id=?", (self.summary, self.name, time.time(), self.ivid))

    async def _safety(self, text, t_off):
        """Risk check of one participant sentence; see risk.py. Safety first: clear phrases stop at once."""
        hit = risk.phrase_hit(text)
        if hit:
            level, cat, reason, how = "high", hit[1], "明确的风险表达：“%s”" % hit[0], "phrase"
        else:
            rows = db.q("SELECT speaker, text FROM turns WHERE session_id=? ORDER BY id DESC LIMIT 5", (self.sid,))[::-1][:-1]
            ctx = "\n".join(("访谈员：" if x["speaker"] == "interviewer" else "参与者：") + (x["text"] or "") for x in rows)
            try:                                # never waits behind notes or tracking calls, and never for long
                out = await asyncio.wait_for(llm.chat_json(script.SAFETY_SYS, "上下文：\n" + (ctx or "（无）") + "\n\n参与者最新一句话：" + text,
                                                           max_tokens=120, retries=1), RISK_TIMEOUT_S)
            except asyncio.TimeoutError:
                out = None
            level, cat, reason = risk.decide(text, out)
            how = "model" if isinstance(out, dict) else "fallback"
        log.info("session %s risk check: %s (%s)", self.sid, level, how)
        if self.safety_hit or self.finished: return          # already stopping
        if level == "none":
            self.concern = None; return
        action = "interview_stopped" if level == "high" else "flagged_continue"
        iid = db.run("INSERT INTO incidents(interview_id,session_id,created_at,level,category,reason,trigger_text,t_offset,action) VALUES(?,?,?,?,?,?,?,?,?)",
                     (self.ivid, self.sid, time.time(), level, cat, reason, text, round(t_off, 2), action))
        self.rec.event("risk", level=level, category=cat, reason=reason, incident=iid)
        if level == "high":
            self.safety_hit = True; self.end_reason = "safety_stop"
            mailer.alert(iid)
            await self._safety_stop()
        else:
            self.concern = reason or "过去的或被动的消极念头"
            if db.get_setting("alert_on_moderate", False): mailer.alert(iid)

    async def _safety_stop(self):
        self.stopping = True
        self.ignore_rids.update(rid for rid, r in self.resp.items() if not r["done"])
        self.hold = False; self._cut_playback()
        await self._send({"t": "flush", "e": self.epoch})
        await self._send({"t": "end", "reason": "safety", "speaking": True})   # browser shows the support page; audio keeps playing
        if not await self._say(script.CRISIS):
            await self._finish("safety_stop"); return

        async def guard():                       # never leave the session open if the crisis line does not arrive
            await asyncio.sleep(45)
            if not self.finished: await self._finish("safety_stop")
        self.guard_task = asyncio.create_task(guard())
