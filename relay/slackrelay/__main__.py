"""Entry point: python -m slackrelay [--demo] [--port N] [--env PATH] [--set-token | --sign-out]"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import os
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


async def run(cfg: Config) -> None:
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
            # The relay acts as your Slack account: no key = anyone who finds it is you.
            sys.exit("RELAY_KEY must be set to 16+ characters in .env "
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
    app = make_app(relay, media)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, cfg.host, cfg.port)
    await site.start()
    if account:
        await account.start()
    else:
        await backend.start(relay)

    log.info("slackrelay %s%s listening on %s:%d", __version__, " (DEMO)" if cfg.demo else "", cfg.host, cfg.port)
    log.info("phone setup: relay address http://%s:%d  key: %s", lan_ip(), cfg.port,
             "(set)" if cfg.relay_key else "(none; set RELAY_KEY!)")
    try:
        await asyncio.Event().wait()
    finally:
        await relay.backend.stop()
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
    cfg.demo = args.demo
    if args.sign_out:
        from .account import forget_session

        forget_session(cfg.token_file)
        print("Session removed from", cfg.token_file, "- restart the relay.")
        return
    if args.set_token:
        set_token(cfg)
        return
    if args.port:
        cfg.port = args.port
    try:
        asyncio.run(run(cfg))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
