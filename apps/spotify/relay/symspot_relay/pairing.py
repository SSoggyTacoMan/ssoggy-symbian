"""Pairing: only phones you approved can use the relay.

The relay controls Spotify accounts and listens on the network, so every
phone request carries a token. To get one, the phone asks to pair and shows
a code such as KQ7M-4HXT. On the LAN you approve it on the relay computer's
setup page; with a public setup site you type it there. Each phone belongs
to one account. Tokens are stored hashed in ~/.config/symspot/phones.json.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass, field

from .accounts import MAIN, new_code
from .store import JsonStore

REQUEST_TTL = 600.0
MAX_PENDING = 5


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class PairRequest:
    id: str
    code: str
    name: str
    source: str = ""  # the requesting IP, shown on the setup page
    created: float = field(default_factory=time.monotonic)
    state: str = "pending"  # pending | approved | denied
    token: str | None = None


class Pairing:
    def __init__(self, store: JsonStore) -> None:
        self.store = store
        self.requests: dict[str, PairRequest] = {}

    # --- phones ------------------------------------------------------------
    def phones(self, account: str | None = None) -> dict[str, dict]:
        """Paired phones (of one account, if given). Phones paired before
        accounts existed belong to "main"."""
        phones = dict(self.store.load().get("phones", {}))
        if account is None:
            return phones
        return {k: v for k, v in phones.items() if v.get("account", MAIN) == account}

    def check(self, token: str | None) -> str | None:
        """The account of the phone with this token, or None."""
        if not token or len(token) > 200:
            return None
        digest = _hash(token)
        phones = self.phones()
        # compare_digest over every stored hash: no timing hint about prefixes.
        found = None
        for key in phones:
            if secrets.compare_digest(key, digest):
                found = key
        if found is None:
            return None
        entry = phones[found]
        if time.time() - entry.get("last_seen", 0) > 3600:
            entry["last_seen"] = int(time.time())
            self._save_phones(phones)
        return str(entry.get("account", MAIN))

    def revoke(self, key: str, account: str) -> bool:
        phones = self.phones()
        if phones.get(key, {}).get("account", MAIN) != account:
            return False
        del phones[key]
        self._save_phones(phones)
        return True

    def remove_account(self, account: str) -> None:
        phones = {k: v for k, v in self.phones().items() if v.get("account", MAIN) != account}
        self._save_phones(phones)

    def _save_phones(self, phones: dict[str, dict]) -> None:
        self.store.update(phones=phones)

    # --- requests ----------------------------------------------------------
    def _expire(self) -> None:
        now = time.monotonic()
        self.requests = {
            k: r for k, r in self.requests.items() if now - r.created < REQUEST_TTL
        }

    def request(self, name: str, source: str = "") -> PairRequest:
        self._expire()
        # The relay may face the internet: one open request per address, so
        # a stranger asking over and over can't push yours off the list.
        if source:
            for r in [r for r in self.requests.values() if r.state == "pending" and r.source == source]:
                del self.requests[r.id]
        pending = [r for r in self.requests.values() if r.state == "pending"]
        if len(pending) >= MAX_PENDING:
            oldest = min(pending, key=lambda r: r.created)
            del self.requests[oldest.id]
        name = "".join(ch for ch in name if ch.isprintable())[:40].strip() or "Phone"
        req = PairRequest(
            id=secrets.token_urlsafe(16),
            # Long enough that it can't be guessed on the public setup site.
            code=new_code(),
            name=name,
            source=source,
        )
        self.requests[req.id] = req
        return req

    def find_by_code(self, code: str) -> PairRequest | None:
        found = None
        for r in self.pending():
            if code and secrets.compare_digest(r.code, code):
                found = r
        return found

    def pending(self) -> list[PairRequest]:
        self._expire()
        return [r for r in self.requests.values() if r.state == "pending"]

    def approve(self, req_id: str, account: str = MAIN) -> bool:
        self._expire()
        req = self.requests.get(req_id)
        if not req or req.state != "pending":
            return False
        token = secrets.token_urlsafe(32)
        phones = self.phones()
        phones[_hash(token)] = {
            "name": req.name,
            "account": account,
            "created": int(time.time()),
            "last_seen": int(time.time()),
        }
        self._save_phones(phones)
        req.state, req.token = "approved", token
        return True

    def deny(self, req_id: str) -> bool:
        req = self.requests.get(req_id)
        if not req or req.state != "pending":
            return False
        req.state = "denied"
        return True

    def peek(self, req_id: str) -> str | None:
        """The code of a request still waiting, without handing anything over."""
        self._expire()
        req = self.requests.get(req_id)
        return req.code if req and req.state == "pending" else None

    def status(self, req_id: str) -> dict:
        self._expire()
        req = self.requests.get(req_id)
        if not req:
            return {"state": "expired"}
        if req.state == "approved":
            # Hand the token over once, then forget it.
            del self.requests[req_id]
            return {"state": "approved", "token": req.token}
        return {"state": req.state, "code": req.code}
