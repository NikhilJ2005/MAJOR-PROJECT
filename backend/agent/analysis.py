"""Requirements: the Architect's numbered list, and the check that the design covers all of it."""

from __future__ import annotations

import re

from .codegen import staff_roles
from .state import EntitySpec, ProjectSpec, Requirement


def check_coverage(spec: ProjectSpec) -> list[str]:
    """Requirement ids that no entity or action claims to cover (empty list = fully covered)."""
    covered = {rid for e in spec.entities for rid in e.requirement_ids}
    covered |= {rid for a in spec.actions for rid in a.requirement_ids}
    return [r.id for r in spec.requirements if r.id not in covered]


def hidden_from_users(spec: ProjectSpec) -> list[str]:
    """What a role must link to but can never see: visitors who order tickets for events that are private to their
    organisers. Every test passes on such an app, and nobody can use it."""
    if not spec.auth or not spec.roles:
        return []
    every = {r.name for r in spec.roles}
    problems = []
    for e in spec.entities:
        managers = set(e.write_roles)
        if not e.owned or not managers:
            continue  # visible, or everybody has rows of their own
        viewers = managers | set(staff_roles(spec, e))
        for child in spec.entities:
            if child.name == e.name or child.write_access == "admin" or not any(f.references == e.name for f in child.fields):
                continue
            creators = set(child.write_roles) or every
            if blind := sorted(creators - viewers):
                problems.append(f"- {', '.join(blind)} can create a {child.name}, which belongs to a {e.name}, but {e.name} is "
                                f'"owner" with write_roles {sorted(managers)}: {", ".join(blind)} never see any {e.name}.')
    return problems


def access_problems(spec: ProjectSpec) -> list[str]:
    """Who sees too little, and who sees too much."""
    return hidden_from_users(spec) + shown_to_everybody(spec)


# What one person orders, books or pays for is theirs, also when the description does not say so.
_PERSONAL = re.compile(r"(^|_)(order|purchase|booking|reservation|appointment|invoice|payment|receipt|enrolment|enrollment|registration|"
                       r"application|prescription|subscription)$")
_PART = re.compile(r"(^|_)(item|line|ticket|pass|voucher|extra)$")


def shown_to_everybody(spec: ProjectSpec) -> list[str]:
    """Personal records that every user can read: the orders and ticket codes of all customers. The tests pass on
    such an app as well, because nobody wrote down that they are private."""
    signup = {r.name for r in spec.roles if r.self_signup}
    if not spec.auth or not signup:
        return []

    def customers_make(e: EntitySpec) -> bool:
        makers = set(e.write_roles) | {r for a in spec.actions_for(e) if not a.on_item for r in a.roles}
        return not e.write_roles or bool(makers & signup)

    personal = {e.name for e in spec.entities if e.owned or _PERSONAL.search(e.module)}
    problems = []
    for e in spec.entities:
        part = _PART.search(e.module) and any(f.references in personal and f.required for f in e.fields)
        if e.write_access == "any_user" and (_PERSONAL.search(e.module) or part) and customers_make(e):
            problems.append(f'- {e.name} is "any_user", so every {" and ".join(sorted(signup))} reads the {e.table.replace("_", " ")} '
                            'of everybody else. Make it "owner", and let the staff who need it see it through an action or write_roles.')
    return problems


def requirements_text(requirements: list[Requirement] | list[dict]) -> str:
    """The list as plain text for prompts and the README: `R1 (rule): ...`."""
    rows = [Requirement.model_validate(r) for r in requirements]
    return "\n".join(f"{r.id} ({r.kind}): {r.text}" for r in rows) or "(none: build exactly what the description says)"
