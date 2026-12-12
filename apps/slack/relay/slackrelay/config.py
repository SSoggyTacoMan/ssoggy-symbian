"""Relay configuration: environment variables, optionally loaded from a .env file.

No python-dotenv dependency: the format is plain KEY=VALUE lines, # comments allowed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

SLACK_API = "https://slack.com/api/"
# VERIFY-LIVE: the web client's gateway. slacklet has no WebSocket; this URL and its query
# parameters come from the browser client and may change (docs/VERIFY-LIVE.md).
SLACK_WS = "wss://wss-primary.slack.com/"


def load_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines into os.environ without overriding real env vars."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():  # NOSONAR
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


def _csv(name: str) -> list[str]:
    return [p.strip() for p in os.environ.get(name, "").split(",") if p.strip()]


def _env_int(name: str, default: object) -> int:
    raw = os.environ.get(name, default)
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise SystemExit(f"{name} must be a whole number, got {raw!r}") from None


def _env_float(name: str, default: object) -> float:
    raw = os.environ.get(name, default)
    try:
        return float(raw)
    except (TypeError, ValueError):
        raise SystemExit(f"{name} must be a number, got {raw!r}") from None


@dataclass
class Config:
    token_file: Path = Path("session.json")
    relay_key: str = ""
    host: str = "0.0.0.0"
    port: int = 8080
    db_path: Path = Path("relay.db")
    media_cache: Path = Path("media-cache")
    # Age limit for the on-disk media cache (0 = keep forever); swept hourly (X6 hygiene)
    media_days: int = 30
    emoji_dir: Path = Path("emoji-png")
    emoji_font: str = ""
    highlight_words: list[str] = field(default_factory=list)
    live: str = "auto"               # auto | ws | poll
    send_burst: int = 4
    send_interval: float = 1.5
    api_base: str = SLACK_API
    ws_url: str = SLACK_WS
    demo: bool = False
    # Slack workspaces allowed to sign in (domain, team id or enterprise id); empty = any.
    workspaces: list[str] = field(default_factory=list)
    # Only used with RELAY_KEY empty (many users, users.py).
    users_dir: Path = Path("users")
    max_users: int = 25
    public_url: str = ""             # where a computer reaches the sign-in page, if not the phone's address

    @classmethod
    def from_env(cls, env_file: Path | None = Path(".env")) -> "Config":
        if env_file is not None:
            load_dotenv(env_file)
        e = os.environ.get
        live = e("SLACK_LIVE", "auto").strip().lower()
        return cls(
            token_file=Path(e("RELAY_TOKEN_FILE", "session.json")),
            relay_key=e("RELAY_KEY", ""),
            host=e("RELAY_HOST", "0.0.0.0"),
            port=_env_int("RELAY_PORT", "8080"),
            db_path=Path(e("RELAY_DB", "relay.db")),
            media_cache=Path(e("RELAY_MEDIA_CACHE", "media-cache")),
            media_days=max(0, _env_int("RELAY_MEDIA_DAYS", "30")),
            emoji_dir=Path(e("RELAY_EMOJI_DIR", "emoji-png")),
            emoji_font=e("RELAY_EMOJI_FONT", ""),
            highlight_words=[w.lower() for w in _csv("HIGHLIGHT_WORDS")],
            live=live if live in ("auto", "ws", "poll") else "auto",
            send_burst=_env_int("SEND_BURST", "4"),
            send_interval=_env_float("SEND_INTERVAL", "1.5"),
            api_base=e("SLACK_API_BASE", "") or SLACK_API,
            ws_url=e("SLACK_WS_URL", "") or SLACK_WS,
            workspaces=[w.lower() for w in _csv("SLACK_WORKSPACES")],
            users_dir=Path(e("RELAY_USERS_DIR", "users")),
            max_users=_env_int("RELAY_MAX_USERS", "25"),
            public_url=e("RELAY_PUBLIC_URL", "").rstrip("/"),
        )
