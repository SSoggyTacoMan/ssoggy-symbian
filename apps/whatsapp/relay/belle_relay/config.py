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
    # "open" (default): a fresh install joins by itself and goes straight to the QR code; capped by
    # max_users and per-IP / per-hour limits. "invite": a private server, phones need a code from `admin invite`.
    signup: str = "open"
    # Honour nginx's X-Real-IP for the per-IP caps. Only safe when the relay is reachable from that proxy
    # alone (RELAY_BIND=127.0.0.1); defaults to on with RELAY_TLS=1, the cloud set-up.
    trust_proxy: bool = False
    max_users: int = 25
    # RELAY_RECORD_DIR: write every OpenWA reply and webhook there, redacted (record.py). Off when None.
    record_dir: Path | None = None
    # RELAY_SENDS=off: nothing is sent to WhatsApp for anyone (the global kill switch). `admin sends off`
    # does the same without a restart; either one is enough to pause.
    sends: bool = True
    # RELAY_HTTP_AUTH=signed: on a relay without TLS, refuse X-Api-Key and take signed requests only
    # (signing.py). Default "any": older phones still send the key.
    http_auth: str = "any"
    # RELAY_PREVIEWS=off: the relay never opens links in messages (W5 link previews, decision D2: on).
    previews: bool = True
    # RELAY_PREVIEW_HOSTS=youtube.com,wikipedia.org: preview only links to these sites (and their subdomains).
    # Empty: any public site. Private, loopback and metadata addresses are refused either way (preview.py).
    preview_hosts: tuple[str, ...] = ()
    # RELAY_MEDIA_DAYS: cached media files older than this are removed by the hourly housekeeping
    # (media.sweep) and fetched again from the gateway when a phone asks. 0: keep them forever.
    media_days: int = 30

    @property
    def db_path(self) -> Path:
        return self.data_dir / "relay.db"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def app_sis(self) -> Path:
        return self.data_dir / "dl" / "Symchat.sis"


def _env_int(name: str, default: object) -> int:
    raw = os.environ.get(name) if os.environ.get(name) not in (None, "") else default
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise SystemExit(f"{name} must be a whole number, got {raw!r}") from None


def _env_float(name: str, default: object) -> float:
    raw = os.environ.get(name) if os.environ.get(name) not in (None, "") else default
    try:
        return float(raw)
    except (TypeError, ValueError):
        raise SystemExit(f"{name} must be a number, got {raw!r}") from None


def load() -> Settings:
    key = os.environ.get("OPENWA_KEY") or os.environ.get("API_MASTER_KEY", "")
    if not key:
        raise SystemExit("OPENWA_KEY (or API_MASTER_KEY) must be set")
    signup = (os.environ.get("RELAY_SIGNUP") or "open").strip().lower()
    if signup not in ("open", "invite"):
        raise SystemExit("RELAY_SIGNUP must be 'open' or 'invite'")
    media_days = _env_int("RELAY_MEDIA_DAYS", 30)
    if media_days < 0:
        raise SystemExit("RELAY_MEDIA_DAYS must be 0 (keep forever) or a number of days")
    return Settings(
        media_days=media_days,
        openwa_url=os.environ.get("OPENWA_URL", "http://openwa:2785/api").rstrip("/"),
        openwa_key=key,
        hook_base=os.environ.get("RELAY_HOOK_BASE", "http://relay:8080").rstrip("/"),
        data_dir=Path(os.environ.get("RELAY_DATA", "/data")),
        tls=os.environ.get("RELAY_TLS", "0") == "1",
        trust_proxy=(os.environ.get("RELAY_TRUST_PROXY") or os.environ.get("RELAY_TLS", "0")) == "1",
        poll_timeout=_env_float("RELAY_POLL_TIMEOUT", "25"),
        signup=signup,
        max_users=_env_int("RELAY_MAX_USERS", "25"),
        record_dir=Path(os.environ["RELAY_RECORD_DIR"]) if os.environ.get("RELAY_RECORD_DIR") else None,
        sends=(os.environ.get("RELAY_SENDS") or "on").strip().lower() not in ("off", "0", "no", "false"),
        http_auth="signed" if (os.environ.get("RELAY_HTTP_AUTH") or "").strip().lower() == "signed" else "any",
        previews=(os.environ.get("RELAY_PREVIEWS") or "on").strip().lower() not in ("off", "0", "no", "false"),
        preview_hosts=tuple(h.strip().lower() for h in (os.environ.get("RELAY_PREVIEW_HOSTS") or "").split(",")
                            if h.strip()),
    )
