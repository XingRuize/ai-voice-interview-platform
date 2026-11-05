import csv
import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPTS = Path(__file__).resolve().parents[1] / "training" / "qwen3_full" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

common = importlib.import_module("common")
prepare = importlib.import_module("prepare_dataset")
validate = importlib.import_module("validate_dataset")
evaluate = importlib.import_module("evaluate_model")


def outline():
    return [
        {"id": "q1", "section": "A", "core_question": "第一题", "allowed_probes": ["detail"]},
        {"id": "q2", "section": "B", "core_question": "第二题", "allowed_probes": []},
    ]


def annotated_row(participant="P001", **updates):
    row = {
        "participant_id": participant,
        "session_id": f"S_{participant}",
        "turn_id": "1",
        "question_id": "q1",
        "question_text": "第一题",
        "corrected_text": "这是一个完整而明确的回答",
        "followup_type": "NONE",
        "followup_needed": False,
        "annotator_id": "A01",
    }
    row.update(updates)
    return row


class CommonUtilityTests(unittest.TestCase):
    def test_resolve_jsonl_bool_labels_hashes(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(common, "TRAINING_ROOT", Path(temp)):
            self.assertEqual(common.resolve_from_root("x.jsonl"), Path(temp) / "x.jsonl")
            absolute = Path(temp).resolve() / "a"
            self.assertEqual(common.resolve_from_root(absolute), absolute)
            path = Path(temp) / "rows.jsonl"
            common.write_jsonl(path, [{"a": "中文"}, {"b": 2}])
            self.assertEqual(common.read_jsonl(path), [{"a": "中文"}, {"b": 2}])
            path.write_text('{}\n[]\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "必须是JSON对象"):
                common.read_jsonl(path)
            file_path = Path(temp) / "hash.txt"
            file_path.write_bytes(b"abc")
            self.assertEqual(
                common.sha256_file(file_path),
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            )
        for value in (True, 1, "yes", "是"):
            self.assertTrue(common.parse_bool(value))
        for value in (False, 0, "no", None):
            self.assertFalse(common.parse_bool(value))
        self.assertEqual(common.normalize_followup_type("sequence"), "TIMELINE")
        self.assertEqual(common.normalize_followup_type("next"), "NONE")
        with self.assertRaisesRegex(ValueError, "未知"):
            common.normalize_followup_type("made-up")
        self.assertEqual(common.stable_key(1, "P"), common.stable_key(1, "P"))
        self.assertNotEqual(common.stable_key(1, "P"), common.stable_key(2, "P"))


class PrepareDatasetTests(unittest.TestCase):
    def test_parse_args(self):
        with mock.patch.object(sys, "argv", ["prepare_dataset.py", "--seed", "7", "--overwrite"]):
            args = prepare.parse_args()
        self.assertEqual(args.seed, 7)
        self.assertTrue(args.overwrite)

    def test_load_source_all_formats(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            jsonl = root / "x.jsonl"
            common.write_jsonl(jsonl, [{"a": 1}])
            self.assertEqual(prepare.load_source(jsonl), [{"a": 1}])
            json_path = root / "x.json"
            json_path.write_text(json.dumps({"records": [{"b": 2}]}), encoding="utf-8")
            self.assertEqual(prepare.load_source(json_path), [{"b": 2}])
            json_path.write_text(json.dumps({"turns": [{"c": 3}]}), encoding="utf-8")
            self.assertEqual(prepare.load_source(json_path), [{"c": 3}])
            csv_path = root / "x.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=["a"])
                writer.writeheader()
                writer.writerow({"a": "1"})
            self.assertEqual(prepare.load_source(csv_path), [{"a": "1"}])
            unsupported = root / "x.txt"
            unsupported.write_text("x", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "不支持"):
                prepare.load_source(unsupported)

    def test_outline_history_and_next_question(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "outline.json"
            path.write_text(json.dumps({"questions": outline()}), encoding="utf-8")
            questions, by_id = prepare.load_outline(path)
            self.assertEqual(by_id["q1"]["core_question"], "第一题")
            self.assertEqual(prepare.next_outline_question("q1", questions)["id"], "q2")
            self.assertEqual(prepare.next_outline_question("missing", questions)["id"], "")
            self.assertEqual(prepare.next_outline_question("q2", questions)["id"], "")
            path.write_text(json.dumps({"questions": [outline()[0], outline()[0]]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "不能重复"):
                prepare.load_outline(path)
        history = [{"question": str(i), "answer": str(i)} for i in range(3)]
        self.assertEqual(len(prepare.parse_history(history)), 2)
        self.assertEqual(len(prepare.parse_history(json.dumps(history))), 2)
        self.assertEqual(prepare.parse_history(""), [])
        with self.assertRaisesRegex(ValueError, "history"):
            prepare.parse_history({"bad": True})

    def test_build_target_all_actions_and_errors(self):
        next_q = {"id": "q2", "text": "第二题"}
        self.assertEqual(prepare.build_target(annotated_row(), next_q)["action"], "NEXT")
        end = prepare.build_target(annotated_row(), {"id": "", "text": ""})
        self.assertEqual(end["action"], "END")
        safety = prepare.build_target(annotated_row(safety_flag=True), next_q)
        self.assertEqual((safety["action"], safety["followup_type"]), ("HANDOFF", "SAFETY"))
        support = prepare.build_target(annotated_row(distress_flag=True), next_q)
        self.assertEqual((support["action"], support["followup_type"]), ("PAUSE", "SUPPORT"))
        follow = prepare.build_target(annotated_row(
            followup_type="DETAIL", followup_needed=True,
            focus_quote="完整而明确", approved_followup="可以再详细说说吗？",
        ), next_q)
        self.assertEqual(follow["action"], "FOLLOWUP")
        self.assertEqual(follow["next_question_id"], "q1")
        with self.assertRaisesRegex(ValueError, "不能是NONE"):
            prepare.build_target(annotated_row(followup_needed=True), next_q)
        with self.assertRaisesRegex(ValueError, "approved_followup"):
            prepare.build_target(annotated_row(followup_type="DETAIL", followup_needed=True), next_q)
        with self.assertRaisesRegex(ValueError, "逐字出现"):
            prepare.build_target(annotated_row(
                followup_type="DETAIL", followup_needed=True,
                approved_followup="追问", focus_quote="不存在",
            ), next_q)

    def test_convert_row_and_validation_errors(self):
        questions = outline()
        by_id = {row["id"]: row for row in questions}
        converted = prepare.convert_row(annotated_row(history="[]"), questions, by_id)
        self.assertEqual(converted["metadata"]["action"], "NEXT")
        self.assertTrue(converted["prompt"][1]["content"].endswith("/no_think"))
        with self.assertRaisesRegex(ValueError, "缺少必填字段"):
            prepare.convert_row(annotated_row(participant_id=""), questions, by_id)
        with self.assertRaisesRegex(ValueError, "不在题纲"):
            prepare.convert_row(annotated_row(question_id="bad"), questions, by_id)
        with self.assertRaisesRegex(ValueError, "必须同时"):
            prepare.convert_row(annotated_row(next_question_id="q2"), questions, by_id)

    def test_split_and_summary(self):
        rows = []
        questions = outline()
        by_id = {row["id"]: row for row in questions}
        for index in range(10):
            rows.append(prepare.convert_row(annotated_row(f"P{index:03d}"), questions, by_id))
        splits = prepare.split_participants(rows, 0.7, 0.15, 42)
        self.assertTrue(all(splits.values()))
        self.assertFalse(splits["train"] & splits["validation"])
        self.assertEqual(sum(map(len, splits.values())), 10)
        summary = prepare.summarize(rows)
        self.assertEqual(summary["records"], 10)
        self.assertEqual(summary["actions"], {"NEXT": 10})
        with self.assertRaisesRegex(ValueError, "至少需要3"):
            prepare.split_participants(rows[:2], 0.7, 0.15, 42)
        with self.assertRaises(ValueError):
            prepare.split_participants(rows, 1.0, 0.1, 42)
        with self.assertRaises(ValueError):
            prepare.split_participants(rows, 0.9, 0.2, 42)

    def test_prepare_main_end_to_end(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            outline_path = root / "outline.json"
            source = root / "source.jsonl"
            output = root / "prepared"
            outline_path.write_text(json.dumps({"questions": outline()}), encoding="utf-8")
            common.write_jsonl(source, [annotated_row(f"P{i:03d}") for i in range(8)])
            argv = [
                "prepare_dataset.py", "--input", str(source), "--outline", str(outline_path),
                "--output-dir", str(output), "--seed", "11",
            ]
            with mock.patch.object(sys, "argv", argv):
                prepare.main()
            manifest = json.loads((output / "dataset_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["total"]["records"], 8)
            participants = []
            for split in ("train", "validation", "test"):
                rows = common.read_jsonl(output / f"{split}.jsonl")
                participants.append({row["metadata"]["participant_id"] for row in rows})
            self.assertFalse(participants[0] & participants[1])


class ValidationTests(unittest.TestCase):
    def valid_row(self):
        questions = outline()
        return prepare.convert_row(annotated_row(), questions, {row["id"]: row for row in questions})

    def test_parse_completion_and_validate_row(self):
        row = self.valid_row()
        self.assertEqual(validate.parse_completion(row)["action"], "NEXT")
        self.assertEqual(validate.validate_row(row, "row:1", False), [])
        broken = json.loads(json.dumps(row, ensure_ascii=False))
        broken["metadata"]["participant_id"] = "真实姓名 张三"
        broken["metadata"]["corrected_text"] = "联系我13812345678"
        target = validate.parse_completion(broken)
        target["interviewer_text"] = "你是不是因为这个，所以难受？为什么你不说？"
        broken["completion"][0]["content"] = json.dumps(target, ensure_ascii=False)
        errors = validate.validate_row(broken, "row:2", False)
        self.assertTrue(any("匿名英数字" in error for error in errors))
        self.assertTrue(any("mobile" in error for error in errors))
        self.assertTrue(any("多个问题" in error for error in errors))
        self.assertTrue(any("诱导" in error for error in errors))
        self.assertFalse(any("mobile" in error for error in validate.validate_row(broken, "row:2", True)))

        with self.assertRaisesRegex(ValueError, "只包含"):
            validate.parse_completion({"completion": []})
        with self.assertRaisesRegex(ValueError, "角色"):
            validate.parse_completion({"completion": [{"role": "user", "content": "{}"}]})

    def test_validate_main_success_and_overlap_failure(self):
        row = self.valid_row()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            report = root / "report.json"
            for index, split in enumerate(("train", "validation", "test")):
                current = json.loads(json.dumps(row, ensure_ascii=False))
                current["metadata"]["participant_id"] = f"P{index}"
                common.write_jsonl(root / f"{split}.jsonl", [current])
            with mock.patch.object(sys, "argv", [
                "validate_dataset.py", "--data-dir", str(root), "--report", str(report)
            ]):
                validate.main()
            self.assertTrue(json.loads(report.read_text(encoding="utf-8"))["ok"])

            overlap = json.loads(json.dumps(row, ensure_ascii=False))
            overlap["metadata"]["participant_id"] = "P0"
            common.write_jsonl(root / "validation.jsonl", [overlap])
            with mock.patch.object(sys, "argv", [
                "validate_dataset.py", "--data-dir", str(root), "--report", str(report)
            ]), self.assertRaises(SystemExit):
                validate.main()
            self.assertTrue(json.loads(report.read_text(encoding="utf-8"))["participant_split_overlap"])


class EvaluationMetricTests(unittest.TestCase):
    def test_parse_gold_division_and_classification(self):
        parsed = evaluate.strip_to_json('<think>hidden</think>```json\n{"action":"NEXT"}\n```')
        self.assertEqual(parsed["action"], "NEXT")
        with self.assertRaisesRegex(ValueError, "未找到"):
            evaluate.strip_to_json("no json")
        row = {"completion": [{"content": '{"action":"END"}'}]}
        self.assertEqual(evaluate.gold_target(row)["action"], "END")
        self.assertEqual(evaluate.safe_div(1, 0), 0.0)
        report = evaluate.classification_report(
            ["NEXT", "NEXT", "END"], ["NEXT", "END", "END"], ["NEXT", "END", "OTHER"]
        )
        self.assertAlmostEqual(report["accuracy"], 2 / 3)
        self.assertEqual(report["per_class"]["NEXT"]["support"], 2)
        self.assertEqual(report["per_class"]["OTHER"]["f1"], 0)

    def test_parse_args(self):
        with mock.patch.object(sys, "argv", ["evaluate_model.py", "--model", "m", "--limit", "2"]):
            args = evaluate.parse_args()
        self.assertEqual(args.model, "m")
        self.assertEqual(args.limit, 2)


if __name__ == "__main__":
    unittest.main()
