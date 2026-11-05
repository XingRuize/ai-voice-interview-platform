import base64
import http.client
import io
import json
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

from test_support import install_requests_stub

install_requests_stub()
import web_app


class FakeSpeech:
    def __init__(self):
        self.synthesized = []

    def health(self):
        return {"asr": True, "tts": True}

    def transcribe(self, wav_path):
        return "嗯，我在听。 这是自动转写"

    def synthesize(self, text, output_path):
        self.synthesized.append(text)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(output_path), "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(16000)
            wav_file.writeframes(b"\x00\x00" * 160)


class FakeDialogue:
    def health(self):
        return True

    def runtime_status(self):
        return {"online": True, "processor": "cpu"}

    def decide(self, session, answer, question):
        return {"action": "next", "question": "", "reason": "test", "source": "qwen"}

    def live_cue(self, partial_text, question, prior):
        return {"cue": "listening", "reason": "test", "source": "qwen", "partial_text": partial_text}


def fake_ffmpeg(command, **kwargs):
    target = Path(command[-1])
    target.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(b"\x00\x00" * 320)
    return mock.Mock(returncode=0, stderr="")


class HandlerUtilityTests(unittest.TestCase):
    def handler(self, length, body=b""):
        handler = object.__new__(web_app.AppHandler)
        handler.headers = {"Content-Length": length, "X-Request-Id": "bad ! id"}
        handler.rfile = io.BytesIO(body)
        return handler

    def test_request_identifier_body_json_and_pin(self):
        handler = self.handler("7", b'{"x":1}')
        self.assertEqual(handler.request_identifier(), "badid")
        self.assertEqual(handler.read_json(), {"x": 1})
        self.assertTrue(handler.require_pin(f"pin={web_app.ADMIN_PIN}"))
        self.assertFalse(handler.require_pin("pin=wrong"))

    def test_read_body_validation(self):
        with self.assertRaisesRegex(ValueError, "有效的录音长度"):
            self.handler("not-a-number").read_body()
        with self.assertRaisesRegex(ValueError, "没有收到"):
            self.handler("0").read_body()
        with self.assertRaisesRegex(ValueError, "80MB"):
            self.handler(str(web_app.MAX_BODY + 1)).read_body()
        with self.assertRaisesRegex(ConnectionError, "上传中断"):
            self.handler("5", b"xx").read_body()

    def test_send_api_error_ignores_disconnected_client(self):
        handler = self.handler("1", b"x")
        handler.send_json = mock.Mock(side_effect=BrokenPipeError())
        with mock.patch("web_app.runtime_log") as log:
            handler.send_api_error("error")
        log.assert_called_once()


class HttpApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.originals = {
            "DATA_DIR": web_app.DATA_DIR,
            "LOG_DIR": web_app.LOG_DIR,
            "RUNTIME_LOG": web_app.RUNTIME_LOG,
            "BASE_DIR": web_app.BASE_DIR,
            "PUBLIC_DIR": web_app.PUBLIC_DIR,
            "SPEECH": web_app.SPEECH,
            "DIALOGUE": web_app.DIALOGUE,
        }
        web_app.DATA_DIR = self.root / "data"
        web_app.LOG_DIR = self.root / "logs"
        web_app.RUNTIME_LOG = web_app.LOG_DIR / "web_app.log"
        web_app.BASE_DIR = self.root
        web_app.PUBLIC_DIR = self.root / "public"
        web_app.DATA_DIR.mkdir()
        web_app.PUBLIC_DIR.mkdir()
        (web_app.PUBLIC_DIR / "index.html").write_text("INDEX", encoding="utf-8")
        (web_app.PUBLIC_DIR / "app.js").write_text("APP", encoding="utf-8")
        web_app.SPEECH = FakeSpeech()
        web_app.DIALOGUE = FakeDialogue()
        web_app.UPLOAD_LOCKS.clear()
        self.ffmpeg = mock.patch("web_app.subprocess.run", side_effect=fake_ffmpeg)
        self.ffmpeg.start()
        self.server = web_app.ThreadingHTTPServer(("127.0.0.1", 0), web_app.AppHandler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.ffmpeg.stop()
        for name, value in self.originals.items():
            setattr(web_app, name, value)
        web_app.UPLOAD_LOCKS.clear()
        self.temp.cleanup()

    def request(self, method, path, body=b"", headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        raw = response.read()
        result = {
            "status": response.status,
            "headers": dict(response.headers),
            "raw": raw,
            "content_type": response.getheader("Content-Type", ""),
        }
        if "application/json" in result["content_type"]:
            result["json"] = json.loads(raw.decode("utf-8"))
        connection.close()
        return result

    def create_session(self, *, demo=False, participant="P001"):
        result = self.request(
            "POST", "/api/sessions",
            json.dumps({"participant_id": participant, "consent": True, "demo": demo}).encode(),
            {"Content-Type": "application/json", "X-Request-Id": "create"},
        )
        self.assertEqual(result["status"], 201)
        return result["json"]

    def test_health_static_fallback_and_request_id(self):
        health = self.request("GET", "/api/health", headers={"X-Request-Id": "health-id"})
        self.assertEqual(health["status"], 200)
        self.assertEqual(health["json"]["services"]["dialogue_processor"], "cpu")
        self.assertEqual(health["json"]["server_version"], "1.3")
        self.assertEqual(health["headers"]["X-Request-Id"], "health-id")
        self.assertEqual(self.request("GET", "/")["raw"], b"INDEX")
        self.assertEqual(self.request("GET", "/missing-route")["raw"], b"INDEX")
        self.assertEqual(self.request("GET", "/app.js")["raw"], b"APP")
        self.assertEqual(self.request("GET", "/%2e%2e/settings.json")["status"], 403)

    def test_create_get_question_audio_and_missing_session(self):
        denied = self.request(
            "POST", "/api/sessions", json.dumps({"participant_id": "P"}).encode(),
            {"Content-Type": "application/json"},
        )
        self.assertEqual(denied["status"], 400)
        session = self.create_session()
        loaded = self.request("GET", f"/api/sessions/{session['session_id']}")
        self.assertEqual(loaded["json"]["participant_id"], "P001")
        self.assertEqual(self.request("GET", "/api/sessions/missing")["status"], 404)
        audio = self.request("GET", f"/api/sessions/{session['session_id']}/question/audio")
        self.assertEqual(audio["status"], 200)
        self.assertGreater(len(audio["raw"]), 44)
        again = self.request("GET", f"/api/sessions/{session['session_id']}/question/audio")
        self.assertEqual(again["status"], 200)
        self.assertEqual(len(web_app.SPEECH.synthesized), 1)

    def test_backchannel_audio_validation_and_cache(self):
        self.assertEqual(self.request("GET", "/api/backchannel/audio?key=bad")["status"], 404)
        result = self.request("GET", "/api/backchannel/audio?key=listening")
        self.assertEqual(result["status"], 200)
        self.assertGreater(len(result["raw"]), 44)
        self.request("GET", "/api/backchannel/audio?key=listening")
        self.assertEqual(len(web_app.SPEECH.synthesized), 1)

    def test_audio_upload_answer_admin_export_and_audio(self):
        session = self.create_session()
        sid = session["session_id"]
        backchannels = base64.b64encode(json.dumps([
            {"key": "listening", "at_seconds": 0.5}
        ]).encode()).decode()
        upload = self.request(
            "POST", f"/api/sessions/{sid}/audio", b"browser-audio",
            {
                "Content-Type": "audio/webm",
                "X-Backchannels": backchannels,
                "X-Upload-Id": "upload-1",
            },
        )
        self.assertEqual(upload["status"], 200)
        self.assertEqual(upload["json"]["asr_text"], "这是自动转写")
        duplicate = self.request(
            "POST", f"/api/sessions/{sid}/audio", b"same",
            {"Content-Type": "audio/webm", "X-Upload-Id": "upload-1"},
        )
        self.assertEqual(duplicate["json"]["asr_text"], "这是自动转写")
        answer = self.request(
            "POST", f"/api/sessions/{sid}/answer",
            json.dumps({"corrected_text": "人工确认后的完整回答"}).encode(),
            {"Content-Type": "application/json"},
        )
        self.assertEqual(answer["status"], 200)
        self.assertEqual(answer["json"]["response_count"], 1)

        self.assertEqual(self.request("GET", "/api/admin/sessions?pin=wrong")["status"], 403)
        listing = self.request("GET", f"/api/admin/sessions?pin={web_app.ADMIN_PIN}")
        self.assertEqual(len(listing["json"]["sessions"]), 1)
        detail = self.request("GET", f"/api/admin/session/{sid}?pin={web_app.ADMIN_PIN}")
        self.assertEqual(detail["json"]["responses"][0]["corrected_text"], "人工确认后的完整回答")
        exported = self.request("GET", f"/api/admin/export/{sid}.csv?pin={web_app.ADMIN_PIN}")
        self.assertEqual(exported["status"], 200)
        self.assertIn("attachment", exported["headers"]["Content-Disposition"])
        audio_name = detail["json"]["responses"][0]["audio_file"]
        stored_audio = self.request(
            "GET", f"/api/admin/audio/{sid}/{audio_name}?pin={web_app.ADMIN_PIN}"
        )
        self.assertEqual(stored_audio["status"], 200)

    def test_answer_requires_audio_and_invalid_upload_paths(self):
        session = self.create_session()
        sid = session["session_id"]
        no_audio = self.request(
            "POST", f"/api/sessions/{sid}/answer",
            json.dumps({"corrected_text": "回答"}).encode(), {"Content-Type": "application/json"},
        )
        self.assertEqual(no_audio["status"], 400)
        empty_text = self.request(
            "POST", f"/api/sessions/{sid}/answer",
            json.dumps({"corrected_text": ""}).encode(), {"Content-Type": "application/json"},
        )
        self.assertEqual(empty_text["status"], 400)
        missing = self.request(
            "POST", "/api/sessions/missing/audio", b"x", {"Content-Type": "audio/ogg"}
        )
        self.assertEqual(missing["status"], 400)

    def test_live_check_enabled_disabled_and_cleanup(self):
        session = self.create_session()
        sid = session["session_id"]
        prior = base64.b64encode(json.dumps(["listening", "bad"]).encode()).decode()
        result = self.request(
            "POST", f"/api/sessions/{sid}/live-check", b"snippet",
            {"Content-Type": "audio/webm", "X-Prior-Cues": prior},
        )
        self.assertEqual(result["status"], 200)
        self.assertEqual(result["json"]["cue"], "listening")
        self.assertEqual(result["json"]["text"], web_app.BACKCHANNELS["listening"])
        deadline = time.time() + 1
        while list(web_app.session_path(sid).glob(".live_*")) and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(list(web_app.session_path(sid).glob(".live_*")), [])

        old = web_app.SETTINGS["realtime_semantic_enabled"]
        web_app.SETTINGS["realtime_semantic_enabled"] = False
        try:
            disabled = self.request(
                "POST", f"/api/sessions/{sid}/live-check", b"snippet",
                {"Content-Type": "audio/webm"},
            )
        finally:
            web_app.SETTINGS["realtime_semantic_enabled"] = old
        self.assertEqual(disabled["json"]["cue"], "none")

    def test_demo_flow_filters_admin_listing(self):
        session = self.create_session(demo=True, participant="DEMO_X")
        sid = session["session_id"]
        cue = self.request(
            "POST", f"/api/sessions/{sid}/demo-live-cue",
            json.dumps({"partial_text": "我需要一些时间组织语言", "prior_keys": ["bad"]}).encode(),
            {"Content-Type": "application/json"},
        )
        self.assertEqual(cue["status"], 200)
        answer = self.request(
            "POST", f"/api/sessions/{sid}/demo-answer",
            json.dumps({"corrected_text": "演示回答", "backchannels": ["listening", "bad"]}).encode(),
            {"Content-Type": "application/json"},
        )
        self.assertEqual(answer["status"], 200)
        listing = self.request("GET", f"/api/admin/sessions?pin={web_app.ADMIN_PIN}")
        self.assertEqual(listing["json"]["sessions"], [])
        bad_demo = self.request(
            "POST", f"/api/sessions/{sid}/demo-live-cue",
            json.dumps({"partial_text": ""}).encode(), {"Content-Type": "application/json"},
        )
        self.assertEqual(bad_demo["status"], 400)

    def test_list_sessions_skips_invalid_test_and_demo_records(self):
        normal = self.create_session(participant="P009")
        self.create_session(participant="TEST_SKIP")
        self.create_session(participant="DEMO_SKIP", demo=True)
        broken = web_app.DATA_DIR / "broken"
        broken.mkdir()
        (broken / "interview.json").write_text("not-json", encoding="utf-8")
        rows = web_app.AppHandler.list_sessions(object.__new__(web_app.AppHandler))
        self.assertEqual([row["session_id"] for row in rows], [normal["session_id"]])


class RunEntrypointTests(unittest.TestCase):
    def test_run_starts_and_closes_server(self):
        fake_server = mock.Mock()
        fake_server.serve_forever.side_effect = KeyboardInterrupt()
        fake_timer = mock.Mock()
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(
            web_app, "DATA_DIR", Path(temp) / "data"
        ), mock.patch("web_app.ThreadingHTTPServer", return_value=fake_server), mock.patch(
            "web_app.threading.Timer", return_value=fake_timer
        ), mock.patch("web_app.runtime_log") as log:
            web_app.run()
        fake_timer.start.assert_called_once()
        fake_server.serve_forever.assert_called_once()
        fake_server.server_close.assert_called_once()
        self.assertEqual(log.call_args_list[0].args[0], "SERVER_START")
        self.assertEqual(log.call_args_list[-1].args[0], "SERVER_STOP")


if __name__ == "__main__":
    unittest.main()
