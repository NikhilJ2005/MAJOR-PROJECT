"""The live preview is only offered once it answers."""

import threading
import time

import httpx

from agent.codegen import render_project
from agent.state import ProjectSpec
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
        again = manager.start("run", files)  # "Restart" makes a new one
        assert again is not got[0] and manager.get("run") is again
    finally:
        manager.stop_all()
