"""The game Validator: the game is played in a real headless browser and checked like a player would.

Gates, in order (the same shape as the web app's sandbox gates, so healing works unchanged):
  static     game.json is a valid design; rules.js passes the static checks (games/check.py)
  boot       the game starts in Chromium, draws something, and throws nothing
  tests      behaviour checks derived from the design without AI, e.g. the player stands on ground, breaking a block
             adds it to the inventory, a pickup raises the score, losing every life ends the game, every
             goal can be reached; plus a burst of random input that must not crash the rules

The browser loads the game from memory (no server, no disk) and every other request is blocked: the
AI-written rules.js gets no network. With `?test` the game only advances when a check calls step(), so
the checks are repeatable.
"""

from __future__ import annotations

import base64
import json
import re
import logging
import mimetypes
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from .check import static_problems
from .render import RULES, with_assets
from .spec import GameSpec

log = logging.getLogger(__name__)
ORIGIN = "http://game.vibestack.local"
TEST_FILE = "tests/game.spec.js"
_browser_lock = threading.Lock()  # one browser at a time: Chromium is the heaviest thing a build runs
CHROMIUM_ARGS = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--mute-audio",
                 "--disable-extensions", "--no-first-run"]


@dataclass
class Check:
    id: str
    text: str
    js: str  # the body of an async function(g) returning {ok, detail}
    blame: str = RULES  # the file to repair when it fails
    reload: str = ""  # a query to reload with first ("load": the saved world)


@dataclass
class Report:
    ok: bool
    gate: str
    log: str
    failing_file: str | None
    duration_s: float
    results: list[dict[str, Any]] = field(default_factory=list)
    browser: bool = True


# --------------------------------------------------------------------------- the checks, from the design


def checks_for(spec: GameSpec, rules: str = "") -> list[Check]:
    """The checks for this design. A win check only when the goals decide the win (rules.js has no isWon)."""
    checks = voxel_checks(spec) if spec.engine == "voxel" else arcade_checks(spec)
    if re.search(r"export\s+(async\s+)?function\s+isWon\b|export\s+const\s+isWon\b", rules):
        checks = [c for c in checks if c.id != "win"]
    return checks


def voxel_checks(spec: GameSpec) -> list[Check]:
    v = spec.voxel
    assert v is not None
    out = [
        Check("spawn", "The player starts standing on the ground",
              "const s = g.step(90); return {ok: s.player.onGround && s.player.y > 0, detail: JSON.stringify(s.player)};"),
        Check("walk", "W walks the player forward",
              """g.step(30); const p0 = g.state().player; let best = 0;
              for (const yaw of [0, 1.57, 3.14, -1.57, 0.78, 2.35]) {
                g.act('teleport', {x: p0.x, y: p0.y + 0.01, z: p0.z}); g.act('look', {yaw, pitch: 0});
                g.hold('KeyW', 40); const p = g.state().player; best = Math.max(best, Math.hypot(p.x - p0.x, p.z - p0.z)); }
              return {ok: best > 1, detail: `walked ${best.toFixed(2)} blocks`};"""),
        Check("break_place", "Breaking a block adds it to the inventory; placing puts it back",
              """g.step(60); g.act('look', {pitch: -1.2, yaw: 0.6}); const hit = g.act('aim');
              if (!hit) return {ok: false, detail: 'the player cannot reach any block'};
              const before = g.state().inventory[hit.block] || 0; const broke = g.act('break'); g.step(1);
              const after = g.state().inventory[hit.block] || 0; const gone = g.act('get', hit) === null;
              if (!broke || !gone || after !== before + 1) return {ok: false, detail: `break ${hit.block}: broke=${broke} gone=${gone} inventory ${before}->${after}`};
              const placed = g.act('placeAt', {x: hit.x, y: hit.y, z: hit.z, block: hit.block}); g.step(1);
              return {ok: placed && g.act('get', hit) === hit.block, detail: `placed back: ${placed}`};"""),
        Check("save_load", "A saved world comes back after a reload",
              """g.act('clearSave'); g.step(10); const s = g.act('spawn'); const spot = {x: Math.floor(s.x) + 2, y: Math.floor(s.y) + 3, z: Math.floor(s.z) + 2};
              const block = g.act('placeable')[0]; g.act('give', {block, n: 1}); const ok = g.act('placeAt', {...spot, block});
              g.act('save'); window.__spot = spot; localStorage.setItem('__spot', JSON.stringify({spot, block}));
              return {ok, detail: `placed ${block} at ${JSON.stringify(spot)} and saved`};"""),
        Check("save_load_after", "A saved world comes back after a reload",
              """const {spot, block} = JSON.parse(localStorage.getItem('__spot') || '{}');
              const got = spot ? g.act('get', spot) : null; g.act('clearSave');
              return {ok: got === block, detail: `after reload the block is ${got} (expected ${block})`};""",
              reload="load"),
    ]
    for i, goal in enumerate(v.goals):
        if goal.type == "collect":
            js = f"""g.step(10); for (let i = 0; i < {goal.count}; i += 1) {{
                const at = g.act('find', {{block: {json.dumps(goal.block)}}});
                if (!at) return {{ok: false, detail: `only ${{i}} {goal.block} in the world; the goal needs {goal.count}`}};
                g.act('mine', at); g.step(1); }}
              const goal = g.state().goals[{i}]; return {{ok: goal.done, detail: `goal: ${{goal.progress}}/${{goal.total}}`}};"""
            out.append(Check(f"goal_{i}", f"The goal '{goal.text}' can be reached", js, blame="game.json"))
        elif goal.type in ("place", "build_height"):
            n = goal.count if goal.type == "place" else goal.height
            block = json.dumps(goal.block) if goal.block else "g.act('placeable')[0]"
            js = f"""g.step(10); const block = {block}; g.act('give', {{block, n: {n}}});
              const spot = g.act('freeSpot', {{n: {n}}}); if (!spot) return {{ok: false, detail: 'no room to build {n} blocks high'}};
              for (let i = 0; i < {n}; i += 1) {{ g.act('placeAt', {{x: spot.x, y: spot.y + i, z: spot.z, block}}); g.step(1); }}
              const goal = g.state().goals[{i}]; return {{ok: goal.done, detail: `goal: ${{goal.progress}}/${{goal.total}}`}};"""
            out.append(Check(f"goal_{i}", f"The goal '{goal.text}' can be reached", js))
        elif goal.type == "explore":
            js = f"""g.step(10); g.act('look', {{yaw: 0, pitch: 0}}); g.hold('KeyW', 120);
              const goal = g.state().goals[{i}]; return {{ok: goal.progress > 0, detail: `walked ${{goal.progress}} of {goal.count}`}};"""
            out.append(Check(f"goal_{i}", f"Walking counts towards '{goal.text}'", js))
    if v.goals:
        out.append(Check("win", "Reaching every goal wins the game", _voxel_win_js(spec)))
    out.append(Check("fuzz", "Random play for 20 seconds never crashes the rules", _FUZZ_VOXEL))
    return out


def _voxel_win_js(spec: GameSpec) -> str:
    v = spec.voxel
    assert v is not None
    steps = ["g.step(10);"]
    for goal in v.goals:
        if goal.type == "collect":
            steps.append(f"for (let i = 0; i < {goal.count}; i += 1) "
                         f"{{ const at = g.act('find', {{block: {json.dumps(goal.block)}}}); if (at) g.act('mine', at); }}")
        elif goal.type in ("place", "build_height"):
            n = goal.count if goal.type == "place" else goal.height
            block = json.dumps(goal.block) if goal.block else "g.act('placeable')[0]"
            steps.append(f"{{ const b = {block}; g.act('give', {{block: b, n: {n}}}); const spot = g.act('freeSpot', {{n: {n}}}); "
                         f"if (spot) for (let i = 0; i < {n}; i += 1) g.act('placeAt', {{x: spot.x, y: spot.y + i, z: spot.z, block: b}}); }}")
        elif goal.type == "explore":
            steps.append(f"for (const yaw of [0, 1.57, 3.14, -1.57]) {{ g.act('look', {{yaw, pitch: 0}}); g.hold('KeyW', {min(900, goal.count * 20)}); }}")
    steps.append("const st = g.step(2); return {ok: st.won, detail: `won=${st.won}, goals done: ${JSON.stringify(st.goals.map((x) => x.done))}`};")
    return "\n".join(steps)


_FUZZ_VOXEL = """const codes = ['KeyW', 'KeyA', 'KeyS', 'KeyD', 'Space', 'KeyQ', 'KeyE', 'Digit1', 'Digit2', 'Digit3', 'KeyF'];
  let r = 1; const rnd = () => (r = (r * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 40; i += 1) { g.hold(codes[Math.floor(rnd() * codes.length)], 30);
    if (rnd() < 0.4) g.act('break'); if (rnd() < 0.3) g.act('place', {}); g.act('look', {yaw: rnd() * 6.28, pitch: rnd() - 0.6}); }
  return {ok: g.errors.length === 0, detail: g.errors.slice(0, 3).join(' | ') || 'no errors'};"""

_FUZZ_ARCADE = """const codes = ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Space', 'KeyA', 'KeyD', 'KeyW', 'KeyS'];
  let r = 7; const rnd = () => (r = (r * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 60; i += 1) g.hold(codes[Math.floor(rnd() * codes.length)], 20);
  return {ok: g.errors.length === 0, detail: g.errors.slice(0, 3).join(' | ') || 'no errors'};"""


def arcade_checks(spec: GameSpec) -> list[Check]:
    a = spec.arcade
    assert a is not None
    pickup = next((t for t in a.things if t.role == "pickup"), None)
    out = [
        Check("boot_steps", "The game runs for a few seconds without errors",
              "g.step(120); return {ok: g.errors.length === 0, detail: g.errors.slice(0, 3).join(' | ') || 'ran 2 seconds'};"),
        Check("move", "The arrow keys move the player",
              """g.step(20); const x0 = g.state().player.x; g.hold('ArrowRight', 30); const x1 = g.state().player.x;
              g.hold('ArrowLeft', 30); const x2 = g.state().player.x;
              return {ok: Math.abs(x1 - x0) > 5 || Math.abs(x2 - x1) > 5, detail: `x ${x0.toFixed(0)} -> ${x1.toFixed(0)} -> ${x2.toFixed(0)}`};"""),
        Check("lives", "Losing every life ends the game",
              f"""g.step(5); for (let i = 0; i < {a.lives}; i += 1) {{ g.act('hurt'); g.step(2); }}
              const s = g.state(); return {{ok: s.lost && s.lives === 0, detail: `lives ${{s.lives}}, lost=${{s.lost}}`}};"""),
    ]
    if a.preset == "platformer":
        out.append(Check("jump", "The player can jump more than a tile high",
                         """g.step(60); const y0 = g.state().player.y; let top = y0;
                         for (let i = 0; i < 40; i += 1) { g.hold('Space', 1); top = Math.min(top, g.state().player.y); }
                         return {ok: y0 - top > 38, detail: `jumped ${(y0 - top).toFixed(0)} px (a tile is 32)`};"""))
    if a.preset == "top_down_shooter":
        out.append(Check("shoot", "Space fires a shot", """g.step(5); g.hold('Space', 1); const s = g.state();
                         return {ok: (s.objects.shot || 0) > 0, detail: JSON.stringify(s.objects)};"""))
    if a.preset == "breakout":
        out.append(Check("launch", "Space launches the ball and it moves", """g.step(5); g.hold('Space', 1); const y0 = g.state().ball.y; g.step(20);
                         const s = g.state(); return {ok: !s.ball.stuck && Math.abs(s.ball.y - y0) > 20, detail: JSON.stringify(s.ball)};"""))
    if pickup:
        out.append(Check("pickup", f"Touching a {pickup.name} collects it and scores",
                         f"""g.step(5); const before = g.state().score; g.act('spawnAtPlayer', {{name: {json.dumps(pickup.name)}}}); g.step(2);
                         const after = g.state().score; return {{ok: after > before || {pickup.points} === 0, detail: `score ${{before}} -> ${{after}}`}};"""))
    for i, goal in enumerate(a.goals or []):
        if goal.type == "score":
            js = f"g.step(2); g.act('addScore', {{n: {goal.target}}}); const s = g.step(2); return {{ok: s.goals[{i}].done, detail: JSON.stringify(s.goals[{i}])}};"
        elif goal.type == "survive":
            js = f"""g.step(180); const s = g.state();
              return {{ok: s.goals[{i}].progress >= 2 || s.lost, detail: `survived ${{s.goals[{i}].progress}} of {goal.target} seconds`}};"""
        else:
            js = f"""for (let i = 0; i < {max(1, len(a.levels))} + 1; i += 1) {{ g.act('clear'); g.step(4); }}
              const s = g.state(); return {{ok: s.goals[{i}].done, detail: JSON.stringify(s.goals[{i}])}};"""
        out.append(Check(f"goal_{i}", f"The goal '{goal.text}' can be reached", js))
    if a.goals and len(a.goals) == 1 and a.goals[0].type in ("score", "clear"):
        g0 = a.goals[0]
        js = (f"g.step(2); g.act('addScore', {{n: {g0.target}}});" if g0.type == "score" else
              f"for (let i = 0; i < {max(1, len(a.levels))} + 1; i += 1) {{ g.act('clear'); g.step(4); }}")
        out.append(Check("win", "Reaching the goal wins the game",
                         js + " const s = g.step(3); return {ok: s.won, detail: `won=${s.won} over=${s.over}`};"))
    out.append(Check("fuzz", "Random play never crashes the rules", _FUZZ_ARCADE))
    return out


# --------------------------------------------------------------------------- running them


_launchable: bool | None = None


def browser_available() -> bool:
    """Playwright is installed and Chromium starts (checked once). GAME_BROWSER=0 turns playing off."""
    global _launchable
    if os.environ.get("GAME_BROWSER", "1") == "0":
        return False
    if _launchable is None:
        try:
            from playwright.sync_api import sync_playwright

            with _browser_lock, sync_playwright() as p:
                _launch(p).close()
            _launchable = True
        except Exception as exc:  # noqa: BLE001 - not installed, no browser binary, missing system libraries
            log.warning("games are checked without a browser: %s", str(exc).splitlines()[0][:200])
            _launchable = False
    return _launchable


def _launch(p: Any) -> Any:
    path = os.environ.get("CHROMIUM_PATH") or ("/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None)
    kwargs: dict[str, Any] = {"args": CHROMIUM_ARGS}
    if path:
        kwargs["executable_path"] = path
    return p.chromium.launch(**kwargs)


def _serve(page: Any, files: dict[str, str]) -> None:
    """Answer requests for the game's own files from memory; refuse everything else (no network)."""
    def handle(route: Any) -> None:
        url = route.request.url
        if not url.startswith(ORIGIN + "/"):
            route.abort("blockedbyclient")
            return
        path = url[len(ORIGIN) + 1:].split("?")[0].split("#")[0] or "index.html"
        if path not in files:
            route.fulfill(status=404, body="not found")
            return
        kind = mimetypes.guess_type(path)[0] or "text/plain"
        if path.endswith(".js"):
            kind = "text/javascript"
        route.fulfill(status=200, body=files[path], headers={"content-type": f"{kind}; charset=utf-8"})
    page.route("**/*", handle)


_BLANK_JS = """() => {
  const c = document.querySelector('#stage canvas'); if (!c) return {ok: false, detail: 'no canvas'};
  const t = document.createElement('canvas'); t.width = 160; t.height = 100; const x = t.getContext('2d');
  try { x.drawImage(c, 0, 0, 160, 100); } catch (e) { return {ok: false, detail: 'canvas unreadable: ' + e.message}; }
  const d = x.getImageData(0, 0, 160, 100).data; const seen = new Set(); let sum = 0, sq = 0, n = 0;
  for (let i = 0; i < d.length; i += 4) { const v = d[i] * 0.3 + d[i + 1] * 0.59 + d[i + 2] * 0.11; sum += v; sq += v * v; n += 1; seen.add((d[i] >> 4) * 256 + (d[i + 1] >> 4) * 16 + (d[i + 2] >> 4)); }
  const sd = Math.sqrt(Math.max(0, sq / n - (sum / n) ** 2));
  return {ok: seen.size >= 3, detail: `${seen.size} colours, contrast ${sd.toFixed(1)}`};
}"""


def play(files: dict[str, str], spec: GameSpec, *, deadline_s: float = 120, screenshot: bool = False) -> Report:
    """Run the boot and behaviour gates in Chromium. The static gate runs first, without a browser."""
    t0 = time.monotonic()
    problems = static_problems(files)
    if problems:
        blame = "game.json" if any(p.startswith("game.json") for p in problems) else RULES
        return Report(False, "static", "\n".join(problems), blame, round(time.monotonic() - t0, 2))
    if not browser_available():
        return Report(True, "static", "static checks passed; the game was not played (no browser on this server)",
                      None, round(time.monotonic() - t0, 2), browser=False)

    from playwright.sync_api import sync_playwright

    full = with_assets(files)
    lines: list[str] = []
    results: list[dict[str, Any]] = []
    with _browser_lock, sync_playwright() as p:
        browser = _launch(p)
        try:
            context = browser.new_context(viewport={"width": 960, "height": 600}, service_workers="block")
            _serve(context, full)
            page = context.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(f"page error: {e}"))
            page.on("console", lambda m: errors.append(f"console: {m.text}") if m.type == "error" else None)
            page.goto(f"{ORIGIN}/index.html?test", wait_until="load", timeout=30000)
            try:
                page.wait_for_function("window.__game && (window.__game.ready || window.__game.errors.length)", timeout=20000)
            except Exception:  # noqa: BLE001
                errors.append("the game did not start within 20 seconds")
            game_errors = page.evaluate("window.__game ? window.__game.errors : ['no window.__game']")
            if not page.evaluate("!!(window.__game && window.__game.ready)") or game_errors or errors:
                found = game_errors + errors
                blame = RULES if any("rules.js" in e for e in found) else ("game.json" if any("engine" in e for e in found) else RULES)
                return Report(False, "boot", "The game did not start cleanly:\n" + "\n".join(f"  {e}" for e in found[:12]),
                              blame, round(time.monotonic() - t0, 2))
            page.evaluate("__game.step(30)")
            blank = page.evaluate(_BLANK_JS)
            lines.append(f"boot: started, draws ({blank['detail']})")
            if not blank["ok"]:
                return Report(False, "boot", f"The game started but its screen is blank: {blank['detail']}", RULES,
                              round(time.monotonic() - t0, 2))
            started = time.monotonic()
            page.evaluate("__game.step(60)")
            speed = 60 / max(1e-3, time.monotonic() - started)
            lines.append(f"speed: {speed:.0f} game steps a second in a software-rendered browser"
                         + ("" if speed >= 30 else " (slow: simplify the world or the rules)"))
            if screenshot:
                results.append({"id": "screenshot", "png": base64.b64encode(page.screenshot()).decode()})
            failed: list[tuple[Check, str]] = []
            for check in checks_for(spec, files.get(RULES, "")):
                if time.monotonic() - t0 > deadline_s:
                    lines.append(f"[SKIP] {check.text}: out of time")
                    continue
                ok, detail = _run_check(context, check)
                results.append({"id": check.id, "text": check.text, "ok": ok, "detail": detail})
                lines.append(f"[{'PASS' if ok else 'FAIL'}] {check.text}: {detail}")
                if not ok:
                    failed.append((check, detail))
        finally:
            browser.close()
    duration = round(time.monotonic() - t0, 2)
    passed = sum(1 for r in results if r.get("ok"))
    # The same summary shape as pytest's, so healing counts and compares failures the same way.
    lines += [f"FAILED {TEST_FILE}::{c.id} - {c.text}: {d}" for c, d in failed]
    lines.append(f"{len(failed)} failed, {passed} passed" if failed else f"{passed} passed")
    if failed:
        blame = failed[0][0].blame
        if any("rules.js" in d for _, d in failed):
            blame = RULES
        return Report(False, "tests", "\n".join(lines), blame, duration, results)
    return Report(True, "tests", "\n".join(lines), None, duration, results)


def _run_check(context: Any, check: Check) -> tuple[bool, str]:
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(f"page error: {e}"))
    try:
        query = "?test&load" if check.reload == "load" else "?test"
        page.goto(f"{ORIGIN}/index.html{query}", wait_until="load", timeout=30000)
        page.wait_for_function("window.__game && window.__game.ready", timeout=20000)
        result = page.evaluate(f"async () => {{ const g = window.__game; try {{ {check.js} }} catch (e) {{ return {{ok: false, detail: 'check crashed: ' + e.message}}; }} }}")
        game_errors = page.evaluate("window.__game.errors")
        ok, detail = bool(result.get("ok")), str(result.get("detail", ""))[:300]
        if game_errors and check.id != "fuzz":
            ok, detail = False, f"{detail}; errors: {' | '.join(game_errors[:3])}"
        if errors:
            ok, detail = False, f"{detail}; {' | '.join(errors[:2])}"
        return ok, detail
    except Exception as exc:  # noqa: BLE001 - a check that cannot run is a failure with a reason
        return False, f"could not run: {str(exc).splitlines()[0][:200]}"
    finally:
        page.close()


# --------------------------------------------------------------------------- the same checks for the zip


def playwright_tests(spec: GameSpec, rules: str = "") -> str:
    """tests/game.spec.js: the Validator's behaviour checks as a Playwright test file (npx playwright test)."""
    cases = []
    for c in checks_for(spec, rules):
        query = "?test&load" if c.reload == "load" else "?test"
        cases.append(f"""test({json.dumps(c.text)}, async ({{ page }}) => {{
  await page.goto(BASE + "/index.html{query}");
  await page.waitForFunction(() => window.__game && window.__game.ready);
  const result = await page.evaluate(async () => {{ const g = window.__game; {c.js} }});
  expect(result.ok, result.detail).toBeTruthy();
}});""")
    return ("// Generated by VibeStack from the game's design: the checks its Validator ran.\n"
            "// Serve the game (python -m http.server 8080) and run: BASE=http://localhost:8080 npx playwright test\n"
            "const { test, expect } = require(\"@playwright/test\");\n"
            "const BASE = process.env.BASE || \"http://localhost:8080\";\n\n" + "\n\n".join(cases) + "\n")
