"""The business rules of this ready-made design. They are checked on every build."""

import uuid


def ok(r, status=200):
    assert r.status_code == status, r.text
    return r.json()


def refused(r, word, status=409):
    """The action is refused, and says why."""
    assert r.status_code == status and word in r.text, r.text


def unique():
    return uuid.uuid4().hex[:10]


def project(client, admin):
    return ok(client.post("/projects/", json={"key": unique(), "name": "P"}, headers=admin), 201)


def sprint(client, admin, where):
    body = {"project_id": where["id"], "name": "S", "starts_on": "2026-01-01", "ends_on": "2026-01-14", "points_planned": 0, "points_done": 0, "status": "planned"}
    return ok(client.post("/sprints/", json=body, headers=admin), 201)


def issue(client, headers, where, points=3):
    body = {"project_id": where["id"], "title": "Fix it", "kind": "bug", "priority": "high", "story_points": points, "status": "backlog"}
    return ok(client.post("/issues/", json=body, headers=headers), 201)


def act(client, headers, item, name, table="issues", **body):
    return client.post(f"/{table}/{item['id']}/{name}", json=body, headers=headers)


def test_from_backlog_to_done_counts_the_points(client, admin_headers, login):
    dev, reviewer = login(client, f"{unique()}@example.com"), login(client, f"{unique()}@example.com")
    home = project(client, admin_headers)
    run, bug = sprint(client, admin_headers, home), issue(client, dev, home, points=5)
    ok(act(client, dev, bug, "plan", sprint_id=run["id"]))
    for step in ("start-work", "send-to-review"):
        ok(act(client, dev, bug, step))
    refused(act(client, dev, bug, "close"), "someone else has to review")
    ok(act(client, reviewer, bug, "close"))
    after = ok(client.get(f"/sprints/{run['id']}", headers=dev))
    assert (after["points_planned"], after["points_done"]) == (5, 5)


def test_three_issues_in_progress_at_most(client, admin_headers, login):
    dev, home = login(client, f"{unique()}@example.com"), project(client, admin_headers)
    run = sprint(client, admin_headers, home)
    issues = [issue(client, dev, home) for _ in range(4)]
    for one in issues:
        ok(act(client, dev, one, "plan", sprint_id=run["id"]))
    for one in issues[:3]:
        ok(act(client, dev, one, "start-work"))
    refused(act(client, dev, issues[3], "start-work"), "3 issues in progress")


def test_one_active_sprint_and_unfinished_work_goes_back(client, admin_headers, user_headers):
    home = project(client, admin_headers)
    first, second = sprint(client, admin_headers, home), sprint(client, admin_headers, home)
    ok(act(client, admin_headers, first, "start-sprint", "sprints"))
    refused(act(client, admin_headers, second, "start-sprint", "sprints"), "already has an active sprint")
    open_issue = issue(client, user_headers, home)
    ok(act(client, user_headers, open_issue, "plan", sprint_id=first["id"]))
    ok(act(client, admin_headers, first, "close-sprint", "sprints"))
    left = ok(client.get(f"/issues/{open_issue['id']}", headers=user_headers))
    assert (left["status"], left["sprint_id"]) == ("backlog", None)
    refused(act(client, user_headers, open_issue, "plan", sprint_id=first["id"]), "closed")
    ok(act(client, admin_headers, second, "start-sprint", "sprints"))


def test_an_issue_stays_in_its_project(client, admin_headers, user_headers):
    elsewhere = sprint(client, admin_headers, project(client, admin_headers))
    refused(act(client, user_headers, issue(client, user_headers, project(client, admin_headers)), "plan", sprint_id=elsewhere["id"]), "another project")
