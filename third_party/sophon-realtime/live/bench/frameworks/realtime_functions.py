"""11-29 Claude: OpenAI-Realtime-protocol checks against a Sophon Live gateway: tool call, barge-in, multi-turn.
usage: python rt_func.py ws://HOST:PORT/v1/realtime CASES_DIR"""
import asyncio, base64, json, sys, time
import numpy as np, websockets
from common import load, loud, SR, STEP
URL, C = sys.argv[1], sys.argv[2]
TOOLS = [{"type": "function", "name": "get_weather", "description": "Get the current weather for a city.",
          "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}]
class S:
    def __init__(s): s.ev = []; s.audio_t = []; s.text = ""; s.calls = []; s.t0 = time.monotonic()
    def t(s): return round(time.monotonic() - s.t0, 2)
async def session(st, ws):
    async for raw in ws:
        e = json.loads(raw); ty = e["type"]
        if ty == "response.output_audio.delta" or ty == "response.audio.delta":
            if loud(base64.b64decode(e["delta"])): st.audio_t.append(st.t())
        elif ty in ("response.output_audio_transcript.delta", "response.audio_transcript.delta", "response.output_text.delta"): st.text += e["delta"]
        elif ty == "response.function_call_arguments.done": st.calls.append((st.t(), e.get("name"), e.get("arguments"), e.get("call_id")))
        if ty not in ("response.output_audio.delta", "response.audio.delta", "response.output_audio_transcript.delta", "response.audio_transcript.delta"):
            st.ev.append((st.t(), ty))
async def stream(ws, a, st, t_mark=None):
    t0 = time.monotonic()
    for k, i in enumerate(range(0, len(a), STEP)):
        await ws.send(json.dumps({"type": "input_audio_buffer.append", "audio": base64.b64encode(a[i:i + STEP].tobytes()).decode()}))
        await asyncio.sleep(max(0, t0 + (k + 1) * 0.02 - time.monotonic()))
async def silence(ws, sec):
    z = np.zeros(STEP, np.int16).tobytes(); t0 = time.monotonic()
    for k in range(int(sec * 50)):
        await ws.send(json.dumps({"type": "input_audio_buffer.append", "audio": base64.b64encode(z).decode()}))
        await asyncio.sleep(max(0, t0 + (k + 1) * 0.02 - time.monotonic()))
async def open_(tools=None):
    ws = await websockets.connect(URL + "?model=sophon-realtime", max_size=None, additional_headers={"Authorization": "Bearer any"})
    sess = {"type": "realtime", "instructions": "You are a friendly voice assistant. Keep replies short. Use tools when the user asks for live data."}
    if tools: sess["tools"] = tools
    await ws.send(json.dumps({"type": "session.update", "session": sess})); return ws
async def tool_case(wav):
    st = S(); ws = await open_(TOOLS); rt = asyncio.create_task(session(st, ws))
    a, last = load(f"{C}/{wav}"); await silence(ws, 0.5); await stream(ws, a, st); t_end = st.t()
    for _ in range(300):
        if st.calls: break
        await silence(ws, 0.05)
    n_before = len(st.audio_t)
    if st.calls:
        cid = st.calls[0][3]
        await ws.send(json.dumps({"type": "conversation.item.create", "item": {"type": "function_call_output", "call_id": cid, "output": json.dumps({"city": "Shanghai", "temp_c": 18, "sky": "light rain"})}}))
        await ws.send(json.dumps({"type": "response.create"})); t_out = st.t()
        await silence(ws, 8)
        after = [x for x in st.audio_t if x > t_out]
        res = {"case": "tool", "wav": wav, "call": st.calls[0][1:3], "call_after_speech_end_s": round(st.calls[0][0] - t_end, 2),
               "result_to_audio_s": round(after[0] - t_out, 2) if after else None, "text": st.text[-120:]}
    else:
        await silence(ws, 3); res = {"case": "tool", "wav": wav, "call": None, "text": st.text[-120:]}
    rt.cancel(); await ws.close(); return res
async def barge_case():
    st = S(); ws = await open_(); rt = asyncio.create_task(session(st, ws))
    q, _ = load(f"{C}/en_know.wav"); b, _ = load(f"{C}/zh_chat1.wav")
    await silence(ws, 0.5); await stream(ws, q, st)
    for _ in range(400):
        if st.audio_t: break
        await silence(ws, 0.02)
    t_first = st.audio_t[0] if st.audio_t else None
    await silence(ws, 1.5); t_barge = st.t(); await stream(ws, b, st); t_b_end = st.t()
    await silence(ws, 6)
    gap = [x for x in st.audio_t if t_barge < x < t_b_end]
    stop = None
    for i in range(1, len(st.audio_t)):
        if st.audio_t[i - 1] > t_barge and st.audio_t[i] - st.audio_t[i - 1] > 0.3: stop = st.audio_t[i - 1]; break
    after = [x for x in st.audio_t if x > t_b_end]
    ev = [e for e in st.ev if e[0] >= t_barge and e[1] in ("input_audio_buffer.speech_started", "response.cancelled", "response.done", "response.created", "conversation.item.truncated")]
    rt.cancel(); await ws.close()
    return {"case": "barge", "first_audio": t_first, "barge_at": t_barge, "audio_during_barge_s": round((gap[-1] - gap[0]) if gap else 0, 2) if gap else 0,
            "last_audio_before_stop": stop, "new_reply_after_s": round(after[0] - t_b_end, 2) if after else None, "events": ev[:8], "text": st.text[-100:]}
async def multi_case():
    st = S(); ws = await open_(); rt = asyncio.create_task(session(st, ws)); out = []
    await silence(ws, 0.5)
    for w in ("d_hello.wav", "d_name.wav", "zh_chat2.wav", "d_bye.wav"):
        a, _ = load(f"{C}/{w}"); n0 = len(st.text); await stream(ws, a, st); t_end = st.t()
        await silence(ws, 6); aft = [x for x in st.audio_t if x > t_end]
        out.append((w, round(aft[0] - t_end, 2) if aft else None, st.text[n0:][:60]))
    rt.cancel(); await ws.close(); return {"case": "multi", "turns": out}
async def main():
    for c in ("zh_weather.wav", "en_weather.wav"): print(json.dumps(await tool_case(c), ensure_ascii=False), flush=True)
    print(json.dumps(await barge_case(), ensure_ascii=False), flush=True)
    print(json.dumps(await multi_case(), ensure_ascii=False), flush=True)
asyncio.run(main())
