"""Accounts, sessions, invites, roles, CSRF header and local-mode boundaries."""
import pytest
from fastapi.testclient import TestClient

from tessera import auth as A
from tessera import db


@pytest.fixture()
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("TESSERA_AUTH", "auto")
    monkeypatch.delenv("TESSERA_PUBLIC", raising=False)
    A._fails.clear()
    yield


def _client(ip="203.0.113.9", headers=None):
    from tessera.server.app import app

    async def at_ip(scope, receive, send):          # TestClient can't set the peer address; do it in ASGI
        if scope["type"] in ("http", "websocket"):
            scope = {**scope, "client": (ip, 50000)}
        await app(scope, receive, send)
    c = TestClient(at_ip, base_url="http://localhost:8000")   # no `with`: the live engines are not started
    c.headers.update(headers or {})
    return c


W = {"X-Tessera": "1"}


def test_password_hashing_and_rules(fresh):
    h = A.hash_password("correct horse battery")
    assert h.startswith("scrypt$") and A.check_password("correct horse battery", h) and not A.check_password("nope", h)
    with pytest.raises(ValueError):
        A.create_user("al", "longenoughpw")         # username too short
    with pytest.raises(ValueError):
        A.create_user("alice", "short")
    A.create_user("alice", "a-long-password", "admin")
    with pytest.raises(ValueError):
        A.create_user("ALICE", "another-long-pw")     # case-insensitive unique


def test_sessions_login_throttle_and_logout(fresh):
    A.create_user("bob", "bobs-long-password")
    tok, u = A.login("bob", "bobs-long-password", "1.2.3.4")
    assert A.session_user(tok)["username"] == "bob"
    row = db.connect().execute("SELECT token_hash FROM sessions").fetchone()[0]
    assert tok not in row                             # only the hash is stored
    A.logout(tok)
    assert A.session_user(tok) is None
    for _ in range(A.FAIL_MAX):
        with pytest.raises(PermissionError):
            A.login("bob", "wrong-password!", "9.9.9.9")
    with pytest.raises(PermissionError, match="too many"):
        A.login("bob", "bobs-long-password", "9.9.9.9")


def test_invites_single_use_and_last_admin(fresh):
    admin = A.create_user("root", "root-long-password", "admin")
    code = A.create_invite(admin, "member")
    uid = A.redeem_invite(code.lower(), "carol", "carols-long-password")
    assert A.get_user(uid)["role"] == "member"
    with pytest.raises(PermissionError):
        A.redeem_invite(code, "dave", "daves-long-password")
    with pytest.raises(ValueError, match="last admin"):
        A.update_user(admin, role="member")


def test_local_mode_only_for_loopback_and_only_without_users(fresh):
    assert A.resolve(None, "127.0.0.1")["role"] == "admin"
    assert A.resolve(None, "203.0.113.9") is None
    assert A.resolve(None, None) is None              # proxied requests are never "local"
    A.create_user("erin", "erins-long-password", "admin")
    assert A.resolve(None, "127.0.0.1") is None       # once accounts exist, local needs to sign in too


def test_http_policy_end_to_end(fresh):
    remote = _client()
    assert remote.get("/").status_code == 200                       # the page itself always loads
    r = remote.get("/api/t/state")
    assert r.status_code == 401 and "setup required" in r.json()["detail"]
    assert _client("127.0.0.1").get("/api/auth/me").json()["user"]["local"] is True
    # first admin, created locally through the setup endpoint
    lc = _client("127.0.0.1", W)
    assert lc.post("/api/auth/setup", json={"username": "root", "password": "root-long-password"}).status_code == 200
    assert _client("127.0.0.1").get("/api/t/state").status_code == 401        # local mode is over
    # sign in requires the CSRF header
    c = _client()
    assert c.post("/api/auth/login", json={"username": "root", "password": "root-long-password"}).status_code == 403
    c.headers.update(W)
    assert c.post("/api/auth/login", json={"username": "root", "password": "wrong-password-x"}).status_code == 401
    r = c.post("/api/auth/login", json={"username": "root", "password": "root-long-password"})
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()
    code = c.post("/api/auth/invites", json={"role": "member"}).json()["code"]
    # a member can read and run research, but not trade or change settings
    m = _client(headers=W)
    assert m.post("/api/auth/signup", json={"code": code, "username": "mia", "password": "mias-long-password"}).status_code == 200
    assert m.post("/api/t/control", json={"kill": True}).status_code == 403
    assert m.post("/api/x/exec/keys", json={}).status_code == 403
    assert m.get("/api/auth/users").status_code == 403
    assert m.get("/api/x/audit").status_code == 403
    # an admin's control call reaches the app and is audited with its body; secrets never are
    c.post("/api/t/control", json={"kill": False})
    rows = db.audit_rows()
    ctl = [r for r in rows if r["path"] == "/api/t/control"]
    assert ctl and ctl[0]["user"] == "root" and ctl[0]["detail"] == {"kill": False}
    assert {r["path"] for r in rows} >= {"/api/auth/login", "/api/auth/signup", "/api/auth/invites"}
    assert all("password" not in str(r["detail"]) for r in rows)


def test_public_demo_is_read_only(fresh, monkeypatch):
    A.create_user("root", "root-long-password", "admin")
    monkeypatch.setenv("TESSERA_PUBLIC", "1")
    anon = _client(headers=W)
    assert anon.get("/api/auth/me").json()["public"] is True
    assert anon.get("/api/t/state").status_code == 200
    assert anon.post("/api/x/lab/run", json={}).status_code == 401
    assert anon.post("/api/t/control", json={"kill": True}).status_code == 401
    assert anon.get("/api/x/exec").status_code == 401


def test_websocket_requires_sign_in(fresh):
    A.create_user("root", "root-long-password", "admin")
    with _client().websocket_connect("/ws") as ws:
        with pytest.raises(Exception):
            ws.receive_text()


def test_dns_rebinding_guard(tmp_path, monkeypatch):
    """Local mode is admin, so it must only answer requests addressed to localhost: a hostile page that points
    its own domain at 127.0.0.1 gets nothing, and can't create the first admin either."""
    monkeypatch.setattr(db, "PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("TESSERA_AUTH", "auto")
    local = _client("127.0.0.1")
    assert local.get("/api/auth/me").json()["user"]["local"] is True
    for host in ("localhost:8000", "127.0.0.1:8000", "[::1]:8000"):
        assert local.get("/api/auth/me", headers={"Host": host}).json()["user"]["local"] is True, host
    evil = {"Host": "rebind.attacker.example"}
    assert local.get("/api/auth/me", headers=evil).json()["user"] is None
    assert local.get("/api/t/state", headers=evil).status_code == 401
    r = local.post("/api/auth/setup", headers={**W, **evil}, json={"username": "mallory", "password": "x" * 12})
    assert r.status_code == 403 and A.n_users() == 0
    monkeypatch.setenv("TESSERA_ALLOWED_HOSTS", "tessera.lan")
    assert local.get("/api/auth/me", headers={"Host": "tessera.lan"}).json()["user"]["local"] is True


def test_first_run_setup_policy(tmp_path, monkeypatch):
    """Anyone allowed in can watch setup progress; only an admin can start it."""
    from tessera.server import terminal
    monkeypatch.setattr(db, "PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("TESSERA_AUTH", "on")
    monkeypatch.setenv("TESSERA_PUBLIC", "1")
    monkeypatch.setattr(terminal, "STATE", {"engine": None, "harness": None, "error": None})
    started = []
    monkeypatch.setattr(terminal, "start_setup", lambda: started.append(1) or True)
    anon = _client()
    s = anon.get("/api/t/setup").json()
    assert s["needed"] is True and s["running"] is False and s["days"] > 0
    assert anon.post("/api/t/setup", headers=W).status_code == 401 and not started
    A.create_user("member1", "m" * 12, "member")
    m = _client()
    m.post("/api/auth/login", headers=W, json={"username": "member1", "password": "m" * 12})
    assert m.post("/api/t/setup", headers=W).status_code == 403 and not started
    A.create_user("admin1", "a" * 12, "admin")
    a = _client()
    a.post("/api/auth/login", headers=W, json={"username": "admin1", "password": "a" * 12})
    assert a.post("/api/t/setup", headers=W).status_code == 200 and started == [1]
