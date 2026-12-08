"""Platform configuration. Every path lives under the project folder."""
import os
from zoneinfo import ZoneInfo
from pathlib import Path

PROJ = Path(os.environ.get("PROJ", "/SMIIPdata3/lh449/full_duoplex"))
DATA = PROJ / "data"
DB_PATH = DATA / "db" / "platform.sqlite3"
REC_DIR = DATA / "recordings"            # data/recordings/<interview_id>/<session_id>/
EXPORT_DIR = DATA / "exports"
WEB_DIR = PROJ / "app" / "web"
LOG_DIR = PROJ / "logs"
SECRET_FILE = DATA / "db" / "secret.key"  # cookie signing key (generated on first start)

APP_HOST = os.environ.get("APP_HOST", "127.0.0.1")   # network exposure is on hold: localhost only (use an SSH tunnel)
APP_PORT = int(os.environ.get("APP_PORT", "18100"))

SOPHON_PORT = int(os.environ.get("SOPHON_PORT", "18000"))
SOPHON_WS = f"ws://127.0.0.1:{SOPHON_PORT}/v1/realtime"
SOPHON_BRIDGE = f"http://127.0.0.1:{SOPHON_PORT + 700}"
SOPHON_HTTP = f"http://127.0.0.1:{SOPHON_PORT}"
SOPHON_VOICE = os.environ.get("SOPHON_VOICE", "chelsie")
ASR_MODEL = PROJ / "models" / "Qwen3-ASR-0.6B-hf"

MAX_CONCURRENT_INTERVIEWS = 1          # the voice engine serves one conversation smoothly; others wait in line (waitlist.py)
SESSION_COOKIE = "fd_session"
SESSION_TTL_S = 12 * 3600

SR_IN = 16000      # browser -> server, participant microphone
SR_OUT = 24000     # model speech
FRAME_S = 0.1
# interviewer speech starts playing this long after its first chunk arrives (and again after the queue has run dry): the
# jitter buffer. The engine sends a reply in chunks that grow (0.16 s, 0.32 s, 0.64 s ...); early ones often arrive 50-150 ms
# after the one before has played, and the engine is late now and then mid-reply too. With 0.3 s, 87% of the replies of
# sessions 60-87 would have played without a break (11% before). Sent to the browser in the ready message.
PLAYOUT_DELAY_S = 0.3

for d in (DB_PATH.parent, REC_DIR, EXPORT_DIR, LOG_DIR):
    d.mkdir(parents=True, exist_ok=True)

DISPLAY_TZ = ZoneInfo("Asia/Shanghai")      # times in exports, emails and the admin pages are Beijing time
