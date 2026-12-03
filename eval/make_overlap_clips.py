"""Clips for the overlap / turn-taking test (Sophon read-aloud, voice "brand"): a back-channel, a hesitant fragment, an interruption."""
import base64, io, json, os, urllib.request
import numpy as np, soundfile as sf
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio")
URL = "http://127.0.0.1:18000"
model = json.load(urllib.request.urlopen(URL + "/v1/models"))["data"][0]["id"]
SYS = "你是一个朗读器。用户发来一段文字，你只需要把这段文字原样、逐字地用自然的口语读出来，不增加、不删减、不回应、不评论任何内容。"
CLIPS = {
    "bc_en.wav": "嗯。",
    "fragment.wav": "嗯……这个嘛，我想想。",
    "interrupt.wav": "等一下，我想先补充一句，其实我很小的时候就已经有这种感觉了，只是那时候说不清楚。",
}
meta = {}
for name, t in CLIPS.items():
    body = {"model": model, "stream": True, "modalities": ["text", "audio"], "language": "zh", "voice": "brand", "max_tokens": 300,
            "temperature": 0.2, "top_p": 0.9, "messages": [{"role": "system", "content": SYS}, {"role": "user", "content": "请朗读：" + t}]}
    req = urllib.request.Request(URL + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    pcm, said = [], ""
    with urllib.request.urlopen(req, timeout=300) as r:
        for line in r:
            s = line.decode().strip()
            if not s.startswith("data:") or s[5:].strip() == "[DONE]": continue
            d = json.loads(s[5:])
            for ch in d.get("choices", []):
                c = (ch.get("delta") or {}).get("content")
                if not c: continue
                if d.get("modality") == "audio": pcm.append(sf.read(io.BytesIO(base64.b64decode(c)), dtype="float32")[0])
                else: said += c
    w = np.concatenate(pcm) if pcm else np.zeros(1, np.float32)
    nz = np.flatnonzero(np.abs(w) > 0.01)                          # trim leading / trailing silence
    if nz.size: w = w[max(0, nz[0] - 480): nz[-1] + 2400]
    sf.write(os.path.join(OUT, name), w, 24000)
    meta[name] = {"script": t, "spoken_text": said, "seconds": round(len(w) / 24000, 2)}
    print(name, meta[name]["seconds"], "s |", said[:70])
json.dump(meta, open(os.path.join(OUT, "overlap_texts.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
