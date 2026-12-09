"""Browser games: the design, the static checks, the engines played in Chromium, and the 8 agents."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from agent.games import blueprints as game_blueprints
from agent.games.browsercheck import browser_available, checks_for, play, playwright_tests
from agent.games.check import check_rules
from agent.games.render import CONFIG, RULES, render_game, stub_rules, with_assets
from agent.games.spec import GameSpec, detect, reachable

needs_browser = pytest.mark.skipif(not browser_available(), reason="no headless Chromium on this machine")


def _spec(name: str) -> GameSpec:
    return GameSpec.model_validate(game_blueprints.get(name)["spec"])


# --------------------------------------------------------------------------- design


def test_every_game_blueprint_is_a_valid_original_design():
    names = [b["id"] for b in game_blueprints.all_blueprints()]
    assert names == ["blockfield", "neon_hopper", "orbit_defender", "sky_islands", "snack_snake"]
    for name in names:
        spec = _spec(name)
        assert spec.controls and spec.goals and all(g.text for g in spec.goals)
        assert "minecraft" not in json.dumps(spec.model_dump()).lower()


def test_prompts_for_games_are_told_apart_from_apps():
    assert detect("a minecraft style block game where you mine and build")
    assert detect("snake game") and detect("a platformer with three levels and a boss")
    assert not detect("A clinic booking app with doctors and invoices")
    assert not detect("an app to track game scores for my team with a dashboard")


def test_a_platformer_level_must_have_a_reachable_exit():
    good = ["..........X.", "..........##", "P...........", "############"]
    walled = [".....#....X.", ".....#....##", "P....#......", "############"]
    assert reachable(good, 2) and not reachable(walled, 2)
    raw = _spec("neon_hopper").model_dump()
    raw["arcade"]["levels"] = [walled]
    with pytest.raises(ValueError, match="cannot be reached"):
        GameSpec.model_validate(raw)


def test_goals_must_name_real_breakable_blocks():
    raw = _spec("blockfield").model_dump()
    raw["voxel"]["goals"] = [{"type": "collect", "block": "unobtainium", "count": 3}]
    with pytest.raises(ValueError, match="unknown block"):
        GameSpec.model_validate(raw)
    raw["voxel"]["goals"] = [{"type": "collect", "block": "lake", "count": 3}]  # water cannot be broken
    with pytest.raises(ValueError, match="cannot be broken"):
        GameSpec.model_validate(raw)


# --------------------------------------------------------------------------- files and static checks


def test_a_game_renders_to_a_static_site_with_its_engine():
    files = render_game(_spec("blockfield"))
    assert {"index.html", "engine/main.js", "engine/voxel.js", CONFIG, RULES, "README.md", "Dockerfile"} <= set(files)
    assert "vendor/three.min.js" not in files  # large libraries are added only when written to disk
    assert "vendor/three.min.js" in with_assets(files)
    assert "vendor/three.min.js" not in with_assets(render_game(_spec("neon_hopper")))
    assert files[RULES] == stub_rules() and "<title>Blockfield</title>" in files["index.html"]


def test_rules_js_may_only_use_the_world_it_is_given():
    bad = ("export function onTick(world) { fetch('https://evil.example'); eval('1'); localStorage.x = 1; }\n"
           "export function hack() {}\n")
    text = "\n".join(check_rules(bad))
    for what in ("fetch", "eval", "storage", "exports hack"):
        assert what in text
    assert check_rules("export function onTick(world, dt) { world.addScore(1); }\n") == []


def test_the_zip_gets_the_validator_checks_as_playwright_tests():
    spec = _spec("snack_snake")
    tests = playwright_tests(spec)
    assert tests.count("test(") == len(checks_for(spec)) and "window.__game" in tests


# --------------------------------------------------------------------------- played in a browser


@needs_browser
@pytest.mark.parametrize("name", ["blockfield", "neon_hopper", "orbit_defender", "sky_islands", "snack_snake"])
def test_every_game_blueprint_passes_every_browser_check(name):
    spec = _spec(name)
    report = play(render_game(spec), spec)
    assert report.ok, report.log
    assert report.gate == "tests" and "passed" in report.log.splitlines()[-1]


@needs_browser
def test_a_crashing_rule_is_found_in_the_browser_and_blamed_on_rules_js():
    spec = _spec("orbit_defender")
    broken = "export function onTick(world, dt) { if (world.tick > 30) world.score = missing.value; }\n"
    report = play(render_game(spec, broken), spec)
    assert not report.ok and report.failing_file == RULES
    assert "missing is not defined" in report.log


# --------------------------------------------------------------------------- the 8 agents


def _build(fake, prompt="a minecraft style block game where you mine and build", options=None):
    from agent import llm as llm_mod
    from agent.graph import build_graph, initial_state

    llm_mod.set_llm(fake)
    try:
        graph = build_graph()
        run = {"configurable": {"thread_id": f"game-{time.time()}"}, "recursion_limit": 200}
        list(graph.stream(initial_state(prompt, {"stack": "game", **(options or {})}), run))
        return graph.get_state(run).values
    finally:
        llm_mod.set_llm(None)


def test_the_agents_design_write_rules_and_package_a_game():
    from agent.fake_llm import FakeLLM

    fake = FakeLLM()
    values = _build(fake)
    assert values["status"] == "succeeded", values.get("validation", {}).get("log")
    assert values["spec"]["kind"] == "game" and "addScore" in values["files"][RULES]
    assert fake.calls == ["game_spec", "game_rules"]
    assert [t["node"] for t in values["timings"]] == ["parse_spec", "plan", "generate", "validate", "package"]
    assert "tests/game.spec.js" in values["files"]


def test_fast_mode_games_use_only_the_quick_model():
    from agent.fake_llm import FakeLLM

    fake = FakeLLM()
    values = _build(fake, options={"fast": True})
    assert values["status"] == "succeeded"
    assert {role for role, _ in fake.systems} == {"cheap"}


@needs_browser
def test_a_bug_in_the_rules_is_caught_by_playing_and_repaired():
    from agent.fake_llm import FakeLLM

    fake = FakeLLM(mistake="game_bug")
    values = _build(fake)
    assert values["status"] == "succeeded"
    assert values["iteration"] >= 1 and fake.calls.count("game_rules") == 2
    assert any(b["found_by"] == "game checks" and b["fixed"] for b in values["bugs"])
    assert "bonus[" not in values["files"][RULES]


# --------------------------------------------------------------------------- over HTTP


def test_game_blueprints_build_and_preview_over_http(fake_llm):
    from app.main import app
    from tests.test_api import _login, _wait

    with TestClient(app) as client:
        me = _login(client)
        listed = client.get("/api/game-blueprints").json()
        assert {b["id"] for b in listed} >= {"blockfield", "neon_hopper"}
        r = client.post("/api/projects", json={"prompt": "Snack Snake", "blueprint": "snack_snake"}, headers=me)
        assert r.status_code == 201, r.text
        snap = _wait(client, r.json()["run_id"], {"succeeded", "failed", "error"}, me)
        assert snap["status"] == "succeeded" and snap["spec"]["kind"] == "game"
        assert client.get(f"/api/projects/{r.json()['project_id']}", headers=me).json()["stack"] == "game"
        info = client.post(f"/api/runs/{snap['run_id']}/preview", headers=me).json()
        page = client.get(f"{info['base']}/")
        assert page.status_code == 200 and "<title>Snack Snake</title>" in page.text
        assert "javascript" in client.get(f"{info['base']}/engine/arcade.js").headers["content-type"]
        # A web-app prompt still builds a web app.
        r = client.post("/api/projects", json={"prompt": "A blog with posts and comments"}, headers=me)
        assert client.get(f"/api/projects/{r.json()['project_id']}", headers=me).json()["stack"] == "fastapi"
