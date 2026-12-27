import os
import sys
import tempfile

# Isolate all run data / checkpoints before any agent module reads settings.
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="vibestack-test-")
os.environ.setdefault("OPENROUTER_API_KEY", "test-key")
os.environ["ACCESS_CODE"] = ""
os.environ["AUTH_RATE_LIMIT"] = "100000"  # tests register many users from one address
os.environ["LOG_FORMAT"] = "text"

import pytest

from agent import llm as llm_mod
from agent.fake_llm import BLOG_SPEC, FakeLLM  # noqa: F401


def _stop_leftover_builds() -> None:
    """A test may start a build without waiting for it. The model client is global, so a build that is still
    running would use up the next test's fake model."""
    if "app.main" not in sys.modules:
        return
    manager = sys.modules["app.main"].manager
    with manager._lock:
        waiting, manager._line = manager._line, []  # would start as soon as a builder is free
    for run, _ in waiting:
        run.status = "failed"
        manager.store.finish_run(run.id, "failed", {})
    left = [r for r in manager.runs.values() if r.worker is not None and r.worker.is_alive()]
    for run in left:
        run.cancel.set()
    for run in left:
        run.worker.join(60)
        assert not run.worker.is_alive(), f"build {run.id} did not stop"


@pytest.fixture
def fake_llm():
    fake = FakeLLM()
    llm_mod.set_llm(fake)
    yield fake
    _stop_leftover_builds()
    llm_mod.set_llm(None)


@pytest.fixture
def offline():
    llm_mod.set_llm(None)
    yield
