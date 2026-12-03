"""11-29 Claude: LiveKit Realtime (sophon plugin) framework-level function call: update_tools + function_stream."""
import asyncio, json, sys, time, aiohttp, numpy as np
from livekit import rtc
from livekit.agents import llm
from livekit.plugins import sophon
from common import *
URL, WAV = sys.argv[1], sys.argv[2]
@llm.function_tool
async def get_weather(city: str) -> str:
    """Get the current weather for a city."""
    return f"{city}: 18 degrees, light rain"
async def main():
    a, last = load(WAV); R = {"client": "lk-plugin-tool", "wav": WAV.split("/")[-1], "calls": [], "after_call_text": ""}; t_end = [None]
    async with aiohttp.ClientSession() as http:
        s = sophon.RealtimeModel(base_url=URL, http_session=http).session()
        await s.update_instructions("You are Nova, a friendly voice assistant. Keep replies short. Use get_weather for any weather question.")
        await s.update_tools([get_weather])
        async def consume(ev):
            async def fns():
                async for fc in ev.function_stream:
                    R["calls"].append({"name": fc.name, "args": fc.arguments, "t_after_speech_end": round(time.monotonic() - t_end[0], 2) if t_end[0] else None})
                    out = await get_weather(**json.loads(fc.arguments))
                    ctx = s.chat_ctx.copy(); ctx.items.append(llm.FunctionCallOutput(call_id=fc.call_id, name=fc.name, output=out, is_error=False))
                    await s.update_chat_ctx(ctx); s.generate_reply()
            async def msgs():
                async for m in ev.message_stream:
                    async for t in m.text_stream:
                        if R["calls"]: R["after_call_text"] += t
            await asyncio.gather(fns(), msgs())
        s.on("generation_created", lambda ev: asyncio.create_task(consume(ev)))
        await asyncio.sleep(1.0); t0 = time.monotonic(); sil = np.zeros(STEP, np.int16)
        for k, i in enumerate(range(0, len(a), STEP)):
            c = a[i:i + STEP]; s.push_audio(rtc.AudioFrame(c.tobytes(), SR, 1, len(c)))
            if k == last: t_end[0] = time.monotonic()
            await asyncio.sleep(max(0, t0 + (k + 1) * 0.02 - time.monotonic()))
        k0 = k
        while time.monotonic() - t_end[0] < 10:
            k0 += 1; s.push_audio(rtc.AudioFrame(sil.tobytes(), SR, 1, STEP))
            await asyncio.sleep(max(0, t0 + (k0 + 1) * 0.02 - time.monotonic()))
        await s.aclose()
    print(json.dumps(R, ensure_ascii=False))
asyncio.run(main())
