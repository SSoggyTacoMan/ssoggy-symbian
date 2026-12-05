"""Accounts on the relay, and which browsers may manage them.

On the home LAN the relay has one account, "main", run from the setup page
on the relay computer (which trusts whoever sits at it).

With a public setup site (https://symspot.example.com) anyone can make an
account, and each account is fully separate: its own Spotify app and
sign-in, its own player (librespot) and its own phones. A person's phone is
their key:

* **New account** – the phone asks to pair and shows a code. Typed into the
  site by a browser that isn't signed in, it makes a new account, pairs the
  phone to it and signs that browser in.
* **Another computer later** – a paired phone asks for a sign-in code
  (Settings → Sign in on a computer) and the browser types it.

Only hashes of session tokens are stored. Codes live in memory for ten
minutes.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from pathlib import Path
from typing import Any

from .store import JsonStore

MAIN = "main"
SESSION_DAYS = 180
CODE_TTL = 600.0
# Letters and digits that can't be mistaken for each other.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
# Wrong codes allowed per address before it has to wait.
MAX_FAILURES = 10
FAILURE_WINDOW = 600.0
# New accounts allowed per address per day (each one runs a player).
MAX_NEW_PER_DAY = 3
# Accounts that never got a Spotify Client ID are removed after this long,
# so abandoned ones don't fill the relay up.
UNUSED_TTL = 24 * 3600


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


class AccountsFull(Exception):
    pass


class Accounts:
    """The list of accounts, browser sessions, sign-in codes and rate limits."""

    def __init__(self, store: JsonStore, max_accounts: int = 10) -> None:
        self.store = store
        self.max_accounts = max_accounts
        self._browser_codes: dict[str, tuple[str, float]] = {}  # code -> (account, expires)
        self._failures: dict[str, list[float]] = {}
        self._created: dict[str, list[float]] = {}

    # --- accounts ---------------------------------------------------------------
    def all(self) -> dict[str, dict[str, Any]]:
        return dict(self.store.load().get("accounts", {}))

    def get(self, account_id: str) -> dict[str, Any] | None:
        return self.all().get(account_id)

    def ensure_main(self) -> None:
        """The LAN relay's single account (its files stay where they always were)."""
        accounts = self.all()
        if MAIN not in accounts:
            accounts[MAIN] = {"name": "", "created": int(time.time())}
            self.store.update(accounts=accounts)

    def create(self, name: str, source: str = "") -> str:
        accounts = self.all()
        if len([a for a in accounts if a != MAIN]) >= self.max_accounts:
            raise AccountsFull("This relay is full. Ask its owner to make room.")
        if source and self.created_recently(source) >= MAX_NEW_PER_DAY:
            raise AccountsFull("Too many new accounts from this address today. Try again tomorrow.")
        account_id = secrets.token_hex(6)
        name = "".join(ch for ch in name if ch.isprintable())[:40].strip()
        accounts[account_id] = {"name": name, "created": int(time.time())}
        self.store.update(accounts=accounts)
        if source:
            self._created.setdefault(source, []).append(time.monotonic())
        return account_id

    def delete(self, account_id: str) -> bool:
        data = self.store.load()
        accounts = dict(data.get("accounts", {}))
        if accounts.pop(account_id, None) is None:
            return False
        sessions = {k: v for k, v in data.get("sessions", {}).items() if v.get("account") != account_id}
        self.store.update(accounts=accounts, sessions=sessions)
        self._browser_codes = {c: v for c, v in self._browser_codes.items() if v[0] != account_id}
        return True

    def created_recently(self, source: str) -> int:
        now = time.monotonic()
        recent = [t for t in self._created.get(source, []) if now - t < 86400]
        self._created[source] = recent
        return len(recent)

    # --- sessions -----------------------------------------------------------------
    def new_session(self, account_id: str) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        data = self.store.load()
        sessions = {k: v for k, v in data.get("sessions", {}).items() if v.get("expires", 0) > now}
        sessions[_hash(token)] = {
            "account": account_id, "created": int(now), "expires": int(now + SESSION_DAYS * 86400),
        }
        self.store.update(sessions=sessions)
        return token

    def session_account(self, token: str | None) -> str | None:
        """The account a browser's session cookie belongs to, if it's valid."""
        if not token or len(token) > 200:
            return None
        digest = _hash(token)
        data = self.store.load()
        accounts = data.get("accounts", {})
        found = None
        for key, entry in data.get("sessions", {}).items():
            if (secrets.compare_digest(key, digest) and entry.get("expires", 0) > time.time()
                    and entry.get("account") in accounts):
                found = entry["account"]
        return found

    def end_session(self, token: str | None) -> None:
        if not token:
            return
        data = self.store.load()
        sessions = dict(data.get("sessions", {}))
        if sessions.pop(_hash(token), None) is not None:
            self.store.update(sessions=sessions)

    # --- sign-in codes from a paired phone ---------------------------------------
    def browser_code(self, account_id: str) -> str:
        now = time.monotonic()
        self._browser_codes = {c: v for c, v in self._browser_codes.items() if v[1] > now}
        code = new_code()
        self._browser_codes[code] = (account_id, now + CODE_TTL)
        return code

    def redeem_browser_code(self, code: str) -> tuple[str, str] | None:
        """(account, new session token) for a valid code (works once)."""
        hit = self._browser_codes.pop(code, None)
        if hit is None or hit[1] < time.monotonic() or self.get(hit[0]) is None:
            return None
        return hit[0], self.new_session(hit[0])

    # --- guessing -------------------------------------------------------------------
    def blocked(self, source: str) -> bool:
        now = time.monotonic()
        recent = [t for t in self._failures.get(source, []) if now - t < FAILURE_WINDOW]
        self._failures[source] = recent
        return len(recent) >= MAX_FAILURES

    def failed(self, source: str) -> None:
        self._failures.setdefault(source, []).append(time.monotonic())
        if len(self._failures) > 1000:
            self._failures = {k: v for k, v in self._failures.items() if v}


def account_dir(config_dir: Path, account_id: str) -> Path:
    """Where an account keeps its files. "main" uses the relay's own folder,
    as the single-user relay always did, so existing setups keep working."""
    return config_dir if account_id == MAIN else config_dir / "accounts" / account_id
