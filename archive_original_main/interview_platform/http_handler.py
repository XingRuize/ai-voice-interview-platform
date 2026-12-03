"""HTTP transport and route handlers for the local interview application."""

import json
import mimetypes
import re
import shutil
import traceback
import uuid
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import requests

from .audio_workflow import AUDIO_WORKFLOW
from .config import ADMIN_PIN, MAX_BODY, PUBLIC_DIR
from .diagnostics import runtime_log
from .session_service import SESSION_SERVICE

class AppHandler(BaseHTTPRequestHandler):
    """HTTP transport. Business dependencies are replaceable class attributes."""

    server_version = "ClinicalInterview/1.0"
    admin_pin = ADMIN_PIN
    max_body = MAX_BODY
    public_dir = PUBLIC_DIR
    audio_workflow = AUDIO_WORKFLOW
    session_service = SESSION_SERVICE

    def request_identifier(self):
        value = getattr(self, "_request_id", "") or self.headers.get("X-Request-Id", "")
        self._request_id = re.sub(r"[^A-Za-z0-9_.-]", "", value)[:64] or uuid.uuid4().hex[:12]
        return self._request_id

    def log_message(self, fmt, *args):
        runtime_log("HTTP", self.request_identifier(), fmt % args)

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Request-Id", self.request_identifier())
        self.end_headers()
        self.wfile.write(body)

    def send_api_error(self, message, status=500):
        try:
            self.send_json(
                {"error": str(message), "request_id": self.request_identifier()}, status
            )
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            runtime_log("CLIENT_DISCONNECTED", self.request_identifier())

    def read_body(self):
        raw_size = self.headers.get("Content-Length", "")
        try:
            size = int(raw_size)
        except (TypeError, ValueError):
            raise ValueError("浏览器没有提供有效的录音长度")
        if size <= 0:
            raise ValueError("没有收到录音数据")
        if size > self.max_body:
            raise ValueError("上传文件超过80MB限制")
        body = self.rfile.read(size)
        if len(body) != size:
            raise ConnectionError(f"录音上传中断：预计{size}字节，实际收到{len(body)}字节")
        return body

    def read_json(self):
        raw = self.read_body()
        return json.loads(raw.decode("utf-8")) if raw else {}

    def serve_file(self, path, download_name=None):
        if not path.exists() or not path.is_file():
            return self.send_error(404)
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(path.stat().st_size))
        if download_name:
            self.send_header(
                "Content-Disposition", f'attachment; filename="{download_name}"'
            )
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with path.open("rb") as f:
            shutil.copyfileobj(f, self.wfile)

    def require_pin(self, query):
        return parse_qs(query).get("pin", [""])[0] == self.admin_pin

    def do_GET(self):
        self.request_identifier()
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if path == "/api/health":
                services = self.audio_workflow.speech.health()
                runtime = self.audio_workflow.dialogue.runtime_status()
                services["dialogue"] = runtime["online"]
                services["dialogue_processor"] = runtime["processor"]
                services["dialogue_fallback"] = True
                return self.send_json({
                    "ok": True,
                    "services": services,
                    "server_version": "1.3",
                    "request_id": self.request_identifier(),
                })
            if path == "/api/backchannel/audio":
                key = parse_qs(parsed.query).get("key", [""])[0]
                return self.get_backchannel_audio(key)
            if path.startswith("/api/sessions/") and path.endswith("/question/audio"):
                session_id = path.split("/")[3]
                return self.get_question_audio(session_id)
            if path.startswith("/api/sessions/"):
                session_id = path.split("/")[3]
                session = self.session_service.get_public(session_id)
                if not session:
                    return self.send_json({"error": "访谈不存在"}, 404)
                return self.send_json(session)
            if path == "/api/admin/sessions":
                if not self.require_pin(parsed.query):
                    return self.send_json({"error": "管理员PIN错误"}, 403)
                return self.send_json({"sessions": self.session_service.list_sessions()})
            if path.startswith("/api/admin/session/"):
                if not self.require_pin(parsed.query):
                    return self.send_json({"error": "管理员PIN错误"}, 403)
                session_id = path.split("/")[4]
                session = self.session_service.get_raw(session_id)
                return self.send_json(session or {"error": "访谈不存在"}, 200 if session else 404)
            if path.startswith("/api/admin/export/"):
                if not self.require_pin(parsed.query):
                    return self.send_json({"error": "管理员PIN错误"}, 403)
                session_id = Path(path).stem
                export = self.session_service.path_for(session_id) / "interview.csv"
                return self.serve_file(export, f"{session_id}.csv")
            if path.startswith("/api/admin/audio/"):
                if not self.require_pin(parsed.query):
                    return self.send_json({"error": "管理员PIN错误"}, 403)
                parts = path.split("/")
                if len(parts) < 6:
                    return self.send_error(404)
                session_id = parts[4]
                filename = Path(parts[5]).name
                folder = self.session_service.path_for(session_id).resolve()
                target = (folder / filename).resolve()
                if folder not in target.parents:
                    return self.send_error(403)
                return self.serve_file(target)
            return self.serve_static(path)
        except Exception as exc:
            runtime_log("GET_ERROR", self.request_identifier(), f"{path}: {exc}")
            self.send_api_error(str(exc), 500)

    def do_POST(self):
        self.request_identifier()
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        runtime_log(
            "POST_START", self.request_identifier(),
            f"{path} bytes={self.headers.get('Content-Length', 'unknown')}",
        )
        try:
            if path == "/api/sessions":
                return self.create_session(self.read_json())
            if path.startswith("/api/sessions/") and path.endswith("/audio"):
                session_id = path.split("/")[3]
                return self.upload_audio(
                    session_id, self.read_body(), self.headers.get("Content-Type", ""),
                    self.headers.get("X-Backchannels", ""),
                    self.headers.get("X-Upload-Id", ""),
                )
            if path.startswith("/api/sessions/") and path.endswith("/live-check"):
                session_id = path.split("/")[3]
                return self.live_check(
                    session_id, self.read_body(), self.headers.get("Content-Type", ""),
                    self.headers.get("X-Prior-Cues", ""),
                )
            if path.startswith("/api/sessions/") and path.endswith("/demo-live-cue"):
                session_id = path.split("/")[3]
                return self.demo_live_cue(session_id, self.read_json())
            if path.startswith("/api/sessions/") and path.endswith("/demo-answer"):
                session_id = path.split("/")[3]
                return self.submit_demo_answer(session_id, self.read_json())
            if path.startswith("/api/sessions/") and path.endswith("/answer"):
                session_id = path.split("/")[3]
                return self.submit_answer(session_id, self.read_json())
            return self.send_error(404)
        except ValueError as exc:
            runtime_log("POST_REJECTED", self.request_identifier(), f"{path}: {exc}")
            self.send_api_error(str(exc), 400)
        except requests.RequestException as exc:
            runtime_log("MODEL_REQUEST_ERROR", self.request_identifier(), f"{path}: {exc}")
            self.send_api_error(f"本地语音模型调用失败：{exc}", 503)
        except Exception as exc:
            runtime_log("POST_ERROR", self.request_identifier(), f"{path}: {exc}")
            runtime_log("TRACEBACK", self.request_identifier(), traceback.format_exc())
            self.send_api_error(str(exc), 500)

    def create_session(self, payload):
        self.send_json(self.session_service.create(payload), 201)

    def get_question_audio(self, session_id):
        path = self.audio_workflow.question_audio(session_id)
        if path is None:
            return self.send_error(404)
        self.serve_file(path)

    def get_backchannel_audio(self, key):
        path = self.audio_workflow.backchannel_audio(key)
        if path is None:
            return self.send_error(404)
        self.serve_file(path)

    def live_check(self, session_id, body, content_type, encoded_prior=""):
        result = self.audio_workflow.live_check(
            session_id, body, content_type, encoded_prior
        )
        return self.send_json(result)

    def demo_live_cue(self, session_id, payload):
        return self.send_json(self.audio_workflow.demo_live_cue(session_id, payload))

    def upload_audio(
        self, session_id, body, content_type, encoded_backchannels="", upload_id=""
    ):
        request_id = self.request_identifier()
        result = self.audio_workflow.upload_audio(
            session_id,
            body,
            content_type,
            encoded_backchannels,
            upload_id,
            request_id,
        )
        result["request_id"] = request_id
        return self.send_json(result)

    def submit_answer(self, session_id, payload):
        self.send_json(self.session_service.submit_answer(session_id, payload))

    def submit_demo_answer(self, session_id, payload):
        self.send_json(self.session_service.submit_demo_answer(session_id, payload))

    def serve_static(self, path):
        relative = "index.html" if path in ("/", "/admin") else path.lstrip("/")
        target = (self.public_dir / relative).resolve()
        if self.public_dir.resolve() not in target.parents and target != self.public_dir.resolve():
            return self.send_error(403)
        if not target.exists():
            target = self.public_dir / "index.html"
        self.serve_file(target)
