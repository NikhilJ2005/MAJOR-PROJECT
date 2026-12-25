"""Static checks of a game before it is played: the design (game.json) and the AI-written rules.js.

rules.js runs in the player's browser, next to the verified engine. It may only use the `world` the engine
hands it: no network, no storage, no other scripts, no eval. Anything else is a finding here, before any
browser starts.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from pydantic import ValidationError

from .render import CONFIG, RULES
from .spec import GameSpec

HOOKS = {"onStart", "onTick", "onBlockBroken", "onBlockPlaced", "onCollide", "onScore", "onHurt", "onLevel", "isWon", "isLost"}
MAX_RULES_BYTES = 24_000
FORBIDDEN = [
    (r"\bfetch\s*\(", "network access (fetch)"),
    (r"\bXMLHttpRequest\b", "network access (XMLHttpRequest)"),
    (r"\bWebSocket\b|\bEventSource\b|\bsendBeacon\b", "network access"),
    (r"\beval\s*\(", "eval"),
    (r"\bnew\s+Function\b|\bFunction\s*\(", "building code from strings (Function)"),
    (r"\bimport\s*\(", "loading other code (import())"),
    (r"^\s*import\b", "importing other modules"),
    (r"\b(localStorage|sessionStorage|indexedDB)\b", "browser storage (the engine saves the game)"),
    (r"\bdocument\.cookie\b", "cookies"),
    (r"\b(window\.open|window\.top|window\.parent|parent\.|top\.location|postMessage)\b", "reaching outside the game"),
    (r"\b(Worker|SharedWorker|importScripts)\s*\(", "background scripts"),
    (r"\blocation\s*(\.href)?\s*=", "navigating away"),
    (r"\bwindow\.__game\b|\b__game\b", "the test hook"),
]


def check_rules(source: str) -> list[str]:
    """Problems in rules.js as `rules.js:<line>: <problem>` (an empty list = fine)."""
    problems: list[str] = []
    if len(source.encode()) > MAX_RULES_BYTES:
        problems.append(f"{RULES}:1: rules.js is larger than {MAX_RULES_BYTES // 1000} kB; keep the rules short")
    for number, line in enumerate(source.splitlines(), 1):
        code = re.sub(r"'[^']*'|\"[^\"]*\"|`[^`]*`", "''", line)  # strings first: "https://…" is not a comment
        code = re.sub(r"//.*$", "", code)
        for pattern, what in FORBIDDEN:
            if re.search(pattern, code):
                problems.append(f"{RULES}:{number}: StaticCheck {what} is not allowed in rules.js")
    exported = set(re.findall(r"export\s+(?:async\s+)?function\s+(\w+)", source))
    exported |= set(re.findall(r"export\s+const\s+(\w+)\s*=", source))
    for name in sorted(exported - HOOKS):
        if not name.startswith("_"):
            problems.append(f"{RULES}:1: StaticCheck exports {name}, which the engine never calls "
                            f"(hooks: {', '.join(sorted(HOOKS))})")
    problems += syntax_problems(source)
    return problems


def syntax_problems(source: str) -> list[str]:
    """`node --check` when Node is installed (the browser check finds syntax errors anyway)."""
    node = shutil.which("node")
    if not node:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "rules.mjs"
        path.write_text(source)
        try:
            out = subprocess.run([node, "--check", str(path)], check=False, capture_output=True, text=True,
                                 timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            return []
    if out.returncode == 0:
        return []
    line = re.search(r"rules\.mjs:(\d+)", out.stderr)
    message = next((m for m in out.stderr.splitlines() if "Error" in m), out.stderr.strip()[:200])
    return [f"{RULES}:{line.group(1) if line else 1}: SyntaxError {message}"]


def check_config(files: dict[str, str]) -> tuple[GameSpec | None, list[str]]:
    try:
        spec = GameSpec.model_validate(json.loads(files.get(CONFIG, "")))
    except (ValueError, ValidationError) as exc:
        first = str(exc).splitlines()
        return None, [f"{CONFIG}:1: ConfigError {' '.join(first[:3])[:300]}"]
    return spec, []


def static_problems(files: dict[str, str]) -> list[str]:
    _, problems = check_config(files)
    return problems + check_rules(files.get(RULES, ""))
