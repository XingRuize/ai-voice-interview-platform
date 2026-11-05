import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from test_support import install_requests_stub

install_requests_stub()
import web_app


class FakeResponse:
    def __init__(self, payload=None, *, ok=True, content=b"", error=None):
        self.payload = payload or {}
        self.ok = ok
        self.content = content
        self.error = error

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.error:
            raise self.error


def session_for_decision(**updates):
    value = {
        "core_index": 1,
        "followups_for_core": 0,
        "pending": [],
        "responses": [],
        "is_demo": False,
    }
    value.update(updates)
    return value


class RuntimeLogTests(unittest.TestCase):
    def test_runtime_log_sanitizes_newlines(self):
        with tempfile.TemporaryDirectory() as temp:
            old_dir, old_log = web_app.LOG_DIR, web_app.RUNTIME_LOG
            web_app.LOG_DIR = Path(temp)
            web_app.RUNTIME_LOG = Path(temp) / "runtime.log"
            try:
                web_app.runtime_log("EVENT", "req", "line1\nline2")
                text = web_app.RUNTIME_LOG.read_text(encoding="utf-8")
            finally:
                web_app.LOG_DIR, web_app.RUNTIME_LOG = old_dir, old_log
        self.assertIn("[req] EVENT line1 line2", text)
        self.assertEqual(len(text.splitlines()), 1)


class DialogueModelTests(unittest.TestCase):
    def test_init_health_and_runtime_status(self):
        model = web_app.DialogueModel()
        self.assertTrue(model.url.startswith("http"))
        model.enabled = False
        self.assertFalse(model.health())

        model.enabled = True
        with mock.patch.object(web_app.requests, "get", return_value=FakeResponse(ok=True)):
            self.assertTrue(model.health())
        with mock.patch.object(
            web_app.requests, "get", side_effect=web_app.requests.RequestException("down")
        ):
            self.assertFalse(model.health())

        with mock.patch.object(model, "health", return_value=False):
            self.assertEqual(model.runtime_status()["processor"], "offline")
        with mock.patch.object(model, "health", return_value=True), mock.patch.object(
            web_app.requests, "get", return_value=FakeResponse({"models": []})
        ):
            self.assertEqual(model.runtime_status()["processor"], "not_loaded")
        with mock.patch.object(model, "health", return_value=True), mock.patch.object(
            web_app.requests, "get",
            return_value=FakeResponse({"models": [{"model": model.model, "size_vram": 1024}]})
        ):
            status = model.runtime_status()
            self.assertEqual(status["processor"], "gpu")
            self.assertEqual(status["vram_bytes"], 1024)
        with mock.patch.object(model, "health", return_value=True), mock.patch.object(
            web_app.requests, "get",
            return_value=FakeResponse({"models": [{"model": model.model, "size_vram": 0}]})
        ):
            self.assertEqual(model.runtime_status()["processor"], "cpu")
        with mock.patch.object(model, "health", return_value=True), mock.patch.object(
            web_app.requests, "get", side_effect=ValueError("bad payload")
        ):
            self.assertEqual(model.runtime_status()["processor"], "unknown")

    def test_chat_json_builds_constrained_request(self):
        model = web_app.DialogueModel()
        response = FakeResponse({"message": {"content": '{"action":"next"}'}})
        with mock.patch.object(web_app.requests, "post", return_value=response) as post:
            parsed, raw = model._chat_json("system", "prompt", {"type": "object"}, timeout=9, num_predict=12)
        self.assertEqual(parsed["action"], "next")
        self.assertEqual(raw, '{"action":"next"}')
        kwargs = post.call_args.kwargs
        self.assertEqual(kwargs["timeout"], 9)
        self.assertFalse(kwargs["json"]["stream"])
        self.assertIn("/no_think", kwargs["json"]["messages"][1]["content"])
        self.assertEqual(kwargs["json"]["options"]["num_predict"], 12)

    def test_decide_disabled_next_and_valid_followup(self):
        model = web_app.DialogueModel()
        question = {"id": "q1", "text": "当前问题", "section": "S", "allow_followup": True}
        model.enabled = False
        self.assertIsNone(model.decide(session_for_decision(), "回答", question))

        model.enabled = True
        with mock.patch.object(model, "_chat_json", return_value=(
            {"action": "next", "followup_type": "none", "focus_quote": "", "reason": "完整"},
            "raw",
        )):
            result = model.decide(session_for_decision(), "完整回答", question)
        self.assertEqual(result["action"], "next")
        self.assertEqual(result["source"], "qwen")
        self.assertEqual(result["question"], web_app.QUESTIONS[1]["text"])

        answer = "我当时不知道怎么组织语言，所以停了很久"
        with mock.patch.object(model, "_chat_json", return_value=(
            {"action": "followup", "followup_type": "detail", "focus_quote": "不知道怎么组织语言", "reason": "表达不清"},
            "raw",
        )):
            result = model.decide(session_for_decision(), answer, question)
        self.assertEqual(result["action"], "followup")
        self.assertEqual(result["followup_type"], "COMMUNICATION")
        self.assertIn("不知道怎么组织语言", result["question"])

    def test_decide_rejects_invalid_model_output_and_followup_when_disallowed(self):
        model = web_app.DialogueModel()
        question = {"id": "q1", "text": "当前问题", "section": "S", "allow_followup": True}
        with mock.patch.object(model, "_chat_json", return_value=(
            {"action": "bad", "followup_type": "none", "focus_quote": "", "reason": ""},
            "raw",
        )):
            with self.assertRaisesRegex(ValueError, "格式不合格"):
                model.decide(session_for_decision(), "回答", question)
        with mock.patch.object(model, "_chat_json", return_value=(
            {"action": "followup", "followup_type": "detail", "focus_quote": "不存在", "reason": ""},
            "raw",
        )):
            with self.assertRaisesRegex(ValueError, "没有引用"):
                model.decide(session_for_decision(), "真实回答", question)
        with mock.patch.object(model, "_chat_json", return_value=(
            {"action": "followup", "followup_type": "detail", "focus_quote": "真实回答", "reason": ""},
            "raw",
        )):
            result = model.decide(
                session_for_decision(followups_for_core=99), "真实回答", question
            )
        self.assertEqual(result["action"], "next")

    def test_live_cue_rules_model_dedup_and_fallback(self):
        model = web_app.DialogueModel()
        model.enabled = False
        self.assertEqual(model.live_cue("很短", "问题", [])["cue"], "none")
        model.enabled = True
        with mock.patch.object(model, "_chat_json", return_value=(
            {"cue": "listening", "reason": "普通叙述"}, "raw"
        )):
            result = model.live_cue("这是一段长度足够的普通叙述内容", "问题", ["listening"])
        self.assertEqual(result["cue"], "none")
        with mock.patch.object(model, "_chat_json", side_effect=ValueError("invalid")):
            result = model.live_cue("我真的不知道怎么表达这件事情", "问题", [])
        self.assertEqual(result["cue"], "take_time")
        with mock.patch.object(model, "_chat_json", side_effect=ValueError("invalid")):
            result = model.live_cue("这是一段普通而完整的叙述内容", "问题", [])
        self.assertEqual(result["cue"], "none")


class SpeechServiceTests(unittest.TestCase):
    def test_init_and_health(self):
        service = web_app.SpeechServices()
        responses = [FakeResponse(ok=True), web_app.requests.RequestException("down")]

        def get(*args, **kwargs):
            value = responses.pop(0)
            if isinstance(value, Exception):
                raise value
            return value

        with mock.patch.object(web_app.requests, "get", side_effect=get):
            self.assertEqual(service.health(), {"asr": True, "tts": False})

    def test_transcribe_accepts_text_list_and_transcript(self):
        service = web_app.SpeechServices()
        with tempfile.TemporaryDirectory() as temp:
            wav_path = Path(temp) / "input.wav"
            wav_path.write_bytes(b"RIFF-test")
            with mock.patch.object(
                web_app.requests, "post", return_value=FakeResponse({"text": ["你", "好"]})
            ) as post:
                self.assertEqual(service.transcribe(wav_path), "你好")
            self.assertEqual(post.call_args.kwargs["data"]["model"], web_app.SETTINGS["asr_model"])
            with mock.patch.object(
                web_app.requests, "post", return_value=FakeResponse({"transcript": " 测试 "})
            ):
                self.assertEqual(service.transcribe(wav_path), "测试")

    def test_synthesize_writes_valid_wave(self):
        service = web_app.SpeechServices()
        pcm = b"\x00\x00" * 100
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(
            web_app.requests, "post", return_value=FakeResponse(content=pcm)
        ) as post:
            output = Path(temp) / "tts.wav"
            service.synthesize("你好", output)
            with wave.open(str(output), "rb") as wav_file:
                self.assertEqual(wav_file.getnchannels(), 1)
                self.assertEqual(wav_file.getsampwidth(), 2)
                self.assertEqual(wav_file.getnframes(), 100)
            self.assertEqual(post.call_args.kwargs["data"]["tts_text"], "你好")


if __name__ == "__main__":
    unittest.main()
