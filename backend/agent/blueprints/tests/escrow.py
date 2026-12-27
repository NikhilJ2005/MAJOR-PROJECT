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


def wallet(client, headers, money=0):
    w = ok(client.post("/wallets/", json={"label": "W", "currency": "USD", "available_balance": 0, "escrow_balance": 0}, headers=headers), 201)
    return ok(client.post(f"/wallets/{w['id']}/deposit", json={"amount": money}, headers=headers)) if money else w


def balance(client, admin, w):
    now = ok(client.get(f"/wallets/{w['id']}", headers=admin))
    return now["available_balance"], now["escrow_balance"]


def hired(client, role_headers, money=1000, price=400):
    """A client with money, a freelancer, and a job they agreed on: (client wallet, freelancer wallet, job, milestone)."""
    boss, worker = role_headers("client"), role_headers("freelancer")
    payer, payee = wallet(client, boss, money), wallet(client, worker)
    body = {"title": "Site", "description": "x", "budget": 500, "category": "web", "client_wallet_id": payer["id"], "status": "open"}
    job = ok(client.post("/jobs/", json=body, headers=boss), 201)
    offer = {"wallet_id": payee["id"], "amount": price, "days": 5, "cover_letter": "Hi"}
    ok(client.post(f"/jobs/{job['id']}/bid", json=offer, headers=worker))
    refused(client.post(f"/jobs/{job['id']}/bid", json=offer, headers=worker), "already have a bid")
    bid = ok(client.get("/bids/", params={"job_id": job["id"]}, headers=boss))[0]
    ok(client.post(f"/bids/{bid['id']}/accept", json={}, headers=boss))
    milestone = ok(client.get("/milestones/", params={"job_id": job["id"]}, headers=boss))[0]
    return payer, payee, job, milestone


def step(client, headers, milestone, name, **body):
    return client.post(f"/milestones/{milestone['id']}/{name}", json=body, headers=headers)


def test_money_waits_in_escrow_until_the_work_is_approved(client, admin_headers, role_headers):
    boss, worker = role_headers("client"), role_headers("freelancer")
    payer, payee, job, milestone = hired(client, role_headers)
    assert ok(client.get(f"/jobs/{job['id']}", headers=boss))["status"] == "in_progress"
    ok(step(client, boss, milestone, "fund"))
    assert balance(client, admin_headers, payer) == (600, 400) and balance(client, admin_headers, payee) == (0, 0)
    refused(step(client, boss, milestone, "approve"), "no delivered work")
    refused(client.post(f"/jobs/{job['id']}/complete", json={}, headers=boss), "still in escrow")
    ok(step(client, worker, milestone, "submit-work"))
    ok(step(client, boss, milestone, "approve"))
    assert balance(client, admin_headers, payer) == (600, 0) and balance(client, admin_headers, payee) == (400, 0)
    kinds = [t["kind"] for t in ok(client.get("/transactions/", params={"wallet_id": payer["id"]}, headers=boss))]
    assert kinds == ["deposit", "escrow_in", "payment_out"]


def test_no_escrow_without_the_money(client, admin_headers, role_headers):
    payer, _, _, milestone = hired(client, role_headers, money=100)
    refused(step(client, role_headers("client"), milestone, "fund"), "balance is too low")
    assert balance(client, admin_headers, payer) == (100, 0)
    assert ok(client.get(f"/milestones/{milestone['id']}", headers=admin_headers))["state"] == "draft"


def test_a_dispute_is_decided_for_the_client(client, admin_headers, role_headers):
    payer, payee, _, milestone = hired(client, role_headers)
    ok(step(client, role_headers("client"), milestone, "fund"))
    ok(step(client, role_headers("freelancer"), milestone, "open-dispute", reason="No answer"))
    dispute = ok(client.get("/disputes/", params={"milestone_id": milestone["id"]}, headers=admin_headers))[0]
    assert client.post(f"/disputes/{dispute['id']}/decide-for-client", json={}, headers=role_headers("client")).status_code == 403
    ok(client.post(f"/disputes/{dispute['id']}/decide-for-client", json={}, headers=role_headers("dispute_admin")))
    assert balance(client, admin_headers, payer) == (1000, 0) and balance(client, admin_headers, payee) == (0, 0)


def test_strangers_cannot_touch_a_job_or_a_wallet(client, admin_headers, role_headers, login):
    payer, _, _, milestone = hired(client, role_headers)
    stranger = login(client, f"{unique()}@example.com")  # another client
    assert client.get(f"/wallets/{payer['id']}", headers=stranger).status_code == 404
    refused(step(client, stranger, milestone, "fund"), "only the client who posted", 403)
    refused(step(client, stranger, milestone, "open-dispute", reason="x"), "only the two people", 403)
    body = {"title": "Free lunch", "description": "x", "budget": 1, "category": "web", "client_wallet_id": payer["id"], "status": "open"}
    assert client.post("/jobs/", json=body, headers=stranger).status_code == 409  # someone else's money
