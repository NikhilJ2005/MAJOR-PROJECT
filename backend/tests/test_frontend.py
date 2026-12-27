import json

from agent import llm as llm_mod
from agent.codegen import render_project
from agent.fake_llm import FakeLLM
from agent.frontend import CONFIG, UI, check_frontend, frontend_config
from agent.graph import build_graph, initial_state
from agent.healing import classify_error, locate_failing_file
from agent.state import ProjectSpec
from tests.specs import WORKFLOW

SPEC = ProjectSpec.model_validate(WORKFLOW)


def test_rendered_frontend_matches_the_backend():
    files = render_project(SPEC)
    assert check_frontend(files, SPEC) == []
    config = json.loads(files[CONFIG])
    assert [e["table"] for e in config["entities"]] == ["agent_nodes", "task_graphs", "execution_logs"]
    assert "vendor/react.production.min.js" in files["app/static/index.html"]
    assert json.loads(files[UI])["entities"]["AgentNode"]["icon"] == "🤖"


def test_contract_check_catches_frontend_backend_mismatches():
    files = render_project(SPEC)
    ui = json.loads(files[UI])
    ui["dashboard"] = [{"title": "Robots", "entity": "Robot"}, {"title": "By mood", "entity": "AgentNode", "group_by": "mood"}]
    problems = check_frontend({**files, UI: json.dumps(ui)}, SPEC)
    assert len(problems) == 2 and all("FrontendContractError" in p for p in problems)
    log = "\n".join(problems)
    assert classify_error(log) == "frontend"
    assert locate_failing_file(log, files, SPEC) == UI
    assert check_frontend({**files, UI: "{not json"}, SPEC)[0].startswith(f"{UI}:1: FrontendContractError")


def test_a_broken_ui_design_is_found_and_healed():
    class BadDesigner(FakeLLM):
        def complete(self, role, system, user):
            if "web app's look" in system:
                bad = json.loads(user.split("Default (improve on it):\n", 1)[1])
                bad["dashboard"].append({"title": "Ghosts", "entity": "Ghost"})
                return json.dumps(bad), super().complete(role, "Reflector", "File most likely at fault: x\n```python\n```")[1]
            return super().complete(role, system, user)

    llm_mod.set_llm(BadDesigner(spec=WORKFLOW))
    try:
        graph = build_graph()
        state = initial_state("agents", {"codegen_mode": "llm"})
        config = {"configurable": {"thread_id": state["run_id"]}}
        list(graph.stream(state, config, stream_mode="updates"))
        values = graph.get_state(config).values
    finally:
        llm_mod.set_llm(None)
    assert values["status"] == "succeeded", values.get("report")
    assert [b["found_by"] for b in values["bugs"]] == ["frontend check"]
    assert "Ghost" not in values["files"][UI]


def _clinic():
    from agent import blueprints

    return ProjectSpec.model_validate(blueprints.get("clinic")["spec"])


def test_actions_only_apply_in_the_states_they_make_sense_in():
    from agent.frontend import frontend_config

    spec = _clinic()
    invoice = next(e for e in frontend_config(spec)["entities"] if e["name"] == "Invoice")
    when = {a["name"]: a["when"] for a in invoice["actions"]}
    # A transition starts only where "transitions" lets it reach its target; other actions say so themselves.
    assert when["void"] == {"field": "status", "states": ["open"]}
    assert when["pay"] == {"field": "status", "states": ["open"]}  # available_when in the blueprint
    visit = {a["name"]: a for e in frontend_config(spec)["entities"] if e["name"] == "Appointment" for a in e["actions"]}
    assert visit["complete"]["when"] == {"field": "status", "states": ["checked_in"]}  # read from the flow's steps
    assert visit["complete"]["moves_to"] == {"field": "status", "state": "completed"}


def test_available_when_keeps_only_real_states():
    raw = json.loads(json.dumps(_clinic().model_dump()))
    pay = next(a for a in raw["actions"] if a["name"] == "pay")
    pay["available_when"] = {"status": ["open", "imaginary"], "nope": ["x"]}
    spec = ProjectSpec.model_validate(raw)
    assert next(a for a in spec.actions if a.name == "pay").available_when == {"status": ["open"]}


def test_rows_are_named_by_a_name_like_field_or_by_their_date():
    from agent.frontend import default_ui, frontend_config

    spec = _clinic()
    labels = {e["name"]: e["label_field"] for e in frontend_config(spec)["entities"]}
    assert labels["Doctor"] == "full_name"
    assert labels["Appointment"] is None  # the app shows "Appointment #3 · 28 Oct, 3:00 PM"
    views = {name: e["views"] for name, e in default_ui(spec)["entities"].items()}
    assert views["Appointment"] == ["table", "kanban", "calendar"]
    assert views["Patient"] == ["table"]  # a birth date is not an event: no calendar


def test_contract_check_covers_views_charts_and_formats():
    spec = _clinic()
    files = render_project(spec)
    assert check_frontend(files, spec) == []
    ui = json.loads(files[UI])
    ui["entities"]["Doctor"]["views"] = ["table", "kanban"]  # doctors have no workflow
    ui["entities"]["Doctor"]["label_field"] = "nickname"
    ui["dashboard"].append({"title": "Bad", "entity": "Invoice", "chart": "donut"})  # a donut needs group_by
    ui["dashboard"].append({"title": "Worse", "entity": "Invoice", "over_time": "total", "chart": "line"})
    ui["formats"] = {"Invoice.total": "currency", "Invoice.nothing": "percent"}
    problems = check_frontend({**files, UI: json.dumps(ui)}, spec)
    text = "\n".join(problems)
    assert len(problems) == 5, text
    for part in ("kanban", "label_field", "without group_by", "not a date", "formats.Invoice.nothing"):
        assert part in text


def test_actions_say_which_status_they_lead_to():
    """The app offers "Cancel booking" and not a second, plain "cancelled" button that would skip its rules."""
    spec = ProjectSpec.model_validate({
        "project_name": "gym", "auth": True, "entities": [{"name": "Booking", "fields": [
            {"name": "status", "choices": ["confirmed", "attended", "cancelled", "paid"],
             "transitions": {"confirmed": ["attended", "cancelled", "paid"]}}]}],
        "actions": [
            {"name": "cancel_booking", "entity": "Booking", "path": "/{item_id}/cancel", "description": "Frees the seat"},
            {"name": "mark_attended", "entity": "Booking", "path": "/{item_id}/attend", "kind": "transition",
             "field": "status", "target": "attended", "description": "x"},
            {"name": "pay", "entity": "Booking", "path": "/{item_id}/pay", "description": "x"},
            {"name": "send_reminder", "entity": "Booking", "path": "/{item_id}/remind", "description": "x"},
        ]})
    actions = {a["name"]: a["moves_to"] for a in frontend_config(spec)["entities"][0]["actions"]}
    assert actions == {"cancel_booking": {"field": "status", "state": "cancelled"},
                       "mark_attended": {"field": "status", "state": "attended"},
                       "pay": {"field": "status", "state": "paid"}, "send_reminder": None}
