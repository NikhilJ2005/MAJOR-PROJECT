"""The 8 agents, for a game. agent/nodes.py hands a run here when its kind is "game" (stack "game").

Same graph, same timeline, same healing rules as a web app:
    Architect       the game's design (GameSpec): engine, world or levels, things, goals, rules
    Planner         the verified engine + game.json + a stub rules.js: already a playable draft
    Code Generator  rules.js, the game's own twists (the only code the AI writes)
    Validator       static checks, then the game is played in a headless browser (browsercheck)
    Error Classifier / Reflector   repair rules.js or game.json; the engine is never changed
    Packager        a zip with the game, its README, a Dockerfile and tests/game.spec.js
    Circuit Breaker stops when repairs stop helping
"""

from __future__ import annotations

import json
import re
from typing import Any

from langgraph.types import interrupt

from ..bughunt import update_bugs
from ..config import settings
from ..healing import best_index, history_entry, regressed, repair_rung, should_continue
from ..ledger import (
    LiveText,
    diff,
    entry,
    ledger_markdown,
    live_writer,
    model_names,
    progress,
    write_artifact,
)
from ..llm import FastLLM, LLMError, Usage, ask, budget_left, get_llm, structured
from . import prompts
from .browsercheck import TEST_FILE, play, playwright_tests
from .check import check_rules
from .render import CONFIG, RULES, render_game, stub_rules, vendor_files
from .spec import GameSpec

HEAL_LIMIT = 6  # a game has two repairable files: a short ladder is enough


def is_game(state: dict[str, Any]) -> bool:
    opts = state.get("options") or {}
    return opts.get("stack") == "game" or opts.get("kind") == "game" or (state.get("spec") or {}).get("kind") == "game"


def _opts(state: dict[str, Any]) -> dict[str, Any]:
    return dict(state.get("options") or {})


def _spec(state: dict[str, Any]) -> GameSpec:
    return GameSpec.model_validate(state["spec"])


def _llm(state: dict[str, Any]) -> Any:
    llm = get_llm()
    return FastLLM(llm) if llm is not None and _opts(state).get("fast") else llm


def _rules_text(spec: GameSpec) -> str:
    return "\n".join(f"- {r}" for r in spec.rules) or "(none)"


# --------------------------------------------------------------------------- Architect


def parse_spec(state: dict[str, Any]) -> dict[str, Any]:
    if state.get("spec") and not state.get("design_feedback"):
        spec = _spec(state)  # a blueprint, or "keep fixing"
        return {"spec": spec.model_dump(), "status": "spec_ready", "rule_tests_wanted": False,
                "ledger": [entry("architect", f"used the provided game design ({spec.engine})", "design supplied with the request")]}
    llm = _llm(state)
    if llm is None:
        raise LLMError("no LLM API key is set and no game design was provided")
    base = state.get("spec") if state.get("design_feedback") else state.get("base_spec")
    request = state.get("design_feedback") or state["prompt"]
    if base and base.get("kind") == "game":
        user = prompts.GAME_EDIT_USER.format(spec=json.dumps(base, indent=1), prompt=request)
        progress("parse_spec", "Changing the game's design as you asked…")
    else:
        user = prompts.GAME_USER.format(prompt=request) + _example(request)
        progress("parse_spec", "Designing the game: engine, world, goals and rules…")
    live = LiveText(live_writer(), "architect", "Game design (JSON)")
    spec, usage = structured(llm, "strong", prompts.GAME_SYSTEM, user, GameSpec,
                             effort="low" if _opts(state).get("fast") else settings.architect_effort, stream=live)
    live.done()
    what = (f"designed a {spec.arcade.preset.replace('_', ' ')}" if spec.arcade else "designed a 3D block world")
    ledger = [entry("architect", f"{what}: {spec.title}", f"{len(spec.goals)} goal(s), {len(spec.rules)} rule(s)",
                    model=model_names(usage), tokens=usage.total_tokens)]
    return {"spec": spec.model_dump(), "design_feedback": None, "status": "spec_ready", "usage": usage.as_state(),
            "ledger": ledger, "rule_tests_wanted": False}


def _example(prompt: str) -> str:
    """The closest game blueprint as a worked example (voxel or arcade), compact."""
    from . import blueprints

    bp = blueprints.closest(prompt)
    if not bp:
        return ""
    return "\n\nA worked example of a complete design (follow its shape, not its content):\n" + json.dumps(bp["spec"], separators=(",", ":"))


# --------------------------------------------------------------------------- Planner


def plan(state: dict[str, Any]) -> dict[str, Any]:
    reviewed: list[dict[str, Any]] = []
    if _opts(state).get("review_design"):
        decision = interrupt({"kind": "design_review"}) or {}
        if decision.get("instruction"):
            return {"design_feedback": decision["instruction"], "status": "spec_ready",
                    "ledger": [entry("planner", "you asked for a design change", decision["instruction"])]}
        if decision.get("spec"):
            state = {**state, "spec": GameSpec.model_validate(decision["spec"]).model_dump()}
            reviewed.append(entry("planner", "you edited and approved the design", "changes made on the design screen"))
        else:
            reviewed.append(entry("planner", "you approved the design", "nothing is built before your approval"))
    spec = _spec(state)
    files = render_game(spec)
    file_plan = [{"path": p, "owner": "engine" if p.startswith("engine/") or p == "index.html" else
                  "rules" if p == RULES else "design" if p == CONFIG else "packaging",
                  "purpose": _PURPOSE.get(p, "the game's engine (verified code)")} for p in files]
    ledger = reviewed + [entry("planner", f"set up the {spec.engine} engine with the design: a playable draft",
                               "verified engine + game.json + stub rules.js; the AI writes only rules.js")]
    return {"file_plan": file_plan, "template_files": files, "spec": spec.model_dump(), "design_feedback": None,
            "plugin_choices": [], "status": "planned", "ledger": ledger}


_PURPOSE = {CONFIG: "the design the engine reads", RULES: "the game's own rules (AI-written)",
            "README.md": "how to play and run it", "Dockerfile": "serve it with nginx", ".dockerignore": "docker build context"}


# --------------------------------------------------------------------------- Code Generator


def _engine_prompt(spec: GameSpec) -> str:
    if spec.engine == "voxel":
        return prompts.RULES_SYSTEM.format(engine_hooks=prompts.VOXEL_HOOKS, engine_api=prompts.VOXEL_API)
    return prompts.RULES_SYSTEM.format(engine_hooks=prompts.ARCADE_HOOKS, engine_api=prompts.ARCADE_API)


def _code(text: str) -> str | None:
    m = re.search(r"```(?:javascript|js|mjs)?\s*\n(.*?)```", text, re.DOTALL)
    body = (m.group(1) if m else text).strip()
    return body + "\n" if "export" in body else None


def write_rules(llm: Any, spec: GameSpec, user: str, live: Any = None) -> tuple[str | None, Usage, list[str]]:
    """One call for rules.js, and one more to fix it when the static checks find problems."""
    system = _engine_prompt(spec)
    text, usage = ask(llm, "cheap", system, user, effort="medium", stream=live)
    code = _code(text)
    problems = check_rules(code) if code else ["rules.js:1: no JavaScript module in the reply"]
    if problems:
        again, more = ask(llm, "cheap", system, f"{user}\n\nYour previous rules.js had problems:\n" + "\n".join(problems)
                          + "\nReturn the corrected whole file.", effort="low")
        usage.add(more)
        fixed = _code(again)
        if fixed:
            code, problems = fixed, check_rules(fixed)
    return code, usage, problems


def generate(state: dict[str, Any]) -> dict[str, Any]:
    spec = _spec(state)
    files = dict(state["template_files"])
    base_rules = (state.get("base_files") or {}).get(RULES)
    if not spec.rules:
        note = "no rules beyond the goals: the stub rules.js is enough"
        if base_rules and not state.get("base_failed"):
            files[RULES] = base_rules
            note = "kept the previous version's rules.js"
        return {"files": files, "status": "generated", "ledger": [entry("code_generator", note, "the engine plays the goals itself")]}
    llm = _llm(state)
    if llm is None or (_opts(state).get("codegen_mode") or settings.codegen_mode) == "template":
        return {"files": files, "status": "generated",
                "ledger": [entry("code_generator", "kept the stub rules.js (no model)", "the goals still work")]}
    progress("generate", f"Writing rules.js: {len(spec.rules)} rule(s)…")
    live = LiveText(live_writer(), "code_generator", RULES)
    user = prompts.RULES_USER.format(spec=spec.model_dump_json(indent=1, exclude={"requirements"}), rules=_rules_text(spec))
    code, usage, problems = write_rules(llm, spec, user, live)
    live.done()
    if code:
        files[RULES] = code
    note = f"wrote rules.js ({len(code.splitlines()) if code else 0} lines)" if code else "could not write rules.js; kept the stub"
    if problems:
        note += f"; {len(problems)} static finding(s) left for the Validator"
    return {"files": files, "status": "generated", "usage": usage.as_state(),
            "ledger": [entry("code_generator", note, _rules_text(spec), files=[RULES], model=model_names(usage),
                             tokens=usage.total_tokens)]}


# --------------------------------------------------------------------------- Validator


def validate(state: dict[str, Any]) -> dict[str, Any]:
    spec = _spec(state)
    files = state["files"]
    progress("validate", "Playing the game in a headless browser and checking it…")
    report = play(files, spec, deadline_s=float(settings.gate_timeout_s) * 2)
    validation = {"ok": report.ok, "gate": report.gate, "log": report.log, "failing_file": report.failing_file,
                  "duration_s": report.duration_s}
    history = [*state.get("heal_history", []), history_entry(validation, files)]
    it = state.get("iteration", 0)
    played = "" if report.browser else " (not played: no browser on this server)"
    action = (f"all checks passed in {report.duration_s:.1f}s{played}" if report.ok
              else f"failed at gate '{report.gate}' after {report.duration_s:.1f}s")
    ledger = [entry("validator", action, "static checks -> boot in Chromium -> behaviour checks from the design", iteration=it)]
    out: dict[str, Any] = {}
    if not report.ok and best_index(history) == len(history) - 1:
        out = {"best_files": dict(files), "best_validation": validation}
    return {**out, "validation": validation, "heal_history": history, "bugs": update_bugs(state.get("bugs", []), validation),
            "review": [], "status": "validated" if report.ok else "validation_failed", "ledger": ledger}


def keep_healing(state: dict[str, Any]) -> tuple[bool, str]:
    limit = min(settings.max_heal_safety, HEAL_LIMIT)
    return should_continue(
        state.get("heal_history", []),
        tokens_used=int((state.get("usage") or {}).get("total_tokens", 0)),
        token_budget=settings.max_tokens_per_run,
        llm_available=get_llm() is not None,
        safety_limit=limit,
        budget_problem=budget_left(state.get("usage")),
    )


def route_after_validate(state: dict[str, Any]) -> str:
    if state["validation"]["ok"]:
        return "package"
    keep_going, _ = keep_healing(state)
    return "classify" if keep_going else "failure_report"


# --------------------------------------------------------------------------- Error Classifier, Reflector


def classify(state: dict[str, Any]) -> dict[str, Any]:
    v = state["validation"]
    path = v.get("failing_file") or RULES
    if path not in (RULES, CONFIG):
        path = RULES
    kind = {"static": "static", "boot": "runtime", "tests": "contract"}.get(v["gate"], "runtime")
    why = {"static": "rules.js uses something the game may not, or the design is invalid",
           "runtime": "the game does not start or throws while running",
           "contract": "the game does not behave as its design says"}[kind]
    return {"error_class": kind, "validation": {**v, "failing_file": path}, "status": "classified",
            "ledger": [entry("error_classifier", f"classified as '{kind}' in {path}", why, files=[path],
                             iteration=state.get("iteration", 0))]}


def reflect(state: dict[str, Any]) -> dict[str, Any]:
    v = state["validation"]
    files = state["files"]
    attempt = state.get("iteration", 0) + 1
    history = state.get("heal_history", [])
    rollback: dict[str, str] = {}
    if regressed(history) and state.get("best_files"):
        rollback = {p: c for p, c in state["best_files"].items() if files.get(p) != c}
        files = {**files, **state["best_files"]}
        v = state.get("best_validation") or v
    path = v.get("failing_file") or RULES
    spec = GameSpec.model_validate(json.loads(files.get(CONFIG))) if CONFIG in files else _spec(state)
    llm = _llm(state)
    rung = repair_rung(history, llm is not None)
    changed: dict[str, str] = {}
    usage = Usage()
    diagnosis = ""
    agent = "reflector"
    try:
        if llm is not None and rung in ("cheap", "strong"):
            agent = f"reflector ({rung})"
            progress("reflect", f"Repairing {path} with the {rung} model…")
            if path == CONFIG:
                fixed, usage = structured(llm, rung, prompts.GAME_SYSTEM,
                                          prompts.DESIGN_REPAIR_USER.format(log=v["log"][-3000:], spec=spec.model_dump_json(indent=1)),
                                          GameSpec, effort="medium")
                fixed.title = spec.title
                changed = _design_files(fixed, files)
                diagnosis = "changed the design so every check can pass"
            else:
                user = prompts.RULES_REPAIR_USER.format(gate=v["gate"], log=v["log"][-3000:], spec=spec.model_dump_json(indent=1),
                                                        rules=files.get(RULES, ""))
                system = _engine_prompt(spec)
                text, usage = ask(llm, rung, system, user, effort="medium" if rung == "strong" else "low")
                code = _code(text)
                if code and code != files.get(RULES):
                    changed = {RULES: code}
                    diagnosis = "rewrote rules.js from the failing checks"
    except LLMError as exc:
        diagnosis = f"LLM repair unavailable ({exc})"
    except ValueError as exc:
        diagnosis = f"the repaired design was not valid ({str(exc).splitlines()[0][:160]})"
    if not changed and rung == "template":
        agent = "template_repair"
        if path == CONFIG:
            changed = _design_files(_drop_failing_goals(spec, v["log"]), files)
            diagnosis = "removed the goals the checks could not reach (the game still plays)"
        elif files.get(RULES) != stub_rules():
            changed = {RULES: stub_rules()}
            diagnosis = "went back to the stub rules.js: the game plays its goals without the custom rules"
    if not changed:
        diagnosis = diagnosis or "no repair candidate found"
    if rollback:
        diagnosis = f"rolled back the previous repair (it made things worse); {diagnosis}"
    out: dict[str, Any] = {
        "files": {**rollback, **changed}, "iteration": attempt,
        "status": "repaired" if changed or rollback else "repair_failed",
        "ledger": [entry(agent, f"attempt {attempt}: patched {', '.join(changed) or 'nothing'}", diagnosis,
                         files=sorted(changed), tokens=usage.total_tokens, iteration=attempt, model=model_names(usage),
                         diff={p: diff(p, files.get(p, ""), body) for p, body in changed.items()})],
    }
    if CONFIG in changed:
        out["spec"] = json.loads(changed[CONFIG])
    if usage.calls:
        out["usage"] = usage.as_state()
    return out


def _design_files(spec: GameSpec, files: dict[str, str]) -> dict[str, str]:
    fresh = render_game(spec, files.get(RULES))
    return {p: fresh[p] for p in (CONFIG, "README.md") if fresh[p] != files.get(p)}


def _drop_failing_goals(spec: GameSpec, log: str) -> GameSpec:
    failing = {int(n) for n in re.findall(rf"FAILED {re.escape(TEST_FILE)}::goal_(\d+)", log)}
    raw = spec.model_dump()
    key = "voxel" if spec.voxel else "arcade"
    raw[key]["goals"] = [g for i, g in enumerate(raw[key]["goals"]) if i not in failing]
    return GameSpec.model_validate(raw)


# --------------------------------------------------------------------------- Packager, Circuit Breaker


def package(state: dict[str, Any]) -> dict[str, Any]:
    spec = _spec(state)
    files = state["files"]
    tests = {TEST_FILE: playwright_tests(spec, files.get(RULES, ""))}
    done = entry("devops_packager", "packaged the game + its browser tests + ledger as zip",
                 "a static site: open it with any web server, or build the Dockerfile", files=sorted(tests),
                 iteration=state.get("iteration", 0))
    final = {**state, "files": {**files, **tests}, "ledger": [*state.get("ledger", []), done]}
    path = write_artifact(final, spec.project_name, {**vendor_files(spec), "VIBESTACK_LEDGER.md": ledger_markdown(final)})
    return {"files": tests, "artifact_path": path, "status": "succeeded", "ledger": [done]}


def failure_report(state: dict[str, Any]) -> dict[str, Any]:
    v = state["validation"]
    _, reason = keep_healing(state)
    report = (f"# The game failed its checks\n\nSelf-healing stopped after {state.get('iteration', 0)} repair attempts: "
              f"**{reason}**.\n\n- Failed gate: `{v['gate']}`\n- Suspected file: `{v.get('failing_file')}`\n\n"
              f"## Last log\n\n```\n{v['log'][-3000:]}\n```\n")
    stop = entry("circuit_breaker", "stopped healing; produced diagnostic report", reason)
    shipped: dict[str, str] = {}
    if regressed(state.get("heal_history", [])) and state.get("best_files"):
        shipped = {p: c for p, c in state["best_files"].items() if state["files"].get(p) != c}
    final = {**state, "files": {**state["files"], **shipped}, "ledger": [*state.get("ledger", []), stop]}
    spec = _spec(state)
    path = write_artifact(final, spec.project_name, {**vendor_files(spec), "VIBESTACK_LEDGER.md": ledger_markdown(final),
                                                     "VIBESTACK_FAILURE.md": report})
    return {"artifact_path": path, "report": report, "stop_reason": reason, "status": "failed", "ledger": [stop],
            **({"files": shipped} if shipped else {})}
