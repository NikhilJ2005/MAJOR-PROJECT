"""The generated frontend: a complete React app that talks to the generated backend.

The app itself (templates/frontend/app.js and index.html) is fixed, tested code. What changes per
project is data:

    app/static/config.json  - generated from the design: entities, fields, rules, actions, live updates
    app/static/ui.json      - written by the Code Generator: name, tagline, colours, labels, dashboard

`check_frontend` is the Validator's full-stack contract check: everything the frontend refers to
must exist in the backend's design. A mismatch fails validation and is healed like any other bug.
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from .codegen import filter_fields, search_field
from .flows import flow_target
from .state import ActionSpec, EntitySpec, ProjectSpec, pluralize

CONFIG = "app/static/config.json"
UI = "app/static/ui.json"

Accent = Literal["indigo", "violet", "emerald", "sky", "rose", "amber", "teal", "slate"]


View = Literal["table", "kanban", "calendar"]
Format = Literal["currency", "percent", "duration", "plain"]
StatusColor = Literal["green", "grey", "red", "amber", "blue", "violet"]


class EntityUI(BaseModel):
    label: str = Field(description="Plural name shown in the menu, e.g. 'Orders'")
    icon: str = Field(default="•", description="One emoji")
    description: str = ""
    label_field: str | None = Field(default=None, description="Optional: the field that names a row in lists and "
                                    "dropdowns, e.g. name or title (a str field of this entity)")
    views: list[View] = Field(default_factory=list, description="Optional: table, kanban (needs a status field with "
                              "transitions), calendar (needs a date or datetime field); empty = chosen automatically")


class Card(BaseModel):
    title: str
    entity: str = Field(description="Entity name, e.g. Order")
    group_by: str | None = Field(default=None, description="Optional: a field with choices to count by, e.g. status")
    chart: Literal["number", "bar", "donut", "line"] | None = Field(
        default=None, description="Optional: bar or donut with group_by, line with over_time; number otherwise")
    over_time: str | None = Field(default=None, description="Optional: a date or datetime field to count rows per day")


class UIConfig(BaseModel):
    """How the generated app looks: the only frontend part the AI writes."""

    app_name: str
    tagline: str = ""
    accent: Accent = "indigo"
    entities: dict[str, EntityUI] = Field(default_factory=dict, description="Keyed by entity name")
    dashboard: list[Card] = Field(default_factory=list, description="2-6 summary cards")
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$", description="ISO code money is shown in, e.g. USD, EUR, INR")
    formats: dict[str, Format] = Field(default_factory=dict, description='Optional, keyed "Entity.field": how a number '
                                       "is shown (money fields are found by name: price, total, amount, fee, …)")
    status_colors: dict[str, StatusColor] = Field(default_factory=dict, description="Optional: colour of a status "
                                                  "value, e.g. {overdue: red}; common ones are coloured by meaning")


_ICONS = {"user": "👤", "customer": "👤", "member": "👤", "patient": "🧑", "doctor": "🩺", "order": "🧾",
          "item": "📦", "product": "📦", "task": "✅", "issue": "🐞", "project": "📁",
          "log": "📜", "agent": "🤖", "graph": "🕸️", "workflow": "🔀", "post": "📝", "comment": "💬",
          "book": "📚", "loan": "🔁", "event": "📅", "booking": "🎟️", "ticket": "🎟️", "venue": "🏟️",
          "appointment": "📅", "invoice": "🧾", "payment": "💳", "review": "⭐", "message": "✉️",
          "prescription": "💊", "medicine": "💊", "supplier": "🚚", "wallet": "👛", "job": "💼", "bid": "🤝",
          "milestone": "🏁", "dispute": "⚖️", "author": "✍️", "sprint": "🏃", "course": "🎓", "lesson": "📖",
          "room": "🚪", "hotel": "🏨", "employee": "🧑‍💼", "shift": "🕒", "vehicle": "🚗", "trip": "🧭",
          "recipe": "🍲", "team": "👥", "instructor": "🧑‍🏫", "teacher": "🧑‍🏫", "coach": "🧑‍🏫", "trainer": "🧑‍🏫", "student": "🎓",
          "class": "🏋️", "session": "🗓️", "equipment": "🔧", "asset": "🖥️", "department": "🏢", "company": "🏢",
          "contact": "👤", "client": "👤", "lead": "🎯", "deal": "🤝", "reply": "💬", "slot": "🕒", "property": "🏠",
          "category": "🏷️", "tag": "🏷️", "warehouse": "🏬", "shipment": "🚚", "report": "📊", "profile": "👤", "match": "🏆", "player": "🎮", "note": "🗒️", "file": "📄", "account": "🏦",
          "purchase": "💳", "transaction": "💱", "escalation": "🚨", "article": "📰", "quote": "📄", "contract": "✒️",
          "activity": "📞", "movement": "🔄", "reservation": "🔖"}


def _icon(e: EntitySpec) -> str:
    """A fitting emoji from words in the entity name (the Code Generator may choose better ones)."""
    words = [w.lower() for w in re.findall(r"[A-Z][a-z]*", e.name)]
    return next((_ICONS[w] for w in reversed(words) if w in _ICONS), "▪️")


def _label(e: EntitySpec) -> str:
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", e.name)
    head, _, last = words.rpartition(" ")
    plural = pluralize(last.lower())
    return f"{head} {last[0]}{plural[1:]}".strip()


_LABEL_NAMES = ("name", "title", "full_name", "display_name", "subject", "label", "code", "number", "reference", "email", "username")


def label_field(e: EntitySpec) -> str | None:
    """The field that names a row of this entity in lists and dropdowns (None: the app builds a label)."""
    texts = [f for f in e.fields if f.type == "str" and not f.references and not f.choices]
    by_name = {f.name: f for f in texts}
    for name in _LABEL_NAMES:
        if name in by_name:
            return name
    hit = next((f for f in texts if f.name.endswith(("_name", "_title", "_code", "_number"))), None)
    hit = hit or next((f for f in texts if f.unique), None)
    if hit is None and _when_field(e) is None:  # rows with a date read better as "Appointment #3 · 28 Oct"
        hit = texts[0] if texts else None
    return hit.name if hit else None


def action_when(a: ActionSpec, e: EntitySpec) -> dict[str, Any] | None:
    """The row states an action applies in, so the app shows its button only there (None: always).

    A transition can only start from a state that may move to its target; other actions say so themselves
    (ActionSpec.available_when). The server still refuses the call in any other state.
    """
    if "{item_id}" not in a.path:
        return None
    if a.kind == "transition" and a.field and a.target:
        field = next((f for f in e.fields if f.name == a.field), None)
        if field and field.choices:
            states = ([s for s, targets in field.transitions.items() if a.target in targets] if field.transitions
                      else [c for c in field.choices if c != a.target])
            return {"field": a.field, "states": states}
    target = flow_target(a, e)
    if target and not a.available_when:
        machine = _machine(e)
        return {"field": machine.name, "states": [s for s, nexts in machine.transitions.items() if target["state"] in nexts]}
    if a.available_when:
        name, states = next(iter(a.available_when.items()))
        return {"field": name, "states": states}
    return None


_SHORT = {"pay": "paid", "send": "sent", "hold": "held", "check in": "checked_in", "check out": "checked_out"}


def moves_to(a: ActionSpec, e: EntitySpec) -> dict[str, str] | None:
    """The status an action leads to. The app then offers the action instead of changing the status directly,
    so the action's rules (free the seat, put the stock back) always apply.

    A transition says it itself. For custom actions it is read from the names: cancel_booking and cancelled.
    """
    if a.kind == "transition" and a.field and a.target:
        return {"field": a.field, "state": a.target}
    if a.kind == "flow":
        return flow_target(a, e)
    machine = _machine(e)
    if machine is None or a.kind != "custom" or "{item_id}" not in a.path:
        return None
    name = a.name.replace("_", " ")
    for state in machine.choices:
        start = state[:5] if len(state) > 5 else state[:4]
        if any(w.startswith(start[:len(w)]) and len(w) >= 4 for w in name.split()) or any(
                short in name and state == long for short, long in _SHORT.items()):
            return {"field": machine.name, "state": state}
    return None


def hidden_from(spec: ProjectSpec, e: EntitySpec) -> list[str]:
    """Staff roles for whom a private table is always empty (invoices, for a doctor): the app leaves it out."""
    from .codegen import staff_roles

    if not e.owned or not e.write_roles:
        return []
    sees = set(staff_roles(spec, e)) | set(e.write_roles)
    return [r.name for r in spec.roles if not r.self_signup and r.name not in sees]


def frontend_config(spec: ProjectSpec) -> dict[str, Any]:
    """Everything the frontend needs to know about the backend, derived from the design."""
    entities = []
    for e in spec.entities:
        entities.append({
            "name": e.name,
            "table": e.table,
            "access": e.write_access,
            "roles": e.write_roles,
            "hidden_from": hidden_from(spec, e),
            "realtime": e.realtime,
            "search": search_field(e),
            "filters": [f.name for f in filter_fields(e)],
            "label_field": label_field(e),
            "fields": [f.model_dump(include={"name", "type", "required", "unique", "references", "choices",
                                              "min", "max", "transitions"}) for f in e.fields],
            "actions": [{**a.model_dump(include={"name", "method", "path", "description", "admin_only", "roles", "kind",
                                                  "field", "target", "direction"}),
                         "moves_to": moves_to(a, e),
                         "when": action_when(a, e),
                         "inputs": [f.model_dump(include={"name", "type", "required", "references", "choices", "min", "max"})
                                    for f in a.inputs]}
                        for a in spec.actions_for(e)],
        })
    return {"project": spec.project_name, "description": spec.description, "auth": spec.auth, "entities": entities,
            "roles": [r.model_dump(include={"name", "self_signup"}) for r in spec.roles], "features": spec.features}


def _machine(e: EntitySpec) -> Any:
    return next((f for f in e.fields if f.choices and f.transitions), None)


_NOT_EVENTS = ("birth", "dob", "born", "created", "updated")
_EVENT_WORDS = ("start", "scheduled", "due", "date", "_at", "time", "day", "deadline", "when")


def _when_field(e: EntitySpec) -> Any:
    """The date a row happens on (an appointment's start, an invoice's due date), for calendars and trends.

    Birth dates and bookkeeping timestamps are not events, so they never make a calendar.
    """
    dated = [f for f in e.fields if f.type in ("date", "datetime") and not any(w in f.name for w in _NOT_EVENTS)]
    return next((f for f in dated if any(w in f.name for w in _EVENT_WORDS)), dated[0] if dated else None)


def default_views(e: EntitySpec) -> list[str]:
    """Table always; a kanban board for a status workflow; a calendar for anything with a date."""
    return ["table"] + (["kanban"] if _machine(e) else []) + (["calendar"] if _when_field(e) else [])


def default_ui(spec: ProjectSpec) -> dict[str, Any]:
    """A sensible look without any AI: used by template mode and as the repair fallback."""
    cards: list[dict[str, Any]] = [{"title": f"Total {_label(e).lower()}", "entity": e.name, "chart": "number"}
                                   for e in sorted(spec.entities, key=lambda e: _machine(e) is None)[:3]]
    for e in spec.entities:
        status = next((f for f in e.fields if f.choices), None)
        if status:
            cards.append({"title": f"{_label(e)} by {status.name}", "entity": e.name, "group_by": status.name,
                          "chart": "donut"})
            break
    for e in spec.entities:
        when = _when_field(e)
        if when:
            cards.append({"title": f"{_label(e)} over time", "entity": e.name, "over_time": when.name, "chart": "line"})
            break
    ui = UIConfig(
        app_name=spec.project_name.replace("_", " ").title(),
        tagline=spec.description,
        entities={e.name: EntityUI(label=_label(e), icon=_icon(e), views=default_views(e)) for e in spec.entities},
        dashboard=cards,
    )
    return ui.model_dump()


def frontend_files(spec: ProjectSpec) -> dict[str, str]:
    return {
        CONFIG: json.dumps(frontend_config(spec), indent=1) + "\n",
        UI: json.dumps(default_ui(spec), indent=1) + "\n",
    }


def check_frontend(files: dict[str, str], spec: ProjectSpec) -> list[str]:
    """Problems that would break the generated frontend (empty list = frontend and backend agree)."""
    if UI not in files:
        return []  # projects from before the frontend existed
    problems: list[str] = []
    if files.get(CONFIG, "").strip() != json.dumps(frontend_config(spec), indent=1):
        problems.append(f"{CONFIG}:1: FrontendContractError config.json does not match the backend design")
    try:
        ui = UIConfig.model_validate(json.loads(files[UI]))
    except (ValueError, ValidationError) as exc:
        first = str(exc).splitlines()[0][:200]
        return problems + [f"{UI}:1: FrontendContractError ui.json is not valid: {first}"]
    entities = {e.name: e for e in spec.entities}
    bad = f"{UI}:1: FrontendContractError"
    for name, look in ui.entities.items():
        entity = entities.get(name)
        if entity is None:
            problems.append(f"{bad} entities.{name} is not an entity of the backend")
            continue
        fields = {f.name: f for f in entity.fields}
        if look.label_field and (look.label_field not in fields or fields[look.label_field].references):
            problems.append(f"{bad} entities.{name}.label_field {look.label_field} is not a field of {name}")
        if "kanban" in look.views and not _machine(entity):
            problems.append(f"{bad} entities.{name} has a kanban view but no status field with transitions")
        if "calendar" in look.views and not _when_field(entity):
            problems.append(f"{bad} entities.{name} has a calendar view but no date or datetime field")
    for card in ui.dashboard:
        entity = entities.get(card.entity)
        if entity is None:
            problems.append(f"{bad} dashboard card '{card.title}' uses unknown entity {card.entity}")
            continue
        fields = {f.name: f for f in entity.fields}
        if card.group_by:
            field = fields.get(card.group_by)
            if field is None or not field.choices:
                problems.append(f"{bad} dashboard card '{card.title}' groups by "
                                f"{card.entity}.{card.group_by}, which is not a field with choices")
        if card.over_time and (card.over_time not in fields or fields[card.over_time].type not in ("date", "datetime")):
            problems.append(f"{bad} dashboard card '{card.title}' counts over {card.entity}.{card.over_time}, "
                            "which is not a date or datetime field")
        if card.chart in ("bar", "donut") and not card.group_by:
            problems.append(f"{bad} dashboard card '{card.title}' is a {card.chart} chart without group_by")
        if card.chart == "line" and not card.over_time:
            problems.append(f"{bad} dashboard card '{card.title}' is a line chart without over_time")
    for key in ui.formats:
        name, _, field = key.partition(".")
        if name not in entities or field not in {f.name for f in entities[name].fields}:
            problems.append(f"{bad} formats.{key} is not Entity.field of the backend")
    return problems
