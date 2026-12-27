"""python -m symmagister_relay [--demo] [--local] [--port N] [--pair]

Settings are environment variables; see relay/README.md.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import secrets
import signal
import socket
import sys
import time
from pathlib import Path

from aiohttp import web

from . import __version__, demo, redact
from .accounts import Accounts
from .auth import Auth
from .config import Config
from .events import EventLog
from .magister import Http, Magister
from .observability import init_sentry
from .pairing import CODE_TTL, Operator, Pairing
from .service import Relay
from .store import Store
from .web import make_app, make_open_app

log = logging.getLogger("symmagister")
DATABASE = "symmagister.db"


def lan_ip() -> str:
    """This machine's address on the home network, for the setup hint. Nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


async def build(cfg: Config, clock=time.time) -> tuple[web.Application, str]:
    """The app and the operator's key (made up now if none was configured)."""
    if cfg.open:
        return make_open_app(Accounts(cfg, clock)), ""
    key = cfg.relay_key or secrets.token_urlsafe(18)
    if cfg.demo:
        store = Store(":memory:", clock=clock)
        upstream = demo.DemoUpstream(demo.DemoSchool(clock))
        await demo.sign_in(store, upstream)
        auth, events = None, EventLog(store)
    else:
        store = Store(cfg.data_dir / DATABASE, cfg.secret_key, clock)
        events = EventLog(store)
        http = Http(cfg)
        auth = Auth(cfg, store, http, on_expired=lambda: events.publish("auth.expired"), clock=clock,
                    on_signed_in=lambda: relay.account_changed())
        upstream = Magister(http, auth)
    relay = Relay(cfg, store, upstream, events)
    app = make_app(relay, Pairing(store, cfg.demo), Operator(key), auth)

    # aiohttp's cleanup hooks must be coroutines; Sonar is told so
    async def close_store(_: web.Application) -> None:  # NOSONAR
        store.close()

    app.on_cleanup.append(close_store)
    return app, key


async def run(cfg: Config) -> None:
    app, key = await build(cfg)
    # handler_cancellation: a phone that drops its long-poll frees the slot at once.
    runner = web.AppRunner(app, handler_cancellation=True, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, cfg.host, cfg.port).start()

    address = cfg.host if cfg.host not in ("0.0.0.0", "::") else lan_ip()
    log.info("symmagister-relay %s%s listening on %s:%d", __version__, " (DEMO)" if cfg.demo else " (OPEN)" if cfg.open else "", cfg.host, cfg.port)
    # print, not log: these lines are for the person at the terminal, and logs are kept.
    print(f"\n  Relay page:  http://{address}:{cfg.port}/")
    if not cfg.relay_key and not cfg.open:
        print(f"  Relay key:   {key}   (new at every start; set SYMMAGISTER_RELAY_KEY to keep one)")
    if cfg.demo:
        print(f"  Demo code:   {demo.PAIR_CODE}")
    print(flush=True)

    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    try:
        await stop.wait()
    finally:
        log.info("shutting down")
        await runner.cleanup()


def main() -> None:
    ap = argparse.ArgumentParser(prog="symmagister_relay", description="Magister relay for Symbian phones")
    ap.add_argument("--demo", action="store_true", help="a made-up school; no Magister account needed")
    ap.add_argument("--local", action="store_true", help="listen on this computer only (127.0.0.1)")
    ap.add_argument("--port", type=int, help="override SYMMAGISTER_PORT")
    ap.add_argument("--pair", action="store_true", help="print a pairing code for the relay that is running, and exit")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-5s %(name)s: %(message)s", datefmt="%H:%M:%S")
    redact.install()
    cfg = Config.from_env(Path(".env"))      # fixed name, in the folder it is started from
    init_sentry()
    cfg.demo = args.demo
    if args.local:
        cfg.host = "127.0.0.1"
    if args.port:
        cfg.port = args.port
    problem = cfg.problem()
    if problem:
        sys.exit(problem)
    if args.pair and cfg.open:
        sys.exit("The public relay needs no pairing codes.")
    if args.pair:
        if cfg.demo:
            sys.exit(f"The demo's code is always {demo.PAIR_CODE}.")
        store = Store(cfg.data_dir / DATABASE, cfg.secret_key)
        print(f"{Pairing(store).new_code()}   (works once, for {CODE_TTL // 60} minutes)")
        store.close()
        return
    asyncio.run(run(cfg))


if __name__ == "__main__":
    main()
