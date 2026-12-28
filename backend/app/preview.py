"""Live previews: run a generated backend as a long-lived process and proxy to it.

This is the Lovable-style "see it running" step. The generated project is
started with the same isolation as the validator (scrubbed environment, own
process group, unprivileged `sandbox` user) on a private localhost port, and
reached through the main server at /preview/<key>/..., so it works on a
single-port host such as Railway. The key is random (secrets.token_urlsafe), so
only someone who was given the link can reach another user's preview.
"""

from __future__ import annotations

import logging
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

import httpx

from agent import memory
from agent.config import settings
from agent.sandbox import KILLED, LocalSandbox, free_port, write_tree
from agent.stacks import get_stack

log = logging.getLogger(__name__)

IDLE_TIMEOUT_S = 20 * 60  # an app nobody clicked in for this long goes to sleep
IN_USE_S = 15  # an app used this recently is not put to sleep to make room, unless there are twice too many
KEEP_ASLEEP = 40  # sleeping apps kept on disk; the ones unused for longest are removed first
BOOT_TIMEOUT_S = 25
PREVIEW_CPU_SECONDS = 600  # total CPU time a preview may use before the OS stops it (the next click wakes it)


@dataclass
class Preview:
    """One generated app. Awake: its process runs. Asleep: only its files and database are kept, so it can
    continue where it was, at the same address and with the same logins."""

    run_id: str
    key: str  # the unguessable part of the public URL /preview/<key>/
    stack: str
    workdir: Path
    secret: str = field(default_factory=lambda: secrets.token_urlsafe(32))  # signs the app's logins
    port: int = 0
    proc: subprocess.Popen | None = None
    logfile: IO[str] | None = None
    started_at: float = field(default_factory=time.time)
    last_used: float = field(default_factory=time.time)
    ready: bool = False  # it has answered /health

    @property
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def public_path(self) -> str:
        return f"/preview/{self.key}"


class PreviewError(RuntimeError):
    pass


class PreviewManager:
    """About `most` apps are awake. One more puts the app that was unused for longest to sleep; nobody loses
    anything, because the next request to a sleeping app wakes it."""

    def __init__(self, most: int | None = None) -> None:
        self.most = most or settings.max_previews
        self._previews: dict[str, Preview] = {}
        self._lock = threading.RLock()
        self._sandbox = LocalSandbox()
        self._booting: dict[str, Future[Preview]] = {}

    def count(self) -> int:
        """Previews running now."""
        return sum(1 for p in list(self._previews.values()) if p.alive)

    def get(self, run_id: str) -> Preview | None:
        """The preview, once it answers: a page that loads it any earlier would show an error."""
        p = self._previews.get(run_id)
        if p and p.ready and p.alive:
            p.last_used = time.time()
            return p
        return None

    def by_key(self, key: str, wake: bool = True) -> Preview | None:
        """The preview behind a public /preview/<key>/ URL. A sleeping one is woken first (blocks for a second or
        two), unless wake is False: a page that only listens for live changes must not keep an app awake."""
        p = next((p for p in list(self._previews.values()) if secrets.compare_digest(p.key.encode(), key.encode())), None)
        if p is None:
            return None
        return self.get(p.run_id) or (self._once(p.run_id, lambda: self._wake(p)) if wake else None)

    def start(self, run_id: str, files: dict[str, str], stack: str = "fastapi", fresh: bool = False) -> Preview:
        """The running preview of a run: as it was, or with fresh=True restarted with the original sample data.
        Blocks until /health answers."""
        old = self._previews.get(run_id)
        if old and not fresh:
            return self.get(run_id) or self._once(run_id, lambda: self._wake(old))
        return self._once(run_id, lambda: self._create(run_id, files, stack))

    def _once(self, run_id: str, boot: Callable[[], Preview]) -> Preview:
        """Two requests at the same time (two tabs, a page that asks twice) share one start."""
        with self._lock:
            started = self._booting.get(run_id)
            if started is None:
                mine = self._booting[run_id] = Future()
        if started is not None:
            return started.result()
        try:
            preview = boot()
        except BaseException as exc:
            mine.set_exception(exc)
            raise
        else:
            mine.set_result(preview)
            return preview
        finally:
            with self._lock:
                self._booting.pop(run_id, None)

    def _create(self, run_id: str, files: dict[str, str], stack: str) -> Preview:
        with self._lock:
            old = self._previews.get(run_id)
            self._remove(run_id)
            # A private temp workspace (like the validator's): the sandbox user must be
            # able to reach it, which is not guaranteed under the server's data dir.
            workdir = Path(tempfile.mkdtemp(prefix=f"vibestack-preview-{run_id}-"))
            write_tree(workdir, files)
            self._sandbox.hand_over(workdir)
            ok, out = self._sandbox.prepare(workdir, get_stack(stack))
            if not ok:
                shutil.rmtree(workdir, ignore_errors=True)
                raise PreviewError(f"generated app could not be prepared:\n{out[-2000:]}")
            # A restarted app keeps its address, so links and open tabs still work.
            preview = Preview(run_id, old.key if old else secrets.token_urlsafe(16), stack, workdir)
            self._previews[run_id] = preview
        return self._boot(preview)

    def _wake(self, preview: Preview) -> Preview:
        log.info("waking preview %s", preview.run_id)
        return self._boot(preview)

    def _boot(self, preview: Preview, again: bool = True) -> Preview:
        with self._lock:
            if self._previews.get(preview.run_id) is not preview:
                raise PreviewError("this preview was closed")
            self._sleep(preview)  # whatever is left of a process that died
            preview.last_used = time.time()
            self.tidy()
            self._make_room(self.most - 1)
            self.free(memory.APP_MB)
            self._sandbox.hand_over(preview.workdir)
            preview.port = free_port()
            preview.logfile = open(preview.workdir / "preview.log", "w")  # noqa: SIM115 - owned by the process
            args = get_stack(preview.stack).boot_args(preview.port, root_path=preview.public_path)
            preview.proc = self._sandbox.spawn(
                [sys.executable, *args],
                preview.workdir,
                stdout=preview.logfile,
                cpu_seconds=PREVIEW_CPU_SECONDS,
                # the live preview opens with the design's demo data
                extra_env={"SEED_DEMO_DATA": "1", "SECRET_KEY": preview.secret},
            )

        deadline = time.monotonic() + BOOT_TIMEOUT_S
        while time.monotonic() < deadline:
            if not preview.alive:
                break
            try:
                if httpx.get(f"{preview.base_url}/health", timeout=1.0, trust_env=False).status_code == 200:
                    with self._lock:
                        preview.ready, preview.last_used = True, time.time()
                        self._make_room(self.most)  # others may have started at the same time
                    return preview
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        log_path = preview.workdir / "preview.log"
        output = log_path.read_text()[-2000:] if log_path.exists() else ""
        code = preview.proc.poll() if preview.proc else None
        if again and self._sandbox.check_user(f"{output}\n{KILLED if code is not None and code < 0 else ''}", preview.workdir):
            return self._boot(preview, again=False)  # not the app's fault: once more, with another user if needed
        self.stop(preview.run_id)
        raise PreviewError(f"generated app did not start:\n{output}")

    def stop(self, run_id: str) -> None:
        """Close a preview for good, with its data."""
        with self._lock:
            self._remove(run_id)

    def stop_all(self) -> None:
        with self._lock:
            for run_id in list(self._previews):
                self._remove(run_id)

    def tidy(self) -> None:
        """Apps nobody uses go to sleep, and the oldest sleeping ones are removed."""
        with self._lock:
            now = time.time()
            for p in self._previews.values():
                if p.alive and p.ready and now - p.last_used > IDLE_TIMEOUT_S:
                    self._sleep(p)
            self._make_room(self.most)
            asleep = sorted((p for p in self._previews.values() if not p.alive and p.run_id not in self._booting),
                            key=lambda p: p.last_used)
            for p in asleep[:max(0, len(asleep) - KEEP_ASLEEP)]:
                self._remove(p.run_id)

    def _make_room(self, places: int) -> None:
        """Put the apps unused for longest to sleep until this many are awake. Apps that are starting or in use
        are left alone, so a crowd may go over the limit for a moment; tidy() shrinks it again."""
        awake = sorted((p for p in self._previews.values() if p.alive), key=lambda p: p.last_used)
        surplus, now = len(awake) - places, time.time()
        for p in awake:
            if surplus <= 0:
                break
            if p.ready and (now - p.last_used > IN_USE_S or surplus > self.most):
                self._sleep(p)
                surplus -= 1

    def free(self, mb: int) -> None:
        """Put live apps to sleep, unused for longest first, until this much memory is free. On a full server a
        sleeping app, which wakes in a second, is better than a killed one."""
        with self._lock:
            for p in sorted((p for p in self._previews.values() if p.alive and p.ready), key=lambda p: p.last_used):
                left = memory.free_mb()
                if left is None or left >= mb:
                    return
                log.info("only %d MB free: preview %s makes room", left, p.run_id)
                self._sleep(p)

    def _remove(self, run_id: str) -> None:
        p = self._previews.pop(run_id, None)
        if p is not None:
            self._sleep(p)
            shutil.rmtree(p.workdir, ignore_errors=True)

    def _sleep(self, p: Preview) -> None:
        """End the process; its files and database stay."""
        p.ready = False
        if p.alive:
            try:
                os.killpg(p.proc.pid, signal.SIGTERM)
                p.proc.wait(timeout=1)  # open live-update streams would keep it from ending by itself
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    os.killpg(p.proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.proc.wait(timeout=5)
            log.info("preview %s sleeps", p.run_id)
        p.proc = None
        if p.logfile is not None:
            p.logfile.close()
            p.logfile = None
