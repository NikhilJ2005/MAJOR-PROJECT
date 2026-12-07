"""One-click guests (recruiters and other visitors), fast mode and build timings."""

import dataclasses

from fastapi.testclient import TestClient

from tests.test_api import _login, _wait


def _guest(client):
    r = client.post("/api/auth/guest")
    assert r.status_code == 201, r.text
    body = r.json()
    return body, {"Authorization": f"Bearer {body['token']}"}


def test_guest_gets_a_private_account_and_a_finished_showcase(fake_llm):
    from app.main import app

    with TestClient(app) as client:
        body, me = _guest(client)
        assert body["guest"] is True and body["email"].endswith("@guest.vibestack.dev")
        who = client.get("/api/auth/me", headers=me).json()
        assert who["is_guest"] is True and who["email"] == body["email"]

        # The showcase is a verified blueprint: it builds with no design review and passes first time.
        project = client.get(f"/api/projects/{body['project_id']}", headers=me).json()
        run_id = project["versions"][0]["run_id"]
        snap = _wait(client, run_id, {"succeeded", "failed", "error"}, me)
        assert snap["status"] == "succeeded", snap.get("stop_reason")
        assert snap["options"]["fast"] is True and snap["options"]["review_design"] is False
        assert [t["node"] for t in snap["timings"]][:3] == ["parse_spec", "plan", "generate"]

        # Another guest cannot see it, and a normal user is not a guest.
        _, other = _guest(client)
        assert client.get(f"/api/runs/{run_id}", headers=other).status_code == 404
        assert client.get("/api/auth/me", headers=_login(client)).json()["is_guest"] is False

        config = client.get("/api/config").json()
        assert config["guest_enabled"] is True
        assert config["demo_login"] == {"email": "admin@vibestack.dev", "password": "demo-pass-123"}


def test_guests_need_no_invite_code_and_have_their_own_daily_limit(fake_llm, monkeypatch):
    from app import main

    monkeypatch.setattr(main, "settings", dataclasses.replace(
        main.settings, access_code="secret", guest_runs_per_day=0, guest_showcase_blueprint=""))
    with TestClient(main.app) as client:
        assert client.post("/api/auth/register", json={"email": "x@example.com", "password": "long-enough-pw"}
                           ).status_code == 403
        body, me = _guest(client)  # no invite code needed
        assert body["project_id"] is None  # no showcase configured
        r = client.post("/api/runs", json={"prompt": "A blog with posts and comments"}, headers=me)
        assert r.status_code == 429 and "create a free account" in r.json()["detail"]


def test_guest_access_can_be_turned_off(monkeypatch):
    from app import main

    monkeypatch.setattr(main, "settings", dataclasses.replace(main.settings, guest_enabled=False))
    with TestClient(main.app) as client:
        assert client.post("/api/auth/guest").status_code == 403


def test_fast_mode_never_asks_the_strong_model(fake_llm):
    from agent.graph import build_graph, initial_state, stage_seconds

    graph = build_graph()
    run = {"configurable": {"thread_id": "fast"}, "recursion_limit": 200}
    list(graph.stream(initial_state("A blog with posts and comments", {"stack": "fastapi", "fast": True}), run))
    values = graph.get_state(run).values
    assert values["status"] == "succeeded"
    assert fake_llm.systems and {role for role, _ in fake_llm.systems} == {"cheap"}
    # Every agent step is timed, and the stages add up.
    assert {t["node"] for t in values["timings"]} >= {"parse_spec", "plan", "generate", "validate", "package"}
    stages = stage_seconds(values["timings"])
    assert set(stages) == {"design", "code", "test", "repair", "package"} and stages["test"] > 0
    assert values["usage"]["llm_seconds"] >= 0


def test_normal_builds_still_use_the_strong_model_for_the_design(fake_llm):
    from agent.graph import build_graph, initial_state

    graph = build_graph()
    run = {"configurable": {"thread_id": "normal"}, "recursion_limit": 200}
    list(graph.stream(initial_state("A blog with posts and comments", {"stack": "fastapi"}), run))
    assert "strong" in {role for role, _ in fake_llm.systems}
