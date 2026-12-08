"""SQLite storage (single app process; rollback journal, safe on this NFS mount for one writer)."""
import json, sqlite3, threading, time
from contextlib import contextmanager
from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, pw_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('participant','admin')),
  code TEXT, age INTEGER, notes TEXT, active INTEGER NOT NULL DEFAULT 1,
  created_at REAL NOT NULL, last_login REAL
);
CREATE TABLE IF NOT EXISTS interviews (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
  status TEXT NOT NULL DEFAULT 'not_started',      -- not_started | in_progress | completed | stopped_safety
  current_item INTEGER NOT NULL DEFAULT 1,          -- outline item the interviewer is on
  summary TEXT NOT NULL DEFAULT '',                 -- running notes passed to the model (memory / resume)
  preferred_name TEXT, created_at REAL NOT NULL, started_at REAL, completed_at REAL, updated_at REAL
);
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY, interview_id INTEGER NOT NULL REFERENCES interviews(id),
  started_at REAL NOT NULL, ended_at REAL, end_reason TEXT,   -- completed | participant_exit | silence_pause | disconnected | server_error | safety_stop
  start_item INTEGER, end_item INTEGER, duration_s REAL, rec_dir TEXT, client TEXT
);
CREATE TABLE IF NOT EXISTS turns (
  id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES sessions(id),
  speaker TEXT NOT NULL CHECK (speaker IN ('participant','interviewer')),
  t_start REAL, t_end REAL, text TEXT, item INTEGER, scripted INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS incidents (
  id INTEGER PRIMARY KEY, interview_id INTEGER NOT NULL, session_id INTEGER, created_at REAL NOT NULL,
  level TEXT NOT NULL,                 -- high (interview stopped) | moderate (flagged, continued)
  category TEXT, reason TEXT, trigger_text TEXT, t_offset REAL, action TEXT,
  emailed INTEGER NOT NULL DEFAULT 0, email_error TEXT,
  reviewed_by TEXT, reviewed_at REAL, review_notes TEXT
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, at REAL NOT NULL, actor TEXT, action TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS idx_turns_session ON turns(session_id);
CREATE INDEX IF NOT EXISTS idx_sessions_interview ON sessions(interview_id);
"""

_lock = threading.RLock()
_conn = None


def conn():
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None, timeout=30)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA foreign_keys=ON")
        _conn.executescript(SCHEMA); _migrate(_conn)
    return _conn


ADDED = [   # columns added after the first release (CREATE TABLE IF NOT EXISTS leaves an existing table as it was)
    ("users", "test_kind", "TEXT"),          # NULL: participant | manual: a person testing the platform | auto: automated tests
    ("users", "ec_email", "TEXT"),           # emergency contact, entered by the participant on the start page (mailer.py)
    ("users", "ec_name", "TEXT"),            # the name this contact knows the participant by (used in the mail to the contact)
    ("users", "ec_consent_at", "REAL"),       # when the participant last agreed that this contact is e-mailed in an emergency
    ("incidents", "contact_to", "TEXT"),      # where the mail to the emergency contact went (fixed at its first try)
    ("incidents", "contact_name", "TEXT"),
    ("incidents", "contact_emailed", "INTEGER NOT NULL DEFAULT 0"),
    ("incidents", "contact_email_error", "TEXT"),
]


def _migrate(c):
    for table, col, decl in ADDED:
        if col not in {r[1] for r in c.execute("PRAGMA table_info(%s)" % table)}:
            c.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, col, decl))


@contextmanager
def tx():
    with _lock:
        c = conn(); c.execute("BEGIN IMMEDIATE")
        try:
            yield c; c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK"); raise


def q(sql, args=()):
    with _lock:
        return [dict(r) for r in conn().execute(sql, args).fetchall()]


def q1(sql, args=()):
    r = q(sql, args); return r[0] if r else None


def run(sql, args=()):
    with _lock:
        cur = conn().execute(sql, args); return cur.lastrowid


def get_setting(key, default=None):
    r = q1("SELECT value FROM settings WHERE key=?", (key,))
    return json.loads(r["value"]) if r else default


def set_setting(key, value):
    run("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value, ensure_ascii=False)))


def audit(actor, action, detail=""):
    run("INSERT INTO audit(at,actor,action,detail) VALUES(?,?,?,?)", (time.time(), actor, action, detail))
