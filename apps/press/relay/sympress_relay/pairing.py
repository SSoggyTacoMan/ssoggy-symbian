"""One-time pairing codes: 6 digits, 5 minutes, 5 wrong tries."""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Callable

TTL = 5 * 60
MAX_TRIES = 5


class PairError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class Pairing:
    def __init__(self, clock: Callable[[], float], fixed: str = ""):
        self.clock = clock
        self.fixed = fixed  # demo mode: one code that keeps working
        self._code, self._until, self._tries = "", 0.0, 0

    def new_code(self) -> str:
        self._code = self.fixed or f"{secrets.randbelow(10**6):06d}"
        self._until, self._tries = self.clock() + TTL, 0
        return self._code

    def current(self) -> str:
        """The code that is valid now, or ""."""
        return self._code if self._code and self.clock() < self._until else ""

    def redeem(self, code: str) -> None:
        if self.fixed:
            if not hmac.compare_digest(code.encode(), self.fixed.encode()):
                raise PairError("code_invalid", "Deze code klopt niet.")
            return
        if not self._code:
            raise PairError("code_expired", "Er is geen geldige code. Maak op de relay een nieuwe koppelcode.")
        if self.clock() >= self._until:
            self._code = ""
            raise PairError("code_expired", "Deze code is verlopen. Maak op de relay een nieuwe koppelcode.")
        if not hmac.compare_digest(code.encode(), self._code.encode()):
            self._tries += 1
            if self._tries >= MAX_TRIES:
                self._code = ""
                raise PairError("locked", "Te vaak een verkeerde code. Maak op de relay een nieuwe koppelcode.")
            raise PairError("code_invalid", "Deze code klopt niet.")
        self._code = ""  # used up
