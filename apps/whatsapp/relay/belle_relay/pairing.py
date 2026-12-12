"""Device pairing: the phone shows a short code, the server owner approves it, the phone gets its key.

An alternative to typing a 9-digit invite code (nokia-whatsapp style, read for the idea only):

  phone   POST /pair                      -> {code: "ABCD-EFGH", token, expires_in, poll}
  owner   python -m belle_relay.admin approve ABCD-EFGH [name]
  phone   POST /pair/poll  X-Pair-Token   -> 202 waiting | 200 {name, key} once | 404 expired

The code is only something to read aloud: it grants nothing until the owner approves it, and only
the phone holding the token (32 random bytes, stored hashed, sent in a header) can collect the key.
No key is stored: it is made when the approved phone collects it.
"""

from __future__ import annotations

import secrets
import time

from .db import DB, hash_key

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I: read aloud and typed on a T9 pad
CODE_LEN = 8
TTL = 15 * 60
POLL = 5
PER_IP_HOUR = 5
ALL_HOUR = 30

SCHEMA = """
CREATE TABLE IF NOT EXISTS pairs (
  code_hash TEXT PRIMARY KEY,
  token_hash TEXT NOT NULL UNIQUE,
  ip TEXT NOT NULL DEFAULT '',
  created INTEGER NOT NULL,
  expires INTEGER NOT NULL,
  approved_name TEXT
);
"""


def ensure(db: DB) -> None:
    with db.lock:
        db.conn.executescript(SCHEMA)


def normalize(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch in ALPHABET)


def pretty(code: str) -> str:
    return code[:4] + "-" + code[4:]


def start(db: DB, ip: str, now: int | None = None) -> dict | None:
    """A new pairing request, or None when this IP or the server asked for too many this hour."""
    now = int(time.time()) if now is None else now
    db.x("DELETE FROM pairs WHERE expires<?", (now,))
    if (db.one("SELECT COUNT(*) n FROM pairs WHERE ip=? AND created>?", (ip, now - 3600))["n"] >= PER_IP_HOUR
            or db.one("SELECT COUNT(*) n FROM pairs WHERE created>?", (now - 3600,))["n"] >= ALL_HOUR):
        return None
    token = secrets.token_urlsafe(32)
    while True:
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))
        if not db.one("SELECT 1 FROM pairs WHERE code_hash=?", (hash_key(code),)):
            break
    db.x("INSERT INTO pairs (code_hash, token_hash, ip, created, expires) VALUES (?,?,?,?,?)",
         (hash_key(code), hash_key(token), ip, now, now + TTL))
    return {"code": pretty(code), "token": token, "expires_in": TTL, "poll": POLL}


def approve(db: DB, code: str, name: str | None = None, now: int | None = None) -> str | None:
    """The owner says yes. Returns the name the phone will have, or None for an unknown/expired code.
    An existing name gets a fresh key (its old phone stops working), like `admin invite`."""
    now = int(time.time()) if now is None else now
    code = normalize(code)
    row = db.one("SELECT * FROM pairs WHERE code_hash=? AND expires>?", (hash_key(code), now))
    if len(code) != CODE_LEN or row is None:
        return None
    if not name:
        while True:
            name = "phone-" + secrets.token_hex(3)
            if not db.user_by_name(name):
                break
    u = db.user_by_name(name)
    if u is not None and u["revoked"]:
        raise ValueError(f"{name!r} is revoked; pick another name")
    db.x("UPDATE pairs SET approved_name=? WHERE code_hash=?", (name, row["code_hash"]))
    return name


def collect(db: DB, token: str, now: int | None = None) -> tuple[str, dict | None]:
    """("waiting", None) | ("done", {name, key}) once | ("gone", None)."""
    now = int(time.time()) if now is None else now
    if not token or len(token) > 100:
        return "gone", None
    with db.lock:
        row = db.one("SELECT * FROM pairs WHERE token_hash=? AND expires>?", (hash_key(token), now))
        if row is None:
            return "gone", None
        if not row["approved_name"]:
            return "waiting", None
        db.x("DELETE FROM pairs WHERE code_hash=?", (row["code_hash"],))
        name = row["approved_name"]
        u = db.user_by_name(name)
        if u is None:
            key = db.issue(name)
        elif u["revoked"]:
            return "gone", None
        else:
            key = db.new_key(u["id"])
    return "done", {"name": name, "key": key}


def pending(db: DB, now: int | None = None) -> list[dict]:
    now = int(time.time()) if now is None else now
    return [{"age": now - r["created"], "ip": r["ip"], "approved": r["approved_name"] or ""}
            for r in db.q("SELECT * FROM pairs WHERE expires>? ORDER BY created", (now,))]
