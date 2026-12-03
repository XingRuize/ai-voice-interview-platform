"""Run Moshi or PersonaPlex frame by frame on spoken questions, same protocol as run_haru.py.
usage: run_moshi_personaplex.py {moshi|pp} META.jsonl AUDIO_BASE OUT_DIR [--shard i/k]
env: MOSHI_DIR / PP_DIR (local weights), PP_PROMPT, PP_VOICE (default NATF2)"""
import sys, os, json, time, numpy as np, torch, sphn, sentencepiece
KIND, META, BASE, OUT = sys.argv[1:5]; arg = lambda k, d: type(d)(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d
si, sk = map(int, arg("--shard", "0/1").split("/")); os.makedirs(OUT, exist_ok=True); dev = "cuda"
from moshi.models import loaders, LMGen
if KIND == "pp":
    W = os.environ.get("PP_DIR", "personaplex-7b-v1/")
    PROMPT = os.environ.get("PP_PROMPT", "You are a wise and friendly teacher. Answer questions or provide advice in a clear and engaging way.")
    VOICE = W + "voices/" + os.environ.get("PP_VOICE", "NATF2") + ".pt"
else:
    W = os.environ.get("MOSHI_DIR", "moshiko-pytorch-bf16/")
mimi = loaders.get_mimi(W + loaders.MIMI_NAME, device=dev)
tok = sentencepiece.SentencePieceProcessor(W + loaders.TEXT_TOKENIZER_NAME)
lm = loaders.get_moshi_lm(W + loaders.MOSHI_NAME, device=dev); lm.eval()
FS = int(mimi.sample_rate / mimi.frame_rate); SR = mimi.sample_rate
if KIND == "pp":
    other = loaders.get_mimi(W + loaders.MIMI_NAME, device=dev)
    gen = LMGen(lm, audio_silence_frame_cnt=int(0.5 * mimi.frame_rate), sample_rate=SR, device=dev, frame_rate=mimi.frame_rate,
                use_sampling=True, temp=0.8, temp_text=0.7, top_k=250, top_k_text=25)
    mimi.streaming_forever(1); other.streaming_forever(1); gen.streaming_forever(1)
    gen.load_voice_prompt_embeddings(VOICE); gen.text_prompt_tokens = tok.encode(f"<system> {PROMPT} <system>")
else:
    gen = LMGen(lm, temp=0.8, temp_text=0.7, top_k=250, top_k_text=25)   # Moshi's official default sampling
    mimi.streaming_forever(1); gen.streaming_forever(1)
def reset():
    mimi.reset_streaming(); gen.reset_streaming()
    if KIND == "pp":
        other.reset_streaming(); gen.step_system_prompts(mimi); mimi.reset_streaming()
def step(x):
    with torch.no_grad():
        codes = mimi.encode(torch.from_numpy(x).to(dev)[None, None])
        t = gen.step(codes)
        if t is None: return np.zeros(FS, np.float32), ""
        if KIND == "pp":
            pcm = mimi.decode(t[:, 1:9]); _ = other.decode(t[:, 1:9])
        else:
            pcm = mimi.decode(t[:, 1:])
        tt = t[0, 0, 0].item(); s = tok.id_to_piece(tt).replace("▁", " ") if tt not in (0, 3) else ""
        return pcm[0, 0].float().cpu().numpy(), s
def load(p):
    import librosa; x, sr = sphn.read(p); x = x.mean(0) if x.ndim > 1 else x
    return librosa.resample(x.astype(np.float32), orig_sr=sr, target_sr=SR) if sr != SR else x.astype(np.float32)
M = [json.loads(l) for l in open(META)]; M = [m for i, m in enumerate(M) if i % sk == si]
todo = [m for m in M if not os.path.exists(f"{OUT}/{m['id']}.json")]; print("todo", len(todo), flush=True)
Z = np.zeros(FS, np.float32); t0 = time.time()
for n, m in enumerate(todo):
    torch.manual_seed(1234); reset()
    q = load(os.path.join(BASE, m["file_name"])); nqf = -(-len(q) // FS); q = np.pad(q, (0, nqf * FS - len(q)))
    A, T = [], []; k = 0; spoke = None
    while True:
        a, s = step(Z); A.append(a); T.append(s); k += 1
        if s.strip(): spoke = k
        if (spoke and k - spoke >= 20) or (not spoke and k >= 25) or k >= 100: break
    q0 = len(A); greet = "".join(T).strip()
    for j in range(nqf):
        a, s = step(q[j * FS:(j + 1) * FS]); A.append(a); T.append(s)
    qe = len(A); last = None; k = 0
    while True:
        a, s = step(Z); A.append(a); T.append(s); k += 1
        if s.strip(): last = k
        if last is not None and k - last > 50: break
        if last is None and k > 250: break
        if k > 750: break
    text = "".join(T[q0:]).strip(); y = np.concatenate(A[q0:]).astype(np.float32)
    sphn.write_wav(f"{OUT}/{m['id']}.wav", y, SR)
    json.dump({**m, "reply_text": text, "greeting": greet, "text_during_question": "".join(T[q0:qe]).strip(), "audio_sec": round(len(y) / SR, 1)}, open(f"{OUT}/{m['id']}.json", "w"), ensure_ascii=False)
    if n % 20 == 0: print(n, round(time.time() - t0), m["id"], "|", text[:120], flush=True)
print("MX_DONE", flush=True)
