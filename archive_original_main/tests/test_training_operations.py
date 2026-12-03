import argparse
import importlib
import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock


SCRIPTS = Path(__file__).resolve().parents[1] / "training" / "qwen3_full" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

common = importlib.import_module("common")
download = importlib.import_module("download_model")
train = importlib.import_module("train_sft")
merge = importlib.import_module("merge_adapter")
evaluate = importlib.import_module("evaluate_model")
validate = importlib.import_module("validate_dataset")


def valid_config():
    return {
        "model_name_or_path": "models/Qwen3-8B",
        "train_mode": "qlora",
        "train_file": "prepared/train.jsonl",
        "validation_file": "prepared/validation.jsonl",
        "output_dir": "outputs/run",
        "max_length": 1024,
        "num_train_epochs": 1,
        "per_device_train_batch_size": 1,
        "gradient_accumulation_steps": 1,
        "learning_rate": 0.0001,
    }


def sft_row(participant="P001", annotator="A01"):
    return {
        "prompt": [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}],
        "completion": [{"role": "assistant", "content": "{}"}],
        "metadata": {"participant_id": participant, "annotator_id": annotator},
    }


class ArgumentParserTests(unittest.TestCase):
    def test_all_command_parsers(self):
        with mock.patch.object(sys, "argv", ["download_model.py", "--source", "modelscope"]):
            self.assertEqual(download.parse_args().source, "modelscope")
        with mock.patch.object(sys, "argv", ["train_sft.py", "--config", "c.json", "--dry-run"]):
            self.assertTrue(train.parse_args().dry_run)
        with mock.patch.object(sys, "argv", ["merge_adapter.py", "--max-shard-size", "2GB"]):
            self.assertEqual(merge.parse_args().max_shard_size, "2GB")
        with mock.patch.object(sys, "argv", ["validate_dataset.py", "--allow-pii"]):
            self.assertTrue(validate.parse_args().allow_pii)


class DownloadModelTests(unittest.TestCase):
    def test_download_huggingface_and_modelscope(self):
        calls = []
        hf = types.ModuleType("huggingface_hub")
        hf.snapshot_download = lambda **kwargs: calls.append(kwargs)
        args = argparse.Namespace(model="Qwen/Test", revision="r1", token="t", max_workers=2)
        with tempfile.TemporaryDirectory() as temp, mock.patch.dict(sys.modules, {"huggingface_hub": hf}):
            output = Path(temp)
            download.download_huggingface(args, output)
        self.assertEqual(calls[0]["repo_id"], "Qwen/Test")
        self.assertEqual(calls[0]["local_dir"], output)

        ms = types.ModuleType("modelscope")
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            ms.snapshot_download = lambda *a, **kw: str(output)
            with mock.patch.dict(sys.modules, {"modelscope": ms}):
                download.download_modelscope(args, output)
            ms.snapshot_download = lambda *a, **kw: str(output / "other")
            with mock.patch.dict(sys.modules, {"modelscope": ms}):
                with self.assertRaisesRegex(RuntimeError, "意外目录"):
                    download.download_modelscope(args, output)

    def test_download_main_builds_manifest(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(common, "TRAINING_ROOT", Path(temp)):
            output = Path(temp) / "model"

            def fake_download(args, target):
                target.mkdir(parents=True, exist_ok=True)
                (target / "config.json").write_text("{}", encoding="utf-8")
                (target / "tokenizer_config.json").write_text("{}", encoding="utf-8")
                (target / "weights.safetensors").write_bytes(b"weights")

            argv = ["download_model.py", "--output", str(output), "--skip-checksum"]
            with mock.patch.object(sys, "argv", argv), mock.patch.object(
                download, "download_huggingface", side_effect=fake_download
            ):
                download.main()
            manifest = json.loads((output / "download_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["source"], "huggingface")
            self.assertEqual(manifest["sha256"], {})
            self.assertGreaterEqual(manifest["file_count"], 3)


class TrainScriptTests(unittest.TestCase):
    def test_load_config_validation(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text(json.dumps(valid_config()), encoding="utf-8")
            self.assertEqual(train.load_config(path)["train_mode"], "qlora")
            path.write_text(json.dumps({"train_mode": "bad"}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "缺少字段"):
                train.load_config(path)
            bad = valid_config()
            bad["train_mode"] = "bad"
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "只能是"):
                train.load_config(path)

    def test_inspect_inputs_and_example_detection(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(common, "TRAINING_ROOT", Path(temp)):
            root = Path(temp)
            (root / "prepared").mkdir()
            common.write_jsonl(root / "prepared/train.jsonl", [sft_row("SYN_1", "EXAMPLE")])
            common.write_jsonl(root / "prepared/validation.jsonl", [sft_row("P002")])
            inspection = train.inspect_inputs(valid_config())
            self.assertTrue(inspection["contains_example_data"])
            self.assertEqual(inspection["train_records"], 1)
            self.assertFalse(inspection["model_downloaded"])
            (root / "prepared/validation.jsonl").write_text("", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "验证集为空"):
                train.inspect_inputs(valid_config())

    def test_versions_and_git_commit(self):
        def version(name):
            if name == "missing":
                raise importlib.metadata.PackageNotFoundError(name)
            return "1.2.3"

        with mock.patch.object(importlib.metadata, "version", side_effect=version):
            self.assertEqual(train.package_versions(["ok", "missing"]), {
                "ok": "1.2.3", "missing": "not-installed"
            })
        with mock.patch.object(subprocess, "check_output", return_value="abc\n"):
            self.assertEqual(train.git_commit(), "abc")
        with mock.patch.object(subprocess, "check_output", side_effect=OSError()):
            self.assertEqual(train.git_commit(), "unknown")

    def test_train_main_dry_run_and_example_guard(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(common, "TRAINING_ROOT", Path(temp)):
            root = Path(temp)
            (root / "prepared").mkdir()
            common.write_jsonl(root / "prepared/train.jsonl", [sft_row("SYN_1", "EXAMPLE")])
            common.write_jsonl(root / "prepared/validation.jsonl", [sft_row("P002")])
            config_path = root / "config.json"
            config_path.write_text(json.dumps(valid_config()), encoding="utf-8")
            with mock.patch.object(sys, "argv", [
                "train_sft.py", "--config", str(config_path), "--dry-run"
            ]):
                train.main()
            with mock.patch.object(sys, "argv", ["train_sft.py", "--config", str(config_path)]):
                with self.assertRaisesRegex(RuntimeError, "虚构样例"):
                    train.main()


class MergeAndEvaluationEntrypointTests(unittest.TestCase):
    def test_merge_main_with_fake_ml_modules(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(common, "TRAINING_ROOT", Path(temp)):
            root = Path(temp)
            base = root / "base"
            adapter = root / "adapter"
            output = root / "merged"
            base.mkdir()
            adapter.mkdir()
            (base / "config.json").write_text("{}", encoding="utf-8")
            (adapter / "adapter_config.json").write_text("{}", encoding="utf-8")

            class FakeTokenizer:
                @classmethod
                def from_pretrained(cls, *args, **kwargs):
                    return cls()

                def save_pretrained(self, path):
                    (Path(path) / "tokenizer_config.json").write_text("{}", encoding="utf-8")

            class FakeMerged:
                def save_pretrained(self, path, **kwargs):
                    (Path(path) / "config.json").write_text("{}", encoding="utf-8")

            class FakePeft:
                def merge_and_unload(self, safe_merge=True):
                    return FakeMerged()

            transformers = types.ModuleType("transformers")
            transformers.AutoTokenizer = FakeTokenizer
            transformers.AutoModelForCausalLM = type("M", (), {
                "from_pretrained": classmethod(lambda cls, *a, **kw: object())
            })
            peft = types.ModuleType("peft")
            peft.PeftModel = type("P", (), {
                "from_pretrained": classmethod(lambda cls, *a, **kw: FakePeft())
            })
            torch = types.ModuleType("torch")
            torch.bfloat16 = "bf16"
            argv = [
                "merge_adapter.py", "--base-model", str(base), "--adapter", str(adapter),
                "--output", str(output),
            ]
            with mock.patch.object(sys, "argv", argv), mock.patch.dict(
                sys.modules, {"torch": torch, "transformers": transformers, "peft": peft}
            ):
                merge.main()
            self.assertTrue((output / "merge_manifest.json").is_file())
            with mock.patch.object(sys, "argv", argv), mock.patch.dict(
                sys.modules, {"torch": torch, "transformers": transformers, "peft": peft}
            ):
                with self.assertRaises(FileExistsError):
                    merge.main()

    def test_evaluate_main_preflight(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(common, "TRAINING_ROOT", Path(temp)):
            with mock.patch.object(sys, "argv", ["evaluate_model.py", "--model", "missing"]):
                with self.assertRaises(FileNotFoundError):
                    evaluate.main()


if __name__ == "__main__":
    unittest.main()
