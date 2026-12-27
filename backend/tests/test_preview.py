"""The live preview is only offered once it answers."""

import threading
import time

import httpx

from agent import memory
from agent.codegen import render_project
from agent.state import ProjectSpec
from app import preview as preview_module
from app.preview import PreviewManager
from tests.specs import SHOP


def test_a_starting_preview_is_not_reported_as_running_and_is_started_once():
    manager, files, got = PreviewManager(), render_project(ProjectSpec.model_validate(SHOP)), []
    callers = [threading.Thread(target=lambda: got.append(manager.start("run", files))) for _ in range(2)]
    try:
        for t in callers:
            t.start()
        while any(t.is_alive() for t in callers):
            if (p := manager.get("run")) is not None:  # reported as running: then it must answer
                assert httpx.get(f"{p.base_url}/health", trust_env=False).status_code == 200
            time.sleep(0.02)
        assert len(got) == 2 and got[0] is got[1] is manager.get("run")
        assert manager.start("run", files) is got[0]
        again = manager.start("run", files, fresh=True)  # "Restart" makes a new one, at the same address
        assert again is not got[0] and manager.get("run") is again and again.key == got[0].key
    finally:
        manager.stop_all()


def test_a_sleeping_app_wakes_up_with_its_data_and_logins(monkeypatch):
    """More visitors than places: the app that was unused for longest sleeps, and nobody loses their work."""
    monkeypatch.setattr(preview_module, "IN_USE_S", -1)
    manager, files = PreviewManager(most=1), render_project(ProjectSpec.model_validate(SHOP))

    def call(p, method, path, **kwargs):
        return httpx.request(method, f"{p.base_url}{path}", trust_env=False, **kwargs)

    try:
        first = manager.start("first", files)
        account = {"email": "me@example.com", "password": "long-enough-pw"}
        assert call(first, "POST", "/auth/register", json=account).status_code in (200, 201)
        token = call(first, "POST", "/auth/login", json=account).json()["access_token"]
        second = manager.start("second", files)
        assert manager.count() == 1 and manager.get("second") is second
        assert not first.alive and manager.by_key(first.key, wake=False) is None  # listening does not wake it
        awake = manager.by_key(first.key)  # a click does
        assert awake is first and first.ready and not second.alive
        me = call(first, "GET", "/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200 and me.json()["email"] == account["email"]
        assert manager.by_key("wrong") is None
    finally:
        manager.stop_all()
    assert not first.workdir.exists() and not second.workdir.exists()


def test_a_crowd_does_not_push_each_other_out(monkeypatch):
    """Many arrive at once: no app is put to sleep while it starts or is being used."""
    manager, files, got = PreviewManager(most=1), render_project(ProjectSpec.model_validate(SHOP)), []
    callers = [threading.Thread(target=lambda i=i: got.append(manager.start(f"run{i}", files))) for i in range(3)]
    try:
        for t in callers:
            t.start()
        for t in callers:
            t.join(60)
        assert len(got) == 3 and 1 <= manager.count() <= 2  # twice the limit at most
        monkeypatch.setattr(preview_module, "IN_USE_S", -1)  # a moment later
        manager.tidy()
        assert manager.count() == 1
        for p in got:  # and each still opens afterwards
            again = manager.by_key(p.key)
            assert httpx.get(f"{again.base_url}/health", trust_env=False).status_code == 200
    finally:
        manager.stop_all()


def test_unused_apps_sleep_and_the_oldest_are_removed(monkeypatch):
    manager, files = PreviewManager(most=2), render_project(ProjectSpec.model_validate(SHOP))
    monkeypatch.setattr(preview_module, "KEEP_ASLEEP", 1)
    try:
        a, b = manager.start("a", files), manager.start("b", files)
        a.last_used -= preview_module.IDLE_TIMEOUT_S + 2
        manager.tidy()
        assert not a.alive and b.alive and a.workdir.exists()
        b.last_used -= preview_module.IDLE_TIMEOUT_S + 1
        manager.tidy()
        assert not b.alive and b.workdir.exists() and not a.workdir.exists()
    finally:
        manager.stop_all()


def test_a_build_makes_room_on_a_small_server(monkeypatch):
    """Live apps go to sleep before a build would run out of memory; the one unused for longest goes first."""
    manager, files = PreviewManager(most=6), render_project(ProjectSpec.model_validate(SHOP))
    monkeypatch.setattr(memory, "usage", lambda: (400 + 100 * manager.count(), 1000))
    memory.on_shortage(manager.free)
    try:
        a, b, c = (manager.start(name, files) for name in "abc")
        a.last_used -= 60
        memory.room_for(300)
        assert manager.count() == 3  # 300 MB are free: nobody has to sleep
        memory.room_for(400)
        assert not a.alive and b.alive and c.alive
        assert manager.by_key(a.key) is a  # and it wakes as usual
    finally:
        memory.on_shortage(None)
        manager.stop_all()


def test_memory_is_read_from_the_container(tmp_path, monkeypatch):
    for name, text in {"max": str(512 * memory.MB), "current": str(300 * memory.MB),
                       "stat": f"anon 1\ninactive_file {50 * memory.MB}\n"}.items():
        (tmp_path / name).write_text(text)
    monkeypatch.setattr(memory, "_CGROUPS", [tuple(str(tmp_path / n) for n in ("max", "current", "stat"))])
    assert memory.usage() == (250, 512) and memory.free_mb() == 262
    (tmp_path / "max").write_text("max\n")  # no limit: the machine's memory counts
    assert memory.usage()[1] > 512
