"""The HTTP API the phone talks to (JSON over plain HTTP on the home LAN).

Every `/v1/` route except health and pairing needs the phone's pairing
token, sent as the `X-Symspot-Token` header, or as `t=` in the query for
URLs QML hands to Image/audio elements, which can't set headers.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass, field
from typing import Any

from aiohttp import ClientError, web

from . import API_VERSION, __version__, art, diag, health, qr, quality, shapes, ttml
from .accounts import show_code
from .audio import BYTES_PER_SECOND, CHANNELS, SAMPLE_RATE, AudioHub, StreamClosed
from .commands import CommandError
from .images import clamp_size, is_allowed_image_url, resize_to_jpeg
from .lyrics import LyricsUnavailable, Query
from .replay import PERIODS as REPLAY_PERIODS
from .setup import is_local
from .webapi import ApiError, error_body, phone_error

log = logging.getLogger(__name__)

SPOTIFY_ID = re.compile(r"^[0-9A-Za-z]{22}$")
# /v1/diag is open so a phone that can't pair yet can still report why.
PUBLIC = {"/v1/health", "/v1/pair", "/v1/diag"}
# ffmpeg settings for the encoded stream formats (PCM needs none).
ENCODINGS = {
    "mp3": ("audio/mpeg", ["-c:a", "libmp3lame", "-b:a", "160k", "-f", "mp3"]),
    "aac": ("audio/aac", ["-c:a", "aac", "-b:a", "96k", "-f", "adts"]),
}
def _with_bitrate(codec: list[str], bitrate: list[str]) -> list[str]:
    """ENCODINGS' ffmpeg args with -b:a swapped for the requested one (if any)."""
    if not bitrate or "-b:a" not in codec:
        return codec
    i = codec.index("-b:a")
    return [*codec[:i], *bitrate, *codec[i + 2:]]


def _is_remote(request: web.Request) -> bool:
    """The phone reaches the relay over the internet: through nginx (forwarded) or from a
    public address. Auto quality picks MP3 there instead of PCM."""
    if request.headers.get("X-Forwarded-For") or request.headers.get("X-Real-IP"):
        return True
    return not diag.is_lan_address(request.remote or "")


TTL = {
    "home": 60,
    "playlists": 120,
    "playlist": 120,
    "album": 900,
    "artist": 900,
    "liked": 60,
    "albums": 120,
    "artists": 300,
    "search": 120,
    "shows": 300,
    # Short: resume points move while you listen.
    "show": 60,
    # Short: a song just played should be on the list when the page opens.
    "history": 30,
}


SERVICES_KEY = web.AppKey("services", object)
# The account of the phone making a request (set by require_pairing).
ACCOUNT_KEY = web.RequestKey("account", object)


class UpstreamError(Exception):
    pass


# How long an expired answer is kept for when Spotify fails (S5), and how many.
STALE_KEEP_S = 24 * 3600
STALE_MAX = 200


@dataclass
class TtlCache:
    entries: dict[str, tuple[float, Any]] = field(default_factory=dict)
    # Last good answer per key, with its wall-clock time, served (marked
    # stale) when Spotify is out of quota or unreachable. Bounded.
    last_good: dict[str, tuple[float, Any]] = field(default_factory=dict)

    def get(self, key: str) -> Any | None:
        hit = self.entries.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        return None

    def put(self, key: str, ttl: float, value: Any) -> None:
        if len(self.entries) > 300:
            now = time.monotonic()
            self.entries = {k: v for k, v in self.entries.items() if v[0] > now}
        self.entries[key] = (time.monotonic() + ttl, value)
        self.last_good.pop(key, None)  # re-insert: newest last, oldest dropped first
        self.last_good[key] = (time.time(), value)
        while len(self.last_good) > STALE_MAX:
            self.last_good.pop(next(iter(self.last_good)))

    def stale(self, key: str) -> tuple[float, Any] | None:
        """The last good answer for `key` if it is under STALE_KEEP_S old."""
        hit = self.last_good.get(key)
        if hit and time.time() - hit[0] < STALE_KEEP_S:
            return hit
        return None

    def clear(self) -> None:
        # A change the phone made (save, playlist edit): old copies are wrong now.
        self.entries.clear()
        self.last_good.clear()


def _stale_or_error(cache: TtlCache, key: str, exc: ApiError) -> web.Response:
    """When Spotify fails for a reason that will pass, answer with the last
    good copy and say how old it is; otherwise the error."""
    code, _ = phone_error(exc)
    hit = cache.stale(key) if code in _STALE_OK else None
    if hit is None:
        return _error(exc)
    saved_at, body = hit
    if isinstance(body, dict):
        body = dict(body, stale=True, saved_ms=int(saved_at * 1000), stale_reason=code)
    return web.json_response(body, headers={"Cache-Control": "no-store"})


def _cache_key(request: web.Request) -> str:
    """Path and query without `fresh`, so a forced reload refreshes the same
    copy a normal load reads."""
    rest = sorted((k, v) for k, v in request.query.items() if k != "fresh")
    return request.path + "?" + "&".join(f"{k}={v}" for k, v in rest)


async def _same_playlist(request: web.Request, a, old: Any) -> bool:
    """True when the playlist's snapshot_id is still the one in `old`."""
    snap = old.get("snapshot_id") if isinstance(old, dict) else None
    if not snap:
        return False
    return await a.api.playlist_snapshot(_spotify_id(request)) == snap


async def _revalidated(cache: TtlCache, key: str, kind: str, request, revalidate) -> Any | None:
    """An expired copy that Spotify says is unchanged, put back for another
    TTL; None when there is none, it changed, or the check failed."""
    hit = cache.stale(key)
    if hit is None:
        return None
    try:
        same = await revalidate(request, request[ACCOUNT_KEY], hit[1])
    except ApiError:
        return None  # the full fetch decides (and may serve the stale copy)
    if not same:
        return None
    cache.put(key, TTL[kind], hit[1])
    return hit[1]


def token_of(request: web.Request) -> str | None:
    return request.headers.get("X-Symspot-Token") or request.query.get("t")


@web.middleware
async def require_pairing(request: web.Request, handler):
    """Every phone route needs a paired phone; its account serves the request."""
    path = request.path
    if path.startswith("/v1/") and path not in PUBLIC and not path.startswith("/v1/pair/"):
        services = request.app[SERVICES_KEY]
        account = services.account(services.pairing.check(token_of(request)))
        if account is None:
            return web.json_response(
                {"error": "unpaired", "message": "Pair this phone on the relay's setup page."},
                status=401,
            )
        request[ACCOUNT_KEY] = account
    return await handler(request)


def _offset(request: web.Request) -> int:
    try:
        return max(0, min(100_000, int(request.query.get("offset", "0"))))
    except ValueError:
        raise web.HTTPBadRequest(text="offset must be a number") from None


def _spotify_id(request: web.Request) -> str:
    value = request.match_info["id"]
    if not SPOTIFY_ID.match(value):
        raise web.HTTPBadRequest(text="not a Spotify ID")
    return value


def _error(exc: ApiError) -> web.Response:
    _, status = phone_error(exc)
    headers = {"Retry-After": str(round(exc.retry_after))} if exc.retry_after is not None else None
    return web.json_response(error_body(exc), status=status, headers=headers)


# Errors after which an older copy is better than nothing (S5): Spotify is
# slow, out of quota or unreachable. Not after "not found" or "signed out".
_STALE_OK = {"rate_limited", "quota_exceeded", "spotify_unreachable", "spotify_error"}


class PhoneApi:
    def __init__(self, services) -> None:
        self.s = services
        self.art = art.Lru()
        self.diag_limit = diag.RateLimits()
        # All unpaired senders together, so new addresses can't get around
        # the per-sender limit (disk use is capped anyway: KEEP_REPORTS).
        self.diag_unpaired = diag.RateLimit(count=diag.REPORTS_PER_WINDOW)
        self.tools = health.ToolVersions()
        self.canaries: dict[str, health.Canary] = {}

    def add_to(self, app: web.Application) -> None:
        r = app.router
        r.add_get("/v1/health", self.health)
        r.add_post("/v1/pair", self.pair_request)
        r.add_post("/v1/browser-code", self.browser_code)
        r.add_get("/v1/pair/{id}", self.pair_status)
        r.add_get("/v1/pair/{id}/qr", self.pair_qr)
        r.add_get("/v1/state", self.state)
        r.add_post("/v1/cmd", self.command)
        r.add_get("/v1/home", self.browse("home", lambda q, a: a.api.home()))
        r.add_get("/v1/playlists", self.browse("playlists", lambda q, a: a.api.my_playlists(_offset(q))))
        r.add_get(
            "/v1/playlist/{id}",
            self.browse(
                "playlist",
                lambda q, a: a.api.playlist(_spotify_id(q), _offset(q)),
                revalidate=_same_playlist,
            ),
        )
        r.add_get("/v1/album/{id}", self.browse("album", lambda q, a: a.api.album(_spotify_id(q))))
        r.add_get("/v1/artist/{id}", self.browse("artist", lambda q, a: a.api.artist(_spotify_id(q))))
        r.add_get("/v1/liked", self.browse("liked", lambda q, a: a.api.liked(_offset(q))))
        r.add_get("/v1/albums", self.browse("albums", lambda q, a: a.api.saved_albums(_offset(q))))
        r.add_get(
            "/v1/artists",
            self.browse("artists", lambda q, a: a.api.followed_artists(q.query.get("after") or None)),
        )
        r.add_get("/v1/shows", self.browse("shows", lambda q, a: a.api.saved_shows(_offset(q))))
        r.add_get("/v1/show/{id}", self.browse("show", lambda q, a: a.api.show(_spotify_id(q), _offset(q))))
        r.add_get("/v1/search", self.search)
        r.add_get("/v1/devices", self.devices)
        r.add_get("/v1/queue", self.queue)
        r.add_get("/v1/saved", self.saved)
        r.add_get("/v1/img", self.image)
        r.add_get("/v1/lyrics/{id}", self.lyrics)
        r.add_get("/v1/mesh", self.mesh)
        r.add_get("/v1/palette", self.palette)
        r.add_get("/v1/header", self.header)
        r.add_get("/v1/history", self.browse("history", lambda q, a: a.api.history()))
        r.add_get("/v1/replay", self.replay)
        r.add_get("/v1/stream", self.stream)
        r.add_post("/v1/diag", self.diag_report)
        r.add_get("/v1/status", self.status)
        r.add_get("/v1/quality", self.quality_get)
        r.add_post("/v1/quality", self.quality_set)
        r.add_post("/internal/event", self.librespot_event)

    # --- public ----------------------------------------------------------
    async def health(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "ok": True,
                "name": "symspot-relay",
                "version": __version__,
                "api": API_VERSION,
                "time_ms": int(time.time() * 1000),
                "paired": self.s.pairing.check(token_of(request)) is not None,
                "tls_port": self.s.config.tls_port or None,
                # What this connection negotiated, for the phone test (S6).
                "tls": _tls_of(request),
            }
        )

    async def status(self, request: web.Request) -> web.Response:
        """Relay health for a paired phone (S5): tools, limits, disk, canary."""
        a = request[ACCOUNT_KEY]
        c = self.s.config
        librespot_v, ffmpeg_v = await asyncio.gather(
            self.tools.version("librespot", c.librespot), self.tools.version("ffmpeg", c.ffmpeg)
        )
        device = a.hub.state.get("device") or {}
        playing_here = bool(a.hub.state.get("playing") and device.get("is_phone"))
        canary = self.canaries.setdefault(a.id, health.Canary()).check(
            installed=bool(c.librespot) and bool(librespot_v),
            status=a.librespot.status,
            playing_here=playing_here,
            flowing=a.audio.flowing,
        )
        return web.json_response(
            {
                "version": __version__,
                "api": API_VERSION,
                **health.runtime(),
                "tools": {"librespot": librespot_v, "ffmpeg": ffmpeg_v},
                "canary": canary,
                "quota": health.quota_hint(a.api.last_limited_ms, a.api.last_limited_reason, a.api.calls),
                "disk_free_mb": health.free_mb(c.cache_dir),
                "signed_in": a.auth.signed_in,
            },
            headers={"Cache-Control": "no-store"},
        )

    async def pair_request(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except ValueError:
            body = {}
        name = str(body.get("name", "")) if isinstance(body, dict) else ""
        req = self.s.pairing.request(name, request.remote or "")
        # `link`: where to type the code (the public setup site), if there is
        # one; `code_link` opens it with the code filled in (and has a QR code).
        site = self.s.config.public_url
        return web.json_response(
            {
                "id": req.id,
                "code": show_code(req.code),
                "link": site,
                "code_link": f"{site}/c/{req.code}" if site else "",
            }
        )

    async def pair_qr(self, request: web.Request) -> web.Response:
        """The code link as a QR code, for the phone's pairing screen."""
        site = self.s.config.public_url
        status = self.s.pairing.peek(request.match_info["id"])
        if not site or status is None:
            raise web.HTTPNotFound()
        try:
            size = max(90, min(360, int(request.query.get("s", "180"))))
        except ValueError:
            size = 180
        body = await asyncio.to_thread(qr.png, f"{site}/c/{status}", size)
        return web.Response(body=body, content_type="image/png", headers={"Cache-Control": "no-store"})

    async def pair_status(self, request: web.Request) -> web.Response:
        status = self.s.pairing.status(request.match_info["id"])
        if "code" in status:
            status["code"] = show_code(status["code"])
        return web.json_response(status)

    async def browser_code(self, request: web.Request) -> web.Response:
        """A paired phone signs a computer's browser in to the public setup site."""
        if not self.s.config.public_url:
            return web.json_response(
                {"error": "no_public_site", "message": "This relay has no public setup site."}, status=404)
        code = self.s.accounts.browser_code(request[ACCOUNT_KEY].id)
        return web.json_response({"code": show_code(code), "link": self.s.config.public_url})

    # --- state & commands --------------------------------------------------
    def _setup_info(self, a) -> dict[str, Any]:
        auth = a.auth
        return {
            "client_id": bool(auth.client_id),
            "signed_in": auth.signed_in,
            "account": auth.account_name or "",
            "device_name": a.config.device_name,
            # Where to finish setting up from any computer ("" = only on the relay computer).
            "link": self.s.config.public_url,
        }

    async def state(self, request: web.Request) -> web.Response:
        try:
            since = int(request.query.get("since", "0"))
            wait = max(0.0, min(30.0, float(request.query.get("wait", "25"))))
        except ValueError:
            raise web.HTTPBadRequest(text="since and wait are numbers") from None
        a = request[ACCOUNT_KEY]
        snap = await a.hub.wait(since, wait)
        snap["setup"] = self._setup_info(a)
        device = snap.get("device") or {}
        snap["stream"] = a.audio.stats(playing_here=bool(snap.get("playing") and device.get("is_phone")))
        return web.json_response(snap, headers={"Cache-Control": "no-store"})

    async def command(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except ValueError:
            raise web.HTTPBadRequest(text="JSON body expected") from None
        if not isinstance(body, dict) or not isinstance(body.get("op"), str):
            raise web.HTTPBadRequest(text="{op: ...} expected")
        try:
            a = request[ACCOUNT_KEY]
            result = await a.commands.run(body["op"], body)
        except CommandError as exc:
            return web.json_response(
                {"ok": False, "error": exc.code, "message": exc.message}, status=400
            )
        if body["op"] == "save" or body["op"].startswith("playlist_"):
            a.cache.clear()
        return web.json_response(result)

    # --- browse ------------------------------------------------------------
    def browse(self, kind: str, fetch, revalidate=None):
        async def handler(request: web.Request) -> web.Response:
            fresh = request.query.get("fresh") == "1"
            key = _cache_key(request)
            a = request[ACCOUNT_KEY]
            body = None if fresh else a.cache.get(key)
            if body is None and not fresh and revalidate is not None:
                body = await _revalidated(a.cache, key, kind, request, revalidate)
            if body is None:
                try:
                    body = await fetch(request, a)
                except ApiError as exc:
                    return _stale_or_error(a.cache, key, exc)
                a.cache.put(key, TTL[kind], body)
            return web.json_response(body)

        return handler

    async def search(self, request: web.Request) -> web.Response:
        q = request.query.get("q", "").strip()[:100]
        kind = request.query.get("type", "all")
        if kind not in ("all", "track", "album", "artist", "playlist", "show"):
            raise web.HTTPBadRequest(text="bad type")
        if not q:
            return web.json_response({"query": "", "offset": 0})
        key = f"search:{kind}:{_offset(request)}:{q.lower()}"
        a = request[ACCOUNT_KEY]
        body = a.cache.get(key)
        if body is None:
            try:
                body = await a.api.search(q, kind, _offset(request))
            except ApiError as exc:
                return _stale_or_error(a.cache, key, exc)
            a.cache.put(key, TTL["search"], body)
        return web.json_response(body)

    async def devices(self, request: web.Request) -> web.Response:
        a = request[ACCOUNT_KEY]
        try:
            devices = await a.api.devices()
        except ApiError as exc:
            return _error(exc)
        names = {d["name"] for d in devices}
        phone = a.librespot
        if a.config.device_name not in names:
            # Show the phone even when Spotify hasn't listed it yet.
            devices.append(
                {
                    "id": "phone",
                    "name": a.config.device_name,
                    "type": "smartphone",
                    "active": False,
                    "volume": None,
                    "can_volume": True,
                    "restricted": False,
                    "is_phone": True,
                    "offline": phone.status != "ready",
                }
            )
        devices.sort(key=lambda d: (not d["is_phone"], not d["active"], d["name"].lower()))
        return web.json_response({"devices": devices, "phone_status": phone.status})

    async def queue(self, request: web.Request) -> web.Response:
        try:
            return web.json_response(await request[ACCOUNT_KEY].api.queue())
        except ApiError as exc:
            return _error(exc)

    async def saved(self, request: web.Request) -> web.Response:
        uris = [u for u in request.query.get("uris", "").split(",") if u][:40]
        try:
            flags = await request[ACCOUNT_KEY].api.is_saved(uris)
        except ApiError as exc:
            return _error(exc)
        return web.json_response({"saved": dict(zip(uris, flags, strict=False))})

    # --- replay ------------------------------------------------------------
    async def replay(self, request: web.Request) -> web.Response:
        """Replay numbers for ?period=week|month|year|all, in the phone's time
        zone (?tz= minutes east of UTC). Reads Spotify's latest plays first; if
        Spotify can't be reached, answers from what is already filed."""
        period = request.query.get("period", "month")
        if period not in REPLAY_PERIODS:
            raise web.HTTPBadRequest(text="period is week, month, year or all")
        try:
            tz = max(-14 * 60, min(14 * 60, int(request.query.get("tz", "0"))))
        except ValueError:
            raise web.HTTPBadRequest(text="tz is minutes east of UTC") from None
        a = request[ACCOUNT_KEY]
        stale = False
        try:
            await a.replay.sync(force=request.query.get("fresh") == "1")
        except (ApiError, ClientError, TimeoutError) as exc:
            log.info("replay sync failed: %s", exc)
            stale = True
        except Exception as exc:  # noqa: BLE001 - AuthError (not signed in) and the like
            log.info("replay sync skipped: %s", exc)
            stale = True
        body = await asyncio.to_thread(a.replay.summary, period, tz)
        if not stale:
            await a.replay.fill_artist_images(body)
        body["stale"] = stale
        return web.json_response(body, headers={"Cache-Control": "no-store"})

    # --- lyrics ------------------------------------------------------------
    async def lyrics(self, request: web.Request) -> web.Response:
        track_id = _spotify_id(request)
        a = request[ACCOUNT_KEY]

        async def query() -> Query | None:
            # The song playing now is already known; anything else is one
            # Web API call (only made when the lyrics aren't cached).
            track = a.hub.state.get("track") or {}
            if track.get("id") != track_id:
                track = shapes.track(await a.api.get(f"/tracks/{track_id}")) or {}
            if not track.get("name"):
                return None
            return Query(track["name"], track.get("artists", ""), track.get("album", ""),
                         int(track.get("ms") or 0))

        try:
            body = await self.s.lyrics.get(track_id, query)
        except ApiError as exc:
            return _error(exc)
        except LyricsUnavailable:
            return web.json_response(
                {"error": "lyrics_unavailable", "message": "The lyrics service didn't answer."},
                status=502,
            )
        # Word timings only on request: the phone doesn't light words up yet
        # (E2 waits for N8 frame numbers), and a nested array per line would
        # cost Qt 4.7's ListModel a sub-model each.
        if request.query.get("words") != "1":
            body = ttml.without_words(body)
        # Lyrics for a track never change; the phone may keep them a day.
        return web.json_response(body, headers={"Cache-Control": "private, max-age=86400"})

    # --- covers ------------------------------------------------------------
    async def _cover(self, url: str, size: int) -> bytes:
        """The cover at `url` fitted in size x size, from disk or fetched once."""
        if not is_allowed_image_url(url):
            raise web.HTTPBadRequest(text="u must be an https Spotify image URL")
        cache = self.s.images
        jpeg = await asyncio.to_thread(cache.get, url, size)
        if jpeg is None:
            try:
                source = await self.s.fetch(url)
            except (TimeoutError, UpstreamError, ClientError):
                raise web.HTTPBadGateway(text="could not fetch image") from None
            try:
                jpeg = await asyncio.to_thread(resize_to_jpeg, source, size)
            except Exception:  # noqa: BLE001 - Pillow raises many types for a bad image
                raise web.HTTPBadGateway(text="upstream sent an unreadable image") from None
            await asyncio.to_thread(cache.put, url, size, jpeg)
        return jpeg

    async def image(self, request: web.Request) -> web.Response:
        url = request.query.get("u", "")
        try:
            size = clamp_size(request.query.get("s"))
        except ValueError:
            raise web.HTTPBadRequest(text="s must be a number") from None
        jpeg = await self._cover(url, size)
        return web.Response(
            body=jpeg,
            content_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=604800"},
        )

    # --- colours from the cover (art.py) ------------------------------------
    async def mesh(self, request: web.Request) -> web.Response:
        url = request.query.get("u", "")
        try:
            width = int(request.query.get("w", "72"))
            height = int(request.query.get("h", "128"))
        except ValueError:
            raise web.HTTPBadRequest(text="w and h must be numbers") from None
        key = f"mesh:{width}x{height}:{url}"
        body = self.art.get(key)
        if body is None:
            cover = await self._cover(url, art.MESH_PX)
            try:
                body = await asyncio.to_thread(art.mesh_jpeg, cover, art.seed_of(url), width, height)
            except Exception:  # noqa: BLE001 - Pillow raises many types for a bad image
                raise web.HTTPBadGateway(text="upstream sent an unreadable image") from None
            self.art.put(key, body)
        return web.Response(
            body=body, content_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"}
        )

    async def _palette(self, url: str) -> dict[str, str]:
        key = f"palette:{url}"
        body = self.art.get(key)
        if body is None:
            cover = await self._cover(url, art.PALETTE_PX)
            try:
                body = await asyncio.to_thread(art.palette, cover)
            except Exception:  # noqa: BLE001 - Pillow raises many types for a bad image
                raise web.HTTPBadGateway(text="upstream sent an unreadable image") from None
            self.art.put(key, body)
        return body

    async def palette(self, request: web.Request) -> web.Response:
        body = await self._palette(request.query.get("u", ""))
        return web.json_response(body, headers={"Cache-Control": "public, max-age=604800"})

    async def header(self, request: web.Request) -> web.Response:
        """A page header: the cover at `w` x `h`, its foot dissolving into the
        page colour `/v1/palette` gives for the same cover (`bg`), so the
        page painted in that colour continues it without a seam. `bg=rrggbb`
        dissolves into that colour instead (the phone's light theme)."""
        url = request.query.get("u", "")
        want = request.query.get("bg", "").lower()
        if want and not re.fullmatch(r"[0-9a-f]{6}", want):
            raise web.HTTPBadRequest(text="bg is a colour as rrggbb")
        try:
            width = int(request.query.get("w", "360"))
            height = int(request.query.get("h", "360"))
            fade = float(request.query.get("fade", str(art.HEADER_FADE)))
        except ValueError:
            raise web.HTTPBadRequest(text="w, h and fade must be numbers") from None
        key = f"header:{width}x{height}:{fade:.2f}:{want}:{url}"
        body = self.art.get(key)
        if body is None:
            # The same palette the phone paints the page with, not one worked
            # out afresh from the bigger picture: they must match exactly.
            bg = f"#{want}" if want else (await self._palette(url))["bg"]
            cover = await self._cover(url, art.HEADER_PX)
            try:
                body = await asyncio.to_thread(art.header_jpeg, cover, width, height, bg, fade)
            except Exception:  # noqa: BLE001 - Pillow fails many ways on a bad image
                raise web.HTTPBadGateway(text="upstream sent an unreadable image") from None
            self.art.put(key, body)
        return web.Response(
            body=body, content_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"}
        )

    # --- live audio --------------------------------------------------------
    async def stream(self, request: web.Request) -> web.StreamResponse:
        """The phone's live audio. `test=tone` streams the phone test's tone
        (`minutes=`, default 30) instead of Spotify, so audio can be tested
        before or without a Spotify sign-in."""
        fmt = request.query.get("fmt", "pcm")
        try:
            kbps = int(request.query.get("br", "0"))
        except ValueError:
            raise web.HTTPBadRequest(text="br is a bitrate in kbit/s") from None
        if fmt != "pcm" and fmt not in ENCODINGS:
            raise web.HTTPBadRequest(text="fmt is pcm, mp3 or aac")
        if fmt != "pcm" and not self.s.config.ffmpeg:
            raise web.HTTPServiceUnavailable(text=f"{fmt.upper()} needs ffmpeg on the relay")
        tone = None
        if request.query.get("test") == "tone":
            audio = AudioHub()
            client = audio.connect(fmt, kbps)
            tone = asyncio.create_task(
                diag.feed_tone(audio, 60 * diag.tone_minutes(request.query.get("minutes"))),
                name="test-tone",
            )
        else:
            audio = request[ACCOUNT_KEY].audio
            client = audio.connect(fmt, kbps)
        resp = web.StreamResponse(
            headers={
                "Content-Type": ENCODINGS[fmt][0] if fmt != "pcm" else "application/octet-stream",
                "Cache-Control": "no-store",
                "X-Symspot-Epoch": str(client.epoch),
                "X-Symspot-Format": f"s16le;{SAMPLE_RATE};{CHANNELS}",
            }
        )
        resp.enable_chunked_encoding()
        try:
            await resp.prepare(request)
            if fmt == "pcm":
                await self._send_pcm(client, resp)
            else:
                await self._send_encoded(client, resp, _with_bitrate(ENCODINGS[fmt][1], quality.bitrate_args(fmt, kbps)))
        except (StreamClosed, ConnectionResetError, asyncio.CancelledError):
            pass
        finally:
            audio.disconnect(client)
            if tone is not None:
                tone.cancel()
        return resp

    async def _send_pcm(self, client, resp: web.StreamResponse) -> None:
        while True:
            data = await client.get()
            # Coalesce small chunks; fewer, larger writes are easier on the phone.
            while client.queued_bytes > 0 and len(data) < BYTES_PER_SECOND // 4:
                data += await client.get()
            await resp.write(data)

    async def _send_encoded(self, client, resp: web.StreamResponse, codec: list[str]) -> None:
        proc = await asyncio.create_subprocess_exec(
            self.s.config.ffmpeg, "-hide_banner", "-loglevel", "error",
            "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS), "-i", "pipe:0",
            *codec, "pipe:1",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        assert proc.stdin and proc.stdout

        async def feed() -> None:
            try:
                while True:
                    proc.stdin.write(await client.get())
                    await proc.stdin.drain()
            except (StreamClosed, BrokenPipeError, ConnectionResetError):
                pass
            finally:
                proc.stdin.close()

        feeder = asyncio.create_task(feed())
        try:
            while True:
                data = await proc.stdout.read(8192)
                if not data:
                    break
                await resp.write(data)
        finally:
            feeder.cancel()
            if proc.returncode is None:
                proc.kill()
            await proc.wait()

    # --- phone test reports (phone/TESTING.md) --------------------------------
    # --- streaming quality (quality.py) ------------------------------------------
    async def quality_get(self, request: web.Request) -> web.Response:
        a = request[ACCOUNT_KEY]
        return web.json_response(a.quality.get().describe(_is_remote(request)))

    async def quality_set(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except ValueError:
            raise web.HTTPBadRequest(text="JSON body expected") from None
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(text="JSON object expected")
        if "quality" in body and body["quality"] not in quality.QUALITIES:
            raise web.HTTPBadRequest(text="quality is auto, high or low")
        a = request[ACCOUNT_KEY]
        settings = a.quality.set(body)
        a.apply_quality(settings)
        return web.json_response(settings.describe(_is_remote(request)))

    async def diag_report(self, request: web.Request) -> web.Response:
        account_id = self.s.pairing.check(token_of(request))
        if account_id is None and not diag.is_lan_address(request.remote or ""):
            return web.json_response(
                {"error": "unpaired", "message": "Pair this phone first, or send from the home WLAN."}, status=401
            )
        sender = f"account:{account_id}" if account_id is not None else f"lan:{request.remote}"
        if (account_id is None and not self.diag_unpaired.allow()) or not self.diag_limit.allow(sender):
            return web.json_response({"error": "rate_limited", "message": "Too many reports; wait a few minutes."}, status=429)
        if request.content_length is not None and request.content_length > diag.MAX_REPORT_BYTES:
            raise web.HTTPRequestEntityTooLarge(max_size=diag.MAX_REPORT_BYTES, actual_size=request.content_length)
        raw = bytearray()
        async for chunk in request.content.iter_chunked(diag.MAX_REPORT_BYTES + 1):
            size = len(raw) + len(chunk)
            if size > diag.MAX_REPORT_BYTES:
                raise web.HTTPRequestEntityTooLarge(max_size=diag.MAX_REPORT_BYTES, actual_size=size)
            raw.extend(chunk)
        try:
            report = json.loads(raw)
        except (ValueError, RecursionError):
            raise web.HTTPBadRequest(text="not JSON") from None
        if not isinstance(report, dict):
            raise web.HTTPBadRequest(text="a JSON object, please")
        path = diag.save_report(self.s.config.config_dir / "diag", report, request.remote or "")
        log.info("phone test report from %s: %s", request.remote, diag.summary(report))
        print(f"Phone test report saved: {path}", flush=True)
        return web.json_response({"ok": True, "saved": path.name})

    # --- librespot events (hook.py) ----------------------------------------
    async def librespot_event(self, request: web.Request) -> web.Response:
        # Each account's librespot has its own key: it says whose event this is.
        key = request.headers.get("X-Hook-Key", "")
        player = None
        for account in list(self.s.live.values()):
            if secrets.compare_digest(key, account.librespot.hook_key):
                player = account.librespot
        if not is_local(request) or player is None:
            raise web.HTTPForbidden()
        try:
            event = await request.json()
        except ValueError:
            raise web.HTTPBadRequest() from None
        if isinstance(event, dict):
            await player.on_event(event)
        return web.Response(status=204)


def _tls_of(request: web.Request) -> dict[str, Any] | None:
    """The TLS version and cipher suite of this request's connection, or None
    over plain HTTP."""
    transport = request.transport
    ssl_object = transport.get_extra_info("ssl_object") if transport else None
    if ssl_object is None:
        return None
    cipher = ssl_object.cipher()
    return {"protocol": ssl_object.version(), "cipher": cipher[0] if cipher else None}
