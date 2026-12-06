"""Relay settings, from environment variables with sensible defaults."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Config:
    # 0.0.0.0 so the phone can reach it. Plain HTTP (`port`) is for the home
    # WLAN and the setup page; over the internet use only `tls_port`.
    host: str = "0.0.0.0"
    port: int = 8800
    # HTTPS with the relay's own pinned certificate (tls.py). 0 turns it off.
    tls_port: int = 8801
    qml_dir: Path = REPO_ROOT / "phone" / "qml"
    cache_dir: Path = Path.home() / ".cache" / "symspot"
    # Tokens, Client ID and paired phones. Created with mode 0700.
    config_dir: Path = Path.home() / ".config" / "symspot"
    # The Spotify Connect name the phone plays as.
    device_name: str = "N8"
    librespot: str | None = field(default_factory=lambda: shutil.which("librespot"))
    ffmpeg: str | None = field(default_factory=lambda: shutil.which("ffmpeg"))
    # librespot's own sign-in callback port (its default).
    librespot_oauth_port: int = 5588
    # Answer "where is the relay?" broadcasts from the phone on this UDP port.
    discovery_port: int = 8800
    # Overridable so tests can point the relay at a fake Spotify.
    accounts_base: str = "https://accounts.spotify.com"
    api_base: str = "https://api.spotify.com/v1"
    # The public setup site, e.g. "https://symspot.example.com" ("" = none).
    # nginx (with a real certificate) forwards it to `public_port`, which the
    # relay opens on 127.0.0.1 only. See deploy/README.md.
    public_url: str = ""
    public_port: int = 8802
    # Accounts people may make on the public setup site (each runs a player).
    max_accounts: int = 10
    # The relay owner's own Spotify app, used by every account that hasn't
    # registered one of its own: then setting up is just "Sign in with
    # Spotify". Spotify lets five people use one app in Development Mode
    # (each added under User Management in the app's dashboard).
    shared_client_id: str = ""
    # Covers on disk are trimmed to this size (oldest first).
    image_cache_bytes: int = 200 * 1024 * 1024

    @property
    def tls_dir(self) -> Path:
        return self.config_dir / "tls"

    @property
    def redirect_uri(self) -> str:
        # Spotify only allows loopback IPs or HTTPS here, and the browser doing
        # the sign-in runs on the relay host, so 127.0.0.1 is right.
        return f"http://127.0.0.1:{self.port}/login"

    @classmethod
    def from_env(cls) -> "Config":
        base = cls()
        env = os.environ.get
        return cls(
            host=env("SYMSPOT_HOST", base.host),
            port=int(env("SYMSPOT_PORT", base.port)),
            tls_port=int(env("SYMSPOT_TLS_PORT", base.tls_port)),
            qml_dir=Path(env("SYMSPOT_QML_DIR", base.qml_dir)),
            cache_dir=Path(env("SYMSPOT_CACHE_DIR", base.cache_dir)),
            config_dir=Path(env("SYMSPOT_CONFIG_DIR", base.config_dir)),
            device_name=env("SYMSPOT_DEVICE_NAME", base.device_name),
            librespot=env("SYMSPOT_LIBRESPOT", base.librespot),
            ffmpeg=env("SYMSPOT_FFMPEG", base.ffmpeg),
            discovery_port=int(env("SYMSPOT_DISCOVERY_PORT", base.discovery_port)),
            public_url=env("SYMSPOT_PUBLIC_URL", base.public_url).rstrip("/"),
            public_port=int(env("SYMSPOT_PUBLIC_PORT", base.public_port)),
            max_accounts=int(env("SYMSPOT_MAX_ACCOUNTS", base.max_accounts)),
            shared_client_id=env("SYMSPOT_CLIENT_ID", base.shared_client_id).strip().lower(),
        )
