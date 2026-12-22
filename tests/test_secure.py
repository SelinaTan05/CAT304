"""Exercise real PostgreSQL on an ephemeral, password-protected loopback port."""

import os
import secrets
import socket
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from classguard.secure import Store, create_app
from classguard.server import Feed


@contextmanager
def temporary_postgres():
    import pgserver

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        data = root / "pgdata"
        password = secrets.token_hex(24)
        pwfile = root / "password"
        pwfile.write_text(password)
        pgserver.initdb(
            [
                "-U",
                "cg_test",
                "-A",
                "scram-sha-256",
                "--pwfile",
                str(pwfile),
                "--encoding=UTF8",
                "--locale=C",
            ],
            pgdata=data,
        )
        pwfile.unlink()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        pgserver.pg_ctl(
            ["-w", "-o", f'-h 127.0.0.1 -p {port} -k ""', "-l", str(root / "pg.log"), "start"],
            pgdata=data,
        )
        try:
            yield f"postgresql://cg_test:{password}@127.0.0.1:{port}/postgres"
        finally:
            pgserver.pg_ctl(["-m", "fast", "-w", "stop"], pgdata=data)


@pytest.fixture(scope="module")
def database():
    pytest.importorskip(
        "pgserver", reason="Install pgserver to run the PostgreSQL integration tests"
    )
    with temporary_postgres() as dsn:
        yield dsn


@pytest.fixture
def isolated(database):
    # Every case uses its own schema inside the temporary module cluster.
    name = "test_" + secrets.token_hex(8)
    with psycopg.connect(database) as db:
        db.execute(psycopg.sql.SQL("CREATE SCHEMA {}").format(psycopg.sql.Identifier(name)))
    return psycopg.conninfo.make_conninfo(database, options=f"-c search_path={name}")


@pytest.fixture
def secured(isolated, tmp_path):
    key = tmp_path / "evidence.key"
    key.write_bytes(os.urandom(32))
    key.chmod(0o600)
    store = Store(isolated, key)
    try:
        yield store
    finally:
        store.close()


ORIGIN = "https://classguard.test"


@pytest.fixture
def dashboard(secured):
    passwords = {role: secrets.token_urlsafe(20) for role in ("admin", "teacher")}
    for role, password in passwords.items():
        secured.create_user(role, password, role)
    feed = Feed()
    app = create_app(secured, feed, {"listening": False}, ORIGIN)
    with TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}) as client:

        def login(role):
            result = client.post("/api/login", json={"username": role, "password": passwords[role]})
            assert result.status_code == 200
            assert result.json() == {"username": role, "role": role}
            return result

        yield client, login, feed


def incident(store, event="synthetic", days=0, level="review"):
    return store.add(
        event,
        {"level": level, "summary": "synthetic evidence"},
        time.time() - days * 86400,
        "test-device",
        b"test waveform",
    )


def test_encryption_and_replay(secured, tmp_path, isolated):
    from cryptography.exceptions import InvalidTag

    note_id = incident(secured)["id"]
    assert incident(secured) is None
    row = secured.db.execute("SELECT details,audio FROM cg_notes").fetchone()
    assert b"synthetic evidence" not in row["details"]
    assert b"test waveform" not in row["audio"]
    assert secured.audio(note_id, "teacher") == b"test waveform"
    key = tmp_path / "wrong.key"
    with pytest.raises(FileNotFoundError):
        Store(isolated, key)
    key.write_bytes(os.urandom(32))
    key.chmod(0o600)
    with pytest.raises(InvalidTag):
        Store(isolated, key)
    secured.delete(note_id, "admin")
    assert incident(secured) is None
    assert secured.recent() == []


def test_expired_audio_inaccessible_before_purge(secured):
    note_id = incident(secured)["id"]
    secured.db.execute("UPDATE cg_notes SET expires_at=now()-interval '1 minute'")
    assert not secured.recent()
    with pytest.raises(KeyError):
        secured.audio(note_id, "teacher")
    assert secured.purge() == 1
    assert secured.purge() == 0
    assert secured.audit()[0]["action"] == "expired"


@pytest.mark.parametrize(
    "statement",
    ["UPDATE cg_audit SET action='changed'", "DELETE FROM cg_audit", "TRUNCATE cg_audit"],
)
def test_audit_append_only(secured, statement):
    incident(secured)
    with pytest.raises(psycopg.errors.RaiseException):
        secured.db.execute(statement)
    assert secured.audit()[0]["action"] == "verified"


def test_session_and_origin(secured, dashboard):
    client, login, _ = dashboard
    assert client.get("/api/notes").status_code == 401
    assert (
        client.post("/api/login", json={"username": "teacher", "password": "invalid"}).status_code
        == 401
    )
    assert client.post("/api/logout", headers={"origin": "https://other.test"}).status_code == 403
    assert client.get("/api/me", headers={"host": "other.test"}).status_code == 403
    with pytest.raises(ValueError):
        create_app(secured, Feed(), {}, "http://classguard.test")
    headers = login("teacher").headers
    assert all(flag in headers["set-cookie"] for flag in ("HttpOnly", "Secure", "SameSite=strict"))
    assert client.get("/api/me").json()["role"] == "teacher"
    assert client.get("/api/notes").headers["cache-control"] == "no-store"
    secured.db.execute("UPDATE cg_sessions SET expires_at=now()-interval '1 second'")
    assert client.get("/api/me").status_code == 401
    login("admin")
    assert client.post("/api/logout").status_code == 204
    assert client.get("/api/me").status_code == 401


def test_teacher_review_admin_delete(secured, dashboard):
    client, login, _ = dashboard
    note_id = incident(secured)["id"]
    url = f"/api/notes/{note_id}"
    assert client.get(url + "/audio").status_code == 401
    login("teacher")
    assert client.get(url + "/audio").content == b"test waveform"
    assert client.put(url + "/review/unsure").json()["outcome"] == "unsure"
    assert client.delete(url).status_code == 403
    assert client.get("/api/audit").status_code == 403
    assert client.get("/api/settings").status_code == 403
    assert (
        client.put("/api/settings", json={"retention_days": 1, "min_level": "high"}).status_code
        == 403
    )
    login("admin")
    assert client.delete(url).status_code == 204
    assert client.get(url + "/audio").status_code == 404
    assert client.get("/api/notes").json()["notes"] == []
    entries = client.get("/api/audit").json()["entries"]
    assert [(e["username"], e["action"]) for e in entries if e["note_id"] == note_id] == [
        ("admin", "deleted"),
        ("teacher", "reviewed as unsure"),
        ("teacher", "played"),
        ("system", "verified"),
    ]


def test_policy_and_expiry(secured, dashboard):
    client, login, _ = dashboard
    login("admin")
    incident(secured, days=2)
    assert client.get("/api/settings").json() == {"retention_days": 30, "min_level": "review"}
    policy = {"retention_days": 1, "min_level": "high"}
    assert client.put("/api/settings", json={**policy, "retention_days": 0}).status_code == 422
    assert client.put("/api/settings", json=policy).json() == policy
    assert not secured.recent()
    assert incident(secured, "low") is None
    assert incident(secured, "urgent", level="high") is not None


def test_ws_requires_active_session(secured, dashboard):
    from starlette.websockets import WebSocketDisconnect

    client, login, feed = dashboard
    url = "wss://classguard.test/ws"
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(url):
        pass
    login("teacher")
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(url, headers={"origin": "https://other.test"}),
    ):
        pass
    with client.websocket_connect(url) as socket:
        note = incident(secured)
        feed.publish({"type": "note", "note": note})
        assert socket.receive_json()["note"] == note
        assert client.post("/api/logout").status_code == 204
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()


def test_restricted_service_role(secured, isolated, tmp_path):
    # Reopen the installation through a role without DDL or audit modification privileges.
    db = secured.db
    schema = db.execute("SELECT current_schema() AS name").fetchone()["name"]
    db.execute("CREATE ROLE cg_service NOLOGIN")
    db.execute(
        psycopg.sql.SQL("GRANT USAGE ON SCHEMA {} TO cg_service").format(
            psycopg.sql.Identifier(schema)
        )
    )
    db.execute("""
        GRANT SELECT ON cg_users, cg_settings TO cg_service;
        GRANT UPDATE(retention_days,min_level) ON cg_settings TO cg_service;
        GRANT SELECT, INSERT, DELETE ON cg_sessions, cg_seen, cg_notes TO cg_service;
        GRANT UPDATE(outcome,expires_at,review_by,reviewed_at,revision) ON cg_notes TO cg_service;
        GRANT SELECT, INSERT ON cg_audit TO cg_service;
    """)
    password = secrets.token_urlsafe(20)
    secured.create_user("staff", password, "admin")
    restricted = psycopg.conninfo.make_conninfo(
        isolated, options=f"-c search_path={schema} -c role=cg_service"
    )
    service = Store(restricted, tmp_path / "evidence.key")
    try:
        token, user = service.login("staff", password, "")
        assert service.user(token) == user
        service.configure("staff", 2, "review")
        note_id = incident(service)["id"]
        service.review(note_id, "unsure", "staff")
        service.delete(note_id, "staff")
        service.logout(token)
        assert service.audit()[0]["action"] == "logout"
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            service.db.execute("DELETE FROM cg_audit")
    finally:
        service.close()


def test_reconnect_after_backend_termination(secured, isolated):
    """Do not retry ambiguous writes; restore the next operation safely."""
    pid = secured.db.info.backend_pid
    with psycopg.connect(isolated, autocommit=True) as other:
        assert other.execute("SELECT pg_terminate_backend(%s)", (pid,)).fetchone()[0]
    with pytest.raises(psycopg.Error):
        secured.recent()
    assert secured.recent() == []
    assert incident(secured)["id"]
    assert incident(secured) is None


def test_database_query_deadlines_and_next_transaction(secured):
    from psycopg.errors import QueryCanceled
    with secured._tx() as db:
        assert db.execute("SHOW statement_timeout").fetchone()["statement_timeout"] == "5s"
        assert db.execute("SHOW lock_timeout").fetchone()["lock_timeout"] == "3s"
    with pytest.raises(QueryCanceled):
        with secured._tx() as db:
            db.execute("SET LOCAL statement_timeout = 100")
            db.execute("SELECT pg_sleep(1)")
    assert "retention_days" in secured.settings()
