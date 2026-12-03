"""Ask a Sophon-Realtime server (OpenAI Realtime-compatible WebSocket) each spoken question in a new session; saves reply text and audio.
usage: run_sophon_realtime.py WS_URL IN_DIR OUT_DIR MODE(plain|hint)"""
import asyncio, base64, json, sys, os, time, glob
import numpy as np, soundfile as sf, websockets
URL, IN, OUT, MODE = sys.argv[1:5]; SR = 24000; os.makedirs(OUT, exist_ok=True)
INS = {"plain": "You are a friendly, helpful voice assistant. Keep answers short.",
       "hint": "You are a friendly, helpful voice assistant. Keep answers short. Always reply in the same language the user speaks."}[MODE]
def f32(a): return base64.b64encode(np.ascontiguousarray(a[::1]).astype("<f4").tobytes()).decode()
def clip(p, R=SR):
    a, sr = sf.read(p, dtype="float32", always_2d=True); a = a.mean(1)
    n = int(len(a) * R / sr); return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
def pcm(a): return base64.b64encode((np.clip(a, -1, 1) * 32767).astype("<i2").tobytes()).decode()
async def one(p):
    a = clip(p, 16000); x = np.concatenate([np.zeros(8000, np.float32), a, np.zeros(16000 * 9, np.float32)])
    text, aud, done, first = "", [], asyncio.Event(), None
    async with websockets.connect(URL, max_size=None) as ws:
        await ws.send(json.dumps({"type": "session.update", "session": {"modalities": ["audio", "text"], "input_audio_format": "pcm_f32le", "output_audio_format": "pcm16",
            "turn_detection": {"type": "server_vad", "threshold": 0.5, "silence_duration_ms": 500, "min_speech_duration_ms": 250, "prefix_padding_ms": 300},
            "extra_body": {"auto_response": True, "language": "en"}, "instructions": INS}}))
        async def rd():
            nonlocal text
            async for raw in ws:
                e = json.loads(raw); t = e["type"]
                if t == "response.output_audio.delta": aud.append(np.frombuffer(base64.b64decode(e["delta"]), "<i2"))
                elif t.endswith(".delta") and ("transcript" in t or "text" in t): text += e.get("delta") or ""
                elif t == "response.done" and aud: done.set()
        r = asyncio.create_task(rd()); t0 = time.monotonic()
        for i in range(0, len(x), 1600):
            await ws.send(json.dumps({"type": "input_audio_buffer.append", "audio": f32(x[i:i + 1600]), "format": "pcm_f32le", "sample_rate_hz": 16000})); await asyncio.sleep(0.1)
            if done.is_set(): break
        try: await asyncio.wait_for(done.wait(), 20)
        except asyncio.TimeoutError: pass
        r.cancel()
    k = os.path.basename(p)[:-4]; y = np.concatenate(aud).astype(np.float32) / 32767 if aud else np.zeros(1, np.float32)
    sf.write(f"{OUT}/{k}.wav", y, SR); return {"key": k, "text": text, "audio_s": round(len(y) / SR, 1)}
async def main():
    R = []
    for p in sorted(glob.glob(IN + "/*.*")):
        for k in range(4):
            try: m = await one(p); break
            except Exception as ex: m = {"key": os.path.basename(p)[:-4], "err": str(ex)[:200]}; await asyncio.sleep(5)
        await asyncio.sleep(1)
        print(json.dumps(m, ensure_ascii=False), flush=True); R.append(m)
    json.dump(R, open(OUT + "/res.json", "w"), ensure_ascii=False, indent=1)
asyncio.run(main())
