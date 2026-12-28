"""How much memory this server may use and how much is left.

A container that uses more than its limit has processes killed without any error message, usually the app that is
being tested. So builds and live previews look here first. On a small server live apps go to sleep to make room.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

MB = 1024 * 1024
BUILD_MB = 300  # one app being started and tested at the same time
APP_MB = 100  # one live app

# (limit, used, statistics) of cgroup v2 and v1
_CGROUPS = [
    ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory.stat"),
    ("/sys/fs/cgroup/memory/memory.limit_in_bytes", "/sys/fs/cgroup/memory/memory.usage_in_bytes",
     "/sys/fs/cgroup/memory/memory.stat"),
]
_make_room: Callable[[int], None] | None = None


def usage() -> tuple[int, int] | None:
    """(used, limit) in MB: the container's when it has a limit, else the machine's. None when unknown."""
    total = available = None
    try:
        info = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        total, available = (int(info[k].split()[0]) // 1024 for k in ("MemTotal", "MemAvailable"))
    except (OSError, KeyError, ValueError):
        pass
    for limit_file, used_file, stat_file in _CGROUPS:
        try:
            limit = int(Path(limit_file).read_text()) // MB  # "max" (no limit) is a ValueError
            used = int(Path(used_file).read_text())
            stat = dict(line.split() for line in Path(stat_file).read_text().splitlines())
        except (OSError, ValueError):
            continue
        if total and limit >= total:
            continue  # no real limit
        # Cached files count as used, but the system drops them when memory is needed.
        cache = int(stat.get("total_inactive_file", stat.get("inactive_file", 0)))
        return max(0, used - cache) // MB, limit
    return (total - available, total) if total and available is not None else None


def free_mb() -> int | None:
    now = usage()
    return now[1] - now[0] if now else None


def on_shortage(make_room: Callable[[int], None] | None) -> None:
    """Who frees memory: called with the MB that should be free (the preview manager puts live apps to sleep)."""
    global _make_room
    _make_room = make_room


def room_for(mb: int) -> None:
    """Make sure about this much is free, as far as that is possible."""
    if _make_room is None:
        return
    try:
        _make_room(mb)
    except Exception:  # never stops a build
        log.exception("could not make room")
