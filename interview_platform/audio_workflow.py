"""Audio conversion and interview-audio workflows independent of HTTP."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import subprocess
import threading
import uuid
import wave
from pathlib import Path

from .config import BASE_DIR, SETTINGS
from .diagnostics import runtime_log
from .interview_flow import DIALOGUE
from .session_store import (
    current_question,
    load_session,
    safe_part,
    save_session,
    session_path,
)
from .speech import BACKCHANNELS, LOCK, SPEECH, UPLOAD_LOCKS, decode_backchannels
from .speech import remove_backchannel_echo


class FFmpegAudioConverter:
    """Convert browser audio into the PCM WAV format expected by ASR."""

    def __init__(self, settings=None, runner=None):
        self.settings = settings or SETTINGS
        self.runner = runner or subprocess.run

    def _command(self, source, output, quiet=False):
        command = ["ffmpeg", "-y"]
        if quiet:
            command.extend(["-loglevel", "error"])
        command.extend([
            "-i", str(source), "-ac", "1", "-ar",
            str(self.settings.get("sample_rate", 16000)),
            "-c:a", "pcm_s16le", str(output),
        ])
        return command

    def convert_live(self, source, output):
        completed = self.runner(
            self._command(source, output, quiet=True),
            capture_output=True,
            text=True,
            timeout=60,
        )
        if completed.returncode != 0:
            raise RuntimeError("实时录音片段转换失败")
        return completed

    def convert_answer(self, source, output):
        completed = self.runner(
            self._command(source, output),
            capture_output=True,
            text=True,
            timeout=120,
        )
        if completed.returncode != 0:
            raise RuntimeError("录音格式转换失败，请确认已安装FFmpeg")
        return completed

    def duration_seconds(self, wav_path):
        with wave.open(str(wav_path), "rb") as wav_file:
            return wav_file.getnframes() / float(wav_file.getframerate())


class AudioWorkflow:
    """Orchestrate audio files, speech services and live semantic cues."""

    def __init__(
        self,
        *,
        settings=None,
        speech=None,
        dialogue=None,
        base_dir=None,
        converter=None,
        load_session_fn=load_session,
        save_session_fn=save_session,
        session_path_fn=session_path,
        current_question_fn=current_question,
        state_lock=None,
        upload_locks=None,
        logger=runtime_log,
    ):
        self.settings = settings or SETTINGS
        self.speech = speech or SPEECH
        self.dialogue = dialogue or DIALOGUE
        self.base_dir = Path(base_dir or BASE_DIR)
        self.converter = converter or FFmpegAudioConverter(self.settings)
        self.load_session = load_session_fn
        self.save_session = save_session_fn
        self.session_path = session_path_fn
        self.current_question = current_question_fn
        self.state_lock = state_lock or LOCK
        self.upload_locks = upload_locks if upload_locks is not None else UPLOAD_LOCKS
        self.log = logger

    def _extension(self, content_type):
        if "webm" in content_type:
            return ".webm"
        if "ogg" in content_type:
            return ".ogg"
        return ".bin"

    def question_audio(self, session_id):
        session = self.load_session(session_id)
        if not session:
            return None
        question = self.current_question(session)
        if not question:
            return None
        filename = f"question_{self._safe_part(question['id'])}.wav"
        path = self.session_path(session_id) / filename
        if not path.exists():
            self.speech.synthesize(question["text"], path)
        return path

    def backchannel_audio(self, key):
        if not self.settings.get("realtime_backchannels", True) or key not in BACKCHANNELS:
            return None
        folder = self.base_dir / "cache" / "backchannels"
        folder.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256((key + BACKCHANNELS[key]).encode("utf-8")).hexdigest()[:12]
        path = folder / f"{key}_{digest}.wav"
        if not path.exists():
            self.speech.synthesize(BACKCHANNELS[key], path)
        return path

    def live_check(self, session_id, body, content_type, encoded_prior=""):
        session = self.load_session(session_id)
        if not session or session.get("completed"):
            raise ValueError("访谈不存在或已经结束")
        if not self.settings.get("realtime_semantic_enabled", True):
            return {"cue": "none", "reason": "实时语义回应已关闭"}
        if not body:
            raise ValueError("没有收到实时录音片段")
        prior_keys = self._decode_prior_keys(encoded_prior)
        token = uuid.uuid4().hex[:10]
        folder = self.session_path(session_id)
        source = folder / f".live_{token}{self._extension(content_type)}"
        wav_path = folder / f".live_{token}.wav"
        try:
            source.write_bytes(body)
            self.converter.convert_live(source, wav_path)
            partial_text = self.speech.transcribe(wav_path)
            prior_rows = [
                {"text": BACKCHANNELS[key]} for key in prior_keys if key in BACKCHANNELS
            ]
            partial_text = remove_backchannel_echo(partial_text, prior_rows)
            question = self.current_question(session) or {}
            result = self.dialogue.live_cue(
                partial_text, question.get("text", ""), prior_keys
            )
            if result.get("cue") not in BACKCHANNELS:
                result["cue"] = "none"
            if result.get("cue") != "none":
                result["text"] = BACKCHANNELS[result["cue"]]
            return result
        finally:
            source.unlink(missing_ok=True)
            wav_path.unlink(missing_ok=True)

    def demo_live_cue(self, session_id, payload):
        session = self.load_session(session_id)
        if not session or session.get("completed") or not session.get("is_demo"):
            raise ValueError("演示会话不存在或已经结束")
        partial_text = str(payload.get("partial_text", "")).strip()
        if not partial_text:
            raise ValueError("请先填入一段示例回答")
        prior_keys = payload.get("prior_keys", [])
        if not isinstance(prior_keys, list):
            prior_keys = []
        prior_keys = [key for key in prior_keys if key in BACKCHANNELS]
        question = self.current_question(session) or {}
        result = self.dialogue.live_cue(partial_text, question.get("text", ""), prior_keys)
        if result.get("cue") not in BACKCHANNELS:
            result["cue"] = "none"
        if result.get("cue") != "none":
            result["text"] = BACKCHANNELS[result["cue"]]
        return result

    def upload_audio(
        self,
        session_id,
        body,
        content_type,
        encoded_backchannels="",
        upload_id="",
        request_id="-",
    ):
        with self.state_lock:
            upload_lock = self.upload_locks.setdefault(session_id, threading.Lock())
        with upload_lock:
            return self.process_audio_upload(
                session_id,
                body,
                content_type,
                encoded_backchannels,
                upload_id,
                request_id,
            )

    def process_audio_upload(
        self,
        session_id,
        body,
        content_type,
        encoded_backchannels="",
        upload_id="",
        request_id="-",
    ):
        session = self.load_session(session_id)
        if not session or session.get("completed"):
            raise ValueError("访谈不存在或已经结束")
        if not body:
            raise ValueError("没有收到录音")
        upload_id = self._clean_upload_id(upload_id)
        pending = session.get("pending_audio") or {}
        if upload_id and pending.get("upload_id") == upload_id:
            self.log("AUDIO_DUPLICATE", request_id, f"session={session_id}")
            return {
                "asr_text": pending.get("asr_text", ""),
                "duration_seconds": pending.get("audio_duration_seconds", 0),
            }
        turn = len(session.get("responses", [])) + 1
        folder = self.session_path(session_id)
        source = folder / f"answer_{turn:03d}{self._extension(content_type)}"
        wav_path = folder / f"answer_{turn:03d}.wav"
        source.write_bytes(body)
        self.log(
            "AUDIO_RECEIVED",
            request_id,
            f"session={session_id} turn={turn} bytes={len(body)} type={content_type}",
        )
        try:
            self.converter.convert_answer(source, wav_path)
        except RuntimeError:
            self.log("FFMPEG_ERROR", request_id, f"session={session_id} turn={turn}")
            raise
        self.log("ASR_START", request_id, f"session={session_id} turn={turn}")
        raw_asr_text = self.speech.transcribe(wav_path)
        backchannels = decode_backchannels(encoded_backchannels)
        asr_text = remove_backchannel_echo(raw_asr_text, backchannels)
        duration = self.converter.duration_seconds(wav_path)
        session["pending_audio"] = {
            "upload_id": upload_id,
            "audio_file": wav_path.name,
            "source_audio_file": source.name,
            "audio_duration_seconds": round(duration, 3),
            "raw_asr_text": raw_asr_text,
            "asr_text": asr_text,
            "backchannels": backchannels,
        }
        with self.state_lock:
            self.save_session(session)
        self.log(
            "AUDIO_READY",
            request_id,
            f"session={session_id} turn={turn} duration={round(duration, 3)}",
        )
        return {"asr_text": asr_text, "duration_seconds": round(duration, 3)}

    def _decode_prior_keys(self, encoded_prior):
        try:
            prior_keys = json.loads(base64.b64decode(encoded_prior).decode("utf-8"))
            return prior_keys if isinstance(prior_keys, list) else []
        except (ValueError, TypeError, json.JSONDecodeError):
            return []

    def _safe_part(self, value):
        return safe_part(value)

    def _clean_upload_id(self, value):
        return re.sub(r"[^A-Za-z0-9_.-]", "", value)[:80]


AUDIO_WORKFLOW = AudioWorkflow()
