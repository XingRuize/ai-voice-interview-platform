"""Transcribe one channel of a stereo recording with Qwen3-ASR, split at silences. usage: python asr_channel.py file.wav --ch 1"""
import argparse, os, sys
import numpy as np, soundfile as sf
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "third_party", "sophon-realtime", "live"))
from sophon_live.gateway import ASR
ap = argparse.ArgumentParser(); ap.add_argument("wav"); ap.add_argument("--ch", type=int, default=1); ap.add_argument("--gap", type=float, default=0.8)
A = ap.parse_args()
x, sr = sf.read(A.wav, dtype="float32"); x = x[:, A.ch]
x16 = np.interp(np.linspace(0, len(x) - 1, int(len(x) * 16000 / sr)), np.arange(len(x)), x).astype(np.float32)
asr = ASR(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "models", "Qwen3-ASR-0.6B-hf"))
win = 1600; e = np.array([np.sqrt(np.mean(x16[i:i + win] ** 2)) for i in range(0, len(x16), win)]); voiced = e > 0.005
segs, start, quiet = [], None, 0
for k, v in enumerate(voiced):
    if v:
        if start is None: start = k
        quiet = 0
    elif start is not None:
        quiet += 1
        if quiet * 0.1 >= A.gap: segs.append((start, k - quiet + 1)); start = None
if start is not None: segs.append((start, len(voiced)))
for s, t in segs:
    a = x16[s * win:t * win]
    out = " ".join(asr(a[i:i + 16000 * 28]) for i in range(0, len(a), 16000 * 28))
    print(f"[{s*0.1:6.1f}-{t*0.1:6.1f}s] {out}")
