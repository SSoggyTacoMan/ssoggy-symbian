#!/usr/bin/env python3
"""Sign and verify the store's catalog.json with Ed25519 (RFC 8032).

The sha256 values in catalog.json protect each .sis only as far as the catalog itself can be
trusted. Signing the catalog closes that gap: the phone (phone/src/ed25519.cpp) checks
catalog.json.sig against a public key compiled into Symstore, so neither the relay nor anything
else between GitHub and the phone can hand out a catalog of its own.

  keygen --out FILE                 make a key pair: the private key (64 hex digits) goes to FILE,
                                    readable only by you; the public key is printed for version.h
  sign CATALOG [--out SIG]          sign with the private key in $STORE_SIGNING_KEY (never an
                                    argument, so it stays out of process lists and shell history)
  public-key                        print the public key of $STORE_SIGNING_KEY, as the version.h line
  verify CATALOG SIG [--public-key HEX | --version-h FILE]
                                    check a signature, by default against the key in
                                    phone/src/version.h (what phones will use)

catalog.json.sig is exactly 128 lower-case hex digits (R || S) and one "\\n". The phone refuses
anything else.

Plain Python, no packages: store-release.yml and the tests run it on a bare runner. Pure-Python
Ed25519 is slow and not constant-time, which is fine for signing one file on a CI runner that
holds the key for a few seconds; don't reuse it for anything that signs on demand.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import os
import re
import sys
from pathlib import Path

KEY_ENV = "STORE_SIGNING_KEY"
VERSION_H = Path(__file__).resolve().parent.parent / "phone" / "src" / "version.h"
SIG_RE = re.compile(r"^[0-9a-f]{128}\n$")
HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
PEM_RE = re.compile(r"-----BEGIN PRIVATE KEY-----(.*?)-----END PRIVATE KEY-----", re.S)
# DER of an Ed25519 PKCS#8 private key (RFC 8410) up to the 32-byte seed, as `openssl genpkey -algorithm
# ed25519` and most key managers write it.
PKCS8_ED25519_PREFIX = bytes.fromhex("302e020100300506032b657004220420")

# ---------------------------------------------------------------- Ed25519 (RFC 8032 section 5.1)

P = 2 ** 255 - 19
L = 2 ** 252 + 27742317777372353535851937790883648493
D = -121665 * pow(121666, P - 2, P) % P
SQRT_M1 = pow(2, (P - 1) // 4, P)


def _sha512(*parts: bytes) -> bytes:
    h = hashlib.sha512()
    for p in parts:
        h.update(p)
    return h.digest()


def _add(p, q):
    """Point addition in extended coordinates (X, Y, Z, T)."""
    a = (p[1] - p[0]) * (q[1] - q[0]) % P
    b = (p[1] + p[0]) * (q[1] + q[0]) % P
    c = 2 * p[3] * q[3] * D % P
    d = 2 * p[2] * q[2] % P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % P, g * h % P, f * g % P, e * h % P)


def _mul(s: int, p):
    q = (0, 1, 1, 0)    # the neutral element
    while s > 0:
        if s & 1:
            q = _add(q, p)
        p = _add(p, p)
        s >>= 1
    return q


def _equal(p, q) -> bool:
    return (p[0] * q[2] - q[0] * p[2]) % P == 0 and (p[1] * q[2] - q[1] * p[2]) % P == 0


def _recover_x(y: int, sign: int) -> int | None:
    if y >= P:
        return None
    x2 = (y * y - 1) * pow(D * y * y + 1, P - 2, P) % P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (P + 3) // 8, P)
    if (x * x - x2) % P != 0:
        x = x * SQRT_M1 % P
    if (x * x - x2) % P != 0:
        return None
    if (x & 1) != sign:
        x = P - x
    return x


_GY = 4 * pow(5, P - 2, P) % P
_GX = _recover_x(_GY, 0)
G = (_GX, _GY, 1, _GX * _GY % P)


def _compress(p) -> bytes:
    zinv = pow(p[2], P - 2, P)
    x, y = p[0] * zinv % P, p[1] * zinv % P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _decompress(s: bytes):
    if len(s) != 32:
        return None
    y = int.from_bytes(s, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % P)


def _expand(seed: bytes) -> tuple[int, bytes]:
    if len(seed) != 32:
        raise ValueError("an Ed25519 private key is 32 bytes")
    h = _sha512(seed)
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key(seed: bytes) -> bytes:
    a, _ = _expand(seed)
    return _compress(_mul(a, G))


def sign(seed: bytes, msg: bytes) -> bytes:
    a, prefix = _expand(seed)
    pub = _compress(_mul(a, G))
    r = int.from_bytes(_sha512(prefix, msg), "little") % L
    big_r = _compress(_mul(r, G))
    k = int.from_bytes(_sha512(big_r, pub, msg), "little") % L
    s = (r + k * a) % L
    return big_r + int.to_bytes(s, 32, "little")


def verify(pub: bytes, msg: bytes, sig: bytes) -> bool:
    if len(pub) != 32 or len(sig) != 64:
        return False
    a = _decompress(pub)
    r = _decompress(sig[:32])
    if a is None or r is None:
        return False
    s = int.from_bytes(sig[32:], "little")
    if s >= L:
        return False
    k = int.from_bytes(_sha512(sig[:32], pub, msg), "little") % L
    return _equal(_mul(s, G), _add(r, _mul(k, a)))


# ---------------------------------------------------------------- the files

class SignError(Exception):
    pass


def seed_from_env(env: dict | None = None) -> bytes:
    raw = (os.environ if env is None else env).get(KEY_ENV, "").strip()
    if not raw:
        raise SignError(f"{KEY_ENV} is not set. Add the repository secret {KEY_ENV} (apps/store/README.md, "
                        f"'Signing the catalog'); without it the release would ship a catalog phones refuse.")
    if HEX64_RE.match(raw):
        return bytes.fromhex(raw)
    pem = PEM_RE.search(raw.replace("\\n", "\n"))
    if pem:
        try:
            der = base64.b64decode(re.sub(r"\s+", "", pem.group(1)), validate=True)
        except (binascii.Error, ValueError):
            der = b""
        if len(der) == 48 and der.startswith(PKCS8_ED25519_PREFIX):
            return der[16:]
        raise SignError(f"{KEY_ENV} holds a PEM key that is not an Ed25519 PKCS#8 private key.")
    raise SignError(f"{KEY_ENV} must be 64 hex digits (`sign_catalog.py keygen`) or an Ed25519 PEM private key "
                    f"(-----BEGIN PRIVATE KEY-----).")


def signature_file(seed: bytes, catalog: bytes) -> str:
    return sign(seed, catalog).hex() + "\n"


def parse_signature_file(text: str) -> bytes | None:
    """Same rule as the phone's verifyCatalogSignature: 128 hex digits, one optional "\\n"."""
    if text.endswith("\n"):
        text = text[:-1]
    if not re.fullmatch(r"[0-9a-fA-F]{128}", text):
        return None
    return bytes.fromhex(text)


def public_key_from_version_h(text: str) -> bytes:
    m = re.search(r"#define\s+STORE_CATALOG_PUBLIC_KEY[\s\\]*\{([^}]*)\}", text)
    if not m:
        raise SignError("no STORE_CATALOG_PUBLIC_KEY { ... } in version.h")
    values = [int(v, 16) for v in re.findall(r"0x([0-9a-fA-F]{2})\b", m.group(1))]
    if len(values) != 32 or len(re.findall(r"0x", m.group(1))) != 32:
        raise SignError("STORE_CATALOG_PUBLIC_KEY must be 32 bytes written as 0xNN")
    return bytes(values)


def c_array(pub: bytes) -> str:
    return "{" + ", ".join(f"0x{b:02x}" for b in pub) + "}"


def _cmd_keygen(args) -> int:
    out = Path(args.out)
    if out.exists():
        raise SignError(f"{out} exists; not overwriting a key")
    seed = os.urandom(32)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(seed.hex() + "\n")
    pub = public_key(seed)
    print(f"private key written to {out} (keep it secret; it becomes the {KEY_ENV} repository secret)")
    print(f"public key: {pub.hex()}")
    print(f"for apps/store/phone/src/version.h:\n#define STORE_CATALOG_PUBLIC_KEY {c_array(pub)}")
    return 0


def _cmd_public_key(args) -> int:
    pub = public_key(seed_from_env())
    print(f"public key: {pub.hex()}")
    print(f"#define STORE_CATALOG_PUBLIC_KEY {c_array(pub)}")
    return 0


def _cmd_sign(args) -> int:
    seed = seed_from_env()
    catalog = Path(args.catalog).read_bytes()
    out = Path(args.out) if args.out else Path(str(args.catalog) + ".sig")
    out.write_text(signature_file(seed, catalog), encoding="ascii", newline="\n")
    print(f"signed {args.catalog} -> {out} (public key {public_key(seed).hex()})")
    return 0


def _cmd_verify(args) -> int:
    if args.public_key:
        if not HEX64_RE.match(args.public_key):
            raise SignError("--public-key must be 64 hex digits")
        pub = bytes.fromhex(args.public_key)
    else:
        pub = public_key_from_version_h(Path(args.version_h).read_text(encoding="utf-8"))
    sig = parse_signature_file(Path(args.sig).read_text(encoding="ascii", errors="replace"))
    if sig is None:
        raise SignError(f"{args.sig} is not 128 hex digits and a newline")
    if not verify(pub, Path(args.catalog).read_bytes(), sig):
        raise SignError(f"{args.sig} is not a valid signature of {args.catalog} under {pub.hex()}")
    print(f"ok: {args.catalog} is signed by {pub.hex()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen", help="make a new key pair")
    k.add_argument("--out", required=True, help="file for the private key (must not exist)")
    s = sub.add_parser("sign", help=f"sign with ${KEY_ENV}")
    s.add_argument("catalog")
    s.add_argument("--out", help="default: CATALOG.sig")
    sub.add_parser("public-key", help=f"print the public key of ${KEY_ENV}")
    v = sub.add_parser("verify", help="check a signature")
    v.add_argument("catalog")
    v.add_argument("sig")
    v.add_argument("--public-key", help="64 hex digits (default: the key in version.h)")
    v.add_argument("--version-h", default=str(VERSION_H))
    args = ap.parse_args(argv)
    try:
        return {"keygen": _cmd_keygen, "public-key": _cmd_public_key, "sign": _cmd_sign, "verify": _cmd_verify}[args.cmd](args)
    except SignError as e:
        prefix = "::error::" if os.environ.get("GITHUB_ACTIONS") == "true" else "error: "
        print(prefix + str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
