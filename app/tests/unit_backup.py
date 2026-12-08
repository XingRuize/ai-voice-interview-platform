"""Offline check of the backups (backup.py), in a throw-away project folder under tmp/ (never the real data): the database
copy is consistent and checked, the nightly copy has what it should and not what it should not, files unchanged since the
night before are shared with it, old copies go, a failure is recorded and shown, the nightly copy waits for live interviews.
usage: PYTHONPATH=app python app/tests/unit_backup.py"""
import asyncio, json, os, shutil, sqlite3, subprocess, sys, tempfile, time
from datetime import datetime
from pathlib import Path

REAL = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp(prefix="unit_backup_", dir=REAL / "tmp"))
os.environ["PROJ"] = str(TMP)
from server import backup as B
from server.config import DISPLAY_TZ

FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)

def put(rel, data=b"x", mode=None):
    p = TMP / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
    if mode: os.chmod(p, mode)
    return p

def rows(path):
    c = sqlite3.connect(path)
    try: return c.execute("SELECT COUNT(*) FROM t").fetchone()[0], c.execute("PRAGMA integrity_check").fetchone()[0]
    finally: c.close()

def at(day, hour=3): B._now = lambda: datetime(2026, 12, day, hour, 0, tzinfo=DISPLAY_TZ)

# a small project
db = sqlite3.connect(TMP / "data/db/platform.sqlite3"); db.execute("CREATE TABLE t(x)")
db.executemany("INSERT INTO t VALUES(?)", [(i,) for i in range(100)]); db.commit()
put("data/db/secret.key", b"k" * 32, 0o600)
rec = put("data/recordings/interview_0001/session_0001/participant.wav", os.urandom(200000))
put("data/recordings/interview_0001/session_0001/events.jsonl", b"{}\n")
put("data/exports/export.zip", b"zip"); put("data/lines/chelsie/a.wav", b"wav")
put("app/server/main.py", b"print()"); put("app/server/__pycache__/main.cpython-312.pyc", b"pyc")
put("README.md", b"# readme"); put("run/start.sh", b"#!/bin/sh")
put("third_party/sophon-realtime/flash/plugin/duplex.py", b"plugin")
put("third_party/sophon-realtime/flash/.venv/lib/big.so", b"venv"); put("third_party/sophon-realtime/flash/logs/x.log", b"log")
put("models/m.safetensors", b"model"); put("tmp/scratch", b"tmp")

check("backups go to the project folder", B.ROOT == TMP / "backups", B.ROOT)

# ---- hourly: the database, consistent while someone writes ----
w = sqlite3.connect(TMP / "data/db/platform.sqlite3", isolation_level=None)
w.execute("BEGIN IMMEDIATE"); w.execute("INSERT INTO t VALUES(-1)")          # a write not committed yet
at(8, 10); r = B.run("hourly")
w.execute("COMMIT"); w.close()
h = B.HOURLY / "20261208-10.sqlite3"
check("hourly: the database copied and checked", r.get("error") is None and h.exists() and rows(h) == (100, "ok"), (r, rows(h) if h.exists() else None))
check("hourly: a write not yet committed is not in the copy", rows(h)[0] == 100)
for hr in (11, 12, 13): at(8, hr); B.KEEP["hourly"] = 2; B.run("hourly")
check("hourly: the newest are kept", sorted(p.name for p in B.HOURLY.iterdir()) == ["20261208-12.sqlite3", "20261208-13.sqlite3"],
      sorted(p.name for p in B.HOURLY.iterdir()))

# ---- nightly ----
at(8); n1 = B.run("nightly"); d1 = B.NIGHTLY / "20261208"
check("nightly: made", n1.get("error") is None and d1.is_dir(), n1)
have = {str(p.relative_to(d1)) for p in d1.rglob("*") if p.is_file()}
want = {"data/db/platform.sqlite3", "data/db/secret.key", "data/recordings/interview_0001/session_0001/participant.wav",
        "data/recordings/interview_0001/session_0001/events.jsonl", "data/exports/export.zip", "data/lines/chelsie/a.wav",
        "app/server/main.py", "README.md", "run/start.sh", "third_party/sophon-realtime/flash/plugin/duplex.py", "MANIFEST.json"}
check("nightly: data, code and the engine plugin are in it", want <= have, sorted(want - have))
check("nightly: no caches, .venv, engine logs, models or tmp", not (have - want), sorted(have - want))
check("nightly: the database copy is whole (101 rows, checked)", rows(d1 / "data/db/platform.sqlite3") == (101, "ok"))
check("nightly: the recording is byte for byte the same", (d1 / "data/recordings/interview_0001/session_0001/participant.wav").read_bytes() == rec.read_bytes())
check("nightly: private files stay private (0600)", oct(os.stat(d1 / "data/db/secret.key").st_mode & 0o777) == "0o600",
      oct(os.stat(d1 / "data/db/secret.key").st_mode & 0o777))
man = json.loads((d1 / "MANIFEST.json").read_text())
check("nightly: manifest", man["files"] == len(want) - 1 and man["linked_to"] is None, man)

# ---- the next night: unchanged files shared, changed and new ones copied ----
put("data/recordings/interview_0001/session_0001/events.jsonl", b"{}\n{\"t\": 1}\n")
put("data/recordings/interview_0002/session_0003/participant.wav", os.urandom(1000))
at(9); n2 = B.run("nightly"); d2 = B.NIGHTLY / "20261209"
same = lambda rel: os.stat(d1 / rel).st_ino == os.stat(d2 / rel).st_ino
check("next night: an unchanged recording is shared, not copied again", same("data/recordings/interview_0001/session_0001/participant.wav"))
check("next night: a changed file is copied", not same("data/recordings/interview_0001/session_0001/events.jsonl")
      and (d2 / "data/recordings/interview_0001/session_0001/events.jsonl").read_bytes().count(b"\n") == 2)
check("next night: a new recording is in it", (d2 / "data/recordings/interview_0002/session_0003/participant.wav").exists())
check("next night: only what changed takes space", n2["linked_to"] == "20261208" and n2["new_bytes"] < 20000, (n2["new_bytes"], n2["linked_to"]))
check("next night: the night before is untouched", (d1 / "data/recordings/interview_0001/session_0001/events.jsonl").read_bytes() == b"{}\n")

# ---- the same day again replaces that day; old nights go; what a cut run left goes ----
at(9, 15); B.run("nightly")
check("same day again: one copy of the day", sorted(p.name for p in B.NIGHTLY.iterdir()) == ["20261208", "20261209"],
      sorted(p.name for p in B.NIGHTLY.iterdir()))
(B.NIGHTLY / ".20261210.part" / "data").mkdir(parents=True)
B.KEEP["nightly"] = 3
for d in (10, 11): at(d); B.run("nightly")
check("old nights go, the newest are kept", sorted(p.name for p in B.NIGHTLY.iterdir()) == ["20261209", "20261210", "20261211"],
      sorted(p.name for p in B.NIGHTLY.iterdir()))
check("a deleted night does not take the shared files with it", (B.NIGHTLY / "20261211/data/recordings/interview_0001/session_0001/participant.wav").read_bytes() == rec.read_bytes())

# ---- failure: recorded, shown, the last good copy kept ----
good = json.loads(B.STATUS.read_text())["nightly"]["ok_at"]
B.MIN_FREE_GB = 10 ** 9; at(12); f = B.run("nightly"); B.MIN_FREE_GB = 50
st = json.loads(B.STATUS.read_text())["nightly"]
check("a failed night is recorded, the last good one kept", "GB free" in (f.get("error") or "") and st["ok_at"] == good
      and not (B.NIGHTLY / "20261212").exists(), st)
s = B.summary()
check("the overview shows the failure", not s["ok"] and any("完整备份失败" in p for p in s["problems"]), s)
at(12); B.run("nightly"); B.run("hourly"); s = B.summary()
check("after a good night the overview is clear", s["ok"] and s["problems"] == [], s)
st = json.loads(B.STATUS.read_text()); st["nightly"]["ok_at"] -= 27 * 3600; B.STATUS.write_text(json.dumps(st))
check("a night missed is shown", "超过 26 小时没有完整备份" in B.summary()["problems"], B.summary())

# ---- the nightly copy waits while an interview is live, but not for ever ----
async def waits():
    ran, live, real_run = [], [True], B.run
    B.run = lambda kind: ran.append(time.monotonic() - t0) or {}
    B.BUSY_POLL_S, B.BUSY_WAIT_S = 0.05, 5
    t0 = time.monotonic(); asyncio.get_running_loop().call_later(0.3, lambda: live.__setitem__(0, False))
    await B._night(lambda: live[0])
    check("nightly: waits for the live interview to end", len(ran) == 1 and 0.3 <= ran[0] < 1, ran)
    ran.clear(); B.BUSY_WAIT_S = 0.4; t0 = time.monotonic()
    await B._night(lambda: True)
    check("nightly: runs anyway after the longest wait", len(ran) == 1 and 0.4 <= ran[0] < 1.5, ran)
    B.run = real_run
asyncio.run(waits())

# ---- by hand ----
env = dict(os.environ, PROJ=str(TMP), PYTHONPATH=str(REAL / "app"))
p = subprocess.run([sys.executable, "-m", "server.backup", "hourly"], env=env, capture_output=True, text=True)
check("by hand: python -m server.backup hourly", p.returncode == 0 and json.loads(p.stdout).get("error") is None, (p.returncode, p.stdout[-200:], p.stderr[-300:]))

db.close()
shutil.rmtree(TMP)
print("\n%d failed: %s" % (len(FAILS), FAILS) if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
