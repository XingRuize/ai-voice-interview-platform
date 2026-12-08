"""Offline check of the microphone gate (app/server/bargein.py) with the real Silero model and recorded clips:
  - short words (对 / 是的 / 没问题 / 你好) are audible wherever they fall on the 32 ms grid, so the interview always gets to
    check them (对 is often turned down: the interview passes it on if the engine did not hear it);
  - over the interviewer only speech is audible (no level-only sounds there, e.g. echo of the interviewer);
  - what reaches the engine is unchanged (noise.wav outside interviewer speech: none of it at full level);
  - rescore: 对 scores P_SHORT or more wherever it fell on the grid; the noise burst in noise.wav that the recognizer took
    for 好 scores less.
usage: CUDA_VISIBLE_DEVICES= PYTHONPATH=app python app/tests/unit_gate.py"""
import numpy as np, soundfile as sf
from server import bargein as B
from server.config import PROJ
from server.interview import SHORT_END_S, SHORT_MAX_S
AUD = PROJ / "eval" / "audio"
FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)
def load16(name):
    x, sr = sf.read(str(AUD / name), dtype="float32")
    if x.ndim > 1: x = x.mean(1)
    return np.interp(np.arange(int(len(x) * 16000 / sr)) * sr / 16000, np.arange(len(x)), x).astype(np.float32)
def run(x, floor):
    """Feed x in 100 ms frames; per frame: (speech, audible, full) where full = the gate sent on input frames themselves (full
    level) rather than silence or turned-down copies."""
    g = B.BargeInGate(); rows = []; recent = []
    for k in range(len(x) // 1600):
        f = x[k * 1600:(k + 1) * 1600].copy(); recent = (recent + [f])[-40:]
        out, _ = g.feed(f, floor)
        rows.append((g.speech, g.audible, bool(out) and all(any(o is r for r in recent) for o in out)))
    return rows
def short_utterances(x):
    """[(start s, rescore)] for each short utterance outside interviewer speech, segmented as interview._track_utterance does."""
    g = B.BargeInGate(); u0 = None; last = 0.0; n = 0; out = []
    for k in range(len(x) // 1600):
        t = k / 10; g.feed(x[k * 1600:(k + 1) * 1600], False)
        if u0 is not None: n += 1
        if g.audible:
            if u0 is None: u0, n = t, 1
            last = t
        elif u0 is not None and t - last >= SHORT_END_S:
            if last - u0 <= SHORT_MAX_S: out.append((u0, B.rescore(g.history(n + 3))))
            u0 = None
    return out
def after_silence(c, off): return np.concatenate([np.zeros(32000 + off, np.float32), c, np.zeros(32000, np.float32)])

# 1. short words after silence, outside interviewer speech, at 16 positions on the 32 ms grid
for name in ("short_dui.wav", "short_shide.wav", "short_meiwenti.wav", "hello.wav"):
    c = load16(name); aud = full = 0
    for off in range(0, B.CHUNK, 32):
        rows = run(after_silence(c, off), False); aud += any(r[1] for r in rows); full += any(r[2] for r in rows)
    check("%s: audible at every grid position (some of it at full level to the engine at %d of 16)" % (name, full), aud == 16, "audible %d/16" % aud)
# 2. over the interviewer only Silero speech is audible
noise = load16("noise.wav")
for what, x in (("noise.wav", noise), ("participant_03.wav", load16("participant_03.wav"))):
    rows = run(x, True); lvl = [k for k, r in enumerate(rows) if r[1] and not r[0]]
    check("%s over the interviewer: audible only where Silero hears speech" % what, not lvl, lvl[:5])
# 3. what reaches the engine is unchanged: noise.wav outside interviewer speech
rows = run(noise, False)
check("noise.wav outside interviewer speech: audible (checked by the interview), none of it to the engine at full level",
      sum(r[1] for r in rows) > 10 and sum(r[2] for r in rows) == 0, "audible %d, full level %d of %d frames" % (sum(r[1] for r in rows), sum(r[2] for r in rows), len(rows)))
# 4. rescore
c = load16("short_dui.wav"); low = []; found = 0
for off in range(0, B.CHUNK, 32):
    u = short_utterances(after_silence(c, off)); found += bool(u); low += [round(v, 2) for _, v in u if v < B.P_SHORT]
check("对 at 16 grid positions: rescored P_SHORT or more every time", found == 16 and not low, "found %d, low %s" % (found, low))
u = dict((round(t, 1), v) for t, v in short_utterances(noise))
check("noise.wav: the burst at 17.3 s the recognizer takes for 好 rescores under P_SHORT", 17.3 in u and u[17.3] < B.P_SHORT, u.get(17.3))
print("%d failed: %s" % (len(FAILS), FAILS) if FAILS else "all passed")
