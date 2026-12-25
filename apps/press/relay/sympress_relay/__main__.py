"""python -m sympress_relay [--demo] [--host H] [--port N]   (settings: SYMPRESS_* in relay/README.md)"""

from __future__ import annotations

import argparse
import logging

from aiohttp import web

from . import demo
from .config import Config
from .observability import init_sentry
from .store import Store
from .web import PAIRING, RELAY, make_app


def build(config: Config) -> web.Application:
    if not config.demo:
        return make_app(config)
    app = make_app(config, Store(":memory:"), demo.DemoFetcher())

    async def life(app: web.Application):
        await demo.fill(app[RELAY])
        app[RELAY].spawn(demo.keep_adding(app[RELAY], config.demo_event_seconds))
        yield

    app.cleanup_ctx.append(life)
    return app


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
    if config.demo or not app[RELAY].store.devices():
        # Printed for whoever sits at this computer. It is not logged.
        print(f"Koppelcode voor de telefoon: {app[PAIRING].new_code()}" + ("" if config.demo else "  (5 minuten geldig)"), flush=True)
    # No access log: the addresses hold entry numbers and picture signatures.
    web.run_app(app, host=config.host, port=config.port, access_log=None, print=None, shutdown_timeout=5)


if __name__ == "__main__":
    main()
