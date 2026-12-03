"""Passwords (scrypt, stdlib) and signed session cookies (HMAC-SHA256)."""
import base64, hashlib, hmac, json, os, secrets, time
from fastapi import HTTPException, Request
from . import db
from .config import SECRET_FILE, SESSION_COOKIE, SESSION_TTL_S

if not SECRET_FILE.exists():
    SECRET_FILE.write_bytes(secrets.token_bytes(32)); os.chmod(SECRET_FILE, 0o600)
_KEY = SECRET_FILE.read_bytes()


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def check_password(pw: str, stored: str) -> bool:
    try:
        _, s, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(s), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(got, base64.b64decode(h))
    except Exception:
        return False


def make_token(user_id: int, role: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"u": user_id, "r": role, "t": int(time.time())}).encode()).decode()
    sig = hmac.new(_KEY, body.encode(), hashlib.sha256).hexdigest()
    return body + "." + sig


def read_token(tok):
    if not tok or "." not in tok: return None
    body, sig = tok.rsplit(".", 1)
    if not hmac.compare_digest(sig, hmac.new(_KEY, body.encode(), hashlib.sha256).hexdigest()): return None
    try: d = json.loads(base64.urlsafe_b64decode(body))
    except Exception: return None
    if time.time() - d["t"] > SESSION_TTL_S: return None
    u = db.q1("SELECT id, username, role, code, active FROM users WHERE id=?", (d["u"],))
    if not u or not u["active"] or u["role"] != d["r"]: return None
    return u


def current_user(request: Request):
    u = read_token(request.cookies.get(SESSION_COOKIE))
    if not u: raise HTTPException(401, "请先登录")
    return u


def require_admin(request: Request):
    u = current_user(request)
    if u["role"] != "admin": raise HTTPException(403, "无权限")
    return u


def require_participant(request: Request):
    u = current_user(request)
    if u["role"] != "participant": raise HTTPException(403, "仅限参与者")
    return u


def random_password(n=10) -> str:
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(n))
