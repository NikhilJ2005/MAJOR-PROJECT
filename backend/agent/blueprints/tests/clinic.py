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


def visit(client, admin, patient_headers, when=None):
    doctor = ok(client.post("/doctors/", json={"full_name": "Dr. Test", "specialty": "general", "fee": 80, "available": True}, headers=admin), 201)
    patient = ok(client.post("/patients/", json={"full_name": "Pat", "email": f"{unique()}@example.com", "phone": "1", "birth_date": "1990-01-01", "blood_group": "O+"}, headers=patient_headers), 201)
    when = when or soon()
    ok(client.post(f"/doctors/{doctor['id']}/book", json={"patient_id": patient["id"], "starts_at": when, "reason": "Cough"}, headers=patient_headers))
    return doctor, patient, ok(client.get("/appointments/", params={"doctor_id": doctor["id"]}, headers=patient_headers))[0]


def test_a_time_can_be_booked_once(client, admin_headers, role_headers, login):
    when = soon(3)
    doctor, patient, first = visit(client, admin_headers, role_headers("patient"), when)
    body = {"patient_id": patient["id"], "starts_at": when, "reason": "Again"}
    refused(client.post(f"/doctors/{doctor['id']}/book", json=body, headers=role_headers("patient")), "already has a visit")
    ok(client.post(f"/appointments/{first['id']}/cancel", json={}, headers=role_headers("patient")))
    ok(client.post(f"/doctors/{doctor['id']}/book", json=body, headers=role_headers("patient")))  # free again


def test_no_visit_in_the_past_or_with_a_doctor_who_is_away(client, admin_headers, role_headers):
    doctor, patient, _ = visit(client, admin_headers, role_headers("patient"))
    body = {"patient_id": patient["id"], "starts_at": soon(-2), "reason": "Late"}
    refused(client.post(f"/doctors/{doctor['id']}/book", json=body, headers=role_headers("patient")), "future")
    assert len(ok(client.get("/appointments/", params={"doctor_id": doctor["id"]}, headers=admin_headers))) == 1  # nothing was kept
    ok(client.patch(f"/doctors/{doctor['id']}", json={"available": False}, headers=admin_headers))
    refused(client.post(f"/doctors/{doctor['id']}/book", json={**body, "starts_at": soon(5)}, headers=role_headers("patient")), "not taking patients")


def test_a_finished_visit_is_billed_and_paid_in_parts(client, admin_headers, role_headers):
    mine = role_headers("patient")
    _, _, appointment = visit(client, admin_headers, mine)
    url = f"/appointments/{appointment['id']}"
    assert client.post(f"{url}/complete", json={}, headers=role_headers("doctor")).status_code == 409  # not checked in
    assert client.patch(url, json={"status": "checked_in"}, headers=role_headers("receptionist")).status_code == 409  # use the action
    ok(client.post(f"{url}/check-in", json={}, headers=role_headers("receptionist")))
    ok(client.post(f"{url}/complete", json={}, headers=role_headers("doctor")))
    ok(client.post(f"{url}/prescribe", json={"medicine": "Tea", "dosage": "warm", "days": 3}, headers=role_headers("doctor")))
    bill = ok(client.get("/invoices/", params={"appointment_id": appointment["id"]}, headers=mine))[0]  # the patient sees it
    assert (bill["total"], bill["amount_due"], bill["status"]) == (80, 80, "open")
    refused(client.post(f"/invoices/{bill['id']}/pay", json={"amount": 81}, headers=mine), "more than the amount due")
    assert ok(client.post(f"/invoices/{bill['id']}/pay", json={"amount": 30}, headers=mine))["status"] == "open"
    paid = ok(client.post(f"/invoices/{bill['id']}/pay", json={"amount": 50}, headers=mine))
    assert (paid["amount_due"], paid["status"]) == (0, "paid")


def test_patients_see_only_their_own_records(client, admin_headers, role_headers, login):
    _, patient, appointment = visit(client, admin_headers, role_headers("patient"))
    other = login(client, f"{unique()}@example.com")
    assert client.get(f"/appointments/{appointment['id']}", headers=other).status_code == 404
    assert client.get(f"/patients/{patient['id']}", headers=other).status_code == 404
    body = {"patient_id": patient["id"], "starts_at": soon(9), "reason": "Not mine"}
    assert client.post(f"/doctors/{appointment['doctor_id']}/book", json=body, headers=other).status_code == 409
    assert client.get(f"/appointments/{appointment['id']}", headers=role_headers("doctor")).status_code == 200
    mine = client.get(f"/patients/{patient['id']}", headers=role_headers("doctor"))
    assert mine.status_code == 200 and mine.json()["full_name"] == "Pat"  # the doctor knows who comes
    assert client.patch(f"/patients/{patient['id']}", json={"full_name": "X"}, headers=role_headers("doctor")).status_code in (403, 404)
