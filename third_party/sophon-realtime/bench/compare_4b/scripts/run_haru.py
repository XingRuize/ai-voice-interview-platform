"""Run Haru-4B frame by frame on spoken questions (same protocol as the other models): wait for its greeting (1.6 s after it stops, 2 s if it never speaks, max 8 s), play the question, then silence until it has been quiet for 4 s (max 60 s; 20 s if it never answers).
usage: run_haru.py META.jsonl AUDIO_BASE OUT_DIR [--shard i/k]; META rows need id and file_name. Writes OUT/<id>.json (reply_text) and .wav (from question start).
env: HARU_REF (reference voice), HARU_ML_CARDS (multilingual: per-language card and reference)"""
import sys, os, json, time, numpy as np, soundfile as sf, torch
from haru.audio import load_audio, prepare_reference
from haru.models import load_model
from haru.session import DuplexConfig, DuplexSession
from haru.prompt import card_templates, render_card
META, BASE, OUT = sys.argv[1:4]; arg = lambda k, d: type(d)(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d
N = arg("--n", 100000); SH = arg("--shard", "0/1"); si, sk = map(int, SH.split("/"))
os.makedirs(OUT, exist_ok=True)
CARD = render_card({"persona": "Haru is a knowledgeable and helpful assistant. When asked a question or a puzzle, Haru thinks it through briefly and then clearly states the final answer.",
                    "name": "Haru", "gender": "female", "backchannel": "low", "relationship": "Haru is an assistant helping the caller.",
                    "situation": "The caller asks Haru questions, including knowledge questions and reasoning puzzles, and Haru answers each one."}, card_templates()["templates"]["en"])
model = load_model(os.environ.get("HARU_MODEL", "higurashi-ai/Haru-4B"), device="cuda")
REF = prepare_reference(load_audio(os.environ.get("HARU_REF", "ref_en.wav")))
MLC = json.load(open(os.environ["HARU_ML_CARDS"])) if os.environ.get("HARU_ML_CARDS") else None   # multilingual: card and reference voice in the question's language
if MLC:
    TPL = card_templates()["templates"]; RD = os.path.dirname(os.environ["HARU_ML_CARDS"]) + "/refs/"
    ML_CARD = {k: render_card({**v["card"], "name": "Haru", "gender": "female", "backchannel": "low"}, TPL.get(k, TPL["en"])) for k, v in MLC.items()}
    ML_REF = {k: prepare_reference(load_audio(RD + k + ".wav")) for k in MLC}
FS = model.config.frame_samples
M = [json.loads(l) for l in open(META)][:N]; M = [m for i, m in enumerate(M) if i % sk == si]
todo = [m for m in M if not os.path.exists(f"{OUT}/{m['id']}.json")]; print("todo", len(todo), flush=True)
t_all = time.time()
for j, m in enumerate(todo):
    q = load_audio(os.path.join(BASE, m["file_name"])).astype(np.float32); nqf = -(-len(q) // FS); q = np.pad(q, (0, nqf * FS - len(q)))
    s = DuplexSession(model, ML_CARD[m['lang']] if MLC else CARD, ML_REF[m['lang']] if MLC else REF, DuplexConfig(max_frames=nqf + 700, seed=1234 + int(m["id"]) if str(m["id"]).isdigit() else 1234))
    fr = [s.start()]; k = 0; spoke = None; Z = np.zeros(FS, np.float32)
    while True:                                   # let it greet first: ask 1.6 s after it stops; 2 s if it never speaks; max 8 s
        f = s.step(Z); fr.append(f); k += 1
        if f.text: spoke = k
        if (spoke and k - spoke >= 12) or (not spoke and k >= 15) or k >= 60: break
    q0f = len(fr); greet = "".join(x.text for x in fr).strip()
    for jj in range(nqf):
        f = s.step(q[jj * FS:(jj + 1) * FS]); fr.append(f)
    qe = len(fr); last = None; k = 0
    while True:
        f = s.step(Z); fr.append(f); k += 1
        if f.text: last = k
        if last is not None and k - last > 30: break     # answered, then 4 s with no new words
        if last is None and k > 150: break               # no answer within 20 s
        if k > 450 or f.done: break                      # 60 s cap
    text = "".join(x.text for x in fr[q0f:]).strip()
    nq = qe
    a = np.concatenate([x.audio for x in fr]).astype(np.float32)
    q0 = (q0f - 1) * FS; sf.write(f"{OUT}/{m['id']}.wav", a[q0:], 24000)          # from question start
    pre = "".join(x.text for x in fr[q0f:qe]).strip()
    json.dump({**m, "reply_text": text, "greeting": greet, "text_during_question": pre, "audio_sec": round(len(a[q0:]) / 24000, 1)}, open(f"{OUT}/{m['id']}.json", "w"), ensure_ascii=False)
    if j % 20 == 0: print(j, round(time.time() - t_all), m["id"], "|", text.strip()[:120], flush=True)
print("HARU_DONE", flush=True)
