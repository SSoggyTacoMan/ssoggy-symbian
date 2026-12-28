"""Relay configuration: environment variables, optionally loaded from a .env file.

No python-dotenv dependency: the format is plain KEY=VALUE lines, # comments allowed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def load_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines into os.environ without overriding real env vars."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


def _csv(name: str) -> list[str]:
    return [p.strip() for p in os.environ.get(name, "").split(",") if p.strip()]


def _ids(name: str) -> set[int]:
    out = set()
    for p in _csv(name):
        if p.isdigit():
            out.add(int(p))
    return out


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
    discord_token: str = ""          # optional; the token file (QR / --set-token) is preferred
    token_file: Path = Path("account.token")
    relay_key: str = ""
    host: str = "0.0.0.0"
    port: int = 8080
    db_path: Path = Path("relay.db")
    media_cache: Path = Path("media-cache")
    # Age limit for the on-disk media cache (0 = keep forever); swept hourly (X6 hygiene)
    media_days: int = 30
    # Highlight rules (see highlight.py)
    highlight_user_ids: set[int] = field(default_factory=set)
    highlight_words: list[str] = field(default_factory=list)
    # Optional: only expose these servers to the phone (empty = all of yours)
    guild_allowlist: set[int] = field(default_factory=set)
    # Send limiter: burst of N, refilling one token every `send_interval` seconds
    send_burst: int = 4
    send_interval: float = 1.5
    demo: bool = False
    # Several people on one relay (users.py): the most accounts it holds. 1 = just you.
    users: int = 1
    users_dir: Path = Path("users")
    idle_days: int = 30
    plain_http: bool = False         # several users without TLS in front: only on a trusted network

    @classmethod
    def from_env(cls, env_file: Path | None = Path(".env")) -> "Config":
        if env_file is not None:
            load_dotenv(env_file)
        e = os.environ.get
        return cls(
            discord_token=e("DISCORD_TOKEN", ""),
            token_file=Path(e("RELAY_TOKEN_FILE", "account.token")),
            relay_key=e("RELAY_KEY", ""),
            host=e("RELAY_HOST", "0.0.0.0"),
            port=_env_int("RELAY_PORT", "8080"),
            db_path=Path(e("RELAY_DB", "relay.db")),
            media_cache=Path(e("RELAY_MEDIA_CACHE", "media-cache")),
            media_days=max(0, _env_int("RELAY_MEDIA_DAYS", "30")),
            highlight_user_ids=_ids("HIGHLIGHT_USER_IDS"),
            highlight_words=[w.lower() for w in _csv("HIGHLIGHT_WORDS")],
            guild_allowlist=_ids("GUILD_ALLOWLIST"),
            send_burst=_env_int("SEND_BURST", "4"),
            send_interval=_env_float("SEND_INTERVAL", "1.5"),
            users=max(1, _env_int("RELAY_USERS", "1")),
            users_dir=Path(e("RELAY_USERS_DIR", "users")),
            idle_days=max(1, _env_int("RELAY_IDLE_DAYS", "30")),
            plain_http=e("RELAY_PLAIN_HTTP", "") == "1",
        )
