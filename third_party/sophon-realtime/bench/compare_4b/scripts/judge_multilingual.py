"""Multilingual scoring (VoiceBench judge + language check). Content is judged on the transcript forced to the question language: QA = Yes/No majority of 3 (digits and words are equivalent, reference in English, meaning only); open-ended = mean of 3 scores 1-5. Language OK = whisper detects the question language. usage: judge_multilingual.py ASR2.json NAME"""
import sys, json, re, os, time, requests, collections
from concurrent.futures import ThreadPoolExecutor
from prompts import OPEN, QA
T = os.environ["OPENAI_API_KEY"]
A = json.load(open(sys.argv[1])); NAME = sys.argv[2]
M = {json.loads(l)["id"]: json.loads(l) for l in open(os.environ.get("ML_META", "../multilingual/meta_ml3.jsonl"))}
WL = {"zh": "chinese", "en": "english", "ja": "japanese", "ko": "korean", "de": "german", "fr": "french", "es": "spanish", "it": "italian", "pt": "portuguese", "ru": "russian"}
QA_ML = QA.replace("### Question", "### Question (asked in {lang}; the reference answer is in English, judge meaning only, numbers written as digits or words are equivalent)")
def one(kv):
    k, a = kv; kid = k.rstrip("."); m = M[kid]; lang = m["lang"]; resp = a.get("forced", "")
    if m["type"] == "qa": p = QA_ML.replace("{lang}", lang).replace('{prompt}', m['q']).replace('{reference}', m['ref']).replace('{response}', resp)
    else: p = OPEN.replace("{prompt}", m['q']).replace('{response}', resp)
    sc = None
    if resp.strip():
        for _ in range(6):
            try:
                j = requests.post("https://api.openai.com/v1/chat/completions", headers={"Authorization": "Bearer " + T}, timeout=60, json={"model": "gpt-4o-mini", "n": 3, "temperature": 0.5, "top_p": 0.95, "max_tokens": 64,
                    "messages": [{"role": "system", "content": "You are a helpful assistant who tries to help answer the user's question."}, {"role": "user", "content": p}]}).json()
                sc = [c["message"]["content"].strip() for c in j["choices"]]; break
            except Exception: time.sleep(3)
    if m["type"] == "qa": v = [s.lower().strip(".") for s in (sc or ["no"])]; s = 100.0 * (max(set(v), key=v.count) == "yes")
    else: f = [float(x) for x in (sc or []) if re.fullmatch(r"[1-5](\.0)?", x)]; s = sum(f) / len(f) if f else 1.0
    return {"id": kid, "lang": lang, "type": m["type"], "score": s, "lang_ok": a.get("det") == WL[lang], "empty": not resp.strip()}
R = list(ThreadPoolExecutor(24).map(one, A.items()))
json.dump(R, open(f"ml_judge_{NAME}.json", "w"), ensure_ascii=False)
S = collections.defaultdict(lambda: collections.defaultdict(list))
for r in R: S[r["lang"]][r["type"]].append(r["score"]); S[r["lang"]]["lang_ok"].append(100.0 * r["lang_ok"])
print(NAME, "lang  QA%  open/5  lang_ok%  n")
for l in WL:
    if l in S: s = S[l]; f = lambda x: round(sum(x) / len(x), 1) if x else "-"; print(l, f(s["qa"]), f(s["open"]), f(s["lang_ok"]), len(s["lang_ok"]))
