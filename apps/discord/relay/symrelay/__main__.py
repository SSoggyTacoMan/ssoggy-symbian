"""Entry point: python -m symrelay [--demo] [--port N] [--env PATH] [--set-token | --sign-out | --invite]"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import signal
import socket
import sys
from pathlib import Path

from aiohttp import web

from . import __version__
from .api import make_app
from .config import Config
from .core import Relay
from .media import MediaCache
from .store import Store

log = logging.getLogger("symrelay")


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


async def _wait_for_stop() -> None:
    """Returns on SIGTERM/SIGINT, so the caller's cleanup runs: the deploy script stops the
    unit with SIGTERM and expects a clean close (X6 relay hygiene)."""
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # not the main thread / no loop support
            pass
    await stop.wait()


async def run_users(cfg: Config) -> None:
    """Several people on one relay: each gets their own everything (users.py)."""
    from .users import Users, unfit

    reason = unfit(cfg)
    if reason and not cfg.demo:
        sys.exit(reason)
    if cfg.demo:
        from .demo import DemoBackend

        users = Users(cfg, lambda _token: DemoBackend())
        users.offline()
    else:
        from .discord_bridge import Bridge

        users = Users(cfg, lambda token: Bridge(token, cfg.guild_allowlist))

    async def hourly() -> None:
        while True:
            try:
                await users.sweep()
            except Exception as e:  # noqa: BLE001 - the sweeper must survive one bad sweep
                log.warning("account sweep failed: %s: %s", type(e).__name__, e)
            await asyncio.sleep(3600)

    sweeper = asyncio.create_task(hourly())
    runner = web.AppRunner(make_app(None, None, users), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, cfg.host, cfg.port).start()
    log.info("symrelay %s%s for up to %d users listening on %s:%d", __version__, " (DEMO)" if cfg.demo else "",
             cfg.users, cfg.host, cfg.port)
    log.info("phone setup: your TLS front end's address, or http://%s:%d with RELAY_PLAIN_HTTP=1; "
             "invite a phone with: symrelay --invite", lan_ip(), cfg.port)
    try:
        await _wait_for_stop()
    finally:
        log.info("shutting down")
        sweeper.cancel()
        await runner.cleanup()   # closes users too


async def run(cfg: Config) -> None:
    account = None
    if cfg.demo:
        from .demo import DemoBackend

        backend = DemoBackend()
        store = Store(":memory:")
    else:
        from .account import LoggedOut

        if len(cfg.relay_key) < 16:
            # The relay acts as your Discord account: no key = anyone who finds it is you.
            sys.exit("RELAY_KEY must be set to 16+ characters in .env "
                     "(python3 -c \"import secrets; print(secrets.token_urlsafe(24))\").")

        backend = LoggedOut()
        store = Store(cfg.db_path)
    relay = Relay(cfg, store, backend)
    if not cfg.demo:
        from .account import Account
        from .discord_bridge import Bridge

        account = relay.account = Account(relay, cfg.token_file, lambda t: Bridge(t, cfg.guild_allowlist))
    media = MediaCache(cfg.media_cache)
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
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, cfg.host, cfg.port)
    await site.start()
    if account:
        await account.start(cfg.discord_token)
    else:
        await backend.start(relay)

    log.info("symrelay %s%s listening on %s:%d", __version__, " (DEMO)" if cfg.demo else "", cfg.host, cfg.port)
    log.info("phone setup: relay address http://%s:%d  key: %s", lan_ip(), cfg.port,
             "(set)" if cfg.relay_key else "(none; set RELAY_KEY!)")
    try:
        await _wait_for_stop()
    finally:
        log.info("shutting down")
        if sweeper:
            sweeper.cancel()
        await relay.backend.stop()
        await media.close()
        await runner.cleanup()
        store.close()


def _command(cfg: Config, args: argparse.Namespace) -> None:
    """--invite, --set-token, --sign-out: do the one thing and leave."""
    if args.invite:
        if cfg.users < 2:
            sys.exit("Invites need RELAY_USERS=2 or more in .env; with one user the phone takes RELAY_KEY.")
        from .users import make_invite

        print(make_invite(cfg), " (single use, good for 24 hours)")
        return
    if cfg.users > 1:
        sys.exit("With several users, each signs in and out from their own phone.")
    from .account import forget_token, looks_like_token, write_token

    if args.sign_out:
        forget_token(cfg.token_file)
        print("Token removed from", cfg.token_file, "- restart the relay.")
        return
    token = getpass.getpass("Discord token (input hidden): ").strip()
    if not looks_like_token(token):
        sys.exit("That doesn't look like a Discord token; nothing saved.")
    write_token(cfg.token_file, token)
    print("Saved to", cfg.token_file, "(owner-only). Restart the relay: sudo systemctl restart symbiscord")


def main() -> None:
    ap = argparse.ArgumentParser(prog="symrelay", description="Discord relay for Symbian phones")
    ap.add_argument("--demo", "--mock", dest="demo", action="store_true",
                    help="fake Discord with chatty test users; no token needed (--mock is an alias)")
    ap.add_argument("--port", type=int, help="override RELAY_PORT")
    ap.add_argument("--env", type=Path, default=Path(".env"), help="env file to load (default .env)")
    ap.add_argument("--set-token", action="store_true",
                    help="paste your Discord token at a hidden prompt (fallback when QR sign-in fails)")
    ap.add_argument("--sign-out", action="store_true", help="delete the stored token")
    ap.add_argument("--invite", action="store_true",
                    help="print a single-use code that lets one person sign in (needs RELAY_USERS of 2 or more)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-5s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    from . import redact
    redact.install()   # every handler: Authorization/Bearer/X-Relay-Key/token= become [REDACTED]
    logging.getLogger("discord").setLevel(logging.WARNING if not args.verbose else logging.INFO)

    cfg = Config.from_env(args.env)
    from .observability import init_sentry

    init_sentry()   # after the env file is read: SENTRY_DSN may be in it
    cfg.demo = args.demo
    if args.invite or args.set_token or args.sign_out:
        _command(cfg, args)
        return
    if args.port:
        cfg.port = args.port
    try:
        asyncio.run(run_users(cfg) if cfg.users > 1 else run(cfg))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
