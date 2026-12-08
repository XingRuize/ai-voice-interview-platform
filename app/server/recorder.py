"""Per-session recording on one timeline (t = 0 at session start).
participant.pcm: microphone (int16, 16 kHz, continuous), on the capture clock of the browser (participant()).
interviewer.pcm: model speech placed at its playback time (int16, 24 kHz; silence between replies; cut on barge-in).
Raw PCM is written as it arrives (nothing is lost on a crash); finalize() writes WAV files incl. a stereo mix
(L = participant, R = interviewer, 24 kHz)."""
import json, os, time
import numpy as np, soundfile as sf
from .config import SR_IN, SR_OUT

FADE_S = 0.2                    # an interrupted reply fades out over this long ...
FADE_MIN_S, FADE_MAX_S = 0.1, 0.4   # ... and falls silent at a pause between words this far after the interruption
FADE_WIN_S = 0.02


def fade_end(x, sr, i0):
    """Where an interrupted reply should fall silent (sample index into x, the reply audio around the interruption at i0):
    at the first near-silent 20 ms window from FADE_MIN_S to FADE_MAX_S after i0 (a pause between words: under a tenth of
    the speech level around it), else at the quietest window there, so it never stops in the middle of a syllable. If the
    audio ends before that, it plays out. The browser stops playback by the same rule (interview.js fadeEnd)."""
    w = int(FADE_WIN_S * sr); a = i0 + int(FADE_MIN_S * sr); b = min(len(x), i0 + int(FADE_MAX_S * sr))
    if b - a < w: return min(len(x), max(i0, b))
    lo = max(0, i0 - int(0.5 * sr)); n = (b - lo) // w
    lvl = np.sqrt((x[lo:lo + n * w].reshape(n, w) ** 2).mean(1))
    speech = float(np.sort(lvl)[min(n - 1, int(0.9 * (n - 1) + 0.5))])      # 90th percentile, nearest rank (as in the browser)
    best, best_e = a + w // 2, None
    for s in range(a, b - w + 1, w):
        e = float(np.sqrt(np.mean(x[s:s + w] ** 2)))
        if e < 0.1 * speech: return s + w // 2
        if best_e is None or e < best_e: best, best_e = s + w // 2, e
    return best


def fade_gain(n, ramp):
    """Gain over the last `ramp` of n samples: 1 down to 0 (linear, as the browser ramps)."""
    g = np.ones(n, np.float32)
    if ramp > 0: g[n - ramp:] = np.linspace(1.0, 0.0, ramp, endpoint=False, dtype=np.float32)
    return g


class Recorder:
    def __init__(self, directory):
        self.dir = directory; os.makedirs(directory, exist_ok=True)
        self.t0 = time.monotonic(); self.wall0 = time.time()
        self.fp = open(os.path.join(directory, "participant.pcm"), "ab")
        self.fi = open(os.path.join(directory, "interviewer.pcm"), "ab")
        self.fe = open(os.path.join(directory, "events.jsonl"), "a", encoding="utf-8")
        self.p_samples = 0; self.i_samples = 0
        self.cap0 = None                # browser capture clock at t = 0 (participant())
        json.dump({"started_wall": self.wall0, "sr_participant": SR_IN, "sr_interviewer": SR_OUT}, open(os.path.join(directory, "meta.json"), "w"))

    def now(self): return time.monotonic() - self.t0

    def participant(self, pcm16: bytes, cap=None):
        """Append microphone audio; returns where it starts on the timeline (s). cap: when the browser captured the end of
        this frame (its page clock, s). The track follows that clock: frames held up on the way (a network stall, then a
        burst) go on right after each other, and only a gap in the capture itself (browser audio suspended) is filled with
        silence. Its zero is taken from the first frame (arrival time). Without capture times (pages from before
        2026-12-08) the arrival time is the clock: there, every stall of the connection was filled with silence and the
        delayed frames were added after it, which shifted all later speech by the length of the stall (2.5-4.7 s seen
        through the public address)."""
        n = len(pcm16) // 2
        if cap is None: due = int(self.now() * SR_IN) - n
        else:
            if self.cap0 is None: self.cap0 = cap - self.now()
            due = int(round((cap - self.cap0) * SR_IN)) - n
        if due > self.p_samples + SR_IN // 2:
            gap = due - self.p_samples; self.fp.write(b"\0\0" * gap); self.p_samples += gap
        at = self.p_samples / SR_IN
        self.fp.write(pcm16); self.p_samples += n
        return at

    def interviewer(self, f32: np.ndarray, start_s: float):
        """write model audio that will play from start_s (>= what is already written)."""
        start = int(start_s * SR_OUT)
        if start > self.i_samples:
            self.fi.write(b"\0\0" * (start - self.i_samples)); self.i_samples = start
        b = (np.clip(f32, -1, 1) * 32767).astype("<i2").tobytes(); self.fi.write(b); self.i_samples += len(b) // 2

    def fade_cut(self, at_s: float):
        """barge-in: the reply fades out after at_s and falls silent at the next pause between words (fade_end); model audio
        after that was never played and is dropped. Returns the time it falls silent."""
        i0 = int(at_s * SR_OUT)
        if i0 >= self.i_samples: return at_s
        self.fi.flush(); lo = max(0, i0 - int(0.5 * SR_OUT))
        x = np.fromfile(self.fi.name, "<i2", count=self.i_samples - lo, offset=lo * 2).astype(np.float32) / 32768
        end = lo + fade_end(x, SR_OUT, i0 - lo); r0 = max(i0, end - int(FADE_S * SR_OUT))
        tail = x[r0 - lo:end - lo] * fade_gain(end - r0, end - r0)
        self.fi.truncate(r0 * 2); self.fi.seek(0, 2)
        self.fi.write((np.clip(tail, -1, 1) * 32767).astype("<i2").tobytes()); self.fi.flush(); self.i_samples = end
        return end / SR_OUT

    def event(self, kind, **kw):
        kw.update(t=round(self.now(), 3), kind=kind); self.fe.write(json.dumps(kw, ensure_ascii=False) + "\n"); self.fe.flush()

    def flush(self):
        for f in (self.fp, self.fi, self.fe): f.flush()

    def close(self):
        for f in (self.fp, self.fi, self.fe):
            try: f.close()
            except Exception: pass
        return finalize(self.dir)


def finalize(directory):
    """Write participant.wav, interviewer.wav and mix_stereo.wav from the raw tracks. Safe to call again (e.g. after a crash)."""
    pp, ip = os.path.join(directory, "participant.pcm"), os.path.join(directory, "interviewer.pcm")
    p = np.fromfile(pp, "<i2").astype(np.float32) / 32768 if os.path.exists(pp) else np.zeros(0, np.float32)
    i = np.fromfile(ip, "<i2").astype(np.float32) / 32768 if os.path.exists(ip) else np.zeros(0, np.float32)
    sf.write(os.path.join(directory, "participant.wav"), p, SR_IN, subtype="PCM_16")
    sf.write(os.path.join(directory, "interviewer.wav"), i, SR_OUT, subtype="PCM_16")
    p24 = np.interp(np.arange(int(len(p) * SR_OUT / SR_IN)) * SR_IN / SR_OUT, np.arange(len(p)), p).astype(np.float32) if len(p) else p
    n = max(len(p24), len(i)); mix = np.zeros((n, 2), np.float32); mix[:len(p24), 0] = p24; mix[:len(i), 1] = i
    sf.write(os.path.join(directory, "mix_stereo.wav"), mix, SR_OUT, subtype="PCM_16")
    return n / SR_OUT
