"""Transcribe English replies (whisper-large-v3-turbo, language=en) into the "asr" field of OUT_DIR/<id>.json. usage: asr_english.py DIR"""
import os, sys, json, glob, torch, soundfile as sf, librosa
from transformers import pipeline
asr = pipeline("automatic-speech-recognition", model=os.environ.get("WHISPER", "openai/whisper-large-v3-turbo"), torch_dtype=torch.float16, device="cuda:0")
D = sys.argv[1]; fs = [f for f in glob.glob(D + "/*.json") if "asr" not in json.load(open(f))]; print("todo", len(fs), flush=True)
for f in fs:
    d = json.load(open(f)); x, sr = sf.read(f[:-5] + ".wav", dtype="float32"); x = x.mean(1) if x.ndim > 1 else x
    d["asr"] = asr({"raw": librosa.resample(x, orig_sr=sr, target_sr=16000), "sampling_rate": 16000}, chunk_length_s=30, return_timestamps=True, generate_kwargs={"language": "en"})["text"].strip() if len(x) > sr * 0.3 else ""
    json.dump(d, open(f, "w"), ensure_ascii=False)
print("ASR_DONE", flush=True)
