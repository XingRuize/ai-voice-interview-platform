# Full-duplex voice interview platform (gender identity experiences study)

Everything for this project lives in `/SMIIPdata3/lh449/full_duoplex`. Run `source env.sh` first in any shell:
it keeps every cache, temp file and download inside this folder.

## Day-to-day operation

    bash app/ops/platform.sh status            # engine (Sophon, GPU 7) + web app + public tunnel
    bash app/ops/platform.sh start             # start the engine (about 3-5 min), then the web app, then the tunnel
    bash app/ops/platform.sh start tunnel      # (or stop / restart tunnel) only the public address
    bash app/ops/platform.sh restart app       # restart only the web app (ends running interviews, empties the waiting line; progress is kept)
    bash app/ops/platform.sh restart engine    # restart the engine; the web app is stopped first and started again afterwards
                                               # (it uses GPU 7 through the engine MPS server, which does not shut down while it is attached)
    bash app/ops/platform.sh stop              # stop all three (frees GPU 7)

Participants: **https://interview.genaidbt.top** (from any network; chosen for mainland Chinese carriers, see below), or
https://interview.ai4psy.cc (same platform). The web app itself listens on 127.0.0.1:18100 only,
and the engine on 127.0.0.1:18000 only (until 2026-12-08 the engine port was open to the whole campus network).

Admin: the admin pages are not served on the public address. From your own computer, on the DKU network:

    ssh -N -L 18100:127.0.0.1:18100 lh449@10.200.14.17      # then open http://localhost:18100

Public address (Cloudflare Tunnel, set up 2026-12-08). The campus network lets no connection in from outside, so the
server keeps an outgoing connection to Cloudflare (`tools/bin/cloudflared` 2026.12.0, config `app/ops/cloudflared.yml`,
tunnel `duoplex-interview` on the Cloudflare account of the domain ai4psy.cc), and Cloudflare forwards visitors of
interview.ai4psy.cc through it to the app, with HTTPS (needed for the microphone). Secrets, never in the repository:
`data/cloudflared/interview.json` (tunnel credentials; anyone with it can serve the address) and
`data/cloudflared/.cloudflared/cert.pem` (account certificate from `cloudflared tunnel login`, needed only to create or
delete tunnels and DNS names). Log: `logs/cloudflared.log`; health: `curl 127.0.0.1:18200/ready`.
* The admin pages and admin API answer 404 on the public address twice over: the tunnel blocks `/admin` and
  `/api/admin` (ingress rules), and the app refuses them for any request that came through Cloudflare (`cf-ray` header,
  `admin_not_public` in main.py). Test: `app/tests/unit_public.py`.
* Login: the cookie is `Secure` on the public address (`secure()` in main.py, from X-Forwarded-Proto), plain on
  localhost. The failed-login limit counts per visitor: uvicorn takes the visitor address from X-Forwarded-For, which it
  trusts from 127.0.0.1 only (where cloudflared runs).
* Stored data (checked 2026-12-08 through the public address with `app/tests/e2e_storage.py`: rows, recordings, transcripts,
  events, admin views and export all complete and consistent, also across a dropped connection). What the platform does not
  protect: /SMIIPdata3 is an NFS share exported with all_squash, so every account on this server reaches the files as the
  same user (1024:100) and file permissions do not keep other users of the server out of `data/` (database, recordings,
  tunnel credentials); the backups (below) are on the same share; `logs/app.out` (web server access log) records visitor IP addresses;
  export zips stay in `data/exports/` until deleted; Cloudflare ends TLS, so it handles the audio and pages unencrypted.
* The tunnel connects to Cloudflare in Hong Kong (4 connections, hkg01/09/12/13) over HTTP/2 (TCP), not QUIC: UDP across
  the border is often throttled and this server cannot raise the QUIC receive buffer. Where a visitor enters Cloudflare
  depends on their network: from the server itself IPv4 enters at HKG, IPv6 at SIN. On the free plan, visitors on Chinese
  home and mobile networks reaching interview.ai4psy.cc are often sent to Cloudflare far away (Telecom: Amsterdam; Mobile:
  London / Los Angeles; Unicom: Los Angeles or Hong Kong), about 0.9-1.5 s round trip to the app instead of about 0.3 s.
* interview.genaidbt.top (set up 2026-12-08) fixes that per carrier. Cloudflare answers any name of its zones on any of
  its IP addresses, and Chinese carriers route different Cloudflare addresses to different places, so the name's DNS
  (Aliyun, domain genaidbt.top, free plan, same account as the domain) gives each carrier addresses that it routes to a
  nearby Cloudflare location:

      interview  A      中国电信  108.162.198.100, 108.162.198.200   Tokyo      (~370 ms round trip to the app)
      interview  A      中国联通  104.18.20.100, 162.159.152.100    Hong Kong  (~290-350 ms)
      interview  A      中国移动  104.19.50.100, 104.17.50.100      Hong Kong  (~300 ms, but see below)
      interview  CNAME  默认      origin.ai4psy.cc                  everyone else: Cloudflare's own choice
      _cf-custom-hostname.interview  TXT  默认  ebeddc4e-...      proves the name to Cloudflare; keep it

  On Cloudflare it is a custom hostname of the zone ai4psy.cc (SSL/TLS > Custom Hostnames; "Cloudflare for SaaS",
  free up to 100 names, the account's card is charged only above that). Fallback origin `origin.ai4psy.cc` is a DNS
  name pointing at the tunnel (made with `cloudflared tunnel route dns`; visited directly it answers 404). Cloudflare
  issues and renews the certificate itself (HTTP validation, works while the name points at Cloudflare). The tunnel has
  the same two ingress rules for this name as for interview.ai4psy.cc (admin 404, everything else to the app).
  Measured 2026-12-08 from Globalping probes in China (round trip to the app, median): Telecom 1045 ms -> 373 ms;
  Unicom about the same (both entered Hong Kong that hour; at other hours the old name sent Unicom to Los Angeles,
  ~1.5 s). China Mobile reaches Hong Kong on the new addresses, but at midday its path there lost 20-35 % of packets
  (old name: ~10 %); a half-hourly comparison through the evening peak is in `tmp/cfip/series.jsonl`.
  Routes change: to re-check, `python3 app/ops/cf_ip_scan.py <name> <probes> <ip> ...` (usage inside), then change the
  Aliyun records. The admin pages are blocked on this name too (tunnel rule + `cf-ray` check).
* Through the public address: `app/tests/e2e_ws.py --base https://interview.genaidbt.top` (or `tmp/sim/ws_fresh.py --base ...`).
* No auto-start after a server reboot (as for the engine and app): run `platform.sh start`.

Driver note (2026-12-06): on 2026-12-04 the server's NVIDIA libraries were upgraded to 580.196.07 while the loaded kernel
driver is still 580.178.04, so until the server is rebooted `nvidia-smi` and NVML fail ("Driver/library version mismatch").
CUDA itself still works. Because of this the GPU line of `platform.sh status` is missing and `tools/gpu_guard.py` cannot
see the GPUs (it logs an error each minute and changes nothing). vLLM finds the GPU through NVML, so the engine could not
start; `third_party/sophon-realtime/flash/plugin/sophon_realtime/nvml_fallback.py` (registered as `vllm.platform_plugins`
and `vllm_omni.platform_plugins` in `plugin/pyproject.toml` and in the installed `sophon_realtime_flash-1.6.3.dist-info`)
lets it start on CUDA without NVML. It does nothing once NVML works again.
Update: the server was rebooted on 2026-12-06 (04:35); the kernel driver is now 580.196.07 too, so `nvidia-smi` and NVML
work again and the fallback is idle. It stays registered in case the libraries are upgraded again before a reboot.

GPU 3 note (2026-12-10): GPU 3 (PCI 0000:1E:00.0) stopped answering. `nvidia-smi` prints "Unable to determine the device
handle for GPU3: ... Unknown Error" and lists the other seven cards; `platform.sh status` shows the same line. NVML still
starts but cannot read that card, and the vLLM CUDA platform module stopped at import, so the engine could not start.
`nvml_fallback.py` now also reads every card after `nvmlInit`; if one cannot be read it switches vLLM to CUDA without NVML
(engine log: "NVML cannot read GPU ..."). CUDA leaves the broken card out of its numbering: CUDA index 7 no longer exists and
the cards after GPU 3 move down by one (nvidia-smi keeps the physical numbers). `third_party/sophon-realtime/flash/start.sh`
therefore selects the card by its UUID (`nvidia-smi -i $GPU --query-gpu=uuid`) for the engine and the MPS daemon, and uses
the index only if no UUID is found. This renumbering affects every job on the server that picks a GPU by CUDA index, so the
server administrators should know about the card.

## Backups (app/server/backup.py, since 2026-12-08)

The web app makes them itself (no cron job), into `backups/` in the project folder:

* `backups/hourly/<YYYYmmdd-HH>.sqlite3`: the database every hour on the hour (Beijing time); the newest 48 are kept.
* `backups/nightly/<YYYYmmdd>/`: every night at 03:00 Beijing time, the newest 30 kept: the database, the rest of `data/`
  (recordings, exports, clips of the fixed lines, account lists, tunnel credentials) and the code, which is not under
  version control here (`app/`, `run/`, `eval/`, `README.md`, `env.sh`, `third_party/sophon-realtime` without its `.venv`,
  `.cache` and logs). A file unchanged since the night before is a hard link to it, so each night is a complete copy that
  only takes the space of what changed (the first, 2026-12-09: 5.8 GB, 1556 files, 3 min). `MANIFEST.json` in each night.
* The database is copied with the SQLite backup API (consistent while the app writes) and the copy must pass
  `PRAGMA integrity_check`. The nightly copy waits while an interview is live (at most 3 h), runs at the lowest CPU and disk
  priority with rsync capped at 40 MB/s, and is not made with less than 50 GB free on the share. A failed copy leaves the
  last good one. `backups/status.json` has the result of the last of each; the admin overview shows 数据备份 with the times,
  or what is wrong (no database copy for 2 h, no full copy for 26 h, the last one failed).
* Not covered: losing the SMIIPdata3 share itself (the backups are on it; the choice of 2026-12-08 was to keep everything
  in the project folder). Like `data/`, anyone on the server can read them (all_squash, above). Data that has to be deleted
  (a participant withdraws) stays in the backups until the last night that has it is dropped (30 days) and in the hourly
  database copies (2 days): delete it there too, in every night (each night has its own link to the file).
* `backups/` is in the ignore list of the repository (`tmp/gh_publish/repo/.gitignore`) and must never be published.

By hand: `PYTHONPATH=app $PY -m server.backup nightly` (or `hourly`). Restoring the database: `bash app/ops/platform.sh stop app`,
copy `backups/hourly/<YYYYmmdd-HH>.sqlite3` (or `backups/nightly/<date>/data/db/platform.sqlite3`) over
`data/db/platform.sqlite3`, `bash app/ops/platform.sh start app`. Restoring files, e.g. one interview:
`rsync -a backups/nightly/<date>/data/recordings/interview_XXXX/ data/recordings/interview_XXXX/`. Test: `app/tests/unit_backup.py`.

## Risk alert e-mails (app/server/mailer.py)

Two kinds of recipients (2026-12-08):

* The research team (Settings > 风险提醒邮件 > 研究团队收件人: researchers, a hospital, counsellors): every high-risk
  incident of every participant (moderate ones too if switched on there), with participant code, time, category, what was
  done and whether the emergency contact was told; never interview content.
* The emergency contact of the participant: high-risk incidents of that participant only (not moderate ones). The
  participant enters it on the start page before every part (step 02, required; `POST /api/contact`, `set_contact` in
  main.py): the contact's e-mail address, the name this contact knows them by (the mail uses it; it may differ from the
  name used in the interview) and a tick for 我同意在访谈中出现紧急安全情况时，研究团队通过邮件通知这位联系人. It is
  pre-filled the next time and can be changed; the consent is ticked again each time. The interview socket refuses to
  start without it (`end`, reason `contact`). Stored in `users.ec_email`, `ec_name`, `ec_consent_at`; shown to admins on
  the participant page; not in the exports. The mail (`_contact_mail`) is short and says nothing about the study, the
  risk or the interview, since the contact may not know what the study is about: subject 【紧急联系人提醒】请尽快联系<name>;
  <name> took part in an online interview, said things that made us worry about their safety, the interview is paused,
  they named you and agreed that you be told; please get in touch soon, call 110/120 if in immediate danger; the support
  hotlines of the settings page. The participant support screen does not say that the contact was told (decided
  2026-12-08). Where it went is kept on the incident (`contact_to`, `contact_name`, `contact_emailed`,
  `contact_email_error`), so a change of contact afterwards does not redirect it. Incidents from before 2026-12-08 have
  no contact.

* Sender: Settings > 发件邮箱（SMTP）. A QQ mailbox (2026-12-08; Aliyun personal mail took no new users): server
  `smtp.qq.com`, port 465, SSL/TLS, user name and sender address = the full QQ mail address, password = the 授权码 made
  when SMTP is switched on in the settings of the QQ mailbox (not the QQ password; typed in by an administrator, stored in
  the database, never shown again), then 发送测试邮件. smtp.qq.com often answers the QUIT after a send with garbage; the
  mail counts as sent once the server has taken it (`_send`), else every alert would go out five times. Outlook.com cannot
  be the sender: since September 2024 it takes only Microsoft sign-in (OAuth2) for SMTP, no passwords or app passwords
  (error 5.7.139); it can still receive the alerts (check its junk folder for the first one). From this server
  smtp.qq.com:465, smtp.aliyun.com:465 and the Outlook servers are reachable, smtp.163.com:465 is not.
* Account types (`users.test_kind`; admin page, when creating accounts or a participant > 编辑信息): 正式参与者;
  测试账号 (`manual`: alerted like a participant, both subjects begin with 【测试】, the team mail says it is a test and
  the contact mail opens with 这是一封测试邮件……并没有发生真实的紧急情况，您不需要做任何事; tester01-tester10, who
  give a contact at their next start); 自动测试 (`auto`: never e-mailed, neither team nor contact; test_p1-test_p5, used
  by the automated tests, have placeholder contacts contact-<name>@example.invalid so their interviews can start).
* Each mail (team, contact) that cannot be sent is tried again on its own after 1, 5, 15 and 60 minutes; one not sent
  when the app stops is sent at the next start if it is less than a day old. Each incident card says, for 研究团队 and
  紧急联系人, 已发送, 发送失败（the error of the last try）, 未填写 or 不发送（自动测试账号）. Until a sender is set no alert goes out (none of the 11 incidents up to 2026-12-08 was e-mailed).
* Tests: `app/tests/unit_mailer.py` (offline, the mail server replaced by a stand-in), `app/tests/unit_contact.py`
  (offline: the contact on the start page and the socket).

## Accounts

    PY=third_party/sophon-realtime/flash/.venv/bin/python
    $PY app/ops/manage.py create-admin <name>      # asks for the password (hidden input)
    $PY app/ops/manage.py set-password <name>
    $PY app/ops/manage.py list

Participant accounts are created in the admin page (Participants > New). Generated passwords are shown once.
Test accounts (test_admin, test_p1 ... test_p5; account type 自动测试, never alerted) were created for testing; their passwords are in
`data/db/test_accounts.txt`. Pilot tester accounts tester01 ... tester10 (participant codes T100, T102 ... T110, one shared
password, listed in `data/db/my_accounts.txt`; account type 测试账号, alerts tagged 【测试】) were set up on 2026-12-08. Deactivate or ignore all of them before the study starts.

## Where things are

| Path | What |
|---|---|
| `app/server/` | FastAPI backend: `interview.py` (live session), `waitlist.py` (waiting line), `risk.py` (risk screening rules), `script.py` (outline, persona, safety prompts, hotlines, scripted texts, fixed lines), `lines.py` (clips of the fixed lines), `turnq.py` (the turn question of the engine, asked by the app), `db.py`, `auth.py`, `recorder.py`, `mailer.py` (risk alert e-mails), `backup.py` (hourly and nightly backups), `export.py` |
| `app/web/` | Participant and admin pages (plain HTML/CSS/JS) |
| `app/ops/` | `platform.sh` (start/stop), `manage.py` (accounts) |
| `app/tests/` | `e2e_ws.py` (simulated participant over the live socket), `e2e_overlap.py`, `e2e_noise.py`, `e2e_ending.py`, `e2e_queue.py`, `unit_waitlist.py`, `e2e_resume.py` (leaving a resumed interview keeps its saved part), `unit_progress.py` (offline: saved progress and session parts for normal, resumed and safety-stopped sessions), `unit_followup.py` (offline: follow-up limit on the reported part-3 case, the context shown to the voice model, tracking a reply before it plays and again after a cut or when less of it was spoken than generated, the closing item, the playout cushion), `unit_risk.py` (offline: risk phrases, fail-safe rules, what a risk does to the interview), `live_risk_model.py` (risk prompt on the real text model, no interview), `unit_short.py` (offline: short answers such as 对 / 没问题 and not the start of a sentence before a pause, short words the engine did not hear, the repeat check, the engine ban list and which reply is a scripted line), `unit_gate.py` (offline, real Silero and recorded clips: short words are always followed, rescore tells 对 from noise bursts), `unit_engine_update.py` (offline, engine plugin: turn-taking changes apply at once, bridge `/said`), `unit_public.py` (offline: admin pages refused through Cloudflare, Secure login cookie on HTTPS), `unit_floor.py` (offline: where a cut reply fades out, requests for time, the turn question against the plugin, the turn-taking values, 嗯，你说 and the floor held after it, the silence clock and the 60 s pause, which lines end the turn of the participant, the pause that ends a long or halting answer, a reply talked over at its start), `e2e_floor.py` (live: the silence ladder and the pause, 嗯，你说 and the fade after a brief interruption, a request for time, the continuer and the 20 s reply; clips from `eval/make_floor_clips.py`), `e2e_long.py` (live: long and hesitant answers, from 30 s to nearly 3 minutes, with fillers and pauses of up to 18 s: does the interviewer let them finish, then reply promptly and smoothly; clips from `eval/make_long_clips.py`), `e2e_storage.py` (live, through the public address by default: an interview with an abrupt drop and a resume, then everything stored is checked: session rows, the recordings sample for sample against what was sent and received, events, transcripts, admin detail and audio, the export zip, admin refused publicly; `--stall` adds a network stall), `unit_recorder.py` (offline: the microphone track on the capture clock), `unit_backup.py` (offline, in a throw-away folder: the database copy consistent and checked, what the nightly copy holds, files shared with the night before, old copies dropped, a failure recorded and shown, waiting for a live interview), `unit_mailer.py` (offline: the team gets every alert, the emergency contact only high-risk ones of that participant and nothing about the study, 【测试】, none for the automated tests, no interview content, retries of each mail on its own, garbage after QUIT, the resend at start-up), `unit_contact.py` (offline: no interview without an emergency contact, what is refused, kept per account and offered again, admins see it), `e2e_http.py`, `show_interview.py` |
| `data/db/platform.sqlite3` | Accounts, interviews, sessions, turns (transcripts), incidents, settings, audit log |
| `data/recordings/interview_XXXX/session_YYYY/` | `participant.wav` (16 kHz), `interviewer.wav` (24 kHz), `mix_stereo.wav` (L participant / R interviewer), `events.jsonl`. The microphone track is placed by the capture time the page sends with each frame (`interview.js`, `capture-worklet.js`, `recorder.participant`), so a network stall delays frames without shifting the track; pages from before 2026-12-08 send none and are placed by arrival time |
| `data/exports/` | Zip files produced by the admin export button |
| `backups/` | `hourly/` database copies (48), `nightly/` full copies of data and code (30), `status.json`: see Backups |
| `data/github/` | `id_ed25519` (the key that pushes the published repository; it is on the SSH keys of a GitHub account, so it can push to every repository of that account, and like the rest of `data/` anyone on the server can read it: remove it on GitHub when it is no longer needed), `known_hosts` (github.com, checked against api.github.com/meta) |
| `tmp/gh_publish/repo/` | The published copy of this folder (GitHub `XingRuize/ai-voice-interview-platform`): see Publishing below |
| `models/` | Sophon-Realtime-32B-Flash-4bit, Qwen3-ASR-0.6B-hf, Sage-Interaction (evaluated, not used) |
| `eval/REPORT.md` | Sage vs Sophon evaluation |
| `logs/` | `app.log` (backend), `app.out` (web server), engine logs, `gpu_guard.log` |

Publishing (only when asked): the repository is the copy in `tmp/gh_publish/repo`, refreshed from this folder with

```
rsync -a --delete --exclude=.git --exclude=/archive_original_main --exclude=/.gitignore --exclude=/.gitmodules --exclude-from=tmp/gh_publish/repo/.gitignore ./ tmp/gh_publish/repo/
cd tmp/gh_publish/repo && git -c safe.directory='*' add -A && git -c safe.directory='*' status --short
```

Check that nothing from `data/`, `backups/` or `logs/` is listed (the tunnel credentials and the push key are in `data/`),
commit, then `git -c safe.directory='*' push origin main`. The server reaches GitHub only over SSH (HTTPS times out); the
repository's `core.sshCommand` uses the key and `known_hosts` in `data/github/`.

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
* Long and hesitant answers (`_release_wait`, `RELEASE_LONG`, `PAUSE_MARGIN_S`, `RELEASE_MAX_S`, `_voice`, `_own_pause`,
  `REPLY_HEARD_S`, `_went_on_over`; plugin `SOPHON_CHECK_MAX_S`, `SOPHON_SPEC_LEAD`, `_spec_draft`) - the turn model of the
  engine judges every complete sentence finished, so in a long story the interviewer replied at the 1-2 s pauses between
  sentences, and after a hesitation as soon as the next sentence ended; a fragment before a pause (我…… / 这个…… /
  我觉得最大的困难是……) got an immediate reply as a short answer (`app/tests/e2e_long.py` on 2026-12-08: 28 cut-ins over 6
  answers of 13 s to 3 min). Now the pause that ends an answer grows within it: 1.0 s, 0.1 s more per second of speech past
  5 s (at most 2.5 s), and at least the longest pause in the answer that the participant went on after, plus 0.8 s (at most
  6 s). A pause runs on the capture clock (a network stall is no pause) from the end of their voice to the first sound of the
  next utterance (a word is audible about 0.2 s before the speech detector calls it speech), and counts once that utterance
  proves to be voice: speech, or a sound the recognizer wrote down (a soft 嗯 or a 我…… the detector missed). Noise does not
  count, nor a pause in which the interviewer spoke and was heard (a check-in, a reply heard for 2 s or played out).
  The app counts the speech itself and sends `min_release_after_s` 0 once an answer is under way: the engine counts again from
  zero after each reply cut at its start. A reply the participant talks over within its first 2 s was not a turn: the answer
  counts on as one, the model is not shown the stub (shown 你刚才提到。 it began to copy such stubs: 你刚才说：“你刚才说你。”), the
  outline does not count it and its words are not banned; the transcript keeps it. A short utterance with words gets an
  immediate reply (the nudge) only if the turn question (`turnq.py`) does not judge it unfinished or a search for words; only
  Chinese characters and Latin letters or digits count as words (the recognizer once wrote 嗯 as うん). In the engine, the turn
  question hears the last 30 s of the turn (over a 3-minute turn it took 1.0-1.5 s instead of 0.2 s), and a speculative reply
  starts 2 s before a long minimum pause ends, also while the engine already waits that pause out, rather than at every short
  pause (drafts over minutes of audio were slow and could not be released in time, so the reply was written again: 1.5 s
  later). Result, same test: no cut-ins in any of the 6 answers, no breaks in the replies, 99-100% of each answer
  transcribed. Cost: the reply starts about 3 s after the end of a long answer, 4.6 s after a hesitant one with pauses of up
  to 3.5 s, 6.6 s after one with pauses of 8 s (the wait is capped at 6 s).
* Interruptions (`recorder.FADE_S`, `fade_end`; `interview.js` `flush`, `fadeEnd`; `ACK_WITHIN_S`, `HOLD_S`; `turnq.py`) - a reply
  cut off by the participant fades out over about 0.2 s, ending at the next quiet moment between words (0.1-0.4 s after the cut),
  in the browser and in the recording alike, instead of stopping mid-syllable. If the interruption was brief (over within
  `ACK_WITHIN_S`, 1.3 s, of the cut) and the turn question says they had not finished (`turnq.py` asks the engine model the same
  question as the plugin does), the interviewer says 嗯，你说 / 好，你说 / 嗯，你先说 and holds the floor for them: the engine keeps
  any reply to the fragment (`min_release_s` = `HOLD_S`) until they speak again. After a longer interruption it says nothing and
  listens. Live test: `app/tests/e2e_floor.py` part B. The browser and the server pick the same point (`tmp/sim/fade_parity.py`
  prints a node program that compares them on real interviewer speech: 40 of 40 identical).
* Thinking time and silence (`SILENCE_STEPS`, `WAIT_RE`, `_silence_loop`, `_pause_for_silence`) - the silence clock counts the
  silence of the participant after an interviewer reply; anything they say restarts it (also a soft 嗯 too soft for the speech
  detector, once the recognizer has written it down; noise does not), the fixed lines do not. No answer yet:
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
  sent to it again (`_send_replay`: the audio first, then the fallback as above; the other way round, an engine whose turn logic,
  which starts on 100 ms of voice, had part of the word after all replied to that, took the copy for the participant going on,
  dropped its reply and wrote another, 3 s later: `dui_e2e.py` on 2026-12-08, 2 of 6) if both judges agree it was a word: the
  transcript has words, and Silero, scored again over the whole sound from the state before it at 8 grid positions
  (`bargein.rescore`, gate `HISTORY`), rates it `P_SHORT`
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
  Where a segment starts (2026-12-10): the talker reads right behind the text, and with no clause end in sight `find_cut`
  used to cut at the newest token, so a segment could start mid-word or with the punctuation itself (`说点什么 | ？对这次访谈`,
  `外表不一致 | ，你是怎么`). A fresh context voices that leading pause, and under the upstream silence ban (`silence_ban_frames`
  6 in config/sophon_l20.yaml: the first frames of a request may not be silent) it came out as a breath plus a pause, heard
  as a sigh near the end of long replies. Now a segment ends only after a clause or sentence end (looking up to 12 tokens
  ahead); with none written yet it waits, and cuts where it is only at 12 s (`HARD_S`, FORCE + 3). Later segments are no
  longer under the silence ban; `talker.py` keeps at most 2 silent frames before their first sound (`SOPHON_SEG_LEAD_KEEP`)
  and drops the rest, so they do not start with long silence either. Probe (`tmp/sigh/join_probe.py 6`, 7 texts, 42 replies,
  60 joins; `classify2.py` sorts each breath + pause by the segment starts the engine logs): before, 14 breath + pause in 42
  replies, 10 of them at joins; after, 5, 4 at joins, all after a full stop or comma, and 0 of 60 segments starting with
  punctuation. Pauses of 800 ms or more: 2 before, 3 after (longest 1.16 s, after a question mark). Test:
  `app/tests/unit_segments.py`.
* Engine sessions - the engine holds at most 8 sessions, and a connection closed without `{"type": "session.close"}` keeps
  its session (and its place) for 5 minutes in case it reconnects. The app adapter (`sophon_live/adapters.py`, `close`) and
  the test tools in tmp/sim now send `session.close` before closing, so ended interviews and test runs free their place at once.
* `MAX_CONCURRENT_INTERVIEWS` (config.py) - 1; waiting line timings and the estimate: top of `app/server/waitlist.py`.
