"""Privacy-minimised local diagnostic logging."""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

from .config import LOG_DIR, RUNTIME_LOG


class RuntimeLogger:
    """Serialize small operational events without interview content."""

    def __init__(self, log_dir: Path = LOG_DIR, log_path: Path = RUNTIME_LOG):
        self.log_dir = log_dir
        self.log_path = log_path
        self._lock = threading.Lock()

    def write(self, event, request_id="-", detail=""):
        self.log_dir.mkdir(parents=True, exist_ok=True)
        clean_detail = str(detail).replace("\r", " ").replace("\n", " ")
        timestamp = datetime.now().isoformat(timespec="seconds")
        line = f"{timestamp} [{request_id}] {event} {clean_detail}".rstrip()
        with self._lock:
            with self.log_path.open("a", encoding="utf-8") as log_file:
                log_file.write(line + "\n")
        print(line, flush=True)


LOGGER = RuntimeLogger()


def runtime_log(event, request_id="-", detail=""):
    """Compatibility function used by HTTP and server components."""
    LOGGER.write(event, request_id, detail)
