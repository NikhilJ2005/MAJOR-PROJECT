"""The business rules of this ready-made design. They are checked on every build."""

import datetime as dt
import uuid


def ok(r, status=200):
    assert r.status_code == status, r.text
    return r.json()


def refused(r, word, status=409):
    """The action is refused, and says why."""
    assert r.status_code == status and word in r.text, r.text


def unique():
    return uuid.uuid4().hex[:10]


def ticket(client, headers, priority="normal"):
    body = {"subject": "Help", "description": "x", "category": "technical", "priority": priority, "status": "open"}
    return ok(client.post("/tickets/", json=body, headers=headers), 201)


def act(client, headers, t, name, **body):
    return client.post(f"/tickets/{t['id']}/{name}", json=body, headers=headers)


def agent(client, login, admin):
    headers = login(client, f"{unique()}@example.com")
    me = ok(client.get("/auth/me", headers=headers))
    ok(client.patch(f"/auth/users/{me['id']}/role", json={"role": "agent"}, headers=admin))
    return headers


def hours_left(t):
    due = dt.datetime.fromisoformat(t["answer_due_at"])
    due = due if due.tzinfo else due.replace(tzinfo=dt.UTC)
    return round((due - dt.datetime.now(dt.UTC)).total_seconds() / 3600)


def test_the_deadline_follows_the_priority(client, admin_headers, user_headers, login):
    who = agent(client, login, admin_headers)
    for priority, hours in (("urgent", 4), ("high", 24), ("normal", 72)):
        assert hours_left(ok(act(client, who, ticket(client, user_headers, priority), "take"))) == hours


def test_five_tickets_per_agent(client, admin_headers, user_headers, login):
    who = agent(client, login, admin_headers)
    for _ in range(5):
        ok(act(client, who, ticket(client, user_headers), "take"))
    refused(act(client, who, ticket(client, user_headers), "take"), "already have 5 tickets")


def test_a_conversation_until_the_rating(client, admin_headers, user_headers, login):
    who, t = agent(client, login, admin_headers), ticket(client, user_headers)
    ok(act(client, who, t, "take"))
    refused(act(client, agent(client, login, admin_headers), t, "take"), "already")
    assert ok(act(client, who, t, "answer", body="Try again"))["status"] == "waiting"
    assert ok(act(client, user_headers, t, "write-message", body="Still broken"))["status"] == "in_progress"
    assert len(ok(client.get("/messages/", params={"ticket_id": t["id"]}, headers=user_headers))) == 2
    assert client.post(f"/tickets/{t['id']}/close", json={"rating": 5}, headers=user_headers).status_code == 409  # not resolved
    ok(act(client, who, t, "resolve"))
    assert act(client, user_headers, t, "close", rating=6).status_code == 422
    assert ok(act(client, user_headers, t, "close", rating=4))["rating"] == 4
    refused(act(client, user_headers, t, "write-message", body="Hi"), "closed")


def test_escalating_makes_it_urgent_and_customers_see_their_own(client, admin_headers, user_headers, other_headers, login):
    who, t = agent(client, login, admin_headers), ticket(client, user_headers)
    ok(act(client, who, t, "take"))
    after = ok(act(client, who, t, "escalate", reason="Angry"))
    assert after["priority"] == "urgent" and hours_left(after) == 4
    assert client.get(f"/tickets/{t['id']}", headers=other_headers).status_code == 404
    assert client.get("/messages/", params={"ticket_id": t["id"]}, headers=other_headers).json() == []
