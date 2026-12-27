"""Who may talk to this relay: phones paired with a one-time code, and the operator with the relay key."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time

from .demo import PAIR_CODE
from .errors import RelayError
from .sanitize import one_line
from .store import Store

CODE_TTL = 5 * 60
CODE_TRIES = 5              # wrong guesses before a code is dead
SESSION_TTL = 60 * 60       # the operator's browser
MAX_SESSIONS = 20


class Failures:
    """Wrong codes and keys, per address and in total. In memory: a restart forgives."""

    def __init__(self, per_source: int = 5, window: int = 600, total: int = 30, clock=time.monotonic):
        self.per_source, self.window, self.total, self.clock = per_source, window, total, clock
        self._log: list[tuple[float, str]] = []

    def check(self, source: str) -> None:
        since = self.clock() - self.window
        self._log = [(t, s) for t, s in self._log if t > since]
        if len(self._log) >= self.total or sum(s == source for _, s in self._log) >= self.per_source:
            raise RelayError(429, "too_many_tries", "Te veel foute pogingen. Wacht tien minuten.",
                             retry_after=self.window)

    def note(self, source: str) -> None:
        self._log.append((self.clock(), source))


class Pairing:
    """Six digits, shown to the operator, typed on the phone. One code at a time, kept in the database so
    `--pair` works next to a running relay."""

    def __init__(self, store: Store, demo: bool = False):
        self.store = store
        self.demo = demo
        self.failures = Failures()

    @staticmethod
    def _hash(code: str) -> str:
        return hashlib.sha256(b"symmagister pair v1\0" + code.encode()).hexdigest()

    def new_code(self) -> str:
        if self.demo:
            return PAIR_CODE
        code = f"{secrets.randbelow(10 ** 6):06d}"
        self.store.kv_set("pair", json.dumps({"hash": self._hash(code), "expires": self.store.now() + CODE_TTL,
                                              "tries": 0}))
        return code

    def redeem(self, code: str, name: str, source: str) -> str:
        """The new phone's token, or a RelayError that says what is wrong with the code."""
        self.failures.check(source)
        code = "".join(c for c in code if c.isdigit())[:12]
        try:
            self._check(code)
        except RelayError:
            self.failures.note(source)
            raise
        return self.store.add_device(one_line(name, 40) or "Telefoon")

    def _check(self, code: str) -> None:
        if self.demo:
            if not hmac.compare_digest(code, PAIR_CODE):
                raise RelayError(403, "code_invalid", f"Deze code klopt niet. In de demo is het {PAIR_CODE}.")
            return
        stored = self.store.kv_get("pair")
        pending = json.loads(stored) if stored else None
        if pending is None or pending["expires"] <= self.store.now() or pending["tries"] >= CODE_TRIES:
            raise RelayError(403, "code_expired", "Deze code is verlopen. Maak een nieuwe op de relaypagina.")
        if not hmac.compare_digest(self._hash(code), pending["hash"]):
            pending["tries"] += 1
            self.store.kv_set("pair", json.dumps(pending))
            raise RelayError(403, "code_invalid", "Deze code klopt niet.")
        self.store.kv_delete("pair")


class Operator:
    """The person running the relay: the relay key opens the pages, or signs a curl call."""

    def __init__(self, relay_key: str, max_sessions: int = MAX_SESSIONS):
        self.relay_key = relay_key
        self.max_sessions = max_sessions
        self.failures = Failures()
        self._sessions: dict[str, dict] = {}

    def check_key(self, given: str, source: str) -> None:
        self.failures.check(source)
        if not hmac.compare_digest(given.strip().encode(), self.relay_key.encode()):
            self.failures.note(source)
            raise RelayError(403, "bad_key", "Deze relaysleutel klopt niet.")

    def unlock(self) -> str:
        """A new browser session. `csrf` goes into its forms; the rest is what its page shows."""
        self._tidy()
        while len(self._sessions) >= self.max_sessions:
            del self._sessions[next(iter(self._sessions))]
        token = secrets.token_urlsafe(32)
        self._sessions[token] = {"csrf": secrets.token_urlsafe(24), "until": time.monotonic() + SESSION_TTL}
        return token

    def _tidy(self) -> None:
        now = time.monotonic()
        self._sessions = {t: s for t, s in self._sessions.items() if s["until"] > now}

    def session(self, token: str | None) -> dict | None:
        self._tidy()
        return self._sessions.get(token or "")

    def lock(self, token: str | None) -> None:
        self._sessions.pop(token or "", None)
