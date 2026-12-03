"""Text-only interviewer test against an OpenAI-compatible /v1/chat/completions endpoint.
A scripted (synthetic) participant answers; we log what the model says each turn.
usage: python text_interview_test.py --url http://127.0.0.1:18000 --mode self|directed --out out/x.md"""
import argparse, json, time, urllib.request
from persona import prompt_self_tracking, prompt_directed, system_directed, guidance
from outline import OUTLINE

ANSWERS = [  # synthetic participant, one answer per outline item
    "嗯，好的，我明白了，可以开始。",
    "叫我小雨就可以。",
    "大概初中的时候吧，就觉得自己和身边的男生不太一样，后来高中开始上网查资料，才知道有跨性别这个说法。大学以后开始留长发，偶尔在宿舍偷偷穿裙子。以后想先做激素，攒够钱再考虑手术，可能去泰国，也可能在国内。",
    "最在意的应该是声音和喉结吧，一开口别人就知道了，挺难受的。",
    "有一次在商场被保安拦下来，问我为什么进女厕所，周围很多人看，那次特别尴尬。",
    "最先告诉的是大学室友。父母知道一点，我妈说这是一时想不开，我爸不太说话。",
    "外出一般尽量找无障碍卫生间。宿舍还是住男生宿舍，没办法。",
    "想先把工作稳定下来，以后可能去一个比较包容的城市生活，做设计相关的工作。",
    "跟熟人在一起的时候挺能说的，但是在陌生人面前，特别是要解释自己情况的时候，就不太想说话。",
    "有，去过精神科开证明。我就说从小就觉得自己是女生，医生问了很多问题，感觉他大概能听懂，但也有点像走流程。",
    "现在在做激素治疗，大概一年了，手术还没做。",
    "面试的时候被问过身份证上的性别，我就说自己在过渡期，说完感觉特别累，好几天都缓不过来。",
    "想对其他小伙伴说，慢慢来，别着急，照顾好自己。",
    "感觉还挺好的，聊得比较放松。",
]

ap = argparse.ArgumentParser(); ap.add_argument("--url", default="http://127.0.0.1:18000"); ap.add_argument("--mode", default="self"); ap.add_argument("--out", required=True)
ap.add_argument("--audio", action="store_true", help="also request audio (measures time to first audio)")
A = ap.parse_args()
model = json.load(urllib.request.urlopen(A.url + "/v1/models"))["data"][0]["id"]

def ask(system, history):
    body = {"model": model, "stream": True, "modalities": ["text", "audio"] if A.audio else ["text"], "language": "zh", "max_tokens": 300,
            "temperature": 0.7, "top_p": 0.9, "messages": [{"role": "system", "content": system}] + history}
    req = urllib.request.Request(A.url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t0 = time.time(); first_text = first_audio = None; text = ""
    with urllib.request.urlopen(req, timeout=300) as r:
        for line in r:
            s = line.decode().strip()
            if not s.startswith("data:") or s[5:].strip() == "[DONE]": continue
            d = json.loads(s[5:])
            for ch in d.get("choices", []):
                c = (ch.get("delta") or {}).get("content")
                if not c: continue
                if d.get("modality") == "audio": first_audio = first_audio or time.time() - t0
                else: text += c; first_text = first_text or time.time() - t0
    return text.strip(), first_text, first_audio

history, log = [{"role": "user", "content": "（参与者已进入访谈，等待访谈员开场。）"}], []
qid = 1
for turn in range(len(ANSWERS) + 1):
    if A.mode == "trailing":
        msgs = [dict(m) for m in history]; msgs[-1]["content"] += chr(10) * 2 + guidance(qid)
        reply, ft, fa = ask(system_directed(), msgs)
    else:
        reply, ft, fa = ask(prompt_self_tracking() if A.mode == "self" else prompt_directed(qid), history)
    log.append(f"**访谈员** (目标第{qid}项, 首字{ft and round(ft,2)}s" + (f", 首音{fa and round(fa,2)}s" if A.audio else "") + f")：{reply}")
    history.append({"role": "assistant", "content": reply})
    if turn == len(ANSWERS): break
    log.append(f"**参与者**：{ANSWERS[turn]}")
    history.append({"role": "user", "content": ANSWERS[turn]})
    qid = min(qid + 1, len(OUTLINE))
open(A.out, "w").write(f"# mode={A.mode} model={model}\n\n" + "\n\n".join(log) + "\n")
print("\n".join(log))
