"""Run the relay: `python -m symspot_relay [--host H] [--port P]`."""

from __future__ import annotations

import argparse
import dataclasses
import logging
import socket

from aiohttp import web

from .app import create_app
from .config import Config


def lan_address() -> str:
    """Best guess at this computer's WLAN address, to show the user."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # TEST-NET; nothing is sent
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main() -> None:
    config = Config.from_env()
    parser = argparse.ArgumentParser(prog="symspot-relay")
    parser.add_argument("--host", default=config.host)
    parser.add_argument("--port", type=int, default=config.port)
    parser.add_argument("--name", default=config.device_name, help="Spotify Connect name for the phone")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    config = dataclasses.replace(config, host=args.host, port=args.port, device_name=args.name)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)

    def banner(_aiohttp_message: str) -> None:
        print(
            "\n  Symspot relay is running.\n"
            f"  Set up (on this computer):  http://127.0.0.1:{config.port}/setup\n"
            f"  The phone finds it at:      http://{lan_address()}:{config.port}\n"
        )

    web.run_app(create_app(config), host=config.host, port=config.port, print=banner)


if __name__ == "__main__":
    main()
