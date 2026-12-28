"""Keep the Discord token and the relay key out of logs.

The token is the whole account; it travels as `Authorization: <token>` (no Bearer for user
tokens) and the relay key as `X-Relay-Key`. Any log line, exception text or repr that might
carry one goes through `redact`, and a logging filter on the root handlers applies it to
every record (same scheme as the slack relay's redact.py).
"""

from __future__ import annotations

import logging
import re

REDACTED = "[REDACTED]"

_PATTERNS = [
    (re.compile(r"(Authorization:\s*)(\S+)"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(\"Authorization\"\s*:\s*\")([^\"]+)"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(\"X-Relay-Key\"\s*:\s*\")([^\"]+)"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(Bearer\s+)(\S+)"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(X-Relay-Key:\s*)(\S+)"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(\btoken=)([^;\s&\"']+)"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"([?&](?:key|m)=)([^&#\s\"']+)"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(mfa\.)[A-Za-z0-9_\-]+"), lambda m: m.group(1) + REDACTED),
]


def redact(text: object) -> str:
    s = str(text)
    for pat, repl in _PATTERNS:
        s = pat.sub(repl, s)
    return s


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:  # NOSONAR
        try:
            msg = record.getMessage()
        except Exception:
            return True
        clean = redact(msg)
        if record.exc_info and record.exc_info[1] is not None:
            # Exception text is formatted later by the handler; render it now, redacted.
            import traceback

            clean += "\n" + redact("".join(traceback.format_exception(*record.exc_info)))
            record.exc_info = None
            record.exc_text = None
        record.msg, record.args = clean, None
        return True


def install() -> None:
    """Attach the filter to every root handler (call after logging.basicConfig)."""
    f = RedactFilter()
    root = logging.getLogger()
    for h in root.handlers:
        if not any(isinstance(x, RedactFilter) for x in h.filters):
            h.addFilter(f)
