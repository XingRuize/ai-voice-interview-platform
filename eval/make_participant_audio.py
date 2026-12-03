"""Synthesize the scripted participant answers as speech using Sophon (read-aloud instruction), for audio tests of both models.
Output: eval/audio/participant_XX.wav (24 kHz mono) + eval/audio/participant_texts.json"""
import ast, base64, io, json, os, urllib.request
import numpy as np, soundfile as sf
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "audio"); os.makedirs(OUT, exist_ok=True)
src = open(os.path.join(HERE, "text_interview_test.py"), encoding="utf-8").read()
ANSWERS = ast.literal_eval(src.split("ANSWERS = ", 1)[1].split("\n]\n", 1)[0].split("#", 1)[0] if False else "[" + src.split("ANSWERS = [", 1)[1].split("\n]\n", 1)[0] + "\n]")
URL = "http://127.0.0.1:18000"
model = json.load(urllib.request.urlopen(URL + "/v1/models"))["data"][0]["id"]
SYS = "你是一个朗读器。用户发来一段文字，你只需要把这段文字原样、逐字地用自然的口语读出来，不增加、不删减、不回应、不评论任何内容。"
texts = {}
for i, t in enumerate(ANSWERS):
    body = {"model": model, "stream": True, "modalities": ["text", "audio"], "language": "zh", "voice": "brand", "max_tokens": 300, "temperature": 0.2, "top_p": 0.9,
            "messages": [{"role": "system", "content": SYS}, {"role": "user", "content": "请朗读：" + t}]}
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
    f = os.path.join(OUT, f"participant_{i+1:02d}.wav"); sf.write(f, w, 24000)
    texts[f"participant_{i+1:02d}.wav"] = {"script": t, "spoken_text": said, "seconds": round(len(w) / 24000, 1)}
    print(i + 1, round(len(w) / 24000, 1), "s |", "OK" if said.strip().rstrip("。") .replace(" ", "") in t.replace(" ", "") or t[:8] in said else "DIFF", "|", said[:60])
json.dump(texts, open(os.path.join(OUT, "participant_texts.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
