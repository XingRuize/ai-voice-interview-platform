"""VoiceBench parquet -> wav + meta jsonl (ids match the official <set>_<file stem>_<row>). usage: prep_voicebench.py"""
import pandas as pd, soundfile as sf, io, json, os, numpy as np
B = os.environ.get("VB_DIR", "vb/"); os.makedirs(B + "wav", exist_ok=True)
SRC = {"alpacaeval": ("alpacaeval_test-00000-of-00001", "alpacaeval.parquet"), "commoneval": ("commoneval_test-00000-of-00001", "commoneval.parquet"), "sdqa": ("sdqa_usa-00000-of-00001", "sdqa_usa.parquet")}
for s, (stem, f) in SRC.items():
    df = pd.read_parquet(B + f); out = []
    print(s, len(df), list(df.columns))
    for i, r in df.iterrows():
        a = r["audio"]; x, sr = sf.read(io.BytesIO(a["bytes"])) if a.get("bytes") is not None else (np.asarray(a["array"]), a["sampling_rate"])
        fn = f"wav/{s}_{i}.wav"; sf.write(B + fn, x, sr)
        m = {"id": f"{stem}_{i}", "set": s, "file_name": fn, "prompt": r.get("prompt"), "reference": r.get("reference") if "reference" in df.columns else None}
        out.append(m)
    with open(B + f"meta_{s}.jsonl", "w") as fo:
        for m in out: fo.write(json.dumps(m, ensure_ascii=False) + "\n")
print("PREP_OK")
