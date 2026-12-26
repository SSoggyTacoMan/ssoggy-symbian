"""The one error type the phone can get: a status, a stable code and a Dutch sentence to show."""

from __future__ import annotations


class RelayError(Exception):
    """`stale_ok`: a cached answer may be served instead (Magister is slow, busy, down or wants a new login)."""

    def __init__(self, status: int, code: str, message: str, *, retry_after: int | None = None,
                 stale_ok: bool = False):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after
        self.stale_ok = stale_ok
        self.maybe_done = False         # a write that may have reached Magister all the same

    def as_dict(self) -> dict:
        error = {"code": self.code, "message": self.message}
        if self.retry_after is not None:
            error["retry_after"] = self.retry_after
        return {"error": error}


def bad_request(message: str, code: str = "bad_request") -> RelayError:
    return RelayError(400, code, message)


def not_found(message: str) -> RelayError:
    return RelayError(404, "not_found", message)


def no_account() -> RelayError:
    return RelayError(409, "no_account", "Log eerst in bij Magister op de relaypagina.")


def needs_login() -> RelayError:
    return RelayError(409, "needs_login", "Opnieuw inloggen nodig op de relay.", stale_ok=True)


def not_allowed() -> RelayError:
    return RelayError(403, "not_allowed", "Magister geeft hier geen toegang toe. Misschien heeft je school dit uitgezet.")


def rate_limited(seconds: float) -> RelayError:
    wait = max(1, int(seconds + 0.999))
    return RelayError(503, "rate_limited", f"Magister vraagt om even te wachten. Probeer het over {wait} s opnieuw.",
                      retry_after=wait, stale_ok=True)


def unavailable(seconds: float | None = None) -> RelayError:
    return RelayError(502, "upstream_unavailable", "Magister is nu niet bereikbaar. Probeer het later opnieuw.",
                      retry_after=None if seconds is None else max(1, int(seconds + 0.999)), stale_ok=True)


def upstream_timeout() -> RelayError:
    return RelayError(504, "upstream_timeout", "Magister reageert te traag. Probeer het zo opnieuw.", stale_ok=True)


def upstream_changed() -> RelayError:
    return RelayError(502, "upstream_changed", "Magister is veranderd; de relay moet worden bijgewerkt.", stale_ok=True)
