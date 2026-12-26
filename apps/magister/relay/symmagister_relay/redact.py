"""Keep Magister credentials out of logs.

The refresh token is the whole account, and a login redirect carries a code that can be
swapped for one. Any log line or exception text goes through `redact`; a logging filter on
the root handlers applies it to every record. Message bodies, grades and subjects are never
logged in the first place.
"""

from __future__ import annotations

import logging
import re
import traceback

REDACTED = "[REDACTED]"

_NAMES = (r"access_token|refresh_token|id_token|device_token|code_verifier|code_challenge|code|state|nonce|csrf"
          r"|login_hint|username|password|client_secret|relay_key")
_PATTERNS = [
    # JSON or Python dict: "access_token": "…"
    (re.compile(r"""(["'](?:%s)["']\s*:\s*["'])([^"']*)""" % _NAMES, re.I), r"\1" + REDACTED),
    # Query string, fragment or form body: ?code=…  #id_token=…  &refresh_token=…
    (re.compile(r"\b((?:%s)=)([^&\s\"'<>;,)\]]+)" % _NAMES, re.I), r"\1" + REDACTED),
    (re.compile(r"\b(Bearer\s+)([^\s\"',;)}\]]+)", re.I), r"\1" + REDACTED),
    (re.compile(r"""(["']?\b(?:Authorization|Set-Cookie|Cookie|X-XSRF-TOKEN|XSRF-TOKEN|X-Relay-Key)["']?\s*[:=]\s*["']?)(?!Bearer\b)([^\r\n"']+)""",
                re.I), r"\1" + REDACTED),
    # A bare JWT, wherever it turns up
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]*){0,2}"), REDACTED),
]


def redact(text: object) -> str:
    s = str(text)
    for pattern, replacement in _PATTERNS:
        s = pattern.sub(replacement, s)
    return s


def place(error: BaseException) -> str:
    """"KeyError at normalize.py:121, service.py:171". An exception's own text can quote a name or a grade; this can't."""
    frames = traceback.extract_tb(error.__traceback__)[::-1]
    return f"{type(error).__name__} at " + ", ".join(f"{f.filename.replace(chr(92), '/').rsplit('/', 1)[-1]}:{f.lineno}" for f in frames[:6])


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            clean = redact(record.getMessage())
        except Exception:
            clean = "(unprintable log record)"
        if record.exc_info and record.exc_info[1] is not None:
            # Exception text is formatted later by the handler; render it now, redacted.
            clean += "\n" + redact("".join(traceback.format_exception(*record.exc_info)))
        record.exc_info = record.exc_text = None
        record.msg, record.args = clean, None
        return True


def install() -> None:
    """Attach the filter to every root handler (call after logging.basicConfig)."""
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, RedactFilter) for f in handler.filters):
            handler.addFilter(RedactFilter())
