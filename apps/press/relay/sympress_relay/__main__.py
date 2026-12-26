"""python -m sympress_relay [--demo] [--host H] [--port N]   (settings: SYMPRESS_* in relay/README.md)"""

from __future__ import annotations

import argparse
import logging
import sys
import tempfile
from pathlib import Path

from aiohttp import web

from . import demo
from .config import Config
from .observability import init_sentry
from .pairing import Pairing
from .store import Store
from .web import PAIRING, RELAY, make_app


def build(config: Config) -> web.Application:
    if not config.demo:
        return make_app(config)
    if config.open:     # accounts are files: keep the demo's out of the real data
        config.data_dir = Path(tempfile.mkdtemp(prefix="sympress-demo-"))
    app = make_app(config, Store(":memory:"), demo.DemoFetcher(), welcome=demo.fill if config.open else None)

    async def life(app: web.Application):
        await demo.fill(app[RELAY])
        app[RELAY].spawn(demo.keep_adding(app[RELAY], config.demo_event_seconds))
        yield

    app.cleanup_ctx.append(life)
    return app


def pairing_hint(pairing: Pairing, demo: bool, terminal: bool) -> str:
    """What to print at start. A real code is only for someone looking: a service's output is kept in the journal."""
    if demo:
        return f"Koppelcode voor de telefoon: {pairing.new_code()}"
    if terminal:
        return f"Koppelcode voor de telefoon: {pairing.new_code()}  (5 minuten geldig)"
    return "Maak de koppelcode voor de telefoon op de pagina van de relay."


def main() -> None:
    config = Config.from_env()
    ap = argparse.ArgumentParser(prog="sympress_relay", description="Sympress relay")
    ap.add_argument("--demo", action="store_true", help="made-up feeds, no network, code 123456")
    ap.add_argument("--host", default=config.host)
    ap.add_argument("--port", type=int, default=config.port)
    args = ap.parse_args()
    config.demo, config.host, config.port = config.demo or args.demo, args.host, args.port
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    init_sentry()
    app = build(config)
    print(f"Sympress-relay op http://{config.host}:{config.port}/ {'(demo)' if config.demo else f'(gegevens in {config.data_dir})'}")
    if not config.open and (config.demo or not app[RELAY].store.devices()):
        print(pairing_hint(app[PAIRING], config.demo, sys.stdout.isatty()), flush=True)
    # No access log: the addresses hold entry numbers and picture signatures.
    web.run_app(app, host=config.host, port=config.port, access_log=None, print=None, shutdown_timeout=5)


if __name__ == "__main__":
    main()
