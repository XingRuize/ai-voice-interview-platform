"""Microphone gate: decides which audio reaches the voice engine.

The engine (Sophon) judges speech by loudness alone, so rustling, chair noise or a bump of the microphone counts as the
participant talking: it cut the interviewer off, kept a turn open (the interviewer waited), or was answered as if speech.
And about 100 ms of sound while the interviewer talks makes the engine void the rest of that reply, assuming playback
stops at that moment. So every 32 ms chunk is scored by Silero VAD (speech or not) and by level:
  - interviewer has the floor: a speech sound is held back; if it ends while brief (< SUSTAIN_MS of speech above the level
    threshold, e.g. a back-channel) it never reaches the engine and the interviewer keeps talking; once it reaches SUSTAIN_MS
    the held audio is released and the caller stops playback at that same moment. Non-speech never interrupts. Otherwise
    silence is sent.
  - otherwise: audio passes from a chunk scored P_OPEN or more until the score stays under P_KEEP for HANG_MS; everything
    else is turned down 30 dB, so noise neither starts nor prolongs a turn.
Silero scores depend on what came before: rustling after speech scored up to 0.47 in a test session (0.1-0.3 typically),
real speech scores above 0.9 within a chunk or two, hence P_OPEN 0.6. A word as short as 对 (0.4 s) is the exception: it
scores 0.3-0.8 depending on where it falls on the 32 ms grid, and is often turned down (or only its end passes, too little
for the engine to hear). Such sounds are not judged here: the gate reports each frame as audible (may be speech: Silero
speech, or outside interviewer speech anything above the level threshold), keeps HISTORY frames for rescore, and the
interview passes on a short sound the engine did not hear if its transcript has words and rescore rates it P_SHORT or more
(interview._short_answer).
The level threshold follows the background (clearly non-speech chunks only, rising slowly) but never exceeds MAX_THR:
an earlier version let long rustling raise it above normal speech level (median chunk level 0.045 in real sessions,
0.02 in the test voices), and the answer of the participant was then discarded while the interviewer talked.
"""
from collections import deque
import numpy as np
import onnxruntime as ort
from .config import PROJ

SILERO = str(PROJ / "third_party" / "sophon-realtime" / "live" / "sophon_live" / "silero_vad.onnx")
CHUNK = 512           # 32 ms at 16 kHz (Silero frame)
SUSTAIN_MS = 600      # speech needed to interrupt the interviewer
GAP_MS = 700          # this much non-speech ends a speech sound (pauses between phrases, e.g. at a comma, are shorter)
P_SPEECH = 0.6        # Silero score for a chunk to count as speech (interrupting the interviewer)
P_OPEN = 0.6          # outside interviewer speech: audio starts passing at this score ...
P_KEEP = 0.35         # ... and keeps passing while the score stays at or above this ...
HANG_MS = 300         # ... and this long after (word endings)
MIN_RMS = 0.015       # level threshold = max(MIN_RMS, min(K_NOISE x background, MAX_THR)); the engine uses max(0.012, 3.5 x floor)
K_NOISE = 3.5
MAX_THR = 0.025
P_NOISE = 0.15        # only chunks scored below this update the background level
MUTE_GAIN = 0.03      # non-speech outside interviewer speech is turned down 30 dB (below the engine threshold) rather than
                      # zeroed, so a word onset Silero recognises a chunk late is still faintly there
MAX_HOLD = 30         # browser frames (about 100 ms each) held at most; older ones go out as silence
HISTORY = 40          # browser frames kept with the Silero state before each, so a short sound can be scored again (rescore)
P_SHORT = 0.3         # a short sound the engine did not get counts as speech if rescored this high (and its transcript has words)
_sess = None


def _silero():
    global _sess
    if _sess is None:
        o = ort.SessionOptions(); o.intra_op_num_threads = 1; o.inter_op_num_threads = 1
        _sess = ort.InferenceSession(SILERO, sess_options=o, providers=["CPUExecutionProvider"])
    return _sess


class BargeInGate:
    def __init__(self):
        self.sess = _silero(); self.state = np.zeros((2, 1, 128), np.float32); self.ctx = np.zeros(64, np.float32)
        self.sr = np.array(16000, np.int64); self.rem = np.zeros(0, np.float32)
        self.noise = 0.003; self.voiced = 0; self.gap = 0; self.open = False; self.since_speech = 10 ** 6
        self.hold = []; self.holding = False
        self.speech = False; self.audible = False; self.thr = MIN_RMS   # read by the interview
        self.stats = {"dropped": 0, "interrupt": 0, "muted_frames": 0}
        self.hist = deque(maxlen=HISTORY)       # (frame, Silero state, context, remainder) before each frame

    def _detect(self, x):
        """Update the detectors with one frame. Returns True if audio should pass (speech in or just before this frame)."""
        if self.rem.size: x = np.concatenate([self.rem, x])
        n = x.size // CHUNK; self.rem = x[n * CHUNK:].copy()
        near = self.open
        for i in range(n):
            f = x[i * CHUNK:(i + 1) * CHUNK]
            out, self.state = self.sess.run(None, {"input": np.concatenate([self.ctx, f])[None, :], "state": self.state, "sr": self.sr})
            self.ctx = f[-64:]; p = float(out[0][0]); r = float(np.sqrt(np.mean(f * f)))
            if p >= P_OPEN or (self.open and p >= P_KEEP):
                self.open = True; self.since_speech = 0; near = True
            elif self.open:
                self.since_speech += 32
                if self.since_speech >= HANG_MS: self.open = False
            self.thr = max(MIN_RMS, min(K_NOISE * self.noise, MAX_THR))
            if p >= P_SPEECH and r > self.thr:
                self.voiced += 32; self.gap = 0
            elif self.voiced:
                self.gap += 32
                if self.gap >= GAP_MS: self.voiced = 0; self.gap = 0
            if p < P_NOISE:                       # background level: falls fast, rises slowly (brief loud noise barely moves it)
                r = min(r, 0.05); self.noise += (0.1 if r < self.noise else 0.01) * (r - self.noise)
        return near

    def feed(self, x, floor):
        """x: one float32 16 kHz frame from the browser; floor: the interviewer is speaking (or about to).
        Returns (frames for the engine, in order; interrupt) -- interrupt: stop the interviewer playback now."""
        self.hist.append((x, self.state, self.ctx, self.rem))   # replaced, never changed in place: no copies needed
        speech = self._detect(x)
        self.speech = speech
        self.audible = speech or (not floor and float(np.sqrt(np.mean(x * x))) > self.thr)
        if floor and self.voiced and not self.holding:
            self.holding = True
        if self.holding:
            self.hold.append(x)
            if self.voiced >= SUSTAIN_MS:
                out, self.hold, self.holding = self.hold, [], False
                if floor: self.stats["interrupt"] += 1
                return out, floor
            if not self.voiced:
                out = [np.zeros_like(h) for h in self.hold]; self.hold, self.holding = [], False
                self.stats["dropped"] += 1
                return out, False
            if len(self.hold) > MAX_HOLD:
                return [np.zeros_like(self.hold.pop(0))], False
            return [], False
        if floor:
            return [np.zeros_like(x)], False
        if not speech:
            if np.sqrt(np.mean(x * x)) > MIN_RMS: self.stats["muted_frames"] += 1
            return [x * MUTE_GAIN], False
        return [x], False

    def history(self, frames):
        """The last `frames` browser frames with the Silero state before them, for rescore (call from the audio thread)."""
        h = list(self.hist)[-frames:]
        if not h: return None
        _, state, ctx, rem = h[0]
        return state, ctx, np.concatenate([rem] + [f for f, _, _, _ in h])


def rescore(snapshot):
    """Silero's highest score for a sound once it has ended, independent of where it fell on the 32 ms grid: scored again from
    the state before it (what came before matters to Silero) at 8 positions on the grid. A word as short as 对 scores 0.3-0.8
    in the live stream depending on the grid position and 0.5-0.8 here; noise bursts the recognizer took for 好 scored under 0.1.
    Safe to run in a worker thread (own state; onnxruntime sessions take concurrent runs)."""
    if snapshot is None: return 0.0
    state, ctx, a = snapshot; sess = _silero(); sr = np.array(16000, np.int64); best = 0.0
    for off in range(0, CHUNK, 64):
        st, cx, x = state, ctx, a[off:]
        for i in range(len(x) // CHUNK):
            f = x[i * CHUNK:(i + 1) * CHUNK]
            out, st = sess.run(None, {"input": np.concatenate([cx, f])[None, :], "state": st, "sr": sr})
            cx = f[-64:]; best = max(best, float(out[0][0]))
    return best
