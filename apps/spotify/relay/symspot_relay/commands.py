"""`POST /v1/cmd`: what the phone's buttons do.

Each command updates the shared state at once (optimistically), so the
phone's UI reacts before Spotify confirms, then calls the Web API and asks
the poller to fetch the real state. When the phone itself is the player,
a skip or seek also flushes the audio pipeline right away.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from .librespot import Librespot
from .sleep import MAX_MINUTES, SleepTimer
from .state import PlayerSync, StateHub, now_ms
from .webapi import ApiError, WebApi, phone_error

log = logging.getLogger(__name__)

DEVICE_ID = re.compile(r"^[0-9A-Za-z_-]{1,80}$")
URI = re.compile(r"^spotify:(track|album|playlist|artist|episode|show|user:[^:]+:collection|collection):?[0-9A-Za-z]*$")
REPEAT_MODES = ("off", "context", "track")
# Skips one queue tap may make (the phone lists the next 50).
MAX_SKIP = 20


class CommandError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message


# The phone may send exactly these commands (POST /v1/cmd {op, ...}). Adding a
# handler is not enough: the op must be listed here too (test_commands covers it).
OPS = frozenset({
    "play", "resume", "pause", "toggle", "next", "skip_to", "prev", "seek",
    "volume", "volume_step", "shuffle", "repeat", "transfer", "queue", "save",
    "sleep", "playlist_add", "playlist_remove", "playlist_create", "playlist_move",
})


class Commands:
    def __init__(
        self, api: WebApi, hub: StateHub, sync: PlayerSync, player: Librespot | None
    ) -> None:
        self.api = api
        self.hub = hub
        self.sync = sync
        self.player = player
        self._skip_to_lock = asyncio.Lock()
        self.sleep: SleepTimer | None = None  # set by Account

    @property
    def phone_is_player(self) -> bool:
        device = self.hub.state.get("device") or {}
        return bool(device.get("is_phone"))

    async def phone_device_id(self) -> str | None:
        for d in await self.api.devices():
            if d["is_phone"]:
                return d["id"]
        return None

    async def run(self, op: str, args: dict[str, Any]) -> dict[str, Any]:
        # Explicit allowlist: getattr alone would expose any current or future
        # op_* helper on this class to the phone.
        if op not in OPS:
            raise CommandError("bad_op", f"unknown command {op!r}")
        handler = getattr(self, f"op_{op}", None)
        if handler is None:
            raise CommandError("bad_op", f"unknown command {op!r}")
        try:
            result = await handler(args)
        except ApiError as exc:
            log.info("command %s failed: %s", op, exc)
            self.sync.nudge()
            raise CommandError(_reason(exc), exc.message) from None
        self.sync.nudge()
        return {"ok": True, **(result or {})}

    def _flush(self, reason: str) -> None:
        if self.phone_is_player and self.player:
            self.player.command_flush(reason)

    async def _with_device(self, method: str, path: str, params=None, body=None) -> None:
        """Call a player endpoint; with no active device, play on the phone."""
        try:
            await self.api.request(method, path, params, body)
        except ApiError as exc:
            if exc.status != 404:
                raise
            device_id = await self.phone_device_id()
            if not device_id:
                raise ApiError(404, "NO_ACTIVE_DEVICE", exc.message) from None
            await self.api.request(method, path, dict(params or {}, device_id=device_id), body)

    # --- transport -----------------------------------------------------------
    async def op_play(self, args: dict[str, Any]) -> None:
        body: dict[str, Any] = {}
        context = args.get("context_uri")
        uris = args.get("uris")
        if context:
            _check_uri(context)
            body["context_uri"] = context
            if args.get("offset_uri"):
                _check_uri(args["offset_uri"])
                body["offset"] = {"uri": args["offset_uri"]}
            elif isinstance(args.get("offset"), int):
                body["offset"] = {"position": max(0, args["offset"])}
        elif uris:
            if not isinstance(uris, list) or not uris:
                raise CommandError("bad_args", "uris must be a list")
            for u in uris[:100]:
                _check_uri(u)
            body["uris"] = uris[:100]
        if not body:
            return await self.op_resume(args)
        # An episode picks up where you stopped (S6).
        start = _int(args["position_ms"], 0, 24 * 3600 * 1000) if args.get("position_ms") else 0
        if start:
            body["position_ms"] = start
        self._flush("play")
        await self.hub.update(playing=True, pos_ms=start, at_ms=now_ms())
        await self._with_device("PUT", "/me/player/play", None, body)

    async def op_resume(self, args: dict[str, Any]) -> None:
        await self.hub.update(playing=True, pos_ms=self.hub.extrapolated_pos(), at_ms=now_ms())
        await self._with_device("PUT", "/me/player/play")

    async def op_pause(self, args: dict[str, Any]) -> None:
        await self.hub.update(playing=False, pos_ms=self.hub.extrapolated_pos(), at_ms=now_ms())
        await self.api.request("PUT", "/me/player/pause")

    async def op_toggle(self, args: dict[str, Any]) -> None:
        if self.hub.state["playing"]:
            await self.op_pause(args)
        else:
            await self.op_resume(args)

    async def op_next(self, args: dict[str, Any]) -> None:
        self._flush("next")
        await self.hub.update(pos_ms=0, at_ms=now_ms())
        await self.api.request("POST", "/me/player/next")

    async def op_skip_to(self, args: dict[str, Any]) -> dict[str, Any]:
        """Jump to a song in the queue (tapped on the phone's Queue page).

        Spotify has no "play this queue entry", so skip forward until it's
        current. The queue may have moved since the phone listed it: look the
        song up again, nearest to where the phone saw it (`index`), and only
        among the next few, so a stale tap can't run through a whole album.
        """
        uri = args.get("uri", "")
        _check_uri(uri)
        hint = _int(args.get("index", 0), 0, MAX_SKIP - 1)
        async with self._skip_to_lock:
            queue = await self.api.queue()
            upcoming = queue["items"][:MAX_SKIP]
            spots = [i for i, t in enumerate(upcoming) if t.get("uri") == uri]
            if not spots:
                raise CommandError("not_in_queue", "That song isn't coming up any more.")
            steps = min(spots, key=lambda i: abs(i - hint)) + 1
            self._flush("skip")
            await self.hub.update(track=upcoming[steps - 1], playing=True, pos_ms=0, at_ms=now_ms())
            for _ in range(steps):
                await self.api.request("POST", "/me/player/next")
            return {"skipped": steps}

    async def op_prev(self, args: dict[str, Any]) -> None:
        # Like every music player: past 3 s, "previous" restarts the song.
        if self.hub.extrapolated_pos() > 3000:
            return await self.op_seek({"ms": 0})
        self._flush("previous")
        await self.hub.update(pos_ms=0, at_ms=now_ms())
        await self.api.request("POST", "/me/player/previous")

    async def op_seek(self, args: dict[str, Any]) -> None:
        ms = _int(args.get("ms"), 0, 24 * 3600 * 1000)
        self._flush("seek")
        await self.hub.update(pos_ms=ms, at_ms=now_ms())
        await self.api.request("PUT", "/me/player/seek", {"position_ms": ms})

    # --- settings ----------------------------------------------------------
    async def op_volume(self, args: dict[str, Any]) -> None:
        """Volume of the playing device, or of the one named by device_id
        (the Devices page, U5)."""
        pct = _int(args.get("pct"), 0, 100)
        target = args.get("device_id")
        if target is not None and (not isinstance(target, str) or not DEVICE_ID.match(target)):
            raise CommandError("bad_args", "bad device_id")
        device = self.hub.state.get("device")
        if device and (not target or device.get("id") == target):
            await self.hub.update(device=dict(device, volume=pct))
        params: dict[str, Any] = {"volume_percent": pct}
        if target:
            params["device_id"] = target
        await self.api.request("PUT", "/me/player/volume", params)

    async def op_volume_step(self, args: dict[str, Any]) -> dict[str, Any]:
        device = self.hub.state.get("device") or {}
        current = device.get("volume")
        if current is None:
            current = 50
        pct = max(0, min(100, int(current) + _int(args.get("delta"), -100, 100)))
        await self.op_volume({"pct": pct})
        return {"volume": pct}

    async def op_shuffle(self, args: dict[str, Any]) -> None:
        on = bool(args.get("on"))
        await self.hub.update(shuffle=on)
        await self.api.request("PUT", "/me/player/shuffle", {"state": "true" if on else "false"})

    async def op_repeat(self, args: dict[str, Any]) -> None:
        mode = args.get("mode")
        if mode not in REPEAT_MODES:
            raise CommandError("bad_args", "mode is off, context or track")
        await self.hub.update(repeat=mode)
        await self.api.request("PUT", "/me/player/repeat", {"state": mode})

    async def op_transfer(self, args: dict[str, Any]) -> None:
        device_id = args.get("device_id")
        if device_id == "phone":
            device_id = await self.phone_device_id()
            if not device_id:
                raise CommandError("phone_offline", "The phone player isn't running on the relay yet.")
        if not isinstance(device_id, str) or not re.fullmatch(r"[0-9A-Za-z_-]{1,64}", device_id):
            raise CommandError("bad_args", "device_id")
        await self.api.request(
            "PUT", "/me/player", None, {"device_ids": [device_id], "play": bool(args.get("play", True))}
        )

    async def op_queue(self, args: dict[str, Any]) -> None:
        uri = args.get("uri", "")
        _check_uri(uri)
        await self._with_device("POST", "/me/player/queue", {"uri": uri})

    async def op_save(self, args: dict[str, Any]) -> dict[str, Any]:
        uris = args.get("uris") or ([args["uri"]] if args.get("uri") else [])
        if not isinstance(uris, list) or not uris:
            raise CommandError("bad_args", "uris")
        for u in uris:
            _check_uri(u)
        on = bool(args.get("on", True))
        await self.api.set_saved(uris, on)
        return {"saved": on}

    async def op_sleep(self, args: dict[str, Any]) -> dict[str, Any]:
        """Sleep timer: `{"minutes": n}`, `{"end_of_track": true}` or `{"off": true}`."""
        if self.sleep is None:
            raise CommandError("bad_op", "no sleep timer on this relay")
        if args.get("off"):
            await self.sleep.cancel()
        elif args.get("end_of_track"):
            if not await self.sleep.start_after_track():
                raise CommandError("bad_args", "nothing is playing")
        else:
            await self.sleep.start(_int(args.get("minutes"), 1, MAX_MINUTES))
        return {"sleep": self.sleep.snapshot()}

    # --- playlists -----------------------------------------------------------
    async def op_playlist_add(self, args: dict[str, Any]) -> dict[str, Any]:
        playlist = _playlist_id(args.get("playlist"))
        uris = _song_uris(args)
        await self._editing(self.api.playlist_add(playlist, uris))
        return {"playlist": playlist, "added": len(uris)}

    async def op_playlist_remove(self, args: dict[str, Any]) -> dict[str, Any]:
        playlist = _playlist_id(args.get("playlist"))
        uris = _song_uris(args)
        await self._editing(self.api.playlist_remove(playlist, uris))
        return {"playlist": playlist, "removed": len(uris)}

    async def op_playlist_move(self, args: dict[str, Any]) -> dict[str, Any]:
        """`{"playlist", "from", "to"}`: places in Spotify's list (a song's `pos`), from 0."""
        playlist = _playlist_id(args.get("playlist"))
        start, to = _int(args.get("from"), 0, 10_000), _int(args.get("to"), 0, 10_000)
        if start != to:
            await self._editing(self.api.playlist_move(playlist, start, to))
        return {"playlist": playlist}

    async def op_playlist_create(self, args: dict[str, Any]) -> dict[str, Any]:
        """A new (private) playlist, with a first song if `uri` is given."""
        name = str(args.get("name") or "").strip()[:100]
        if not name:
            raise CommandError("bad_args", "a playlist needs a name")
        uris = _song_uris(args) if (args.get("uri") or args.get("uris")) else []
        created = await self._editing(self.api.create_playlist(name, public=bool(args.get("public"))))
        if uris and created.get("id"):
            try:
                await self._editing(self.api.playlist_add(created["id"], uris))
            except (ApiError, CommandError) as exc:
                code = exc.code if isinstance(exc, CommandError) else _reason(exc)
                return {"playlist": created, "add_error": {"code": code, "message": exc.message}}
            created["count"] = len(uris)
        return {"playlist": created}

    async def _editing(self, call):
        """Run a playlist change. A sign-in from before Symspot could edit
        playlists lacks the permission: say so plainly."""
        try:
            return await call
        except ApiError as exc:
            if exc.status in (401, 403) and any(
                s.startswith("playlist-modify") for s in self.api.auth.missing_scopes()
            ):
                raise CommandError(
                    "needs_new_sign_in",
                    "To edit playlists, sign in with Spotify again on the setup site.",
                ) from None
            raise


PLAYLIST_ID = re.compile(r"^[0-9A-Za-z]{22}$")


def _playlist_id(value: Any) -> str:
    text = str(value or "")
    if text.startswith("spotify:playlist:"):
        text = text.rsplit(":", 1)[-1]
    if not PLAYLIST_ID.match(text):
        raise CommandError("bad_args", "not a playlist")
    return text


def _song_uris(args: dict[str, Any]) -> list[str]:
    uris = args.get("uris") or ([args["uri"]] if args.get("uri") else [])
    if not isinstance(uris, list) or not uris or len(uris) > 100:
        raise CommandError("bad_args", "uris")
    for u in uris:
        _check_uri(u)
        if not (u.startswith(("spotify:track:", "spotify:episode:"))):
            raise CommandError("bad_args", "only songs and episodes go in a playlist")
    return uris


def _check_uri(uri: Any) -> None:
    if not isinstance(uri, str) or len(uri) > 120 or not URI.match(uri):
        raise CommandError("bad_args", f"not a Spotify URI: {uri!r}"[:120])


def _int(value: Any, lo: int, hi: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise CommandError("bad_args", "expected a number") from None
    return max(lo, min(hi, n))


def _reason(exc: ApiError) -> str:
    # One catalogue for library pages and commands (webapi.phone_error). A
    # player command that gets 404 means Spotify has no device to send it to.
    if exc.status == 404:
        return "no_device"
    return phone_error(exc)[0]
