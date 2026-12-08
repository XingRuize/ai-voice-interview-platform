"""Participant clips for the long-speech test (app/tests/e2e_long.py): long answers, hesitant speech with fillers, halting
speech with long pauses in mid-sentence, a slow start, and a pause of over 10 s inside an answer.
Each phrase is read aloud by the engine (voice "brand", like the other test voices) and the phrases are joined with pauses
of exact length, so the test knows where every stretch of speech lies. A faint, steady noise floor (about -56 dBFS) runs
under the whole clip, as from a real microphone. Writes eval/audio/long_<name>.wav (24 kHz) and eval/audio/long_texts.json
(per clip: script, spoken_text, seconds, speech = [[start, end, text], ...], the pauses).
usage: python eval/make_long_clips.py      (needs the engine; about 2 minutes)"""
import base64, hashlib, io, json, os, urllib.request
import numpy as np, soundfile as sf
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio")
PARTS = os.path.join(OUT, "long_parts")
URL = "http://127.0.0.1:18000"
SR = 24000
SYS = "你是一个朗读器。用户发来一段文字，你只需要把这段文字原样、逐字地用自然的口语读出来，不增加、不删减、不回应、不评论任何内容。"

LONG = [("其实这个说起来挺长的。", 0.8), ("我小时候一直觉得自己跟别的男生不太一样，", 0.5),
        ("但是那时候也说不清楚到底哪里不一样。", 1.2), ("上小学的时候，我特别喜欢跟女生一起玩跳皮筋，", 0.6),
        ("班上的男生就经常笑我，说我娘娘腔。", 1.5), ("那段时间我其实挺自卑的，回家也不敢跟爸妈说。", 0.8),
        ("后来上了初中，开始发育了，", 0.5), ("我看着镜子里的自己，就有一种很强烈的别扭的感觉，", 1.8),
        ("好像这个身体不是我的。", 1.0), ("我那时候还不知道有跨性别这个词，", 0.6),
        ("只是每天晚上睡觉前都会想，如果我是个女孩子就好了。", 1.4), ("一直到高中，我在网上看到别人分享自己的经历，", 0.7),
        ("才第一次意识到，原来不只是我一个人这样。", 1.2), ("那一刻我其实哭了很久，有一种终于被理解的感觉。", 0)]
LONGER = [("我想想从哪儿说起吧。", 1.0), ("大学的时候我去了外地，", 0.6), ("离开家以后，感觉整个人都放松了很多，", 1.3),
          ("我开始在网上认识一些跟我情况差不多的朋友，", 0.7), ("我们经常一起聊天，分享各自的经历。", 1.5),
          ("有一个朋友比我大几岁，她已经开始做激素了，", 0.6), ("她跟我讲了很多她的经历，包括去医院怎么挂号，", 0.5),
          ("怎么跟医生说，还有家里人的反应。", 2.0), ("我听了以后，一方面觉得很羡慕，", 0.6),
          ("另一方面也很害怕，因为我知道我家里肯定接受不了。", 1.6), ("我爸是那种特别传统的人，", 0.5),
          ("他一直希望我能早点结婚生孩子。", 1.2), ("我妈稍微好一点，但是她也会担心别人怎么看。", 1.8),
          ("所以大学那几年，我基本上是两种生活，", 0.6), ("在学校里我可以稍微做一点自己，", 0.5),
          ("留长头发，穿中性一点的衣服，", 1.0), ("但是一回家就得全部收起来，", 0.6), ("装成他们希望的样子。", 1.7),
          ("那种感觉真的很累，", 0.8), ("有时候晚上一个人躺在床上，会想以后到底该怎么办。", 1.5),
          ("后来毕业找工作，我就特意找了一个离家远的城市，", 0.7), ("现在一个人住，", 0.5),
          ("虽然经济上压力挺大的，但是至少可以按照自己想要的方式生活。", 1.2),
          ("我觉得这几年最大的变化，就是慢慢学会了接受自己吧。", 0)]
CLIPS = {
    "long70": LONG,
    "fillers": [("嗯……", 2.0), ("这个……", 1.5), ("怎么说呢……", 3.0), ("啊……", 2.0), ("就是……我、我觉得吧……", 2.5),
                ("那个时候……", 1.8), ("嗯……", 3.5), ("其实挺难受的。", 1.2), ("就是……", 2.0), ("不知道该跟谁说。", 0)],
    "halting": [("我……", 6.0), ("我那时候……", 7.0), ("其实不太敢跟家里人说，", 5.0), ("因为……", 8.0), ("嗯……", 4.0),
                ("怕他们接受不了。", 0)],
    "slowstart": [(None, 18.0), ("嗯……", 2.5), ("应该是……大学的时候吧，", 1.5), ("第一次去参加了一个线下的分享会，", 1.0),
                  ("认识了几个跟我情况差不多的朋友。", 0)],
    "pause13": [("我觉得最大的困难是……", 13.0), ("是跟自己和解吧。", 0.8), ("我花了很长时间才接受自己。", 0)],
    "long150": LONG[:-1] + [(LONG[-1][0], 1.5)] + LONGER,
}
model = json.load(urllib.request.urlopen(URL + "/v1/models"))["data"][0]["id"]


def say(text):
    """The phrase read aloud, leading and trailing silence trimmed (cached by text in eval/audio/long_parts)."""
    os.makedirs(PARTS, exist_ok=True)
    f = os.path.join(PARTS, hashlib.sha1(text.encode()).hexdigest()[:16] + ".wav")
    if os.path.exists(f) and os.path.exists(f + ".txt"):
        return sf.read(f, dtype="float32")[0], open(f + ".txt", encoding="utf-8").read()
    body = {"model": model, "stream": True, "modalities": ["text", "audio"], "language": "zh", "voice": "brand", "max_tokens": 300,
            "temperature": 0.2, "top_p": 0.9, "messages": [{"role": "system", "content": SYS}, {"role": "user", "content": "请朗读：" + text}]}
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
    nz = np.flatnonzero(np.abs(w) > 0.01)
    if nz.size: w = w[max(0, nz[0] - 240): nz[-1] + 480]
    sf.write(f, w, SR); open(f + ".txt", "w", encoding="utf-8").write(said)
    return w, said


meta = {}
rng = np.random.default_rng(7)
for name, plan in CLIPS.items():
    pieces, speech, t, said_all = [], [], 0.0, ""
    for text, pause in plan:
        if text:
            w, said = say(text); pieces.append(w); speech.append([round(t, 3), round(t + len(w) / SR, 3), text])
            t += len(w) / SR; said_all += said
        if pause: pieces.append(np.zeros(int(pause * SR), np.float32)); t += pause
    x = np.concatenate(pieces)
    x = x + (rng.standard_normal(len(x)) * 0.0016).astype(np.float32)          # microphone noise floor, about -56 dBFS
    sf.write(os.path.join(OUT, "long_%s.wav" % name), np.clip(x, -1, 1), SR)
    meta["long_%s.wav" % name] = {"script": "".join(p[0] or "" for p in plan), "spoken_text": said_all, "seconds": round(len(x) / SR, 2),
                                  "speech": speech, "pauses": [p[1] for p in plan if p[1]]}
    print(name, "%.1f s" % (len(x) / SR), "speech %.1f s" % sum(b - a for a, b, _ in speech), "| max pause %.1f s" % max(meta["long_%s.wav" % name]["pauses"] or [0]))
json.dump(meta, open(os.path.join(OUT, "long_texts.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
