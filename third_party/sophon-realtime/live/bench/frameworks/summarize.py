"""Median / P90 per client from run.sh output (one JSON line per run). usage: python summarize.py results.jsonl"""
import json, statistics, sys
d = {}
for line in open(sys.argv[1]):
    try: j = json.loads(line)
    except ValueError: continue
    if j.get("lat") is not None: d.setdefault((j["client"], j["wav"] == "en_chat.wav"), []).append(j["lat"])
for (c, laugh), v in sorted(d.items()):
    v.sort(); print(f"{c:18s} {'laughter clip' if laugh else 'other clips  '} n={len(v):2d} median={statistics.median(v):.2f} p90={v[int(0.9 * (len(v) - 1))]:.2f}")
