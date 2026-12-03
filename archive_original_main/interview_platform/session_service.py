"""Session use cases independent of HTTP request and response mechanics."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path

from .config import DATA_DIR, SETTINGS
from .interview_flow import DIALOGUE, advance_session
from .session_store import load_session, now_iso, public_session, safe_part, save_session
from .session_store import session_path
from .speech import BACKCHANNELS, LOCK


class SessionService:
    """Create, advance, query and list persisted interview sessions."""

    def __init__(
        self,
        *,
        settings=None,
        data_dir=None,
        dialogue=None,
        state_lock=None,
        load_session_fn=load_session,
        save_session_fn=save_session,
        session_path_fn=session_path,
        public_session_fn=public_session,
        advance_session_fn=advance_session,
        now_fn=now_iso,
    ):
        self.settings = settings or SETTINGS
        self.data_dir = Path(data_dir or DATA_DIR)
        self.dialogue = dialogue or DIALOGUE
        self.state_lock = state_lock or LOCK
        self.load_session = load_session_fn
        self.save_session = save_session_fn
        self.session_path = session_path_fn
        self.public_session = public_session_fn
        self.advance_session = advance_session_fn
        self.now = now_fn

    def create(self, payload):
        participant_id = safe_part(payload.get("participant_id", ""))
        is_demo = bool(payload.get("demo", False))
        if not payload.get("consent"):
            raise ValueError("请先确认知情说明")
        session_id = datetime.now().strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:8]
        session = {
            "schema_version": "web-1.2",
            "session_id": session_id,
            "participant_id": participant_id,
            "created_at": self.now(),
            "updated_at": self.now(),
            "consent_confirmed": True,
            "is_demo": is_demo,
            "continuous_mode": bool(payload.get("continuous_mode", False)),
            "core_index": 0,
            "pending": [],
            "adapted_questions": {},
            "followups_for_core": 0,
            "responses": [],
            "completed": False,
            "safety_paused": False,
            "question_bank_version": "demo-0.1" if is_demo else "prototype-0.1",
            "dialogue_model": self.settings.get("dialogue_model", "qwen3:4b"),
            "realtime_semantic_enabled": bool(
                self.settings.get("realtime_semantic_enabled", True)
            ),
        }
        with self.state_lock:
            self.save_session(session)
        return self.public_session(session)

    def get_public(self, session_id):
        session = self.load_session(session_id)
        return self.public_session(session) if session else None

    def get_raw(self, session_id):
        return self.load_session(session_id)

    def submit_answer(self, session_id, payload):
        corrected = str(payload.get("corrected_text", "")).strip()
        if not corrected:
            raise ValueError("转写内容不能为空")
        session = self.load_session(session_id)
        if not session or session.get("completed"):
            raise ValueError("访谈不存在或已经结束")
        if not session.get("pending_audio"):
            raise ValueError("请先完成录音和自动转写")
        self.advance_session(session, corrected, dialogue=self.dialogue)
        with self.state_lock:
            self.save_session(session)
        return self.public_session(session)

    def submit_demo_answer(self, session_id, payload):
        corrected = str(payload.get("corrected_text", "")).strip()
        if not corrected:
            raise ValueError("示例回答不能为空")
        session = self.load_session(session_id)
        if not session or session.get("completed") or not session.get("is_demo"):
            raise ValueError("演示会话不存在或已经结束")
        cue_keys = payload.get("backchannels", [])
        if not isinstance(cue_keys, list):
            cue_keys = []
        backchannels = [
            {"key": key, "text": BACKCHANNELS[key], "source": "demo"}
            for key in cue_keys if key in BACKCHANNELS
        ]
        session["pending_audio"] = {
            "audio_file": "",
            "audio_duration_seconds": "",
            "raw_asr_text": corrected,
            "asr_text": corrected,
            "backchannels": backchannels,
        }
        self.advance_session(session, corrected, dialogue=self.dialogue)
        with self.state_lock:
            self.save_session(session)
        return self.public_session(session)

    def list_sessions(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        rows = []
        for item in self.data_dir.iterdir():
            if not item.is_dir() or not (item / "interview.json").exists():
                continue
            try:
                session = json.loads((item / "interview.json").read_text(encoding="utf-8"))
                if session.get("is_demo") or str(
                    session.get("participant_id", "")
                ).startswith("TEST_"):
                    continue
                rows.append({
                    "session_id": session["session_id"],
                    "participant_id": session.get("participant_id", ""),
                    "created_at": session.get("created_at", ""),
                    "updated_at": session.get("updated_at", ""),
                    "completed": session.get("completed", False),
                    "safety_paused": session.get("safety_paused", False),
                    "response_count": len(session.get("responses", [])),
                })
            except Exception:
                continue
        return sorted(rows, key=lambda row: row["created_at"], reverse=True)

    def path_for(self, session_id):
        return self.session_path(session_id)


SESSION_SERVICE = SessionService()
