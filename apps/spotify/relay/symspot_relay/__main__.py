"""Run the relay: `python -m symspot_relay [--host H] [--port P]`."""

from __future__ import annotations

import argparse
import dataclasses

from aiohttp import web

from .app import create_app
from .config import Config


def main() -> None:
    config = Config.from_env()
    parser = argparse.ArgumentParser(prog="symspot-relay")
    parser.add_argument("--host", default=config.host)
    parser.add_argument("--port", type=int, default=config.port)
    args = parser.parse_args()
    config = dataclasses.replace(config, host=args.host, port=args.port)
    web.run_app(create_app(config), host=config.host, port=config.port)


if __name__ == "__main__":
    main()
