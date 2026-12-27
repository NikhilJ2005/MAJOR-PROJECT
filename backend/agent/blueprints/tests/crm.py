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


def deal(client, headers, value=1000):
    company = ok(client.post("/companies/", json={"name": "Co", "industry": "retail", "city": "X"}, headers=headers), 201)
    contact = ok(client.post("/contacts/", json={"company_id": company["id"], "full_name": "C", "email": f"{unique()}@example.com", "job_title": "Boss"}, headers=headers), 201)
    body = {"title": "Big one", "company_id": company["id"], "contact_id": contact["id"], "value": value, "expected_close_on": "2026-12-01", "stage": "lead"}
    return ok(client.post("/deals/", json=body, headers=headers), 201)


def act(client, headers, d, name, **body):
    return client.post(f"/deals/{d['id']}/{name}", json=body, headers=headers)


def linked(client, headers, table, d):
    return ok(client.get(f"/{table}/", params={"deal_id": d["id"]}, headers=headers))


def test_a_quote_plans_the_follow_up_and_a_win_writes_the_contract(client, user_headers):
    d = deal(client, user_headers)
    ok(act(client, user_headers, d, "qualify"))
    assert ok(act(client, user_headers, d, "send-quote", amount=1500))["value"] == 1500
    call = linked(client, user_headers, "activities", d)[0]
    in_three_days = dt.datetime.now(dt.UTC).date() + dt.timedelta(days=3)
    assert (call["kind"], call["due_on"]) == ("call", in_three_days.isoformat())
    ok(act(client, user_headers, d, "win"))
    assert linked(client, user_headers, "quotes", d)[0]["status"] == "accepted"
    assert linked(client, user_headers, "contracts", d)[0]["amount"] == 1500


def test_no_shortcuts(client, user_headers):
    d = deal(client, user_headers, value=0)
    refused(act(client, user_headers, d, "qualify"), "value first")
    d = deal(client, user_headers)
    refused(act(client, user_headers, d, "win"), "send a quote first")
    assert client.patch(f"/deals/{d['id']}", json={"stage": "lost"}, headers=user_headers).status_code == 409  # needs a reason
    assert act(client, user_headers, d, "lose").status_code == 422
    assert ok(act(client, user_headers, d, "lose", reason="Too expensive"))["lost_reason"] == "Too expensive"
    refused(act(client, user_headers, d, "plan-activity", kind="call", subject="x", due_on="2026-12-01"), "closed")


def test_reps_see_their_own_deals_and_managers_all(client, user_headers, other_headers, role_headers):
    d = deal(client, user_headers)
    assert client.get(f"/deals/{d['id']}", headers=other_headers).status_code == 404
    ok(client.get(f"/deals/{d['id']}", headers=role_headers("sales_manager")))
