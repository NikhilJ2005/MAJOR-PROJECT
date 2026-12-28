"""Pages stay fast when the database is far away: few trips, and nothing is asked twice without need."""

import dataclasses
import io
import shutil
import time
import uuid
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text

from agent import blueprints
from app.store import check_idle_connections


def test_a_finished_build_is_read_once(offline, monkeypatch):
    from app import main

    with TestClient(main.app) as client:
        r = client.post("/api/auth/register", json={"email": f"s-{uuid.uuid4().hex[:8]}@example.com", "password": "long-enough-pw"})
        me = {"Authorization": f"Bearer {r.json()['token']}"}
        body = {"prompt": blueprints.get("tracker")["prompt"], "blueprint": "tracker"}
        run_id = client.post("/api/runs", json=body, headers=me).json()["run_id"]
        seen, deadline = set(), time.time() + 90
        while time.time() < deadline:
            snap = client.get(f"/api/runs/{run_id}", headers=me).json()
            seen.add(len(snap["ledger"]))
            if snap["status"] != "running":
                break
            time.sleep(0.1)
        assert snap["status"] == "succeeded" and len(seen) > 2, "progress is not visible while it builds"
        reads, get_state = [], main.manager.graph.get_state
        monkeypatch.setattr(main.manager.graph, "get_state", lambda config: reads.append(1) or get_state(config))
        for _ in range(3):
            assert client.get(f"/api/runs/{run_id}", headers=me).json()["has_artifact"]
            assert client.get(f"/api/runs/{run_id}/files/README.md", headers=me).status_code == 200
        assert len(reads) <= 1
        # The disk of a container is new after a deployment: the zip is packed again.
        shutil.rmtree(main.settings.runs_dir / run_id)
        r = client.get(f"/api/runs/{run_id}/download", headers=me)
        assert r.status_code == 200 and any(n.endswith("README.md") for n in zipfile.ZipFile(io.BytesIO(r.content)).namelist())


def test_logins_survive_a_new_container(tmp_path, monkeypatch):
    """Without SECRET_KEY, the generated key is kept in the database."""
    from app import accounts
    from app.store import Store

    monkeypatch.delenv("SECRET_KEY", raising=False)
    store, tokens = Store(f"sqlite:///{tmp_path}/p.db"), []
    for container in ("one", "two"):
        monkeypatch.setattr(accounts, "settings", dataclasses.replace(accounts.settings, data_dir=tmp_path / container))
        monkeypatch.setattr(accounts, "_shared", None)
        accounts.keep_secret_in(store.remember)
        tokens.append(accounts.create_token(7))
        assert accounts.user_id_from_token(tokens[0]) == 7


def test_only_idle_connections_are_checked(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/x.db")
    check_idle_connections(engine)
    asked: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda *a: asked.append(a[2]))
    with engine.connect() as db:
        db.execute(text("SELECT 2"))
        first = db.connection.dbapi_connection
    first.close()  # the server hung up while the connection was idle
    now = time.monotonic()
    monkeypatch.setattr("app.store.time.monotonic", lambda: now + 60)
    with engine.connect() as db:
        assert db.execute(text("SELECT 3")).scalar() == 3
    assert asked == ["SELECT 2", "SELECT 3"]


@pytest.mark.parametrize("path", ["/api/ready"])
def test_ready_tells_how_far_the_database_is(path):
    from app import main

    with TestClient(main.app) as client:
        assert client.get(path).json()["database_ms"] < 100
