"""Requirements: the Architect's numbered list, and the check that the design covers all of it."""

from __future__ import annotations

from .codegen import staff_roles
from .state import ProjectSpec, Requirement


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


def requirements_text(requirements: list[Requirement] | list[dict]) -> str:
    """The list as plain text for prompts and the README: `R1 (rule): ...`."""
    rows = [Requirement.model_validate(r) for r in requirements]
    return "\n".join(f"{r.id} ({r.kind}): {r.text}" for r in rows) or "(none: build exactly what the description says)"
