"""Entry point: python -m slackrelay [--demo] [--port N] [--env PATH] [--set-token | --sign-out]"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import os
import signal
import socket
import sys
from pathlib import Path

from aiohttp import web

from . import __version__, redact
from .api import make_app
from .config import Config
from .core import Relay
from .media import MediaCache
from .store import Store

log = logging.getLogger("slackrelay")


def lan_ip() -> str:
    """Best guess at the address the phone should use (no packets are sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # TEST-NET address: just picks the outbound interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


async def wait_for_stop() -> None:
    """Block until SIGINT/SIGTERM, so the caller's finally block actually runs (X6:
    the deploy unit stops the service with SIGTERM and needs a clean SQLite close)."""
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # no loop support on this platform
            pass
    await stop.wait()


async def serve(cfg: Config, app: web.Application) -> web.AppRunner:
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, cfg.host, cfg.port).start()
    return runner


async def run_users(cfg: Config) -> None:
    """No RELAY_KEY: each phone gets its own secret and signs in to its own Slack."""
    from .slack_bridge import Bridge
    from .users import Users

    users = Users(cfg, lambda creds, c, store: Bridge(creds, c, store))
    runner = await serve(cfg, make_app(users=users))
    log.info("slackrelay %s listening on %s:%d, many users (max %d), workspaces: %s", __version__, cfg.host,
             cfg.port, cfg.max_users, ", ".join(cfg.workspaces) or "any")
    log.info("phone setup: relay address http://%s:%d  (no key to type)", lan_ip(), cfg.port)
    try:
        await wait_for_stop()
    finally:
        log.info("shutting down")
        await users.close()
        await runner.cleanup()


async def run(cfg: Config) -> None:
    if not cfg.demo and not cfg.relay_key:
        await run_users(cfg)
        return
    if cfg.demo:
        from .demo import DemoBackend

        # Screenshot runs (tools/uiharness) want the same chat every time and no random chatter.
        seed = os.environ.get("DEMO_SEED")
        backend = DemoBackend(autoplay=os.environ.get("DEMO_AUTOPLAY", "1") != "0",
                              seed=int(seed) if seed else None)
        store = Store(":memory:")
    else:
        from .account import LoggedOut

        if len(cfg.relay_key) < 16:
            # One account behind one key: a guessable key = anyone who finds it is you.
            sys.exit("RELAY_KEY must be 16+ characters, or empty for per-phone sign-in "
                     "(python3 -c \"import secrets; print(secrets.token_urlsafe(24))\").")
        backend = LoggedOut()
        store = Store(cfg.db_path)
    relay = Relay(cfg, store, backend)
    account = None
    if not cfg.demo:
        from .account import Account
        from .slack_bridge import Bridge

        account = relay.account = Account(relay, cfg.token_file, lambda creds: Bridge(creds, cfg, store),
                                          cfg.api_base)
    media = MediaCache(cfg.media_cache, cfg.emoji_dir, cfg.emoji_font)
    # X6 hygiene: the on-disk media cache grows forever otherwise; sweep at startup and hourly.
    if cfg.media_days > 0:
        removed, freed, _ = await asyncio.to_thread(media.sweep, cfg.media_days)
        if removed:
            log.info("media cache sweep: removed %d files, freed %.1f MiB", removed, freed / 1048576)

    async def cache_sweeper() -> None:
        while True:
            await asyncio.sleep(3600)
            try:
                await asyncio.to_thread(media.sweep, cfg.media_days)
            except Exception as e:  # noqa: BLE001 - the sweeper must survive one bad sweep
                log.warning("media cache sweep failed: %s: %s", type(e).__name__, e)

    sweeper = asyncio.create_task(cache_sweeper()) if cfg.media_days > 0 else None
    app = make_app(relay, media)
    runner = await serve(cfg, app)
    if account:
        await account.start()
    else:
        await backend.start(relay)

    log.info("slackrelay %s%s listening on %s:%d", __version__, " (DEMO)" if cfg.demo else "", cfg.host, cfg.port)
    log.info("phone setup: relay address http://%s:%d  key: %s", lan_ip(), cfg.port,
             "(set)" if cfg.relay_key else "(none)")
    try:
        await wait_for_stop()
    finally:
        log.info("shutting down")
        if sweeper:
            sweeper.cancel()
        await relay.backend.stop()
        await media.close()
        await runner.cleanup()
        store.close()


def set_token(cfg: Config) -> None:
    from .account import write_session
    from .slack_auth import looks_like_session

    print("Paste the web-client session (input is hidden). See relay/README.md, 'Token sign-in'.")
    token = getpass.getpass("xoxc- token: ").strip()
    d = getpass.getpass("d cookie (xoxd-...): ").strip()
    if d.startswith("d="):
        d = d[2:]
    if not looks_like_session(token, d):
        sys.exit("That doesn't look like an xoxc- token and d cookie; nothing saved.")
    write_session(cfg.token_file, {"token": token, "d": d})
    print("Saved to", cfg.token_file, "(owner-only). Restart the relay: sudo systemctl restart symbslack")


def main() -> None:
    ap = argparse.ArgumentParser(prog="slackrelay", description="Slack relay for Symbian phones")
    ap.add_argument("--demo", action="store_true", help="fake Slack with chatty test users; no account needed")
    ap.add_argument("--port", type=int, help="override RELAY_PORT")
    ap.add_argument("--env", type=Path, default=Path(".env"), help="env file to load (default .env)")
    ap.add_argument("--set-token", action="store_true",
                    help="paste an xoxc- token and d cookie at hidden prompts")
    ap.add_argument("--sign-out", action="store_true", help="delete the stored session")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-5s %(name)s: %(message)s", datefmt="%H:%M:%S")
    redact.install()   # every handler: xoxc-/xoxd-/d=/magic tokens become [REDACTED]
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)

    cfg = Config.from_env(args.env)
    from .observability import init_sentry

    init_sentry()   # after the env file is read: SENTRY_DSN may be in it
    cfg.demo = args.demo
    if args.port:
        cfg.port = args.port
    if (args.sign_out or args.set_token) and not cfg.relay_key:
        sys.exit("--set-token and --sign-out are for a single-account relay (RELAY_KEY set). "
                 "Without a key, each phone signs in and out itself.")
    if args.sign_out:
        from .account import forget_session

        forget_session(cfg.token_file)
        print("Session removed from", cfg.token_file, "- restart the relay.")
        return
    if args.set_token:
        set_token(cfg)
        return
    try:
        asyncio.run(run(cfg))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
