"""Signed requests: the phone proves it holds its key without sending it (plain-HTTP relays).

Over TLS the phone sends its key in the X-Api-Key header. A phone that cannot do TLS 1.2 talks plain
HTTP, where that header can be read by anyone on the path; there it signs each request instead
(docs/PROTOCOL.md, "Signed requests"):

  X-Belle-Id     sign_id(key): which key, without the key
  X-Belle-Time   unix seconds; refused when more than SKEW away from the relay's clock
  X-Belle-Nonce  16-64 letters/digits, never reused within NONCE_TTL
  X-Belle-Sig    hex HMAC-SHA256(sign_secret(key), canonical(...))

canonical() binds method, path with query (as sent on the wire), time, nonce and a SHA-256 of the
body, so a captured request cannot be replayed, re-timed, re-targeted or given another body.
The relay stores sign_id and sign_secret (not the key): a copy of relay.db can sign requests to this
relay, as it could already forge webhooks with the hook secrets in it. Keep backups private.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time

SKEW = 300          # seconds of clock difference accepted either way
# A nonce recorded at time t can only be replayed while the replay's timestamp is
# still within SKEW of t, so entries older than SKEW are safe to forget.
NONCE_TTL = SKEW
MAX_SEEN = 100_000  # hard cap on the in-memory nonce set, even under a flood
NONCE_RE = re.compile(r"^[A-Za-z0-9]{16,64}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
TIME_RE = re.compile(r"^[0-9]{1,12}$")  # ASCII only: str.isdigit() would take other scripts' digits


def sign_id(key: str) -> str:
    return hashlib.sha256(("symchat-id\n" + key).encode()).hexdigest()[:32]


def sign_secret(key: str) -> bytes:
    return hashlib.sha256(("symchat-sign\n" + key).encode()).digest()


def canonical(method: str, target: bytes, ts: str, nonce: str, body: bytes) -> bytes:
    """target: the request target exactly as sent, path plus '?query' when there is one."""
    return b"\n".join([method.upper().encode(), target, ts.encode(), nonce.encode(),
                       hashlib.sha256(body).hexdigest().encode()])


def sign(secret: bytes, method: str, target: bytes, ts: str, nonce: str, body: bytes) -> str:
    return hmac.new(secret, canonical(method, target, ts, nonce, body), hashlib.sha256).hexdigest()


class Nonces:
    """Nonces seen in the last NONCE_TTL seconds, per user. In memory: a relay restart forgets them,
    which is safe because the time window (SKEW) still bounds a replay to before the restart."""

    def __init__(self) -> None:
        self.seen: dict[tuple[int, str], float] = {}
        self.pruned = 0.0

    def use(self, uid: int, nonce: str, now: float) -> bool:
        if now - self.pruned > 60 or len(self.seen) >= MAX_SEEN:
            self.seen = {k: t for k, t in self.seen.items() if now - t < NONCE_TTL}
            self.pruned = now
            if len(self.seen) >= MAX_SEEN:  # still full: forget the oldest
                for k, _ in sorted(self.seen.items(), key=lambda kv: kv[1])[: len(self.seen) - MAX_SEEN // 2]:
                    del self.seen[k]
        if (uid, nonce) in self.seen:
            return False
        self.seen[(uid, nonce)] = now
        return True


class Refused(Exception):
    """Why a signed request was refused; the message goes to the log, the phone only sees 401."""


def precheck(headers, lookup, now: float | None = None):
    """Everything that needs no body: header format, time window, known id. Returns (user, ts, nonce, sig)
    or raises Refused, so a request that cannot be valid is refused before its body is read."""
    now = time.time() if now is None else now
    sid, ts, nonce, sig = (headers.get(h, "") for h in ("x-belle-id", "x-belle-time", "x-belle-nonce", "x-belle-sig"))
    if not (sid and ts and nonce and sig):
        raise Refused("incomplete signature headers")
    if not TIME_RE.match(ts) or abs(now - int(ts)) > SKEW:
        raise Refused("time outside the window")
    if not NONCE_RE.match(nonce) or not HEX64.match(sig):
        raise Refused("malformed nonce or signature")
    u = lookup(sid)
    if u is None or not u["sign_key"]:
        # Same work as a real check, so a wrong id and a wrong signature take the same time.
        hmac.compare_digest(sign(b"\0" * 32, "GET", b"/", ts, nonce, b""), sig)
        raise Refused("unknown id")
    return u, ts, nonce, sig


def verify(u, ts: str, nonce: str, sig: str, method: str, target: bytes, body: bytes, nonces: Nonces,
           now: float | None = None):
    """The signature over method, target and body; then the nonce is spent. Returns the user row."""
    now = time.time() if now is None else now
    want = sign(bytes.fromhex(u["sign_key"]), method, target, ts, nonce, body)
    if not hmac.compare_digest(want, sig):
        raise Refused("bad signature")
    if not nonces.use(u["id"], nonce, now):
        raise Refused("nonce reused")
    return u


def check(headers, method: str, target: bytes, body: bytes, lookup, nonces: Nonces, now: float | None = None):
    """Returns the user row for a correctly signed request, or raises Refused.
    lookup(sign_id) -> row with "id" and "sign_key" (hex), or None."""
    u, ts, nonce, sig = precheck(headers, lookup, now)
    return verify(u, ts, nonce, sig, method, target, body, nonces, now)


def time_proof(sign_key_hex: str, t: int, nonce: str) -> str:
    """/health's answer to a phone that sent its id and a fresh nonce: proves the time came from this relay,
    so a man in the middle cannot move the phone's clock (and get requests signed for later)."""
    msg = b"symchat-time\n%d\n%s" % (t, nonce.encode())
    return hmac.new(bytes.fromhex(sign_key_hex), msg, hashlib.sha256).hexdigest()
