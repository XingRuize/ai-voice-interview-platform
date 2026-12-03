"""Big Bench Audio: GPT-4.1 reads the transcript of the spoken reply and judges the final answer. usage: judge_bigbenchaudio.py OUT_DIR RESULT.jsonl"""
import sys, json, glob, os, time, requests
from concurrent.futures import ThreadPoolExecutor
T = os.environ["OPENAI_API_KEY"]; D, R = sys.argv[1], sys.argv[2]
P = """You are grading an answer to a reasoning question from the Big Bench Hard category "{cat}".
The official correct answer is: "{gold}".
The candidate's spoken response (transcribed) is:
\"\"\"{ans}\"\"\"
Decide whether the candidate's final answer matches the official answer. Ignore explanation quality; judge only the final answer. If the candidate gives no clear final answer, or gives multiple conflicting answers, it is incorrect.
Reply in JSON: {{"correct": true or false}}"""
seen = {json.loads(l)["id"] for l in open(R)} if os.path.exists(R) else set()
items = [json.load(open(f)) for f in glob.glob(D + "/*.json")]; items = [d for d in items if str(d["id"]) not in seen]
def one(d):
    ans = (d.get("asr") or "").strip()
    if not ans: return {"id": str(d["id"]), "cat": d["category"], "correct": False, "empty": True}
    for k in range(6):
        try:
            r = requests.post("https://api.openai.com/v1/chat/completions", headers={"Authorization": "Bearer " + T}, timeout=60,
                json={"model": "gpt-4.1", "temperature": 0, "response_format": {"type": "json_object"},
                      "messages": [{"role": "user", "content": P.format(cat=d["category"], gold=d["official_answer"], ans=ans)}]}).json()
            return {"id": str(d["id"]), "cat": d["category"], "correct": bool(json.loads(r["choices"][0]["message"]["content"])["correct"])}
        except Exception as e: time.sleep(3 * (k + 1))
with open(R, "a") as fo, ThreadPoolExecutor(32) as ex:
    for r in ex.map(one, items):
        if r: fo.write(json.dumps(r) + "\n"); fo.flush()
L = [json.loads(l) for l in open(R)]; import collections
c = collections.defaultdict(list); [c[x["cat"]].append(x["correct"]) for x in L]
print(len(L), "acc %.1f" % (100 * sum(x["correct"] for x in L) / len(L)), {k: round(100 * sum(v) / len(v), 1) for k, v in c.items()})
