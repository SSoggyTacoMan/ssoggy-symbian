"""Relay configuration: environment variables, optionally loaded from a .env file.

No python-dotenv dependency: the format is plain KEY=VALUE lines, # comments allowed.
"""

from __future__ import annotations

import ipaddress
import os
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_DATA_DIR = "~/.local/share/symmagister"
MIN_KEY = 16         # shortest SYMMAGISTER_SECRET_KEY / SYMMAGISTER_RELAY_KEY accepted

# Seconds a normalised answer is served before Magister is asked again.
TTL = {
    "account": 6 * 3600,
    "schedule": 5 * 60,
    "years": 6 * 3600,
    "grades": 10 * 60,
    "messages": 2 * 60,
    "message": 30 * 60,
    "assignments": 10 * 60,
    "studies": 60 * 60,
    "study": 60 * 60,
    "activities": 10 * 60,
    "activity": 10 * 60,
    "absences": 10 * 60,
}


def load_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines into os.environ without overriding real env vars."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise SystemExit(f"{name} must be a whole number, got {raw!r}") from None


def _env_bool(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Config:
    host: str = "0.0.0.0"
    port: int = 8787
    data_dir: Path = field(default_factory=lambda: Path(DEFAULT_DATA_DIR).expanduser())
    secret_key: str = ""          # encrypts the Magister tokens in the database
    allow_plaintext: bool = False
    relay_key: str = ""           # opens the operator pages; empty = a new one per start, printed once
    client_id: str = "M6LOAPP"
    redirect_uri: str = "m6loapp://oauth2redirect/"
    scopes: str = "openid profile offline_access magister.mobile magister.ecs"
    accounts_url: str = "https://accounts.magister.net"
    discovery_url: str = "https://magister.net"
    fake_upstream: str = ""       # tests/dev: one base URL that plays every Magister host
    poll_seconds: int = 600
    ttl: dict[str, int] = field(default_factory=lambda: dict(TTL))
    demo: bool = False
    # The public relay (accounts.py): phones make their own account, without a code.
    open: bool = False
    public_url: str = ""          # where a computer signs in, as the phone shows it: symmagister.example.com
    max_accounts: int = 100
    register_per_day: int = 10    # new accounts per address; a school shares one
    idle_days: int = 90           # longer than a summer holiday

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> Config:
        if env_file:
            load_dotenv(env_file)
        env = os.environ.get
        cfg = cls(
            host=env("SYMMAGISTER_HOST") or cls.host,
            port=_env_int("SYMMAGISTER_PORT", cls.port),
            data_dir=Path(env("SYMMAGISTER_DATA_DIR") or DEFAULT_DATA_DIR).expanduser(),
            secret_key=env("SYMMAGISTER_SECRET_KEY", "").strip(),
            allow_plaintext=_env_bool("SYMMAGISTER_ALLOW_PLAINTEXT"),
            relay_key=env("SYMMAGISTER_RELAY_KEY", "").strip(),
            client_id=env("MAGISTER_CLIENT_ID") or cls.client_id,
            redirect_uri=env("MAGISTER_REDIRECT_URI") or cls.redirect_uri,
            scopes=env("MAGISTER_SCOPES") or cls.scopes,
            fake_upstream=env("SYMMAGISTER_FAKE_UPSTREAM", "").strip().rstrip("/"),
            open=_env_bool("SYMMAGISTER_OPEN"),
            public_url=env("SYMMAGISTER_PUBLIC_URL", "").strip().rstrip("/"),
            max_accounts=_env_int("SYMMAGISTER_MAX_ACCOUNTS", cls.max_accounts),
            register_per_day=_env_int("SYMMAGISTER_REGISTER_PER_DAY", cls.register_per_day),
            idle_days=max(1, _env_int("SYMMAGISTER_IDLE_DAYS", cls.idle_days)),
            poll_seconds=max(60, _env_int("SYMMAGISTER_POLL_SECONDS", cls.poll_seconds)),
        )
        if env("SYMMAGISTER_CACHE_TTL"):      # debugging: one TTL for everything
            seconds = max(0, _env_int("SYMMAGISTER_CACHE_TTL", 0))
            cfg.ttl = dict.fromkeys(TTL, seconds)
        return cfg

    def __post_init__(self) -> None:
        if self.fake_upstream:
            self.accounts_url = self.discovery_url = self.fake_upstream

    @property
    def loopback(self) -> bool:
        if self.host == "localhost":
            return True
        try:
            return ipaddress.ip_address(self.host).is_loopback
        except ValueError:
            return False

    def problem(self) -> str | None:
        """Why this configuration must not be started, or None."""
        for name, value in (("SYMMAGISTER_SECRET_KEY", self.secret_key), ("SYMMAGISTER_RELAY_KEY", self.relay_key)):
            if value and len(value) < MIN_KEY:
                return f"{name} must be at least {MIN_KEY} characters (e.g. `openssl rand -hex 24`)."
        if self.open:
            if self.demo:
                return "SYMMAGISTER_OPEN and --demo don't go together."
            if not hasattr(sqlite3.Connection, "deserialize"):
                return "SYMMAGISTER_OPEN needs Python 3.11 or newer."
            if not self.public_url:
                return "SYMMAGISTER_OPEN needs SYMMAGISTER_PUBLIC_URL: the address people open on a computer to sign in."
            if not self.loopback:
                return "SYMMAGISTER_OPEN only listens on 127.0.0.1, behind a proxy with HTTPS (see deploy/README.md)."
            return None
        if self.demo or self.secret_key or self.allow_plaintext or self.loopback:
            return None
        return (
            "SYMMAGISTER_SECRET_KEY is not set, so the Magister tokens would be stored unencrypted.\n"
            "Set it to a random string (`openssl rand -hex 24`), or run with --local to listen on this computer\n"
            "only, or set SYMMAGISTER_ALLOW_PLAINTEXT=1 to accept plain-text tokens (the file is still 0600)."
        )
