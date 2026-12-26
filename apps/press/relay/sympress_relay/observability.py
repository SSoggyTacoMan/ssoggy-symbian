"""Optional Sentry error, trace and log reporting for the Sympress relay."""

from __future__ import annotations

import os

try:
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration
except ImportError:  # optional in test/CI environments without the dependency
    sentry_sdk = None
    LoggingIntegration = None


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


def _without_messages(event: dict, _hint) -> dict:
    """An exception's message can quote an address or a title: only its type and stack are sent."""
    for value in event.get("exception", {}).get("values", []):
        value.pop("value", None)
    return event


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
        # What someone reads is private: no addresses, text, variables or requests in a report.
        data_collection={"user_info": False, "http_bodies": [], "cookies": {"mode": "off"}, "stack_frame_variables": False,
                         "http_headers": {"request": {"mode": "off"}}, "url_query_params": {"mode": "off"},
                         "database_query_data": False},
        traces_sample_rate=_env_float(
            "SENTRY_TRACES_SAMPLE_RATE", 1.0 if local else 0.1
        ),
        integrations=[LoggingIntegration(level=None)],  # errors only: no log lines of other libraries as breadcrumbs
        before_send=_without_messages,
        # The aiohttp integration would report every address the relay fetches, and send trace headers to those sites.
        auto_enabling_integrations=False,
        trace_propagation_targets=[],
    )
    return True
