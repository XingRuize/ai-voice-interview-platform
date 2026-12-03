"""Speech service gateways and backchannel text utilities."""

import base64
import json
import re
import threading
import wave

import requests

from .config import SETTINGS

class SpeechServices:
    def __init__(self, settings=None):
        self.settings = settings or SETTINGS
        self.asr_url = self.settings["asr_url"].rstrip("/")
        self.tts_url = self.settings["tts_url"].rstrip("/")
        self.timeout = int(self.settings.get("service_timeout_seconds", 180))

    def health(self):
        result = {}
        for name, url in (("asr", self.asr_url), ("tts", self.tts_url)):
            try:
                result[name] = requests.get(url + "/docs", timeout=3).ok
            except requests.RequestException:
                result[name] = False
        return result

    def transcribe(self, wav_path):
        with wav_path.open("rb") as f:
            response = requests.post(
                self.asr_url + "/v1/audio/transcriptions",
                files={"file": (wav_path.name, f, "audio/wav")},
                data={"model": self.settings.get("asr_model", "sensevoice")},
                timeout=self.timeout,
            )
        response.raise_for_status()
        payload = response.json()
        value = payload.get("text") or payload.get("transcript") or ""
        if isinstance(value, list):
            value = "".join(str(item) for item in value)
        return str(value).strip()

    def synthesize(self, text, output_path):
        response = requests.post(
            self.tts_url + "/inference_sft",
            data={"tts_text": text, "spk_id": self.settings.get("tts_speaker", "中文女")},
            timeout=self.timeout,
        )
        response.raise_for_status()
        with wave.open(str(output_path), "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(int(self.settings.get("tts_sample_rate", 22050)))
            wav_file.writeframes(response.content)


SPEECH = SpeechServices()
LOCK = threading.RLock()
UPLOAD_LOCKS = {}
BACKCHANNELS = {
    "listening": "嗯，我在听。",
    "take_time": "没关系，您可以慢慢组织。",
    "continue": "好的，请继续。",
    "thanks": "谢谢您愿意说明这些。",
    "mm": "嗯嗯。",
}


def decode_backchannels(encoded):
    if not encoded:
        return []
    try:
        raw = base64.b64decode(encoded).decode("utf-8")
        rows = json.loads(raw)
        if not isinstance(rows, list):
            return []
        clean = []
        for row in rows[:5]:
            key = str(row.get("key", ""))
            if key in BACKCHANNELS:
                clean.append({
                    "key": key, "text": BACKCHANNELS[key],
                    "at_seconds": round(float(row.get("at_seconds", 0)), 3),
                    "semantic_source": str(row.get("semantic_source", "timer"))[:20],
                    "semantic_reason": str(row.get("semantic_reason", ""))[:160],
                    "partial_text": str(row.get("partial_text", ""))[-300:],
                })
        return clean
    except (ValueError, TypeError, json.JSONDecodeError):
        return []


def remove_backchannel_echo(text, backchannels):
    cleaned = text
    for row in backchannels:
        phrase = row.get("text", "")
        if phrase:
            cleaned = cleaned.replace(phrase, "")
            cleaned = cleaned.replace(phrase.replace("，", "").replace("。", ""), "")
    return re.sub(r"\s+", " ", cleaned).strip(" ，。")

