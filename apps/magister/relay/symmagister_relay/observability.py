"""Optional Sentry error, trace and log reporting for the Symmagister relay.

Stricter than the other relays: this one handles a pupil's grades, messages and tokens, so
the SDK's automatic collection of bodies, query strings, headers, SQL and local variables is
off, and whatever text is left goes through `redact`.
"""

from __future__ import annotations

import logging
import os

from .redact import redact

try:
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration
except ImportError:  # optional in test/CI environments without the dependency
    sentry_sdk = None
    LoggingIntegration = None

DATA_COLLECTION = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "off"}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "database_query_data": False,
    "stack_frame_variables": False,
}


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


def scrub(value, _hint=None):
    """Redact every string in a Sentry event, breadcrumb or log record."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value]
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
        data_collection=DATA_COLLECTION,
        max_request_body_size="never",
        before_send=scrub,
        before_breadcrumb=scrub,
        before_send_log=scrub,
        traces_sample_rate=_env_float(
            "SENTRY_TRACES_SAMPLE_RATE", 1.0 if local else 0.1
        ),
        # SDK 3 makes issues of logged errors only when told to, and the middleware logs what it catches.
        integrations=[LoggingIntegration(event_level=logging.ERROR)],
    )
    return True
