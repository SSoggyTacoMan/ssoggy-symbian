"""Assemble the relay: services, routes and background tasks."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, web

from . import tls
from .api import SERVICES_KEY, PhoneApi, UpstreamError, require_pairing
from .audio import AudioHub
from .auth import SpotifyAuth
from .commands import Commands
from .config import Config
from .discovery import start_discovery
from .images import MAX_SOURCE_BYTES, ImageCache
from .librespot import Librespot
from .owner import Owner
from .pairing import Pairing
from .setup import SetupRoutes
from .state import PlayerSync, StateHub
from .store import JsonStore
from .webapi import WebApi

Fetcher = Callable[[str], Awaitable[bytes]]

__all__ = ["SERVICES_KEY", "Services", "UpstreamError", "create_app", "create_public_app"]


@dataclass
class Services:
    config: Config
    session: ClientSession | None = None
    fetch: Fetcher | None = None
    auth: SpotifyAuth = field(init=False)
    api: WebApi = field(init=False)
    hub: StateHub = field(init=False)
    sync: PlayerSync = field(init=False)
    audio: AudioHub = field(init=False)
    librespot: Librespot = field(init=False)
    commands: Commands = field(init=False)
    pairing: Pairing = field(init=False)
    owner: Owner = field(init=False)
    images: ImageCache = field(init=False)
    # The HTTPS certificate's files and SHA-1 fingerprint (empty without TLS).
    tls_files: tuple[Path, Path] | None = field(init=False, default=None)
    tls_fingerprint: str = field(init=False, default="")

    def __post_init__(self) -> None:
        c = self.config
        get_session = lambda: self.session  # noqa: E731 - set at startup
        self.auth = SpotifyAuth(c, get_session)
        self.api = WebApi(c, self.auth, get_session)
        self.hub = StateHub()
        if c.tls_port:
            self.tls_files = tls.ensure_certificate(c.tls_dir)
            self.tls_fingerprint = tls.fingerprint(self.tls_files[0])
        self.sync = PlayerSync(self.hub, self.api, c.device_name)
        self.audio = AudioHub()
        self.librespot = Librespot(
            c, self.audio, self.hub, self.sync, f"http://127.0.0.1:{c.port}/internal/event"
        )
        self.commands = Commands(self.api, self.hub, self.sync, self.librespot)
        self.pairing = Pairing(JsonStore(c.config_dir / "phones.json"))
        self.owner = Owner(JsonStore(c.config_dir / "owner.json"), c.config_dir / "claim.txt")
        self.images = ImageCache(c.cache_dir / "img", c.image_cache_bytes)
        if self.fetch is None:
            self.fetch = self._fetch_image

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
) -> web.Application:
    """`background=False` skips librespot, the poller and discovery (for tests)."""
    config = config or Config.from_env()
    app = web.Application(middlewares=[no_store_for_qml, require_pairing])
    services = Services(config, fetch=fetch)
    app[SERVICES_KEY] = services

    async def lifecycle(app: web.Application):
        services.session = ClientSession(timeout=ClientTimeout(total=15))
        discovery = None
        if background:
            discovery = await start_discovery(config.port, config.discovery_port, config.tls_port)
            services.sync.start()
            services.librespot.start()
        yield
        if background:
            await services.librespot.stop()
            await services.sync.stop()
            if discovery:
                discovery.close()
        await services.session.close()

    app.cleanup_ctx.append(lifecycle)
    PhoneApi(services).add_to(app)
    SetupRoutes(services).add_to(app)
    if config.qml_dir.is_dir():
        app.router.add_static("/qml/", config.qml_dir, follow_symlinks=False)
    return app


def create_public_app(services: Services) -> web.Application:
    """The public setup site: only the setup page, for the owner's browser.

    Served on 127.0.0.1:`public_port` behind nginx, which adds the real
    certificate. It has none of the phone API, so nothing else is exposed
    there. It shares the relay's services (and its lifecycle).
    """
    app = web.Application()
    app[SERVICES_KEY] = services
    SetupRoutes(services, public=True).add_to(app)
    return app
