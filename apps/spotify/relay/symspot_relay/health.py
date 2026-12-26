"""Relay health for the phone and the owner (quality plan S5, `GET /v1/status`).

What tools the relay has (librespot, ffmpeg and their versions), how close
the account is to Spotify's limits, free disk for the audio cache, and a
librespot "canary": a cheap, passive check that the player still produces
sound when it should. The canary never starts playback by itself: that would
interrupt whatever the owner is listening to.

Nothing here contains a token, a path with a user name, or an account id.
"""

from __future__ import annotations

import asyncio
import platform
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# A song playing on the phone that has produced no sound for this long means
# librespot is stuck (audio key refused, CDN down, crashed decoder).
CANARY_SILENCE_S = 20.0
VERSION_TIMEOUT_S = 5.0
VERSION_TTL_S = 3600.0


@dataclass
class ToolVersions:
    """`--version` of librespot and ffmpeg, asked once an hour at most."""

    cache: dict[str, tuple[float, str]] = field(default_factory=dict)

    async def version(self, name: str, path: str | None) -> str:
        if not path:
            return ""
        hit = self.cache.get(name)
        if hit and time.monotonic() - hit[0] < VERSION_TTL_S:
            return hit[1]
        flag = "-version" if name == "ffmpeg" else "--version"
        text = await _first_line(path, flag)
        self.cache[name] = (time.monotonic(), text)
        return text


async def _first_line(path: str, flag: str) -> str:
    """First line a tool prints for its version flag; "" if it fails."""
    try:
        proc = await asyncio.create_subprocess_exec(
            path, flag, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
    except OSError:
        return ""
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), VERSION_TIMEOUT_S)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return ""
    if proc.returncode != 0:
        return ""
    line = out.decode(errors="replace").strip().splitlines()[:1]
    # "librespot 0.8.0 VERGEN_IDEMPOTENT_OUTPUT (Built on ...)": keep it short.
    return line[0][:80] if line else ""


def free_mb(path: Path) -> int | None:
    """Free space where `path` lives (the nearest existing parent), in MB."""
    p = path
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return shutil.disk_usage(p).free // (1024 * 1024)
    except OSError:
        return None


@dataclass
class Canary:
    """Remembers since when the phone has been playing without sound."""

    silent_since: float | None = None

    def check(self, *, installed: bool, status: str, playing_here: bool, flowing: bool,
              last_audio: float = 0.0, now: float | None = None) -> dict[str, str]:
        """{"librespot": ok|missing|signed_out|starting|broken|idle, "detail": ...}."""
        now = time.monotonic() if now is None else now
        if not installed:
            self.silent_since = None
            return {"librespot": "missing", "detail": "librespot is not installed on the relay"}
        if status in ("needs_login", "logging_in"):
            self.silent_since = None
            return {"librespot": "signed_out", "detail": "approve playback on the setup page"}
        if status == "error":
            self.silent_since = None
            return {"librespot": "broken", "detail": "librespot stopped with an error; the relay restarts it"}
        if status != "ready":
            self.silent_since = None
            return {"librespot": "starting", "detail": ""}
        if not playing_here:
            self.silent_since = None
            return {"librespot": "idle", "detail": ""}
        if flowing:
            self.silent_since = None
            return {"librespot": "ok", "detail": ""}
        if self.silent_since is None:
            self.silent_since = now
        self.silent_since = max(self.silent_since, last_audio)  # sound since the last look starts the count again
        if now - self.silent_since >= CANARY_SILENCE_S:
            return {"librespot": "broken",
                    "detail": f"playing on the phone but no sound for {int(now - self.silent_since)} s"}
        return {"librespot": "ok", "detail": "loading"}


def quota_hint(last_limited_ms: int, reason: str, calls: int) -> dict[str, Any]:
    """What the phone and the setup page say about Spotify's limits."""
    return {
        "web_api_calls": calls,
        "last_limited_ms": last_limited_ms or None,
        "last_limited_reason": reason or None,
    }


def runtime() -> dict[str, str]:
    return {"python": platform.python_version()}
