"""More builds than builders: they wait in line, see their place, and start by themselves."""

import dataclasses
import threading
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from agent import blueprints


@pytest.fixture
def one_builder(fake_llm, monkeypatch):
    """A server that builds one app at a time, with a build that holds the only builder until it is let go."""
    from app import main, runs

    monkeypatch.setattr(runs, "settings", dataclasses.replace(runs.settings, max_concurrent_runs=1))
    let_go, execute = threading.Event(), main.manager._execute

    def slow(run, graph_input):
        let_go.wait(60)
        execute(run, graph_input)

    monkeypatch.setattr(main.manager, "_execute", slow)
    with TestClient(main.app) as client:
        yield client, main.manager, let_go
        let_go.set()


def _login(client):
    r = client.post("/api/auth/register", json={"email": f"w-{uuid.uuid4().hex[:8]}@example.com", "password": "long-enough-pw"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _start(client, me, **more):
    body = {"prompt": blueprints.get("tracker")["prompt"], "blueprint": "tracker", **more}
    r = client.post("/api/runs", json=body, headers=me)
    assert r.status_code == 201, r.text
    return r.json()["run_id"]


def _until(client, me, run_id, check, seconds=90):
    deadline = time.time() + seconds
    while time.time() < deadline:
        snap = client.get(f"/api/runs/{run_id}", headers=me).json()
        if check(snap):
            return snap
        time.sleep(0.1)
    raise AssertionError(snap["status"])


def test_builds_wait_their_turn_and_start_by_themselves(one_builder):
    client, manager, let_go = one_builder
    people = [_login(client) for _ in range(3)]
    first, second, third = (_start(client, me) for me in people)
    snap = client.get(f"/api/runs/{third}", headers=people[2]).json()
    assert snap["status"] == "running" and snap["queued"] and snap["line"]["position"] == 2 and snap["line"]["wait_s"] > 0
    assert client.get(f"/api/runs/{first}", headers=people[0]).json()["line"] is None
    assert manager.active_count() == 1 and manager.waiting() == 2
    # Leaving the line moves the others up, and they hear about it.
    assert client.post(f"/api/runs/{second}/cancel", headers=people[1]).status_code == 200
    assert client.get(f"/api/runs/{second}", headers=people[1]).json()["status"] == "failed"
    assert [e["position"] for e in manager.runs[third].events if e["type"] == "queue"] == [2, 1]
    let_go.set()
    assert _until(client, people[2], third, lambda s: s["status"] == "succeeded")["files"]
    assert client.get(f"/api/runs/{first}", headers=people[0]).json()["status"] == "succeeded"
    assert manager.waiting() == 0


def test_a_restart_does_not_lose_the_line(one_builder):
    from app.runs import RunManager

    client, manager, let_go = one_builder
    people = [_login(client) for _ in range(2)]
    _start(client, people[0])
    waiting = _start(client, people[1])
    let_go.set()
    with manager._lock:  # what a restart leaves behind: only what was saved
        manager._line.clear()
    manager.runs.pop(waiting)
    after = RunManager(manager.store)
    assert waiting in after.recover()
    deadline = time.time() + 90
    while manager.store.run(waiting)["status"] == "running" and time.time() < deadline:
        time.sleep(0.1)
    assert manager.store.run(waiting)["status"] == "succeeded"


def test_an_approved_design_goes_to_the_front_of_the_line(one_builder):
    client, manager, let_go = one_builder
    people = [_login(client) for _ in range(3)]
    let_go.set()
    reviewed = _start(client, people[0], review_design=True)
    _until(client, people[0], reviewed, lambda s: s["status"] == "awaiting_approval")
    let_go.clear()
    _start(client, people[1])
    other = _start(client, people[2])
    assert client.post(f"/api/runs/{reviewed}/approve", json={}, headers=people[0]).status_code == 200
    snap = client.get(f"/api/runs/{reviewed}", headers=people[0]).json()
    assert snap["status"] == "running" and snap["line"]["position"] == 1  # not "waiting for approval" again
    assert manager.place_in_line(other)["position"] == 2
    let_go.set()
    _until(client, people[0], reviewed, lambda s: s["status"] == "succeeded")
    _until(client, people[2], other, lambda s: s["status"] == "succeeded")
