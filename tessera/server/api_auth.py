"""Sign-in API and the access-control middleware (HTTP and WebSocket)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import auth as A
from .. import db

router = APIRouter(prefix="/api/auth")

AUDIT_BODY = ("/api/t/control", "/api/x/config", "/api/x/universe", "/api/x/micro/shadow")
SECRET_PATHS = ("/api/auth/", "/api/x/exec/keys", "/api/x/alerts/config")      # never log bodies


def _ip(scope) -> str | None:
    """Client address, or None when the request came through a proxy: a proxy on this machine would otherwise
    make every visitor look local (and local mode is admin)."""
    hdrs = {k.decode().lower() for k, _ in scope.get("headers", [])}
    if hdrs & {"x-forwarded-for", "forwarded", "x-real-ip"}:
        return None
    c = scope.get("client")
    return c[0] if c else None


LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _local_host(scope) -> bool:
    """Is the Host header a loopback name? A page on another site can point its own domain at 127.0.0.1
    (DNS rebinding) and then talk to us same-origin, so local-mode admin also requires a local Host."""
    import os
    host = (_header(scope, b"host") or "").strip().lower()
    name = host[1:host.index("]")] if host.startswith("[") and "]" in host else host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    extra = {h.strip().lower() for h in os.environ.get("TESSERA_ALLOWED_HOSTS", "").split(",") if h.strip()}
    return name in LOCAL_HOSTS | extra


def _cookie(scope) -> str | None:
    for k, v in scope.get("headers", []):
        if k == b"cookie":
            for part in v.decode("latin-1").split(";"):
                name, _, val = part.strip().partition("=")
                if name == A.COOKIE:
                    return val
    return None


def _header(scope, name: bytes) -> str | None:
    for k, v in scope.get("headers", []):
        if k == name:
            return v.decode("latin-1")
    return None


class AccessControl:
    """Pure ASGI middleware: resolves the user, enforces the role policy and CSRF header, writes the audit log."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        path = scope["path"]
        method = scope.get("method", "WS") if scope["type"] == "http" else "WS"
        need = A.required_role("GET" if method == "WS" else method, path)
        ip = _ip(scope)
        user = A.resolve(_cookie(scope), ip)
        if user and user.get("local") and A.mode() == "auto" and not _local_host(scope):
            user = None                                  # local mode only for requests addressed to localhost
        scope.setdefault("state", {})["user"] = user

        async def deny(code, msg):
            if scope["type"] == "websocket":             # accept, then close with an app code the page can read
                await receive()
                await send({"type": "websocket.accept"})
                await send({"type": "websocket.close", "code": 4401 if code == 401 else 4403, "reason": msg[:100]})
                return
            await self._respond(send, code, json.dumps({"detail": msg}).encode())

        if not A.allowed(user, need):
            if user is None and A.mode() != "off":
                setup = A.n_users() == 0
                return await deny(401, "setup required: create an admin with `python -m tessera user add <name> --role admin`"
                                  if setup and not A.is_loopback(ip) else "sign in required")
            return await deny(403, "your role does not allow this")

        writes = scope["type"] == "http" and method not in ("GET", "HEAD", "OPTIONS") and path.startswith("/api/")
        if writes and _header(scope, b"x-tessera") != "1":
            return await deny(403, "missing X-Tessera header (cross-site request blocked)")
        if not writes or path.startswith("/api/auth/"):
            return await self.app(scope, receive, send)

        # audit state-changing calls: keep the body for a few whitelisted control paths
        chunks, status = [], {"code": 0}

        async def rcv():
            m = await receive()
            if m["type"] == "http.request" and path in AUDIT_BODY:
                chunks.append(m.get("body", b""))
            return m

        async def snd(m):
            if m["type"] == "http.response.start":
                status["code"] = m["status"]
            await send(m)

        try:
            await self.app(scope, rcv, snd)
        finally:
            detail = {}
            if chunks and not any(path.startswith(p) for p in SECRET_PATHS):
                try:
                    detail = json.loads(b"".join(chunks) or b"{}")
                except ValueError:
                    detail = {"raw_bytes": sum(map(len, chunks))}
            try:
                db.audit(user["username"] if user else None, ip, method, path, status["code"], detail)
            except Exception:  # noqa: BLE001  audit must never break a request
                pass

    @staticmethod
    async def _respond(send, code, body):
        await send({"type": "http.response.start", "status": code,
                    "headers": [(b"content-type", b"application/json"), (b"cache-control", b"no-store")]})
        await send({"type": "http.response.body", "body": body})


# ------------------------------------------------------------------ endpoints
def _user(req: Request):
    return req.scope.get("state", {}).get("user")


def _need(req: Request, role: str):
    u = _user(req)
    if not A.allowed(u, role) or (u is None):
        raise HTTPException(401 if u is None else 403, "sign in required" if u is None else "admin only")
    return u


def _set_cookie(resp: JSONResponse, req: Request, tok: str | None):
    secure = req.url.scheme == "https" or req.headers.get("x-forwarded-proto") == "https"
    if tok is None:
        resp.delete_cookie(A.COOKIE, path="/")
    else:
        resp.set_cookie(A.COOKIE, tok, max_age=A.SESSION_DAYS * 86400, httponly=True, samesite="strict",
                        secure=secure, path="/")
    return resp


@router.get("/me")
def me(req: Request):
    u = _user(req)
    from ..harness import data as D
    return {"user": u, "mode": A.mode(), "public": A.public(), "setup": A.n_users() == 0, "data_venue": D.NAME}


@router.post("/login")
def login_ep(req: Request, body: dict = Body(...)):
    ip = _ip(req.scope)
    try:
        tok, u = A.login(str(body.get("username", "")), str(body.get("password", "")), ip, req.headers.get("user-agent"))
    except PermissionError as e:
        db.audit(str(body.get("username", ""))[:32], ip, "POST", "/api/auth/login", 401, {"ok": False})
        raise HTTPException(429 if "too many" in str(e) else 401, str(e)) from e
    db.audit(u["username"], ip, "POST", "/api/auth/login", 200, {"ok": True})
    return _set_cookie(JSONResponse({"user": u}), req, tok)


@router.post("/logout")
def logout_ep(req: Request):
    A.logout(req.cookies.get(A.COOKIE))
    return _set_cookie(JSONResponse({"ok": True}), req, None)


@router.post("/signup")
def signup(req: Request, body: dict = Body(...)):
    """Redeem an invite code. The very first admin is created from the command line (or locally, below)."""
    try:
        uid = A.redeem_invite(str(body.get("code", "")), str(body.get("username", "")), str(body.get("password", "")))
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    tok = A.new_session(uid, _ip(req.scope), req.headers.get("user-agent"))
    u = A.get_user(uid)
    db.audit(u["username"], _ip(req.scope), "POST", "/api/auth/signup", 200, {"role": u["role"]})
    return _set_cookie(JSONResponse({"user": {k: u[k] for k in ("id", "username", "role")}}), req, tok)


@router.post("/setup")
def setup(req: Request, body: dict = Body(...)):
    """Create the first admin. Only while no users exist, and only from this machine (not through a proxy)."""
    if A.n_users() > 0:
        raise HTTPException(409, "already set up")
    if not A.is_loopback(_ip(req.scope)) or not _local_host(req.scope):
        raise HTTPException(403, "first-time setup is only allowed from this machine")
    try:
        uid = A.create_user(str(body.get("username", "")), str(body.get("password", "")), "admin")
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    db.audit(body.get("username"), _ip(req.scope), "POST", "/api/auth/setup", 200, {"role": "admin"})
    return _set_cookie(JSONResponse({"user": A.get_user(uid)}), req, A.new_session(uid, _ip(req.scope)))


@router.post("/password")
def password(req: Request, body: dict = Body(...)):
    u = _user(req)
    if not u or u.get("local"):
        raise HTTPException(401, "sign in required")
    row = db.connect().execute("SELECT pw_hash FROM users WHERE id = ?", (u["id"],)).fetchone()
    if not A.check_password(str(body.get("current", "")), row["pw_hash"]):
        raise HTTPException(403, "current password is wrong")
    try:
        A.set_password(u["id"], str(body.get("new", "")))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    tok = A.new_session(u["id"], _ip(req.scope), req.headers.get("user-agent"))
    return _set_cookie(JSONResponse({"ok": True}), req, tok)


@router.get("/users")
def users(req: Request):
    _need(req, "admin")
    return {"users": A.list_users(), "invites": A.list_invites()}


@router.post("/users/{uid}")
def user_update(uid: int, req: Request, body: dict = Body(...)):
    u = _need(req, "admin")
    try:
        r = A.update_user(uid, role=body.get("role"), disabled=body.get("disabled"))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    db.audit(u["username"], _ip(req.scope), "POST", f"/api/auth/users/{uid}", 200,
             {k: body[k] for k in ("role", "disabled") if k in body})
    return r


@router.post("/invites")
def invite(req: Request, body: dict = Body(default={})):
    u = _need(req, "admin")
    try:
        code = A.create_invite(u["id"] or None, body.get("role", "member"), int(body.get("days", 7)))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    db.audit(u["username"], _ip(req.scope), "POST", "/api/auth/invites", 200, {"role": body.get("role", "member")})
    return {"code": code, "note": "Shown once. Share it privately; it expires and works for one sign-up."}
