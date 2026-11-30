"""Session persistence and question navigation.

This module has no HTTP or model responsibilities.
"""

import csv
import json
import re
from datetime import datetime

from .config import DATA_DIR, DEMO_QUESTIONS, QUESTIONS

def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def safe_part(value):
    cleaned = re.sub(r"[^0-9A-Za-z_-]+", "_", str(value).strip())
    return cleaned[:60] or "anonymous"


def session_path(session_id):
    return DATA_DIR / safe_part(session_id)


def load_session(session_id):
    path = session_path(session_id) / "interview.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_session(session):
    folder = session_path(session["session_id"])
    folder.mkdir(parents=True, exist_ok=True)
    session["updated_at"] = now_iso()
    (folder / "interview.json").write_text(
        json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    records = session.get("responses", [])
    if records:
        fields = [
            "participant_id", "session_id", "turn_id", "question_id", "section",
            "is_followup", "question_text", "decision_reason", "audio_file",
            "audio_duration_seconds", "raw_asr_text", "asr_text", "corrected_text",
            "dialogue_source", "dialogue_action", "dialogue_reason", "dialogue_focus_quote",
            "backchannels",
            "created_at",
        ]
        with (folder / "interview.csv").open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(records)


def questions_for(session):
    return DEMO_QUESTIONS if session.get("is_demo") else QUESTIONS


def current_question(session):
    pending = session.get("pending", [])
    if pending:
        q = dict(pending[0])
        q["is_followup"] = True
        return q
    index = int(session.get("core_index", 0))
    questions = questions_for(session)
    if index >= len(questions):
        return None
    q = dict(questions[index])
    adapted = session.get("adapted_questions", {}).get(q["id"])
    if adapted:
        q["text"] = adapted.get("text", q["text"])
        q["decision_reason"] = adapted.get("reason", "Qwen根据上一回答调整表述")
        q["dialogue_source"] = adapted.get("source", "qwen")
    q["is_followup"] = False
    return q


def public_session(session):
    question = current_question(session)
    questions = questions_for(session)
    return {
        "session_id": session["session_id"],
        "participant_id": session["participant_id"],
        "created_at": session["created_at"],
        "completed": session.get("completed", False),
        "safety_paused": session.get("safety_paused", False),
        "core_index": session.get("core_index", 0),
        "total_core_questions": len(questions),
        "response_count": len(session.get("responses", [])),
        "is_demo": bool(session.get("is_demo", False)),
        "continuous_mode": bool(session.get("continuous_mode", False)),
        "question": question,
        "responses": session.get("responses", []),
    }

