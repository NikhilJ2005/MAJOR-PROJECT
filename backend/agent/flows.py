"""Flows: verified actions that change several rows together, described as data in the design.

Booking a class checks the seats, takes one, uses a credit and creates the booking: all of it or nothing.
A flow is a list of steps (state.FlowStep) that app/actions.py runs in one transaction. No code is written
for it, so it needs no repairs. This module checks that a flow fits its design and answers what the rest of
the generator needs to know about it.

Paths and values in steps:
  on       "" this row; "book_id" the row that link points at; "order_id.customer_id" further on;
           "input.member_id" the row picked in the input; "new" the row the last create step made
  value    a literal, or "=" and a path: "=quantity", "=book_id.price", "=input.amount", "=user.id", "=now",
           "=this.id" (the row the action was called on, inside each), "=today+14" (days), "=now+4" (hours),
           "=price*input.quantity"
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .state import ActionSpec, EntitySpec, FlowStep, ProjectSpec

VALUE = re.compile(r"^=([\w.]+)(?:([*+-])([\w.]+))?$")
AUTOMATIC = {"id", "owner_id", "created_at"}


def flow_problems(a: ActionSpec, ent: EntitySpec, entities: dict[str, EntitySpec]) -> list[str]:
    """Why this flow cannot run on this design (empty: it can)."""
    inputs = {f.name: f for f in a.inputs}
    problems: list[str] = [] if a.steps and a.on_item and a.method == "POST" else ["a flow needs steps and acts on one row"]

    def fields(e: EntitySpec) -> dict[str, Any]:
        return {f.name: f for f in e.fields}

    def walk(path: str, base: EntitySpec, new: EntitySpec | None) -> EntitySpec | None:
        parts, here = path.split(".") if path else [], base
        if parts and parts[0] in ("input", "new", "this"):
            head = parts.pop(0)
            if head == "input":
                name = parts.pop(0) if parts else ""
                here = entities.get(inputs[name].references or "") if name in inputs else None
            else:
                here = new if head == "new" else ent
        for part in parts:
            link = fields(here).get(part) if here else None
            here = entities.get(link.references or "") if link else None
        if here is None:
            problems.append(f"{a.name}: path {path!r} leads nowhere")
        return here

    def operand(text: str, base: EntitySpec, new: EntitySpec | None) -> None:
        if re.fullmatch(r"\d+(\.\d+)?", text) or text in ("today", "now", "user.id"):
            return
        if text.startswith("input.") and text.count(".") == 1:
            if text[6:] not in inputs:
                problems.append(f"{a.name}: {text} is not an input")
            return
        path, _, name = text.rpartition(".")
        here = walk(path, base, new) if path else base
        if here is not None and name not in fields(here) and name not in AUTOMATIC:
            problems.append(f"{a.name}: {here.name} has no field {name}")

    def value(v: Any, base: EntitySpec, new: EntitySpec | None) -> None:
        if isinstance(v, str) and v.startswith("="):
            m = VALUE.match(v)
            if not m:
                problems.append(f"{a.name}: cannot read value {v!r}")
                return
            operand(m[1], base, new)
            if m[3]:
                operand(m[3], base, new)

    def check(steps: list[FlowStep], base: EntitySpec, new: EntitySpec | None) -> None:
        for s in steps:
            rows = [walk(path, base, new) for path in s.on.split("|")]  # "own" may name several
            here = rows[0]
            if here is None or None in rows:
                continue
            value(s.value, base, new)
            for v in (*s.where.values(), *s.values.values()):
                value(v, base, new)
            if s.do in ("check", "if", "set", "adjust"):
                f = fields(here).get(s.field)
                if f is None and not (s.do in ("check", "if") and s.field in AUTOMATIC):
                    problems.append(f"{a.name}: {here.name} has no field {s.field!r}")
                elif f is not None and s.do == "adjust" and not f.is_number:
                    problems.append(f"{a.name}: {s.field} is not a number")
                elif f is not None and f.choices and s.do != "adjust":
                    wanted = s.value if isinstance(s.value, list) else [s.value]
                    if any(isinstance(w, str) and not w.startswith("=") and w not in f.choices for w in wanted):
                        problems.append(f"{a.name}: {s.value} is not a value of {here.name}.{s.field}")
            if s.do in ("count", "create", "each"):
                target = entities.get(s.entity)
                if target is None:
                    problems.append(f"{a.name}: unknown table {s.entity!r}")
                    continue
                known = set(fields(target)) | AUTOMATIC
                problems.extend(f"{a.name}: {target.name} has no field {n}" for n in (*s.where, *s.values) if n not in known)
                if s.do == "create":
                    problems.extend(f"{a.name}: creating {target.name} needs {f.name}" for f in target.fields
                                    if f.required and f.name not in s.values and not (f.choices and f.transitions))
                    new = target
                if s.do == "each":
                    check(s.steps, target, new)
            if s.do == "if":
                check(s.steps, base, new)
                check(s.otherwise, base, new)

    check(a.steps, ent, None)
    return problems


def flow_target(a: ActionSpec, ent: EntitySpec) -> dict[str, str] | None:
    """The status a flow gives its own row, for the app's buttons and progress."""
    machine = next((f for f in ent.fields if f.choices and f.transitions), None)
    for s in a.steps if a.kind == "flow" and machine else []:
        if s.do == "set" and not s.on and s.field == machine.name and isinstance(s.value, str) and not s.value.startswith("="):
            return {"field": machine.name, "state": s.value}
    return None


def governed(spec: ProjectSpec, e: EntitySpec) -> dict[str, dict[str, str]]:
    """Statuses that only an action may set, because it also moves money or seats, or only some roles may do
    it: field -> state -> the action's path. A plain PATCH to them is refused."""
    out: dict[str, dict[str, str]] = {}
    for a in spec.actions_for(e):
        target = flow_target(a, e)
        if a.kind == "transition" and (a.roles or a.admin_only) and a.field and a.target:
            target = {"field": a.field, "state": a.target}
        if target:
            out.setdefault(target["field"], {}).setdefault(target["state"], f"/{e.table}{a.path}")
    return out


def forget_steps(spec: ProjectSpec) -> ProjectSpec:
    """The design as the Architect sees it: a flow is an ordinary action with rules."""
    actions = [a.model_copy(update={"kind": "custom", "steps": []}) if a.kind == "flow" else a for a in spec.actions]
    return spec.model_copy(update={"actions": actions})


def restore_steps(raw: dict[str, Any], base: ProjectSpec | None) -> None:
    """After an edit: actions that are still there keep their verified steps. Any other flow becomes a custom
    action, which the Code Generator writes and the rule tests check."""
    before = {(a.entity, a.name): a for a in base.actions if a.kind == "flow"} if base else {}
    for a in raw["actions"]:
        old = before.get((a["entity"], a["name"]))
        same = old is not None and a["rules"] == old.rules and [i["name"] for i in a["inputs"]] == [i.name for i in old.inputs]
        if same and a["path"] == old.path:
            a.update(old.model_dump(include={"kind", "steps", "inputs", "locks", "available_when"}), roles=a["roles"])
        elif a["kind"] == "flow":
            a.update(kind="custom", steps=[])
