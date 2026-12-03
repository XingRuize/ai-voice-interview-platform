"""Full-duplex audio test of Sophon over /v1/realtime: stream the scripted participant clips in real time (100 ms frames, silence
between turns), steer each turn with hidden guidance (instructions), record both sides on one timeline.
Outputs: out/<name>.wav (stereo, L = participant, R = interviewer, 24 kHz), out/<name>.md (transcript + per-turn metrics).
usage: python realtime_interview_test.py --name sophon_rt_1"""
import argparse, asyncio, json, os, sys, time
import numpy as np, soundfile as sf
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "third_party", "sophon-realtime", "live"))
from sophon_live.adapters import VllmOmniAdapter
from persona import system_directed, guidance
from outline import OUTLINE

ap = argparse.ArgumentParser(); ap.add_argument("--name", default="sophon_rt"); ap.add_argument("--port", type=int, default=18000)
ap.add_argument("--voice", default="chelsie"); ap.add_argument("--gap", type=float, default=1.0, help="participant pause before answering (s)")
A = ap.parse_args()
SR_OUT, SR_IN, FRAME = 24000, 16000, 0.1
INTRO = ("你好，欢迎参加这次访谈，我是研究团队的AI访谈助手。今天想和你聊聊你在性别认同方面的一些亲身经历。"
         "参与是完全自愿的，我们之间是平等的交流，你可以随时暂停或者退出，不想回答的问题也可以跳过。"
         "你说的内容会严格保密，只用于研究；唯一的例外是，如果谈话中出现可能伤害自己或他人的严重风险，我们会按规定寻求专业帮助。"
         "如果你准备好了，我们就开始吧。")
CLIPS = [sf.read(os.path.join(HERE, "audio", f"participant_{i:02d}.wav"), dtype="float32")[0] for i in range(1, 15)]
TEXTS = json.load(open(os.path.join(HERE, "audio", "participant_texts.json"), encoding="utf-8"))
WARN_EARLY = " [!! started before participant finished]"


def to16k(x):  # linear resample 24k -> 16k (test input only)
    n = int(len(x) * SR_IN / SR_OUT)
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def resample(x, sr):
    if sr == SR_OUT: return x
    return np.interp(np.linspace(0, len(x) - 1, int(len(x) * SR_OUT / sr)), np.arange(len(x)), x).astype(np.float32)


async def main():
    ad = VllmOmniAdapter(f"ws://127.0.0.1:{A.port}/v1/realtime", f"http://127.0.0.1:{A.port + 700}")
    await ad.start(instructions=system_directed() + "\n\n" + guidance(2), voice=A.voice, lang="zh", tools=[], history=[])
    t0 = time.monotonic()
    now = lambda: time.monotonic() - t0
    part = np.zeros(int(SR_OUT * 3600), np.float32); intv = np.zeros_like(part)   # timeline buffers (1 h max)
    st = {"cursor": 0.0, "first": {}, "text": {}, "endplay": {}, "done": set(), "cancel": 0, "order": []}
    queue_in = []

    async def sender():
        nxt = time.monotonic(); n = int(SR_IN * FRAME)
        while True:
            if queue_in:
                buf = np.concatenate(queue_in); queue_in.clear()
                chunk, rest = buf[:n], buf[n:]
                if len(rest): queue_in.append(rest)
                if len(chunk) < n: chunk = np.pad(chunk, (0, n - len(chunk)))
            else:
                chunk = np.zeros(n, np.float32)
            await ad.send_audio(chunk)
            nxt += FRAME
            await asyncio.sleep(max(0, nxt - time.monotonic()))

    async def receiver():
        while True:
            e = await ad.q.get(); rid = e.get("rid")
            if e["t"] == "audio":
                if rid not in st["first"]:
                    st["first"][rid] = now(); st["order"].append(rid); st["cursor"] = max(st["cursor"], now())
                x = resample(e["pcm"], e["sr"]); s = int(st["cursor"] * SR_OUT)
                intv[s:s + len(x)] += x; st["cursor"] += len(x) / SR_OUT; st["endplay"][rid] = st["cursor"]
            elif e["t"] == "text":
                st["text"][rid] = st["text"].get(rid, "") + e["delta"]
            elif e["t"] == "done":
                st["done"].add(rid)
            elif e["t"] == "cancel":
                st["cancel"] += 1; st["cursor"] = now()
            elif e["t"] == "error":
                print("ERROR", e["message"])

    async def wait_reply(after_n, timeout=25):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            new = st["order"][after_n:]
            if new and new[-1] in st["done"] and now() >= st["endplay"].get(new[-1], 0) + 0.05:
                await asyncio.sleep(0.6)
                if st["order"][-1] == new[-1]: return new[-1]
            await asyncio.sleep(0.05)
        return None

    tasks = [asyncio.create_task(sender()), asyncio.create_task(receiver())]
    log, metrics = [], []
    await asyncio.sleep(1.0)
    n0 = len(st["order"]); ok = await ad.say(INTRO); r = await wait_reply(n0, 90)
    log.append(f"**访谈员**（第1项，固定开场，say={ok}）：{st['text'].get(r, '(no text)')}")
    for i in range(14):
        qnext = i + 2
        if qnext <= len(OUTLINE): g = guidance(qnext)
        else: g = "【访谈指引】访谈的所有问题都已完成。本轮请用一两句话简短回应，真诚感谢对方的参与，然后道别，结束访谈。不要再提问。"
        okk, err = await ad.set_instructions(system_directed() + "\n\n" + g)
        await asyncio.sleep(A.gap)
        n0 = len(st["order"]); start = now(); queue_in.append(to16k(CLIPS[i]))
        s = int(start * SR_OUT); part[s:s + len(CLIPS[i])] += CLIPS[i]
        clip_end = start + len(CLIPS[i]) / SR_OUT
        r = await wait_reply(n0, 30 + len(CLIPS[i]) / SR_OUT)
        new = st["order"][n0:]
        early = [x for x in new if st["first"][x] < clip_end - 0.05]
        lat = round(st["first"][r] - clip_end, 2) if r else None
        metrics.append({"turn": i + 1, "target": qnext if qnext <= 14 else "close", "latency_s": lat, "interrupted": bool(early), "instr_ok": okk})
        log.append(f"**参与者**：{TEXTS[f'participant_{i+1:02d}.wav']['script']}")
        lab = f"目标第{qnext}项" if qnext <= 14 else "结束"
        said = " / ".join(st["text"].get(x, "") for x in new) if new else "(no reply)"
        log.append(f"**访谈员**（{lab}，延迟 {lat}s{WARN_EARLY if early else ''}）：{said}")
    await asyncio.sleep(1.0)
    T = now(); n = int(T * SR_OUT)
    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    sf.write(os.path.join(HERE, "out", A.name + ".wav"), np.stack([part[:n], np.clip(intv[:n], -1, 1)], 1), SR_OUT)
    lats = [m["latency_s"] for m in metrics if m["latency_s"] is not None] or [float("nan")]
    summ = (f"total {T/60:.1f} min; reply latency median {np.median(lats):.2f}s max {max(lats):.2f}s; "
            f"no-reply {sum(m['latency_s'] is None for m in metrics)}; interrupted participant {sum(m['interrupted'] for m in metrics)}; barge-in cancels {st['cancel']}")
    with open(os.path.join(HERE, "out", A.name + ".md"), "w", encoding="utf-8") as f:
        f.write(f"# {A.name}\n\n{summ}\n\n" + "\n\n".join(log) + "\n\n" + json.dumps(metrics, ensure_ascii=False, indent=1) + "\n")
    print(summ); print("\n".join(log))
    for t in tasks: t.cancel()
    await ad.close()

asyncio.run(main())
