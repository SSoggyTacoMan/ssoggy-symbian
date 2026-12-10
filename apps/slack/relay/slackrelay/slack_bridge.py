"""The Slack backend: implements core.Backend against Slack's web-client API.

Call shapes come from slacklet (see slack_http.py); anything that slacklet does not do is
marked VERIFY-LIVE here and listed in docs/VERIFY-LIVE.md.

Live updates degrade in two tiers (PLAN 3.3):
  A. the web client's WebSocket (VERIFY-LIVE: URL and parameters are not in slacklet), and
  B. polling (`client.counts`, open channels' history, open threads' replies, activity badge
     counts), used automatically after three WebSocket failures in a row (SLACK_LIVE=auto),
     or always (SLACK_LIVE=poll).
Both feed the same Relay.ingest_* calls, so a phone cannot tell which one is running.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Callable

import aiohttp

from .config import Config
from .core import BackendError, Relay
from .ids import DM_GUILD, ts_cmp, ts_key, ts_max
from .ratelimit import backoff
from .redact import redact
from .render import (MessageContext, Names, build_message, emoji_img, group_name, letter_avatar_path, media_path,
                     mpim_name, plain, snippet, user_name)
from .slack_http import Session, SlackError, SlackHttp
from .unread import EXACT, UnreadInfo, merge_unread

log = logging.getLogger("slackrelay.slack")

# slacklet core/network/model/ClientDtos.kt defaultActivityTypes
DEFAULT_ACTIVITY_TYPES = [
    "at_user", "at_user_group", "at_channel", "at_everyone", "bot_dm_bundle",
    "external_channel_invite", "external_dm_invite", "internal_channel_invite",
    "quietly_added_to_channel", "keyword", "message_reaction", "list_record_edited",
    "list_user_mentioned", "list_record_assigned", "thread_v2", "saved_reminder",
    "list_todo_notification", "list_approval_request", "list_approval_reviewed", "dm",
    "unjoined_channel_mention", "prejoin_dm_welcome_party_alert",
]
# Filter tabs when Slack's activity.views gives none (slacklet's chips).
DEFAULT_VIEWS = [
    {"id": "all", "title": "All", "types": []},
    {"id": "mentions", "title": "Mentions", "types": ["at_user", "at_user_group", "at_channel", "at_everyone", "keyword"]},
    {"id": "threads", "title": "Threads", "types": ["thread_v2"]},
    {"id": "reactions", "title": "Reactions", "types": ["message_reaction"]},
    {"id": "invites", "title": "Invites", "types": ["internal_channel_invite", "external_channel_invite",
                                                    "external_dm_invite", "quietly_added_to_channel"]},
]
ACTIVITY_LABELS = {  # slacklet InternalClientMappers.activityLabel
    "at_user": "mentioned you", "at_user_group": "mentioned your group", "at_channel": "mentioned a channel",
    "at_everyone": "mentioned everyone", "dm": "sent you a message", "bot_dm_bundle": "sent you a message",
    "thread_v2": "replied in a thread", "message_reaction": "reacted to your message",
    "keyword": "matched a keyword you follow", "internal_channel_invite": "invited you to a channel",
    "external_channel_invite": "invited you to a channel", "external_dm_invite": "invited you to a DM",
    "quietly_added_to_channel": "added you to a channel",
}
MENTION_ID_RE = re.compile(r"<@([UW][A-Z0-9]+)")
ALIAS_PREFIX = "alias:"  # custom-emoji values that point at another emoji
WS_FAILS_BEFORE_POLL = 3
ROSTER_EVENTS = {"channel_created", "channel_rename", "channel_archive", "channel_unarchive", "channel_deleted",
                 "channel_joined", "channel_left", "group_joined", "group_left", "group_rename", "group_archive",
                 "group_unarchive", "group_close", "group_open", "im_created", "im_open", "im_close",
                 "mpim_joined", "mpim_open", "mpim_close", "member_joined_channel"}
SECTION_EVENTS = {"channel_sections_upserted", "channel_section_upserted", "channel_sections_channels_upserted",
                  "channel_sections_channels_removed", "channel_section_deleted"}  # VERIFY-LIVE names


def _slim_user(u: dict) -> dict:
    """The few users.info fields the relay keeps (and caches in SQLite)."""
    profile = u.get("profile") or {}
    return {"id": u["id"], "name": u.get("name"), "real_name": u.get("real_name"),
            "is_bot": bool(u.get("is_bot")), "deleted": bool(u.get("deleted")),
            "profile": {k: profile.get(k)
                        for k in ("display_name", "real_name", "image_48", "image_72", "status_text")}}


def _s(v) -> str:
    return v if isinstance(v, str) else ""


class Bridge:
    def __init__(self, creds: dict, config: Config, store=None):
        self.config = config
        self.creds = creds
        self.http = SlackHttp(config.api_base, Session(creds.get("token", ""), creds.get("d", "")))
        self.store = store
        self.ready = False
        self.on_fatal: Callable[[str], None] | None = None
        self.relay: Relay | None = None
        self._me: dict = {"id": creds.get("user_id"), "name": "", "avatar": None, "status": "active"}
        self._group_raw: dict[str, str] = {}   # group DM id -> its "mpdm-a--b--me-1" name
        self._team: dict = {"id": creds.get("team_id") or "T0", "name": creds.get("domain") or "Slack",
                            "domain": creds.get("domain") or "", "icon": None}
        self.convs: dict[str, dict] = {}
        self.unread: dict[str, UnreadInfo] = {}
        self.users: dict[str, dict] = {}
        self._sections: list[dict] = []
        self.emoji: dict[str, str] = {}
        self._top: list[str] = []
        self._dnd: dict = {"active": False, "until": "", "snoozed": False}
        self._sigs: dict[tuple[str, str], str] = {}   # (channel, ts) -> _raw_sig of what a poll last rendered
        self.subs: set[tuple[str, str]] = set()
        self.presence: dict[str, str] = {}
        self.muted: set[str] = set()
        self._nonces: dict[str, str] = {}        # ts -> phone nonce, for the echo
        self._user_sem = asyncio.Semaphore(4)
        self._tasks: list[asyncio.Task] = []
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._ws_id = 0
        self.live_mode = "ws" if config.live in ("auto", "ws") else "poll"
        self._views: list[dict] | None = None
        self._last_counts = 0.0
        self._stopping = False
        self.thread_badges = {"unread": False, "mentions": 0}

    # ------------------------------------------------------------------ lifecycle
    def session_headers(self) -> dict:
        return self.http.session.headers()

    async def start(self, relay: Relay) -> None:
        self.relay = relay
        try:
            await self.boot()
        except SlackError as e:
            if e.auth:
                self._fatal(e.error)
                return
            log.warning("Slack boot failed (%s); retrying in the background", e.error)
            self._tasks.append(asyncio.get_running_loop().create_task(self._retry_boot()))
            return
        self._start_live()

    async def _retry_boot(self) -> None:
        attempt = 0
        while not self._stopping:
            await asyncio.sleep(backoff(attempt, 2.0, 120.0))
            attempt += 1
            try:
                await self.boot()
            except SlackError as e:
                if e.auth:
                    self._fatal(e.error)
                    return
                continue
            self._start_live()
            self.relay.tree_changed()
            return

    def _start_live(self) -> None:
        loop = asyncio.get_running_loop()
        if self.live_mode == "ws":
            self._tasks.append(loop.create_task(self._ws_loop()))
        self._tasks.append(loop.create_task(self._poll_loop()))

    async def stop(self) -> None:
        self._stopping = True
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        self._tasks.clear()
        if self._ws is not None:
            await self._ws.close()
        await self.http.close()
        self.ready = False

    def _fatal(self, reason: str) -> None:
        self.ready = False
        if self.on_fatal:
            self.on_fatal(reason)

    async def call(self, method: str, params: dict | None = None, mode: str = "form") -> dict:
        try:
            return await self.http.call(method, params, mode)
        except SlackError as e:
            if e.auth:
                self._fatal(e.error)
                raise BackendError(409, "signed_out", "Slack ended the session")
            if e.error == "ratelimited":
                raise BackendError(429, "slack_rate_limited", "Slack asked to slow down")
            if e.error in ("channel_not_found", "not_in_channel", "is_archived"):
                raise BackendError(404, "unknown_channel", e.error)
            if e.error in ("message_not_found", "thread_not_found"):
                raise BackendError(404, "unknown_message", e.error)
            if e.error in ("cant_update_message", "cant_delete_message", "edit_window_closed"):
                raise BackendError(403, "not_yours", e.error)
            if e.error == "network":
                raise BackendError(503, "slack_unreachable", "Slack can't be reached")
            raise BackendError(502, "slack_error", e.error)

    # ------------------------------------------------------------------ boot
    async def boot(self) -> None:  # NOSONAR
        h = self.http
        boot = await h.call("client.userBoot", {"platform": "android", "return_all_relevant_mpdms": True}, "json")
        me = boot.get("self") or {}
        team = boot.get("team") or {}
        prefs = boot.get("prefs") or {}
        self._apply_me(me)
        self._team = {
            "id": _s(team.get("id")) or self._team["id"],
            "name": _s(team.get("name")) or self._team["name"],
            "domain": _s(team.get("domain")) or self._team["domain"],
            "icon": media_path(((team.get("icon") or {}).get("image_68")), 40) if (team.get("icon") or {}).get("image_68") else None,
        }
        self.muted = {c for c in _s(prefs.get("muted_channels")).split(",") if c}
        if self.relay and me.get("id"):
            self.relay.account_seen(me["id"])
        chans = await h.call("client.channels", {"platform": "android", "return_all_relevant_mpdms": True})
        body = chans.get("channels") or {}
        raw = list(body.get("channels") or []) + list(body.get("ims") or []) + list(body.get("mpims") or [])
        if not raw:  # older shape: the conversations straight in userBoot
            raw = list(boot.get("channels") or []) + list(boot.get("ims") or []) + list(boot.get("mpims") or [])
        is_open = set(body.get("is_open") or boot.get("is_open") or [])
        self.convs = {}
        for c in raw:
            conv = self.decode_conversation(c, is_open)
            if conv:
                self.convs[conv["id"]] = conv
        await self._load_sections(((chans.get("sections") or {}).get("channel_sections")))
        await self._load_dm_previews()
        await self.ensure_users([c["user"] for c in self.convs.values() if c.get("user")])
        for c in self.convs.values():
            self._name_dm(c)
        await self.refresh_counts()
        await self._optional(self._load_emoji())
        await self._optional(self._load_top_emoji())
        await self._optional(self._load_dnd())
        self.ready = True
        if self.relay:
            self.relay.set_ready(True)

    async def _optional(self, coro) -> None:
        """Extras (emoji, DND, top emoji) must not stop the sign-in when one fails."""
        try:
            await coro
        except SlackError as e:
            if e.auth:
                raise
            log.info("optional Slack call failed: %s", e.error)
        except BackendError as e:
            log.info("optional Slack call failed: %s", e.code)

    def _apply_me(self, me: dict) -> None:
        if not me:
            return
        uid = _s(me.get("id")) or self._me["id"]
        self.users[uid] = me
        prof = me.get("profile") or {}
        name = user_name(me) or _s(me.get("name"))
        img = prof.get("image_72")
        self._me.update({
            "id": uid,
            "name": name,
            "avatar": media_path(img, 64, circle=True) if img else letter_avatar_path(uid, name, 64),
            "status": "away" if me.get("manual_presence") == "away" else "active",
        })

    def decode_conversation(self, c: dict, is_open: set[str]) -> dict | None:
        """slacklet InternalClientMappers.decodeClientConversation."""
        cid = _s(c.get("id"))
        if not cid:
            return None
        if c.get("is_im"):
            kind = "dm"
        elif c.get("is_mpim"):
            kind = "group"
        elif c.get("is_private") or c.get("is_group"):
            kind = "private"
        else:
            kind = "text"
        archived = bool(c.get("is_archived"))
        if kind in ("text", "private") and (archived or c.get("is_member") is False):
            return None
        open_ = c.get("is_open")
        if open_ is None:
            open_ = cid in is_open if is_open else True
        if kind in ("dm", "group") and not open_:
            return None
        counterpart = _s(c.get("user")) or _s(c.get("target_user_id"))
        latest = c.get("latest")
        latest_ts = _s(c.get("latest_ts")) or (_s(latest.get("ts")) if isinstance(latest, dict) else _s(latest))
        unread_display = c.get("unread_count_display")
        name = _s(c.get("name")) or counterpart
        if kind == "group":
            self._group_raw[cid] = name
        conv = {
            "id": cid,
            "name": mpim_name(name) if kind == "group" else name,
            "kind": kind,
            "guild": DM_GUILD if kind in ("dm", "group") else self._team["id"],
            "private": kind != "text",
            "muted": cid in self.muted,
            "topic": snippet(plain(_s((c.get("topic") or {}).get("value"))), 200),
            "purpose": snippet(plain(_s((c.get("purpose") or {}).get("value"))), 200),
            "member_count": int(c.get("num_members") or 0),
            "user": counterpart if kind == "dm" else "",
            "icon": None,
            "section": "",
            "category": "",
            "position": 0,
            "preview": "",
            "preview_ts": latest_ts or "",
            "last_read": _s(c.get("last_read")) or None,
            "latest": latest_ts or None,
        }
        info = UnreadInfo(kind=kind, last_read=conv["last_read"], latest=conv["latest"])
        if isinstance(unread_display, int):
            info.unread, info.confidence = max(0, unread_display), EXACT
        self.unread[cid] = info
        return conv

    def _name_dm(self, c: dict) -> None:
        if c["kind"] == "group":
            # Slack titles a group DM with the others' display names; the mpdm name only has handles.
            raw = self._group_raw.get(c["id"])
            if raw:
                handles = {_s(u.get("name")): user_name(u) for u in self.users.values() if _s(u.get("name"))}
                me = self.users.get(self._me["id"]) or {}
                c["name"] = group_name(raw, handles, _s(me.get("name")))
            return
        if c["kind"] != "dm":
            return
        u = self.users.get(c["user"])
        name = user_name(u) if u else c["user"]
        if c["user"] == self._me["id"]:
            name = (name or "you") + " (you)"
        c["name"] = name
        prof = (u or {}).get("profile") or {}
        img = prof.get("image_72")
        c["icon"] = media_path(img, 40, circle=True) if img else letter_avatar_path(c["user"], name, 40)
        c["presence"] = self.presence.get(c["user"], "")

    async def _load_sections(self, inline: list | None) -> None:
        """users.channelSections.list; the sections inside client.channels as a fallback.
        VERIFY-LIVE: the channel ids come as `channel_ids_page.channel_ids` (web) or
        `channel_ids` (slacklet's decodeSections); both are read."""
        rows = None
        try:
            data = await self.http.call("users.channelSections.list", {}, "get")
            rows = data.get("channel_sections")
        except SlackError as e:
            if e.auth:
                raise
            rows = None
        if not rows:
            rows = inline or []
        sections = []
        placed: set[str] = set()
        for s in rows:
            sid = _s(s.get("channel_section_id")) or _s(s.get("id"))
            stype = _s(s.get("type")) or "standard"
            title = _s(s.get("name")) or {"stars": "Starred", "channels": "Channels",
                                          "direct_messages": "Direct messages"}.get(stype, "")
            ids = list(((s.get("channel_ids_page") or {}).get("channel_ids")) or s.get("channel_ids") or [])
            ids = [i for i in ids if i in self.convs and i not in placed]
            if not title or stype in ("recent_apps", "salesforce_records", "slack_connect"):
                continue
            placed.update(ids)
            sections.append({"id": sid or stype, "title": title, "type": stype,
                             "hidden": bool(s.get("is_redacted") or s.get("is_hidden")), "channels": ids})
        if not any(s["type"] == "channels" for s in sections):
            sections.append({"id": "channels", "title": "Channels", "type": "channels", "hidden": False, "channels": []})
        if not any(s["type"] == "direct_messages" for s in sections):
            sections.append({"id": "direct_messages", "title": "Direct messages", "type": "direct_messages",
                             "hidden": False, "channels": []})
        default_ch = next(s for s in sections if s["type"] == "channels")
        default_dm = next(s for s in sections if s["type"] == "direct_messages")
        rest_ch = sorted((c for c in self.convs.values() if c["id"] not in placed and c["kind"] in ("text", "private")),
                         key=lambda c: c["name"].lower())
        rest_dm = sorted((c for c in self.convs.values() if c["id"] not in placed and c["kind"] in ("dm", "group")),
                         key=lambda c: -ts_key(c.get("latest")))
        default_ch["channels"] += [c["id"] for c in rest_ch]
        default_dm["channels"] += [c["id"] for c in rest_dm]
        # Direct messages last, as in Slack's sidebar.
        sections = [s for s in sections if s["type"] != "direct_messages"] + [default_dm]
        pos = 0
        for s in sections:
            for cid in s["channels"]:
                c = self.convs[cid]
                c["section"], c["category"], c["position"] = s["id"], s["title"], pos
                pos += 1
        self._sections = sections

    async def _load_dm_previews(self) -> None:
        """client.dms: the newest message of each DM for the DMs tab. VERIFY-LIVE: slacklet
        reads this response as an untyped object; ims/mpims with `message`/`latest` are tried."""
        try:
            data = await self.http.call("client.dms", {"count": 200})
        except SlackError as e:
            if e.auth:
                raise
            return
        for key in ("ims", "mpims", "channels"):
            for row in data.get(key) or []:
                if not isinstance(row, dict):
                    continue
                cid = _s(row.get("id")) or _s((row.get("channel") or {}).get("id") if isinstance(row.get("channel"), dict) else "")
                msg = row.get("message") or row.get("latest")
                if cid in self.convs and isinstance(msg, dict):
                    c = self.convs[cid]
                    c["preview"] = snippet(plain(_s(msg.get("text")), self.names()), 80) or (
                        (msg.get("files") or [{}])[0].get("name") or "")
                    c["preview_ts"] = _s(msg.get("ts")) or c["preview_ts"]
                    c["latest"] = ts_max(c.get("latest"), c["preview_ts"])

    async def _load_emoji(self) -> None:
        data = await self.http.call("emoji.list", {}, "get")
        self.emoji = {k: v for k, v in (data.get("emoji") or {}).items() if isinstance(v, str)}

    async def _load_top_emoji(self) -> None:
        data = await self.http.call("search.autocomplete.topEmojis", {"count": 24})
        names = list(data.get("user") or []) + list(data.get("org") or [])
        seen, out = set(), []
        for n in names:
            n = str(n).strip(":")
            if n and n not in seen:
                seen.add(n)
                out.append(n)
        self._top = out[:24]

    async def _load_dnd(self) -> None:
        self._dnd = self._dnd_from(await self.http.call("dnd.info", {}, "get"))

    @staticmethod
    def _dnd_from(d: dict) -> dict:
        snooze = bool(d.get("snooze_enabled"))
        until = int(d.get("snooze_endtime") or 0) if snooze else 0
        now = int(time.time())
        # Slack's DND schedule (dnd_enabled + next_dnd_start/end) also silences notifications.
        start, end = int(d.get("next_dnd_start_ts") or 0), int(d.get("next_dnd_end_ts") or 0)
        scheduled = bool(d.get("dnd_enabled")) and start and end and start <= now < end
        active = (snooze and until > now) or bool(scheduled)
        if scheduled and not (snooze and until > now):
            until = end
        return {"active": bool(active), "until": str(until) if active else "", "snoozed": snooze and until > now}

    # ------------------------------------------------------------------ users
    def names(self) -> Names:
        def user(uid: str) -> str | None:
            u = self.users.get(uid)
            return user_name(u) if u else None

        def channel(cid: str) -> str | None:
            c = self.convs.get(cid)
            return c["name"] if c else None

        return Names(me=self._me["id"] or "", user=user, channel=channel, emoji=lambda n: n in self.emoji)

    def _load_cached_user(self, uid: str) -> bool:
        """True when `uid` is already known, in memory or in the SQLite cache."""
        if uid in self.users:
            return True
        cached = self.store.user(uid) if self.store else None
        if cached:
            self.users[uid] = cached
        return bool(cached)

    async def ensure_users(self, ids) -> None:
        """users.info for ids we don't know yet (slacklet UserResolution: bounded concurrency,
        at most 100 lookups at once); the SQLite cache keeps them across restarts."""
        missing = [uid for uid in dict.fromkeys(i for i in ids if i and isinstance(i, str))
                   if not self._load_cached_user(uid)]

        async def one(uid: str) -> None:
            async with self._user_sem:
                try:
                    data = await self.http.call("users.info", {"user": uid}, "get")
                except SlackError as e:
                    if e.auth:
                        raise
                    return
                u = data.get("user")
                if isinstance(u, dict) and u.get("id"):
                    slim = _slim_user(u)
                    self.users[u["id"]] = slim
                    if self.store:
                        self.store.put_user(slim)

        if missing:
            await asyncio.gather(*(one(u) for u in missing[:100]))

    def _ids_in(self, raws: list[dict]) -> list[str]:
        ids = []
        for r in raws:
            ids.append(_s(r.get("user")))
            ids.extend(r.get("reply_users") or [])
            ids.extend(MENTION_ID_RE.findall(_s(r.get("text"))))
            for re_ in r.get("reactions") or []:
                ids.extend((re_.get("users") or [])[:3])
        return ids

    def ctx(self, cid: str) -> MessageContext:
        c = self.convs.get(cid) or {}
        return MessageContext(channel=cid, guild=c.get("guild") or self._team["id"], me=self._me["id"] or "",
                              names=self.names(), users=self.users.get, words=self.config.highlight_words)

    def build(self, cid: str, raw: dict) -> dict:
        if raw.get("subscribed") and raw.get("ts"):
            self.subs.add((cid, raw.get("thread_ts") or raw["ts"]))
        msg = build_message(raw, self.ctx(cid))
        if msg["id"] in self._nonces:
            msg["nonce"] = self._nonces[msg["id"]]
        return msg

    async def build_many(self, cid: str, raws: list[dict]) -> list[dict]:
        await self.ensure_users(self._ids_in(raws))
        return [self.build(cid, r) for r in raws if r.get("ts")]

    # ------------------------------------------------------------------ Backend: state
    def me(self) -> dict:
        return dict(self._me)

    def team(self) -> dict:
        return dict(self._team)

    def guilds(self) -> list[dict]:
        if not self.ready and not self.convs:
            return []
        return [
            {"id": self._team["id"], "name": self._team["name"], "icon": self._team["icon"]},
            {"id": DM_GUILD, "name": "Direct messages", "icon": None},
        ]

    def _row(self, c: dict) -> dict:
        u = self.unread.get(c["id"]) or UnreadInfo()
        row = dict(c)
        row.update(unread=u.unread, mentions=u.mentions, confidence=u.confidence,
                   last_read=u.last_read or c.get("last_read"), latest=ts_max(u.latest, c.get("latest")))
        if c["kind"] == "dm":
            row["presence"] = self.presence.get(c["user"], "")
        return row

    def channels(self, guild_id: str) -> list[dict]:
        rows = [self._row(c) for c in self.convs.values() if c["guild"] == guild_id]
        if guild_id == DM_GUILD:
            rows.sort(key=lambda r: -ts_key(r.get("latest") or r.get("preview_ts")))
        else:
            rows.sort(key=lambda r: (r["position"], r["name"].lower()))
        return rows

    def channel_info(self, channel_id: str) -> dict | None:
        c = self.convs.get(channel_id)
        return self._row(c) if c else None

    def sections(self) -> list[dict]:
        return [dict(s) for s in self._sections]

    def dnd_state(self) -> dict:
        st = dict(self._dnd)
        if st.get("active") and st.get("until") and int(st["until"]) <= int(time.time()):
            st = {"active": False, "until": "", "snoozed": False}
            self._dnd = st
        return st

    def top_emoji(self) -> list[str]:
        return list(self._top)

    def following(self, channel_id: str, thread_ts: str) -> bool:
        return (channel_id, thread_ts) in self.subs

    def emoji_url(self, name: str) -> str | None:
        seen = 0
        v = self.emoji.get(name)
        while v and v.startswith(ALIAS_PREFIX) and seen < 5:
            v = self.emoji.get(v[len(ALIAS_PREFIX):])
            seen += 1
        return v if v and v.startswith("https://") else None

    # ------------------------------------------------------------------ Backend: reading
    async def _history_raw(self, params: dict) -> list[dict]:
        data = await self.call("conversations.history", params, "get")
        raws = [m for m in (data.get("messages") or []) if isinstance(m, dict)]
        raws.sort(key=lambda m: ts_key(m.get("ts")))
        return raws

    async def history(self, channel_id: str, limit: int, before: str | None = None,
                      after: str | None = None) -> list[dict]:
        params = {"channel": channel_id, "limit": max(1, min(100, limit))}
        if before:
            params.update(latest=before, inclusive=False)
        if after:
            params.update(oldest=after, inclusive=False)
        raws = await self._history_raw(params)
        msgs = await self.build_many(channel_id, raws)
        if msgs:
            c = self.convs.get(channel_id)
            if c is not None and not before:
                c["latest"] = ts_max(c.get("latest"), msgs[-1]["id"])
        return msgs

    async def _replies_raw(self, channel_id: str, thread_ts: str, cursor: str | None) -> tuple[list[dict], str]:
        data = await self.call("conversations.replies",
                               {"channel": channel_id, "ts": thread_ts, "limit": 50, "cursor": cursor or None}, "get")
        raws = [m for m in (data.get("messages") or []) if isinstance(m, dict)]
        raws.sort(key=lambda m: ts_key(m.get("ts")))
        for r in raws:
            if r.get("ts") == thread_ts and r.get("subscribed"):
                self.subs.add((channel_id, thread_ts))
        nxt = ((data.get("response_metadata") or {}).get("next_cursor")) or ""
        return raws, nxt if data.get("has_more") or nxt else ""

    async def replies(self, channel_id: str, thread_ts: str, cursor: str | None) -> dict:
        raws, nxt = await self._replies_raw(channel_id, thread_ts, cursor)
        return {"messages": await self.build_many(channel_id, raws), "cursor": nxt}

    async def lookup(self, channel_id: str, ts: str, thread_ts: str | None) -> dict | None:
        """One message by permalink (slacklet QuotedMessageResolver -> lookupMessage):
        conversations.history latest=ts inclusive limit=1; replies for a thread reply."""
        if thread_ts and thread_ts != ts:
            page = await self.replies(channel_id, thread_ts, None)
            return next((m for m in page["messages"] if m["id"] == ts), None)
        data = await self.call("conversations.history",
                               {"channel": channel_id, "latest": ts, "inclusive": True, "limit": 1}, "get")
        raws = [m for m in (data.get("messages") or []) if isinstance(m, dict) and m.get("ts") == ts]
        msgs = await self.build_many(channel_id, raws)
        return msgs[0] if msgs else None

    async def pins(self, channel_id: str) -> list[dict]:
        data = await self.call("pins.list", {"channel": channel_id}, "get")  # VERIFY-LIVE
        raws = [i.get("message") for i in (data.get("items") or []) if isinstance(i, dict) and i.get("message")]
        return await self.build_many(channel_id, raws)

    # ------------------------------------------------------------------ Backend: writing
    async def send(self, channel_id: str, text: str, nonce: str | None, thread_ts: str | None,
                   broadcast: bool) -> dict:
        data = await self.call("chat.postMessage", {
            "channel": channel_id, "text": text, "thread_ts": thread_ts,
            "reply_broadcast": True if broadcast else None,
        })
        raw = dict(data.get("message") or {})
        raw.setdefault("ts", data.get("ts"))
        raw.setdefault("user", self._me["id"])
        raw.setdefault("text", text)
        if thread_ts:
            raw.setdefault("thread_ts", thread_ts)
            self.subs.add((channel_id, thread_ts))
        if broadcast:
            raw.setdefault("subtype", "thread_broadcast")
        if nonce and raw.get("ts"):
            self._nonces[raw["ts"]] = nonce
            if len(self._nonces) > 500:
                for k in list(self._nonces)[:250]:
                    del self._nonces[k]
        msg = (await self.build_many(channel_id, [raw]))[0]
        if nonce:
            msg["nonce"] = nonce
        if self.relay:
            self.relay.ingest(msg)
        return msg

    async def edit(self, channel_id: str, ts: str, text: str) -> dict:
        data = await self.call("chat.update", {"channel": channel_id, "ts": ts, "text": text})
        raw = dict(data.get("message") or {})
        raw.setdefault("ts", ts)
        raw.setdefault("user", self._me["id"])
        raw.setdefault("text", data.get("text") or text)
        raw.setdefault("edited", {"user": self._me["id"], "ts": str(time.time())})
        return (await self.build_many(channel_id, [raw]))[0]

    async def delete(self, channel_id: str, ts: str) -> None:
        try:
            await self.call("chat.delete", {"channel": channel_id, "ts": ts})
        except BackendError as e:
            if e.code != "unknown_message":   # already gone at Slack counts as done
                raise

    async def react(self, channel_id: str, ts: str, name: str, on: bool) -> None:
        try:
            await self.call("reactions.add" if on else "reactions.remove",
                            {"channel": channel_id, "timestamp": ts, "name": name})
        except BackendError as e:
            if e.detail not in ("already_reacted", "no_reaction"):
                if e.detail == "invalid_name":
                    raise BackendError(400, "bad_emoji", "Slack doesn't know that emoji")
                raise

    async def ack(self, channel_id: str, ts: str) -> None:
        await self.call("conversations.mark", {"channel": channel_id, "ts": ts})
        u = self.unread.get(channel_id)
        if u:
            u.last_read = ts
            if not u.latest or ts_cmp(ts, u.latest) >= 0:
                u.unread, u.mentions, u.confidence = 0, 0, EXACT

    async def send_photo(self, channel_id: str, text: str, nonce: str | None, thread_ts: str | None,
                         data: bytes, filename: str) -> dict:
        up = await self.call("files.getUploadURLExternal", {"filename": filename, "length": len(data)}, "get")
        url, file_id = up.get("upload_url"), up.get("file_id")
        if not url or not file_id:
            raise BackendError(502, "slack_error", "no upload url")
        try:
            await self.http.put_bytes(url, data, filename)
        except SlackError as e:
            raise BackendError(502, "upload_failed", e.error)
        done = await self.call("files.completeUploadExternal", {
            "files": [{"id": file_id, "title": filename}], "channel_id": channel_id,
            "thread_ts": thread_ts, "initial_comment": text or None,
        })
        # VERIFY-LIVE: the share's ts is in files[0].shares.{public|private}.<channel>[0].ts
        # once Slack has processed the file; until then the message arrives live.
        ts = None
        for f in done.get("files") or []:
            for scope in ("public", "private"):
                for share in ((f.get("shares") or {}).get(scope) or {}).get(channel_id) or []:
                    ts = ts or share.get("ts")
        f0 = (done.get("files") or [{}])[0]
        raw = {"ts": ts or "", "user": self._me["id"], "text": text,
               "files": [{"id": file_id, "name": f0.get("name") or filename, "mimetype": "image/jpeg",
                          "size": len(data), "thumb_360": f0.get("thumb_360")}],
               "thread_ts": thread_ts}
        if ts:
            if nonce:
                self._nonces[ts] = nonce
            msg = (await self.build_many(channel_id, [raw]))[0]
            if self.relay:
                self.relay.ingest(msg)
        else:
            msg = build_message({**raw, "ts": "0.000000"}, self.ctx(channel_id))
            msg["pending"] = True
        if nonce:
            msg["nonce"] = nonce
        return msg

    async def set_presence(self, presence: str) -> None:
        await self.call("users.setPresence", {"presence": "auto" if presence == "active" else "away"})  # VERIFY-LIVE
        self._me["status"] = presence

    async def typing(self, channel_id: str) -> None:
        """VERIFY-LIVE: the web client sends this over its WebSocket. No-op when polling."""
        if self._ws is not None and not self._ws.closed:
            self._ws_id += 1
            try:
                await self._ws.send_str(json.dumps({"id": self._ws_id, "type": "typing", "channel": channel_id}))
            except Exception:
                pass

    async def close_dm(self, channel_id: str) -> None:
        await self.call("conversations.close", {"channel": channel_id})  # VERIFY-LIVE (not in slacklet)
        self.convs.pop(channel_id, None)
        for s in self._sections:
            if channel_id in s["channels"]:
                s["channels"].remove(channel_id)

    async def set_muted(self, channel_id: str, muted: bool) -> None:
        new = set(self.muted)
        (new.add if muted else new.discard)(channel_id)
        await self.call("users.prefs.set", {"name": "muted_channels", "value": ",".join(sorted(new))})  # VERIFY-LIVE
        self.muted = new
        if channel_id in self.convs:
            self.convs[channel_id]["muted"] = muted

    # ------------------------------------------------------------------ threads inbox
    async def threads(self, cursor: str | None) -> dict:
        """subscriptions.thread.getView (slacklet InternalThreadRepository)."""
        data = await self.call("subscriptions.thread.getView", {
            "current_ts": cursor or None, "limit": 25, "fetch_threads_state": True, "priority_mode": "all",
        })
        rows = [r for r in (data.get("threads") or []) if isinstance(r, dict) and isinstance(r.get("root_msg"), dict)]
        raws = []
        for r in rows:
            raws.append(r["root_msg"])
            raws.extend(r.get("latest_replies") or [])
        await self.ensure_users(self._ids_in(raws))
        items, seen = [], set()
        for r in rows:
            root = r["root_msg"]
            cid = _s(root.get("channel"))
            tts = _s(root.get("thread_ts")) or _s(root.get("ts"))
            if not cid or not tts or (cid, tts) in seen or cid not in self.convs:
                continue
            seen.add((cid, tts))
            self.subs.add((cid, tts))
            unread = [m for m in (r.get("unread_replies") or []) if isinstance(m, dict)]
            latest = [m for m in (r.get("latest_replies") or []) if isinstance(m, dict)]
            items.append({
                "channel": cid,
                "ts": tts,
                "root": self.build(cid, root),
                "replies": [self.build(cid, m) for m in latest[-2:]],
                "unread": len(unread),
                "latest": _s(root.get("latest_reply")) or (latest[-1].get("ts") if latest else tts),
            })
        # slacklet: the next boundary is the last row's latest_reply, else its last unread
        # reply, else its last reply. (slacklet pages 200 at a time; 25 suits a phone.)
        nxt = ""
        if data.get("has_more") and rows:
            last = rows[-1]
            unread_last = ((last.get("unread_replies") or [{}])[-1]) or {}
            latest_last = ((last.get("latest_replies") or [{}])[-1]) or {}
            nxt = (_s(last["root_msg"].get("latest_reply")) or _s(unread_last.get("ts"))
                   or _s(latest_last.get("ts")) or _s(last["root_msg"].get("ts")))
            if nxt == cursor:
                nxt = ""     # a repeated boundary would loop forever (slacklet checks this too)
        return {"items": items, "more": bool(nxt), "next": nxt}

    async def thread_mark(self, channel_id: str, thread_ts: str, ts: str) -> None:
        await self.call("subscriptions.thread.mark",
                        {"channel": channel_id, "thread_ts": thread_ts, "ts": ts, "read": True})

    async def thread_follow(self, channel_id: str, thread_ts: str, on: bool) -> None:
        if on:
            await self.call("subscriptions.thread.add", {"channel": channel_id, "thread_ts": thread_ts})
            self.subs.add((channel_id, thread_ts))
        else:
            await self.call("subscriptions.thread.remove", {"channel": channel_id, "thread_ts": thread_ts})
            self.subs.discard((channel_id, thread_ts))

    # ------------------------------------------------------------------ activity
    async def activity_views(self) -> list[dict]:  # NOSONAR
        if self._views is None:
            views = []
            try:
                data = await self.call("activity.views", {}, "json")
                for v in data.get("views") or []:
                    vid = _s(v.get("id"))
                    if vid:
                        views.append({"id": vid, "title": _s(v.get("name")) or vid,
                                      "types": list(((v.get("filters") or {}).get("entry_types")) or [])})
            except BackendError as e:
                if e.code == "signed_out":
                    raise
            self._views = views or [dict(v) for v in DEFAULT_VIEWS]
        return [dict(v) for v in self._views]

    async def activity(self, cursor: str | None, view: str | None) -> dict:
        types = DEFAULT_ACTIVITY_TYPES
        if view and view != "all":
            match = next((v for v in (await self.activity_views()) + DEFAULT_VIEWS if v["id"] == view), None)
            if match is None:
                raise BackendError(400, "bad_param", "view")
            types = match["types"] or DEFAULT_ACTIVITY_TYPES
        data = await self.call("activity.feed", {
            "mode": "chrono_v1", "unread_only": False, "limit": 30, "is_activity_inbox": True,
            "include_badge_counts": True, "types": types, "cursor": cursor or None,
            "archive_only": False, "priority_only": False,
        })
        rows = [r for r in (data.get("items") or []) if isinstance(r, dict)]
        decoded = [d for d in (self.decode_activity(r) for r in rows) if d]
        await self.ensure_users([d["author_id"] for d in decoded])
        items = []
        for d in decoded:
            uid = d.pop("author_id")
            u = self.users.get(uid)
            name = user_name(u) if u else ""
            if not name and d["channel"] in self.convs and self.convs[d["channel"]]["kind"] == "dm":
                name = self.convs[d["channel"]]["name"]
            prof = (u or {}).get("profile") or {}
            d["author"] = {"id": uid, "name": name or "Slack",
                           "avatar": media_path(prof["image_72"], 36, circle=True) if prof.get("image_72")
                           else letter_avatar_path(uid, name or "S", 36)}
            d["title"] = (name or "Someone") + " " + d["label"]
            items.append(d)
        badges = {}
        try:
            b = await self.call("activity.badgeCounts", {"include_has_any_unreads": True})
            badges = {"any": bool(b.get("has_any_unreads")),
                      "by_type": {k: int(v) for k, v in (b.get("activity_unread_count_by_entry_type") or {}).items()
                                  if isinstance(v, (int, float))}}
        except BackendError as e:
            if e.code == "signed_out":
                raise
        nxt = ((data.get("response_metadata") or {}).get("next_cursor")) or ""
        return {"items": items, "cursor": nxt, "badges": badges}

    def decode_activity(self, row: dict) -> dict | None:  # NOSONAR
        """slacklet InternalClientMappers.decodeActivityEntry."""
        item = row.get("item")
        if not isinstance(item, dict):
            return None
        typ, feed_ts = _s(item.get("type")), _s(row.get("feed_ts"))
        if not typ or not feed_ts:
            return None
        bundle = item.get("bundle_info") or {}
        payload = bundle.get("payload") or {}
        thread = payload.get("thread_entry") or {}
        chan_entry = payload.get("channel_entry") or {}
        message = item.get("message") or payload.get("message") or (payload.get("dm_entry") or {}).get("latest_message") \
            or chan_entry.get("latest_message") or {}

        def conv_of(o: dict) -> str:
            ch = o.get("channel")
            return _s(o.get("channel")) or _s(o.get("channel_id")) or (_s(ch.get("id")) if isinstance(ch, dict) else "")

        cid = _s(thread.get("channel_id")) or conv_of(message) or conv_of(item)
        message_ts = _s(message.get("ts")) or _s(thread.get("latest_ts"))
        thread_ts = _s(thread.get("thread_ts")) or _s(message.get("thread_ts"))
        count = thread.get("unread_msg_count") or chan_entry.get("unread_msg_count") or bundle.get("unread_count") or 1
        reaction = item.get("reaction") or {}
        key = _s(row.get("key"))
        return {
            "id": key or ":".join([typ, cid, thread_ts, feed_ts]),
            "key": key,
            "type": typ,
            "kind": {"at_user": "mention", "at_user_group": "mention", "at_channel": "mention",
                     "at_everyone": "mention", "keyword": "mention", "thread_v2": "thread",
                     "message_reaction": "reaction", "dm": "dm", "bot_dm_bundle": "dm"}.get(
                typ, "invite" if "invite" in typ or typ == "quietly_added_to_channel" else "other"),
            "label": ACTIVITY_LABELS.get(typ, "new activity"),
            "feed_ts": feed_ts,
            "channel": cid,
            "message_ts": message_ts,
            "thread_ts": thread_ts,
            "reaction": _s(reaction.get("name")),
            "reaction_img": emoji_img(_s(reaction.get("name"))) if reaction.get("name") else "",
            "text": snippet(plain(_s(message.get("text")), self.names()), 120),
            "unread": bool(row.get("is_unread")),
            "count": max(1, int(count)) if isinstance(count, (int, float)) else 1,
            "author_id": _s(reaction.get("user")) or _s(message.get("user")),
        }

    async def activity_mark(self, entries: list[dict], read: bool) -> None:
        await self.call("activity.markRead" if read else "activity.markUnread", {"entries": entries}, "json")

    # ------------------------------------------------------------------ search
    async def search(self, query: str, module: str, sort: str, cursor: str | None) -> dict:  # NOSONAR
        data = await self.call("search.modules", {
            "module": module, "query": query, "count": 20, "cursor": cursor or None,
            "sort": sort, "sort_dir": "desc", "extra_message_data": True,
        }, "json")
        rows: list[tuple[str, dict]] = []
        kinds = {"messages": "message", "message": "message", "channels": "channel", "channel": "channel",
                 "people": "person", "person": "person", "users": "person", "user": "person",
                 "files": "file", "file": "file"}

        def flatten(kind: str, raw) -> None:
            if isinstance(raw, list):
                items = raw
            elif isinstance(raw, dict):
                items = [raw]
            else:
                items = []
            for r in items:
                if not isinstance(r, dict):
                    continue
                if kind == "message" and "messages" in r and isinstance(r.get("channel"), dict):
                    for m in r.get("messages") or []:
                        if isinstance(m, dict):
                            rows.append((kind, {**m, "channel": r["channel"]}))
                else:
                    rows.append((kind, r))

        if data.get("mixed_results"):
            for mixed in data["mixed_results"]:
                k = kinds.get(_s(mixed.get("module_type")))
                if k:
                    flatten(k, mixed.get("results"))
        else:
            k = kinds.get(_s(data.get("module"))) or kinds.get(module)
            if k:
                flatten(k, data.get("items"))
        await self.ensure_users([_s(r.get("user")) for k, r in rows if k == "message"])
        items = []
        for kind, r in rows:
            if kind == "message":
                ch = r.get("channel") or {}
                cid = _s(ch.get("id")) if isinstance(ch, dict) else _s(ch)
                ts = _s(r.get("ts"))
                if not cid or not ts:
                    continue
                uid = _s(r.get("user"))
                name = _s(r.get("username")) or user_name(self.users.get(uid)) or uid
                aprof = (self.users.get(uid) or {}).get("profile") or {}
                items.append({"kind": "message", "channel": cid, "ts": ts,
                              "thread_ts": _s(r.get("thread_ts")) if _s(r.get("thread_ts")) != ts else "",
                              "where": "#" + _s(ch.get("name")) if isinstance(ch, dict) and ch.get("name") else "",
                              "author": name, "user": uid,
                              "avatar": media_path(aprof["image_72"], 36, circle=True) if aprof.get("image_72")
                              else letter_avatar_path(uid or name, name, 36),
                              "text": snippet(plain(_s(r.get("text")), self.names()), 160)})
            elif kind == "channel":
                cid = _s(r.get("id"))
                if cid:
                    items.append({"kind": "channel", "channel": cid, "name": "#" + (_s(r.get("name")) or cid),
                                  "member": cid in self.convs, "text": snippet(plain(_s((r.get("purpose") or {}).get("value")
                                                                                        if isinstance(r.get("purpose"), dict) else "")), 80)})
            elif kind == "person":
                uid = _s(r.get("id"))
                if not uid:
                    continue
                name = user_name(r) or uid
                prof = r.get("profile") or {}
                dm = next((c["id"] for c in self.convs.values() if c["kind"] == "dm" and c["user"] == uid), "")
                items.append({"kind": "person", "user": uid, "name": name, "dm": dm,
                              "avatar": media_path(prof["image_72"], 36, circle=True) if prof.get("image_72")
                              else letter_avatar_path(uid, name, 36),
                              "text": _s(prof.get("title")) or _s(prof.get("real_name"))})
            else:
                fid = _s(r.get("id"))
                if fid:
                    items.append({"kind": "file", "id": fid, "name": _s(r.get("name")) or _s(r.get("title")) or fid,
                                  "size": int(r.get("size") or 0), "text": _s(r.get("filetype"))})
        pag = data.get("pagination") or {}
        return {"items": items, "cursor": _s(pag.get("next_cursor"))}

    # ------------------------------------------------------------------ emoji, dnd
    # why: Backend interface is async
    async def emoji_list(self) -> list[dict]:  # NOSONAR
        out = []
        for name, v in sorted(self.emoji.items()):
            out.append({"name": name, "custom": True, "alias_for": v[len(ALIAS_PREFIX):] if v.startswith(ALIAS_PREFIX) else "",
                        "img": emoji_img(name, 32)})
        return out

    async def set_dnd(self, minutes: int | None) -> dict:
        if minutes is None:
            try:
                await self.call("dnd.endSnooze", {})
            except BackendError as e:
                if e.detail != "snooze_not_active":
                    raise
        else:
            await self.call("dnd.setSnooze", {"num_minutes": minutes})
        self._dnd = self._dnd_from(await self.call("dnd.info", {}, "get"))
        return self.dnd_state()

    # ------------------------------------------------------------------ unread counts
    async def refresh_counts(self) -> list[str]:
        """client.counts -> merged unread state. Returns the conversations that changed."""
        data = await self.http.call("client.counts", {"include_all_unreads": True}, "json")
        self._last_counts = time.monotonic()
        changed = []
        unknown = False
        for key in ("channels", "ims", "mpims"):
            for row in data.get(key) or []:
                cid = _s(row.get("id"))
                if not cid:
                    continue
                if cid not in self.convs:
                    unknown = unknown or bool(row.get("has_unreads"))
                    continue
                old = self.unread.get(cid) or UnreadInfo(kind=self.convs[cid]["kind"])
                new = merge_unread(old, row)
                if new != old:
                    self.unread[cid] = new
                    changed.append(cid)
        threads = data.get("threads") or {}
        self.thread_badges = {"unread": bool(threads.get("has_unreads")), "mentions": int(threads.get("mention_count") or 0)}
        if unknown and self.relay:
            self._spawn_roster_refresh()
        return changed

    def _spawn_roster_refresh(self) -> None:
        async def go():
            try:
                await self.refresh_roster()
            except Exception as e:  # noqa: BLE001
                log.info("roster refresh failed: %s", redact(e))
        self._tasks.append(asyncio.get_running_loop().create_task(go()))

    async def refresh_roster(self) -> None:
        chans = await self.http.call("client.channels", {"platform": "android", "return_all_relevant_mpdms": True})
        body = chans.get("channels") or {}
        raw = list(body.get("channels") or []) + list(body.get("ims") or []) + list(body.get("mpims") or [])
        is_open = set(body.get("is_open") or [])
        fresh = {}
        for c in raw:
            conv = self.decode_conversation(c, is_open)
            if conv:
                old = self.convs.get(conv["id"])
                if old:
                    conv["preview"], conv["preview_ts"] = old.get("preview", ""), old.get("preview_ts") or conv["preview_ts"]
                fresh[conv["id"]] = conv
        self.convs = fresh
        await self._load_sections(((chans.get("sections") or {}).get("channel_sections")))
        await self.ensure_users([c["user"] for c in self.convs.values() if c.get("user")])
        for c in self.convs.values():
            self._name_dm(c)
        if self.relay:
            self.relay.tree_changed()

    # ------------------------------------------------------------------ live: events
    def _note_latest(self, msg: dict) -> None:
        c = self.convs.get(msg["channel"])
        if c is None or (msg.get("thread_ts") and not msg.get("broadcast")):
            return
        c["latest"] = ts_max(c.get("latest"), msg["id"])
        c["preview"] = snippet(msg["text"], 80)
        c["preview_ts"] = msg["id"]
        u = self.unread.get(msg["channel"])
        if u is not None:
            u.latest = ts_max(u.latest, msg["id"])
            if msg.get("mine"):
                u.last_read, u.unread, u.mentions = msg["id"], 0, 0

    async def handle_event(self, ev: dict) -> None:  # NOSONAR
        """One gateway event -> Relay.ingest_*. VERIFY-LIVE: event names follow Slack's RTM."""
        relay = self.relay
        if relay is None or not isinstance(ev, dict):
            return
        t = ev.get("type")
        if t == "hello":
            self.ready = True
            relay.set_ready(True)
        elif t == "message":
            await self._handle_message(ev)
        elif t in ("reaction_added", "reaction_removed"):
            item = ev.get("item") or {}
            cid, ts, name = _s(item.get("channel")), _s(item.get("ts")), _s(ev.get("reaction"))
            if cid and ts and name:
                relay.ingest_reaction(cid, ts, name, 1 if t == "reaction_added" else -1,
                                      ev.get("user") == self._me["id"])
        elif t == "user_typing":
            cid, uid = _s(ev.get("channel")), _s(ev.get("user"))
            if cid in self.convs and uid:
                await self.ensure_users([uid])
                relay.ingest_typing(cid, uid, user_name(self.users.get(uid)) or "Someone")
        elif t in ("channel_marked", "im_marked", "group_marked", "mpim_marked"):
            cid, ts = _s(ev.get("channel")), _s(ev.get("ts"))
            u = self.unread.get(cid)
            if u is not None and ts:
                u.last_read = ts_max(u.last_read, ts)
                disp = ev.get("unread_count_display")
                if isinstance(disp, int):
                    u.unread = int(disp)
                elif not u.latest or ts_cmp(ts, u.latest) >= 0:
                    u.unread = 0
                if isinstance(ev.get("mention_count_display"), int):
                    u.mentions = int(ev["mention_count_display"])
                elif u.unread == 0:
                    u.mentions = 0
                u.confidence = EXACT
                relay.counts_changed(cid)
        elif t == "thread_marked":
            sub = ev.get("subscription") or {}
            cid, tts = _s(sub.get("channel")), _s(sub.get("thread_ts"))
            root = relay.store.get(cid, tts) if cid and tts else None
            if root and root.get("thread"):
                root["thread"] = {**root["thread"], "unread": False}
                relay.ingest_edit(root)
        elif t in ("thread_subscribed", "thread_unsubscribed"):
            sub = ev.get("subscription") or {}
            key = (_s(sub.get("channel")), _s(sub.get("thread_ts")))
            (self.subs.add if t == "thread_subscribed" else self.subs.discard)(key)
        elif t == "presence_change":
            users = ev.get("users") or ([ev.get("user")] if ev.get("user") else [])
            p = "active" if ev.get("presence") == "active" else "away"
            for uid in users:
                self.presence[uid] = p
                if uid == self._me["id"]:
                    self._me["status"] = p
                relay.ingest_presence(uid, p)
        elif t in ("dnd_updated", "dnd_updated_user"):
            if t == "dnd_updated" or ev.get("user") == self._me["id"]:
                self._dnd = self._dnd_from(ev.get("dnd_status") or {})
                relay.ingest_dnd(self.dnd_state())
        elif t == "emoji_changed":
            if ev.get("subtype") == "add" and ev.get("name"):
                self.emoji[_s(ev["name"])] = _s(ev.get("value"))
                relay.ingest_emoji(_s(ev["name"]))
            elif ev.get("subtype") == "remove":
                for n in ev.get("names") or []:
                    self.emoji.pop(n, None)
                    relay.ingest_emoji(n, removed=True)
        elif t == "pref_change" and ev.get("name") == "muted_channels":
            self.muted = {c for c in _s(ev.get("value")).split(",") if c}
            for c in self.convs.values():
                c["muted"] = c["id"] in self.muted
            relay.tree_changed()
        elif t in ROSTER_EVENTS:
            self._spawn_roster_refresh()
        elif t in SECTION_EVENTS:
            async def again():
                await self._load_sections(None)
                relay.sections_changed()
            self._tasks.append(asyncio.get_running_loop().create_task(again()))
        elif t == "goodbye":
            if self._ws is not None:
                await self._ws.close()

    async def _handle_message(self, ev: dict) -> None:
        relay = self.relay
        cid = _s(ev.get("channel"))
        if cid not in self.convs:
            return
        st = ev.get("subtype")
        if st == "message_changed":
            raw = dict(ev.get("message") or {})
            if not raw.get("ts"):
                return
            msg = (await self.build_many(cid, [raw]))[0]
            if relay.store.get(cid, msg["id"]) is None:
                return
            relay.ingest_edit(msg)
        elif st == "message_deleted":
            ts = _s(ev.get("deleted_ts")) or _s((ev.get("previous_message") or {}).get("ts"))
            if ts:
                relay.ingest_delete(cid, ts)
        elif st == "message_replied":
            raw = dict(ev.get("message") or {})
            if raw.get("ts") and relay.store.get(cid, raw["ts"]) is not None:
                relay.ingest_edit((await self.build_many(cid, [raw]))[0])
        elif st in ("channel_join", "channel_leave", "group_join", "group_leave") and ev.get("user") == self._me["id"]:
            self._spawn_roster_refresh()
        else:
            raw = {k: v for k, v in ev.items() if k not in ("type", "channel", "event_ts", "channel_type")}
            if not raw.get("ts"):
                return
            msg = (await self.build_many(cid, [raw]))[0]
            self._note_latest(msg)
            relay.ingest(msg)

    # ------------------------------------------------------------------ live: tier A
    def ws_url(self) -> str:
        from urllib.parse import urlencode

        q = urlencode({"token": self.http.session.token, "flannel": 3, "lazy_channels": 1,
                       "batch_presence_aware": 1, "gateway_server": self._team["id"] + "-1"})
        base = self.config.ws_url
        return base + ("&" if "?" in base else "?") + q

    # why: a parser/loop whose branches mirror the Slack protocol; splitting it hides the flow
    async def _ws_loop(self) -> None:  # NOSONAR
        fails = 0
        last_seen: dict[str, str] = {}
        while not self._stopping:
            try:
                async with self.http.http().ws_connect(
                        self.ws_url(), headers={"Cookie": "d=" + self.http.session.d,
                                                "User-Agent": "Mozilla/5.0", "Origin": "https://app.slack.com"},
                        heartbeat=30, timeout=aiohttp.ClientWSTimeout(ws_close=10)) as ws:
                    self._ws = ws
                    got_hello = False
                    if fails:
                        await self._catch_up(last_seen)
                    async for frame in ws:
                        if frame.type != aiohttp.WSMsgType.TEXT:
                            if frame.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSED):
                                break
                            continue
                        try:
                            ev = json.loads(frame.data)
                        except ValueError:
                            continue
                        if ev.get("type") == "hello":
                            got_hello, fails = True, 0
                        await self.handle_event(ev)
                    if not got_hello:
                        fails += 1
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                fails += 1
                log.info("Slack WebSocket failed (%d): %s", fails, redact(e))
            finally:
                self._ws = None
            for cid in (self.relay.hub.watched() if self.relay else []):
                n = self.relay.store.newest_ts(cid)
                if n:
                    last_seen[cid] = n
            if fails >= WS_FAILS_BEFORE_POLL and self.config.live == "auto":
                log.warning("Slack WebSocket unavailable; falling back to polling")
                self.live_mode = "poll"
                return
            await asyncio.sleep(backoff(min(fails, 6), 1.0, 60.0))

    async def _catch_up(self, last_seen: dict[str, str]) -> None:
        """After a reconnect: what we missed in the channels phones are looking at."""
        for cid, ts in last_seen.items():
            try:
                for m in await self.history(cid, 100, after=ts):
                    if self.relay.store.get(cid, m["id"]) is None:
                        self._note_latest(m)
                        self.relay.ingest(m)
            except BackendError:
                pass
        await self._counts_tick()

    # ------------------------------------------------------------------ live: tier B
    async def _counts_tick(self) -> None:
        try:
            changed = await self.refresh_counts()
        except SlackError as e:
            if e.auth:
                self._fatal(e.error)
            return
        for cid in changed:
            self.relay.counts_changed(cid)

    def _raw_sig(self, r: dict) -> str:
        """What changes when a poll would see a different message: the fields `_changed` compares
        (text, edited, reactions, files, thread counts) as Slack sends them. Same signature, same
        rendered message, so it is not rendered again. The same idea as rawSig in phone/qml/js/direct.js."""
        edited = r.get("edited")
        parts = [str(r.get("text") or ""), str((edited or {}).get("ts") or "1") if edited else "",
                 str(r.get("reply_count") or 0), str(r.get("latest_reply") or "")]
        for x in r.get("reactions") or []:
            if isinstance(x, dict):
                us = x.get("users") or []
                parts.append(f"{x.get('name') or ''}:{x.get('count') or 0}:{','.join(us[:3])}"
                             + ("!" if self._me.get("id") in us else ""))
        for f in r.get("files") or []:
            if isinstance(f, dict):
                parts.append("|".join(str(f.get(k) or "") for k in (
                    "id", "name", "size", "mode", "mimetype", "thumb_360", "thumb_720", "url_private",
                    "thumb_360_w", "thumb_360_h")) + "|" + str(f.get("thumb_480") or f.get("thumb_1024")
                                                               or f.get("original_w") or f.get("original_h") or ""))
        return "\x01".join(parts)

    def _fresh(self, cid: str, raws: list[dict], skip_ts: str | None = None) -> tuple[list[dict], dict[str, str]]:
        """The polled messages that need rendering (new, or with a new signature) and every
        signature seen, to be remembered once they are rendered."""
        store = self.relay.store
        fresh, sigs = [], {}
        for r in raws:
            ts = r.get("ts")
            if not ts or ts == skip_ts:
                continue
            sig = sigs[ts] = self._raw_sig(r)
            if store.get(cid, ts) is None or self._sigs.get((cid, ts)) != sig:
                fresh.append(r)
        return fresh, sigs

    def _remember(self, cid: str, msgs: list[dict], sigs: dict[str, str]) -> None:
        if len(self._sigs) > 4000:       # a bound, not a cache policy: a miss only costs one render
            self._sigs.clear()
        for m in msgs:
            if m["id"] in sigs:
                self._sigs[(cid, m["id"])] = sigs[m["id"]]

    async def poll_channel(self, cid: str) -> None:
        """Tier B for one open conversation: new messages, and edits/deletes/reactions/reply
        counts inside the newest page (polling's only way to see them). Only messages that are new
        or changed are rendered; the rest of the page is just compared."""
        store = self.relay.store
        raws = [r for r in await self._history_raw({"channel": cid, "limit": 30}) if r.get("ts")]
        newest_cached = store.newest_ts(cid)
        window = raws[0]["ts"] if raws else None
        c = self.convs.get(cid)
        if raws and c is not None:
            c["latest"] = ts_max(c.get("latest"), raws[-1]["ts"])
        seen = {r["ts"] for r in raws}
        fresh, sigs = self._fresh(cid, raws)
        recent = await self.build_many(cid, fresh) if fresh else []
        self._remember(cid, recent, sigs)
        for m in recent:
            old = store.get(cid, m["id"])
            if old is None:
                if newest_cached is None or ts_cmp(m["id"], newest_cached) > 0:
                    self._note_latest(m)
                    self.relay.ingest(m)
            elif _changed(old, m):
                self.relay.ingest_edit(m)
        if window and len(raws) >= 30:
            for old in store.after(cid, window, 100):
                if old["id"] not in seen:
                    self.relay.ingest_delete(cid, old["id"])
        elif window:
            for old in store.latest(cid, 30):
                if old["id"] not in seen and ts_cmp(old["id"], window) >= 0:
                    self.relay.ingest_delete(cid, old["id"])

    async def poll_thread(self, cid: str, tts: str) -> None:
        store = self.relay.store
        raws, _ = await self._replies_raw(cid, tts, None)
        fresh, sigs = self._fresh(cid, raws, skip_ts=tts)
        if not fresh:
            return
        msgs = await self.build_many(cid, fresh)
        self._remember(cid, msgs, sigs)
        for m in msgs:
            old = store.get(cid, m["id"])
            if old is None:
                self.relay.ingest(m)
            elif _changed(old, m):
                self.relay.ingest_edit(m)

    async def _poll_loop(self) -> None:  # NOSONAR
        """Tier B. While the WebSocket is up only the counts poll runs (every 60 s, keeping
        unread exact); once polling is the live mode everything runs."""
        tick = 0
        while not self._stopping:
            await asyncio.sleep(1)
            tick += 1
            try:
                polling = self.live_mode == "poll"
                idle = self.relay.hub.idle
                if not polling:
                    counts_every = 60
                else:
                    counts_every = 15 if idle else 8
                if tick % counts_every == 0:
                    await self._counts_tick()
                if polling and tick % 3 == 0:
                    for cid in self.relay.hub.watched():
                        if cid in self.convs:
                            await self.poll_channel(cid)
                if polling and tick % 4 == 0:
                    for cid, tts in self.relay.hub.watched_threads():
                        if cid in self.convs:
                            await self.poll_thread(cid, tts)
                if polling and tick % 20 == 0 and not idle:
                    try:
                        b = await self.call("activity.badgeCounts", {"include_has_any_unreads": True})
                        self.relay.hub.publish("activity", any=bool(b.get("has_any_unreads")))
                    except BackendError:
                        pass
                if polling and tick % 60 == 0:
                    await self._optional(self._load_dnd())
            except asyncio.CancelledError:
                raise
            except BackendError as e:
                if e.code == "signed_out":
                    return
                log.info("poll failed: %s", e.code)
            except Exception as e:  # noqa: BLE001
                log.warning("poll failed: %s", redact(e))


def _changed(old: dict, new: dict) -> bool:
    for k in ("text", "edited", "reactions", "files"):
        if old.get(k) != new.get(k):
            return True
    a, b = old.get("thread") or {}, new.get("thread") or {}
    return a.get("replies") != b.get("replies") or a.get("latest") != b.get("latest")
