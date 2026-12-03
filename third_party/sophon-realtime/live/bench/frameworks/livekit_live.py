"""11-29 Claude: LiveKit GPTLiveModel (client delegation) against a Sophon Live gateway's /v1/live/sessions.
Measures speech end -> first loud audio; answers delegations with append_commentary."""
import asyncio, json, sys, time, aiohttp, numpy as np
from livekit import rtc
from livekit.plugins import sophon
from common import *
URL, WAV = sys.argv[1], sys.argv[2]
ANS = {"weather": "Shanghai tomorrow: light rain, 14 to 19 degrees.", "time": "It is 3:20 pm."}
async def main():
    a, last = load(WAV); R = {"client": "livekit-live", "wav": WAV.split("/")[-1], "lat": None, "deleg": [], "user": "", "text": ""}; t_end = [None]; got = asyncio.Event()
    async with aiohttp.ClientSession() as http:
        s = sophon.LiveModel(base_url=URL, http_session=http).session()
        def on_deleg(ev):
            R["deleg"].append(getattr(ev, "task", None) or str(ev)[:80])
            async def answer():
                await asyncio.sleep(1.0)
                did = getattr(ev, "delegation_id", None) or getattr(ev, "id", None)
                s.append_commentary(ANS["weather"] if "weather" in WAV else ANS["time"], delegation_id=did)
            asyncio.create_task(answer())
        s.on("delegation_created", on_deleg)
        def on_ev(e):
            t = e.get("type", "")
            if t == "session.output_transcript.delta": R["text"] += e.get("delta", "")
            elif t == "session.input_transcript.delta": R["user"] += e.get("delta", "")
        s.on("openai_server_event_received", on_ev)
        async def aud():
            async for f in s.audio_stream:
                if R["lat"] is None and t_end[0] and loud(bytes(f.frame.data)): R["lat"] = time.monotonic() - t_end[0]; got.set()
        at = asyncio.create_task(aud())
        await s._update_session(instructions="You are Nova, a friendly voice assistant. Keep replies short.")
        await asyncio.sleep(1.5)
        t0 = time.monotonic(); sil = np.zeros(STEP, np.int16)
        for k, i in enumerate(range(0, len(a), STEP)):
            c = a[i:i + STEP]; s.push_audio(rtc.AudioFrame(c.tobytes(), SR, 1, len(c)))
            if k == last: t_end[0] = time.monotonic()
            await asyncio.sleep(max(0, t0 + (k + 1) * 0.02 - time.monotonic()))
        k0 = k; tl = time.monotonic() + (10 if R["deleg"] or "weather" in WAV or "time" in WAV else 6)
        while time.monotonic() < tl:
            k0 += 1; s.push_audio(rtc.AudioFrame(sil.tobytes(), SR, 1, STEP))
            await asyncio.sleep(max(0, t0 + (k0 + 1) * 0.02 - time.monotonic()))
        await s.aclose(); at.cancel()
    R["lat"] = R["lat"] and round(R["lat"], 3); R["text"] = R["text"][:160]
    print(json.dumps(R, ensure_ascii=False))
asyncio.run(main())
