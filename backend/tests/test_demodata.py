"""The demo data of a generated app is realistic: people for every role, linked rows, numbers that add up."""

import datetime as dt
import json

import httpx
import pytest

from agent import blueprints
from agent.codegen import render_project
from agent.demodata import ANCHOR, demo_document, state_field
from agent.nodes import _keep_sample_rows, design_changes
from agent.state import ProjectSpec
from app.preview import PreviewManager


def _spec(blueprint: str, **changes) -> ProjectSpec:
    return ProjectSpec.model_validate({**blueprints.get(blueprint)["spec"], **changes})


def _tables(spec: ProjectSpec) -> dict[str, list[dict]]:
    return {e["name"]: e["rows"] for e in demo_document(spec)["entities"]}


@pytest.mark.parametrize("bp", blueprints.all_blueprints(), ids=lambda b: b["id"])
def test_every_blueprint_looks_used(bp):
    spec = ProjectSpec.model_validate(bp["spec"])
    document = demo_document(spec)
    assert document == demo_document(spec)  # the same design always gives the same data
    assert {u["role"] for u in document["users"]} == set(spec.role_names)
    assert len({u["email"] for u in document["users"]}) == len(document["users"])
    tables = {e["name"]: e["rows"] for e in document["entities"]}
    assert sum(len(rows) for rows in tables.values()) >= 30
    for e in spec.entities:
        rows = tables[e.name]
        for f in e.fields:
            values = [r.get(f.name) for r in rows]
            if f.required:
                assert None not in values, (e.name, f.name)
            if f.unique:
                assert len(set(values)) == len(values), (e.name, f.name)
            if f.choices:
                assert set(values) <= set(f.choices)
            if f.references and f.references != "User":
                assert all(v is None or 1 <= v <= len(tables[f.references]) for v in values)
            if f.is_number:
                assert all(v is None or (f.min is None or v >= f.min) and (f.max is None or v <= f.max) for v in values)
        machine = state_field(e)
        if machine and machine.transitions and len(rows) >= 10:
            assert len({r[machine.name] for r in rows}) >= 2, f"every {e.name} has the same status"


def test_a_private_profile_belongs_to_the_person_it_is_about():
    document = demo_document(_spec("clinic"))
    patients = next(e["rows"] for e in document["entities"] if e["name"] == "Patient")
    assert len({p["_owner"] for p in patients}) == len(patients)
    assert all(document["users"][p["_owner"] - 1]["name"] == p["full_name"] for p in patients)
    visits = next(e["rows"] for e in document["entities"] if e["name"] == "Appointment")
    assert all(v["_owner"] == patients[v["patient_id"] - 1]["_owner"] for v in visits)


def test_statuses_agree_with_dates():
    today = ANCHOR.isoformat()
    for visit in _tables(_spec("clinic"))["Appointment"]:
        if visit["starts_at"][:10] > today:
            assert visit["status"] in ("booked", "cancelled")
        elif visit["starts_at"][:10] < (ANCHOR - dt.timedelta(days=2)).isoformat():
            assert visit["status"] in ("completed", "cancelled", "no_show")
    for loan in _tables(_spec("library"))["Loan"]:
        assert loan["borrowed_on"] <= today and loan["due_on"] > loan["borrowed_on"]


def test_numbers_add_up():
    clinic = _tables(_spec("clinic"))
    for bill in clinic["Invoice"]:
        visit = clinic["Appointment"][bill["appointment_id"] - 1]
        assert visit["status"] == "completed"  # nobody is billed for a visit that did not happen
        assert bill["total"] == clinic["Doctor"][visit["doctor_id"] - 1]["fee"]
        assert (bill["amount_due"] == 0) == (bill["status"] != "open")
    shop = _tables(_spec("inventory"))
    sums: dict[int, float] = {}
    for line in shop["OrderItem"]:
        assert line["unit_price"] == shop["Product"][line["product_id"] - 1]["price"]
        sums[line["order_id"]] = sums.get(line["order_id"], 0) + line["quantity"] * line["unit_price"]
    assert all(shop["Order"][i - 1]["total"] == round(total, 2) for i, total in sums.items())
    library = _tables(_spec("library"))
    for i, book in enumerate(library["Book"], 1):
        assert book["copies_on_loan"] == sum(x["book_id"] == i and x["status"] == "borrowed" for x in library["Loan"])


def test_accounts_seats_and_single_copies():
    """People with an account, a class with a capacity, and a book there is only one of."""
    spec = ProjectSpec.model_validate({
        "project_name": "club", "description": "x", "auth": True,
        "roles": [{"name": "member"}, {"name": "coach", "self_signup": False}],
        "entities": [
            {"name": "MemberProfile", "write_access": "owner", "fields": [
                {"name": "user_id", "type": "int", "references": "User", "unique": True}, {"name": "full_name"}]},
            {"name": "Racket", "fields": [{"name": "name"}, {"name": "status", "choices": ["available", "on_loan"]}]},
            {"name": "Session", "fields": [
                {"name": "coach_id", "type": "int", "references": "User"}, {"name": "starts_at", "type": "datetime"},
                {"name": "capacity", "type": "int"}, {"name": "booked_count", "type": "int"},
                {"name": "status", "choices": ["scheduled", "completed", "cancelled"],
                 "transitions": {"scheduled": ["completed", "cancelled"]}}]},
            {"name": "Booking", "write_access": "owner", "fields": [
                {"name": "session_id", "type": "int", "references": "Session"},
                {"name": "status", "choices": ["confirmed", "attended", "cancelled"],
                 "transitions": {"confirmed": ["attended", "cancelled"]}}]},
            {"name": "RacketLoan", "fields": [
                {"name": "racket_id", "type": "int", "references": "Racket"},
                {"name": "member_profile_id", "type": "int", "references": "MemberProfile"},
                {"name": "borrowed_on", "type": "date"}, {"name": "returned_on", "type": "date", "required": False},
                {"name": "status", "choices": ["active", "returned"], "transitions": {"active": ["returned"]}}]},
        ]})
    document = demo_document(spec)
    users, tables = document["users"], {e["name"]: e["rows"] for e in document["entities"]}
    for profile in tables["MemberProfile"]:
        person = users[profile["user_id"] - 1]
        assert person["role"] == "member" and person["name"] == profile["full_name"] and profile["_owner"] == profile["user_id"]
    assert {users[s["coach_id"] - 1]["role"] for s in tables["Session"]} == {"coach"}
    seen = set()
    for booking in tables["Booking"]:
        assert (booking["session_id"], booking["_owner"]) not in seen  # nobody books one class twice
        seen.add((booking["session_id"], booking["_owner"]))
    for i, session in enumerate(tables["Session"], 1):
        booked = [b for b in tables["Booking"] if b["session_id"] == i and b["status"] != "cancelled"]
        assert session["booked_count"] == len(booked) <= session["capacity"]
    out = [x["racket_id"] for x in tables["RacketLoan"] if x["status"] == "active"]
    assert len(out) == len(set(out))
    for i, racket in enumerate(tables["Racket"], 1):
        assert racket["status"] == ("on_loan" if i in out else "available")
    for loan in tables["RacketLoan"]:
        assert (loan["returned_on"] is not None) == (loan["status"] == "returned")


@pytest.mark.parametrize("stack", ["fastapi", "flask", "django"])
def test_the_app_starts_with_all_of_it(stack):
    spec, manager = _spec("clinic", stack=stack), PreviewManager()
    files = render_project(spec)
    try:
        p = manager.start("demo", files, stack)
        with httpx.Client(base_url=p.base_url, trust_env=False, timeout=20) as http:
            demo = http.get("/health").json()["demo"]
            assert [a["role"] for a in demo["accounts"]] == ["admin", "patient", "doctor", "receptionist"]

            def login(email):
                r = http.post("/auth/login", json={"email": email, "password": demo["password"]})
                assert r.status_code == 200, r.text
                return {"Authorization": f"Bearer {r.json()['access_token']}"}

            admin, patient = login(demo["accounts"][0]["email"]), login(demo["accounts"][1]["email"])
            for entity in json.loads(files["app/seed_data.json"])["entities"]:
                r = http.get(f"/{spec.entity(entity['name']).table}/", params={"limit": 1}, headers=admin)
                assert int(r.headers["x-total-count"]) == len(entity["rows"]), f"demo rows of {entity['name']} were skipped"
            days = [dt.date.fromisoformat(x["starts_at"][:10])
                    for x in http.get("/appointments/", params={"limit": 100}, headers=admin).json()]
            today = dt.datetime.now(dt.UTC).date()
            assert min(days) < today < max(days)  # the dates moved with today
            # Names for ids: an admin sees everyone, a patient the staff and themselves, nobody sees addresses.
            everyone, some = (http.get("/auth/people", headers=h).json() for h in (admin, patient))
            assert len(everyone) == len(json.loads(files["app/seed_data.json"])["users"]) + 1
            assert [x["role"] for x in some].count("patient") == 1 and all(set(x) == {"id", "name", "role"} for x in everyone)
            assert http.get("/auth/people").status_code == 401
    finally:
        manager.stop_all()


def test_an_edit_keeps_the_demo_rows():
    """The Architect only sees three rows of each table, so it cannot send all of them back."""
    base = _spec("library")
    edited = base.model_dump()
    for e in edited["entities"]:
        e["sample_rows"] = e["sample_rows"][:3]
    book = next(e for e in edited["entities"] if e["name"] == "Book")
    book["fields"].append({"name": "pages", "type": "int"})
    for i, row in enumerate(book["sample_rows"]):
        row["pages"] = 100 + i
    _keep_sample_rows(edited, base)
    after = ProjectSpec.model_validate(edited)
    assert [r["title"] for r in after.entity("Book").sample_rows] == [r["title"] for r in base.entity("Book").sample_rows]
    assert after.entity("Book").sample_rows[4]["pages"] == 101
    assert design_changes(base, after) == {"added": [], "changed": ["Book"], "removed": []}


def test_nobody_has_decided_on_a_pending_request():
    spec = ProjectSpec.model_validate({"project_name": "leave", "auth": True, "roles": [{"name": "employee"}, {"name": "manager", "self_signup": False}],
        "entities": [{"name": "LeaveRequest", "write_access": "owner", "fields": [
            {"name": "starts_on", "type": "date"}, {"name": "decided_by_id", "references": "User", "type": "int", "required": False},
            {"name": "status", "choices": ["pending", "approved", "rejected"], "transitions": {"pending": ["approved", "rejected"]}}],
            "sample_rows": [{"starts_on": "2026-01-20", "decided_by_id": 1, "status": s} for s in ("pending", "approved", "rejected")]}]})
    rows = demo_document(spec)["entities"][0]["rows"]
    assert {r["status"] for r in rows} >= {"pending", "approved"}
    assert all((r["decided_by_id"] is None) == (r["status"] == "pending") for r in rows)


def test_events_on_sale_are_still_to_come_and_years_move_along(tmp_path, monkeypatch):
    """Seen live: every event of a ticket shop had already started, and leave allowances were stuck in 2026."""
    status = {"name": "status", "choices": ["draft", "published", "completed", "cancelled"],
              "transitions": {"draft": ["published"], "published": ["completed", "cancelled"]}}
    spec = ProjectSpec.model_validate({"project_name": "shop", "auth": True, "entities": [
        {"name": "Event", "fields": [{"name": "title"}, {"name": "starts_at", "type": "datetime"}, status],
         "sample_rows": [{"title": f"E{i}", "starts_at": "2026-08-15T16:00:00", "status": s}
                         for i, s in enumerate(("published", "published", "completed", "cancelled", "draft"))]},
        {"name": "Allowance", "write_access": "owner", "fields": [{"name": "year", "type": "int"}, {"name": "days", "type": "int"}],
         "sample_rows": [{"year": 2026, "days": 25}]},
        {"name": "Book", "fields": [{"name": "title"}, {"name": "year", "type": "int"}], "sample_rows": [{"title": "Dune", "year": 1965}]}]})
    document = {e["name"]: e for e in demo_document(spec)["entities"]}
    for row in document["Event"]["rows"]:
        assert (row["starts_at"] > "2026-01-16") == (row["status"] in ("published", "draft")), row
    assert document["Allowance"]["types"]["year"] == "year" and document["Book"]["types"]["year"] == "int"

    source = render_project(spec)["app/seed.py"].replace("from app import config\n", "config = None\n").split("def run()")[0]
    seed: dict = {"__name__": "seed", "__file__": str(tmp_path / "seed.py")}
    source = source.replace("config.DEV", "True")
    exec(compile(source, "seed.py", "exec"), seed)  # noqa: S102 - our own template
    rows = list(seed["_rows"](document["Allowance"], {}, [1] * 20, dt.date(2026, 1, 15)))
    assert {r["year"] for r in rows} == {(dt.datetime.now(dt.UTC) + dt.timedelta(days=14)).year}
