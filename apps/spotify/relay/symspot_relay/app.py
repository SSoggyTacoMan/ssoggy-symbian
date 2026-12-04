"""HTTP API the phone talks to (plain HTTP + JSON on the home LAN)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

from aiohttp import ClientError, ClientSession, ClientTimeout, web

from . import API_VERSION, __version__
from .config import Config
from .images import (
    MAX_SOURCE_BYTES,
    ImageCache,
    clamp_size,
    is_allowed_image_url,
    resize_to_jpeg,
)

Fetcher = Callable[[str], Awaitable[bytes]]

CONFIG_KEY = web.AppKey("config", Config)
IMAGES_KEY = web.AppKey("images", ImageCache)
FETCH_KEY = web.AppKey("fetch", object)
SESSION_KEY = web.AppKey("session", ClientSession)


class UpstreamError(Exception):
    pass


async def health(request: web.Request) -> web.Response:
    return web.json_response(
        {
            "ok": True,
            "name": "symspot-relay",
            "version": __version__,
            "api": API_VERSION,
            "time_ms": int(time.time() * 1000),
        }
    )


async def image(request: web.Request) -> web.Response:
    url = request.query.get("u", "")
    if not is_allowed_image_url(url):
        raise web.HTTPBadRequest(text="u must be an https Spotify image URL")
    try:
        size = clamp_size(request.query.get("s"))
    except ValueError:
        raise web.HTTPBadRequest(text="s must be a number") from None

    cache = request.app[IMAGES_KEY]
    jpeg = cache.get(url, size)
    if jpeg is None:
        fetch: Fetcher = request.app[FETCH_KEY]  # type: ignore[assignment]
        try:
            source = await fetch(url)
        except (UpstreamError, ClientError, asyncio.TimeoutError):
            raise web.HTTPBadGateway(text="could not fetch image") from None
        try:
            jpeg = await asyncio.to_thread(resize_to_jpeg, source, size)
        except Exception:
            raise web.HTTPBadGateway(text="upstream sent an unreadable image") from None
        cache.put(url, size, jpeg)

    return web.Response(
        body=jpeg,
        content_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=604800"},
    )


async def _default_fetch(app: web.Application, url: str) -> bytes:
    # No redirects: following one would let an allowed CDN URL lead anywhere,
    # bypassing is_allowed_image_url (server-side request forgery).
    async with app[SESSION_KEY].get(url, allow_redirects=False) as resp:
        if resp.status != 200:
            raise UpstreamError(f"HTTP {resp.status}")
        data = await resp.content.read(MAX_SOURCE_BYTES + 1)
        if len(data) > MAX_SOURCE_BYTES:
            raise UpstreamError("image too large")
        return data


@web.middleware
async def no_store_for_qml(request: web.Request, handler):
    # The phone reloads QML straight from the relay while we develop the UI;
    # it must never get a stale cached copy.
    resp = await handler(request)
    if request.path.startswith("/qml/"):
        resp.headers["Cache-Control"] = "no-store"
        # aiohttp's static handler has its own MIME table without .qml.
        # Qt 4.8 on Belle Refresh is picky about missing Content-Type, so be explicit.
        if request.path.endswith((".qml", ".js")):
            resp.headers["Content-Type"] = "text/plain; charset=utf-8"
    return resp


def create_app(config: Config | None = None, fetch: Fetcher | None = None) -> web.Application:
    config = config or Config.from_env()
    app = web.Application(middlewares=[no_store_for_qml])
    app[CONFIG_KEY] = config
    app[IMAGES_KEY] = ImageCache(config.cache_dir / "img")

    if fetch is None:

        async def session_ctx(app: web.Application):
            app[SESSION_KEY] = ClientSession(timeout=ClientTimeout(total=15))
            yield
            await app[SESSION_KEY].close()

        app.cleanup_ctx.append(session_ctx)
        app[FETCH_KEY] = lambda url: _default_fetch(app, url)
    else:
        app[FETCH_KEY] = fetch

    app.router.add_get("/v1/health", health)
    app.router.add_get("/v1/img", image)
    if config.qml_dir.is_dir():
        app.router.add_static("/qml/", config.qml_dir, follow_symlinks=False)
    return app
