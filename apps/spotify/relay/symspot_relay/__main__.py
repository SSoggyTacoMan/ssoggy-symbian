"""Run the relay: `python -m symspot_relay [--host H] [--port P]`."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import ipaddress
import logging
import re
import shutil
import signal
import socket
import subprocess

from aiohttp import web

from . import tls
from .api import SERVICES_KEY
from .app import create_app, create_public_app
from .config import Config

# Interfaces that are never the home WLAN/LAN: VPN tunnels, VM and container
# bridges, loopback.
_VIRTUAL = re.compile(r"^(lo|utun|tun|tap|ppp|ipsec|gif|stf|awdl|llw|anpi|ap\d|bridge|vmnet|vnic|veth|docker|br-|virbr|zt|tailscale|wg)")


def _interface_addresses() -> list[tuple[str, str]]:
    """(interface, IPv4 address) pairs, from `ifconfig` (macOS, BSD, most
    Linux) or `ip` (newer Linux)."""
    pairs: list[tuple[str, str]] = []
    for cmd in (["ifconfig"], ["ip", "-o", "-4", "addr", "show"]):
        exe = shutil.which(cmd[0])
        if not exe:
            continue
        try:
            out = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, timeout=3, check=False).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        iface = ""
        for line in out.splitlines():
            if cmd[0] == "ip":
                m = re.match(r"\d+:\s+(\S+)\s+inet\s+([\d.]+)", line)
                if m:
                    pairs.append((m.group(1), m.group(2)))
                continue
            head = re.match(r"^(\S+?):?\s", line)
            if head and not line[0].isspace():
                iface = head.group(1)
            m = re.search(r"\binet (?:addr:)?([\d.]+)", line)
            if m and iface:
                pairs.append((iface, m.group(1)))
        if pairs:
            break
    return pairs


def lan_addresses() -> list[str]:
    """This computer's likely home-network addresses, best first."""
    found = []
    for iface, addr in _interface_addresses():
        if _VIRTUAL.match(iface) or addr.startswith(("127.", "169.254.")):
            continue
        if ipaddress.ip_address(addr).is_private:
            # Wi-Fi/Ethernet names first (en0, wlan0, eth0, ...)
            rank = 0 if re.match(r"^(en|wl|eth)", iface) else 1
            found.append((rank, addr))
    addrs = [a for _, a in sorted(found)]
    if not addrs:
        # Fall back to the address of the default route.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.connect(("192.0.2.1", 9))  # TEST-NET; nothing is sent
                addrs = [s.getsockname()[0]]
            except OSError:
                addrs = ["127.0.0.1"]
    return list(dict.fromkeys(addrs))


def main() -> None:
    config = Config.from_env()
    parser = argparse.ArgumentParser(prog="symspot-relay")
    parser.add_argument("--host", default=config.host)
    parser.add_argument("--port", type=int, default=config.port)
    parser.add_argument("--tls-port", type=int, default=config.tls_port, help="HTTPS port (0: off)")
    parser.add_argument("--name", default=config.device_name, help="Spotify Connect name for the phone")
    parser.add_argument(
        "--public-url", default=config.public_url,
        help="public setup site, e.g. https://symspot.example.com (served on 127.0.0.1:--public-port behind nginx)",
    )
    parser.add_argument("--public-port", type=int, default=config.public_port)
    parser.add_argument(
        "--max-accounts", type=int, default=config.max_accounts,
        help="accounts people may make on the public setup site (each runs a player)",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument(
        "--demo", action="store_true",
        help="made-up Spotify, lyrics and covers, a pre-paired phone; no account or network (UI work)",
    )
    args = parser.parse_args()
    config = config.with_changes(
        host=args.host, port=args.port, tls_port=args.tls_port, device_name=args.name,
        public_url=args.public_url.rstrip("/"), public_port=args.public_port,
        max_accounts=args.max_accounts,
    )
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    from .observability import init_sentry

    init_sentry()
    from .redact import install as install_redact

    install_redact()  # phone tokens, pairing codes, Spotify credentials stay out of the logs
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(serve_demo(config) if args.demo else serve(config))


async def serve_demo(config: Config) -> None:
    """--demo: the real relay against demo.DemoSpotify, state in a temporary folder."""
    import tempfile

    from . import demo

    _fake, upstream, base = await demo.start_upstream()
    with tempfile.TemporaryDirectory(prefix="symspot-demo-") as state_dir:
        config = demo.demo_config(config, base, state_dir)
        try:
            await serve(config, fetch=demo.demo_fetch, prepare=_demo_prepare, discovery=False)
        finally:
            await upstream.cleanup()


def _demo_prepare(services) -> None:
    from . import demo

    demo.sign_in(services)
    token = demo.pair_phone(services)
    # A demo token is not a secret (made-up account on loopback); the harness and dev.txt need it.
    print(f"  Demo mode: made-up library. Phone token: {token}", flush=True)


async def serve(config: Config, fetch=None, prepare=None, *, discovery: bool = True) -> None:
    app = create_app(config, fetch=fetch, discovery=discovery)
    services = app[SERVICES_KEY]
    if prepare:
        prepare(services)
    runner = web.AppRunner(app)
    await runner.setup()
    runners = [runner]
    try:
        await web.TCPSite(runner, config.host, config.port).start()
        if services.tls_files:
            ctx = tls.server_context(*services.tls_files)
            await web.TCPSite(runner, config.host, config.tls_port, ssl_context=ctx).start()
        if config.public_url:
            public = web.AppRunner(create_public_app(services))
            await public.setup()
            runners.append(public)
            # Loopback only: nginx in front adds the real certificate.
            await web.TCPSite(public, "127.0.0.1", config.public_port).start()
        print_banner(config, services.tls_fingerprint, services.tls_fingerprint_sha1)

        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        await stop.wait()
    finally:
        for r in reversed(runners):
            await r.cleanup()


def print_banner(config: Config, fingerprint: str, old_fingerprint: str = "") -> None:
    addrs = lan_addresses()
    phone = f"https://{{}}:{config.tls_port}" if fingerprint else f"http://{{}}:{config.port}"
    lines = [
        "",
        "  Symspot relay is running.",
        f"  Set up (on this computer):  http://127.0.0.1:{config.port}/setup",
        f"  The phone finds it at:      {phone.format(addrs[0])}",
    ]
    lines += [f"                         or {phone.format(a)}" for a in addrs[1:3]]
    if fingerprint:
        lines.append(f"  Relay key (phone shows it): {tls.short_fingerprint(fingerprint)}")
        if old_fingerprint:
            lines.append(f"  (older Symspot builds show: {tls.short_fingerprint(old_fingerprint)})")
    if config.public_url:
        lines.append(f"  Setup site (any computer):  {config.public_url}")
        lines.append(f"  Anyone can make an account there (up to {config.max_accounts}).")
    print("\n".join(lines) + "\n", flush=True)


if __name__ == "__main__":
    main()
