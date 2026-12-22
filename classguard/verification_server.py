"""Run one local verification worker and one authenticated web application."""

import argparse
import getpass
import os
import queue
import threading
import time
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from psycopg.conninfo import conninfo_to_dict

from .engine import to_wav
from .inference import IsolatedInference
from .listener import HOP, RATE, Moment
from .secure import Store, create_app
from .server import Feed
from .verify import make_verifier
from .wire import TTL, Link


def moment_from(h, pcm):
    end = h["at"]  # both legacy suffix and v3 semantic slice end at snapshot time
    return Moment(
        "room1",
        end - len(pcm) / (RATE * 2),
        end,
        np.frombuffer(pcm, "<i2").astype(np.float32) / 32768,
        b"",
        h["sounds"],
        h["speech"],
        h["db"],
    )


class Processor:
    def __init__(self, store, feed, verify, mode):
        self.store, self.feed, self.verify = store, feed, verify
        self.pending, self.finished = {}, {}
        self.recent_incidents = []
        self.inbox = queue.Queue(maxsize=12)
        self.last_seen = 0
        self.last_processed = None
        self.inflight = set()
        self.lock = threading.Lock()
        self.busy_since = None
        self.last_fault = None
        self.fault_counts = None
        self.stopped = threading.Event()
        self.status = dict(
            listening=False, broker=False, verifier=mode, checked=0, missed=0, ai=None, error=None,
            failed=0, filtered=0, duplicate_paths=0, queue_depth=0, degraded=False, edge=None,
            started_at=time.time(), database="unknown"
        )

    def receive(self, h, pcm):
        if h["kind"] == "heartbeat":
            self.last_seen = time.monotonic()
            self.heartbeat_at = time.time()
            if "profile" in h:
                self.status["edge"] = {k: v for k, v in h.items() if k not in ("kind", "event", "at")}
            return
        key = (h["event"], h["kind"])
        with self.lock:
            if key in self.inflight:
                return  # MQTT retry while queued or processing; edge will retry if needed
            try:
                self.inbox.put_nowait((h, pcm, time.time()))
                self.inflight.add(key)
            except queue.Full:
                self.status["missed"] += 1

    def expire(self, now):
        self.recent_incidents[:] = [r for r in self.recent_incidents if now-r[0] < TTL]
        for records in (self.pending, self.finished):
            for event, item in list(records.items()):
                if now - item[0] >= TTL:
                    del records[event]
                    if records is self.pending:
                        self.status["missed"] += 1

    def duplicate_path(self, note, path, at):
        onset = note["timestamps"]["detected_block_at"]
        return onset is not None and note.get("category") and any(
            old_path != path and category == note["category"]
            and old_onset <= at and onset <= old_end
            and (level == "high" or level == note["level"])
            for old_end, old_onset, old_path, category, level in self.recent_incidents
        )

    def handle(self, link, h, pcm, received):
        k, event, at = h["kind"], h["event"], h["at"]
        if time.time() - at >= TTL:
            self.status["missed"] += 1
            return
        if event in self.finished:
            link.send("done", event, at)
            return
        if k == "candidate":
            if event not in self.pending:
                if len(self.pending) >= 8:
                    self.status["missed"] += 1
                    return
                start = time.time()
                if h.get("path") == "speech" and self.status["verifier"] not in ("local", "whisper-rules", "ai", "hybrid"):
                    raise ValueError("Speech candidate requires a semantic verifier")
                note = self.verify(moment_from(h, pcm))
                end = time.time()
                self.last_processed = end
                self.status.update(last_processed_at=end,
                    checked=self.status["checked"] + 1,
                    failed=self.status["failed"] + int(bool(note and note.get("degraded"))),
                    error="Candidate ASR failed; acoustic evidence only" if note and note.get("degraded") else None,
                    last_verify_ms=round((end - start) * 1000, 3),
                )
                if end - at >= TTL:
                    self.status["missed"] += 1
                    return
                if note and (
                    note["level"] == "high" or self.store.settings()["min_level"] == "review"
                ):
                    note["timing_ms"] = dict(
                        screen_frame=h["screen_ms"],
                        edge_queue=h.get("edge_queue_ms", 0.),
                        candidate=(received - at) * 1000,
                        transport_and_retry=(received - h.get("candidate_created_at", at)) * 1000,
                        queue=(start - received) * 1000,
                        verify=(end - start) * 1000,
                    )
                    asr_ms = note.pop("asr_ms", None)
                    if asr_ms is not None:
                        note["timing_ms"]["server_asr"] = asr_ms
                    note["timestamps"] = dict(
                        detected_block_at=h.get("onset_at"), capture_end_at=at,
                        candidate_created_at=h.get("candidate_created_at"),
                        received_at=received, verify_started_at=start, verified_at=end,
                    )
                    offset = h.get("candidate_offset", h["context_blocks"] - min(h["context_blocks"], 20))
                    path = h.get("path", "acoustic")
                    if self.duplicate_path(note, path, at):
                        self.status["duplicate_paths"] += 1
                        self.finish(link, event, at)
                        return
                    self.pending[event] = (at, pcm, note, end, h["context_blocks"], offset, path)
                else:
                    if note:
                        self.status["filtered"] += 1
                    self.finish(link, event, at)
                    return
            if self.pending[event][:2] == (at, pcm):
                link.send("request", event, at)
        elif k == "evidence" and event in self.pending:
            original, candidate, note, requested, count, offset, path = self.pending[event]
            byte_offset = offset * 2 * HOP
            if original != at or len(pcm) != count * 2 * HOP or pcm[byte_offset:byte_offset+len(candidate)] != candidate:
                return
            # Only coalesce distinct paths, same verified category, overlapping
            # detected intervals, and never suppress a severity escalation.
            onset = note["timestamps"]["detected_block_at"]
            if self.duplicate_path(note, path, at):
                self.status["duplicate_paths"] += 1
                self.finish(link, event, at)
                return
            note["delay"] = round(time.time() - at, 3)
            note["timing_ms"]["context"] = (time.time() - requested) * 1000
            note["timestamps"]["evidence_received_at"] = time.time()
            begin = time.perf_counter()
            saved = self.store.add(event, note, at, "room1", to_wav(pcm))
            if saved:
                if onset is not None:
                    self.recent_incidents.append((at, onset, path, note.get("category"), note["level"]))
                    self.recent_incidents[:] = self.recent_incidents[-32:]
                self.status["last_store_ms"] = (time.perf_counter() - begin) * 1000
                self.status["last_stored_at"] = time.time()
                self.feed.publish({"type": "refresh"})
                self.status["last_refresh_published_at"] = time.time()
            self.finish(link, event, at)

    def finish(self, link, event, at):
        self.pending.pop(event, None)
        self.finished[event] = (at,)
        link.send("done", event, at)

    def health(self, link):
        ready = link.ready.is_set()
        edge = self.status.get("edge") or {}
        overdue = self.busy_since is not None and time.monotonic() - self.busy_since > 8
        fresh = bool(self.last_seen and time.monotonic() - self.last_seen < 10)
        complete = edge.get("mode") == "complete"
        listening = ready and fresh and not complete and edge.get("capture_ok", False)
        counts = tuple(edge.get(k, 0) for k in ("gaps", "dropped", "speech_skipped", "speech_errors")) + (
            self.status["missed"], self.status["failed"])
        if counts != self.fault_counts:
            if any(counts):
                self.last_fault = time.monotonic()
            self.fault_counts = counts
        recent_fault = self.last_fault is not None and time.monotonic() - self.last_fault < 60
        degraded = bool(not ready or self.status["database"] == "unavailable" or overdue or
                        (fresh and not complete and edge.get("capture_ok") is False) or
                        edge.get("speech_overdue") or self.status["error"] or recent_fault or
                        (edge.get("semantic") and self.status["verifier"] not in ("local", "whisper-rules", "ai", "hybrid")))
        mode = ("Degraded — Partial Functionality" if degraded else
                "Unknown — Insufficient Status Information" if self.status["database"] != "connected" else
                "Demo Mode — Replay Complete" if ready and complete else
                "Offline — Device Unavailable" if self.last_seen and not fresh else
                "Unknown — Insufficient Status Information" if not listening else
                "Demo Mode — Replaying" if edge.get("mode") == "demo" else
                "Live Mode — Listening" if edge.get("mode") == "live" else
                "Unknown — Insufficient Status Information")
        self.status.update(mode=mode, last_heartbeat_at=getattr(self, "heartbeat_at", None),
            broker=ready, listening=listening,
            queue_depth=self.inbox.qsize(), busy_overdue=overdue,
            degraded=degraded,
        )

    def run(self, link):
        # Health publication must not block on inference or database calls.
        def maintain():
            last = None
            while not self.stopped.is_set():
                self.health(link)
                current = self.status.copy()
                if last != current:
                    last = current
                    self.feed.publish({"type": "status", "status": current})
                self.stopped.wait(.25)

        def database_health():
            while not self.stopped.is_set():
                try:
                    self.store.settings()
                    self.status["database"] = "connected"
                except Exception:
                    self.status["database"] = "unavailable"
                self.stopped.wait(5)

        db_health = threading.Thread(target=database_health, daemon=True)
        db_health.start()
        health = threading.Thread(target=maintain, daemon=True)
        health.start()
        try:
            while not self.stopped.is_set():
                self.expire(time.time())
                try:
                    message = self.inbox.get(timeout=0.25)
                except queue.Empty:
                    continue
                self.busy_since = time.monotonic()
                try:
                    self.handle(link, *message)
                except Exception as exc:
                    self.status.update(error=f"Processing failed ({type(exc).__name__})")
                    self.status["missed"] += 1
                    self.status["failed"] += 1
                finally:
                    self.busy_since = None
                    with self.lock:
                        self.inflight.discard((message[0]["event"], message[0]["kind"]))
                    self.inbox.task_done()
                    del message
        finally:
            self.stopped.set()
            health.join(timeout=1)


def local_dsn(dsn):
    # Require explicit loopback or a local PostgreSQL socket. Bind TCP hostaddr
    # as well to prevent an inherited PGHOSTADDR redirecting this connection.
    from psycopg.conninfo import make_conninfo

    cfg = conninfo_to_dict(dsn)
    host = cfg.get("host", "")
    if cfg.get("service") or os.getenv("PGSERVICE"):
        raise ValueError("Use an explicit local PostgreSQL connection")
    if (
        host.startswith("/")
        and "," not in host
        and not (cfg.get("hostaddr") or os.getenv("PGHOSTADDR"))
    ):
        return dsn
    if host not in ("127.0.0.1", "::1") or cfg.get("hostaddr", host) != host:
        raise ValueError("PostgreSQL must be on the verification server")
    return make_conninfo(dsn, hostaddr=host)


def main():
    import uvicorn

    p = argparse.ArgumentParser()
    p.add_argument("--create-user")
    p.add_argument("--role", choices=("teacher", "admin"), default="teacher")
    p.add_argument(
        "--verifier", choices=("local", "acoustic", "mizar", "rules", "whisper-rules", "ai", "hybrid"), default=os.getenv("CG_VERIFIER", "local")
    )
    args = p.parse_args()
    store = Store(local_dsn(os.environ["CG_DSN"]), os.environ["CG_KEY"])
    try:
        if args.create_user:
            store.create_user(args.create_user, getpass.getpass("New password: "), args.role)
            return
        origin = os.environ.get("CG_ORIGIN", "http://127.0.0.1:8000")
        site = urlsplit(origin)
        host = os.environ.get("CG_BIND", "127.0.0.1")
        tls = {}
        if site.scheme == "https":
            tls = dict(ssl_certfile=os.environ["CG_WEB_CERT"], ssl_keyfile=os.environ["CG_WEB_KEY"])
        elif host != "127.0.0.1":
            p.error("Network dashboards require HTTPS")
        if args.verifier == "local":
            from .transcriber import require_model_directory
            try:
                os.environ["CLASSGUARD_WHISPER"] = require_model_directory(
                    os.environ.get("CLASSGUARD_WHISPER"))
            except ValueError as exc:
                p.error(str(exc))
        feed = Feed()
        # Historical comparators keep a separately labelled longer budget so
        # old experiments remain reproducible. They are not operational modes.
        historical = args.verifier in ("mizar", "ai", "hybrid", "whisper-rules")
        verifier = IsolatedInference(partial(make_verifier, args.verifier),
                                     timeout=25. if historical else 8.,
                                     startup_timeout=240. if historical else 90.)
        verifier.warm()  # fail startup explicitly instead of advertising healthy
        worker = Processor(store, feed, verifier, args.verifier)
        worker.status["verifier_model"] = (
            "faster-whisper · " + Path(os.environ["CLASSGUARD_WHISPER"]).name
            if args.verifier == "local" else "YAMNet rules" if args.verifier == "acoustic"
            else "Historical comparison · " + args.verifier
        )
        app = create_app(store, feed, worker.status, origin)
        link = Link("server", worker.receive)
        thread = threading.Thread(target=worker.run, args=(link,), daemon=True)
        thread.start()
        try:
            uvicorn.run(
                app,
                host=host,
                port=site.port or (443 if tls else 80),
                proxy_headers=False,
                access_log=False,
                **tls,
            )
        finally:
            worker.stopped.set()
            link.close()
            thread.join(timeout=35)
            if not thread.is_alive():
                verifier.close()
    finally:
        store.close()


if __name__ == "__main__":
    main()
