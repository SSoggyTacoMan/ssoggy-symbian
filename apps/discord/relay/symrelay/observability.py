"""Optional Sentry error, trace and log reporting for the Symbiscord relay.

Sentry is someone else's computer, so it is told less than the log file: what broke, where and on
which route, never what a request carried. The SDK collects bodies, headers, query strings and
local variables unless told not to, and those hold people's messages and the relay's keys.
`tests/test_observability.py` checks what is really sent.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from .redact import redact

try:
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration
    from sentry_sdk.integrations.stdlib import StdlibIntegration
except ImportError:  # optional in test/CI environments without the dependency
    sentry_sdk = None
    LoggingIntegration = None
    StdlibIntegration = None

# What the SDK may collect by itself. Anything left out here defaults to "collect it".
_COLLECT = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "off"}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "database_query_data": False,
    "stack_frame_variables": False,
}

# The SDK adds this to every log and span by itself, past the header setting above.
_CLIENT = "user_agent.original"

# Ids and versions Sentry needs as they are; a redaction pattern could take one for a secret.
_VERBATIM = {"event_id", "trace_id", "span_id", "parent_span_id", "release", "sentry.release", "sdk", "modules"}

_URL_QUERY = re.compile(r"(\b(?:https?|wss?)://[^\s?#\"'<>]+)[?#][^\s\"'<>]*")
# Discord's and the GIF sites' file servers: a path there names a person's file, so only the host is sent.
_FILE_URL = re.compile(r"(\bhttps?://(?:[\w-]+\.)*(?:discordapp\.(?:com|net)|tenor\.com|giphy\.com)(?::\d+)?/)[^\s\"'<>]+", re.IGNORECASE)
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
# IPv6, shortened with "::" or written out. Not a time (12:30:45) or a slice ([::-1]).
_IPV6 = re.compile(r"(?<![\w:])(?:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4}){0,6}::(?:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4}){0,6})?"
                   r"|(?:[0-9A-Fa-f]{0,4}:){3,7}[0-9A-Fa-f]{0,4}"
                   r"|(?<![\w\])]\[)::(?:[0-9A-Fa-f]{1,4}:){0,6}[0-9A-Fa-f]{1,4})(?![\w:])")


def scrub(value: Any, key: str = "") -> Any:
    """`value` with every string in it redacted like a log line, plus addresses and URL queries."""
    if key in _VERBATIM:
        return value
    if isinstance(value, str):
        text = _URL_QUERY.sub(r"\1?[query]", _FILE_URL.sub(r"\1[path]", redact(value)))
        return _IPV6.sub("[ip]", _IPV4.sub("[ip]", text))
    if isinstance(value, dict):
        return {k: scrub(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value]
    return value


def _before_send(event: dict, _hint: dict) -> dict:
    event = scrub(event)
    # The path carries ids and one-time codes; `transaction` already names the route.
    (event.get("request") or {}).pop("url", None)
    return event


def _before_send_log(entry: dict, _hint: dict) -> dict:
    # Every argument is repeated on its own, where no pattern can tell a key from a word. The body
    # has them too, with the text around them.
    entry["attributes"] = {k: v for k, v in entry["attributes"].items() if not k.startswith("sentry.message.parameter.") and k != _CLIENT}
    return scrub(entry)


def _before_send_span(span: dict, _hint: dict) -> dict:
    try:
        name, attributes = scrub(span["name"]), scrub(span.get("attributes") or {})
        if _FILE_URL.match(str(attributes.get("url.full"))):
            attributes.pop("url.path", None)   # the same path again, without the host that marks it
        attributes.pop(_CLIENT, None)
        if str(attributes.get("sentry.op")).endswith(".server"):
            attributes.pop("url.full", None)
            attributes.pop("url.path", None)
    except Exception:  # noqa: BLE001 - if this raised, the SDK would send the span unscrubbed
        name, attributes = "[scrub failed]", {}
    return {**span, "name": name, "attributes": attributes}


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if not 0.0 <= value <= 1.0:
        return default
    return value


def init_sentry() -> bool:
    """Initialize Sentry from SENTRY_* environment variables when configured."""
    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn or sentry_sdk is None:
        return False

    environment = os.getenv("SENTRY_ENVIRONMENT", "").strip() or "production"
    local = environment.lower() in {"development", "dev", "local", "test"}
    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=os.getenv("SENTRY_RELEASE", "").strip() or None,
        data_collection=_COLLECT,
        before_send=_before_send,
        before_send_log=_before_send_log,
        before_send_span=_before_send_span,
        traces_sample_rate=_env_float(
            "SENTRY_TRACES_SAMPLE_RATE", 1.0 if local else 0.1
        ),
        # No `sentry-trace`/`baggage` headers on upstream requests: no real client sends them.
        trace_propagation_targets=[],
        # Info lines name accounts and addresses; warnings and errors are what a report needs.
        integrations=[LoggingIntegration(level=logging.WARNING, breadcrumb_level=logging.WARNING)],
        # It reports the full command line of every program the relay starts.
        disabled_integrations=[StdlibIntegration],
    )
    return True
