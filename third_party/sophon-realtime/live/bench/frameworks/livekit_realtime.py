import asyncio, json, sys, time, aiohttp, numpy as np
from livekit import rtc
from livekit.plugins import sophon
from common import *
URL, WAV = sys.argv[1], sys.argv[2]
async def main():
    a, last = load(WAV); R = {"client": "livekit-realtime", "wav": WAV.split("/")[-1], "lat": None, "text": ""}; t_end = [None]; got = asyncio.Event()
    async with aiohttp.ClientSession() as http:
        s = sophon.RealtimeModel(base_url=URL, http_session=http).session()
        async def consume(ev):
            async for msg in ev.message_stream:
                async def txt():
                    async for t in msg.text_stream: R["text"] += t
                async def aud():
                    async for f in msg.audio_stream:
                        if R["lat"] is None and t_end[0] and loud(bytes(f.data)): R["lat"] = time.monotonic() - t_end[0]; got.set()
                await asyncio.gather(txt(), aud())
        s.on("generation_created", lambda ev: asyncio.create_task(consume(ev)))
        await asyncio.sleep(1.0)
        t0 = time.monotonic(); sil = np.zeros(STEP, np.int16)
        for k, i in enumerate(range(0, len(a), STEP)):
            c = a[i:i + STEP]; s.push_audio(rtc.AudioFrame(c.tobytes(), SR, 1, len(c)))
            if k == last: t_end[0] = time.monotonic()
            await asyncio.sleep(max(0, t0 + (k + 1) * 0.02 - time.monotonic()))
        k0 = k
        while not got.is_set() and time.monotonic() - t_end[0] < 15:
            k0 += 1; s.push_audio(rtc.AudioFrame(sil.tobytes(), SR, 1, STEP))
            await asyncio.sleep(max(0, t0 + (k0 + 1) * 0.02 - time.monotonic()))
        await asyncio.sleep(3); await s.aclose()
    print(json.dumps(R, ensure_ascii=False))
asyncio.run(main())
