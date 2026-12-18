"""Optional Sentry error, trace and log reporting for the Symbiscord relay."""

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
        data_collection={"user_info": False},
        traces_sample_rate=_env_float(
            "SENTRY_TRACES_SAMPLE_RATE", 1.0 if local else 0.1
        ),
        integrations=[LoggingIntegration()],
    )
    return True
