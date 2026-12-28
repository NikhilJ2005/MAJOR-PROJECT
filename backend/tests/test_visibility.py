"""An app can pass every test and still be useless, when people cannot see what they need."""

import json

from agent import blueprints, nodes
from agent.analysis import access_problems, hidden_from_users, shown_to_everybody
from agent.codegen import staff_roles
from agent.llm import Usage
from agent.state import ProjectSpec


def tickets(event_access: str) -> dict:
    """Seen live: a ticket shop where visitors saw no event at all."""
    return {
        "project_name": "tickets", "auth": True, "requirements": [],
        "roles": [{"name": "visitor"}, {"name": "organiser"}, {"name": "door_staff", "self_signup": False}],
        "entities": [
            {"name": "Event", "write_access": event_access, "write_roles": ["organiser"], "fields": [{"name": "title"}]},
            {"name": "Ticket", "write_access": "owner", "write_roles": ["visitor"], "fields": [
                {"name": "code"}, {"name": "event_id", "type": "int", "references": "Event"}]}],
        "actions": [{"name": "check_in", "entity": "Ticket", "path": "/check-in", "roles": ["door_staff"], "description": "By code"}],
    }


def test_a_shop_whose_visitors_see_nothing_is_noticed():
    problems = hidden_from_users(ProjectSpec.model_validate(tickets("owner")))
    assert len(problems) == 1 and "visitor" in problems[0] and "Event" in problems[0]
    assert hidden_from_users(ProjectSpec.model_validate(tickets("any_user"))) == []


def test_the_ready_made_designs_have_no_such_problem():
    for bp in blueprints.all_blueprints():
        assert access_problems(ProjectSpec.model_validate(bp["spec"])) == [], bp["id"]


def test_staff_see_the_rows_their_action_is_about():
    spec = ProjectSpec.model_validate(tickets("any_user"))
    assert staff_roles(spec, spec.entity("Ticket")) == ("door_staff",)  # checks in by code, not by row


def test_the_architect_gets_one_chance_to_fix_it():
    class Architect:
        def __init__(self, *designs):
            self.designs, self.asked = list(designs), []

        def complete(self, role, system, user, **_):
            self.asked.append(user)
            return json.dumps(self.designs.pop(0)), Usage()

    state = {"prompt": "A ticket shop for events with visitors", "options": {"stack": "fastapi"}}
    model = Architect(tickets("owner"), tickets("any_user"))
    spec, _, _ = nodes._design(model, state)
    assert spec.entity("Event").write_access == "any_user" and "visitor can create a Ticket" in model.asked[1]
    stubborn = Architect(tickets("owner"), tickets("owner"))
    spec, _, _ = nodes._design(stubborn, state)
    assert spec.entity("Event").write_access == "owner" and len(stubborn.asked) == 2  # never opened by force, never a loop


def test_staff_see_whose_row_they_work_with_but_cannot_change_it():
    """Seen in the clinic: a doctor saw "Patient #7". A dispute admin sees a wallet, and never edits a balance."""
    from agent.codegen import staff_writers

    clinic, escrow, studio = (ProjectSpec.model_validate(blueprints.get(b)["spec"]) for b in ("clinic", "escrow", "studio"))
    assert "doctor" in staff_roles(clinic, clinic.entity("Patient")) and "doctor" not in staff_writers(clinic, clinic.entity("Patient"))
    assert "dispute_admin" in staff_roles(escrow, escrow.entity("Wallet")) and staff_writers(escrow, escrow.entity("Wallet")) == ()
    assert "coach" in staff_roles(studio, studio.entity("Member"))


def test_the_demo_customer_has_tickets():
    from agent.demodata import demo_document

    document = demo_document(ProjectSpec.model_validate(blueprints.get("helpdesk")["spec"]))
    roles = [u["role"] for u in document["users"]]
    tickets = next(e["rows"] for e in document["entities"] if e["name"] == "Ticket")
    assert {roles[t["_owner"] - 1] for t in tickets} == {"customer"}
    assert any(t["_owner"] == 1 + roles.index("customer") for t in tickets)
    assert {roles[t["assignee_id"] - 1] for t in tickets if t["assignee_id"]} <= {"agent", "team_lead"}


def test_an_always_empty_table_is_left_out_of_the_menu():
    from agent.frontend import frontend_config

    config = {e["name"]: e["hidden_from"] for e in frontend_config(ProjectSpec.model_validate(blueprints.get("clinic")["spec"]))["entities"]}
    assert config["Invoice"] == ["doctor"] and config["Prescription"] == ["receptionist"]
    assert config["Appointment"] == config["Patient"] == config["Doctor"] == []


def test_a_shop_that_shows_everybodys_orders_is_noticed():
    """Seen live, one build later: every visitor could read all ticket codes."""
    raw = {
        "project_name": "tickets", "auth": True, "roles": [{"name": "visitor"}, {"name": "organiser", "self_signup": False}],
        "entities": [
            {"name": "TicketType", "write_roles": ["organiser"], "fields": [{"name": "name"}]},
            {"name": "TicketOrder", "fields": [{"name": "quantity", "type": "int"}]},
            {"name": "Ticket", "fields": [{"name": "code"}, {"name": "order_id", "type": "int", "references": "TicketOrder"}]}],
        "actions": [{"name": "purchase", "entity": "TicketOrder", "path": "/purchase", "roles": ["visitor"], "description": "x",
                     "inputs": [{"name": "ticket_type_id", "type": "int"}, {"name": "quantity", "type": "int"}]}]}
    spec = ProjectSpec.model_validate(raw)
    assert [p.split()[1] for p in shown_to_everybody(spec)] == ["TicketOrder", "Ticket"]
    for e in raw["entities"][1:]:
        e["write_access"] = "owner"
    assert access_problems(ProjectSpec.model_validate(raw)) == []
    # A link the model forgot to declare: the form offers the ticket types instead of asking for a number.
    assert [i.references for i in spec.actions[0].inputs] == ["TicketType", None]
