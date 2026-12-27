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


def soon(days=1):
    """A moment nobody else uses: tests share one database."""
    day = dt.datetime.now(dt.UTC).replace(microsecond=0) + dt.timedelta(days=days, seconds=uuid.uuid4().int % 80000)
    return day.isoformat()


def session(client, admin, capacity=1, when=None):
    kind = ok(client.post("/class_types/", json={"title": "Yoga", "level": "beginner", "duration_minutes": 60, "description": "x"}, headers=admin), 201)
    coach = ok(client.post("/coaches/", json={"full_name": "Coach", "specialty": "x", "email": f"{unique()}@example.com"}, headers=admin), 201)
    body = {"class_type_id": kind["id"], "coach_id": coach["id"], "room": "Studio A", "starts_at": when or soon(), "capacity": capacity,
            "booked_count": 0, "waiting_count": 0, "status": "scheduled"}
    return ok(client.post("/class_sessions/", json=body, headers=admin), 201)


def member(client, admin, credits=2):
    return ok(client.post("/members/", json={"full_name": "M", "email": f"{unique()}@example.com", "phone": "1", "credits": credits}, headers=admin), 201)


def book(client, admin, s, m):
    return client.post(f"/class_sessions/{s['id']}/book", json={"member_id": m["id"]}, headers=admin)


def booking(client, admin, s, m):
    return ok(client.get("/bookings/", params={"class_session_id": s["id"], "member_id": m["id"], "sort": "-id"}, headers=admin))[0]


def credits(client, admin, m):
    return ok(client.get(f"/members/{m['id']}", headers=admin))["credits"]


def test_a_full_class_has_a_waiting_list_that_moves_up(client, admin_headers):
    s, first, second = session(client, admin_headers), member(client, admin_headers), member(client, admin_headers)
    ok(book(client, admin_headers, s, first))
    after = ok(book(client, admin_headers, s, second))
    assert (after["booked_count"], after["waiting_count"]) == (1, 1)
    assert booking(client, admin_headers, s, second)["status"] == "waiting" and credits(client, admin_headers, second) == 2  # free
    ok(client.post(f"/bookings/{booking(client, admin_headers, s, first)['id']}/cancel-booking", json={}, headers=admin_headers))
    assert booking(client, admin_headers, s, second)["status"] == "confirmed"
    assert (credits(client, admin_headers, first), credits(client, admin_headers, second)) == (2, 1)
    now = ok(client.get(f"/class_sessions/{s['id']}", headers=admin_headers))
    assert (now["booked_count"], now["waiting_count"]) == (1, 0)


def test_who_may_not_book(client, admin_headers):
    s, m = session(client, admin_headers, capacity=5), member(client, admin_headers, credits=1)
    ok(book(client, admin_headers, s, m))
    refused(book(client, admin_headers, s, m), "already booked")
    refused(book(client, admin_headers, session(client, admin_headers), m), "no credits left")
    refused(book(client, admin_headers, session(client, admin_headers, when=soon(-2)), member(client, admin_headers)), "already started")


def test_finishing_marks_who_did_not_come(client, admin_headers, role_headers):
    s, here, away = session(client, admin_headers, capacity=5), member(client, admin_headers), member(client, admin_headers)
    ok(book(client, admin_headers, s, here))
    ok(book(client, admin_headers, s, away))
    coach = role_headers("coach")
    ok(client.post(f"/bookings/{booking(client, admin_headers, s, here)['id']}/check-in", json={}, headers=coach))
    ok(client.post(f"/class_sessions/{s['id']}/finish", json={}, headers=coach))
    assert booking(client, admin_headers, s, here)["status"] == "attended"
    assert booking(client, admin_headers, s, away)["status"] == "no_show"
    refused(book(client, admin_headers, s, member(client, admin_headers)), "over or cancelled")


def test_a_cancelled_class_returns_the_credits(client, admin_headers):
    s, m = session(client, admin_headers, capacity=5), member(client, admin_headers)
    ok(book(client, admin_headers, s, m))
    ok(client.post(f"/class_sessions/{s['id']}/cancel-class", json={}, headers=admin_headers))
    assert credits(client, admin_headers, m) == 2 and booking(client, admin_headers, s, m)["status"] == "cancelled"
    ok(client.post(f"/members/{m['id']}/sell-credits", json={"credits": 10}, headers=admin_headers))
    assert credits(client, admin_headers, m) == 12
    assert ok(client.get("/credit_purchases/", params={"member_id": m["id"]}, headers=admin_headers))[0]["amount"] == 130
