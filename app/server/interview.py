"""One live interview session: browser to this server to Sophon (/v1/realtime).

Browser protocol (websocket /ws/interview):
  browser to server: binary = int16 LE mono 16 kHz microphone frames (about 100 ms each, continuous, silence included)
                     text   = {"t":"end"} participant leaves (progress is saved)
  server to browser: binary = 4-byte LE uint32 output epoch + int16 LE mono 24 kHz interviewer speech
                     text   = {"t":"ready","item":k,"total":14,"resumed":bool}
                              {"t":"flush","e":epoch}            stop playback (participant barged in / safety stop)
                              {"t":"progress","item":k,"total":14}
                              {"t":"speaking","on":bool}
                              {"t":"end","reason":"completed"|"safety"|"exit"|"error"}
"""
import asyncio, json, logging, re, struct, sys, time
import numpy as np
from fastapi import WebSocket
from . import db, llm, mailer, script
from .asr import asr, trim_silence
from .bargein import BargeInGate
from .config import PROJ, REC_DIR, SOPHON_WS, SOPHON_BRIDGE, SOPHON_VOICE, SR_IN, SR_OUT, MAX_CONCURRENT_INTERVIEWS
from .recorder import Recorder

sys.path.insert(0, str(PROJ / "third_party" / "sophon-realtime" / "live"))
from sophon_live.adapters import VllmOmniAdapter  # noqa: E402

log = logging.getLogger("interview")
ACTIVE: dict = {}                       # user_id -> InterviewSession
TEXT_SEM = asyncio.Semaphore(2)         # text-model calls share the voice engine: keep them few
# after >=1.5 s of speech, reply only after a >=1.0 s pause. While the engine turn model keeps judging the participant not
# finished, it replies anyway after turn_fallback_s of silence: longer after a question (time to think; a brief sound is
# probably the start of an answer), the engine default after a statement (a brief "对的" there means go on). Set per reply.
FALLBACK_QUESTION, FALLBACK_STATEMENT = 5.0, 2.0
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


TURN_TAKING = {"min_release_s": 1.0, "min_release_after_s": 1.5, "turn_fallback_s": FALLBACK_QUESTION}
FAREWELL_RE = re.compile("再见|保重|祝你|拜拜")      # an explicit goodbye
ECHO_RE = re.compile("你(刚才|刚刚)?(说|提到|讲)")    # a reply that restates the participant
FILLERS = set("嗯啊哦呃额唔噢哎诶欸呀哈")      # not counted as content when deciding whether the participant really answered
REPLY_MAX_TOKENS = 320                  # the engine caps each spoken reply at 120 tokens unless told otherwise (cut replies mid-sentence)
CLIENT_REASON = {"completed": "completed", "safety_stop": "safety", "participant_exit": "exit"}


def resample(x, sr_from, sr_to):
    if sr_from == sr_to or x.size == 0: return x
    n = int(len(x) * sr_to / sr_from)
    return np.interp(np.arange(n) * sr_from / sr_to, np.arange(len(x)), x).astype(np.float32)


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
        self.resume_item = self.iv["current_item"] if self.resumed else None
        self.asked = (self.resume_item - 1) if self.resumed else 1   # last item the interviewer asked
        self.answered = False                   # participant spoke since `asked` was asked
        self.points_left = list(script.ITEM[3]["points"]) if self.asked < 3 else []
        self.concern = None
        self.epoch = 0; self.play_cursor = 0.0
        self.resp = {}; self.order = []         # rid: {"t0", "audio": [f32], "text", "done", "scripted"}
        self.expect_scripted = []               # texts of pending say() calls, matched to the next new responses
        self.ignore_rids = set()
        self.pbuf = []; self.pbuf_t0 = 0.0      # participant audio since the interviewer last started talking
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
        self.recent_i = []                      # the last few interviewer replies as heard (echo check)
        self.p_chars = 0                        # content characters the participant said since the interviewer last replied
        self.p_last_end = 0.0                   # recording time the last transcribed participant speech ended
        self.p_unchecked = 0                    # participant segments not yet through the risk check
        self.closing = False                    # the goodbye is under way: the engine hears nothing more
        self.end_sent = False                   # the browser has already been told the interview is complete

    # ---------- lifecycle ----------
    async def run(self):
        if len(ACTIVE) >= MAX_CONCURRENT_INTERVIEWS:
            await self._send({"t": "busy"}); return
        if self.user["id"] in ACTIVE:
            await self._send({"t": "duplicate"}); return
        ACTIVE[self.user["id"]] = self
        now = time.time(); start_item = self.resume_item or 1
        self.sid = db.run("INSERT INTO sessions(interview_id, started_at, start_item, client) VALUES(?,?,?,?)",
                          (self.ivid, now, start_item, self.ws.headers.get("user-agent", "")[:200]))
        rec_dir = REC_DIR / ("interview_%04d" % self.ivid) / ("session_%04d" % self.sid)
        db.run("UPDATE sessions SET rec_dir=? WHERE id=?", (str(rec_dir), self.sid))
        db.run("UPDATE interviews SET status=?, started_at=COALESCE(started_at,?), updated_at=? WHERE id=?", ("in_progress", now, now, self.ivid))
        self.rec = Recorder(str(rec_dir))
        self.ad = VllmOmniAdapter(SOPHON_WS, SOPHON_BRIDGE)
        try:
            await self.ad.start(instructions=self._instructions(), voice=SOPHON_VOICE, lang="zh", tools=[], history=[])
            self.ad.cfg["extra_body"].update(TURN_TAKING)
            await self.ad.ws.send(json.dumps({"type": "session.update", "session": {"max_response_output_tokens": REPLY_MAX_TOKENS,
                                                                                  "extra_body": self.ad.cfg["extra_body"]}}))
        except Exception:
            log.exception("engine start failed"); await self._finish("server_error", client_reason="error"); return
        await self._send({"t": "ready", "item": start_item, "total": script.N_ITEMS, "resumed": self.resumed})
        self.rec.event("session_start", item=start_item, resumed=self.resumed)
        tasks = [asyncio.create_task(self._browser_loop()), asyncio.create_task(self._engine_loop())]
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
        if self.asked <= 1: return 2 if self.answered else 1
        return min(script.N_ITEMS, self.asked + 1) if self.answered else self.asked

    async def _finish(self, reason, client_reason=None):
        if self.finished: return
        self.finished = True; self.end_reason = reason
        ACTIVE.pop(self.user["id"], None)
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
        if reason == "completed": status, cur = "completed", script.N_ITEMS
        elif reason == "safety_stop": status, cur = "stopped_safety", self.asked
        else: status, cur = "in_progress", self._resume_pointer()
        db.run("UPDATE sessions SET ended_at=?, end_reason=?, end_item=?, duration_s=? WHERE id=?", (now, reason, self.asked, dur, self.sid))
        db.run("UPDATE interviews SET status=?, current_item=?, summary=?, preferred_name=?, updated_at=? WHERE id=?",
               (status, cur, self.summary, self.name, now, self.ivid))
        if status == "completed": db.run("UPDATE interviews SET completed_at=? WHERE id=?", (now, self.ivid))
        log.info("session %s finished: %s (item %s)", self.sid, reason, self.asked)
        if not self.end_sent: await self._send({"t": "end", "reason": client_reason or CLIENT_REASON.get(reason, "error")})
        try: await self.ws.close()
        except Exception: pass
        self.closed_evt.set()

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
                b = m["bytes"]
                if len(b) % 2: b = b[:-1]
                self.rec.participant(b)
                f32 = np.frombuffer(b, "<i2").astype(np.float32) / 32768
                if not self.pbuf: self.pbuf_t0 = self.rec.now() - len(f32) / SR_IN
                self.pbuf.append(f32)
                if self.stopping or self.closing:
                    await self.ad.send_audio(np.zeros_like(f32)); continue
                out, interrupt = self.gate.feed(f32, self._interviewer_has_floor())
                if interrupt: await self._interrupt()
                for a in out: await self.ad.send_audio(a)
            elif m.get("text"):
                d = json.loads(m["text"])
                if d.get("t") == "end" and not self.stopping:
                    self.rec.event("participant_exit"); self.end_reason = "participant_exit"; return

    # ---------- engine ----------
    async def _engine_loop(self):
        while True:
            e = await self.ad.q.get(); t = e["t"]; rid = e.get("rid")
            if t == "audio":
                if rid in self.ignore_rids: continue
                r = self.resp.get(rid) or self._new_response(rid)
                if not r["audio"]: await self._send({"t": "speaking", "on": True})
                start = max(self.play_cursor, self.rec.now() + 0.12)
                x = e["pcm"] if e["sr"] == SR_OUT else resample(e["pcm"], e["sr"], SR_OUT)
                self.rec.interviewer(x, start); self.play_cursor = start + len(x) / SR_OUT
                r["audio"].append(x); r["end"] = self.play_cursor
                try: await self.ws.send_bytes(struct.pack("<I", self.epoch) + (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
                except Exception: pass
            elif t == "text":                         # text alone opens no turn: the engine streams speculative drafts during pauses
                if rid in self.ignore_rids: continue
                if rid in self.resp: self.resp[rid]["text"] += e["delta"]
                else:
                    self.pending_text[rid] = self.pending_text.get(rid, "") + e["delta"]
                    self.pending_t.setdefault(rid, time.monotonic())
            elif t == "done":
                r = self.resp.get(rid); self.pending_text.pop(rid, None); self.pending_t.pop(rid, None)
                if r and not r["done"]:
                    r["done"] = True
                    if r["scripted"] is None and self.asked >= script.N_ITEMS and not self.stopping:
                        if _question(r["text"], True): self.closing = False         # it asks something after all: listen again
                        else: r["gb"] = asyncio.create_task(self._goodbye_check(r))   # likely the goodbye: know it before it has played
                    self._bg(self._after_reply(rid)); self._set_fallback(r["text"])
            elif t == "cancel":                       # participant talked over the interviewer
                self.epoch += 1; cut = self.rec.now()
                self.rec.cut_interviewer(cut); self.play_cursor = cut; self.rec.event("barge_in")
                for r in self.resp.values():
                    if r.get("end", 0) > cut: r["cut_at"] = cut
                await self._send({"t": "flush", "e": self.epoch})
            elif t == "error":
                log.warning("engine error: %s", e.get("message"))
                if "connection closed" in (e.get("message") or ""):
                    self.end_reason = "server_error"; return

    def _new_response(self, rid):
        self.pending_t.pop(rid, None)
        r = {"t0": max(self.play_cursor, self.rec.now() + 0.12), "audio": [], "text": self.pending_text.pop(rid, ""), "done": False,
             "scripted": self.expect_scripted.pop(0) if self.expect_scripted else None}
        self.resp[rid] = r; self.order.append(rid)
        self._close_participant_segment()
        if r["scripted"] is None and self.asked >= script.N_ITEMS and not self.stopping:
            self.closing = True       # after the last question every reply is meant to be the goodbye: a 再见 said over it must not cut it
        return r

    def _set_fallback(self, text):
        """How long to wait in silence when the participant seems unfinished depends on what the interviewer just said."""
        v = FALLBACK_QUESTION if _asks(text) else FALLBACK_STATEMENT
        if self.ad.cfg["extra_body"].get("turn_fallback_s") != v:
            self.ad.cfg["extra_body"]["turn_fallback_s"] = v; self._bg(self._push_guidance())

    def _interviewer_has_floor(self):
        """Interviewer speech is still playing in the browser, or a reply has started arriving and its audio is about to."""
        if self.play_cursor - self.rec.now() > 0.05: return True
        t = time.monotonic()
        return any(t - t0 < 1.8 for t0 in self.pending_t.values())

    async def _interrupt(self):
        """The participant clearly started talking over the interviewer. The engine voids the rest of that reply at this
        same moment (it later continues it from the point heard, or answers anew), so stop playback now: otherwise the
        participant hears the voided audio and then the same words again."""
        self.epoch += 1; cut = self.rec.now()
        self.rec.cut_interviewer(cut); self.play_cursor = cut; self.rec.event("barge_in")
        await self._send({"t": "flush", "e": self.epoch})
        for rid, r in list(self.resp.items()):
            if r["done"] and r.get("end", 0) <= cut: continue
            r["cut_at"] = cut; self.ignore_rids.add(rid)
            if not r["done"]:                     # nothing more of it will be played: log what was heard now
                r["done"] = True; self._bg(self._after_reply(rid))

    async def _say(self, text):
        self.expect_scripted.append(text)
        ok = await self.ad.say(text)
        if not ok:
            self.expect_scripted.remove(text); log.warning("say failed")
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
        self.answered = True
        self.p_chars += sum(1 for ch in text if ch.isalnum() and ch not in FILLERS)
        await self._safety(text, t0 + off)
        return text, item

    async def _after_reply(self, rid):
        r = self.resp[rid]; pre = "gb" in r
        while self.rec.now() < r.get("end", 0) and "cut_at" not in r and not self.finished:   # until played out or cut off
            if pre and self.closing and r.get("end", 0) - self.rec.now() < 1.0:   # risk-check what was said over the
                pre = False; self._close_participant_segment()                    # goodbye while its last second plays
            await asyncio.sleep(0.1)
        await self._send({"t": "speaking", "on": False})
        if "gb" in r and await r["gb"] and "cut_at" not in r and not self.stopping:   # the goodbye has played out
            r["closing_reply"] = True; await self._end_early()
        audio = np.concatenate(r["audio"]) if r["audio"] else np.zeros(0, np.float32)
        if "cut_at" in r: audio = audio[: max(0, int((r["cut_at"] - r["t0"]) * SR_OUT))]
        if r["scripted"] and "cut_at" not in r: text = r["scripted"]
        elif audio.size: text = await asr.transcribe(resample(audio, SR_OUT, SR_IN))
        else: text = r["text"]
        if r["scripted"] is None: self.recent_i = self.recent_i[-2:] + [text or ""]
        if r["scripted"] is None and not self.stopping:      # which outline item did the participant actually hear?
            await self._track(r, text)
        db.run("INSERT INTO turns(session_id,speaker,t_start,t_end,text,item,scripted,created_at) VALUES(?,?,?,?,?,?,?,?)",
               (self.sid, "interviewer", round(r["t0"], 2), round(r.get("end", r["t0"]), 2), text, r.get("item", self.asked), int(bool(r["scripted"])), time.time()))
        self.rec.event("interviewer_turn", text=text, item=r.get("item"), scripted=bool(r["scripted"]))
        if self.stopping and r["scripted"] == script.CRISIS:
            await asyncio.sleep(1.0); await self._finish("safety_stop"); return
        if r.get("closing_reply") and not self.stopping:
            await self._end_early()
            if not self.stopping: await self._finish("completed")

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
            self.asked = item; self.answered = self.p_last_end > r.get("cut_at", r.get("end", r["t0"])); r["item"] = item; self.no_q = 0; self.same_q = 1
            if item == 3 and not self.points_left: self.points_left = list(script.ITEM[3]["points"])
            db.run("UPDATE interviews SET current_item=?, updated_at=? WHERE id=?", (item, time.time(), self.ivid))
            await self._send({"t": "progress", "item": item, "total": script.N_ITEMS})
            self.rec.event("item_asked", item=item)
            if item == script.N_ITEMS and FAREWELL_RE.search(heard) and not _question(heard, True):   # said goodbye already, asked nothing
                r["closing_reply"] = True
        else:
            r["item"] = self.asked
            if said >= 4:                       # waiting through silence or a brief sound is not stalling: only replies to an answer count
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
            stalled = self.no_q >= 2 or self.same_q >= 4
            g = script.guidance(self.asked, None if stalled else (self.points_left if self.asked == 3 else None), stalled)
        if self._echoing(): g += script.NL + script.ECHO_NOTE
        if self.concern: g = script.CONCERN_NOTE.format(reason=self.concern) + "\n" + g
        return g

    def _echoing(self):
        """Two of the last three replies restated the participant or opened with their name: the voice model copies its own
        recent pattern (and long restatements are read out flat), so tell it explicitly to stop."""
        return sum(1 for t in self.recent_i if ECHO_RE.search(t[:24]) or (self.name and t.startswith(self.name))) >= 2

    def _instructions(self):
        return script.system_prompt(self.summary, self.name) + "\n\n" + self._guidance()

    async def _push_guidance(self):
        if self.finished: return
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
        rows = db.q("SELECT speaker, text FROM turns WHERE session_id=? ORDER BY id DESC LIMIT 5", (self.sid,))[::-1][:-1]
        ctx = "\n".join(("访谈员：" if x["speaker"] == "interviewer" else "参与者：") + (x["text"] or "") for x in rows)
        async with TEXT_SEM:
            out = await llm.chat_json(script.SAFETY_SYS, "上下文：\n" + (ctx or "（无）") + "\n\n参与者最新一句话：" + text, max_tokens=120)
        if isinstance(out, dict) and out.get("level") in ("none", "moderate", "high"):
            level, cat, reason = out["level"], out.get("category", "none"), out.get("reason", "")
        else:                                   # text model unavailable: fall back to the phrase list
            hit = any(re.search(p, text) for p in script.HIGH_RISK_PATTERNS)
            level, cat, reason = ("high", "suicide", "关键词匹配（风险评估模型不可用）") if hit else ("none", "none", "")
        if level == "none":
            self.concern = None; return
        action = "interview_stopped" if level == "high" else "flagged_continue"
        iid = db.run("INSERT INTO incidents(interview_id,session_id,created_at,level,category,reason,trigger_text,t_offset,action) VALUES(?,?,?,?,?,?,?,?,?)",
                     (self.ivid, self.sid, time.time(), level, cat, reason, text, round(t_off, 2), action))
        self.rec.event("risk", level=level, category=cat, reason=reason, incident=iid)
        if level == "high":
            self.safety_hit = True; self.end_reason = "safety_stop"
            asyncio.create_task(mailer.send_alert(iid))
            await self._safety_stop()
        else:
            self.concern = reason or "过去的或被动的消极念头"
            if db.get_setting("alert_on_moderate", False): asyncio.create_task(mailer.send_alert(iid))

    async def _safety_stop(self):
        self.stopping = True
        self.ignore_rids.update(rid for rid, r in self.resp.items() if not r["done"])
        self.epoch += 1; cut = self.rec.now(); self.rec.cut_interviewer(cut); self.play_cursor = cut
        await self._send({"t": "flush", "e": self.epoch})
        await self._send({"t": "end", "reason": "safety", "speaking": True})   # browser shows the support page; audio keeps playing
        if not await self._say(script.CRISIS):
            await self._finish("safety_stop"); return

        async def guard():                       # never leave the session open if the crisis line does not arrive
            await asyncio.sleep(45)
            if not self.finished: await self._finish("safety_stop")
        self.guard_task = asyncio.create_task(guard())
