import base64
import csv
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from test_support import install_requests_stub

install_requests_stub()
from interview_platform import config, dialogue, interview_flow, session_store, speech


def make_session(**updates):
    session = {
        "session_id": "session_01",
        "participant_id": "P001",
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
        "is_demo": False,
        "continuous_mode": True,
        "core_index": 0,
        "pending": [],
        "adapted_questions": {},
        "followups_for_core": 0,
        "responses": [],
        "completed": False,
        "safety_paused": False,
    }
    session.update(updates)
    return session


class FileAndSessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_data = session_store.DATA_DIR
        session_store.DATA_DIR = Path(self.temp.name) / "data"

    def tearDown(self):
        session_store.DATA_DIR = self.old_data
        self.temp.cleanup()

    def test_now_iso_is_timezone_aware(self):
        parsed = datetime.fromisoformat(session_store.now_iso())
        self.assertIsNotNone(parsed.tzinfo)

    def test_safe_part_and_session_path(self):
        self.assertEqual(session_store.safe_part(" 张三 / P-1 "), "_P-1")
        self.assertEqual(session_store.safe_part("***"), "_")
        self.assertEqual(len(session_store.safe_part("a" * 100)), 60)
        self.assertEqual(session_store.session_path("A/B"), session_store.DATA_DIR / "A_B")

    def test_save_and_load_session_writes_json_and_csv(self):
        session = make_session(
            responses=[{
                "participant_id": "P001",
                "session_id": "session_01",
                "turn_id": 1,
                "question_id": "q1",
                "section": "测试",
                "is_followup": False,
                "question_text": "问题",
                "corrected_text": "回答",
                "created_at": session_store.now_iso(),
            }]
        )
        session_store.save_session(session)
        loaded = session_store.load_session("session_01")
        self.assertEqual(loaded["responses"][0]["corrected_text"], "回答")
        self.assertIsNone(session_store.load_session("missing"))
        csv_path = session_store.session_path("session_01") / "interview.csv"
        with csv_path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(rows[0]["question_id"], "q1")

    def test_questions_current_question_and_public_projection(self):
        regular = make_session()
        demo = make_session(is_demo=True)
        self.assertIs(session_store.questions_for(regular), config.QUESTIONS)
        self.assertIs(session_store.questions_for(demo), config.DEMO_QUESTIONS)

        first = session_store.current_question(regular)
        self.assertFalse(first["is_followup"])
        adapted = make_session(adapted_questions={
            first["id"]: {"text": "调整后的问题", "reason": "测试", "source": "qwen"}
        })
        self.assertEqual(session_store.current_question(adapted)["text"], "调整后的问题")

        pending = make_session(pending=[{"id": "f1", "section": "S", "text": "追问"}])
        self.assertTrue(session_store.current_question(pending)["is_followup"])
        ended = make_session(core_index=len(config.QUESTIONS))
        self.assertIsNone(session_store.current_question(ended))

        projection = session_store.public_session(make_session(responses=[{"turn": 1}]))
        self.assertEqual(projection["response_count"], 1)
        self.assertEqual(projection["total_core_questions"], len(config.QUESTIONS))
        self.assertNotIn("pending_audio", projection)


class DecisionRuleTests(unittest.TestCase):
    def setUp(self):
        self.question = {"id": "q1", "section": "沟通", "text": "请描述", "allow_followup": True}

    def test_followup_rule_guards(self):
        self.assertIsNone(dialogue.choose_followup_by_rules(
            make_session(), "不知道", {**self.question, "allow_followup": False}
        ))
        self.assertIsNone(dialogue.choose_followup_by_rules(
            make_session(followups_for_core=99), "不知道", self.question
        ))
        self.assertIsNone(dialogue.choose_followup_by_rules(
            make_session(), "这是一段完整而明确的普通经历描述，没有需要补充的地方", self.question
        ))

    def test_followup_rule_categories(self):
        short = dialogue.choose_followup_by_rules(make_session(), "还好", self.question)
        communication = dialogue.choose_followup_by_rules(
            make_session(), "当时我很难解释自己的意思，总是表达不完整", self.question
        )
        affect = dialogue.choose_followup_by_rules(
            make_session(), "那次就诊让我觉得非常紧张，讲话也发生了变化", self.question
        )
        self.assertEqual(short["followup_type"], "CLARIFY")
        self.assertEqual(communication["followup_type"], "COMMUNICATION")
        self.assertEqual(affect["followup_type"], "EMOTION")

    def test_choose_next_turn_prefers_model_then_falls_back(self):
        expected = {"action": "next", "question": "", "reason": "model", "source": "qwen"}
        model = mock.Mock()
        model.decide.return_value = expected
        self.assertIs(
            interview_flow.choose_next_turn(make_session(), "回答", self.question, dialogue=model),
            expected,
        )
        model.decide.return_value = None
        result = interview_flow.choose_next_turn(
            make_session(), "不知道", self.question, dialogue=model
        )
        self.assertEqual(result["action"], "followup")
        self.assertEqual(result["source"], "rules")
        model.decide.side_effect = ValueError("bad")
        result = interview_flow.choose_next_turn(
            make_session(), "这是一段完整明确并且不需要追问的正常回答",
            self.question, dialogue=model,
        )
        self.assertEqual(result["action"], "next")

    def test_advance_session_records_audio_and_followup(self):
        session = make_session(pending_audio={
            "audio_file": "a.wav",
            "audio_duration_seconds": 2.5,
            "raw_asr_text": "原始",
            "asr_text": "自动",
            "backchannels": [{"key": "listening"}],
        })
        decision = {
            "action": "followup", "question": "请再说明", "reason": "需澄清",
            "source": "rules", "followup_type": "CLARIFY", "focus_quote": "",
        }
        model = mock.Mock()
        model.decide.return_value = decision
        interview_flow.advance_session(session, " 人工核对 ", dialogue=model)
        self.assertEqual(session["core_index"], 1)
        self.assertEqual(session["responses"][0]["audio_file"], "a.wav")
        self.assertEqual(session["responses"][0]["corrected_text"], "人工核对")
        self.assertEqual(len(session["pending"]), 1)
        self.assertEqual(session["followups_for_core"], 1)

    def test_advance_session_handles_followup_next_adaptation_and_end(self):
        follow = {
            "id": "q1_followup1", "section": "沟通", "text": "追问",
            "allow_followup": True, "is_followup": True,
        }
        session = make_session(core_index=1, pending=[follow], followups_for_core=1)
        decision = {
            "action": "next", "question": "为下一题调整的文字", "reason": "衔接",
            "source": "qwen", "followup_type": "NONE",
        }
        model = mock.Mock()
        model.decide.return_value = decision
        interview_flow.advance_session(session, "完整回答", dialogue=model)
        self.assertEqual(session["pending"], [])
        self.assertEqual(session["followups_for_core"], 0)
        target_id = config.QUESTIONS[1]["id"]
        self.assertEqual(session["adapted_questions"][target_id]["text"], "为下一题调整的文字")

        ended = make_session(core_index=len(config.QUESTIONS))
        interview_flow.advance_session(ended, "无题目")
        self.assertTrue(ended["completed"])

    def test_advance_session_stops_on_safety_phrase(self):
        session = make_session(pending_audio={"asr_text": "风险内容"})
        interview_flow.advance_session(session, "我现在不想活了")
        self.assertTrue(session["safety_paused"])
        self.assertTrue(session["completed"])
        self.assertEqual(session["pending"], [])


class BackchannelTests(unittest.TestCase):
    def test_decode_backchannels_validates_and_limits(self):
        rows = [
            {"key": "listening", "at_seconds": "1.23456", "semantic_source": "qwen", "partial_text": "x" * 400},
            {"key": "invalid", "at_seconds": 2},
        ] * 4
        encoded = base64.b64encode(json.dumps(rows).encode()).decode()
        decoded = speech.decode_backchannels(encoded)
        self.assertLessEqual(len(decoded), 5)
        self.assertTrue(all(row["key"] == "listening" for row in decoded))
        self.assertEqual(decoded[0]["at_seconds"], 1.235)
        self.assertEqual(len(decoded[0]["partial_text"]), 300)
        self.assertEqual(speech.decode_backchannels("bad"), [])
        self.assertEqual(speech.decode_backchannels(""), [])

    def test_remove_backchannel_echo(self):
        cleaned = speech.remove_backchannel_echo(
            "嗯，我在听。 参与者的回答", [{"text": "嗯，我在听。"}]
        )
        self.assertEqual(cleaned, "参与者的回答")


if __name__ == "__main__":
    unittest.main()
