"""Keep the Slack session out of logs.

The session is the whole account: an `xoxc-…` token plus the `d` cookie (`xoxd-…`). Any log
line, exception text or repr that might carry one goes through `redact`, and a logging filter
on the root handlers applies it to every record.
"""

from __future__ import annotations

import logging
import re

REDACTED = "[REDACTED]"

_PATTERNS = [
    (re.compile(r"xox[a-z]-[A-Za-z0-9%\-_.]+"), lambda m: m.group(0)[:5] + REDACTED),
    (re.compile(r"(\bd=)([^;\s&\"']+)"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(\"d\"\s*:\s*\")([^\"]+)"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(\btoken=)([^;\s&\"']+)"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"([?&]key=)([^&#\s\"']+)"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(magic_token=|magic-login(?:-sso)?/)([A-Za-z0-9\-_.]+)"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(Bearer\s+)(\S+)"), lambda m: m.group(1) + REDACTED),
    # the one-time sign-in page: its path is logged when the handler fails, while the code still works
    (re.compile(r"(/auth/)([A-Za-z0-9]{6,})"), lambda m: m.group(1) + REDACTED),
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
