# Full-duplex voice interview platform (gender identity experiences study)

Everything for this project lives in `/SMIIPdata3/lh449/full_duoplex`. Run `source env.sh` first in any shell:
it keeps every cache, temp file and download inside this folder.

## Day-to-day operation

    bash app/ops/platform.sh status            # engine (Sophon, GPU 7) + web app
    bash app/ops/platform.sh start             # start the engine (about 3-5 min) and then the web app
    bash app/ops/platform.sh restart app       # restart only the web app (ends running interviews, empties the waiting line; progress is kept)
    bash app/ops/platform.sh restart engine    # restart the engine; the web app is stopped first and started again afterwards
                                               # (it uses GPU 7 through the engine MPS server, which does not shut down while it is attached)
    bash app/ops/platform.sh stop              # stop both (frees GPU 7)

The web app listens on 127.0.0.1:18100 only. From your own computer:

    ssh -N -L 18100:127.0.0.1:18100 lh449@10.200.14.17      # then open http://localhost:18100

Participants on other machines or phones need network access + HTTPS (browsers only allow the microphone on
https:// or localhost). That decision is still open.

Driver note (2026-12-06): on 2026-12-04 the server's NVIDIA libraries were upgraded to 580.196.07 while the loaded kernel
driver is still 580.178.04, so until the server is rebooted `nvidia-smi` and NVML fail ("Driver/library version mismatch").
CUDA itself still works. Because of this the GPU line of `platform.sh status` is missing and `tools/gpu_guard.py` cannot
see the GPUs (it logs an error each minute and changes nothing). vLLM finds the GPU through NVML, so the engine could not
start; `third_party/sophon-realtime/flash/plugin/sophon_realtime/nvml_fallback.py` (registered as `vllm.platform_plugins`
and `vllm_omni.platform_plugins` in `plugin/pyproject.toml` and in the installed `sophon_realtime_flash-1.6.3.dist-info`)
lets it start on CUDA without NVML. It does nothing once NVML works again.
Update: the server was rebooted on 2026-12-06 (04:35); the kernel driver is now 580.196.07 too, so `nvidia-smi` and NVML
work again and the fallback is idle. It stays registered in case the libraries are upgraded again before a reboot.

## Accounts

    PY=third_party/sophon-realtime/flash/.venv/bin/python
    $PY app/ops/manage.py create-admin <name>      # asks for the password (hidden input)
    $PY app/ops/manage.py set-password <name>
    $PY app/ops/manage.py list

Participant accounts are created in the admin page (Participants > New). Generated passwords are shown once.
Test accounts (test_admin, test_p1 ... test_p4) were created for testing; their passwords are in
`data/db/test_accounts.txt`. Deactivate or ignore them before the study starts.

## Where things are

| Path | What |
|---|---|
| `app/server/` | FastAPI backend: `interview.py` (live session), `waitlist.py` (waiting line), `risk.py` (risk screening rules), `script.py` (outline, persona, safety prompts, hotlines, scripted texts, fixed lines), `lines.py` (clips of the fixed lines), `turnq.py` (the turn question of the engine, asked by the app), `db.py`, `auth.py`, `recorder.py`, `mailer.py`, `export.py` |
| `app/web/` | Participant and admin pages (plain HTML/CSS/JS) |
| `app/ops/` | `platform.sh` (start/stop), `manage.py` (accounts) |
| `app/tests/` | `e2e_ws.py` (simulated participant over the live socket), `e2e_overlap.py`, `e2e_noise.py`, `e2e_ending.py`, `e2e_queue.py`, `unit_waitlist.py`, `e2e_resume.py` (leaving a resumed interview keeps its saved part), `unit_progress.py` (offline: saved progress and session parts for normal, resumed and safety-stopped sessions), `unit_followup.py` (offline: follow-up limit on the reported part-3 case, the context shown to the voice model, tracking a reply before it plays and again after a cut or when less of it was spoken than generated, the closing item, the playout cushion), `unit_risk.py` (offline: risk phrases, fail-safe rules, what a risk does to the interview), `live_risk_model.py` (risk prompt on the real text model, no interview), `unit_short.py` (offline: short answers such as 对 / 没问题, short words the engine did not hear, the repeat check, the engine ban list and which reply is a scripted line), `unit_gate.py` (offline, real Silero and recorded clips: short words are always followed, rescore tells 对 from noise bursts), `unit_engine_update.py` (offline, engine plugin: turn-taking changes apply at once, bridge `/said`), `unit_floor.py` (offline: where a cut reply fades out, requests for time, the turn question against the plugin, the turn-taking values, 嗯，你说 and the floor held after it, the silence clock and the 60 s pause, which lines end the turn of the participant), `e2e_floor.py` (live: the silence ladder and the pause, 嗯，你说 and the fade after a brief interruption, a request for time, the continuer and the 20 s reply; clips from `eval/make_floor_clips.py`), `e2e_http.py`, `show_interview.py` |
| `data/db/platform.sqlite3` | Accounts, interviews, sessions, turns (transcripts), incidents, settings, audit log |
| `data/recordings/interview_XXXX/session_YYYY/` | `participant.wav` (16 kHz), `interviewer.wav` (24 kHz), `mix_stereo.wav` (L participant / R interviewer), `events.jsonl` |
| `data/exports/` | Zip files produced by the admin export button |
| `models/` | Sophon-Realtime-32B-Flash-4bit, Qwen3-ASR-0.6B-hf, Sage-Interaction (evaluated, not used) |
| `eval/REPORT.md` | Sage vs Sophon evaluation |
| `logs/` | `app.log` (backend), `app.out` (web server), engine logs, `gpu_guard.log` |

## How an interview runs

1. Item 1 (introduction and consent reminder) is spoken verbatim; the other 12 items follow the outline order (13 in all; `script.OUTLINE`, `N_ITEMS`).
2. The voice model gets a hidden per-turn guide (which item to ask next). A text call classifies which item each reply
   asked, from the words the reply was generated with, as soon as it is generated (not after it has played and been
   transcribed), so the guide for the next reply is ready before the participant can answer. If the participant cuts the
   reply off, it is classified again from the part that was heard (also when it was cut before it had been generated in
   full, `_heard_part`), and when the transcript of what played is clearly shorter than the generated text
   (`spoke_less`: the voice stopped early, see Talker segments). Progress is stored per participant so an interrupted
   interview resumes at that item.
3. Every participant utterance is transcribed (Qwen3-ASR) and checked for risk:
   high = the interview stops at once, the participant sees support hotlines, an incident is logged and alert
   emails are sent; moderate = logged, the interviewer is told to be gentle, nothing extra is shown to the participant.
   Safety first (`risk.py`): any current wish not to live counts as high, even passive or said lightly, and so do
   farewell-type hints; moderate is only for thoughts clearly in the past, ongoing abuse without immediate danger, or
   despair that does not touch on life and death. Clear phrases (没什么活头, 不想活了, 想死 ...) stop at once without
   waiting for the text model, which cannot overrule them; suicide or self-harm the model rates moderate counts as high
   unless the words place it in the past; if the model fails or takes over 12 s, any sensitive word stops the interview.
   An interview stopped for safety stays locked until an admin re-opens it (admin page, interview detail).
   The recognizer loads in the background for about 25 s after an app restart; speech that arrives meanwhile waits for it
   (app/server/asr.py, LOAD_WAIT_S) instead of going untranscribed and unchecked. If it fails to load, logs/app.log says so.
4. Both voices are recorded continuously; transcripts are automatic and may contain recognition errors.
5. Ending: the last item (13, 补充与反馈) names two or three topics in one sentence and then asks one closing question:
   anything to add, anything to say to others with similar experiences, or feedback on the interview. Until 2026-12-06 these
   were two items (13 additions, 14 feedback), which participants heard as being asked the same thing twice; interviews saved
   then may show item 14, and one stopped there resumes at item 13. The next reply is a goodbye of at most two sentences, with no invitation to later contact (each participant
   takes part once). From the moment a reply after the last item begins, the voice model no longer hears the microphone, so a 再见
   said over the goodbye neither cuts it nor gets a second goodbye (if that reply asks something after all, listening resumes).
   A text call confirms it is a goodbye; when it has played, the interview is stored as completed and the browser is told at
   once (it shows the end page after its own
   playback) and saving finishes afterwards. Anything said over the goodbye is risk-checked first, so a safety stop still
   shows the support page. Test: `app/tests/e2e_ending.py --user test_p5` (resumes that test account at the closing item, answers it within 1 s, says 再见 over the goodbye).

## Waiting line (one interview at a time)

The voice engine serves one conversation smoothly, so one interview runs at a time (`MAX_CONCURRENT_INTERVIEWS = 1`,
config.py). The rest is in `app/server/waitlist.py`:

* A participant who presses 开始访谈 while the slot is taken (or while others are already waiting) gets the waiting page: how
  many people are ahead, an estimated wait, and a live indicator. It changes the moment the line moves and refreshes at least
  every 10 s (websocket `/ws/queue`). The page before the interview already says when one is running and how many wait.
* The microphone is off while waiting. When the slot frees, the first in line hears a chime, the tab title blinks and, if they
  allowed it on the waiting page, the browser shows a notification. They have 2 minutes (`CALL_HOLD_S`) to press 开始访谈;
  otherwise the slot passes to the next person and their page offers 重新排队 (at the back). Interview progress is unaffected.
* If an interview connection drops (network, closed tab, engine error; not when the participant presses 结束访谈), the slot is
  held for that participant for 2 minutes (`RECONNECT_HOLD_S`) so they can re-enter and continue; then it passes on.
* A waiting page that is closed, reloaded or in the background keeps its place for 10 minutes (`AWAY_KEEP_S`); reloading goes
  straight back to the waiting page. 退出排队 gives the place up.
* Estimate: a full interview (all 13 parts) is assumed to take 30 minutes (`FULL_INTERVIEW_S`), spread evenly over the parts. The
  running interview counts the parts it has left (and what is left of the current one), each person ahead the parts they
  still have to do (resumed interviews fewer), plus 30 s per changeover (`CHANGEOVER_S`). Shown as 约 N 分钟, rounded to the
  minute under 10 minutes, to 5 minutes up to 90 minutes, and in half hours above that. Adjust `FULL_INTERVIEW_S` once real interview durations are known.
* The admin overview shows the running interview and how many are waiting.
* The line lives in memory: `platform.sh restart app` empties it, and open waiting pages rejoin by themselves in the order they
  reconnect. Before restarting, `ss -tn state established "( sport = :18100 )"` should show no connections (waiting pages
  count as connections).
* Tests: `app/tests/unit_waitlist.py` (offline with a simulated clock: order, estimates, both holds, the 10-minute expiry) and
  `app/tests/e2e_queue.py` (live: three test accounts with real interviews, about 5 minutes; puts the accounts back afterwards).

## Tuning knobs (app/server/interview.py)

* `TURN_TAKING`, `FALLBACK_OFF`, `FALLBACK_STATEMENT`, `BRIEF_SPEECH_S`, `MID_ANSWER_REPLY_S` - when the interviewer replies after
  a pause: after 1.5 s of speech it waits for a 1.0 s pause, and the voice model judges whether the participant has finished.
  When it judges them not finished (thinking, mid-sentence) the engine does not reply on its own (`FALLBACK_OFF`); the silence
  clock below takes over. Exceptions: after a plain statement, a brief answer (under `BRIEF_SPEECH_S`, 1.5 s, e.g. 对的) gets a
  reply after 2 s (`FALLBACK_STATEMENT`); after the 10 s continuer (嗯，你接着说) the engine replies to the open answer at
  `MID_ANSWER_REPLY_S` (20 s of silence). Before 2026-12-06 it replied anyway 5 s after a question, which cut people off while
  they were thinking. The values are sent whenever they change (`_turn_values`, `_sync_turn`) and the engine applies a change at
  once (`runtime_config_for_update` in `plugin/sophon_realtime/duplex.py`; until 2026-12-06 one turn late).
* Interruptions (`recorder.FADE_S`, `fade_end`; `interview.js` `flush`, `fadeEnd`; `ACK_WITHIN_S`, `HOLD_S`; `turnq.py`) - a reply
  cut off by the participant fades out over about 0.2 s, ending at the next quiet moment between words (0.1-0.4 s after the cut),
  in the browser and in the recording alike, instead of stopping mid-syllable. If the interruption was brief (over within
  `ACK_WITHIN_S`, 1.3 s, of the cut) and the turn question says they had not finished (`turnq.py` asks the engine model the same
  question as the plugin does), the interviewer says 嗯，你说 / 好，你说 / 嗯，你先说 and holds the floor for them: the engine keeps
  any reply to the fragment (`min_release_s` = `HOLD_S`) until they speak again. After a longer interruption it says nothing and
  listens. Live test: `app/tests/e2e_floor.py` part B. The browser and the server pick the same point (`tmp/sim/fade_parity.py`
  prints a node program that compares them on real interviewer speech: 40 of 40 identical).
* Thinking time and silence (`SILENCE_STEPS`, `WAIT_RE`, `_silence_loop`, `_pause_for_silence`) - the silence clock counts the
  silence of the participant after an interviewer reply; anything they say restarts it, the fixed lines do not. No answer yet:
  10 s 不着急，可以慢慢想; 30 s 如果这个问题不好回答，我可以换个说法再问，跟我说一声就行; 50 s 你还在吗？能听到的话，随便说一句就好;
  after 60 s 看起来你现在可能不太方便，我们先暂停在这里…, then the interview pauses like a participant leaving (progress kept, the
  same question next time; end reason `silence_pause`, admin label 长时间无回应，已暂停). Stopped in the middle of an answer: at
  10 s a continuer (嗯，你接着说 / 不着急，慢慢说), then the engine replies at 20 s, with no further check-ins. A request for time
  at the end of what they said (让我想想, 等一下, 我想一想吧; `wait_request`) gets 好，不着急，你慢慢想 once per question and no
  10 s check-in. The same holds after the opening and the resume message. The lines never count as follow-ups and never move
  the outline on: the interviewer never skips a question on its own. Live test: `app/tests/e2e_floor.py` parts A, C, D.
* Fixed lines (`script.ACK_LINES` ... `script.ALL_LINES`, `app/server/lines.py`, `_play_line`) - the lines above play from clips
  made in the session voice through the say path of the engine; each take is checked by the recognizer and kept only if it heard
  the exact words (up to 4 takes). They are stored in `data/lines/<voice>/` and made in the background at app start when missing.
  A say takes 0.5-1.2 s to start (`tmp/sim/say_latency_probe.py`), plus `SAY_GAP` 0.6 s while the participant has the floor; a
  clip starts at once. 嗯，你说 and 嗯，你接着说 are said inside the turn of the participant: the engine goes on listening to the
  same turn and the model is not shown them. The other lines are turns of their own: the app tells the engine that the line
  answered what was said before it (bridge `/said`, plugin `_bridge_said`, the same as after a say) and shows the model their
  words, then the line. Without that the engine answered a 让我想想 a second time in its next reply (不着急，你慢慢想。那我们…).
* `app/server/bargein.py` - what reaches the voice model from the microphone. Every 32 ms is scored by the Silero speech detector
  (`silero_vad.onnx`, CPU) and by level. While the interviewer is talking, sound counts as an interruption only after `SUSTAIN_MS`
  (600 ms) of detected speech above a level threshold that follows the background but never exceeds `MAX_THR` (`P_SPEECH`,
  `MIN_RMS`, `K_NOISE`, `MAX_THR`); shorter sounds (嗯, coughs) and non-speech
  noise (rustling, friction, knocks) are dropped and the interviewer keeps talking. A real interruption stops playback at once:
  the engine discards the rest of the reply, so playback must stop at the same moment (otherwise the participant hears the
  discarded words and then the same words again). When the interviewer is not talking, audio passes unchanged from a chunk
  scored `P_OPEN` (0.6) until the score stays under `P_KEEP` for `HANG_MS`; everything else is turned down by `MUTE_GAIN`
  (30 dB) so noise neither starts nor holds a turn open. Short words it turns down are not lost: it reports what may be speech
  (`audible`) and keeps `HISTORY` frames for `rescore`, and the interview passes such a word on (see Short answers). Replays of real sessions: `tmp/sim/gate_ab.py`; live test with
  recorded background noise: `app/tests/e2e_noise.py`. Counts per session are written to
  events.jsonl as the `gate` event. Limitation: other people talking near the microphone is speech too and cannot be told apart
  from the participant; ask participants to use a quiet room or a headset.
* What the voice model is shown (`_context`, `asked_part`, `CONFIRM_RE`, `HIST_EXCHANGES`; engine `client_history`) - the
  model copies the form of its own past turns far more than it follows instructions: shown its replies word for word, one
  restatement ending in 对吗？ became the pattern of nearly every later reply, and a guide at the top of the prompt lost against
  the flow of the conversation. So the app, not the engine, supplies the conversation as text: the participant turns as
  transcribed and each interviewer turn as only what it asked (an acknowledgement or restatement before the question is left
  out; a turn that only asked to confirm a restatement is left out with the short 对 that answered it), the last
  `HIST_EXCHANGES` (8) exchanges, and the per-turn guide last, right before the answer it is about. The engine shows nothing
  else of the session when the app sets `extra_body.client_history` (`plan_append` in `plugin/sophon_realtime/duplex.py`);
  the participant audio of the current turn is still heard as sound. Replays of a real session (`tmp/sim/restate_ab.py`):
  restate-and-confirm replies 100% with the old context, 20% with this one; moved on when told to 40% before, 80-90% now.
* Playout cushion (`PLAYOUT_DELAY_S` in config.py, 0.3 s) - the engine sends a reply in chunks (first 2 frames of 80 ms, then
  4, 8, 12, 16, 25), and a chunk often arrives a little after the one before it has finished playing, which was heard as a short
  break right after the interviewer starts to speak. Playback of a reply (and playback after any such gap) now starts 0.3 s
  after its first chunk arrives, on the server recording timeline and in the browser alike (`interview.js`, `S.delay`, sent
  in the ready message). Sessions 60-87: 89% of replies had at least one break; replayed on their recorded chunk timing, a
  0.3 s cushion leaves 13%; live after the change (sessions 88-89) 0 of 22 replies. Cost: a reply starts about 0.2 s later.
  Note: exact-zero stretches of 20-100 ms in interviewer.pcm are not breaks: the voice has stretches of sample value 0 or 1
  between words, which the app stores as 0 (`tmp/sim/chunk_quiet_probe.py`); count breaks with the `stalls` field. Breaks per reply are written to events.jsonl (`interviewer_turn`: `stalls`, `stall_ms`);
  per-session report: `tmp/sim/turn_report.py SESSION_DIR`; engine chunk timing: `tmp/sim/chunk_timing_probe.py`.
* `MAX_FOLLOWUPS` - 2: follow-up questions on one outline item before the guidance says move on (part 3 follows up only on
  sub-points not yet covered). If the voice model asks about the same item again anyway, the next guidance says it must ask
  the next item now. Every guidance change is written to events.jsonl (`guidance` event) for later checks.
* Short answers (`SHORT_END_S`, `SHORT_MAX_S`, `NUDGE_FALLBACK_S`) - the voice model often takes a lone 对 or
  没问题 for a back-channel and waited for the fallback above (up to 5 s). The app now finds the end of each utterance itself
  (a `SHORT_END_S` 0.45 s pause; utterances up to `SHORT_MAX_S` 2.5 s), transcribes the short ones, and if they hold a real
  word (not only 嗯 / 啊) sets the engine fallback to `NUDGE_FALLBACK_S` (0.2 s) for that turn, so the turn ends at once (nothing is
  added to the prompt). Some short words never reach the engine: said over the interviewer they are held back by `bargein.py`,
  and a word as short as 对 (0.4 s) is often turned down as noise, because Silero scores it 0.3-0.8 depending on where it falls
  on the 32 ms grid (only 4 of 16 positions reach `P_OPEN`; sometimes only its end passes, under the 250 ms the engine needs).
  Whether the engine heard a word is taken from the engine itself (`input_audio_buffer.speech_started` / `speech_stopped`,
  forwarded by `third_party/sophon-realtime/live/sophon_live/adapters.py` as `{"t": "speech"}`). A short word it did not hear is
  sent to it again (then the fallback as above) if both judges agree it was a word: the transcript has words, and Silero, scored
  again over the whole sound from the state before it at 8 grid positions (`bargein.rescore`, gate `HISTORY`), rates it `P_SHORT`
  (0.3) or more. Each alone fails on very short sounds: in recorded noise the recognizer took two knocks for 好 (rescored 0.07 and
  0.00), while 对 rescores 0.55-0.87. Said over the interviewer it is sent once the line has finished and only if said in its last
  `HELD_END_S` (2 s), scripted lines included; earlier it stays a back-channel. Written to events.jsonl as the `short_answer` event
  (`engine_heard`, and `speech` = the rescore when it did not). Live tests: `tmp/sim/short_e2e.py`, `tmp/sim/dui_e2e.py` (对 at every
  grid position); replays of recordings: `tmp/sim/unheard_replay.py` (what would be passed on), `tmp/sim/rescore_live_check.py`.
* No repeated turns (`AVOID_LEN`, `AVOID_MAX`) - after every free reply the app sends the engine the
  8-character stretches of its last two free replies (`extra_body.avoid`, at most 100); the engine
  (`plugin/sophon_realtime/duplex.py`) turns them into token ids and bans them for the next free reply (vLLM bad words), so
  the interviewer does not simply say the same summary or question again. The ban works on tokens and the model can now and
  then spell the same words with other tokens, so a near-repeat is still possible; if a reply resembles one of the previous
  two (character-bigram overlap 0.5 or more), the item counts as stalled and the next guidance says to move on. Checks:
  `tmp/sim/ban_chat_test.py` (the ban on the plain chat path), `tmp/sim/ban_check.py SESSION` (shared stretches in a session).
* Scripted lines (opening, resume message, crisis message; engine `SAY_GAP`, app `SCRIPT_MATCH_CHARS`) - the app
  queues them in the engine (`say`), which speaks them word for word. If the participant is talking when one is queued (e.g.
  says 你好 as the page opens), the line is spoken after `SAY_GAP` (0.6 s) of silence as the answer to what they said, and no
  model reply can start while a line is queued, so the participant never gets a free reply first and the line after it. The
  app tells which reply is the scripted line by its words (the first `SCRIPT_MATCH_CHARS`, 12, characters must match the
  script), not by the order replies arrive in, so the transcript never puts the script text on a reply that said something
  else. Live test: `tmp/sim/intro_e2e.py new|resume [delay_s] [clip]` (clips: `tmp/sim/make_hello_clips.py`).
* `REPLY_MAX_TOKENS` - cap per spoken reply (engine default 120 cut replies mid-sentence; now 320).
* Talker segments (`SOPHON_SEG_SEEK_S` 6, `SOPHON_SEG_FORCE_S` 9, set in `app/ops/platform.sh`) - the voice (Qwen3-TTS talker) is given the
  text far ahead of its speech, one token per 80 ms frame, and on a reply of about 90 characters it often ended after 12-16 s, so
  the question at the end of a long reply (such as the closing turn: summary, then the closing question) was never spoken.
  The engine plugin (`plugin/sophon_realtime/segreg.py`) speaks long replies in segments, each with a fresh talker context; its
  default (a new segment after 25 s) is meant for another talker. With a new segment at the first sentence end after 6 s of
  text (at a comma by 9 s) the two long test texts were spoken in full 10 of 10 times (8 of 12 cut short before), with no
  longer pauses at the joins. Probe: `tmp/sim/say_trunc_probe.py TRIALS` (fixed texts through the say path, audio length
  against text length, clips in tmp/sim/say_probe_out); engine log scan: `tmp/sim/truncation_scan.py`.
* Engine sessions - the engine holds at most 8 sessions, and a connection closed without `{"type": "session.close"}` keeps
  its session (and its place) for 5 minutes in case it reconnects. The app adapter (`sophon_live/adapters.py`, `close`) and
  the test tools in tmp/sim now send `session.close` before closing, so ended interviews and test runs free their place at once.
* `MAX_CONCURRENT_INTERVIEWS` (config.py) - 1; waiting line timings and the estimate: top of `app/server/waitlist.py`.
