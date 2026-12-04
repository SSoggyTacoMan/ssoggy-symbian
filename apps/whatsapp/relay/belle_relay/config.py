"""Settings, read once from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    openwa_url: str
    openwa_key: str
    # URL OpenWA posts webhooks to. Inside docker compose that is the relay's service name.
    hook_base: str
    data_dir: Path
    tls: bool
    poll_timeout: float = 25.0

    @property
    def db_path(self) -> Path:
        return self.data_dir / "relay.db"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def app_sis(self) -> Path:
        return self.data_dir / "dl" / "BelleChat.sis"


def load() -> Settings:
    key = os.environ.get("OPENWA_KEY") or os.environ.get("API_MASTER_KEY", "")
    if not key:
        raise SystemExit("OPENWA_KEY (or API_MASTER_KEY) must be set")
    return Settings(
        openwa_url=os.environ.get("OPENWA_URL", "http://openwa:2785/api").rstrip("/"),
        openwa_key=key,
        hook_base=os.environ.get("RELAY_HOOK_BASE", "http://relay:8080").rstrip("/"),
        data_dir=Path(os.environ.get("RELAY_DATA", "/data")),
        tls=os.environ.get("RELAY_TLS", "0") == "1",
        poll_timeout=float(os.environ.get("RELAY_POLL_TIMEOUT", "25")),
    )
