"""Built-in blueprints build with verified code only, and pattern actions behave as designed."""

import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from agent import blueprints
from agent.codegen import render_project
from agent.flows import forget_steps, restore_steps
from agent.sandbox import get_sandbox
from agent.state import ProjectSpec


def test_every_blueprint_is_a_valid_design_without_code_to_write():
    assert len(blueprints.all_blueprints()) == 8
    for bp in blueprints.all_blueprints():
        spec = ProjectSpec.model_validate(bp["spec"])
        assert spec.actions and all(a.kind != "custom" for a in spec.actions), bp["id"]
        assert all(e.sample_rows for e in spec.entities), bp["id"]


def test_the_closest_blueprint_is_found_from_the_prompt():
    assert blueprints.closest("Build me a library management system with loans")["id"] == "library"
    assert blueprints.closest("freelance marketplace with escrow wallets")["id"] == "escrow"
    assert blueprints.closest("a recipe sharing site") is None


def test_a_blueprint_builds_through_the_api_without_repairs(offline):
    from app.main import app

    with TestClient(app) as client:
        r = client.post("/api/auth/register", json={"email": f"b-{uuid.uuid4().hex[:8]}@example.com", "password": "long-enough-pw"})
        me = {"Authorization": f"Bearer {r.json()['token']}"}
        assert any(b["id"] == "library" for b in client.get("/api/blueprints").json())
        body = {"prompt": blueprints.get("library")["prompt"], "blueprint": "library", "stack": "flask"}
        run_id = client.post("/api/runs", json=body, headers=me).json()["run_id"]
        deadline = time.time() + 180
        while time.time() < deadline:
            snap = client.get(f"/api/runs/{run_id}", headers=me).json()
            if snap["status"] not in ("running", "awaiting_approval"):
                break
            time.sleep(0.3)
        assert snap["status"] == "succeeded", snap.get("stop_reason")
        assert snap["iteration"] == 0  # first time, no self-healing


@pytest.mark.parametrize("stack", ["fastapi", "flask", "django"])
@pytest.mark.parametrize("bp", blueprints.all_blueprints(), ids=lambda b: b["id"])
def test_every_blueprint_keeps_its_own_rules(bp, stack):
    """The business rules of a ready-made design hold in every framework, with nobody writing code for them."""
    spec = ProjectSpec.model_validate({**bp["spec"], "stack": stack})
    rules = blueprints.rule_tests(spec, bp["id"])
    assert rules, "a ready-made design brings tests of its rules"
    ok, log = get_sandbox().run_tests({**render_project(spec), **rules}, stack, ["tests"])
    assert ok, log[-3000:]


def test_rule_tests_only_come_with_the_design_they_were_written_for():
    raw = json.loads(json.dumps(blueprints.get("clinic")["spec"]))
    raw["entities"][0]["fields"].append({"name": "room"})
    assert blueprints.rule_tests(ProjectSpec.model_validate(raw), "clinic") == {}
    assert blueprints.rule_tests(ProjectSpec.model_validate(raw), None) == {}


def test_pattern_actions_check_inputs_and_rules():
    """The one-row patterns (transition, adjust, move), which the Architect uses for simple steps."""
    spec = ProjectSpec.model_validate({
        "project_name": "piggy", "auth": True, "entities": [{"name": "Box", "fields": [
            {"name": "coins", "type": "int", "min": 0}, {"name": "saved", "type": "int", "min": 0, "max": 60},
            {"name": "status", "choices": ["open", "locked"], "transitions": {"open": ["locked"]}}]}],
        "actions": [
            {"name": "add", "entity": "Box", "path": "/{item_id}/add", "kind": "adjust", "field": "coins", "description": "x"},
            {"name": "take", "entity": "Box", "path": "/{item_id}/take", "kind": "adjust", "field": "coins", "direction": "subtract"},
            {"name": "save", "entity": "Box", "path": "/{item_id}/save", "kind": "move", "field": "coins", "target": "saved"},
            {"name": "lock", "entity": "Box", "path": "/{item_id}/lock", "kind": "transition", "field": "status", "target": "locked"}]})
    source = '''def test_patterns(client, user_headers):
    def call(name, code=200, **body):
        r = client.post(f"/boxes/{box}/{name}", json=body, headers=user_headers)
        assert r.status_code == code, r.text
        return r.json()

    box = client.post("/boxes/", json={"coins": 0, "saved": 0, "status": "open"}, headers=user_headers).json()["id"]
    call("add", 422)
    call("add", 422, amount=-5)
    assert call("add", amount=100)["coins"] == 100
    call("take", 409, amount=101)
    assert call("save", amount=50)["saved"] == 50
    call("save", 409, amount=20)
    assert call("lock")["status"] == "locked"
    call("lock", 409)
'''
    ok, log = get_sandbox().run_tests({**render_project(spec), "tests/test_rules.py": source}, "fastapi", ["tests/test_rules.py"])
    assert ok, log


def test_a_flow_that_does_not_fit_becomes_custom_and_edits_keep_the_steps():
    base = ProjectSpec.model_validate(blueprints.get("studio")["spec"])
    assert {a.kind for a in base.actions} <= {"flow", "transition"}
    raw = json.loads(json.dumps(base.model_dump()))
    session = next(e for e in raw["entities"] if e["name"] == "ClassSession")
    session["fields"] = [f for f in session["fields"] if f["name"] != "waiting_count"]
    kinds = {a.name: a.kind for a in ProjectSpec.model_validate(raw).actions}
    assert kinds["book"] == "custom" and kinds["sell_credits"] == "flow"  # only what still fits stays verified
    # What the Architect sees has no steps; what it sends back gets them again, unless it changed the rules.
    seen = forget_steps(base).model_dump()
    assert all(a["kind"] != "flow" and not a["steps"] for a in seen["actions"])
    next(a for a in seen["actions"] if a["name"] == "sell_credits")["rules"] = ["15.00 per credit"]
    restore_steps(seen, base)
    after = {a.name: a.kind for a in ProjectSpec.model_validate(seen).actions}
    assert after["book"] == "flow" and after["sell_credits"] == "custom"
    # A flow the Architect made up itself is never trusted.
    invented = json.loads(json.dumps(base.model_dump()))
    restore_steps(invented, None)
    assert all(a["kind"] != "flow" for a in invented["actions"])


def test_the_gallery_shows_a_design_and_a_guest_can_customise_it(offline):
    from app.main import app

    with TestClient(app) as client:
        cards = client.get("/api/blueprints").json()
        assert all(c["icon"] and len(c["highlights"]) == 3 and c["roles"] for c in cards)
        assert client.get("/api/blueprints/nope").status_code == 404
        shown = client.get("/api/blueprints/studio").json()
        assert "a full class has a waiting list that moves up" in shown["rule_tests"]
        assert not any("sample_rows" in e for e in shown["spec"]["entities"])
        assert not any("steps" in a for a in shown["spec"]["actions"])

        me = {"Authorization": f"Bearer {client.post('/api/auth/guest').json()['token']}"}
        body = {"prompt": blueprints.get("studio")["prompt"], "blueprint": "studio", "review_design": True}
        started = client.post("/api/projects", json=body, headers=me).json()
        run_id = started["run_id"]
        assert client.get(f"/api/projects/{started['project_id']}", headers=me).json()["name"] == "Class booking with waitlist"

        def wait_for(*statuses):
            deadline = time.time() + 180
            while time.time() < deadline:
                snap = client.get(f"/api/runs/{run_id}", headers=me).json()
                if snap["status"] in statuses:
                    return snap
                time.sleep(0.3)
            raise AssertionError(snap["status"])

        spec = wait_for("awaiting_approval")["spec"]
        next(e for e in spec["entities"] if e["name"] == "Coach")["fields"].append({"name": "nickname", "required": False})
        assert client.post(f"/api/runs/{run_id}/approve", json={"spec": spec}, headers=me).status_code == 200
        done = wait_for("succeeded", "failed", "error")
        assert done["status"] == "succeeded", done.get("stop_reason")
        assert all(a["kind"] != "custom" for a in done["spec"]["actions"])  # its workflows are still the verified ones
