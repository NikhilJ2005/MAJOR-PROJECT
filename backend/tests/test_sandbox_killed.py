"""A test process killed by the system (no memory left) is not a bug in the generated app."""

import resource
import signal
import subprocess
import sys

import httpx
import pytest

from agent import sandbox as sandbox_module
from agent.bughunt import problems_in
from agent.codegen import render_project
from agent.healing import classify_error, transient
from agent.sandbox import LocalSandbox, SandboxUser, sandbox_user
from agent.state import ProjectSpec
from app.preview import PreviewManager
from tests.specs import SHOP


def test_a_killed_app_is_tested_again_instead_of_repaired():
    files = render_project(ProjectSpec.model_validate(SHOP))
    kill = f"\nimport os\nos.kill(os.getpid(), {int(signal.SIGKILL)})\n"
    result = LocalSandbox().validate({**files, "app/main.py": files["app/main.py"] + kill}, "fastapi").as_state()
    assert not result["ok"] and sandbox_module.KILLED in result["log"]
    assert classify_error(result["log"]) == "sandbox" and transient(result) and problems_in(result) == []


def test_an_app_killed_while_it_starts_is_recognised(tmp_path):
    files = render_project(ProjectSpec.model_validate(SHOP))
    kill = '\nimport os, sys\nif "uvicorn" in sys.argv[0]:\n    os.kill(os.getpid(), 9)\n'
    result = LocalSandbox().validate({**files, "app/main.py": files["app/main.py"] + kill}, "fastapi").as_state()
    assert result["gate"] == "boot" and transient(result)


def test_a_crowded_user_id_is_replaced(monkeypatch):
    """Linux counts a user's threads over the whole machine, so other containers can use up our limit."""
    user = SandboxUser()
    crowded: set[int] = set()
    monkeypatch.setattr(SandboxUser, "_account", staticmethod(lambda: (10001, 999)))
    monkeypatch.setattr(SandboxUser, "works", staticmethod(lambda uid, gid: uid not in crowded))
    first = user.current()
    assert first[0] >= 20000 and user.current() == first
    user.renew(first[0])
    assert user.current() == first  # it works: nothing changes
    crowded.add(first[0])
    user.renew(first[0])
    assert user.current()[0] not in {first[0], 10001}
    monkeypatch.setattr(SandboxUser, "works", staticmethod(lambda uid, gid: False))
    user.renew(user.current()[0])
    assert user.current() == (10001, 999)  # nothing else works: the account itself


@pytest.mark.skipif(sandbox_user.current() is None, reason="needs root + a `sandbox` OS user (as in the Docker image)")
def test_apps_run_while_the_sandbox_account_is_crowded(monkeypatch):
    """The real thing: the `sandbox` account has no thread left, builds and live apps work anyway."""
    uid, gid = SandboxUser._account()
    hog = "import threading, time\ntry:\n    while True: threading.Thread(target=time.sleep, args=(60,), daemon=True).start()\n" \
          "except RuntimeError:\n    print('full', flush=True)\n    time.sleep(60)"
    limit = sandbox_module.NPROC_LIMIT
    procs = [subprocess.Popen([sys.executable, "-c", hog], user=uid, group=gid, extra_groups=[], cwd="/", stdout=subprocess.PIPE,
                              text=True, preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_NPROC, (limit, limit)))]  # noqa: PLW1509
    manager, files = PreviewManager(), render_project(ProjectSpec.model_validate(SHOP))
    try:
        assert procs[0].stdout.readline() == "full\n" and not SandboxUser.works(uid, gid)
        # Start as the crowded account, as the server did before: it moves to another user by itself.
        monkeypatch.setattr(sandbox_user, "_chosen", (uid, gid))
        result = LocalSandbox().validate(files, "fastapi")
        assert not result.ok and transient(result.as_state())
        assert LocalSandbox().validate(files, "fastapi").ok
        monkeypatch.setattr(sandbox_user, "_chosen", (uid, gid))
        for stack in ("fastapi", "flask"):
            app = manager.start(stack, render_project(ProjectSpec.model_validate({**SHOP, "stack": stack})), stack)
            assert httpx.get(f"{app.base_url}/health", trust_env=False).status_code == 200
    finally:
        manager.stop_all()
        for p in procs:
            p.kill()
