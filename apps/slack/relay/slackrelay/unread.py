"""Unread state per conversation, merged from Slack's `client.counts` rows.

A port of slacklet's `mergeUnreadCount` (core/data/InternalUnreadRepository.kt). Slack's
counts say *whether* a conversation has unreads and how many mentions, plus the read marker
and newest ts, but not how many messages are unread (only `client.channels`/`client.dms`
carry `unread_count_display`, which is exact). The merge keeps an exact count while it is
still true, never lets an older counts snapshot overwrite a newer one, and otherwise falls
back to "at least one" (DERIVED).
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .ids import ts_cmp

EXACT, DERIVED = "exact", "derived"


@dataclass
class UnreadInfo:
    kind: str = "text"            # text | private | dm | group
    unread: int = 0
    mentions: int = 0
    confidence: str = DERIVED
    last_read: str | None = None
    latest: str | None = None


def merge_unread(stored: UnreadInfo, row: dict) -> UnreadInfo:  # NOSONAR
    """`row` is one entry of client.counts' channels/ims/mpims:
    {id, has_unreads, mention_count, last_read, latest}."""
    latest = row.get("latest") or None
    last_read = row.get("last_read") or None
    has = row.get("has_unreads")
    stale = (latest is not None and stored.latest is not None and ts_cmp(latest, stored.latest) < 0) or (
        last_read is not None and stored.last_read is not None and ts_cmp(last_read, stored.last_read) < 0
    )
    same_window = latest is not None and last_read is not None and latest == stored.latest and last_read == stored.last_read
    direct = stored.kind in ("dm", "group")
    keep_exact = direct and stored.confidence == EXACT and stored.unread > 0 and same_window and has is not False

    if stale:
        count = stored.unread
    elif has is False:
        count = 0
    elif keep_exact:
        count = stored.unread
    elif has is True:
        count = max(1, stored.unread) if same_window else 1
    elif same_window:
        count = stored.unread
    else:
        count = min(stored.unread, 1)

    if stale:
        mentions = stored.mentions
    else:
        mc = row.get("mention_count")
        mentions = max(0, int(mc)) if mc is not None else stored.mentions

    if stale:
        confidence = stored.confidence
    elif has is False or keep_exact:
        confidence = EXACT
    else:
        confidence = DERIVED

    return replace(
        stored,
        unread=count,
        mentions=mentions,
        confidence=confidence,
        last_read=stored.last_read if stale else (last_read or stored.last_read),
        latest=stored.latest if stale else (latest or stored.latest),
    )  # NOSONAR
