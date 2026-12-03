"""Transcribe multilingual replies with whisper-large-v3-turbo twice: (1) no language given -> detected language; (2) forced to the question language -> content transcript (so "5" vs "five" vs "五" never matters).
usage: asr_multilingual.py OUT_DIR  (files <lang>_<id>.wav) -> OUT_DIR/asr2.json"""
import sys, os, json, glob, torch, soundfile as sf, librosa
from transformers import pipeline
asr = pipeline("automatic-speech-recognition", model=os.environ.get("WHISPER", "openai/whisper-large-v3-turbo"), torch_dtype=torch.float16, device="cuda:0")
D = sys.argv[1]; R = {}
WL = {"zh": "chinese", "en": "english", "ja": "japanese", "ko": "korean", "de": "german", "fr": "french", "es": "spanish", "it": "italian", "pt": "portuguese", "ru": "russian"}
for f in sorted(glob.glob(D + "/*.wav")):
    k = os.path.basename(f)[:-4]; lang = k.split("_")[0]
    x, sr = sf.read(f, dtype="float32"); x = x.mean(1) if x.ndim > 1 else x
    if len(x) < sr * 0.3: R[k] = {"det": "", "forced": "", "free": ""}; continue
    x = librosa.resample(x, orig_sr=sr, target_sr=16000)
    o1 = asr({"raw": x, "sampling_rate": 16000}, return_timestamps=True, return_language=True, chunk_length_s=30)
    o2 = asr({"raw": x, "sampling_rate": 16000}, return_timestamps=True, generate_kwargs={"language": WL[lang]}, chunk_length_s=30)
    R[k] = {"det": (o1.get("chunks") or [{}])[0].get("language"), "free": o1["text"].strip(), "forced": o2["text"].strip()}
json.dump(R, open(D + "/asr2.json", "w"), ensure_ascii=False, indent=1); print("ASR2_DONE", len(R))
