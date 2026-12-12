"""Keep credentials out of the logs.

Several secrets can end up in a log line or a traceback: the phone session token
(`X-Symspot-Token` header, or `t=` in the URL QML hands to Image/audio elements),
the setup site's CSRF token, the hook key, Spotify's own `Bearer` access token
and the refresh token / client secret in token.json, and pairing codes. Any log
line, exception text or repr that might carry one goes through `redact`, and a
logging filter on the root handlers applies it to every record.
"""

from __future__ import annotations

import logging
import re

REDACTED = "[REDACTED]"

_PATTERNS = [
    # this relay's own secrets, as header or query/form/json field
    (re.compile(r"(X-Symspot-Token[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(X-Symspot-CSRF[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(X-Hook-Key[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+"), lambda m: m.group(1) + REDACTED),
    (re.compile(r"([?&]t=)[^&#\s\"']+"), lambda m: m.group(1) + REDACTED),
    # Spotify OAuth credentials in headers, JSON and form bodies
    (re.compile(r"(Bearer\s+)\S+", re.IGNORECASE), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(Authorization[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+", re.IGNORECASE), lambda m: m.group(1) + REDACTED),
    (re.compile(r"(\"(?:access_token|refresh_token|client_secret|id_token|token|hook_key)\"\s*:\s*\")[^\"]+\""),
     lambda m: m.group(1) + REDACTED + "\""),
    (re.compile(r"((?:^|[?&;\s])(?:access_token|refresh_token|client_secret|token|key|code)=)[^&\s\"']+", re.IGNORECASE),
     lambda m: m.group(1) + REDACTED),
    # a pairing code people type: 8 chars from the code alphabet, in a code= field
    (re.compile(r"([?&]code=)[A-Za-z0-9\-]+", re.IGNORECASE), lambda m: m.group(1) + REDACTED),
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
