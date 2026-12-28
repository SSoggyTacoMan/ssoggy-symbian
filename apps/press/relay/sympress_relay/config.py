"""Settings from SYMPRESS_* environment variables (table in relay/README.md)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _int(env, name: str, default: int, low: int = 0) -> int:
    raw = env.get(name, "").strip()
    try:
        return max(low, int(raw)) if raw else default
    except ValueError:
        raise SystemExit(f"{name} must be a whole number") from None


def _flag(env, name: str) -> bool:
    return env.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Config:
    host: str = "0.0.0.0"  # the phone reaches the relay over the LAN
    port: int = 8790
    data_dir: Path = field(default_factory=lambda: Path.home() / ".local/share/sympress")
    relay_key: str = ""
    relay_name: str = "Sympress-relay"
    retention_days: int = 60
    retention_items: int = 300
    refresh_minutes: int = 15
    allow_private: bool = False
    max_feed_bytes: int = 2_000_000
    max_page_bytes: int = 4_000_000
    image_max_bytes: int = 5_000_000
    demo: bool = False
    demo_event_seconds: int = 60
    # The public relay: phones make their own private account, without a code or password.
    open: bool = False
    max_accounts: int = 200
    max_feeds: int = 40             # per account
    register_per_day: int = 10      # per address
    idle_days: int = 90
    default_preset: str = "nl-news"
    account_picture_mb: int = 25    # per account: the oldest pictures go first
    min_free_mb: int = 1024         # no new accounts with less free disk than this

    @classmethod
    def from_env(cls, env=os.environ) -> Config:
        d = cls()
        return cls(
            host=env.get("SYMPRESS_HOST", "").strip() or d.host,
            port=_int(env, "SYMPRESS_PORT", d.port),
            data_dir=Path(env.get("SYMPRESS_DATA_DIR", "").strip() or d.data_dir).expanduser(),
            relay_key=env.get("SYMPRESS_RELAY_KEY", "").strip(),
            relay_name=env.get("SYMPRESS_RELAY_NAME", "").strip() or d.relay_name,
            retention_days=_int(env, "SYMPRESS_RETENTION_DAYS", d.retention_days, 1),
            retention_items=_int(env, "SYMPRESS_RETENTION_ITEMS", d.retention_items, 1),
            refresh_minutes=_int(env, "SYMPRESS_REFRESH_MINUTES", d.refresh_minutes, 5),
            allow_private=_flag(env, "SYMPRESS_ALLOW_PRIVATE"),
            max_feed_bytes=_int(env, "SYMPRESS_MAX_FEED_BYTES", d.max_feed_bytes, 1),
            max_page_bytes=_int(env, "SYMPRESS_MAX_PAGE_BYTES", d.max_page_bytes, 1),
            image_max_bytes=_int(env, "SYMPRESS_IMAGE_MAX_BYTES", d.image_max_bytes, 1),
            demo=_flag(env, "SYMPRESS_DEMO"),
            demo_event_seconds=_int(env, "SYMPRESS_DEMO_EVENT_SECONDS", d.demo_event_seconds),
            open=_flag(env, "SYMPRESS_OPEN"),
            max_accounts=_int(env, "SYMPRESS_MAX_ACCOUNTS", d.max_accounts, 1),
            max_feeds=_int(env, "SYMPRESS_MAX_FEEDS", d.max_feeds, 1),
            register_per_day=_int(env, "SYMPRESS_REGISTER_PER_DAY", d.register_per_day, 1),
            idle_days=_int(env, "SYMPRESS_IDLE_DAYS", d.idle_days, 1),
            account_picture_mb=_int(env, "SYMPRESS_ACCOUNT_PICTURE_MB", d.account_picture_mb, 5),     # one picture fits
            min_free_mb=_int(env, "SYMPRESS_MIN_FREE_MB", d.min_free_mb),
        )
