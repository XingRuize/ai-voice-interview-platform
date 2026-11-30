"""Load immutable paths and operator settings for the local application."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    root: Path
    public: Path
    data: Path
    logs: Path
    runtime_log: Path


def load_json(path: Path):
    """Read one UTF-8 JSON document."""
    return json.loads(path.read_text(encoding="utf-8"))


def build_paths(root: Path | None = None) -> AppPaths:
    """Build all application paths from one explicit root."""
    base = (root or Path(__file__).resolve().parents[1]).resolve()
    logs = base / "logs"
    return AppPaths(
        root=base,
        public=base / "public",
        data=base / "data",
        logs=logs,
        runtime_log=logs / "web_app.log",
    )


PATHS = build_paths()
BASE_DIR = PATHS.root
PUBLIC_DIR = PATHS.public
DATA_DIR = PATHS.data
LOG_DIR = PATHS.logs
RUNTIME_LOG = PATHS.runtime_log
SETTINGS = load_json(BASE_DIR / "settings.json")
QUESTIONS = load_json(BASE_DIR / "questions.json")["questions"]
DEMO_QUESTIONS = load_json(BASE_DIR / "demo_questions.json")["questions"]
HOST = SETTINGS.get("web_host", "127.0.0.1")
PORT = int(SETTINGS.get("web_port", 8765))
ADMIN_PIN = str(SETTINGS.get("admin_pin", "2468"))
MAX_BODY = 80 * 1024 * 1024

