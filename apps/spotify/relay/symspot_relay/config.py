"""Relay settings, from environment variables with sensible defaults."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]


def _env_int(name: str, default: object) -> int:
    raw = os.environ.get(name, default)
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise SystemExit(f"{name} must be a whole number, got {raw!r}") from None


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
    # Where lyrics come from (see lyrics.py).
    lrclib_base: str = "https://lrclib.net/api"
    # Word-timed lyrics (wordlyrics.py) come from unofficial mirrors of Apple Music's:
    # never asked unless the relay's owner turns this on.
    word_lyrics: bool = False
    betterlyrics_base: str = "https://lyrics-api.boidu.dev"
    binilyrics_base: str = "https://lyrics-api.binimum.org"
    lyricsplus_mirrors: tuple[str, ...] = (
        "https://lyricsplus.prjktla.my.id",
        "https://lyricsplus.atomix.one",
        "https://lyricsplus.binimum.org",
        "https://lyricsplus.prjktla.workers.dev",
        "https://lyricsplus-seven.vercel.app",
        "https://lyrics-plus-backend.vercel.app",
    )
    # Scrobbling (scrobble.py): nothing is sent before an account is connected.
    listenbrainz_base: str = "https://api.listenbrainz.org"
    lastfm_base: str = "https://ws.audioscrobbler.com/2.0/"
    lastfm_auth_url: str = "https://www.last.fm/api/auth/"
    # The public setup site, e.g. "https://symspot.example.com" ("" = none).
    # nginx (with a real certificate) forwards it to `public_port`, which the
    # relay opens on 127.0.0.1 only. See deploy/README.md.
    public_url: str = ""
    public_port: int = 8802
    # Accounts people may make on the public setup site (each runs a player).
    max_accounts: int = 10
    # librespot --autoplay: "on" keeps playing similar songs when a list ends
    # (like the Spotify apps), "off" stops; "" follows Spotify's own setting.
    autoplay: str = "on"
    # Covers on disk are trimmed to this size (oldest first).
    image_cache_bytes: int = 200 * 1024 * 1024

    def with_changes(self, **changes: Any) -> Config:
        """A copy with some fields changed (dataclasses.replace, but typed as Config)."""
        return replace(self, **changes)

    @property
    def tls_dir(self) -> Path:
        return self.config_dir / "tls"

    @property
    def redirect_uri(self) -> str:
        # Spotify only allows loopback IPs or HTTPS here, and the browser doing
        # the sign-in runs on the relay host, so 127.0.0.1 is right.
        return f"http://127.0.0.1:{self.port}/login"

    @classmethod
    def from_env(cls) -> Config:
        base = cls()
        env = os.environ.get
        return cls(
            host=env("SYMSPOT_HOST", base.host),
            port=_env_int("SYMSPOT_PORT", base.port),
            tls_port=_env_int("SYMSPOT_TLS_PORT", base.tls_port),
            qml_dir=Path(env("SYMSPOT_QML_DIR", base.qml_dir)),
            cache_dir=Path(env("SYMSPOT_CACHE_DIR", base.cache_dir)),
            config_dir=Path(env("SYMSPOT_CONFIG_DIR", base.config_dir)),
            device_name=env("SYMSPOT_DEVICE_NAME", base.device_name),
            librespot=env("SYMSPOT_LIBRESPOT", base.librespot),
            ffmpeg=env("SYMSPOT_FFMPEG", base.ffmpeg),
            discovery_port=_env_int("SYMSPOT_DISCOVERY_PORT", base.discovery_port),
            public_url=env("SYMSPOT_PUBLIC_URL", base.public_url).rstrip("/"),
            public_port=_env_int("SYMSPOT_PUBLIC_PORT", base.public_port),
            max_accounts=_env_int("SYMSPOT_MAX_ACCOUNTS", base.max_accounts),
            lrclib_base=env("SYMSPOT_LRCLIB_BASE", base.lrclib_base),
            word_lyrics=env("SYMSPOT_WORD_LYRICS", "") == "1",
            autoplay=env("SYMSPOT_AUTOPLAY", base.autoplay).strip().lower(),
        )
