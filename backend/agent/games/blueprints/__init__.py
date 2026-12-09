"""Built-in game designs: verified, fully playable, and the Architect's worked examples for games."""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
KEYWORDS = {
    "blockfield": ["block", "blocks", "voxel", "minecraft", "build", "mine", "sandbox", "craft", "3d", "world", "tower"],
    "sky_islands": ["island", "islands", "sea", "ocean", "fly", "crystal", "explore", "archipelago"],
    "neon_hopper": ["platformer", "jump", "jumping", "levels", "mario", "run", "platform", "side"],
    "orbit_defender": ["shooter", "shoot", "space", "asteroid", "asteroids", "alien", "aliens", "ship", "laser"],
    "snack_snake": ["snake", "tail", "grow", "eat", "food", "collect", "collector"],
}


@cache
def all_blueprints() -> list[dict[str, Any]]:
    return [json.loads(p.read_text()) for p in sorted(HERE.glob("*.json"))]


def get(blueprint_id: str) -> dict[str, Any] | None:
    return next((b for b in all_blueprints() if b["id"] == blueprint_id), None)


def closest(prompt: str) -> dict[str, Any] | None:
    words = set(re.findall(r"[a-z0-9]+", prompt.lower()))
    words |= {w.rstrip("s") for w in words}
    scored = [(sum(k in words for k in KEYWORDS.get(b["id"], [])), b) for b in all_blueprints()]
    score, best = max(scored, key=lambda s: s[0], default=(0, None))
    return best if score >= 1 else (get("blockfield") if "game" in words else None)


def summaries() -> list[dict[str, Any]]:
    out = []
    for b in all_blueprints():
        spec = b["spec"]
        kind = spec["arcade"]["preset"].replace("_", " ") if spec.get("arcade") else "3D block world"
        out.append({"id": b["id"], "title": b["title"], "summary": b["summary"], "prompt": b["prompt"], "kind": kind,
                    "engine": spec["engine"], "goals": len((spec.get("voxel") or spec.get("arcade") or {}).get("goals", []))})
    return out
