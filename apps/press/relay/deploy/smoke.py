#!/usr/bin/env python3
"""Does the public relay work for a phone that was just installed?

Signs up like the app does, waits for the Dutch bundle's first articles, opens one and removes the
account again. TLS is checked the way the phone checks it: only the certificate built into the app is
accepted. Standard library only.

    smoke.py https://sympress.ssoggy.com:9443 --cert apps/press/phone/certs/relay.crt
"""

from __future__ import annotations

import argparse
import json
import ssl
import sys
import time
import urllib.request


def context(cert: str) -> ssl.SSLContext:
    # The pinned certificate is named for another service: only that very certificate is trusted, so the name adds
    # nothing. This is what the phone does too (hence NOSONAR).
    tls = ssl.create_default_context(cafile=cert)  # NOSONAR
    tls.check_hostname = False  # NOSONAR
    tls.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return tls


def smoke(base: str, cert: str | None, wait: float) -> str:
    tls = context(cert) if cert else None

    def call(method: str, path: str, body: dict | None = None, token: str = "") -> dict:
        headers = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})}
        # `base` comes from whoever runs this, the paths are ours and an entry number: nothing to traverse (NOSONAR).
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(base + "/api/v1" + path, data, headers, method=method)  # NOSONAR
        with urllib.request.urlopen(req, timeout=20, context=tls) as resp:
            return json.load(resp)

    health = call("GET", "/health")
    if not (health.get("ok") and health.get("open")):
        raise SystemExit(f"not an open, healthy relay: {health}")
    token = call("POST", "/register", {"name": "smoke test"})["device_token"]
    try:
        end = time.monotonic() + wait
        while not (rows := call("GET", "/entries?limit=5", token=token)["entries"]):
            if time.monotonic() > end:
                raise SystemExit("a new account got no articles")
            time.sleep(2)
        article = call("GET", f"/entries/{int(rows[0]['id'])}", token=token)
        feeds = call("GET", "/session", token=token)["counts"]["feeds"]
        if not article.get("title") or not feeds:
            raise SystemExit("an article without a title, or no feeds")
    finally:
        call("POST", "/unpair", {}, token)
    return f"ok: {health['version']}, {feeds} feeds, articles arrive, account removed"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base", help="the relay's address, such as https://sympress.ssoggy.com:9443")
    ap.add_argument("--cert", help="the only certificate to accept (PEM)")
    ap.add_argument("--wait", type=float, default=60, help="seconds to wait for the first articles")
    args = ap.parse_args(argv)
    print(smoke(args.base.rstrip("/"), args.cert, args.wait))
    return 0


if __name__ == "__main__":
    sys.exit(main())
