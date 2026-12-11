"""Spotify Web API client: tokens, retries, and the calls Symspot needs.

Written against the Development Mode rules from February 2026: no batch
fetches, no artist top tracks, playlist songs via /playlists/{id}/items
(only for playlists you own or collaborate on), search pages of 10, and
saving through /me/library.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from aiohttp import ClientError, ClientSession

from . import shapes
from .auth import AuthError, SpotifyAuth
from .config import Config

log = logging.getLogger(__name__)

SEARCH_PAGE = 10  # Development Mode maximum since February 2026.
MAX_RETRY_AFTER = 8.0


class ApiError(Exception):
    """A Web API call failed. `reason` is short and safe to show the phone.

    `retry_after` is Spotify's Retry-After in seconds, when it sent one."""

    def __init__(
        self, status: int, reason: str, message: str = "", retry_after: float | None = None
    ) -> None:
        super().__init__(f"{status} {reason} {message}".strip())
        self.status = status
        self.reason = reason
        self.message = message
        self.retry_after = retry_after


# The error catalogue: every Spotify failure the phone can see, as
# (code, HTTP status to the phone). The phone turns the code into one plain
# sentence (phone/qml/js/util.js errorText) with one action. Kept here so the
# Spotify specifics stay in this module (PLAN.md risk R1).
QUOTA_EXCEEDED = "QUOTA_EXCEEDED"


def phone_error(exc: ApiError) -> tuple[str, int]:
    """What the phone is told about a failed Spotify call."""
    if exc.status == 401:
        # AuthError codes come through as the reason: a revoked token is not
        # the same as never having signed in.
        return ("signed_out" if exc.reason == "signed_out" else "not_signed_in"), 503
    if exc.status == 429:
        return ("quota_exceeded" if exc.reason == QUOTA_EXCEEDED else "rate_limited"), 503
    if exc.reason == "PREMIUM_REQUIRED":
        return "premium_required", 403
    if exc.reason == "NO_ACTIVE_DEVICE":
        return "no_device", 404
    if exc.status == 404:
        return "not_found", 404
    if exc.status == 403:
        return "not_allowed", 403
    if exc.status == 0:
        return "spotify_unreachable", 502
    return "spotify_error", 502


# How long background work (the player poller) leaves Spotify alone after a
# 429: its Retry-After, at least 10 s; a used-up quota (counted per account
# since July 2026) waits 5 minutes unless Spotify says otherwise.
QUOTA_BACKOFF_S = 300.0
MIN_BACKOFF_S = 10.0
MAX_BACKOFF_S = 3600.0


def backoff_seconds(exc: ApiError) -> float:
    default = QUOTA_BACKOFF_S if exc.reason == QUOTA_EXCEEDED else MIN_BACKOFF_S
    wait = exc.retry_after if exc.retry_after is not None else default
    return max(MIN_BACKOFF_S, min(MAX_BACKOFF_S, wait))


def error_body(exc: ApiError) -> dict[str, Any]:
    """The JSON body for a failed call: code, Spotify's message, and how long
    to wait when Spotify said so (the phone shows "try again in N s")."""
    code, _ = phone_error(exc)
    body: dict[str, Any] = {"error": code, "message": exc.message}
    if exc.retry_after is not None:
        body["retry_s"] = round(exc.retry_after)
    return body


class WebApi:
    def __init__(self, config: Config, auth: SpotifyAuth, session_getter) -> None:
        self.config = config
        self.auth = auth
        self._session_getter = session_getter
        self._me: dict[str, Any] | None = None
        # Health page: when Spotify last said "slow down", and why (S5).
        self.last_limited_ms = 0
        self.last_limited_reason = ""
        self.calls = 0

    @property
    def session(self) -> ClientSession:
        return self._session_getter()

    async def request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: Any = None,
        *,
        retry_ambiguous: bool = True,
    ) -> Any:
        url = f"{self.config.api_base}{path}"
        params = {k: v for k, v in (params or {}).items() if v is not None}
        refreshed = False
        attempts = 0
        while True:
            attempts += 1
            try:
                token = await self.auth.access_token(force_refresh=refreshed)
            except AuthError as exc:
                if exc.code == "network":
                    raise ApiError(0, "network", str(exc)) from None
                revoked = exc.code == "not_signed_in" and "revoked" in str(exc)
                raise ApiError(401, "signed_out" if revoked else exc.code) from None
            headers = {"Authorization": f"Bearer {token}"}
            self.calls += 1
            try:
                async with self.session.request(
                    method, url, params=params, json=body, headers=headers
                ) as resp:
                    status = resp.status
                    retry_after = resp.headers.get("Retry-After")
                    text = await resp.text()
            except (TimeoutError, ClientError) as exc:
                if retry_ambiguous and attempts < 2:
                    await asyncio.sleep(0.5)
                    continue
                raise ApiError(0, "network", str(exc)) from None

            if status == 401 and not refreshed:
                refreshed = True
                continue
            if status == 429:
                wait = _seconds(retry_after, default=1.0)
                err = _api_error(status, text)
                self.last_limited_ms = int(time.time() * 1000)
                self.last_limited_reason = err.reason
                # A used-up quota (July 2026) does not come back within
                # seconds: retrying only burns more of it.
                if err.reason != QUOTA_EXCEEDED and attempts < 3 and wait <= MAX_RETRY_AFTER:
                    await asyncio.sleep(wait)
                    continue
                reason = err.reason if err.reason == QUOTA_EXCEEDED else "rate_limited"
                raise ApiError(
                    429, reason, err.message or f"retry in {wait:.0f}s",
                    retry_after=wait if retry_after is not None else None,
                )
            if status >= 500 and retry_ambiguous and attempts < 2:
                await asyncio.sleep(0.5)
                continue
            if status >= 400:
                raise _api_error(status, text)
            if not text.strip():
                return None
            try:
                return json.loads(text)
            except ValueError:
                return None

    async def get(self, path: str, **params: Any) -> Any:
        return await self.request("GET", path, params)

    # --- profile -----------------------------------------------------------
    async def me(self) -> dict[str, Any]:
        if self._me is None:
            self._me = await self.get("/me") or {}
            name = self._me.get("display_name") or self._me.get("id")
            if name:
                self.auth.set_account_name(name)
        return self._me

    async def my_id(self) -> str | None:
        return (await self.me()).get("id")

    # --- player ------------------------------------------------------------
    async def player(self) -> dict[str, Any] | None:
        return await self.get("/me/player", additional_types="episode")

    async def devices(self) -> list[dict[str, Any]]:
        body = await self.get("/me/player/devices") or {}
        return [
            d
            for d in (shapes.device(x, self.config.device_name) for x in body.get("devices", []))
            if d
        ]

    async def queue(self) -> dict[str, Any]:
        body = await self.get("/me/player/queue") or {}
        return {
            "current": shapes.playable(body.get("currently_playing")),
            "items": [t for t in map(shapes.playable, body.get("queue") or []) if t][:50],
        }

    # --- browse ------------------------------------------------------------
    async def home(self) -> dict[str, Any]:
        me_id = await self.my_id()
        recent, playlists, top, albums = await asyncio.gather(
            self.get("/me/player/recently-played", limit=50),
            self.get("/me/playlists", limit=20),
            self.get("/me/top/artists", limit=10, time_range="short_term"),
            self.get("/me/albums", limit=10),
            return_exceptions=True,
        )
        sections: list[dict[str, Any]] = []
        if isinstance(recent, dict):
            jump = _recent_contexts(recent.get("items") or [])
            await self._fill_names(jump)
            if jump:
                sections.append({"id": "recent", "title": "Recently played", "items": jump})
        if isinstance(playlists, dict):
            items = [p for p in (shapes.playlist(x, me_id) for x in playlists.get("items") or []) if p]
            if items:
                sections.append({"id": "playlists", "title": "Your playlists", "items": items})
        if isinstance(top, dict):
            items = [a for a in map(shapes.artist, top.get("items") or []) if a]
            if items:
                sections.append({"id": "artists", "title": "Your top artists", "items": items})
        if isinstance(albums, dict):
            items = [a for a in (shapes.album(x.get("album")) for x in albums.get("items") or []) if a]
            if items:
                sections.append({"id": "albums", "title": "Saved albums", "items": items})
        for result in (recent, playlists, top, albums):
            if isinstance(result, ApiError) and result.status == 401:
                raise result
        return {"sections": sections, "picks": _top_picks(sections)}

    async def _fill_names(self, items: list[dict[str, Any]]) -> None:
        """Recently-played only names the context; look up playlist/artist names."""

        async def fill(item: dict[str, Any]) -> None:
            path = f"/{item['kind']}s/{item['id']}"
            params = {"fields": "name,images"} if item["kind"] == "playlist" else {}
            try:
                body = await self.get(path, **params) or {}
            except ApiError:
                return
            item["name"] = body.get("name") or item["name"]
            item["img"] = shapes.image(body.get("images")) or item["img"]

        await asyncio.gather(*(fill(i) for i in items if not i.get("name")))
        items[:] = [i for i in items if i.get("name")]

    async def my_playlists(self, offset: int = 0, limit: int = 50) -> dict[str, Any]:
        me_id = await self.my_id()
        body = await self.get("/me/playlists", limit=limit, offset=offset) or {}
        items = [p for p in (shapes.playlist(x, me_id) for x in body.get("items") or []) if p]
        return shapes.paging(items, body.get("total"), offset, limit)

    async def playlist(self, playlist_id: str, offset: int = 0, limit: int = 50) -> dict[str, Any]:
        me_id = await self.my_id()
        info = await self.get(
            f"/playlists/{playlist_id}",
            fields="id,uri,name,description,images,owner(id,display_name),collaborative,items.total,"
            "tracks.total,snapshot_id",
        )
        head = shapes.playlist(info, me_id) or {"id": playlist_id}
        out: dict[str, Any] = {"playlist": head, "items": [], "total": 0, "offset": offset, "next": None}
        if (info or {}).get("snapshot_id"):
            out["snapshot_id"] = info["snapshot_id"]
        try:
            body = await self.get(
                f"/playlists/{playlist_id}/items",
                limit=limit,
                offset=offset,
                additional_types="track,episode",
            )
        except ApiError as exc:
            if exc.status in (403, 404):
                # Followed playlists: Spotify no longer lists their songs for
                # Development Mode apps, but they can still be played.
                out["listable"] = False
                return out
            raise
        rows = []
        for i, entry in enumerate((body or {}).get("items") or []):
            item = entry.get("item") or entry.get("track")
            shaped = shapes.playable(item)
            if shaped:
                # Its place in Spotify's list, which has holes the phone never sees.
                rows.append({**shaped, "pos": offset + i})
        out.update(shapes.paging(rows, (body or {}).get("total"), offset, limit))
        out["listable"] = True
        return out

    async def playlist_snapshot(self, playlist_id: str) -> str | None:
        """Only the playlist's version tag: one small call that says whether
        a cached copy of its songs is still right (S5)."""
        body = await self.get(f"/playlists/{playlist_id}", fields="snapshot_id") or {}
        return body.get("snapshot_id")

    async def saved_shows(self, offset: int = 0, limit: int = 50) -> dict[str, Any]:
        body = await self.get("/me/shows", limit=limit, offset=offset) or {}
        items = [s for s in (shapes.show(x.get("show")) for x in body.get("items") or []) if s]
        return shapes.paging(items, body.get("total"), offset, limit)

    async def show(self, show_id: str, offset: int = 0, limit: int = 50) -> dict[str, Any]:
        """A podcast and a page of its episodes, newest first. The header
        is fetched with the first page only (the phone reads it there)."""
        info = await self.get(f"/shows/{show_id}") if offset == 0 else None
        head = shapes.show(info) if info else None
        body = await self.get(f"/shows/{show_id}/episodes", limit=limit, offset=offset) or {}
        stand_in = info or {"name": "", "images": []}
        rows = [x for x in (shapes.episode(e, stand_in) for e in body.get("items") or []) if x]
        out = shapes.paging(rows, body.get("total"), offset, limit)
        if head:
            out["show"] = head
        return out

    async def album(self, album_id: str) -> dict[str, Any]:
        body = await self.get(f"/albums/{album_id}") or {}
        head = shapes.album(body) or {"id": album_id}
        tracks_page = body.get("tracks") or {}
        raw = list(tracks_page.get("items") or [])
        offset = len(raw)
        total = tracks_page.get("total") or len(raw)
        while offset < total and offset < 500:
            more = await self.get(f"/albums/{album_id}/tracks", limit=50, offset=offset) or {}
            batch = more.get("items") or []
            if not batch:
                break
            raw.extend(batch)
            offset += len(batch)
        rows = []
        for t in raw:
            # Album track objects carry no album; give them this one for art.
            t = dict(t, album={"id": body.get("id"), "name": body.get("name"), "images": body.get("images")})
            shaped = shapes.track(t)
            if shaped:
                shaped["number"] = int(t.get("track_number") or 0)
                shaped["disc"] = int(t.get("disc_number") or 1)
                rows.append(shaped)
        head["label"] = body.get("label") or ""
        return {"album": head, "items": rows}

    async def artist(self, artist_id: str) -> dict[str, Any]:
        info, albums, singles = await asyncio.gather(
            self.get(f"/artists/{artist_id}"),
            self.get(f"/artists/{artist_id}/albums", include_groups="album", limit=50),
            self.get(f"/artists/{artist_id}/albums", include_groups="single,compilation", limit=50),
        )
        return {
            "artist": shapes.artist(info) or {"id": artist_id},
            "albums": [a for a in map(shapes.album, (albums or {}).get("items") or []) if a],
            "singles": [a for a in map(shapes.album, (singles or {}).get("items") or []) if a],
        }

    async def liked(self, offset: int = 0, limit: int = 50) -> dict[str, Any]:
        body = await self.get("/me/tracks", limit=limit, offset=offset) or {}
        rows = [t for t in (shapes.track(x.get("track")) for x in body.get("items") or []) if t]
        return shapes.paging(rows, body.get("total"), offset, limit)

    async def saved_albums(self, offset: int = 0, limit: int = 50) -> dict[str, Any]:
        body = await self.get("/me/albums", limit=limit, offset=offset) or {}
        rows = [a for a in (shapes.album(x.get("album")) for x in body.get("items") or []) if a]
        return shapes.paging(rows, body.get("total"), offset, limit)

    async def history(self, limit: int = 50) -> dict[str, Any]:
        """Songs played lately, newest first (BitChord's HistoryScreen). A song
        played twice in a row is listed once: a repeat isn't news, and the
        list doubles as a queue to play again."""
        body = await self.get("/me/player/recently-played", limit=limit) or {}
        rows: list[dict[str, Any]] = []
        for item in body.get("items") or []:
            row = shapes.track(item.get("track"))
            if not row or (rows and rows[-1]["uri"] == row["uri"]):
                continue
            row["played_at"] = item.get("played_at") or ""
            rows.append(row)
        return {"items": rows, "total": len(rows), "next": None}

    async def followed_artists(self, after: str | None = None, limit: int = 50) -> dict[str, Any]:
        body = (await self.get("/me/following", type="artist", limit=limit, after=after) or {}).get(
            "artists"
        ) or {}
        rows = [a for a in map(shapes.artist, body.get("items") or []) if a]
        cursor = (body.get("cursors") or {}).get("after")
        return {"items": rows, "total": body.get("total", len(rows)), "after": cursor}

    async def search(self, query: str, kind: str = "all", offset: int = 0) -> dict[str, Any]:
        kinds = ["track", "artist", "album", "playlist", "show"] if kind == "all" else [kind]
        body = await self.get(
            "/search", q=query, type=",".join(kinds), limit=SEARCH_PAGE, offset=offset
        ) or {}
        me_id = await self.my_id()
        mappers = {
            "track": shapes.track,
            "artist": shapes.artist,
            "album": shapes.album,
            "playlist": lambda p: shapes.playlist(p, me_id),
            "show": shapes.show,
        }
        out: dict[str, Any] = {"query": query, "offset": offset}
        for k in kinds:
            page = body.get(f"{k}s") or {}
            out[f"{k}s"] = shapes.paging(
                [x for x in map(mappers[k], page.get("items") or []) if x],
                page.get("total"),
                offset,
                SEARCH_PAGE,
            )
        return out

    async def is_saved(self, uris: list[str]) -> list[bool]:
        if not uris:
            return []
        body = await self.get("/me/library/contains", uris=",".join(uris[:40]))
        return [bool(x) for x in body] if isinstance(body, list) else [False] * len(uris)

    async def set_saved(self, uris: list[str], saved: bool) -> None:
        await self.request("PUT" if saved else "DELETE", "/me/library", {"uris": ",".join(uris[:40])})

    # --- playlists you own (scopes playlist-modify-public/-private) ----------
    async def playlist_add(self, playlist_id: str, uris: list[str]) -> None:
        await self.request(
            "POST", f"/playlists/{playlist_id}/items", body={"uris": uris[:100]}, retry_ambiguous=False
        )

    async def playlist_remove(self, playlist_id: str, uris: list[str]) -> None:
        # Feb 2026: the body's list is "items" (it was "tracks"). Removes
        # every copy of each song in the playlist.
        await self.request(
            "DELETE", f"/playlists/{playlist_id}/items", body={"items": [{"uri": u} for u in uris[:100]]}
        )

    async def playlist_move(self, playlist_id: str, start: int, to: int) -> None:
        """One song from place `start` to place `to`, both counted before the move."""
        await self.request("PUT", f"/playlists/{playlist_id}/items", retry_ambiguous=False, body={
            "range_start": start, "range_length": 1, "insert_before": to if to < start else to + 1})

    async def create_playlist(self, name: str, public: bool = False) -> dict[str, Any]:
        # Feb 2026: POST /me/playlists replaced /users/{id}/playlists.
        me_id = await self.my_id()
        body = await self.request(
            "POST", "/me/playlists", body={"name": name, "public": public}, retry_ambiguous=False
        ) or {}
        return shapes.playlist(body, me_id) or {}


def _top_picks(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Home's lead cards: the first thing of each kind, with why it is there. Made from what
    Home has already asked for, so they cost no Spotify call."""
    first = {s["id"]: s["items"] for s in sections}
    out: list[dict[str, Any]] = []
    for kind, why in (("recent", "Jump back in"), ("artists", "Your top artist"), ("albums", "Saved lately"),
                      ("playlists", "Your playlist"), ("artists", "You play them a lot")):
        for item in first.get(kind, []):
            if item.get("img") and item["uri"] not in {p["uri"] for p in out}:
                out.append({**item, "why": why})
                break
    return out if len(out) > 1 else []


def _recent_contexts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Recently played tracks folded into the albums/playlists they came from."""
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for entry in items:
        t = entry.get("track") or {}
        ctx = entry.get("context") or {}
        uri = ctx.get("uri") or ""
        kind = ctx.get("type") or ""
        if kind == "album" or not uri:
            shaped = shapes.album(t.get("album"))
            if not shaped or shaped["uri"] in seen:
                continue
            seen.add(shaped["uri"])
            out.append(shaped)
        elif uri not in seen and kind in ("playlist", "artist"):
            seen.add(uri)
            # Recently-played gives only the context URI. Show it with the
            # track's art; the phone loads the real name when opened.
            ident = uri.rsplit(":", 1)[-1]
            out.append(
                {
                    "kind": kind,
                    "id": ident,
                    "uri": uri,
                    "name": "",
                    "hint": t.get("name") or "",
                    "artists": shapes.artist_names(t.get("artists")),
                    "img": shapes.image((t.get("album") or {}).get("images")),
                }
            )
        if len(out) >= 12:
            break
    return out


def _seconds(value: str | None, default: float) -> float:
    try:
        return max(0.0, float(value)) if value is not None else default
    except ValueError:
        return default


def _api_error(status: int, text: str) -> ApiError:
    reason, message = "http_error", ""
    try:
        body = json.loads(text)
        err = body.get("error") if isinstance(body, dict) else None
        if isinstance(err, dict):
            message = str(err.get("message") or "")
            reason = str(err.get("reason") or reason)
        elif isinstance(err, str):
            message = str(body.get("error_description") or err)
    except ValueError:
        pass
    if status == 404 and reason == "http_error" and "device" in message.lower():
        reason = "NO_ACTIVE_DEVICE"
    if status == 403 and "premium" in message.lower():
        reason = "PREMIUM_REQUIRED"
    # July 2026: quota counted per account; the 429 body names it. The exact
    # wording was not seen live, so match the reason or the word.
    if status == 429 and (reason.upper() == QUOTA_EXCEEDED or "quota" in message.lower()):
        reason = QUOTA_EXCEEDED
    return ApiError(status, reason, message)
