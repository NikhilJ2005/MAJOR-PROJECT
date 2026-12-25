"""Private rows (write_access "owner"): who sees them, in every framework."""

import pytest

from agent.codegen import render_project
from agent.llm import Usage
from agent.nodes import _settle_disputes
from agent.sandbox import get_sandbox
from agent.state import ProjectSpec
from agent.testwriter import RULE_TESTS

GYM = {
    "project_name": "gym", "description": "Bookings that instructors mark as attended", "auth": True,
    "roles": [{"name": "member"}, {"name": "coach"}, {"name": "instructor", "self_signup": False},
              {"name": "cleaner", "self_signup": False}],
    "entities": [{"name": "Booking", "write_access": "owner", "fields": [
        {"name": "note", "type": "str"},
        {"name": "status", "choices": ["confirmed", "attended"], "transitions": {"confirmed": ["attended"]}}]}],
    "actions": [{"name": "mark_attended", "entity": "Booking", "path": "/{item_id}/attend", "kind": "transition",
                 "field": "status", "target": "attended", "roles": ["instructor", "coach"], "description": "Attended"}],
}

TESTS = '''def _book(client, headers):
    r = client.post("/bookings/", json={"note": "yoga", "status": "confirmed"}, headers=headers)
    assert r.status_code == 201, r.text
    return f"/bookings/{r.json()['id']}"


def _listed(client, url, headers):
    rows = client.get("/bookings/", params={"limit": 100}, headers=headers).json()
    return any(url.endswith(f"/{row['id']}") for row in rows)


def test_admin_and_the_responsible_staff_see_the_row(client, user_headers, admin_headers, role_headers):
    url = _book(client, user_headers)
    for headers in (admin_headers, role_headers("instructor")):
        assert client.get(url, headers=headers).status_code == 200
        assert _listed(client, url, headers)
    r = client.post(f"{url}/attend", json={}, headers=role_headers("instructor"))
    assert r.status_code == 200 and r.json()["status"] == "attended", r.text


def test_nobody_else_does(client, user_headers, other_headers, role_headers):
    url = _book(client, user_headers)
    # coach may call the action, but anyone can sign up as a coach; cleaner is staff without such an action
    for headers in (other_headers, role_headers("coach"), role_headers("cleaner")):
        assert client.get(url, headers=headers).status_code == 404
        assert not _listed(client, url, headers)
    assert client.post(f"{url}/attend", json={}, headers=role_headers("coach")).status_code == 404
    assert client.patch(url, json={"note": "x"}, headers=role_headers("instructor")).status_code == 404
    assert client.delete(url, headers=role_headers("instructor")).status_code == 404
'''


@pytest.mark.parametrize("stack", ["fastapi", "flask", "django"])
def test_who_sees_private_rows(stack):
    spec = ProjectSpec.model_validate({**GYM, "stack": stack})
    ok, log = get_sandbox().run_tests({**render_project(spec), RULE_TESTS: TESTS}, stack, [RULE_TESTS, "tests/test_smoke.py"])
    assert ok, log


class _Judge:
    def __init__(self, verdict):
        self.verdict = verdict

    def complete(self, role, system, user):
        return f"VERDICT: {self.verdict}: because", Usage(calls=1)


@pytest.mark.parametrize("verdict,removed", [("TEST_WRONG", True), ("CODE_WRONG", False)])
def test_a_repair_that_changed_nothing_asks_the_judge(verdict, removed):
    log = f"FAILED {RULE_TESTS}::test_nobody_else_does - assert 404 == 200"
    state = {"spec": GYM, "files": {RULE_TESTS: TESTS}, "validation": {"log": log}}
    changed, note, agent, usage = _settle_disputes(_Judge(verdict), state, None, "the router hides the row", "reflector")
    assert agent == "judge" and usage.calls == 1 and "the router hides the row" in note
    assert ("test_nobody_else_does" not in changed.get(RULE_TESTS, "test_nobody_else_does")) == removed


def test_the_judge_never_removes_a_contract_test():
    log = f"FAILED {RULE_TESTS}::test_nobody_else_does - x\nFAILED tests/test_smoke.py::test_crud - x"
    state = {"spec": GYM, "files": {RULE_TESTS: TESTS}, "validation": {"log": log}}
    assert _settle_disputes(_Judge("TEST_WRONG"), state, None, "d", "reflector") == ({}, "", "reflector", Usage())
