"""Accounts, sessions, invites and access control.

Modes (TESSERA_AUTH):
  auto (default)  no users yet  -> local mode: only this machine (loopback) may use the app, as admin.
                  users exist   -> sign-in required.
  on              sign-in always required (a server with no users answers "setup required").
  off             no access control at all. For local development only.
TESSERA_PUBLIC=1 additionally lets anonymous visitors *read* the terminal (a public demo).

Roles: admin (trading controls, venue keys, config, users) > member (research tools) > anonymous viewer.

Passwords: scrypt (n=2^14, r=8, p=1, 16-byte salt). Sessions: 256-bit random tokens; only their SHA-256 is
stored. Cookie: HttpOnly, SameSite=Strict, Secure over HTTPS. State-changing API calls must also carry the
X-Tessera header, which a cross-site form or image cannot send (CSRF defence in depth).
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import secrets
import time
from collections import defaultdict, deque

from . import db

COOKIE = "tessera_session"
SESSION_DAYS = 14
MIN_PASSWORD = 10
ROLES = ("admin", "member")
RANK = {None: 0, "viewer": 1, "member": 2, "admin": 3}

# ------------------------------------------------------------------ access policy
# (method, path prefix) -> minimum role. First match wins; unmatched API calls need "member" for writes and
# "viewer" for reads. Paths outside /api and /ws (pages, static files) are always served; the page itself
# asks /api/auth/me and shows the sign-in form when needed.
POLICY = [
    ("*", "/api/auth/", None),                      # login, logout, signup, me: handled inside
    ("POST", "/api/t/control", "admin"),
    ("POST", "/api/t/setup", "admin"),
    ("POST", "/api/x/config", "admin"),
    ("POST", "/api/x/universe", "admin"),
    ("POST", "/api/x/exec/", "admin"),
    ("POST", "/api/x/alerts/", "admin"),
    ("POST", "/api/x/micro/shadow", "admin"),
    ("POST", "/api/x/gateway/test", "member"),       # dry run: sends nothing
    ("POST", "/api/x/gateway", "admin"),
    ("GET", "/api/x/exec", "member"),               # venue key status
    ("GET", "/api/x/audit", "admin"),
    ("GET", "/api/x/history", "member"),
    ("*", "/ws", "viewer"),
]


def required_role(method: str, path: str) -> str | None:
    for m, prefix, role in POLICY:
        if (m == "*" or m == method) and path.startswith(prefix):
            return role
    if path.startswith("/api/"):
        return "viewer" if method in ("GET", "HEAD") else "member"
    return None


def mode() -> str:
    return os.environ.get("TESSERA_AUTH", "auto").lower()


def public() -> bool:
    return os.environ.get("TESSERA_PUBLIC", "0") == "1"


def is_loopback(ip: str | None) -> bool:
    try:
        return ip is not None and ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False


# ------------------------------------------------------------------ passwords
def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${h.hex()}"


def check_password(pw: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=len(h) // 2)
        return hmac.compare_digest(got.hex(), h)
    except (ValueError, TypeError):
        return False


_DUMMY = hash_password(secrets.token_hex(8))      # equalises timing for unknown usernames


def validate_new(username: str, pw: str) -> None:
    if not (3 <= len(username) <= 32) or not all(c.isalnum() or c in "._-" for c in username):
        raise ValueError("username: 3–32 characters, letters, digits, . _ -")
    if len(pw) < MIN_PASSWORD:
        raise ValueError(f"password must be at least {MIN_PASSWORD} characters")
    if pw.lower() in (username.lower(), "password12", "tessera123", "1234567890"):
        raise ValueError("choose a less guessable password")


# ------------------------------------------------------------------ users
def n_users(dbp=None) -> int:
    return db.connect(dbp).execute("SELECT COUNT(*) FROM users WHERE disabled = 0").fetchone()[0]


def create_user(username: str, pw: str, role: str = "member", dbp=None) -> int:
    validate_new(username, pw)
    if role not in ROLES:
        raise ValueError("role must be admin or member")
    try:
        cur = db.connect(dbp).execute("INSERT INTO users (username, pw_hash, role, created) VALUES (?,?,?,?)",
                                      (username, hash_password(pw), role, db.now()))
    except Exception as e:  # sqlite3.IntegrityError
        raise ValueError("that username is taken") from e
    return cur.lastrowid


def set_password(user_id: int, pw: str, dbp=None) -> None:
    u = get_user(user_id, dbp)
    validate_new(u["username"], pw)
    con = db.connect(dbp)
    con.execute("UPDATE users SET pw_hash = ? WHERE id = ?", (hash_password(pw), user_id))
    con.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))      # sign out everywhere


def get_user(user_id: int, dbp=None) -> dict | None:
    r = db.connect(dbp).execute("SELECT id, username, role, created, last_login, disabled FROM users WHERE id = ?",
                                (user_id,)).fetchone()
    return dict(r) if r else None


def list_users(dbp=None) -> list[dict]:
    rows = db.connect(dbp).execute("SELECT id, username, role, created, last_login, disabled FROM users ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def update_user(user_id: int, role: str | None = None, disabled: bool | None = None, dbp=None) -> dict:
    con = db.connect(dbp)
    u = get_user(user_id, dbp)
    if u is None:
        raise ValueError("no such user")
    admins = con.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND disabled=0").fetchone()[0]
    losing_admin = u["role"] == "admin" and not u["disabled"] and ((role and role != "admin") or disabled)
    if losing_admin and admins <= 1:
        raise ValueError("the last admin cannot be demoted or disabled")
    if role:
        if role not in ROLES:
            raise ValueError("role must be admin or member")
        con.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
    if disabled is not None:
        con.execute("UPDATE users SET disabled = ? WHERE id = ?", (int(bool(disabled)), user_id))
        if disabled:
            con.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    return get_user(user_id, dbp)


# ------------------------------------------------------------------ login throttling
_fails: dict = defaultdict(deque)
FAIL_WINDOW, FAIL_MAX = 900.0, 8


def _throttled(key: str) -> bool:
    q, now = _fails[key], time.time()
    while q and now - q[0] > FAIL_WINDOW:
        q.popleft()
    return len(q) >= FAIL_MAX


def login(username: str, pw: str, ip: str | None, ua: str | None = None, dbp=None) -> tuple[str, dict]:
    """Returns (session token, user). Raises PermissionError on bad credentials or throttling."""
    keys = (f"ip:{ip}", f"user:{username.lower()}")
    if any(_throttled(k) for k in keys):
        raise PermissionError("too many failed attempts; try again in 15 minutes")
    r = db.connect(dbp).execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    ok = check_password(pw, r["pw_hash"] if r else _DUMMY) and r is not None and not r["disabled"]
    if not ok:
        for k in keys:
            _fails[k].append(time.time())
        raise PermissionError("wrong username or password")
    for k in keys:
        _fails.pop(k, None)
    return new_session(r["id"], ip, ua, dbp), get_user(r["id"], dbp)


def new_session(user_id: int, ip=None, ua=None, dbp=None) -> str:
    tok = secrets.token_urlsafe(32)
    con, t = db.connect(dbp), db.now()
    con.execute("INSERT INTO sessions (token_hash, user_id, created, expires, ip, ua) VALUES (?,?,?,?,?,?)",
                (_h(tok), user_id, t, t + SESSION_DAYS * 86_400_000, ip, (ua or "")[:200]))
    con.execute("UPDATE users SET last_login = ? WHERE id = ?", (t, user_id))
    con.execute("DELETE FROM sessions WHERE expires < ?", (t,))
    return tok


def session_user(tok: str | None, dbp=None) -> dict | None:
    if not tok:
        return None
    r = db.connect(dbp).execute(
        "SELECT u.id, u.username, u.role, s.expires FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND u.disabled = 0", (_h(tok),)).fetchone()
    if r is None or r["expires"] < db.now():
        return None
    return {"id": r["id"], "username": r["username"], "role": r["role"]}


def logout(tok: str | None, dbp=None) -> None:
    if tok:
        db.connect(dbp).execute("DELETE FROM sessions WHERE token_hash = ?", (_h(tok),))


def _h(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


# ------------------------------------------------------------------ invites
def create_invite(created_by: int | None, role: str = "member", days: int = 7, dbp=None) -> str:
    if role not in ROLES:
        raise ValueError("role must be admin or member")
    code = "-".join(secrets.token_hex(3).upper() for _ in range(3))     # e.g. 3F9A1C-0B77E2-91D4A0
    db.connect(dbp).execute("INSERT INTO invites (code_hash, hint, role, created_by, created, expires) VALUES (?,?,?,?,?,?)",
                            (_h(code), code[:4] + "…", role, created_by, db.now(), db.now() + days * 86_400_000))
    return code


def list_invites(dbp=None) -> list[dict]:
    rows = db.connect(dbp).execute(
        "SELECT i.hint, i.role, i.created, i.expires, i.used_at, u.username AS used_by FROM invites i "
        "LEFT JOIN users u ON u.id = i.used_by ORDER BY i.created DESC LIMIT 100").fetchall()
    return [dict(r) for r in rows]


def redeem_invite(code: str, username: str, pw: str, dbp=None) -> int:
    con = db.connect(dbp)
    r = con.execute("SELECT * FROM invites WHERE code_hash = ?", (_h(code.strip().upper()),)).fetchone()
    if r is None or r["used_by"] is not None or r["expires"] < db.now():
        raise PermissionError("invite code is invalid, used or expired")
    uid = create_user(username, pw, r["role"], dbp)
    cur = con.execute("UPDATE invites SET used_by = ?, used_at = ? WHERE code_hash = ? AND used_by IS NULL",
                      (uid, db.now(), r["code_hash"]))
    if cur.rowcount != 1:                     # lost a race with another redemption
        con.execute("DELETE FROM users WHERE id = ?", (uid,))
        raise PermissionError("invite code is invalid, used or expired")
    return uid


# ------------------------------------------------------------------ request resolution
def resolve(tok: str | None, client_ip: str | None, dbp=None) -> dict | None:
    """Who is making this request? None = anonymous."""
    m = mode()
    if m == "off":
        return {"id": 0, "username": "local", "role": "admin", "local": True}
    u = session_user(tok, dbp)
    if u:
        return u
    if m == "auto" and n_users(dbp) == 0 and is_loopback(client_ip):
        return {"id": 0, "username": "local", "role": "admin", "local": True}
    return None


def allowed(user: dict | None, need: str | None) -> bool:
    if need is None:
        return True
    have = user["role"] if user else ("viewer" if public() else None)
    return RANK.get(have, 0) >= RANK[need]
