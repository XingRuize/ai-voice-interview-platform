"""Backups of the platform data, made by the app itself (no cron job: nothing of the project lives outside its folder).

Where: backups/ in the project folder, on the same network drive as the data (SMIIPdata3). That guards against a damaged
database, a bad change and files deleted by mistake, not against losing the drive itself (the choice of 2026-12-08).
- backups/hourly/<YYYYmmdd-HH>.sqlite3: the database, every hour on the hour (Beijing time); the newest 48 are kept.
- backups/nightly/<YYYYmmdd>/: every night at 03:00 Beijing time; the newest 30 are kept. The database, everything else in
  data/ (recordings, exports, clips of the fixed lines, account lists, tunnel credentials) and the code, which is not under
  version control (app/, run/, eval/, README.md, env.sh, the engine with its plugin and settings, not its .venv). A file
  unchanged since the night before is a hard link to the copy of that night, so each night is complete on its own and only
  takes the space of what changed.
The database is copied with the SQLite backup API (a consistent copy while the app writes) and the copy must pass
PRAGMA integrity_check before it is kept. The nightly copy waits while an interview is live (up to 3 h), runs at the lowest
CPU and disk priority with a bandwidth cap (the drive is shared), and is not made with less than 50 GB free on the drive.
backups/status.json says how the last of each went; the admin overview shows it (summary()).
By hand: PYTHONPATH=app python -m server.backup [hourly|nightly]. Restoring: README, "Backups"."""
import asyncio, fcntl, json, logging, os, shutil, sqlite3, subprocess, threading, time
from datetime import datetime, timedelta
from pathlib import Path
from .config import DB_PATH, DISPLAY_TZ, PROJ

log = logging.getLogger("backup")
ROOT = PROJ / "backups"
HOURLY, NIGHTLY, STATUS = ROOT / "hourly", ROOT / "nightly", ROOT / "status.json"
KEEP = {"hourly": 48, "nightly": 30}
NIGHT_HOUR = 3                    # Beijing time
BUSY_WAIT_S = 3 * 3600            # the nightly copy waits at most this long for the live interviews to end
BUSY_POLL_S = 60
MIN_FREE_GB = 50
BWLIMIT_KB = 40000                # rsync, KB/s
SOURCES = ["data", "app", "run", "eval", "README.md", "env.sh", "third_party/sophon-realtime"]     # relative to PROJ
EXCLUDE = ["/data/db/platform.sqlite3*",            # copied through the backup API
           "/third_party/sophon-realtime/flash/.venv/", "/third_party/sophon-realtime/flash/.cache/",
           "/third_party/sophon-realtime/flash/logs/", "__pycache__/"]
_lock = threading.Lock()          # one backup at a time in this process; the file lock (run) also against a run by hand
_night_task = None


def _now(): return datetime.now(DISPLAY_TZ)


def _copy_db(dst: Path):
    """The database into dst, consistent and checked."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name("." + dst.name + ".part")
    if part.exists(): part.unlink()
    src = sqlite3.connect(DB_PATH, timeout=60); out = sqlite3.connect(part)
    try:
        src.backup(out)
        check = out.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        out.close(); src.close()
    if check != "ok":
        part.unlink(); raise RuntimeError("integrity check of the copy: " + str(check)[:200])
    os.replace(part, dst)


def _snapshots(d: Path):
    return sorted(p for p in d.iterdir() if not p.name.startswith(".")) if d.is_dir() else []


def _remove(p: Path):
    if p.is_dir() and not p.is_symlink(): shutil.rmtree(p, ignore_errors=True)
    else: p.unlink(missing_ok=True)


def _prune(kind):
    d = HOURLY if kind == "hourly" else NIGHTLY
    for p in (list(d.iterdir()) if d.is_dir() else []):    # what a run cut short left (we hold the lock: none is running)
        if p.name.startswith("."): _remove(p)
    for p in _snapshots(d)[:-KEEP[kind]]: _remove(p)


def _hourly():
    name = _now().strftime("%Y%m%d-%H") + ".sqlite3"
    _copy_db(HOURLY / name)
    return {"name": name, "bytes": (HOURLY / name).stat().st_size}


def _nightly():
    free = shutil.disk_usage(PROJ).free
    if free < MIN_FREE_GB * 1e9: raise RuntimeError("only %.0f GB free on the drive (needs %d)" % (free / 1e9, MIN_FREE_GB))
    name = _now().strftime("%Y%m%d")
    prev = (_snapshots(NIGHTLY) or [None])[-1]
    part = NIGHTLY / ("." + name + ".part"); shutil.rmtree(part, ignore_errors=True); part.mkdir(parents=True)
    _copy_db(part / "data" / "db" / "platform.sqlite3")
    cmd = ["nice", "-n", "19", "ionice", "-c", "3", "rsync", "-rltpR", "--bwlimit=%d" % BWLIMIT_KB]
    if prev: cmd.append("--link-dest=" + str(prev))
    cmd += ["--exclude=" + x for x in EXCLUDE] + [s for s in SOURCES if (PROJ / s).exists()] + [str(part) + "/"]
    r = subprocess.run(cmd, cwd=PROJ, capture_output=True, text=True)
    if r.returncode not in (0, 24):                         # 24: a file vanished while copying (a temporary file)
        raise RuntimeError("rsync exit %d: %s" % (r.returncode, (r.stderr or "").strip()[-300:]))
    files = size = new = 0
    for dp, _, fs in os.walk(part):
        for f in fs:
            st = os.lstat(os.path.join(dp, f)); files += 1; size += st.st_size
            if st.st_nlink == 1: new += st.st_size
    info = {"name": name, "files": files, "bytes": size, "new_bytes": new, "linked_to": prev.name if prev else None}
    (part / "MANIFEST.json").write_text(json.dumps(dict(info, made=_now().isoformat(timespec="seconds")), indent=1))
    dst = NIGHTLY / name
    if dst.exists():                                        # a second copy the same day replaces the first
        old = NIGHTLY / ("." + name + ".old"); os.replace(dst, old); os.replace(part, dst); _remove(old)
    else:
        os.replace(part, dst)
    return info


def _status():
    try: return json.loads(STATUS.read_text())
    except Exception: return {}


def run(kind):
    """One backup now (hourly | nightly), with its result in status.json. Blocking: call it in a thread."""
    with _lock:
        ROOT.mkdir(parents=True, exist_ok=True); os.chmod(ROOT, 0o700)
        with open(ROOT / ".lock", "a") as lk:
            fcntl.lockf(lk, fcntl.LOCK_EX)
            t0 = time.time(); st = _status(); cur = st.get(kind) or {}
            try:
                info = _hourly() if kind == "hourly" else _nightly()
                _prune(kind)
                cur = dict(info, ok_at=t0, took_s=round(time.time() - t0, 1), error=None, error_at=None)
                log.info("%s backup %s in %.1f s", kind, info["name"], cur["took_s"])
            except Exception as e:
                cur = dict(cur, error=repr(e)[:300], error_at=t0)
                log.exception("%s backup failed", kind)
            st[kind] = cur
            tmp = STATUS.with_name(".status.json.part"); tmp.write_text(json.dumps(st, indent=1)); os.replace(tmp, STATUS)
            return cur


async def _night(busy):
    t0 = time.monotonic()
    while busy() and time.monotonic() - t0 < BUSY_WAIT_S: await asyncio.sleep(BUSY_POLL_S)
    await asyncio.to_thread(run, "nightly")


def _start_night(busy):
    global _night_task
    if _night_task is None or _night_task.done(): _night_task = asyncio.create_task(_night(busy))


async def loop(busy=lambda: False):
    """Every hour on the hour the database, at 03:00 also the nightly copy. At start-up, what is overdue."""
    await asyncio.sleep(60)                                  # the app starts first
    st, now = _status(), time.time()
    if now - ((st.get("hourly") or {}).get("ok_at") or 0) > 3600: await asyncio.to_thread(run, "hourly")
    if now - ((st.get("nightly") or {}).get("ok_at") or 0) > 26 * 3600: _start_night(busy)
    while True:
        now = _now(); nxt = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        await asyncio.sleep((nxt - now).total_seconds())
        try:
            await asyncio.to_thread(run, "hourly")
            if nxt.hour == NIGHT_HOUR: _start_night(busy)
        except Exception:
            log.exception("backup loop")


def summary():
    """For the admin overview: when the last good copies were made, and what is wrong."""
    st, now = _status(), time.time()
    h, n = st.get("hourly") or {}, st.get("nightly") or {}
    problems = []
    if now - (h.get("ok_at") or 0) > 2 * 3600: problems.append("数据库超过 2 小时没有备份")
    if now - (n.get("ok_at") or 0) > 26 * 3600: problems.append("超过 26 小时没有完整备份")
    for k, x in (("数据库", h), ("完整", n)):
        if x.get("error") and (x.get("error_at") or 0) >= (x.get("ok_at") or 0): problems.append(k + "备份失败：" + x["error"])
    return {"ok": not problems, "hourly_at": h.get("ok_at"), "nightly_at": n.get("ok_at"), "problems": problems}


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    print(json.dumps(run(sys.argv[1] if len(sys.argv) > 1 else "nightly"), indent=1))
