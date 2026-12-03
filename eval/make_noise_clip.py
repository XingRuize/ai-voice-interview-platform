"""Noise clip for app/tests/e2e_noise.py, cut from the microphone track of session 14 (a real test interview): a short burst
(62.3-64.5 s), rustling and friction (199.5-211.5 s) and knocks (212.5-219.3 s). Silero speech probability in these spans stays
low except one frame group at 62.5 s (0.70), which interrupted the interviewer in that session."""
import numpy as np, soundfile as sf
x, sr = sf.read("data/recordings/interview_0005/session_0014/participant.wav", dtype="float32")
if x.ndim > 1: x = x.mean(1)
parts = [x[int(a * sr):int(b * sr)] for a, b in ((62.3, 64.5), (199.5, 211.5), (212.5, 219.3))]
y = np.concatenate(parts); sf.write("eval/audio/noise.wav", y, sr, subtype="PCM_16")
print("eval/audio/noise.wav", round(len(y) / sr, 1), "s", sr, "Hz")
