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


def setup(client, admin, copies=1):
    author = ok(client.post("/authors/", json={"name": "A. Writer"}, headers=admin), 201)
    book = {"title": "A book", "isbn": unique(), "author_id": author["id"], "genre": "fiction", "copies_available": copies, "copies_on_loan": 0}
    return ok(client.post("/books/", json=book, headers=admin), 201)


def member(client, admin):
    body = {"full_name": "Mem Ber", "email": f"{unique()}@example.com", "tier": "standard", "status": "active", "fines_due": 0}
    return ok(client.post("/members/", json=body, headers=admin), 201)


def lend(client, admin, book, who):
    return client.post(f"/books/{book['id']}/lend", json={"member_id": who["id"]}, headers=admin)


def loan_of(client, admin, book, who):
    return ok(client.get("/loans/", params={"book_id": book["id"], "member_id": who["id"], "status": "borrowed"}, headers=admin))[0]


def test_lending_moves_a_copy_and_creates_the_loan(client, admin_headers):
    book, who = setup(client, admin_headers), member(client, admin_headers)
    after = ok(lend(client, admin_headers, book, who))
    assert (after["copies_available"], after["copies_on_loan"]) == (0, 1)
    assert loan_of(client, admin_headers, book, who)["returned_on"] is None
    refused(lend(client, admin_headers, book, member(client, admin_headers)), "no copy is on the shelf")


def test_three_books_at_most_and_none_when_suspended(client, admin_headers):
    book, who = setup(client, admin_headers, copies=9), member(client, admin_headers)
    for _ in range(3):
        ok(lend(client, admin_headers, book, who))
    refused(lend(client, admin_headers, book, who), "already has 3 books")
    bad = member(client, admin_headers)
    ok(client.post(f"/members/{bad['id']}/suspend", json={}, headers=admin_headers))
    refused(lend(client, admin_headers, book, bad), "suspended")


def test_a_late_return_costs_a_fine_and_calls_the_next_reader(client, admin_headers):
    book, who, fan = setup(client, admin_headers), member(client, admin_headers), member(client, admin_headers)
    refused(client.post(f"/books/{book['id']}/reserve", json={"member_id": fan["id"]}, headers=admin_headers), "on the shelf")
    ok(lend(client, admin_headers, book, who))
    ok(client.post(f"/books/{book['id']}/reserve", json={"member_id": fan["id"]}, headers=admin_headers))
    refused(client.post(f"/books/{book['id']}/reserve", json={"member_id": fan["id"]}, headers=admin_headers), "already on the waiting list")
    loan = loan_of(client, admin_headers, book, who)
    refused(client.post(f"/loans/{loan['id']}/renew", json={}, headers=admin_headers), "someone is waiting")
    ok(client.patch(f"/loans/{loan['id']}", json={"due_on": "2020-01-01"}, headers=admin_headers))
    ok(client.post(f"/loans/{loan['id']}/return-book", json={}, headers=admin_headers))
    assert ok(client.get(f"/members/{who['id']}", headers=admin_headers))["fines_due"] == 5
    assert ok(client.get("/reservations/", params={"book_id": book["id"]}, headers=admin_headers))[0]["status"] == "ready"
    assert ok(client.get(f"/books/{book['id']}", headers=admin_headers))["copies_available"] == 1
    refused(client.post(f"/members/{who['id']}/pay-fine", json={"amount": 6}, headers=admin_headers), "not enough")


def test_two_renewals(client, admin_headers):
    book, who = setup(client, admin_headers), member(client, admin_headers)
    ok(lend(client, admin_headers, book, who))
    loan = loan_of(client, admin_headers, book, who)
    for n in (1, 2):
        renewed = ok(client.post(f"/loans/{loan['id']}/renew", json={}, headers=admin_headers))
        days = dt.date.fromisoformat(renewed["due_on"]) - dt.date.fromisoformat(loan["due_on"])
        assert days.days == 14 * n
    refused(client.post(f"/loans/{loan['id']}/renew", json={}, headers=admin_headers), "renewed twice")
