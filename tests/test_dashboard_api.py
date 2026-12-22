"""Dashboard API contracts against isolated PostgreSQL."""
import time
from concurrent.futures import ThreadPoolExecutor

from tests.test_secure import database, isolated, secured, dashboard, incident


def test_dashboard_filters_aggregates_and_conflicts(secured, dashboard):
    client, login, _ = dashboard
    ids = [incident(secured, str(i), days=i)["id"] for i in range(4)]
    login("teacher")
    assert client.get("/api/incidents?limit=2").json()["total"] == 4
    assert len(client.get("/api/incidents?limit=2&offset=2").json()["notes"]) == 2
    assert client.get("/api/incidents?level=high").json()["total"] == 0
    assert client.get("/api/incidents?start=10&end=1").status_code == 422
    assert client.get("/api/incidents?limit=101").status_code == 422
    url = f"/api/notes/{ids[0]}/review/"
    assert client.put(url + "unsure?revision=0").status_code == 200
    assert client.put(url + "real?revision=0").status_code == 409
    assert client.get("/api/incidents?outcome=unresolved").json()["total"] == 4
    assert client.put(url + "real?revision=1").status_code == 200
    assert client.get("/api/incidents?outcome=reviewed").json()["total"] == 1
    history = client.get(f"/api/notes/{ids[0]}/history").json()["entries"]
    assert [r["action"] for r in history] == ["reviewed as real", "reviewed as unsure"]
    assert history[0]["username"] == "teacher"
    groups = client.get("/api/analytics").json()["groups"]
    assert sum(r["n"] for r in groups) == 4
    assert client.get("/api/audit").status_code == 403
    login("admin")
    page = client.get("/api/audit?action=reviewed%20as%20real&limit=1").json()
    assert page["total"] == 1 and page["entries"][0]["username"] == "teacher"


def test_monitor_cursor_and_expiry(secured, dashboard):
    client, login, _ = dashboard
    ids = [incident(secured, str(i))["id"] for i in range(3)]
    login("teacher")
    assert client.get("/api/monitor?after=0").json()["ids"] == ids
    secured.db.execute("UPDATE cg_notes SET expires_at=now()-interval '1 second' WHERE id=%s", (ids[1],))
    assert client.get(f"/api/notes/{ids[1]}").status_code == 404
    assert client.get("/api/monitor?after=0").json()["ids"] == [ids[0], ids[2]]
    assert client.get("/api/analytics").json()["groups"][0]["n"] == 2


def test_concurrent_review_has_one_winner(secured):
    note_id = incident(secured)["id"]
    def review(outcome):
        try:
            secured.review(note_id, outcome, "teacher", revision=0)
            return True
        except ValueError:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(review, ["real", "harmless"])) == [False, True]
    assert secured.detail(note_id)["revision"] == 1


def test_historical_faults_do_not_keep_health_degraded(monkeypatch):
    from unittest.mock import Mock
    from classguard.verification_server import Processor
    import classguard.verification_server as module
    clock = [100.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: clock[0])
    p = Processor(Mock(), Mock(), Mock(), "local")
    link = Mock()
    link.ready.is_set.return_value = True
    p.status["database"] = "connected"
    p.receive(dict(kind="heartbeat", event="x", at=time.time(), profile="balanced",
                   mode="live", capture_ok=True, semantic=False, gaps=1), b"")
    p.health(link)
    assert p.status["mode"] == "Degraded — Partial Functionality"
    clock[0] += 61
    p.last_seen = clock[0]
    p.health(link)
    assert p.status["mode"] == "Live Mode — Listening"
    assert not p.status["degraded"]


def test_upgrade_restores_review_and_backfills_category(secured, isolated, tmp_path, monkeypatch):
    from pathlib import Path
    from deploy.backfill_categories import main

    note = secured.add("migration", {"level":"review", "category":"Possible distress"},
                       time.time(), "room1", b"synthetic")
    secured.review(note["id"], "real", "teacher")
    secured.db.execute("ALTER TABLE cg_notes DROP COLUMN category, DROP COLUMN review_by, "
                       "DROP COLUMN reviewed_at, DROP COLUMN revision")
    migration = Path("deploy/dashboard-migration.sql").read_text()
    migration = "\n".join(line for line in migration.splitlines()
                          if not line.startswith(("\\", "GRANT")))
    secured.db.execute(migration)
    monkeypatch.setenv("CG_DSN", isolated)
    monkeypatch.setenv("CG_KEY", str(tmp_path / "evidence.key"))
    main()
    restored = secured.detail(note["id"])
    assert restored["category"] == "Possible distress"
    assert restored["review_by"] == "teacher"
    assert restored["reviewed_at"] is not None
    assert secured.search(category="Possible distress")["total"] == 1
