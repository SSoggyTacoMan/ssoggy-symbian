"""Slack identifiers and timestamps.

Slack ids are strings: C… public/private channel, G… legacy private channel or group DM,
D… direct message, U…/W… user, T… team, B… bot. A message is identified by its channel and
its `ts`, a string like "1700000000.000100" (seconds, a dot, microseconds). It is never a
float: doubles round the last digits, and Qt 4.7 on Symbian uses 32-bit qreal. So every ts
stays a string, and ordering goes through `ts_key`, which does not assume six fractional
digits (today's format, but nothing promises it).
"""

from __future__ import annotations

import re

TS_RE = re.compile(r"^\d{1,12}(\.\d{1,9})?$")
CHANNEL_RE = re.compile(r"^[CDG][A-Z0-9]{2,30}$")
USER_RE = re.compile(r"^[UWB][A-Z0-9]{2,30}$")
TEAM_RE = re.compile(r"^[TE][A-Z0-9]{2,30}$")
DM_GUILD = "0"   # the pseudo-team holding DMs and group DMs (same as Symbiscord's guild "0")


def valid_ts(ts: str | None) -> bool:
    return bool(ts) and bool(TS_RE.match(ts))


def ts_key(ts: str | None) -> int:
    """A sortable integer: seconds * 10**9 + the fraction padded to nine digits. Fits int64
    until the year 2262. Missing or malformed ts sorts first (0)."""
    if not ts or not TS_RE.match(ts):
        return 0
    sec, _, frac = ts.partition(".")
    return int(sec) * 1_000_000_000 + int((frac or "0").ljust(9, "0")[:9])


def ts_cmp(a: str | None, b: str | None) -> int:
    ka, kb = ts_key(a), ts_key(b)
    return (ka > kb) - (ka < kb)


def ts_max(*tss: str | None) -> str | None:
    best = None
    for t in tss:
        if t and valid_ts(t) and (best is None or ts_key(t) > ts_key(best)):
            best = t
    return best


def ts_seconds(ts: str | None) -> int:
    if not ts or not TS_RE.match(ts):
        return 0
    return int(ts.partition(".")[0])


def ts_before(ts: str) -> str:
    """The ts one microsecond earlier (for "mark unread from here": the read marker goes just
    before the message)."""
    k = ts_key(ts) - 1000
    if k < 0:
        return "0.000000"
    return "%d.%06d" % (k // 1_000_000_000, (k % 1_000_000_000) // 1000)


def channel_kind_from_id(cid: str) -> str:
    return "dm" if cid.startswith("D") else "text"
