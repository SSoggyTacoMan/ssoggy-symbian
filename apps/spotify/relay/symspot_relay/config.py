"""Relay settings, from environment variables with sensible defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Config:
    # 0.0.0.0 so the phone on the same WLAN can reach it. Do not port-forward:
    # the phone speaks plain HTTP (see PLAN.md, D8).
    host: str = "0.0.0.0"
    port: int = 8800
    qml_dir: Path = REPO_ROOT / "phone" / "qml"
    cache_dir: Path = Path.home() / ".cache" / "symspot"

    @classmethod
    def from_env(cls) -> "Config":
        base = cls()
        return cls(
            host=os.environ.get("SYMSPOT_HOST", base.host),
            port=int(os.environ.get("SYMSPOT_PORT", base.port)),
            qml_dir=Path(os.environ.get("SYMSPOT_QML_DIR", base.qml_dir)),
            cache_dir=Path(os.environ.get("SYMSPOT_CACHE_DIR", base.cache_dir)),
        )
