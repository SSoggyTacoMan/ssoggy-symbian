"""Run librespot as the Spotify Connect device the phone plays through.

Two processes, never at once:

* **Sign-in** (`librespot --enable-oauth`): librespot prints a Spotify sign-in
  link and listens on 127.0.0.1:5588 for the browser to come back. Once you
  approve, it caches reusable credentials in ~/.config/symspot/librespot/.
  This is the separate "set up playback" approval, as in Spotifast, and
  only needed when Spotify won't take the setup page's own sign-in
  (`login_with_token`).
* **Player**: librespot with the cached credentials, the `pipe` backend
  writing PCM to stdout (read by `AudioHub`), and `--onevent` reporting
  player events back to the relay. Restarted with backoff if it exits.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import secrets
import shlex
import stat
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any

from .audio import AudioHub
from .config import Config
from .state import PlayerSync, StateHub, now_ms

log = logging.getLogger(__name__)

HOOK_SCRIPT = Path(__file__).with_name("hook.py")
_BROWSE = re.compile(r"Browse to:\s*(https://\S+)")
_BAD_CREDS = re.compile(r"bad credentials|authentication failed|invalid credentials", re.IGNORECASE)
_PREMIUM = re.compile(r"premium", re.IGNORECASE)
# librespot 0.8.0 (strings in the binary, checked 2026-12-11) when Spotify
# won't hand over a song (no audio key, region, removed): it skips on by
# itself, and the phone should say why instead of going quiet (S5).
_UNAVAILABLE = re.compile(
    r"Skipping to next track, unable to load track|> is not available|Unable to load audio item"
)
# A natural track change ("end_of_track" then "loading") is not a skip.
NATURAL_WINDOW = 3.0
# A skip the phone itself sent has already flushed the audio.
COMMAND_WINDOW = 2.0


class Librespot:
    def __init__(
        self,
        config: Config,
        audio: AudioHub,
        hub: StateHub,
        sync: PlayerSync | None,
        hook_url: str,
    ) -> None:
        self.config = config
        self.audio = audio
        self.hub = hub
        self.sync = sync
        self.hook_url = hook_url
        self.hook_key = secrets.token_urlsafe(24)
        self.system_cache = config.config_dir / "librespot"
        self.audio_cache = config.cache_dir / "librespot-audio"
        self.status = "off"
        self.detail = ""
        self.login_url = ""
        self.log_tail: deque[str] = deque(maxlen=60)
        self._proc: asyncio.subprocess.Process | None = None
        self._login_proc: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None
        self._bg: set[asyncio.Task] = set()   # strong refs for fire-and-forget tasks
        self._wake = asyncio.Event()
        self._stopping = False
        self._token_login_active = False
        self._last_event = ("", 0.0)
        self._last_command_flush = 0.0

    # --- public ----------------------------------------------------------
    @property
    def has_credentials(self) -> bool:
        return (self.system_cache / "credentials.json").is_file()

    @property
    def credential_username(self) -> str | None:
        try:
            data = json.loads((self.system_cache / "credentials.json").read_text())
        except (OSError, ValueError):
            return None
        username = data.get("username") if isinstance(data, dict) else None
        return username if isinstance(username, str) else None

    @property
    def signing_in_with_token(self) -> bool:
        """The automatic sign-in (with the setup page's login) is running."""
        return self._token_login_active

    def start(self) -> None:
        self._task = asyncio.create_task(self._supervise(), name="librespot")

    async def stop(self) -> None:
        self._stopping = True
        self._wake.set()
        await self._kill(self._login_proc)
        await self._kill(self._proc)
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def begin_login(self) -> str:
        """Start the playback sign-in; returns the Spotify link to open."""
        if not self.config.librespot:
            raise RuntimeError("librespot is not installed")
        if self._login_proc and self._login_proc.returncode is None and self.login_url:
            return self.login_url
        if self._token_login_active:
            raise RuntimeError("Playback sign-in is already in progress. Try again in a moment.")
        self.login_url = ""
        # Status first: the supervisor must not read the player's exit as a crash.
        await self._set_status("logging_in", "")
        await self._kill(self._proc)
        self.system_cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        args = [
            self.config.librespot,
            "--enable-oauth",
            "--oauth-port", str(self.config.librespot_oauth_port),
            "--system-cache", str(self.system_cache),
            "--name", self.config.device_name,
            "--backend", "pipe",
            "--device", os.devnull,
            "--disable-discovery",
        ]
        self._login_proc = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        t = asyncio.create_task(self._watch_login(self._login_proc))
        self._bg.add(t)   # a bare create_task can be GC'd mid-run, losing the login URL
        t.add_done_callback(self._bg.discard)
        for _ in range(100):
            if self.login_url or self._login_proc.returncode is not None:
                break
            await asyncio.sleep(0.1)
        if not self.login_url:
            await self._set_status("error", "librespot did not print a sign-in link")
            raise RuntimeError(self.detail)
        return self.login_url

    async def login_with_token(self, token: str, timeout: float = 25.0, *, replace: bool = False) -> bool:
        """Use a streaming token to save reusable credentials for the player.

        False if Spotify rejects the token, so the caller can offer approval.
        A failed replacement leaves the player signed out.
        """
        if not self.config.librespot or self.status == "logging_in":
            return False
        if self.has_credentials and not replace:
            return True
        self._token_login_active = True
        try:
            await self._set_status("logging_in", "using your Spotify sign-in")
            await self._kill(self._proc)
            if replace:
                self._delete_credentials()
            self.system_cache.mkdir(parents=True, exist_ok=True, mode=0o700)
            proc = await asyncio.create_subprocess_exec(
                self.config.librespot,
                "--access-token", token,
                "--system-cache", str(self.system_cache),
                "--name", self.config.device_name,
                "--backend", "pipe",
                "--device", os.devnull,
                "--disable-discovery",
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )

            async def read_log() -> None:
                assert proc.stderr is not None
                while raw := await proc.stderr.readline():
                    self.log_tail.append(raw.decode(errors="replace").rstrip())

            reader = asyncio.create_task(read_log())
            try:
                deadline = time.monotonic() + timeout
                while proc.returncode is None and not self.has_credentials and time.monotonic() < deadline:
                    await asyncio.sleep(0.25)
                if self.has_credentials:
                    await asyncio.sleep(0.5)  # let it finish writing the file
            finally:
                try:
                    await self._kill(proc)
                finally:
                    reader.cancel()
                    await asyncio.gather(reader, return_exceptions=True)
            ok = self.has_credentials
            await self._set_status("starting" if ok else "needs_login", "")
            self._wake.set()
            return ok
        except (Exception, asyncio.CancelledError):
            await self.token_login_failed()
            raise
        finally:
            self._token_login_active = False

    async def token_login_failed(self) -> None:
        """Leave automatic sign-in in a state that offers manual approval."""
        try:
            await self._kill(self._proc)
            self._delete_credentials()
        finally:
            self.login_url = ""
            await self._set_status("error", "Automatic sign-in failed. Approve playback to try again.")
            self._wake.set()

    def _delete_credentials(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            (self.system_cache / "credentials.json").unlink()

    def forget(self) -> None:
        """Sign the phone's player out (delete librespot's cached credentials)."""
        self._delete_credentials()
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
        self._wake.set()

    def command_flush(self, reason: str) -> None:
        """The phone asked for a skip/seek while it is the player: flush now."""
        self._last_command_flush = time.monotonic()
        self.audio.new_epoch(reason)
        t = asyncio.create_task(self.hub.update(epoch=self.audio.epoch))
        self._bg.add(t)   # a bare create_task can be GC'd mid-run
        t.add_done_callback(self._bg.discard)

    # --- events from hook.py -----------------------------------------------
    async def on_event(self, event: dict[str, Any]) -> None:
        if self.status == "logging_in":
            return
        name = str(event.get("PLAYER_EVENT", ""))
        now = time.monotonic()
        prev_name, prev_at = self._last_event
        self._last_event = (name, now)
        recently_commanded = now - self._last_command_flush < COMMAND_WINDOW

        if name == "session_connected":
            await self._set_status("ready", "")
        elif name == "session_disconnected":
            await self._set_status("starting", "reconnecting to Spotify")
        elif name == "seeked" and not recently_commanded:
            self.audio.new_epoch("seeked elsewhere")
        elif name == "loading" and not recently_commanded:
            natural = prev_name == "end_of_track" and now - prev_at < NATURAL_WINDOW
            if not natural:
                self.audio.new_epoch("track changed elsewhere")

        updates: dict[str, Any] = {"epoch": self.audio.epoch}
        if name in ("playing", "paused") and "POSITION_MS" in event:
            updates.update(
                playing=name == "playing",
                pos_ms=_int(event.get("POSITION_MS")),
                at_ms=now_ms(),
            )
        if name == "track_changed" and event.get("URI"):
            updates["track"] = _track_from_event(event)
        if name == "volume_changed" and "VOLUME" in event:
            device = self.hub.state.get("device")
            if device and device.get("is_phone"):
                updates["device"] = dict(device, volume=round(_int(event["VOLUME"]) * 100 / 65535))
        await self.hub.update(**updates)
        if self.sync:
            self.sync.nudge()

    # --- internals ---------------------------------------------------------
    async def _set_status(self, status: str, detail: str) -> None:
        self.status, self.detail = status, detail
        await self.hub.update(phone={"status": status, "detail": detail})

    def _hook_command(self) -> str:
        """librespot splits --onevent on spaces, so wrap paths in a script."""
        wrapper = self.config.config_dir / "librespot-event"
        if " " in str(wrapper):
            raise RuntimeError(f"config dir path has a space: {wrapper.parent}")
        wrapper.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        body = (
            "#!/bin/sh\n"
            "# Written by the Symspot relay: forwards librespot events to it.\n"
            f"exec {shlex.quote(sys.executable)} -I {shlex.quote(str(HOOK_SCRIPT))}\n"
        )
        if not wrapper.exists() or wrapper.read_text() != body:
            wrapper.write_text(body)
        wrapper.chmod(stat.S_IRWXU)
        return str(wrapper)

    def _player_args(self) -> list[str]:
        assert self.config.librespot
        self.audio_cache.mkdir(parents=True, exist_ok=True)
        autoplay = ["--autoplay", self.config.autoplay] if self.config.autoplay in ("on", "off") else []
        return [
            self.config.librespot,
            "--name", self.config.device_name,
            "--device-type", "smartphone",
            "--bitrate", "320",
            "--backend", "pipe",
            "--format", "S16",
            "--system-cache", str(self.system_cache),
            "--cache", str(self.audio_cache),
            "--cache-size-limit", "1G",
            "--disable-discovery",
            "--initial-volume", "80",
            "--enable-volume-normalisation",
            "--onevent", self._hook_command(),
            *autoplay,
        ]

    async def _supervise(self) -> None:
        backoff = 1.0
        while not self._stopping:
            if not self.config.librespot:
                await self._set_status("missing", "librespot is not installed (brew install librespot)")
                await self._wait_wake()
                continue
            if self.status == "logging_in" or not self.has_credentials:
                if self.status not in ("logging_in", "error"):
                    await self._set_status("needs_login", "")
                await self._wait_wake()
                continue
            await self._set_status("starting", "")
            started = time.monotonic()
            env = dict(os.environ, SYMSPOT_HOOK_URL=self.hook_url, SYMSPOT_HOOK_KEY=self.hook_key)
            try:
                self._proc = await asyncio.create_subprocess_exec(
                    *self._player_args(),
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=env,
                )
            except (OSError, RuntimeError) as exc:
                await self._set_status("error", str(exc))
                await asyncio.sleep(backoff)
                backoff = min(30.0, backoff * 2)
                continue
            proc = self._proc
            pump = asyncio.create_task(self._pump_audio(proc))
            errs = asyncio.create_task(self._read_stderr(proc))
            rc = await proc.wait()
            await asyncio.gather(pump, errs, return_exceptions=True)
            if self._stopping:
                break
            if time.monotonic() - started > 60:
                backoff = 1.0
            if self.status not in ("needs_login", "logging_in", "error"):
                await self._set_status("error", f"librespot stopped (exit {rc}); restarting")
            if self.status == "logging_in":
                await self._wait_wake()
                continue
            await asyncio.sleep(backoff)
            backoff = min(30.0, backoff * 2)

    async def _wait_wake(self) -> None:
        await self._wake.wait()
        self._wake.clear()

    async def _pump_audio(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdout
        while True:
            data = await proc.stdout.read(16384)
            if not data:
                return
            await self.audio.feed(data)

    async def _read_stderr(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stderr
        while True:
            raw = await proc.stderr.readline()
            if not raw:
                return
            line = raw.decode(errors="replace").rstrip()
            self.log_tail.append(line)
            if _BAD_CREDS.search(line):
                log.warning("librespot rejected the cached credentials: %s", line)
                self.forget()
                await self._set_status("needs_login", "Spotify asked to sign in again")
            elif "ERROR" in line and _PREMIUM.search(line):
                await self._set_status("error", "Spotify Premium is required to play on the phone")
            elif _UNAVAILABLE.search(line):
                await self.hub.update(error="track_unavailable")

    async def _watch_login(self, proc: asyncio.subprocess.Process) -> None:
        async def lines(stream):
            while True:
                raw = await stream.readline()
                if not raw:
                    return
                line = raw.decode(errors="replace").rstrip()
                self.log_tail.append(line)
                match = _BROWSE.search(line)
                if match:
                    self.login_url = match.group(1)

        readers = [asyncio.create_task(lines(s)) for s in (proc.stdout, proc.stderr)]
        # Done once librespot has saved reusable credentials.
        while proc.returncode is None and not self.has_credentials:
            await asyncio.sleep(0.5)
        if self.has_credentials:
            await asyncio.sleep(0.5)
        await self._kill(proc)
        await asyncio.gather(*readers, return_exceptions=True)
        self.login_url = ""
        if self.has_credentials:
            await self._set_status("starting", "")
        else:
            await self._set_status("needs_login", "sign-in was not completed")
        self._wake.set()

    @staticmethod
    async def _kill(proc: asyncio.subprocess.Process | None) -> None:
        if not proc or proc.returncode is not None:
            return
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except TimeoutError:
            proc.kill()
            await proc.wait()


def _int(value: Any) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _track_from_event(event: dict[str, Any]) -> dict[str, Any]:
    uri = str(event.get("URI", ""))
    covers = [c for c in str(event.get("COVERS", "")).split("\n") if c.startswith("https://")]
    artists = [a for a in str(event.get("ARTISTS", "")).split("\n") if a]
    return {
        "kind": "episode" if event.get("ITEM_TYPE") == "Episode" else "track",
        "id": uri.rsplit(":", 1)[-1],
        "uri": uri,
        "name": str(event.get("NAME", "")),
        "artists": ", ".join(artists),
        "artist_id": "",
        "album": str(event.get("ALBUM", "")),
        "album_id": "",
        # librespot lists covers small to large; pick a middle one.
        "img": covers[len(covers) // 2] if covers else "",
        "ms": _int(event.get("DURATION_MS")),
        "explicit": str(event.get("IS_EXPLICIT", "")).lower() == "true",
        "playable": True,
        "local": False,
    }
