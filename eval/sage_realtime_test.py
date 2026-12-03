"""Full-duplex audio test of Sage via its gateway websocket: open with a text cue, then stream the scripted participant clips in
real time as 1 s chunks of 16 kHz float32 (as the browser client does), reporting simulated playback state. Records both sides.
Outputs out/<name>.wav (stereo L=participant R=interviewer, 24 kHz) and out/<name>.md."""
import argparse, asyncio, base64, json, os, time
import numpy as np, soundfile as sf, websockets
HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser(); ap.add_argument("--url", default="ws://127.0.0.1:18080/ws"); ap.add_argument("--name", default="sage_rt")
ap.add_argument("--gap", type=float, default=1.0); A = ap.parse_args()
SR = 24000
CLIPS = [sf.read(os.path.join(HERE, "audio", f"participant_{i:02d}.wav"), dtype="float32")[0] for i in range(1, 15)]
TEXTS = json.load(open(os.path.join(HERE, "audio", "participant_texts.json"), encoding="utf-8"))
to16 = lambda x: np.interp(np.linspace(0, len(x) - 1, int(len(x) * 16000 / SR)), np.arange(len(x)), x).astype(np.float32)

async def main():
    async with websockets.connect(A.url, max_size=None) as ws:
        while True:
            m = json.loads(await ws.recv())
            if m.get("type") == "ready": epoch = m.get("output_epoch", 0); break
        t0 = time.monotonic(); now = lambda: time.monotonic() - t0
        part = np.zeros(SR * 3600, np.float32); intv = np.zeros_like(part)
        st = {"cursor": 0.0, "texts": [], "cur": "", "first": None, "eot_t": None, "interrupts": 0, "pending": 0, "epoch": epoch}
        q16 = []; seq = [0]

        def pb():
            qd = max(0.0, st["cursor"] - now()); return {"playing": qd > 0, "queued_seconds": round(qd, 3), "epoch": st["epoch"]}

        async def recv():
            async for raw in ws:
                m = json.loads(raw); t = m.get("type")
                if t == "audio":
                    if m.get("output_epoch", st["epoch"]) < st["epoch"]: continue
                    x = np.frombuffer(base64.b64decode(m["data"]), "<f4")
                    if m.get("sample_rate", SR) != SR: x = np.interp(np.linspace(0, len(x) - 1, int(len(x) * SR / m["sample_rate"])), np.arange(len(x)), x).astype(np.float32)
                    if st["first"] is None: st["first"] = now()
                    st["cursor"] = max(st["cursor"], now() + 0.08); s = int(st["cursor"] * SR); intv[s:s + len(x)] += x; st["cursor"] += len(x) / SR
                elif t == "action" and m.get("action") == "speak":
                    st["cur"] += m.get("text") or ""
                    if m.get("end_of_turn"): st["texts"].append(st["cur"]); st["cur"] = ""; st["eot_t"] = now()
                elif t == "interrupt":
                    st["interrupts"] += 1; st["epoch"] = m.get("output_epoch", st["epoch"] + 1); st["cursor"] = now()
                elif t == "consumed":
                    st["pending"] = max(0, st["pending"] - 1)

        async def sender():
            nxt = time.monotonic()
            while True:
                if q16 and st["pending"] < 2:
                    buf = np.concatenate(q16); q16.clear(); chunk, rest = buf[:16000], buf[16000:]
                    if len(rest): q16.append(rest)
                    if len(chunk) < 16000: chunk = np.pad(chunk, (0, 16000 - len(chunk)))
                    seq[0] += 1; st["pending"] += 1
                    await ws.send(json.dumps({"type": "audio", "data": base64.b64encode(chunk.tobytes()).decode(), "input_sequence": seq[0],
                                              "input_queue_seconds": 0, "playback": pb()}))
                    nxt += 1.0
                elif not q16 and st["pending"] < 2:
                    st["pending"] += 1; await ws.send(json.dumps({"type": "drain"})); nxt += 1.0
                else:
                    nxt += 0.1
                await ws.send(json.dumps({"type": "playback_state", "playback": pb()}))
                await asyncio.sleep(max(0, nxt - time.monotonic()))

        tasks = [asyncio.create_task(recv()), asyncio.create_task(sender())]

        async def wait_reply(timeout=40):
            end = time.monotonic() + timeout; n0 = len(st["texts"])
            while time.monotonic() < end:
                if len(st["texts"]) > n0 and now() > st["cursor"] + 0.3:
                    await asyncio.sleep(1.5)
                    if not st["cur"] and now() > st["cursor"]: return True
                await asyncio.sleep(0.1)
            return False

        log, lats = [], []
        st["first"] = None
        await ws.send(json.dumps({"type": "text", "text": "（参与者已进入访谈，等待访谈员开场。）"}))
        await wait_reply(90); log.append(f"**访谈员**（开场）：{' / '.join(st['texts'])}")
        for i, clip in enumerate(CLIPS):
            await asyncio.sleep(A.gap)
            n0 = len(st["texts"]); start = now(); q16.append(to16(clip)); s = int(start * SR); part[s:s + len(clip)] += clip
            clip_end = start + len(clip) / SR; st["first"] = None
            got = await wait_reply(40 + len(clip) / SR)
            lat = round(st["first"] - clip_end, 2) if st["first"] is not None else None
            early = st["first"] is not None and st["first"] < clip_end - 0.05
            if lat is not None: lats.append(lat)
            log.append(f"**参与者**：{TEXTS[f'participant_{i+1:02d}.wav']['script']}")
            log.append(f"**访谈员**（延迟 {lat}s{' [!! started before participant finished]' if early else ''}）：{' / '.join(st['texts'][n0:]) or '(no reply)'}")
        T = now(); n = int(T * SR)
        sf.write(os.path.join(HERE, "out", A.name + ".wav"), np.stack([part[:n], np.clip(intv[:n], -1, 1)], 1), SR)
        summ = f"total {T/60:.1f} min; latency median {np.median(lats):.2f}s max {max(lats):.2f}s; interrupts {st['interrupts']}"
        open(os.path.join(HERE, "out", A.name + ".md"), "w", encoding="utf-8").write(f"# {A.name}\n\n{summ}\n\n" + "\n\n".join(log) + "\n")
        print(summ); print("\n".join(log))
        for t in tasks: t.cancel()

asyncio.run(main())
