# Model evaluation, round 1 (2026-12-01, GPU 7, NVIDIA L20 46 GB)

Same synthetic participant (14 scripted answers, `text_interview_test.py`), same interviewer persona and outline (`persona.py`, `outline.py`).
Participant audio was synthesized with Sophon's voice "brand" (`audio/`); the interviewer used each model's own voice.

| | Sophon-Realtime 32B Flash-4bit | Sage-Interaction 9B |
|---|---|---|
| GPU memory | ~34 GB (config `flash/config/sophon_l20.yaml`, 8192 ctx) | ~23 GB |
| Reply latency, full-duplex audio (median / max) | **0.60 s / 2.07 s** (`out/sophon_rt_2.*`) | 1.16 s / 2.33 s (`out/sage_rt_1.*`) |
| Talked over the participant | 0 / 14 | 1 / 14 |
| Outline order | all 14 items, in order (backend guidance each turn) | in order, but skipped asking the name (item 2) |
| Naturalness | short; repetitive "嗯，明白了" opener; reads outline wording too literally | parrots each answer back verbatim, then "接下来想问问…" |
| Judgement / praise | some ("那一定让你很难受", "很珍贵") — needs prompt work | none |
| Prompt leakage | none | read its own closing instruction aloud |
| Mid-interview steering | yes (instructions update; text history) | no API; prompt fixed per session |
| Exact scripted speech (intro, crisis message) | yes (`say`) | no |
| Voices | built-in Chinese voices | needs a reference WAV (used MiniCPM-o assistant voice) |
| Text test (`out/*_text_*.md`) | 0.15 s first text; drifts without guidance, in order with trailing guidance | 2–6 s first text; mostly in order |

Notes
- Sophon's text stream includes text of discarded speculative drafts; the spoken audio is clean (verified with Qwen3-ASR, `asr_channel.py`). Transcripts must come from what was actually played.
- Sophon keeps only the last 8 turns / 120 s of user audio in context; earlier parts must be passed as a text summary (extra_body.history).
- Sophon cut its long final summary short once (audio ended mid-sentence) — recheck.
