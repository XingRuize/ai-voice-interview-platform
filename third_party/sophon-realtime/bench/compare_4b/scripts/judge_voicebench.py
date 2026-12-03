"""VoiceBench scoring with the official api_judge prompts and judge (gpt-4o-mini, n=3, temperature 0.5). Input jsonl: id,set,prompt,reference?,response. usage: judge_voicebench.py IN.jsonl OUT.jsonl"""
import sys, json, os, re, time, requests
from concurrent.futures import ThreadPoolExecutor
from prompts import OPEN, QA
T = os.environ["OPENAI_API_KEY"]; IN, OUT = sys.argv[1:3]
seen = {json.loads(l)["id"] for l in open(OUT)} if os.path.exists(OUT) else set()
items = [json.loads(l) for l in open(IN)]; todo = [d for d in items if d["id"] not in seen]
clean = lambda s: re.sub(r"\s+", " ", re.sub(r"</?[a-z_]+>|\[[a-z_]+\]|\*\*", "", s or "")).strip()
def one(d):
    r = clean(d["response"])
    p = QA.replace('{prompt}', d['prompt']).replace('{reference}', d['reference']).replace('{response}', r) if d.get("reference") else OPEN.replace("{prompt}", d['prompt']).replace('{response}', r)
    for k in range(6):
        try:
            j = requests.post("https://api.openai.com/v1/chat/completions", headers={"Authorization": "Bearer " + T}, timeout=60, json={"model": "gpt-4o-mini", "n": 3, "temperature": 0.5, "top_p": 0.95, "max_tokens": 1024,
                "messages": [{"role": "system", "content": "You are a helpful assistant who tries to help answer the user's question."}, {"role": "user", "content": p}]}).json()
            return {"id": d["id"], "set": d["set"], "score": [c["message"]["content"].strip() for c in j["choices"]]}
        except Exception: time.sleep(3 * (k + 1))
with open(OUT, "a") as fo, ThreadPoolExecutor(32) as ex:
    for r in ex.map(one, todo):
        if r: fo.write(json.dumps(r) + "\n"); fo.flush()
import collections; S = collections.defaultdict(list)
for l in open(OUT):
    x = json.loads(l)
    if x["set"] == "sdqa": v = [s.lower() for s in x["score"]]; S["sdqa"].append(100.0 * (max(set(v), key=v.count) == "yes"))
    else:
        sc = [float(s) for s in x["score"] if re.fullmatch(r"[1-5](\.0)?", s)]; S[x["set"]].append(sum(sc) / len(sc) if sc else 1.0)
print({k: (round(sum(v) / len(v), 2), len(v)) for k, v in S.items()})
