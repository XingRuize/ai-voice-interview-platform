"""Per-session recording on one timeline (t = 0 at session start).
participant.pcm: microphone as received (int16, 16 kHz, continuous).
interviewer.pcm: model speech placed at its playback time (int16, 24 kHz; silence between replies; cut on barge-in).
Raw PCM is written as it arrives (nothing is lost on a crash); finalize() writes WAV files incl. a stereo mix
(L = participant, R = interviewer, 24 kHz)."""
import json, os, time
import numpy as np, soundfile as sf
from .config import SR_IN, SR_OUT


class Recorder:
    def __init__(self, directory):
        self.dir = directory; os.makedirs(directory, exist_ok=True)
        self.t0 = time.monotonic(); self.wall0 = time.time()
        self.fp = open(os.path.join(directory, "participant.pcm"), "ab")
        self.fi = open(os.path.join(directory, "interviewer.pcm"), "ab")
        self.fe = open(os.path.join(directory, "events.jsonl"), "a", encoding="utf-8")
        self.p_samples = 0; self.i_samples = 0
        json.dump({"started_wall": self.wall0, "sr_participant": SR_IN, "sr_interviewer": SR_OUT}, open(os.path.join(directory, "meta.json"), "w"))

    def now(self): return time.monotonic() - self.t0

    def participant(self, pcm16: bytes):
        # keep the participant track aligned with wall time: pad if frames arrived late
        due = int(self.now() * SR_IN) - len(pcm16) // 2
        if due > self.p_samples + SR_IN // 2:
            gap = due - self.p_samples; self.fp.write(b"\0\0" * gap); self.p_samples += gap
        self.fp.write(pcm16); self.p_samples += len(pcm16) // 2

    def interviewer(self, f32: np.ndarray, start_s: float):
        """write model audio that will play from start_s (>= what is already written)."""
        start = int(start_s * SR_OUT)
        if start > self.i_samples:
            self.fi.write(b"\0\0" * (start - self.i_samples)); self.i_samples = start
        b = (np.clip(f32, -1, 1) * 32767).astype("<i2").tobytes(); self.fi.write(b); self.i_samples += len(b) // 2

    def cut_interviewer(self, at_s: float):
        """barge-in: drop model audio that was never played (after at_s)."""
        n = int(at_s * SR_OUT)
        if n < self.i_samples:
            self.fi.flush(); self.fi.truncate(n * 2); self.fi.seek(0, 2); self.i_samples = n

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
