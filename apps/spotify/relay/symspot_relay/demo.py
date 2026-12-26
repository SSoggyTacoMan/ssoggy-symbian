"""Demo mode: the real relay against a made-up Spotify, LRCLIB and cover server.

`python -m symspot_relay --demo` serves the phone app (and the desktop UI harness in
tools/uiharness) with a small library, a queue, two devices, synced lyrics and generated covers,
with no Spotify account, network or librespot. Nothing here is ever used outside demo mode.

The fake answers the same paths and JSON shapes the relay's Web API client asks for (webapi.py);
it is not a full Spotify: writes are accepted and mostly ignored, apart from play/pause/next.
"""

from __future__ import annotations

import hashlib
import io
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from aiohttp import web
from PIL import Image, ImageDraw

from .auth import SCOPES

ME = "demo_user"
CLIENT_ID = "0" * 32
COVER_HOST = "https://i.scdn.co/image/"
LIKED = (0, 2, 5, 7, 9)  # song indexes in the demo library

ARTISTS = [
    ("Nokia Tune Orchestra", "nto"),
    ("The Belle Lights", "bel"),
    ("Symbian Sunrise", "sun"),
]
ALBUMS = [
    ("Ringing Tones", 0, "rin"),
    ("Pure Font", 1, "pur"),
    ("Anna, Belle and Carla", 2, "abc"),
]
SONGS = [
    # title, album index, seconds, explicit
    ("Grande Valse", 0, 212, False),
    ("Keypad Hymn", 0, 187, False),
    ("Swipe to Unlock", 1, 241, True),
    ("Homescreen Widgets", 1, 198, False),
    ("A Very Long Song Title That Has To Scroll On The Small Screen", 1, 305, False),
    ("Ovi Store Blues", 2, 176, False),
    ("Qt Quick", 2, 163, False),
    ("Five Eighty Mhz", 2, 229, False),
    ("Twelve Megapixels", 0, 254, False),
    ("Xenon Flash", 1, 201, True),
    ("Pentaband", 2, 188, False),
    ("HDMI Out", 0, 215, False),
]
# A podcast (S6): name, publisher, then episodes (title, minutes, resume
# minute or None, fully played).
SHOW = ("Belle Radio", "The Symbian Society")
EPISODES = [
    ("Why the N8 still matters", 48, 31, False),
    ("Qt Quick 1.1, the good parts", 62, None, False),
    ("Pentaband explained", 37, None, True),
]
LYRICS = [
    (0, ""),
    (4000, "Press the green key and the night begins"),
    (9000, "A melody from eighteen ninety-two"),
    (14500, "Every phone in the room sings along"),
    (20000, ""),
    (26000, "Grande valse, grande valse"),
    (31000, "Ringing out across the square"),
    (36500, "Somebody answer, somebody answer"),
    (42000, "Before the battery dies"),
]


def _id(prefix: str, n: int) -> str:
    """A 22-character base-62 id, as Spotify's (the relay refuses anything else).
    The number is zero-padded to a fixed width first: right-padding alone would
    make n=1 and n=10 the same id ("tr1" + zeros == "tr10" + zeros)."""
    return "".join(c for c in prefix + str(n).zfill(6) if c.isalnum()).ljust(22, "0")[:22]


def cover_url(key: str) -> str:
    return COVER_HOST + hashlib.sha256(key.encode()).hexdigest()[:24]


def _artist(i: int) -> dict[str, Any]:
    name, key = ARTISTS[i]
    return {"id": _id("ar" + key, i), "uri": f"spotify:artist:{_id('ar' + key, i)}", "name": name,
            "images": [{"url": cover_url("artist" + key), "width": 640, "height": 640}],
            "followers": {"total": 1200 * (i + 1)}, "genres": ["nokia pop"]}


def _album(i: int, with_tracks: bool = False) -> dict[str, Any]:
    name, artist, key = ALBUMS[i]
    album = {
        "id": _id("al" + key, i), "uri": f"spotify:album:{_id('al' + key, i)}", "name": name,
        "album_type": "album", "release_date": f"201{i}-05-0{i + 1}", "total_tracks": 4,
        "artists": [{"id": _artist(artist)["id"], "name": ARTISTS[artist][0]}],
        "images": [{"url": cover_url("album" + key), "width": 640, "height": 640}],
    }
    if with_tracks:
        items = [_track(n, album_ref=False) for n, s in enumerate(SONGS) if s[1] == i]
        album["tracks"] = {"items": items, "total": len(items)}
    return album


def _track(n: int, album_ref: bool = True) -> dict[str, Any]:
    title, album, seconds, explicit = SONGS[n % len(SONGS)]
    artist = ALBUMS[album][1]
    track = {
        "id": _id("tr", n), "uri": f"spotify:track:{_id('tr', n)}", "name": title, "type": "track",
        "duration_ms": seconds * 1000, "explicit": explicit, "is_playable": True, "track_number": n + 1,
        "artists": [{"id": _artist(artist)["id"], "name": ARTISTS[artist][0]}],
    }
    if album_ref:
        track["album"] = {k: v for k, v in _album(album).items() if k != "tracks"}
    return track


PLAYLISTS = [
    ("pl_mine", "Morning on the N8", ME, [0, 2, 4, 6, 8]),
    ("pl_road", "Road trip", ME, [1, 3, 5, 7, 9, 11]),
    ("pl_other", "Belle Classics", "nokia", list(range(12))),
]


def _show() -> dict[str, Any]:
    sid = _id("show", 0)
    return {"id": sid, "uri": f"spotify:show:{sid}", "name": SHOW[0], "publisher": SHOW[1],
            "images": [{"url": cover_url("show0"), "width": 640}], "total_episodes": len(EPISODES),
            "description": "Talk about phones that were ahead of their time."}


def _episode(k: int) -> dict[str, Any]:
    title, minutes, resume, done = EPISODES[k]
    eid = _id("ep", k)
    return {"id": eid, "uri": f"spotify:episode:{eid}", "name": title, "type": "episode",
            "duration_ms": minutes * 60_000, "release_date": f"2026-12-0{9 - 3 * k}",
            "images": [], "resume_point": {"resume_position_ms": (resume or 0) * 60_000, "fully_played": done}}


def _playlist(i: int, full: bool = False) -> dict[str, Any]:
    key, name, owner, songs = PLAYLISTS[i]
    pid = _id(key, i)
    body = {"id": pid, "uri": f"spotify:playlist:{pid}", "name": name, "description": "",
            "owner": {"id": owner, "display_name": "You" if owner == ME else "Nokia"},
            "images": [{"url": cover_url("playlist" + key), "width": 640, "height": 640}],
            "items": {"total": len(songs)}, "snapshot_id": f"snap-{i}-1"}
    if full:
        body["items"] = {"total": len(songs), "items": [{"item": _track(n)} for n in songs]}
    return body


@dataclass
class DemoSpotify:
    """Spotify's accounts service and Web API, made up (see module docstring)."""

    playing: bool = True
    current: int = 0
    progress_ms: int = 61_000
    device: str = "n8"
    volume: int = 70
    shuffle: bool = False
    repeat: str = "off"
    calls: list[tuple[str, str]] = field(default_factory=list)
    # "METHOD /path" -> (status, json body, headers): the next such call fails (tests, error screens).
    fail_next: dict[str, tuple[int, dict, dict]] = field(default_factory=dict)

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_post("/api/token", self.token)
        app.router.add_route("*", "/v1/{path:.*}", self.api)
        # LRCLIB (lyrics.py asks /api/get, then /api/search)
        app.router.add_get("/lrclib/api/get", self.lrclib_get)
        app.router.add_get("/lrclib/api/search", self.lrclib_search)
        # BetterLyrics (wordlyrics.py): the same song as a word-timed duet. The other two
        # word sources have nothing here (404).
        app.router.add_get("/better/getLyrics", self.betterlyrics_get)
        return app

    # aiohttp handlers must be coroutines, even when nothing here awaits.
    async def token(self, request: web.Request) -> web.Response:  # NOSONAR
        return web.json_response({"access_token": "demo-access-" + secrets.token_hex(4),
                                  "refresh_token": "demo-refresh", "expires_in": 3600,
                                  "scope": "user-read-playback-state streaming"})

    def devices(self) -> list[dict[str, Any]]:
        return [
            {"id": "n8", "name": "N8", "type": "Smartphone", "volume_percent": self.volume,
             "is_active": self.device == "n8", "is_restricted": False, "supports_volume": True},
            {"id": "living", "name": "Living room", "type": "Speaker", "volume_percent": 40,
             "is_active": self.device == "living", "is_restricted": False, "supports_volume": True},
        ]

    def player(self) -> dict[str, Any]:
        device = next(d for d in self.devices() if d["id"] == self.device)
        return {"is_playing": self.playing, "progress_ms": self.progress_ms, "item": _track(self.current),
                "device": device, "shuffle_state": self.shuffle, "repeat_state": self.repeat,
                "context": {"uri": f"spotify:playlist:{_id('pl_mine', 0)}"}, "currently_playing_type": "track"}

    # aiohttp handlers must be coroutines, even when nothing here awaits.
    async def api(self, request: web.Request) -> web.Response:  # NOSONAR
        path = "/" + request.match_info["path"]
        key = f"{request.method} {path}"
        self.calls.append((request.method, path))
        if key in self.fail_next:
            status, body, headers = self.fail_next.pop(key)
            return web.json_response(body, status=status, headers=headers)
        if request.method != "GET":
            body: dict[str, Any] = {}
            if request.content_length:
                try:
                    body = await request.json()
                except ValueError:
                    body = {}
            return self.command(request.method, path, request.query, body)
        return self.read(path, request.query)

    def command(self, method: str, path: str, q, body: dict[str, Any] | None = None) -> web.Response:
        if path == "/me/player/play":
            self.playing = True
        elif path == "/me/player/pause":
            self.playing = False
        elif path == "/me/player/next":
            self.current, self.progress_ms = (self.current + 1) % len(SONGS), 0
        elif path == "/me/player/previous":
            self.current, self.progress_ms = (self.current - 1) % len(SONGS), 0
        elif path == "/me/player/seek":
            self.progress_ms = int(q.get("position_ms", 0))
        elif path == "/me/player/volume":
            self.volume = int(q.get("volume_percent", self.volume))
        elif path == "/me/player/shuffle":
            self.shuffle = q.get("state") == "true"
        elif path == "/me/player/repeat":
            self.repeat = q.get("state", "off")
        elif path == "/me/player" and method == "PUT":
            ids = (body or {}).get("device_ids") or []
            device = ids[0] if ids else q.get("device_id", "n8")
            self.device = device if any(d["id"] == device for d in self.devices()) else "n8"
        elif method == "POST" and path == "/me/playlists":
            new_id = "n" * 22
            return web.json_response(
                {**_playlist(0), "id": new_id, "uri": f"spotify:playlist:{new_id}", "name": "New playlist"},
                status=201)
        elif method == "POST" and path.endswith("/items"):
            return web.json_response({"snapshot_id": "snap-new"}, status=201)
        return web.Response(status=204)

    def read(self, path: str, q) -> web.Response:
        fixed = self._fixed_reads(q).get(path)
        return fixed() if fixed else self._read_by_id(path, q)

    def _fixed_reads(self, q) -> dict[str, Callable[[], web.Response]]:
        j = web.json_response
        return {
            "/me": lambda: j({"id": ME, "display_name": "Demo", "product": "premium"}),
            "/me/player": lambda: j(self.player()),
            "/me/player/devices": lambda: j({"devices": self.devices()}),
            "/me/player/queue": lambda: j(self._queue()),
            "/me/player/recently-played": lambda: j(self._recently_played()),
            "/me/playlists": lambda: j({"total": len(PLAYLISTS), "items": [_playlist(i) for i in range(len(PLAYLISTS))]}),
            "/me/top/artists": lambda: j({"items": [_artist(i) for i in range(len(ARTISTS))]}),
            "/me/albums": lambda: j({"total": len(ALBUMS),
                                     "items": [{"album": _album(i, True)} for i in range(len(ALBUMS))]}),
            "/me/tracks": lambda: j({"total": len(LIKED), "items": [
                {"track": _track(n), "added_at": "2026-12-01T00:00:00Z"} for n in LIKED]}),
            "/me/following": lambda: j({"artists": {"items": [_artist(i) for i in range(len(ARTISTS))],
                                                    "total": len(ARTISTS), "cursors": {"after": None}}}),
            "/me/library/contains": lambda: j(self._contains(q)),
            "/search": lambda: j(self._search(q)),
            "/me/shows": lambda: j({"total": 1, "items": [{"show": _show()}]}),
            f"/shows/{_id('show', 0)}": lambda: j(_show()),
            f"/shows/{_id('show', 0)}/episodes": lambda: j({"total": len(EPISODES),
                                                            "items": [_episode(k) for k in range(len(EPISODES))]}),
        }

    def _queue(self) -> dict[str, Any]:
        upcoming = [(self.current + k) % len(SONGS) for k in range(1, 7)]
        return {"currently_playing": _track(self.current), "queue": [_track(n) for n in upcoming]}

    @staticmethod
    def _recently_played() -> dict[str, Any]:
        context = {"uri": f"spotify:playlist:{_id('pl_road', 1)}", "type": "playlist"}
        return {"items": [{"track": _track(n), "played_at": f"2026-12-10T0{n % 10}:00:00Z", "context": context}
                          for n in (3, 3, 5, 1, 7, 2)]}

    @staticmethod
    def _contains(q) -> list[bool]:
        uris = [u for u in q.get("uris", "").split(",") if u]
        liked = {_track(n)["uri"] for n in LIKED}
        return [u in liked for u in uris]

    @staticmethod
    def _search(q) -> dict[str, Any]:
        words = q.get("q", "").lower().split()
        tracks = [_track(n) for n, s in enumerate(SONGS) if not words or any(w in s[0].lower() for w in words)]
        limit = min(int(q.get("limit", 10)), 10)  # Spotify's Feb 2026 maximum
        offset = max(0, int(q.get("offset", 0)))

        def page(items: list[dict[str, Any]]) -> dict[str, Any]:
            return {"total": len(items), "items": items[offset:offset + limit]}

        return {"tracks": page(tracks),
                "artists": page([_artist(i) for i in range(3)]),
                "albums": page([_album(i) for i in range(3)]),
                "playlists": page([_playlist(i) for i in range(3)]),
                "shows": page([_show()])}

    def _read_by_id(self, path: str, q) -> web.Response:
        for pattern, handler in (
            (r"/tracks/(\w+)", self._track_by_id),
            (r"/albums/(\w+)(/tracks)?", self._album_by_id),
            (r"/artists/(\w+)(/albums)?", lambda m: self._artist_by_id(m, q)),
            (r"/playlists/(\w+)(/items)?", self._playlist_by_id),
        ):
            m = re.fullmatch(pattern, path)
            if m:
                return handler(m)
        return self.not_found()

    @staticmethod
    def _index_of(count: int, ident: str, id_of: Callable[[int], str]) -> int | None:
        return next((k for k in range(count) if id_of(k) == ident), None)

    def _track_by_id(self, m) -> web.Response:
        n = self._index_of(len(SONGS), m.group(1), lambda k: _id("tr", k))
        return web.json_response(_track(n)) if n is not None else self.not_found()

    def _album_by_id(self, m) -> web.Response:
        i = self._index_of(len(ALBUMS), m.group(1), lambda k: _album(k)["id"])
        if i is None:
            return self.not_found()
        album = _album(i, True)
        return web.json_response(album["tracks"] if m.group(2) else album)

    def _artist_by_id(self, m, q) -> web.Response:
        i = self._index_of(len(ARTISTS), m.group(1), lambda k: _artist(k)["id"])
        if i is None:
            return self.not_found()
        if not m.group(2):
            return web.json_response(_artist(i))
        group = q.get("include_groups", "album")
        items = [_album(k) for k in range(len(ALBUMS)) if ALBUMS[k][1] == i and group == "album"]
        return web.json_response({"items": items, "total": len(items)})

    def _playlist_by_id(self, m) -> web.Response:
        i = self._index_of(len(PLAYLISTS), m.group(1), lambda k: _playlist(k)["id"])
        if i is None:
            return self.not_found()
        body = _playlist(i, True)
        if not m.group(2):
            return web.json_response(body)
        if PLAYLISTS[i][2] != ME:
            # Feb 2026: items of playlists you don't own are forbidden in dev mode.
            return web.json_response({"error": {"status": 403, "message": "Forbidden"}}, status=403)
        return web.json_response(body["items"])

    @staticmethod
    def not_found() -> web.Response:
        return web.json_response({"error": {"status": 404, "message": "Not found"}}, status=404)

    # --- LRCLIB ---------------------------------------------------------------
    @staticmethod
    def _lrc() -> str:
        return "\n".join(f"[{t // 60000:02d}:{t // 1000 % 60:02d}.{t % 1000 // 10:02d}]{x}" for t, x in LYRICS)

    # aiohttp handlers must be coroutines, even when nothing here awaits.
    async def lrclib_get(self, request: web.Request) -> web.Response:  # NOSONAR
        title = request.query.get("track_name", "")
        if title.startswith("Ovi"):
            return web.json_response({"code": 404, "name": "TrackNotFound"}, status=404)
        return web.json_response({"id": 1, "trackName": title, "artistName": request.query.get("artist_name", ""),
                                  "instrumental": title == "Pentaband", "plainLyrics": "",
                                  "syncedLyrics": None if title == "Pentaband" else self._lrc()})

    @staticmethod
    def _ttml() -> str:
        lines = []
        sung = [(t, x) for t, x in LYRICS if x]
        for i, (t, text) in enumerate(sung):
            words = text.split()
            step = 2.4 / len(words)
            spans = " ".join(f'<span begin="{t / 1000 + k * step:.3f}" end="{t / 1000 + (k + 1) * step:.3f}">{w}</span>'
                             for k, w in enumerate(words))
            if i == 1:
                spans += f' <span ttm:role="x-bg"><span begin="{t / 1000 + 2.4}" end="{t / 1000 + 3}">(ring ring)</span></span>'
            lines.append(f'<p begin="{t / 1000}" end="{t / 1000 + 3}" ttm:agent="v{1 + i // 2 % 2}">{spans}</p>')
        return "<tt><body><div>" + "".join(lines) + "</div></body></tt>"

    # aiohttp handlers must be coroutines, even when nothing here awaits.
    async def betterlyrics_get(self, request: web.Request) -> web.Response:  # NOSONAR
        if request.query.get("s", "").startswith(("Ovi", "Pentaband")):
            return web.json_response({"error": "not found"}, status=404)
        return web.json_response({"ttml": self._ttml()})

    # aiohttp handlers must be coroutines, even when nothing here awaits.
    async def lrclib_search(self, request: web.Request) -> web.Response:  # NOSONAR
        return web.json_response([])


def cover_png(url: str, size: int = 640) -> bytes:
    """A generated cover for a demo image URL: a colour from the URL, a darker band and a dot."""
    digest = hashlib.sha256(url.encode()).digest()
    base = (60 + digest[0] % 180, 60 + digest[1] % 180, 60 + digest[2] % 180)
    img = Image.new("RGB", (size, size), base)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, int(size * 0.62), size, size], fill=tuple(c // 2 for c in base))
    r = size // 6
    cx, cy = size // 3 + digest[3] % (size // 3), size // 3
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(240, 240, 240))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


# The relay awaits its image fetcher, so this stand-in is a coroutine too.
async def demo_fetch(url: str) -> bytes:  # NOSONAR
    """The relay's image fetcher in demo mode: no network."""
    return cover_png(url)


def sign_in(services, account=None) -> None:
    """Pretend the setup page's Spotify sign-in happened (demo only)."""
    account = account or services.main
    account.auth.settings.update(client_id=CLIENT_ID)
    account.auth.tokens.save({"refresh_token": "demo-refresh", "scope": " ".join(SCOPES)})


def pair_phone(services, name: str = "N8 (demo)") -> str:
    """Pair one phone without the setup page; returns its token (demo only)."""
    req = services.pairing.request(name, "127.0.0.1")
    services.pairing.approve(req.id)
    return services.pairing.status(req.id)["token"]


async def start_upstream(host: str = "127.0.0.1", port: int = 0) -> tuple[DemoSpotify, web.AppRunner, str]:
    """Serve the fake Spotify + LRCLIB on loopback; returns it, its runner and its base URL."""
    fake = DemoSpotify()
    runner = web.AppRunner(fake.app())
    await runner.setup()
    site = web.TCPSite(runner, host, port)
    await site.start()
    bound = runner.addresses[0][1]
    # Loopback demo upstream: there is no certificate to check.
    return fake, runner, f"http://{host}:{bound}"  # NOSONAR


def demo_config(config, base: str, state_dir):
    """`config` pointed at the demo upstream, with its own state directory and no librespot."""
    import dataclasses
    from pathlib import Path

    state_dir = Path(state_dir)
    return dataclasses.replace(
        config, accounts_base=base, api_base=base + "/v1", lrclib_base=base + "/lrclib/api",
        word_lyrics=True, betterlyrics_base=base + "/better", binilyrics_base=base + "/bini",
        lyricsplus_mirrors=(base + "/plus",),
        cache_dir=state_dir / "cache", config_dir=state_dir / "config", librespot=None, tls_port=0,
        public_url="",
    )
