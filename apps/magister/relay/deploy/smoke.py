#!/usr/bin/env python3
"""Does the public relay work for a phone that was just installed?

Makes an account like the app does, asks for a code, types it on the page like a computer does, and removes the account.
It doesn't sign in to Magister. TLS is checked the way the phone checks it: only the certificate built into the app is
accepted. Standard library only.

    smoke.py https://symmagister.ssoggy.com:9443 --page https://symmagister.ssoggy.com --cert ../../phone/certs/relay.crt
"""

from __future__ import annotations

import argparse
import json
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request


def pinned(cert: str) -> ssl.SSLContext:
    # Only that very certificate is trusted, so its name (another service's) adds nothing. The phone does the same.
    tls = ssl.create_default_context(cafile=cert)  # NOSONAR
    tls.check_hostname = False  # NOSONAR
    tls.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return tls


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base")
    ap.add_argument("--page", help="where a computer signs in (default: the same address)")
    ap.add_argument("--cert")
    args = ap.parse_args()
    tls = pinned(args.cert) if args.cert else None

    def call(method: str, path: str, body: dict | None = None, token: str = "") -> dict:
        headers = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})}
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(args.base + "/api/v1" + path, data, headers, method=method)  # NOSONAR
        with urllib.request.urlopen(request, timeout=20, context=tls) as answer:
            return json.load(answer)

    health = call("GET", "/health")
    if not (health["ok"] and health["open"] and health["app"] == "symmagister-relay"):
        sys.exit(f"not the public relay: {health}")
    token = call("POST", "/register", {"name": "rooktest"})["device_token"]
    try:
        session = call("GET", "/session", token=token)
        if session["account"] is not None or not session["open"]:
            sys.exit("a new account isn't empty")
        code = call("POST", "/link", {}, token)["code"]
        browser = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(),
                                             urllib.request.HTTPSHandler(context=None if args.page else tls))
        form = urllib.parse.urlencode({"code": code}).encode()
        page = args.page or args.base
        with browser.open(urllib.request.Request(page + "/code", form, {"Origin": page}), timeout=20) as answer:  # NOSONAR
            if "rooktest" not in answer.read().decode():
                sys.exit("the code didn't open the sign-in page")
    finally:
        call("POST", "/unpair", {}, token)
    try:
        call("GET", "/session", token=token)
        sys.exit("the account is still there after uncoupling")
    except urllib.error.HTTPError as e:
        if e.code != 401:
            raise
    print("the public relay works for a new phone")


if __name__ == "__main__":
    main()
