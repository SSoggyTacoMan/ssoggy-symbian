"""Let the phone find the relay on the WLAN without typing an address.

The phone broadcasts `SYMSPOT?` to UDP port 8800; the relay answers with a
small JSON packet naming its HTTP and HTTPS ports. The phone takes the address from the
reply's source. Nothing secret is sent: the phone still has to pair.
"""

from __future__ import annotations

import asyncio
import json
import logging
import socket

from . import API_VERSION, __version__

log = logging.getLogger(__name__)

PROBE = b"SYMSPOT?"


class _Responder(asyncio.DatagramProtocol):
    def __init__(self, http_port: int, tls_port: int = 0) -> None:
        info = {
            "symspot": API_VERSION,
            "port": http_port,
            "name": socket.gethostname().split(".")[0][:40],
            "version": __version__,
        }
        if tls_port:
            info["tls_port"] = tls_port
        self.reply = json.dumps(info).encode()
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport) -> None:
        self.transport = transport

    def datagram_received(self, data: bytes, addr) -> None:
        if data.strip() == PROBE and self.transport:
            self.transport.sendto(self.reply, addr)


async def start_discovery(http_port: int, udp_port: int, tls_port: int = 0):
    loop = asyncio.get_running_loop()
    try:
        transport, _ = await loop.create_datagram_endpoint(
            lambda: _Responder(http_port, tls_port),
            local_addr=("0.0.0.0", udp_port),
            allow_broadcast=True,
        )
    except OSError as exc:
        log.warning("discovery disabled: UDP %d unavailable (%s)", udp_port, exc)
        return None
    return transport
