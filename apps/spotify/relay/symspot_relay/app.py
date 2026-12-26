"""Assemble the relay: accounts, shared services, routes and background tasks.

The relay is shared (HTTPS key, phone pairing, cover cache, the account
list); each account has its own Spotify side (sign-in, Web API, player
state, librespot and its audio). On the LAN there is one account, "main";
with a public setup site, people make their own (see accounts.py).
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import logging
import shutil
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, web

from . import tls
from .accounts import MAIN, UNUSED_TTL, Accounts, account_dir
from .api import (
    SERVICES_KEY,
    PhoneApi,
    TtlCache,
    UpstreamError,
    card_response,
    require_pairing,
    token_of,
)
from .audio import AudioHub
from .auth import SpotifyAuth
from .card import CardShelf
from .commands import Commands
from .config import Config
from .discovery import start_discovery
from .images import MAX_SOURCE_BYTES, ImageCache
from .librespot import Librespot
from .lyrics import LrcLib, Lyrics, LyricsCache, LyricsChoice, Source
from .pairing import Pairing
from .quality import QualitySettings, QualityStore
from .replay import ReplayLog
from .scrobble import Scrobbler
from .setup import SetupRoutes
from .sleep import SleepTimer
from .state import PlayerSync, StateHub
from .store import JsonStore
from .webapi import WebApi
from .wordlyrics import BetterLyrics, BiniLyrics, LyricsPlus

log = logging.getLogger(__name__)

Fetcher = Callable[[str], Awaitable[bytes]]

__all__ = ["SERVICES_KEY", "Account", "Services", "UpstreamError", "create_app", "create_public_app"]


class Account:
    """One person's Spotify side of the relay."""

    def __init__(self, account_id: str, config: Config, get_session) -> None:
        self.id = account_id
        self.config = config
        self.auth = SpotifyAuth(config, get_session)
        self.api = WebApi(config, self.auth, get_session)
        self.hub = StateHub()
        self.sync = PlayerSync(self.hub, self.api, config.device_name)
        self.audio = AudioHub()
        self.quality = QualityStore(JsonStore(config.config_dir / "quality.json"))
        self.apply_quality(self.quality.get())
        self.lyrics_choice = LyricsChoice(JsonStore(config.config_dir / "lyrics.json"))
        self.librespot = Librespot(
            config, self.audio, self.hub, self.sync, f"http://127.0.0.1:{config.port}/internal/event"
        )
        self.commands = Commands(self.api, self.hub, self.sync, self.librespot)
        self.sleep = SleepTimer(self.hub, self.commands)
        self.commands.sleep = self.sleep
        # Listening history for the Replay page (replay.py).
        self.replay = ReplayLog(config.config_dir / "replay", self.api)
        self.scrobbler = Scrobbler(self.hub, JsonStore(config.config_dir / "scrobble.json"),
                                   JsonStore(config.config_dir / "scrobble-queue.json"), config, get_session)
        self.cache = TtlCache()  # browse results for the phone
        self.running = False

    def apply_quality(self, settings: QualitySettings) -> None:
        self.audio.configure(settings.lead_s, settings.max_behind_s)

    def start(self) -> None:
        self.sync.start()
        self.librespot.start()
        self.replay.start()
        self.scrobbler.start()
        self.running = True

    async def stop(self) -> None:
        # Puts back any volume a fade took away, and ends the timer's task.
        await self.sleep.cancel()
        if self.running:
            await self.scrobbler.stop()
            await self.replay.stop()
            await self.librespot.stop()
            await self.sync.stop()
            self.running = False


@dataclass
class Services:
    config: Config
    session: ClientSession | None = None
    fetch: Fetcher | None = None
    # Start each account's background work (player poller, librespot)?
    background: bool = True
    pairing: Pairing = field(init=False)
    accounts: Accounts = field(init=False)
    images: ImageCache = field(init=False)
    lyrics: Lyrics = field(init=False)
    cards: CardShelf = field(init=False, default_factory=CardShelf)
    live: dict[str, Account] = field(init=False, default_factory=dict)
    # The HTTPS certificate's files and SHA-1 fingerprint (empty without TLS).
    tls_files: tuple[Path, Path] | None = field(init=False, default=None)
    tls_fingerprint: str = field(init=False, default="")
    tls_fingerprint_sha1: str = field(init=False, default="")
    _started: bool = field(init=False, default=False)

    def __post_init__(self) -> None:
        c = self.config
        if c.tls_port:
            self.tls_files = tls.ensure_certificate(c.tls_dir)
            self.tls_fingerprint = tls.fingerprint(self.tls_files[0])
            self.tls_fingerprint_sha1 = tls.fingerprint_sha1(self.tls_files[0])
        self.pairing = Pairing(JsonStore(c.config_dir / "phones.json"))
        self.accounts = Accounts(JsonStore(c.config_dir / "accounts.json"), c.max_accounts)
        if not c.public_url:
            self.accounts.ensure_main()
        self.images = ImageCache(c.cache_dir / "img", c.image_cache_bytes)
        self.lyrics = Lyrics(LyricsCache(c.cache_dir / "lyrics"), self._lyrics_sources())
        if self.fetch is None:
            self.fetch = self._fetch_image
        for account_id in self.accounts.all():
            self._load(account_id)

    def _lyrics_sources(self) -> list[Source]:
        c = self.config

        def session() -> ClientSession | None:
            return self.session

        sources: list[Source] = [LrcLib(c.lrclib_base, session)]
        if c.word_lyrics:
            # BitChord's order: the one that matches the recording, then the steadiest host.
            sources[:0] = [BiniLyrics(c.binilyrics_base, session), BetterLyrics(c.betterlyrics_base, session),
                           LyricsPlus(c.lyricsplus_mirrors, session)]
        return sources

    # --- accounts -------------------------------------------------------------
    @property
    def main(self) -> Account:
        """The LAN relay's single account."""
        return self.live[MAIN]

    def account(self, account_id: str | None) -> Account | None:
        return self.live.get(account_id) if account_id else None

    def signing_in_player(self) -> Account | None:
        """The account whose player sign-in is waiting on librespot's
        callback port (one at a time: they all use the same port)."""
        for account in self.live.values():
            if account.librespot.status == "logging_in":
                return account
        return None

    def _load(self, account_id: str) -> Account:
        c = self.config
        config = dataclasses.replace(
            c,
            config_dir=account_dir(c.config_dir, account_id),
            cache_dir=c.cache_dir if account_id == MAIN else c.cache_dir / "accounts" / account_id,
        )
        account = Account(account_id, config, lambda: self.session)
        self.live[account_id] = account
        if self._started and self.background:
            account.start()
        return account

    def create_account(self, name: str, source: str = "") -> Account:
        """A new, empty account (AccountsFull if the relay has no room)."""
        return self._load(self.accounts.create(name, source))

    async def delete_account(self, account_id: str) -> bool:
        account = self.live.pop(account_id, None)
        if account is not None:
            await account.stop()
        self.pairing.remove_account(account_id)
        removed = self.accounts.delete(account_id)
        if account_id != MAIN:
            for folder in (account_dir(self.config.config_dir, account_id),
                           self.config.cache_dir / "accounts" / account_id):
                shutil.rmtree(folder, ignore_errors=True)
        return removed

    async def remove_unused(self, max_age: float) -> None:
        """Drop accounts that never even saved a Client ID (abandoned sign-ups)."""
        for account_id, info in self.accounts.all().items():
            account = self.live.get(account_id)
            if (account_id != MAIN and account is not None and not account.auth.client_id
                    and time.time() - info.get("created", 0) > max_age):
                log.info("removing unused account %s", account_id)
                await self.delete_account(account_id)

    def start(self) -> None:
        self._started = True
        if self.background:
            for account in self.live.values():
                account.start()

    async def stop(self) -> None:
        for account in list(self.live.values()):
            await account.stop()

    async def _fetch_image(self, url: str) -> bytes:
        assert self.session is not None
        # No redirects: following one would let an allowed CDN URL lead anywhere,
        # bypassing is_allowed_image_url (server-side request forgery).
        async with self.session.get(url, allow_redirects=False) as resp:
            if resp.status != 200:
                raise UpstreamError(f"HTTP {resp.status}")
            data = await resp.content.read(MAX_SOURCE_BYTES + 1)
            if len(data) > MAX_SOURCE_BYTES:
                raise UpstreamError("image too large")
            return data


@web.middleware
async def log_phone_trouble(request: web.Request, handler):
    """One log line per refused or failed phone request, by route pattern (no ids or tokens), and
    one when a phone starts talking to the relay, so the log says whether Symspot ever got here."""
    try:
        resp = await handler(request)
    except web.HTTPException as e:
        status = e.status
        e.headers.setdefault("X-Content-Type-Options", "nosniff")
        raise
    except Exception:
        status = 500
        raise
    else:
        status = resp.status
        # every response, including errors and audio bytes: never content-sniff a relay answer
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    finally:
        route = request.match_info.route.resource
        pattern = route.canonical if route is not None else "(no route)"
        if status >= 400 and status != 404:
            method = request.method if request.method in _METHODS else "?"
            log.info("%s %s -> %s", method, pattern, status)
        elif pattern == "/v1/health" and token_of(request):
            now = time.monotonic()
            last = request.app[HELLO_KEY]
            if now - last.get("t", -1e9) > 600:
                last["t"] = now
                agent = "".join(c for c in request.headers.get("User-Agent", "?")[:60] if c.isprintable())
                log.info("phone connected (%s)", agent)
    return resp


_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})  # what logs may echo
HELLO_KEY = web.AppKey("hello", dict)  # when a paired phone last said hello (the log's "phone connected")


@web.middleware
async def no_store_for_qml(request: web.Request, handler):
    # The phone can load QML straight from the relay while we develop the UI;
    # it must never get a stale cached copy.
    resp = await handler(request)
    if request.path.startswith("/qml/"):
        resp.headers["Cache-Control"] = "no-store"
        # aiohttp's static handler has its own MIME table without .qml.
        if request.path.endswith((".qml", ".js")):
            resp.headers["Content-Type"] = "text/plain; charset=utf-8"
    return resp


def create_app(
    config: Config | None = None,
    fetch: Fetcher | None = None,
    *,
    background: bool = True,
    discovery: bool = True,
) -> web.Application:
    """`background=False` skips librespot, the poller and discovery (for tests).
    `discovery=False` alone (demo mode) keeps the poller but answers no LAN probes."""
    config = config or Config.from_env()
    # 64 KiB like the other relays: every body here is small JSON (diag has its own 64 KiB cap).
    app = web.Application(middlewares=[log_phone_trouble, no_store_for_qml, require_pairing],
                          client_max_size=64 * 1024)
    services = Services(config, fetch=fetch, background=background)
    app[SERVICES_KEY] = services
    app[HELLO_KEY] = {}

    async def lifecycle(app: web.Application):
        services.session = ClientSession(timeout=ClientTimeout(total=15))
        discovery_transport = None
        if background and discovery:
            discovery_transport = await start_discovery(config.port, config.discovery_port, config.tls_port)
        services.start()
        sweeper = None
        if background and config.public_url:
            sweeper = asyncio.create_task(sweep_unused(services), name="sweep-accounts")
        yield
        if sweeper:
            sweeper.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await sweeper
        await services.stop()
        if discovery_transport:
            discovery_transport.close()
        await services.session.close()

    app.cleanup_ctx.append(lifecycle)
    PhoneApi(services).add_to(app)
    SetupRoutes(services).add_to(app)
    if config.qml_dir.is_dir():
        app.router.add_static("/qml/", config.qml_dir, follow_symlinks=False)
    return app


async def sweep_unused(services: Services) -> None:
    while True:
        try:
            await services.remove_unused(UNUSED_TTL)
        except Exception:  # never let the sweeper die
            log.exception("could not remove unused accounts")
        await asyncio.sleep(3600)


def create_public_app(services: Services) -> web.Application:
    """The public setup site, where people make and manage their accounts.

    Served on 127.0.0.1:`public_port` behind nginx, which adds the real
    certificate. It has none of the phone API, so nothing else is exposed
    there but lyrics cards, by an address that can't be guessed. It shares the relay's services (and its lifecycle).
    """
    app = web.Application(client_max_size=64 * 1024)  # the site is public: bound every body
    app[SERVICES_KEY] = services

    async def card_image(request: web.Request) -> web.Response:
        return card_response(services.cards, request)

    app.router.add_get("/card/{id}", card_image)
    SetupRoutes(services, public=True).add_to(app)
    return app
