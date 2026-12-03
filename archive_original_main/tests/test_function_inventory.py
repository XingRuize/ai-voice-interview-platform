"""Prevent module boundaries and their documented tests from drifting."""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

EXPECTED_PYTHON = {
    "interview_platform/audio_workflow.py": {
        "FFmpegAudioConverter.__init__", "FFmpegAudioConverter._command",
        "FFmpegAudioConverter.convert_live", "FFmpegAudioConverter.convert_answer",
        "FFmpegAudioConverter.duration_seconds", "AudioWorkflow.__init__",
        "AudioWorkflow._extension", "AudioWorkflow.question_audio",
        "AudioWorkflow.backchannel_audio", "AudioWorkflow.live_check",
        "AudioWorkflow.demo_live_cue", "AudioWorkflow.upload_audio",
        "AudioWorkflow.process_audio_upload", "AudioWorkflow._decode_prior_keys",
        "AudioWorkflow._safe_part", "AudioWorkflow._clean_upload_id",
    },
    "interview_platform/config.py": {"load_json", "build_paths"},
    "interview_platform/diagnostics.py": {
        "RuntimeLogger.__init__", "RuntimeLogger.write", "runtime_log",
    },
    "interview_platform/dialogue.py": {
        "choose_followup_by_rules", "DialogueModel.__init__", "DialogueModel.health",
        "DialogueModel.runtime_status", "DialogueModel._chat_json", "DialogueModel.decide",
        "DialogueModel.live_cue",
    },
    "interview_platform/http_handler.py": {
        "AppHandler.request_identifier", "AppHandler.log_message", "AppHandler.send_json",
        "AppHandler.send_api_error", "AppHandler.read_body", "AppHandler.read_json",
        "AppHandler.serve_file", "AppHandler.require_pin", "AppHandler.do_GET",
        "AppHandler.do_POST", "AppHandler.create_session", "AppHandler.get_question_audio",
        "AppHandler.get_backchannel_audio", "AppHandler.live_check",
        "AppHandler.demo_live_cue", "AppHandler.upload_audio",
        "AppHandler.submit_answer", "AppHandler.submit_demo_answer",
        "AppHandler.serve_static",
    },
    "interview_platform/interview_flow.py": {"choose_next_turn", "advance_session"},
    "interview_platform/server.py": {"create_server", "run"},
    "interview_platform/session_service.py": {
        "SessionService.__init__", "SessionService.create",
        "SessionService.get_public", "SessionService.get_raw",
        "SessionService.submit_answer", "SessionService.submit_demo_answer",
        "SessionService.list_sessions", "SessionService.path_for",
    },
    "interview_platform/session_store.py": {
        "now_iso", "safe_part", "session_path", "load_session", "save_session",
        "questions_for", "current_question", "public_session",
    },
    "interview_platform/speech.py": {
        "SpeechServices.__init__", "SpeechServices.health", "SpeechServices.transcribe",
        "SpeechServices.synthesize", "decode_backchannels", "remove_backchannel_echo",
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
    "public/js/main.mjs": {"startApplication"},
    "public/js/state.mjs": {"resetState"},
    "public/js/core/api-client.mjs": {"sleep", "requestId", "api"},
    "public/js/core/ui.mjs": {"toast", "escapeHtml", "checkHealth", "setContinuousStatus"},
    "public/js/audio/media.mjs": {
        "preferredMimeType", "requestMicrophone", "ensureMicrophone",
        "createRecorder", "stopMicrophoneTracks",
    },
    "public/js/audio/monitor.mjs": {
        "stopListeningMonitor", "startListeningMonitor",
    },
    "public/js/audio/semantic-cues.mjs": {
        "stopCueAudio", "playBackchannel", "startSemanticRecorder",
        "stopSemanticRecorder", "processSemanticWindow", "requestSemanticCue",
    },
    "public/js/audio/upload.mjs": {
        "configureUploadCallbacks", "uploadAudioWithRetry", "uploadRecording",
        "sendPendingRecording",
    },
    "public/js/audio/continuous.mjs": {
        "discardCurrentRecording", "configureContinuousTurn",
        "startContinuousRecording", "finishContinuousTurn",
        "toggleContinuousPause",
    },
    "public/js/audio/manual.mjs": {"toggleRecording", "redo"},
    "public/js/audio/controller.mjs": {
        "configureAudioCallbacks", "releaseMicrophone",
    },
    "public/js/interview/controller.mjs": {
        "home", "setup", "createSession", "continueSession", "progress",
        "messagesHtml", "renderInterview", "submitAnswer", "complete",
    },
    "public/js/interview/model.mjs": {"progressFor", "messagesHtmlFor"},
    "public/js/interview/view.mjs": {
        "homeTemplate", "setupTemplate", "interviewTemplate", "completionTemplate",
    },
    "public/js/interview/demo.mjs": {
        "configureDemoCallbacks", "demoAnswerFor", "createDemoSession",
        "renderDemoInterview", "fillDemoAnswer", "demoLiveCue", "submitDemoAnswer",
    },
    "public/js/admin/controller.mjs": {"adminLogin", "loadAdmin", "renderAdmin", "showSession"},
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


def javascript_functions(path: Path) -> set[str]:
    source = path.read_text(encoding="utf-8")
    return set(re.findall(
        r"^export\s+(?:async\s+)?function\s+([A-Za-z_$][\w$]*)",
        source,
        re.MULTILINE,
    ))


def assert_acyclic(test_case, graph: dict[str, set[str]]):
    visiting: set[str] = set()
    completed: set[str] = set()

    def visit(node: str, stack: list[str]):
        if node in completed:
            return
        test_case.assertNotIn(node, visiting, "循环依赖：" + " -> ".join(stack + [node]))
        visiting.add(node)
        for dependency in graph.get(node, set()):
            visit(dependency, stack + [node])
        visiting.remove(node)
        completed.add(node)

    for node in graph:
        visit(node, [])


class FunctionInventoryTests(unittest.TestCase):
    def test_python_function_inventory_is_current(self):
        for relative, expected in EXPECTED_PYTHON.items():
            with self.subTest(file=relative):
                self.assertSetEqual(python_functions(ROOT / relative), expected)

    def test_javascript_function_inventory_is_current(self):
        for relative, expected in EXPECTED_JAVASCRIPT.items():
            with self.subTest(file=relative):
                self.assertSetEqual(javascript_functions(ROOT / relative), expected)

    def test_every_module_is_documented_in_matrix(self):
        matrix = (ROOT / "tests" / "FUNCTION_TEST_MATRIX.md").read_text(encoding="utf-8")
        for relative in (*EXPECTED_PYTHON, *EXPECTED_JAVASCRIPT):
            self.assertIn(f"`{relative}`", matrix)

    def test_python_runtime_modules_have_no_cycles_or_compatibility_back_imports(self):
        package = ROOT / "interview_platform"
        graph: dict[str, set[str]] = {}
        for path in package.glob("*.py"):
            source = path.read_text(encoding="utf-8")
            self.assertNotRegex(source, r"(?:from|import)\s+web_app\b")
            dependencies: set[str] = set()
            for node in ast.walk(ast.parse(source)):
                if isinstance(node, ast.ImportFrom) and node.level and node.module:
                    dependency = node.module.split(".")[0]
                    if (package / f"{dependency}.py").exists():
                        dependencies.add(dependency)
            graph[path.stem] = dependencies
        assert_acyclic(self, graph)

    def test_javascript_modules_have_no_import_cycles(self):
        module_root = (ROOT / "public" / "js").resolve()
        graph: dict[str, set[str]] = {}
        for path in module_root.rglob("*.mjs"):
            name = path.relative_to(module_root).as_posix()
            dependencies: set[str] = set()
            source = path.read_text(encoding="utf-8")
            for specifier in re.findall(r"from\s+['\"]([^'\"]+)['\"]", source):
                if specifier.startswith("."):
                    target = (path.parent / specifier).resolve()
                    dependencies.add(target.relative_to(module_root).as_posix())
            graph[name] = dependencies
        assert_acyclic(self, graph)


if __name__ == "__main__":
    unittest.main()
