"""Authenticated dashboard and PostgreSQL store for the split prototype only."""

import asyncio
import hashlib
import hmac
import io
import wave
import json
import logging
import os
import re
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from threading import Lock
from typing import Literal
from urllib.parse import urlsplit

import psycopg
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import (
    Depends,
    Query,
    FastAPI,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from .server import DIST

SESSION_SECONDS = 8 * 3600
USERNAME = r"^[A-Za-z0-9_.-]{1,64}$"
PUBLIC_FIELDS = "id, event_id, happened_at, device, level, outcome, details, category, review_by, reviewed_at, revision, extract(epoch FROM expires_at)::double precision AS expires_at"


def _derive(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2, dklen=32
    )


def _digest(token):
    return hashlib.sha256(token.encode()).digest()


def _audit(db, username, action, note_id=None):
    db.execute(
        "INSERT INTO cg_audit(username,action,note_id) VALUES (%s,%s,%s)",
        (username, action, note_id),
    )


class Store:
    """One serialised PostgreSQL connection per small, single-worker installation."""

    def __init__(self, dsn, key_path):
        path = Path(key_path)
        if os.name == "posix" and path.stat().st_mode & 0o077:
            raise PermissionError("Restrict the evidence key to its owner (chmod 600)")
        key = path.read_bytes()
        if len(key) != 32:
            raise ValueError("Expected a 32-byte evidence key")
        self.cipher = AESGCM(key)
        self.lock = Lock()
        self.dsn = dsn
        self.db = self._connect()
        try:
            with self._tx() as db:
                # Bootstrap once under the installation role. A restricted service
                # role can subsequently run without CREATE or trigger authority.
                if not db.execute("SELECT to_regclass('cg_settings') AS installed").fetchone()[
                    "installed"
                ]:
                    db.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf8"))
                    db.execute(
                        "INSERT INTO cg_settings(key_check) VALUES (%s)",
                        (self._seal(b"ClassGuard", b"key"),),
                    )
                check = db.execute("SELECT key_check FROM cg_settings").fetchone()
                if not check:
                    raise RuntimeError("Missing key check. Restore the original settings.")
                self._open(check["key_check"], b"key")
        except Exception:
            self.close()
            raise

    def _connect(self):
        # A stalled transaction must not hold the shared database lock forever.
        # PostgreSQL cancels a statement rather than blindly replaying it.
        db = psycopg.connect(self.dsn, autocommit=True, row_factory=dict_row, connect_timeout=5)
        try:
            db.execute("SET statement_timeout = 5000")
            db.execute("SET lock_timeout = 3000")
        except Exception:
            db.close()
            raise
        return db

    @contextmanager
    def _tx(self):
        with self.lock:
            if self.db.closed or self.db.broken:
                # Never blindly replay an ambiguous transaction. Revalidate the key
                # on a newly connected session before allowing any new operation.
                self.db = self._connect()
                try:
                    row = self.db.execute("SELECT key_check FROM cg_settings").fetchone()
                    if not row or self._open(row["key_check"], b"key") != b"ClassGuard":
                        raise RuntimeError("Evidence key check failed after reconnect")
                except Exception:
                    self.db.close()
                    raise
            with self.db.transaction():
                yield self.db

    def close(self):
        self.db.close()

    def _seal(self, raw, aad):
        nonce = os.urandom(12)
        return nonce + self.cipher.encrypt(nonce, raw, aad)

    def _open(self, encrypted, aad):
        return self.cipher.decrypt(encrypted[:12], encrypted[12:], aad)

    def _public(self, row):
        aad = row.pop("event_id").encode()
        details = json.loads(self._open(row.pop("details"), b"note:" + aad))
        if row.get("category") == "Uncategorised" and details.get("category"):
            row["category"] = details["category"]
        return {**details, **row}

    def settings(self):
        with self._tx() as db:
            return db.execute("SELECT retention_days,min_level FROM cg_settings").fetchone()

    def configure(self, actor, retention_days, min_level):
        with self._tx() as db:
            db.execute(
                "UPDATE cg_settings SET retention_days=%s,min_level=%s", (retention_days, min_level)
            )
            # Shortening applies immediately. Lengthening never revives or extends old evidence.
            db.execute(
                """UPDATE cg_notes SET expires_at=least(expires_at,
                          to_timestamp(happened_at) + %s * interval '24 hours')""",
                (retention_days,),
            )
            _audit(db, actor, f"policy {retention_days} days / {min_level}")
            self._purge(db)

    def add(self, event_id, note, happened_at, device, wav):
        if not event_id or not wav or note.get("level") not in ("review", "high"):
            raise ValueError("Incomplete incident")
        with self._tx() as db:
            cfg = db.execute(
                "SELECT retention_days,min_level FROM cg_settings FOR SHARE"
            ).fetchone()
            expiry = happened_at + cfg["retention_days"] * 86400
            if expiry <= time.time() or (cfg["min_level"] == "high" and note["level"] != "high"):
                return None
            inserted = db.execute(
                "INSERT INTO cg_seen(event_id) VALUES (%s) ON CONFLICT DO NOTHING", (event_id,)
            )
            if not inserted.rowcount:
                return None
            aad = event_id.encode()
            note = dict(note)
            try:
                with wave.open(io.BytesIO(wav), "rb") as audio:
                    note["audio_seconds"] = audio.getnframes() / audio.getframerate()
            except (wave.Error, EOFError):
                note["audio_seconds"] = None
            row = db.execute(
                f"""INSERT INTO cg_notes
                (event_id,happened_at,expires_at,device,level,details,audio,category)
                VALUES (%s,%s,to_timestamp(%s),%s,%s,%s,%s,%s) RETURNING {PUBLIC_FIELDS}""",
                (
                    event_id,
                    happened_at,
                    expiry,
                    device,
                    note["level"],
                    self._seal(json.dumps(note, allow_nan=False).encode(), b"note:" + aad),
                    self._seal(wav, b"wav:" + aad),
                    str(note.get("category") or "Uncategorised")[:100],
                ),
            ).fetchone()
            _audit(db, "system", "verified", row["id"])
            return self._public(row)

    def recent(self):
        with self._tx() as db:
            return [
                self._public(r)
                for r in db.execute(f"""SELECT {PUBLIC_FIELDS} FROM cg_notes
                    WHERE expires_at > now() ORDER BY happened_at DESC,id DESC LIMIT 100""")
            ]

    def detail(self, note_id):
        with self._tx() as db:
            row = db.execute(f"SELECT {PUBLIC_FIELDS} FROM cg_notes WHERE id=%s AND expires_at > now()", (note_id,)).fetchone()
            if not row:
                raise KeyError(note_id)
            return self._public(row)

    def recent_ids(self):
        with self._tx() as db:
            return [r["id"] for r in db.execute("SELECT id FROM cg_notes WHERE expires_at > now() ORDER BY id DESC LIMIT 100")]

    def ids_after(self, after):
        with self._tx() as db:
            rows = db.execute("""SELECT id FROM cg_notes WHERE expires_at > now() AND id > %s
                ORDER BY id ASC LIMIT 101""", (after,)).fetchall()
            return [r["id"] for r in rows[:100]], len(rows) > 100

    def search(self, *, q="", category="", level="", outcome="", start=0., end=1e12, sort="newest", limit=25, offset=0):
        # Search only explicitly indexed metadata. Transcripts remain encrypted.
        order = {"newest": "happened_at DESC,id DESC", "oldest": "happened_at ASC,id ASC",
                 "priority": "CASE WHEN outcome IS NULL OR outcome='unsure' THEN 0 ELSE 1 END,CASE WHEN level='high' THEN 0 ELSE 1 END,happened_at DESC,id DESC"}[sort]
        where = """expires_at > now() AND happened_at >= %s AND happened_at < %s
            AND (%s='' OR strpos(lower(category || ' ' || device || ' ' || id::text),lower(%s))>0)
            AND (%s='' OR category=%s) AND (%s='' OR level=%s)
            AND (%s='' OR coalesce(outcome,'pending')=%s
                OR (%s='unresolved' AND (outcome IS NULL OR outcome='unsure'))
                OR (%s='reviewed' AND outcome IN ('real','harmless')))"""
        args = (start,end,q,q,category,category,level,level,outcome,outcome,outcome,outcome)
        with self._tx() as db:
            total = db.execute("SELECT count(*) AS n FROM cg_notes WHERE " + where,args).fetchone()["n"]
            rows = db.execute(f"SELECT {PUBLIC_FIELDS} FROM cg_notes WHERE {where} ORDER BY {order} LIMIT %s OFFSET %s",
                              (*args,limit,offset)).fetchall()
            return dict(notes=[self._public(r) for r in rows], total=total)

    def analytics(self, start, end):
        with self._tx() as db:
            rows = db.execute("""SELECT category,level,coalesce(outcome,'pending') AS outcome,
                floor(happened_at/86400)*86400 AS day,count(*) AS n FROM cg_notes
                WHERE expires_at > now() AND happened_at >= %s AND happened_at < %s
                GROUP BY 1,2,3,4 ORDER BY 4""",(start,end)).fetchall()
            return {"start":start,"end":end,"groups":rows}

    def history(self, note_id):
        with self._tx() as db:
            if not db.execute("SELECT 1 FROM cg_notes WHERE id=%s AND expires_at > now()", (note_id,)).fetchone():
                raise KeyError(note_id)
            return db.execute("""SELECT extract(epoch FROM at)::double precision AS at, username,action
                FROM cg_audit WHERE note_id=%s AND action LIKE 'reviewed as %%'
                ORDER BY id DESC LIMIT 50""", (note_id,)).fetchall()

    def audio(self, note_id, actor):
        with self._tx() as db:
            row = db.execute(
                "SELECT event_id,audio FROM cg_notes WHERE id=%s AND expires_at > now()", (note_id,)
            ).fetchone()
            if not row:
                raise KeyError(note_id)
            _audit(db, actor, "played", note_id)
            return self._open(row["audio"], b"wav:" + row["event_id"].encode())

    def review(self, note_id, outcome, actor, revision=None):
        with self._tx() as db:
            row = db.execute(
                f"""UPDATE cg_notes SET outcome=%s, review_by=%s,
                              reviewed_at=extract(epoch FROM clock_timestamp()), revision=revision+1 WHERE id=%s
                              AND (%s::integer IS NULL OR revision=%s) AND expires_at > now() RETURNING {PUBLIC_FIELDS}""",
                (outcome, actor, note_id, revision, revision),
            ).fetchone()
            if not row:
                if revision is not None and db.execute("SELECT 1 FROM cg_notes WHERE id=%s AND expires_at > now()", (note_id,)).fetchone():
                    raise ValueError("Review changed")
                raise KeyError(note_id)
            _audit(db, actor, "reviewed as " + outcome, note_id)
            return self._public(row)

    def delete(self, note_id, actor):
        with self._tx() as db:
            if not db.execute(
                "DELETE FROM cg_notes WHERE id=%s AND expires_at > now()", (note_id,)
            ).rowcount:
                raise KeyError(note_id)
            _audit(db, actor, "deleted", note_id)

    @staticmethod
    def _purge(db):
        removed = db.execute("""WITH expired AS (DELETE FROM cg_notes WHERE expires_at <= now() RETURNING id)
            INSERT INTO cg_audit(username,action,note_id) SELECT 'system','expired',id FROM expired""").rowcount
        db.execute("DELETE FROM cg_sessions WHERE expires_at <= now()")
        db.execute("""DELETE FROM cg_seen s WHERE forget_after <= now()
                      AND NOT EXISTS (SELECT FROM cg_notes n WHERE n.event_id=s.event_id)""")
        return removed

    def purge(self):
        with self._tx() as db:
            return self._purge(db)

    def audit_page(self, q="", actor="", action="", start=0., end=1e12, limit=50, offset=0, note_id=None):
        where = """extract(epoch FROM at) >= %s AND extract(epoch FROM at) < %s
            AND (%s='' OR strpos(lower(username || ' ' || action),lower(%s))>0)
            AND (%s='' OR username=%s) AND (%s='' OR action=%s)
            AND (%s::bigint IS NULL OR note_id=%s)"""
        args=(start,end,q,q,actor,actor,action,action,note_id,note_id)
        with self._tx() as db:
            total=db.execute("SELECT count(*) AS n FROM cg_audit WHERE "+where,args).fetchone()["n"]
            rows=db.execute("""SELECT extract(epoch FROM at)::double precision AS at, username,action,note_id
                FROM cg_audit WHERE """+where+" ORDER BY id DESC LIMIT %s OFFSET %s",(*args,limit,offset)).fetchall()
            return dict(entries=rows,total=total)

    def audit(self):
        with self._tx() as db:
            return db.execute("""SELECT extract(epoch FROM at)::double precision AS at,
                username,action,note_id FROM cg_audit ORDER BY id DESC LIMIT 200""").fetchall()

    def create_user(self, username, password, role):
        if (
            not re.fullmatch(USERNAME, username)
            or username == "system"
            or role not in ("teacher", "admin")
        ):
            raise ValueError("Invalid username or role")
        if not 12 <= len(password) <= 256:
            raise ValueError("Password must contain 12–256 characters")
        salt = os.urandom(16)
        derived = _derive(password, salt)
        with self._tx() as db:
            db.execute(
                "INSERT INTO cg_users(username,role,salt,password_hash) VALUES (%s,%s,%s,%s)",
                (username, role, salt, derived),
            )
            _audit(db, "system", f"provisioned {role} {username}")

    def login(self, username, password, old_token):
        with self._tx() as db:
            row = db.execute("SELECT * FROM cg_users WHERE username=%s", (username,)).fetchone()
        derived = _derive(password, row["salt"] if row else bytes(16))
        if not row or not hmac.compare_digest(row["password_hash"], derived):
            return None
        token = secrets.token_urlsafe(32)
        with self._tx() as db:
            db.execute("DELETE FROM cg_sessions WHERE digest=%s", (_digest(old_token),))
            db.execute(
                """INSERT INTO cg_sessions(digest,username,expires_at)
                          VALUES (%s,%s,now()+%s * interval '1 second')""",
                (_digest(token), username, SESSION_SECONDS),
            )
            _audit(db, username, "login")
        return token, {"username": username, "role": row["role"]}

    def user(self, token):
        if not token:
            return None
        with self._tx() as db:
            return db.execute(
                """SELECT username,role FROM cg_sessions JOIN cg_users USING(username)
                              WHERE digest=%s AND expires_at > now()""",
                (_digest(token),),
            ).fetchone()

    def logout(self, token):
        with self._tx() as db:
            row = db.execute(
                "DELETE FROM cg_sessions WHERE digest=%s RETURNING username", (_digest(token),)
            ).fetchone()
            if row:
                _audit(db, row["username"], "logout")


class Credentials(BaseModel):
    username: str = Field(pattern=USERNAME, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class Policy(BaseModel):
    retention_days: int = Field(strict=True, ge=1, le=365)
    min_level: Literal["review", "high"]


def create_app(store, feed, status, origin, dist=DIST):
    site = urlsplit(origin)
    tls = site.scheme == "https"
    if (
        not site.hostname
        or site.username
        or site.path
        or site.query
        or site.fragment
        or (
            not tls
            and (site.scheme != "http" or site.hostname not in {"localhost", "127.0.0.1", "::1"})
        )
    ):
        raise ValueError("Set a single HTTPS origin without a path. HTTP is for loopback only.")
    cookie = "__Host-cg" if tls else "cg"
    attempts = deque()
    login_lock = Lock()

    def refresh():
        feed.publish({"type": "refresh"})

    @asynccontextmanager
    async def lifespan(app):
        feed.loop = asyncio.get_running_loop()

        async def expire():
            while True:
                try:
                    if await asyncio.to_thread(store.purge):
                        refresh()
                except psycopg.Error:
                    logging.error(
                        "ClassGuard purge failed. Check PostgreSQL and restart the service."
                    )
                await asyncio.sleep(60)

        worker = asyncio.create_task(expire())
        try:
            yield
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            feed.loop = None

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        # The framework's default error body can echo submitted credentials.
        return Response(status_code=422)

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        h = request.headers
        if (
            h.get("host") != site.netloc
            or request.url.scheme != site.scheme
            or h.get("sec-fetch-site", "same-origin") not in ("none", "same-origin")
            or h.get("origin", origin) != origin
            or (request.method not in ("GET", "HEAD") and h.get("origin") != origin)
        ):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; "
            f"connect-src 'self' {'wss' if tls else 'ws'}://{site.netloc}"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def user(request: Request):
        actor = store.user(request.cookies.get(cookie))
        if not actor:
            raise HTTPException(401, "Sign in")
        return actor

    def admin(actor=Depends(user)):
        if actor["role"] != "admin":
            raise HTTPException(403, "Administrator required")
        return actor

    @app.post("/api/login")
    def login(request: Request, response: Response, credentials: Credentials):
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "JSON required")
        with login_lock:
            now = time.monotonic()
            while attempts and attempts[0] < now - 60:
                attempts.popleft()
            if len(attempts) >= 15:
                raise HTTPException(429, "Try again in a minute")
            result = store.login(
                credentials.username, credentials.password, request.cookies.get(cookie, "")
            )
            if not result:
                attempts.append(now)
                raise HTTPException(401, "Invalid username or password")
        token, actor = result
        response.set_cookie(
            cookie, token, httponly=True, samesite="strict", secure=tls, max_age=SESSION_SECONDS
        )
        return actor

    @app.post("/api/logout")
    def logout(request: Request):
        store.logout(request.cookies.get(cookie, ""))
        response = Response(status_code=204)
        response.delete_cookie(cookie, secure=tls, httponly=True, samesite="strict")
        refresh()
        return response

    @app.get("/api/me")
    def me(actor=Depends(user)):
        return actor

    @app.get("/api/settings")
    def settings(actor=Depends(admin)):
        return store.settings()

    @app.put("/api/settings")
    def change_settings(policy: Policy, actor=Depends(admin)):
        store.configure(actor["username"], policy.retention_days, policy.min_level)
        refresh()
        return store.settings()

    @app.get("/api/monitor")
    def monitor(after: int | None = Query(None, ge=0), actor=Depends(user)):
        ids, more = (store.recent_ids(), False) if after is None else store.ids_after(after)
        return {"ids": ids, "more": more, "status": dict(status)}

    @app.get("/api/analytics")
    def analytics(start: float = Query(0, ge=0), end: float = Query(1e12, gt=0), actor=Depends(user)):
        if end <= start:
            raise HTTPException(422, "Invalid date range")
        return store.analytics(start, end)

    @app.get("/api/incidents")
    def incidents(q: str = Query("", max_length=100), category: str = Query("", max_length=100),
                  level: Literal["", "review", "high"] = "", outcome: Literal["", "pending", "real", "harmless", "unsure", "unresolved", "reviewed"] = "",
                  start: float = Query(0, ge=0), end: float = Query(1e12, gt=0),
                  sort: Literal["newest", "oldest", "priority"] = "newest",
                  limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0), actor=Depends(user)):
        if end <= start:
            raise HTTPException(422, "Invalid date range")
        return store.search(q=q, category=category, level=level, outcome=outcome, start=start, end=end,
                            sort=sort, limit=limit, offset=offset)

    @app.get("/api/audit")
    def audit(q: str = Query("", max_length=100), actor_name: str = Query("", max_length=64),
              action: str = Query("", max_length=100), start: float = Query(0, ge=0),
              end: float = Query(1e12, gt=0), limit: int = Query(50, ge=1, le=100),
              offset: int = Query(0, ge=0), actor=Depends(admin)):
        return store.audit_page(q=q, actor=actor_name, action=action, start=start, end=end, limit=limit, offset=offset)

    @app.get("/api/notes/{note_id}")
    def detail(note_id: int, actor=Depends(user)):
        return found(store.detail, note_id)

    @app.get("/api/notes/{note_id}/history")
    def history(note_id: int, actor=Depends(user)):
        return {"entries": found(store.history, note_id)}

    @app.get("/api/notes")
    def notes(actor=Depends(user)):
        return {"notes": store.recent(), "status": dict(status)}

    def found(action, *args):
        try:
            return action(*args)
        except KeyError:
            raise HTTPException(404, "Incident unavailable") from None

    @app.get("/api/notes/{note_id}/audio")
    def audio(note_id: int, actor=Depends(user)):
        return Response(found(store.audio, note_id, actor["username"]), media_type="audio/wav")

    @app.put("/api/notes/{note_id}/review/{outcome}")
    def review(note_id: int, outcome: Literal["real", "harmless", "unsure"],
               revision: int | None = Query(None, ge=0), actor=Depends(user)):
        try:
            record = found(store.review, note_id, outcome, actor["username"], revision)
        except ValueError:
            raise HTTPException(409, "Another staff member updated this review") from None
        refresh()
        return record

    @app.delete("/api/notes/{note_id}")
    def delete(note_id: int, actor=Depends(admin)):
        found(store.delete, note_id, actor["username"])
        refresh()
        return Response(status_code=204)

    @app.websocket("/ws")
    async def live(socket: WebSocket):
        token = socket.cookies.get(cookie)
        if (
            socket.headers.get("host") != site.netloc
            or socket.headers.get("origin") != origin
            or socket.url.scheme != ("wss" if tls else "ws")
            or not await asyncio.to_thread(store.user, token)
        ):
            await socket.close(1008)
            return
        messages = asyncio.Queue(maxsize=32)
        feed.clients.add(messages)
        await socket.accept()
        receive = asyncio.create_task(socket.receive_text())
        pending = asyncio.create_task(messages.get())
        try:
            while True:
                done, _ = await asyncio.wait(
                    (receive, pending), timeout=15, return_when=asyncio.FIRST_COMPLETED
                )
                if receive in done:
                    receive.result()
                    receive = asyncio.create_task(socket.receive_text())
                if not await asyncio.to_thread(store.user, token):
                    await socket.close(1008)
                    return
                if pending in done:
                    await socket.send_json(pending.result())
                    pending = asyncio.create_task(messages.get())
        except WebSocketDisconnect:
            pass
        finally:
            feed.clients.discard(messages)
            receive.cancel()
            pending.cancel()
            await asyncio.gather(receive, pending, return_exceptions=True)

    if Path(dist).is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app
