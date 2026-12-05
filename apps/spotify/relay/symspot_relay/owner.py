"""Who may use the public setup site (https://symspot.example.com).

The setup page on 127.0.0.1 trusts whoever sits at the relay computer. The
public site can be reached by anyone, so it only opens for the relay's
owner: a browser holding an owner session cookie.

A browser becomes the owner's in one of two ways:

* **Claim link** – the first time only. The relay makes a one-time link
  (printed in its log, and kept in ``claim.txt`` next to its settings) and
  the first browser to open it becomes the owner's.
* **Sign-in code from a paired phone** – any time after. The phone already
  proves it is yours (its pairing token), so it can ask for a short code
  that signs a new browser in.

Only hashes of session tokens and claim tokens are stored.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from pathlib import Path

from .store import JsonStore

SESSION_DAYS = 180
CODE_TTL = 600.0
# Letters and digits that can't be mistaken for each other.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
# Wrong codes allowed per address before it has to wait.
MAX_FAILURES = 10
FAILURE_WINDOW = 600.0


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_code() -> str:
    """A code people type: 8 characters, about 40 bits ("KQ7M4HXT")."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def normalize_code(text: str) -> str:
    """What the person typed -> the stored form: upper case, no dashes or spaces."""
    return "".join(ch for ch in text.upper() if ch.isalnum())[:32]


def show_code(code: str) -> str:
    """'KQ7M4HXT' -> 'KQ7M-4HXT'."""
    return f"{code[:4]}-{code[4:]}" if len(code) == 8 else code


class Owner:
    def __init__(self, store: JsonStore, claim_file: Path) -> None:
        self.store = store
        self.claim_file = claim_file
        self._browser_codes: dict[str, float] = {}
        self._failures: dict[str, list[float]] = {}

    # --- claim ---------------------------------------------------------------
    @property
    def claimed(self) -> bool:
        return bool(self.store.load().get("claimed"))

    def claim_token(self) -> str | None:
        """The one-time claim token while nobody owns the relay, else None."""
        if self.claimed:
            return None
        data = self.store.load()
        try:
            token = self.claim_file.read_text().strip()
        except OSError:
            token = ""
        if not token or data.get("claim_hash") != _hash(token):
            token = secrets.token_urlsafe(24)
            self.claim_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.claim_file.touch(mode=0o600)
            self.claim_file.write_text(token + "\n")
            self.store.update(claim_hash=_hash(token))
        return token

    def redeem_claim(self, token: str) -> str | None:
        """A new session if `token` is the valid claim token (works once)."""
        data = self.store.load()
        if data.get("claimed") or not data.get("claim_hash") or not token:
            return None
        if not secrets.compare_digest(_hash(token), data["claim_hash"]):
            return None
        self.store.update(claimed=True, claim_hash=None)
        self.claim_file.unlink(missing_ok=True)
        return self.new_session()

    def reset(self) -> str:
        """Forget every owner session and make a new claim link (relay CLI)."""
        self.store.save({})
        self.claim_file.unlink(missing_ok=True)
        token = self.claim_token()
        assert token is not None
        return token

    # --- sessions --------------------------------------------------------------
    def new_session(self) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        data = self.store.load()
        sessions = {
            k: v for k, v in data.get("sessions", {}).items()
            if v.get("expires", 0) > now
        }
        sessions[_hash(token)] = {"created": int(now), "expires": int(now + SESSION_DAYS * 86400)}
        self.store.update(sessions=sessions, claimed=True)
        return token

    def check_session(self, token: str | None) -> bool:
        if not token or len(token) > 200:
            return False
        digest = _hash(token)
        found = None
        for key, entry in self.store.load().get("sessions", {}).items():
            if secrets.compare_digest(key, digest) and entry.get("expires", 0) > time.time():
                found = key
        return found is not None

    def end_session(self, token: str | None) -> None:
        if not token:
            return
        data = self.store.load()
        sessions = data.get("sessions", {})
        if sessions.pop(_hash(token), None) is not None:
            self.store.update(sessions=sessions)

    # --- sign-in codes from a paired phone ---------------------------------------
    def browser_code(self) -> str:
        now = time.monotonic()
        self._browser_codes = {c: t for c, t in self._browser_codes.items() if t > now}
        code = new_code()
        self._browser_codes[code] = now + CODE_TTL
        return code

    def redeem_browser_code(self, code: str) -> str | None:
        expires = self._browser_codes.pop(code, None)
        if expires is None or expires < time.monotonic():
            return None
        return self.new_session()

    # --- guessing ----------------------------------------------------------------
    def blocked(self, source: str) -> bool:
        now = time.monotonic()
        recent = [t for t in self._failures.get(source, []) if now - t < FAILURE_WINDOW]
        self._failures[source] = recent
        return len(recent) >= MAX_FAILURES

    def failed(self, source: str) -> None:
        self._failures.setdefault(source, []).append(time.monotonic())
        if len(self._failures) > 1000:
            self._failures = {k: v for k, v in self._failures.items() if v}
