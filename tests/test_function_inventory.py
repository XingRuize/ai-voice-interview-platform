"""Keep the executable-function inventory and its test matrix from drifting."""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

EXPECTED_PYTHON = {
    "web_app.py": {
        "runtime_log", "now_iso", "safe_part", "session_path", "load_session",
        "save_session", "questions_for", "current_question", "public_session",
        "choose_followup_by_rules", "DialogueModel.__init__", "DialogueModel.health",
        "DialogueModel.runtime_status", "DialogueModel._chat_json", "DialogueModel.decide",
        "DialogueModel.live_cue", "choose_next_turn", "advance_session",
        "SpeechServices.__init__", "SpeechServices.health", "SpeechServices.transcribe",
        "SpeechServices.synthesize", "decode_backchannels", "remove_backchannel_echo",
        "AppHandler.request_identifier", "AppHandler.log_message", "AppHandler.send_json",
        "AppHandler.send_api_error", "AppHandler.read_body", "AppHandler.read_json",
        "AppHandler.serve_file", "AppHandler.require_pin", "AppHandler.do_GET",
        "AppHandler.do_POST", "AppHandler.create_session", "AppHandler.get_question_audio",
        "AppHandler.get_backchannel_audio", "AppHandler.live_check",
        "AppHandler.demo_live_cue", "AppHandler.upload_audio",
        "AppHandler.process_audio_upload", "AppHandler.submit_answer",
        "AppHandler.submit_demo_answer", "AppHandler.list_sessions",
        "AppHandler.serve_static", "run",
    },
    "training/qwen3_full/scripts/common.py": {
        "resolve_from_root", "read_jsonl", "write_jsonl", "parse_bool",
        "normalize_followup_type", "stable_key", "sha256_file",
    },
    "training/qwen3_full/scripts/download_model.py": {
        "parse_args", "download_huggingface", "download_modelscope", "main",
    },
    "training/qwen3_full/scripts/evaluate_model.py": {
        "parse_args", "strip_to_json", "gold_target", "safe_div",
        "classification_report", "main",
    },
    "training/qwen3_full/scripts/merge_adapter.py": {"parse_args", "main"},
    "training/qwen3_full/scripts/prepare_dataset.py": {
        "parse_args", "load_source", "load_outline", "parse_history",
        "next_outline_question", "build_target", "convert_row", "split_participants",
        "summarize", "main",
    },
    "training/qwen3_full/scripts/train_sft.py": {
        "parse_args", "load_config", "inspect_inputs", "package_versions", "git_commit", "main",
    },
    "training/qwen3_full/scripts/validate_dataset.py": {
        "parse_args", "parse_completion", "validate_row", "main",
    },
}

EXPECTED_JAVASCRIPT = {
    "toast", "sleep", "requestId", "api", "escapeHtml", "checkHealth",
    "releaseMicrophone", "home", "createDemoSession", "setup", "createSession",
    "continueSession", "requestMicrophone", "progress", "messagesHtml", "renderInterview",
    "setContinuousStatus", "discardCurrentRecording", "configureContinuousTurn",
    "startContinuousRecording", "finishContinuousTurn", "toggleContinuousPause",
    "demoAnswerFor", "renderDemoInterview", "fillDemoAnswer", "demoLiveCue",
    "submitDemoAnswer", "stopListeningMonitor", "playBackchannel", "startSemanticRecorder",
    "processSemanticWindow", "requestSemanticCue", "startListeningMonitor", "toggleRecording",
    "uploadAudioWithRetry", "uploadRecording", "sendPendingRecording", "redo",
    "submitAnswer", "complete", "adminLogin", "loadAdmin", "renderAdmin", "showSession",
}


def python_functions(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
        elif isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    names.add(f"{node.name}.{child.name}")
    return names


class FunctionInventoryTests(unittest.TestCase):
    def test_python_function_inventory_is_current(self):
        for relative, expected in EXPECTED_PYTHON.items():
            with self.subTest(file=relative):
                self.assertSetEqual(python_functions(ROOT / relative), expected)

    def test_javascript_function_inventory_is_current(self):
        source = (ROOT / "public" / "app.js").read_text(encoding="utf-8")
        actual = set(re.findall(r"^(?:async\s+)?function\s+([A-Za-z_$][\w$]*)", source, re.MULTILINE))
        self.assertSetEqual(actual, EXPECTED_JAVASCRIPT)

    def test_every_inventory_item_is_documented_in_matrix(self):
        matrix = (ROOT / "tests" / "FUNCTION_TEST_MATRIX.md").read_text(encoding="utf-8")
        for relative, names in EXPECTED_PYTHON.items():
            for name in names:
                self.assertIn(f"`{relative}::{name}`", matrix)
        for name in EXPECTED_JAVASCRIPT:
            self.assertIn(f"`public/app.js::{name}`", matrix)


if __name__ == "__main__":
    unittest.main()
