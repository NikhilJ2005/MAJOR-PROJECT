"""Built-in blueprints: verified designs of complete products (clinic, library, inventory, project tracker,
escrow marketplace, helpdesk, CRM, class booking).

Every action in them is a verified pattern or flow (agent/flows.py), so a blueprint builds with no AI-written
code and passes every gate the first time. Each brings tests of its own business rules (tests/<id>.py). They
are also the Architect's worked examples: the closest one goes into its prompt, so designs of similar apps come
out complete and consistent.
"""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent


@cache
def all_blueprints() -> list[dict[str, Any]]:
    return [json.loads(p.read_text()) for p in sorted(HERE.glob("*.json"))]


def get(blueprint_id: str) -> dict[str, Any] | None:
    return next((b for b in all_blueprints() if b["id"] == blueprint_id), None)


def rule_tests(spec: Any, blueprint_id: str | None) -> dict[str, str]:
    """The business-rule tests of a ready-made design, while its tables and actions are as designed."""
    bp = get(blueprint_id) if blueprint_id else None
    path = HERE / "tests" / f"{blueprint_id}.py"
    if bp is None or not path.exists():
        return {}
    from ..state import ProjectSpec

    def shape(s: Any) -> list[Any]:
        return [[e.model_dump(exclude={"sample_rows", "requirement_ids"}) for e in s.entities],
                [a.model_dump(exclude={"requirement_ids"}) for a in s.actions], s.roles]

    return {"tests/test_rules.py": path.read_text()} if shape(ProjectSpec.model_validate(bp["spec"])) == shape(spec) else {}


def closest(prompt: str) -> dict[str, Any] | None:
    """The blueprint whose keywords the prompt mentions most (None when none fits)."""
    words = set(re.findall(r"[a-z]+", prompt.lower()))
    words |= {w.rstrip("s") for w in words}
    scored = [(sum(k in words for k in b["keywords"]), b) for b in all_blueprints()]
    score, best = max(scored, key=lambda s: s[0], default=(0, None))
    return best if score >= 1 else None


def example_text(prompt: str) -> str:
    """A worked example for the Architect: the closest blueprint's design, compact."""
    bp = closest(prompt)
    if bp is None:
        return ""
    spec = json.loads(json.dumps(bp["spec"]))
    for e in spec["entities"]:
        e["sample_rows"] = e.get("sample_rows", [])[:2]  # two rows show the format; the design matters
    for a in spec.get("actions", []):  # a flow is shown as what it is to the Architect: an action with rules
        if a.get("kind") == "flow":
            a["kind"] = "custom"
            a.pop("steps", None)
    return json.dumps(spec, separators=(",", ":"))


def summaries() -> list[dict[str, Any]]:
    return [_summary(b) for b in all_blueprints()]


def _summary(b: dict[str, Any]) -> dict[str, Any]:
    return {k: b[k] for k in ("id", "title", "icon", "summary", "prompt", "highlights")} | {
        "roles": [r["name"] for r in b["spec"]["roles"]], "entities": len(b["spec"]["entities"]),
        "actions": len(b["spec"]["actions"])}


def detail(blueprint_id: str) -> dict[str, Any] | None:
    """One ready-made app with its design (without demo rows and flow steps) and the names of its rule tests."""
    b = get(blueprint_id)
    if b is None:
        return None
    from ..state import ProjectSpec

    spec = ProjectSpec.model_validate(b["spec"]).model_dump(
        exclude={"entities": {"__all__": {"sample_rows"}}, "actions": {"__all__": {"steps"}}})
    tests = re.findall(r"^def test_(\w+)", (HERE / "tests" / f"{blueprint_id}.py").read_text(), re.MULTILINE)
    return {**_summary(b), "spec": spec, "rule_tests": [t.replace("_", " ") for t in tests]}
