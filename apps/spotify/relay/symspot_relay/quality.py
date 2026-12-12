"""Streaming quality and buffer settings (quality plan S3).

The phone picks one of three qualities; the relay turns it into a stream
format and bitrate, and keeps two buffer numbers per account that used to be
constants in audio.py:

- `lead_s`: how far librespot runs ahead of the clock, which is also the
  burst a new connection gets (the phone's starting buffer).
- `max_behind_s`: how far a phone may fall behind before the relay drops
  its stream (it reconnects).

WLAN wants a short lead (skips feel quick); 3G wants a longer one and more
slack before a drop. The ranges below are guesses to be replaced by what the
N8 needed (docs/HARDWARE.md, rows A*). Not verified on N8.

"Low" is MP3 128 kbit/s for now. The plan's AAC (96 LC, or 64 HE-AAC) waits
for the N8 rows A* that play AAC through the phone's media player: that path
is not verified on N8. ffmpeg's native `aac` encoder is LC only; HE-AAC 64
needs libfdk_aac, which most ffmpeg builds lack. /v1/stream?fmt=aac stays for
the Phone test.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from .store import JsonStore

QUALITIES = ("auto", "high", "low")
# kbit/s for the encoded formats the relay offers; PCM is 44.1 kHz s16 stereo.
MP3_RATES = (128, 160, 192, 320)
AAC_RATES = (96, 128)
PCM_KBPS = 1411
LEAD_RANGE = (1.0, 6.0)
MAX_BEHIND_RANGE = (4.0, 20.0)
DEFAULT_LEAD = 2.0
DEFAULT_MAX_BEHIND = 8.0


@dataclass(frozen=True)
class Choice:
    fmt: str      # pcm | mp3 | aac
    kbps: int

    @property
    def mb_per_hour(self) -> int:
        return round(self.kbps * 3600 / 8 / 1000)

    def estimate(self) -> str:
        return f"about {self.mb_per_hour} MB per hour"


def resolve(quality: str, remote: bool) -> Choice:
    """What a quality means on this connection. `remote`: the phone talks to the
    relay over the internet (a public address or HTTPS through nginx)."""
    if quality == "low":
        return Choice("mp3", 128)
    if quality == "high":
        return Choice("mp3", 320) if remote else Choice("pcm", PCM_KBPS)
    # auto: plain PCM where bandwidth is free, MP3 160 elsewhere (the plan's default).
    return Choice("mp3", 160) if remote else Choice("pcm", PCM_KBPS)


def bitrate_args(fmt: str, kbps: int | None) -> list[str]:
    """ffmpeg's -b:a for a requested bitrate, if it is one we offer; [] keeps the default."""
    allowed = MP3_RATES if fmt == "mp3" else AAC_RATES if fmt == "aac" else ()
    return ["-b:a", f"{kbps}k"] if kbps in allowed else []


def _clamp(value: Any, lo_hi: tuple[float, float], default: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(v):
        return default
    return round(min(lo_hi[1], max(lo_hi[0], v)), 1)


@dataclass
class QualitySettings:
    quality: str = "auto"
    lead_s: float = DEFAULT_LEAD
    max_behind_s: float = DEFAULT_MAX_BEHIND

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> QualitySettings:
        q = data.get("quality")
        return cls(
            quality=q if q in QUALITIES else "auto",
            lead_s=_clamp(data.get("lead_s"), LEAD_RANGE, DEFAULT_LEAD),
            max_behind_s=_clamp(data.get("max_behind_s"), MAX_BEHIND_RANGE, DEFAULT_MAX_BEHIND),
        )

    def describe(self, remote: bool) -> dict[str, Any]:
        choice = resolve(self.quality, remote)
        return {**asdict(self), "format": choice.fmt, "kbps": choice.kbps, "estimate": choice.estimate(),
                "ranges": {"lead_s": LEAD_RANGE, "max_behind_s": MAX_BEHIND_RANGE}, "qualities": list(QUALITIES)}


class QualityStore:
    """One account's settings, in quality.json beside its other files."""

    def __init__(self, store: JsonStore) -> None:
        self.store = store

    def get(self) -> QualitySettings:
        return QualitySettings.from_dict(self.store.load())

    def set(self, changes: dict[str, Any]) -> QualitySettings:
        merged = {**asdict(self.get()), **{k: v for k, v in changes.items() if k in ("quality", "lead_s", "max_behind_s")}}
        settings = QualitySettings.from_dict(merged)
        self.store.save(asdict(settings))
        return settings
