import asyncio, base64, json, sys, time, websockets, numpy as np
from common import *
URL, WAV = sys.argv[1], sys.argv[2]
async def main():
    a, last = load(WAV); R = {"client": "direct-realtime", "wav": WAV.split("/")[-1], "lat": None, "text": ""}; t_end = [None]; got = asyncio.Event()
    async with websockets.connect(URL + "?model=sophon-realtime", max_size=None, additional_headers={"Authorization": "Bearer any"}) as ws:
        await ws.send(json.dumps({"type": "session.update", "session": {"type": "realtime", "audio": {"input": {"format": {"type": "audio/pcm", "rate": SR}, "turn_detection": {"type": "server_vad"}}, "output": {"format": {"type": "audio/pcm", "rate": SR}, "voice": "chelsie"}}}}))
        async def rx():
            async for m in ws:
                e = json.loads(m); t = e.get("type", "")
                if t in ("response.output_audio.delta", "response.audio.delta"):
                    if R["lat"] is None and t_end[0] and loud(base64.b64decode(e["delta"])): R["lat"] = time.monotonic() - t_end[0]
                elif t in ("response.output_audio_transcript.delta", "response.audio_transcript.delta"): R["text"] += e.get("delta", "")
                elif t == "response.done" and R["lat"] is not None: got.set()
        task = asyncio.create_task(rx()); await asyncio.sleep(1.0)
        t0 = time.monotonic(); sil = np.zeros(STEP, np.int16)
        for k, i in enumerate(range(0, len(a), STEP)):
            await ws.send(json.dumps({"type": "input_audio_buffer.append", "audio": base64.b64encode(a[i:i + STEP].tobytes()).decode()}))
            if k == last: t_end[0] = time.monotonic()
            await asyncio.sleep(max(0, t0 + (k + 1) * 0.02 - time.monotonic()))
        k0 = k
        while not got.is_set() and time.monotonic() - t_end[0] < 15:
            k0 += 1; await ws.send(json.dumps({"type": "input_audio_buffer.append", "audio": base64.b64encode(sil.tobytes()).decode()}))
            await asyncio.sleep(max(0, t0 + (k0 + 1) * 0.02 - time.monotonic()))
        task.cancel()
    print(json.dumps(R, ensure_ascii=False))
asyncio.run(main())
