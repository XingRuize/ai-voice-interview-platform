"""Interview state transitions independent of HTTP and audio transport."""

import json

import requests

from .dialogue import DialogueModel, RISK, choose_followup_by_rules
from .session_store import current_question, now_iso, questions_for


DIALOGUE = DialogueModel()

def choose_next_turn(session, answer, answered_question, dialogue=None):
    try:
        decision = (dialogue or DIALOGUE).decide(session, answer, answered_question)
    except (requests.RequestException, ValueError, json.JSONDecodeError) as exc:
        print(f"Qwen unavailable; using rule fallback: {exc}")
        decision = None
    if decision:
        return decision
    followup = choose_followup_by_rules(session, answer, answered_question)
    if followup:
        return {
            "action": "followup", "question": followup["text"],
            "reason": followup["decision_reason"], "source": "rules",
            "followup_type": followup.get("followup_type", "CLARIFY"),
        }
    return {"action": "next", "question": "", "reason": "无需追问，进入下一道核心题", "source": "rules"}


def advance_session(session, corrected_text, dialogue=None):
    question = current_question(session)
    if not question:
        session["completed"] = True
        return
    if question.get("is_followup"):
        session["pending"].pop(0)
    else:
        session["core_index"] = int(session.get("core_index", 0)) + 1

    pending_audio = session.pop("pending_audio", {})
    record = {
        "participant_id": session["participant_id"],
        "session_id": session["session_id"],
        "turn_id": len(session.get("responses", [])) + 1,
        "question_id": question["id"],
        "section": question["section"],
        "is_followup": bool(question.get("is_followup")),
        "question_text": question["text"],
        "decision_reason": question.get("decision_reason", "核心题库"),
        "audio_file": pending_audio.get("audio_file", ""),
        "audio_duration_seconds": pending_audio.get("audio_duration_seconds", ""),
        "raw_asr_text": pending_audio.get("raw_asr_text", pending_audio.get("asr_text", "")),
        "asr_text": pending_audio.get("asr_text", ""),
        "corrected_text": corrected_text.strip(),
        "backchannels": json.dumps(pending_audio.get("backchannels", []), ensure_ascii=False),
        "created_at": now_iso(),
    }
    session.setdefault("responses", []).append(record)

    if RISK.search(corrected_text):
        session["safety_paused"] = True
        session["completed"] = True
        session["pending"] = []
        return

    decision = choose_next_turn(session, corrected_text, question, dialogue=dialogue)
    record["dialogue_source"] = decision["source"]
    record["dialogue_action"] = decision["action"]
    record["dialogue_reason"] = decision["reason"]
    record["dialogue_focus_quote"] = decision.get("focus_quote", "")
    if decision["action"] == "followup":
        session["followups_for_core"] = session.get("followups_for_core", 0) + 1
        parent = question["id"].split("_followup")[0]
        session.setdefault("pending", []).append({
            "id": f"{parent}_followup{session['followups_for_core']}",
            "section": question["section"], "text": decision["question"],
            "allow_followup": True, "decision_reason": decision["reason"],
            "followup_type": decision.get("followup_type", "QWEN"),
            "dialogue_source": decision["source"],
        })
    elif not session.get("pending"):
        session["followups_for_core"] = 0
        index = int(session.get("core_index", 0))
        questions = questions_for(session)
        if decision["question"] and index < len(questions):
            target = questions[index]
            session.setdefault("adapted_questions", {})[target["id"]] = {
                "text": decision["question"], "reason": decision["reason"],
                "source": decision["source"],
            }
    if current_question(session) is None:
        session["completed"] = True

