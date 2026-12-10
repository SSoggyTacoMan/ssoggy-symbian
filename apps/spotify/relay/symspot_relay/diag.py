"""Phone-test helpers: the test tone and the phone's diagnostic reports.

The first phone test (phone/TESTING.md) has to answer questions without a
Spotify account in the way: does a long stream play without cutting out,
how fast does a skip come through, which TLS does the phone speak. So the
relay can stream a synthetic tone in any of the phone's formats, and the
phone's test page sends what it measured back here, where it is saved for
you to read.
"""

from __future__ import annotations

import array
import collections
import ipaddress
import json
import logging
import math
import re
import sys
import time
from pathlib import Path
from typing import Any

from .audio import BYTES_PER_SECOND, SAMPLE_RATE, AudioHub

log = logging.getLogger(__name__)

# --- the test tone ------------------------------------------------------------
# A soft chord that changes every CHORD_SECONDS, cycling through CHORDS, with
# a short high beep at the start of every minute. Any gap in the audio is easy
# to hear against a steady tone, and the beeps let you count the minutes.
# Every frequency is a whole number of Hz, so one second loops seamlessly.
CHORDS = ((262, 330, 392), (220, 262, 330), (175, 220, 262), (196, 247, 294))
CHORD_SECONDS = 15
BEEP_HZ = 1760
BEEP_SECONDS = 0.15
VOLUME = 0.18
MAX_MINUTES = 60


def _second(freqs: tuple[int, ...], beep: bool = False) -> bytes:
    """One second of the tone as s16le stereo."""
    samples = array.array("h")
    n_beep = int(BEEP_SECONDS * SAMPLE_RATE) if beep else 0
    for i in range(SAMPLE_RATE):
        t = i / SAMPLE_RATE
        v = sum(math.sin(2 * math.pi * f * t) for f in freqs) / len(freqs)
        if i < n_beep:
            v = 0.5 * v + 0.5 * math.sin(2 * math.pi * BEEP_HZ * t)
        s = int(v * VOLUME * 32767)
        samples.append(s)
        samples.append(s)
    if sys.byteorder == "big":
        samples.byteswap()
    return samples.tobytes()


_SECONDS: dict[tuple[int, bool], bytes] = {}


def tone_second(n: int) -> bytes:
    """Second `n` (from 0) of the test tone."""
    chord = (n // CHORD_SECONDS) % len(CHORDS)
    key = (chord, n % 60 == 0)
    if key not in _SECONDS:
        _SECONDS[key] = _second(CHORDS[chord], beep=key[1])
    return _SECONDS[key]


async def feed_tone(hub: AudioHub, seconds: int) -> None:
    """Feed `seconds` of tone into `hub` in quarter seconds, at real time
    (AudioHub.feed does the pacing), then end every stream."""
    quarter = BYTES_PER_SECOND // 4
    try:
        for n in range(seconds):
            data = tone_second(n)
            for i in range(4):
                await hub.feed(data[i * quarter : (i + 1) * quarter])
            if not hub.clients:
                return
    finally:
        # Closing queues the end *behind* the audio already queued, so the
        # phone still gets the last seconds before the stream ends.
        for client in list(hub.clients):
            hub.disconnect(client)


def tone_minutes(value: str | None) -> int:
    try:
        minutes = int(value or "30")
    except ValueError:
        minutes = 30
    return max(1, min(MAX_MINUTES, minutes))


# --- phone reports -------------------------------------------------------------
MAX_REPORT_BYTES = 64 * 1024
KEEP_REPORTS = 50
_RECEIPT_NUMBER = re.compile(r"-r(\d+)\.json$")


def save_report(directory: Path, report: dict[str, Any], remote: str) -> Path:
    """Save a phone's test report as JSON; keep only the newest KEEP_REPORTS."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Store receipt order in the filename so it survives relay restarts and
    # clock changes. Older reports have no sequence; use their file times.
    def receipt_order(path: Path) -> tuple[int, int, str]:
        match = _RECEIPT_NUMBER.search(path.name)
        return (1, int(match[1]), path.name) if match else (0, path.stat().st_mtime_ns, path.name)

    existing = sorted(directory.glob("*.json"), key=receipt_order)
    latest = _RECEIPT_NUMBER.search(existing[-1].name) if existing else None
    number = int(latest[1]) + 1 if latest else 1
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = directory / f"{stamp}-r{number}.json"
    body = {"received": int(time.time()), "from": remote, "report": report}
    path.write_text(json.dumps(body, sort_keys=True), encoding="utf-8")
    path.with_suffix(".md").write_text(hardware_excerpt(report, stamp), encoding="utf-8")
    old = existing[:max(0, len(existing) + 1 - KEEP_REPORTS)]
    for stale in old:
        stale.unlink(missing_ok=True)
        stale.with_suffix(".md").unlink(missing_ok=True)
    return path


def _cell(value: Any) -> str:
    """A Markdown table cell from network data: printable, no pipes, short."""
    return re.sub(r"[^\x20-\x7e]", "?", str(value)).replace("|", "/")[:120]


def hardware_excerpt(report: dict[str, Any], stamp: str) -> str:
    """Rows for docs/HARDWARE.md's results log: what the phone measured. Pass or fail is the
    owner's call, so the result column only quotes numbers."""
    rows = []
    tls = report.get("tls")
    if isinstance(tls, dict):
        got = tls.get("error") or f"{tls.get('protocol')} {tls.get('cipher')} {tls.get('ms')} ms"
        rows.append(("T1 HTTPS to the relay", got))
    for run in report.get("audio") or []:
        if isinstance(run, dict):
            got = (f"{run.get('played_s')} s of {run.get('minutes')} min, {run.get('stalls')} stalls, "
                   f"{run.get('underruns')} underruns, end: {run.get('end')}")
            rows.append((f"A {str(run.get('fmt', '?')).upper()} long play", got))
    keys = report.get("keys")
    if isinstance(keys, dict):
        got = ", ".join(f"{k} {keys.get(k)}" for k in ("volume_up", "volume_down", "play_pause", "next", "previous"))
        rows.append(("K keys counted", got if keys.get("available") else "media keys not available"))
    frames = report.get("frames")
    if isinstance(frames, dict) and frames.get("samples"):
        got = f"{frames.get('avg_fps')} fps avg, worst {frames.get('worst_ms')} ms, lite {frames.get('lite')}"
        rows.append(("M frame meter", got))
    comment = (f"<!-- phone report {stamp}: app {_cell(report.get('app'))}, Qt {_cell(report.get('qt'))}. "
               "Measured by the phone; mark pass/fail yourself. -->\n")
    head = comment + "| Test | Measured | Date |\n|---|---|---|\n"
    day = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}"
    return head + "".join(f"| {_cell(name)} | {_cell(got)} | {day} |\n" for name, got in rows)


def summary(report: dict[str, Any]) -> str:
    """One line for the relay's log."""
    parts = []
    for key in ("app", "qt", "ssl"):
        if key in report:
            parts.append(f"{key}={report[key]}")
    tls = report.get("tls")
    if isinstance(tls, dict):
        parts.append(f"tls={tls.get('protocol') or tls.get('error') or '?'}")
    audio = report.get("audio")
    if isinstance(audio, list):
        for run in audio[-3:]:
            if isinstance(run, dict):
                parts.append(f"{run.get('fmt')}:{run.get('played_s', '?')}s/{run.get('stalls', '?')} stalls")
    # The values come from the network: keep the log line one printable line.
    return re.sub(r"[^\x20-\x7e]", "?", " ".join(str(p) for p in parts))[:300]


# Reports from a phone that isn't paired yet are accepted only from the LAN
# (that phone may be reporting *why* it can't pair), and not too often.
REPORTS_PER_WINDOW = 20
WINDOW_SECONDS = 600


def is_lan_address(remote: str) -> bool:
    try:
        address = ipaddress.ip_address(remote)
    except ValueError:
        return False
    return address.is_private or address.is_loopback or address.is_link_local


class RateLimit:
    def __init__(self, count: int = REPORTS_PER_WINDOW, window: float = WINDOW_SECONDS, clock=time.monotonic) -> None:
        self.count, self.window, self.clock = count, window, clock
        self.times: collections.deque[float] = collections.deque()

    def allow(self) -> bool:
        now = self.clock()
        while self.times and now - self.times[0] > self.window:
            self.times.popleft()
        if len(self.times) >= self.count:
            return False
        self.times.append(now)
        return True


class RateLimits:
    """One RateLimit per sender (a paired account, or an unpaired LAN
    address), so one noisy sender can't use up everyone's budget."""

    MAX_SENDERS = 256

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.buckets: dict[str, RateLimit] = {}

    def allow(self, sender: str) -> bool:
        bucket = self.buckets.get(sender)
        if bucket is None:
            if len(self.buckets) >= self.MAX_SENDERS:
                self.buckets.pop(next(iter(self.buckets)))  # the oldest sender
            bucket = self.buckets[sender] = RateLimit(**self.kwargs)
        return bucket.allow()
