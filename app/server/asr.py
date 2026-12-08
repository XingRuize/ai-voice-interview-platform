"""Qwen3-ASR (0.6B) for transcripts and safety monitoring. One model shared by all sessions; calls are serialized."""
import asyncio, logging, threading
import numpy as np
from .config import ASR_MODEL

log = logging.getLogger("asr")
LOAD_WAIT_S = 180          # speech that arrives while the model is still loading (about 25 s after a restart) waits this long


class ASR:
    def __init__(self):
        self._model = None; self._lock = threading.Lock(); self._alock = asyncio.Lock()
        self._loaded = threading.Event()        # set when loading has finished, or failed

    def load(self):
        try:
            import torch, transformers
            self.torch = torch
            self.proc = transformers.AutoProcessor.from_pretrained(str(ASR_MODEL))
            m = transformers.AutoModelForMultimodalLM.from_pretrained(str(ASR_MODEL), dtype=torch.bfloat16).to("cuda").eval()
            self._model = m; self._run(np.zeros(16000, np.float32))
            log.info("ASR ready")
        except Exception:
            self._model = None
            log.exception("ASR failed to load: participant speech will not be transcribed or risk-checked")
        finally:
            self._loaded.set()

    def _run(self, a16k):
        with self._lock, self.torch.inference_mode():
            inp = self.proc.apply_transcription_request(audio=a16k).to("cuda", self.torch.bfloat16)
            o = self._model.generate(**inp, max_new_tokens=400)
            return self.proc.decode(o[:, inp["input_ids"].shape[1]:], return_format="transcription_only")[0].strip()

    async def transcribe(self, a16k: np.ndarray) -> str:
        if a16k.size < 3200: return ""
        if self._model is None and not self._loaded.is_set():      # just after a restart: wait for the model, never skip
            await asyncio.to_thread(self._loaded.wait, LOAD_WAIT_S)
        if self._model is None:
            log.warning("ASR not available: %.1f s of speech was not transcribed or risk-checked", a16k.size / 16000); return ""
        out = []
        async with self._alock:
            for i in range(0, len(a16k), 16000 * 28):          # the model is trained on <= 30 s clips
                part = a16k[i:i + 16000 * 28]
                if part.size >= 3200: out.append(await asyncio.to_thread(self._run, part))
        return "".join(out).strip()


asr = ASR()


def resample(x, sr_from, sr_to):
    if sr_from == sr_to or x.size == 0: return x
    n = int(len(x) * sr_to / sr_from)
    return np.interp(np.arange(n) * sr_from / sr_to, np.arange(len(x)), x).astype(np.float32)


def trim_silence(a: np.ndarray, sr: int, thr=0.006, pad=0.2):
    """Return (trimmed audio, start offset s) or (empty, 0) when nothing voiced."""
    win = int(sr * 0.05)
    if a.size < win: return a[:0], 0.0
    e = np.sqrt(np.mean(a[: a.size // win * win].reshape(-1, win) ** 2, axis=1))
    idx = np.where(e > thr)[0]
    if idx.size < 3: return a[:0], 0.0
    s = max(0, idx[0] * win - int(pad * sr)); t = min(a.size, (idx[-1] + 1) * win + int(pad * sr))
    return a[s:t], s / sr
