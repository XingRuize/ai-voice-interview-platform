# Full-duplex voice interview platform (gender identity experiences study)

Everything for this project lives in `/SMIIPdata3/lh449/full_duoplex`. Run `source env.sh` first in any shell:
it keeps every cache, temp file and download inside this folder.

## Day-to-day operation

    bash app/ops/platform.sh status            # engine (Sophon, GPU 7) + web app
    bash app/ops/platform.sh start             # start the engine (about 3-5 min) and then the web app
    bash app/ops/platform.sh restart app       # restart only the web app (ends any running interviews; progress is kept)
    bash app/ops/platform.sh stop              # stop both (frees GPU 7)

The web app listens on 127.0.0.1:18100 only. From your own computer:

    ssh -N -L 18100:127.0.0.1:18100 lh449@10.200.14.17      # then open http://localhost:18100

Participants on other machines or phones need network access + HTTPS (browsers only allow the microphone on
https:// or localhost). That decision is still open.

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
| `app/server/` | FastAPI backend: `interview.py` (live session), `script.py` (outline, persona, safety prompts, hotlines, scripted texts), `db.py`, `auth.py`, `recorder.py`, `mailer.py`, `export.py` |
| `app/web/` | Participant and admin pages (plain HTML/CSS/JS) |
| `app/ops/` | `platform.sh` (start/stop), `manage.py` (accounts) |
| `app/tests/` | `e2e_ws.py` (simulated participant over the live socket), `e2e_overlap.py`, `e2e_noise.py`, `e2e_ending.py`, `e2e_http.py`, `show_interview.py` |
| `data/db/platform.sqlite3` | Accounts, interviews, sessions, turns (transcripts), incidents, settings, audit log |
| `data/recordings/interview_XXXX/session_YYYY/` | `participant.wav` (16 kHz), `interviewer.wav` (24 kHz), `mix_stereo.wav` (L participant / R interviewer), `events.jsonl` |
| `data/exports/` | Zip files produced by the admin export button |
| `models/` | Sophon-Realtime-32B-Flash-4bit, Qwen3-ASR-0.6B-hf, Sage-Interaction (evaluated, not used) |
| `eval/REPORT.md` | Sage vs Sophon evaluation |
| `logs/` | `app.log` (backend), `app.out` (web server), engine logs, `gpu_guard.log` |

## How an interview runs

1. Item 1 (introduction and consent reminder) is spoken verbatim; the other 13 items follow the outline order.
2. The voice model gets a hidden per-turn guide (which item to ask next). A text call classifies which item the
   participant actually heard; progress is stored per participant so an interrupted interview resumes at that item.
3. Every participant utterance is transcribed (Qwen3-ASR) and checked for risk:
   high = the interview stops at once, the participant sees support hotlines, an incident is logged and alert
   emails are sent; moderate = logged, the interviewer is told to be gentle, nothing extra is shown to the participant.
   An interview stopped for safety stays locked until an admin re-opens it (admin page, interview detail).
   The recognizer loads in the background for about 25 s after an app restart; speech that arrives meanwhile waits for it
   (app/server/asr.py, LOAD_WAIT_S) instead of going untranscribed and unchecked. If it fails to load, logs/app.log says so.
4. Both voices are recorded continuously; transcripts are automatic and may contain recognition errors.
5. Ending: item 13 asks for additions; item 14 names two or three topics in one sentence and asks only for feedback on the
   interview; the next reply is a goodbye of at most two sentences, with no invitation to later contact (each participant
   takes part once). From the moment a reply after item 14 begins, the voice model no longer hears the microphone, so a 再见
   said over the goodbye neither cuts it nor gets a second goodbye (if that reply asks something after all, listening resumes).
   A text call confirms it is a goodbye; when it has played, the interview is stored as completed and the browser is told at
   once (it shows the end page after its own
   playback) and saving finishes afterwards. Anything said over the goodbye is risk-checked first, so a safety stop still
   shows the support page. Test: `app/tests/e2e_ending.py --user test_p5` (resumes that test account at item 13).

## Tuning knobs (app/server/interview.py)

* `TURN_TAKING` / `FALLBACK_QUESTION`, `FALLBACK_STATEMENT` - how long the interviewer waits after a pause before replying:
  after 1.5 s of speech it waits for a 1.0 s pause. When the voice model judges the participant not finished (thinking, a brief
  sound), it replies anyway after this much silence: 5 s after the interviewer asked a question or invited the participant to go
  on (`WAIT_WORDS`), 2 s after a plain statement (where a brief 对的 means go on). Set again after every interviewer reply.
* `app/server/bargein.py` - what reaches the voice model from the microphone. Every 32 ms is scored by the Silero speech detector
  (`silero_vad.onnx`, CPU) and by level. While the interviewer is talking, sound counts as an interruption only after `SUSTAIN_MS`
  (600 ms) of detected speech above a level threshold that follows the background but never exceeds `MAX_THR` (`P_SPEECH`,
  `MIN_RMS`, `K_NOISE`, `MAX_THR`); shorter sounds (嗯, coughs) and non-speech
  noise (rustling, friction, knocks) are dropped and the interviewer keeps talking. A real interruption stops playback at once:
  the engine discards the rest of the reply, so playback must stop at the same moment (otherwise the participant hears the
  discarded words and then the same words again). When the interviewer is not talking, audio passes unchanged from a chunk
  scored `P_OPEN` (0.6) until the score stays under `P_KEEP` for `HANG_MS`; everything else is turned down by `MUTE_GAIN`
  (30 dB) so noise neither starts nor holds a turn open. Replays of real sessions: `tmp/sim/gate_ab.py`; live test with
  recorded background noise: `app/tests/e2e_noise.py`. Counts per session are written to
  events.jsonl as the `gate` event. Limitation: other people talking near the microphone is speech too and cannot be told apart
  from the participant; ask participants to use a quiet room or a headset.
* Echo check (`ECHO_RE`, `script.ECHO_NOTE`) - if two of the last three interviewer replies opened by restating the participant
  (你刚才说 / 你提到) or with their name, the next turn guidance tells the voice model to stop doing so.
* `REPLY_MAX_TOKENS` - cap per spoken reply (engine default 120 cut replies mid-sentence; now 320).
* `MAX_CONCURRENT_INTERVIEWS` (config.py) - 2.
