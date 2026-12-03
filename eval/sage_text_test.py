"""Text interviewer test for Sage over its gateway websocket (/ws): same scripted participant as text_interview_test.py.
mode self: the outline lives in Sage's prompt; mode trailing: each participant message also carries the hidden guidance.
usage: python sage_text_test.py --mode self|trailing --out out/sage_text_self.md"""
import argparse, ast, asyncio, json, os, sys, time
import websockets
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from persona import guidance
from outline import OUTLINE
src = open(os.path.join(HERE, "text_interview_test.py"), encoding="utf-8").read()
ANSWERS = ast.literal_eval("[" + src.split("ANSWERS = [", 1)[1].split("\n]\n", 1)[0] + "\n]")
ap = argparse.ArgumentParser(); ap.add_argument("--url", default="ws://127.0.0.1:18080/ws"); ap.add_argument("--mode", default="self"); ap.add_argument("--out", required=True)
A = ap.parse_args()

async def main():
    async with websockets.connect(A.url, max_size=None) as ws:
        while json.loads(await ws.recv()).get("type") != "ready": pass
        st = {"text": "", "eot": False, "first": None, "audio_s": 0.0}

        async def recv():
            async for raw in ws:
                m = json.loads(raw)
                if m.get("type") == "action" and m.get("action") == "speak":
                    if m.get("text"):
                        st["first"] = st["first"] or time.monotonic(); st["text"] += m["text"]
                    if m.get("end_of_turn"): st["eot"] = True
                elif m.get("type") == "audio":
                    st["audio_s"] += len(m.get("data", "")) * 3 / 4 / 4 / m.get("sample_rate", 24000)
        rt = asyncio.create_task(recv())

        async def turn(text, timeout=60):
            st.update(text="", eot=False, first=None, audio_s=0.0); t0 = time.monotonic()
            await ws.send(json.dumps({"type": "text", "text": text}))
            end = t0 + timeout
            while time.monotonic() < end:
                await asyncio.sleep(1.0)
                await ws.send(json.dumps({"type": "drain"}))
                if st["eot"]: break
            await asyncio.sleep(1.0)
            return st["text"].strip(), (st["first"] - t0) if st["first"] else None, st["audio_s"]

        log = []; qid = 1
        first_msg = "（参与者已进入访谈，等待访谈员开场。）"
        for i in range(len(ANSWERS) + 1):
            msg = first_msg if i == 0 else ANSWERS[i - 1]
            if A.mode == "trailing": msg += "\n\n" + guidance(qid)
            reply, ft, aus = await turn(msg)
            if i > 0: log.append(f"**参与者**：{ANSWERS[i - 1]}")
            log.append(f"**访谈员**（目标第{qid}项，首字 {ft and round(ft, 2)}s，语音 {aus:.1f}s）：{reply or '(无回应)'}")
            qid = min(qid + 1, len(OUTLINE))
        rt.cancel()
    open(A.out, "w", encoding="utf-8").write(f"# sage mode={A.mode}\n\n" + "\n\n".join(log) + "\n")
    print("\n".join(log))

asyncio.run(main())
