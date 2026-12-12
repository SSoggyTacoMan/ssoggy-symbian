"""The relay's brain: glues a Slack-ish backend to the cache, the event hub and the send
limiter. The HTTP layer (api.py) is a thin shell around this.

Backends (slack_bridge.Bridge, demo.DemoBackend) push incoming activity in via the ingest_*
methods and answer pull requests (history, send, search…). Both speak in Slack ids (strings)
and protocol message dicts (render.build_message); a message's id is its `ts`.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Protocol

from .config import Config
from .hub import Hub
from .ids import CHANNEL_RE, DM_GUILD, TS_RE, ts_before, ts_cmp, ts_key, ts_max
from .media import clean_photo
from .ratelimit import TokenBucket
from .render import EMOJI_NAME_RE, apply_reaction, quote_of, snippet

log = logging.getLogger("slackrelay")

MAX_CONTENT = 4000          # Slack truncates longer chat.postMessage text anyway
STATUSES = ("active", "away")
NONCE_TTL = 600             # seconds a send nonce is remembered for retry de-duplication
QUOTE_TTL = 600             # permalink previews are cached this long
QUOTE_WAIT = 1.5            # history waits this long for quotes before answering without them
def where(ch: dict) -> str:
    """Where a message was posted, for lists that mix channels: "#general", "@Aino" for a
    DM, the members for a group DM."""
    kind = ch.get("kind")
    if kind == "dm":
        return "@" + ch["name"]
    if kind == "group":
        return ch["name"]
    return "#" + ch["name"]


class BackendError(Exception):
    def __init__(self, status: int, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.status, self.code, self.detail = status, code, detail


class RateLimited(Exception):
    def __init__(self, retry_after: float):
        super().__init__("rate limited")
        self.retry_after = retry_after


class Backend(Protocol):
    """What the relay needs from Slack. channel ids, user ids and ts are strings."""

    ready: bool

    async def start(self, relay: "Relay") -> None: ...
    async def stop(self) -> None: ...
    def me(self) -> dict: ...
    def team(self) -> dict: ...
    def guilds(self) -> list[dict]: ...
    def channels(self, guild_id: str) -> list[dict]: ...
    def channel_info(self, channel_id: str) -> dict | None: ...
    def sections(self) -> list[dict]: ...
    def dnd_state(self) -> dict: ...
    def top_emoji(self) -> list[str]: ...
    def following(self, channel_id: str, thread_ts: str) -> bool: ...
    async def history(self, channel_id: str, limit: int, before: str | None = None,
                      after: str | None = None) -> list[dict]: ...
    async def replies(self, channel_id: str, thread_ts: str, cursor: str | None) -> dict: ...
    async def send(self, channel_id: str, text: str, nonce: str | None, thread_ts: str | None,
                   broadcast: bool) -> dict: ...
    async def edit(self, channel_id: str, ts: str, text: str) -> dict: ...
    async def delete(self, channel_id: str, ts: str) -> None: ...
    async def react(self, channel_id: str, ts: str, name: str, on: bool) -> None: ...
    async def ack(self, channel_id: str, ts: str) -> None: ...
    async def send_photo(self, channel_id: str, text: str, nonce: str | None, thread_ts: str | None,
                         data: bytes, filename: str) -> dict: ...
    async def set_presence(self, presence: str) -> None: ...
    async def typing(self, channel_id: str) -> None: ...
    async def threads(self, cursor: str | None) -> dict: ...
    async def thread_mark(self, channel_id: str, thread_ts: str, ts: str) -> None: ...
    async def thread_follow(self, channel_id: str, thread_ts: str, on: bool) -> None: ...
    async def activity(self, cursor: str | None, view: str | None) -> dict: ...
    async def activity_views(self) -> list[dict]: ...
    async def activity_mark(self, entries: list[dict], read: bool) -> None: ...
    async def search(self, query: str, module: str, sort: str, cursor: str | None) -> dict: ...
    async def emoji_list(self) -> list[dict]: ...
    def emoji_url(self, name: str) -> str | None: ...
    async def set_dnd(self, minutes: int | None) -> dict: ...
    async def lookup(self, channel_id: str, ts: str, thread_ts: str | None) -> dict | None: ...
    async def pins(self, channel_id: str) -> list[dict]: ...
    async def close_dm(self, channel_id: str) -> None: ...
    async def set_muted(self, channel_id: str, muted: bool) -> None: ...


def check_channel(cid: str) -> str:
    if not cid or not CHANNEL_RE.match(cid):
        raise BackendError(400, "bad_param", "channel")
    return cid


def check_ts(ts: str, name: str = "ts") -> str:
    if not ts or not TS_RE.match(ts):
        raise BackendError(400, "bad_param", name)
    return ts


class Relay:
    def __init__(self, config: Config, store, backend: Backend):
        self.config = config
        self.store = store
        self.backend = backend
        self.hub = Hub()
        self.bucket = TokenBucket(config.send_burst, config.send_interval)
        self.search_bucket = TokenBucket(1, 2.0)  # search is the most scraper-like call: 1 per 2 s, no burst
        self.started_at = time.time()
        self._synced: set[str] = set()           # channels whose latest page we fetched this run
        self._floor: dict[str, str] = {}         # oldest ts from which the cache is gap-free ("" = none)
        self._sends: dict[str, tuple[float, asyncio.Future]] = {}
        self._quotes: dict[str, tuple[float, dict | None]] = {}
        self._tasks: set[asyncio.Task] = set()
        self.account = None                      # account.Account, when sign-in is managed

    def reset_session(self) -> None:
        """The backend was swapped (sign-in/out): nothing fetched so far is trustworthy."""
        self._synced.clear()
        self._floor.clear()
        self._sends.clear()
        self._quotes.clear()

    def account_seen(self, user_id: str) -> None:
        """A different account than the one this cache belongs to wipes the cache first."""
        if self.store.kv_get("account_id") not in (None, user_id):
            log.info("a different account signed in; clearing the message cache")
            self.store.reset()
            self.reset_session()
        self.store.kv_set("account_id", user_id)

    def _spawn(self, coro) -> None:
        t = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(t)

        def done(task: asyncio.Task) -> None:
            self._tasks.discard(task)
            if not task.cancelled() and task.exception():
                log.warning("background task failed: %r", task.exception())

        t.add_done_callback(done)

    def _info(self, cid: str) -> dict:
        info = self.backend.channel_info(cid)
        if info is None:
            raise BackendError(404, "unknown_channel")
        return info

    # ------------------------------------------------------------------ ingest (push)
    def set_ready(self, ready: bool) -> None:
        self.hub.publish("status", ready=ready)

    def ping_kind(self, msg: dict, info: dict) -> str | None:
        """Why this message should alert you, or None. DND and muting are applied here, on the
        relay; which kinds actually ring is the phone's choice (Alerts settings)."""
        if msg.get("mine") or msg.get("system"):
            return None
        if info.get("kind") in ("dm", "group"):
            kind = "dm"
        elif msg.get("highlight"):
            kind = "mention"
        elif msg.get("thread_ts") and self.backend.following(msg["channel"], msg["thread_ts"]):
            kind = "thread"
        else:
            kind = "channel"
        if info.get("muted") and kind == "channel":
            return None
        if self.backend.dnd_state().get("active"):
            return None
        return kind

    def ingest(self, msg: dict) -> None:
        """A new message (live). Thread replies update their root; replies not sent to the
        channel are only `thread` events."""
        cid = msg["channel"]
        info = self.backend.channel_info(cid) or {}
        if self.store.last_read(cid) is None:
            # First sight of this conversation is this very message: seed the marker just
            # before it, or the message that woke us would count as read.
            self.store.set_last_read(cid, ts_max(info.get("last_read")) or ts_before(msg["id"]))
        self.store.put(msg)
        thread_ts = msg.get("thread_ts") or ""
        if thread_ts:
            self._bump_thread_root(cid, thread_ts, msg)
            self.hub.publish("thread", channel=cid, ts=thread_ts, message=msg)
        if not thread_ts or msg.get("broadcast"):
            self.hub.publish("msg", channel=cid, message=msg)
            if msg.get("mine"):
                self.store.set_last_read(cid, msg["id"])
        kind = self.ping_kind(msg, info)
        if thread_ts and not msg.get("broadcast") and kind == "channel":
            kind = None  # a reply in a thread you don't follow is not channel activity
        self._publish_unread(cid, ping=msg if kind else None, kind=kind)
        if msg.get("permalinks"):
            self._spawn(self._quote_live(msg))
        if ts_key(msg["id"]) % 50 == 0:
            self.store.prune(cid)

    def _bump_thread_root(self, cid: str, thread_ts: str, reply: dict) -> None:
        root = self.store.get(cid, thread_ts)
        if root is None:
            return
        th = dict(root.get("thread") or {"ts": thread_ts, "replies": 0, "latest": "", "following": False,
                                          "unread": False, "users": []})
        th["replies"] = int(th.get("replies") or 0) + 1
        th["latest"] = ts_max(th.get("latest"), reply["id"]) or reply["id"]
        if reply.get("mine"):
            th["following"] = True
        elif th.get("following"):
            th["unread"] = True
        users = list(th.get("users") or [])
        if reply["author"]["id"] and reply["author"]["id"] not in users:
            users = (users + [reply["author"]["id"]])[-5:]
        th["users"] = users
        root["thread"] = th
        self.ingest_edit(root)

    def ingest_edit(self, msg: dict) -> None:
        old = self.store.get(msg["channel"], msg["id"])
        if old is not None:
            # An edit event from Slack carries no thread/quote state we computed: keep ours.
            for k in ("thread", "quote"):
                if msg.get(k) is None and old.get(k) is not None:
                    msg[k] = old[k]
        self.store.put(msg)
        self.hub.publish("edit", channel=msg["channel"], message=msg)
        if msg.get("thread_ts"):
            self.hub.publish("thread", channel=msg["channel"], ts=msg["thread_ts"], message=msg, edit=True)

    def ingest_delete(self, channel_id: str, ts: str) -> None:
        old = self.store.get(channel_id, ts)
        self.store.mark_deleted(channel_id, ts)
        self.hub.publish("del", channel=channel_id, id=ts)
        if old and old.get("thread_ts"):
            self.hub.publish("thread", channel=channel_id, ts=old["thread_ts"], deleted=ts)
        self._publish_unread(channel_id)

    def ingest_reaction(self, channel_id: str, ts: str, name: str, delta: int, mine: bool) -> None:
        msg = self.store.get(channel_id, ts)
        if msg is None or not EMOJI_NAME_RE.match(name or ""):
            return
        msg["reactions"] = apply_reaction(msg.get("reactions"), name, delta, mine)
        self.ingest_edit(msg)

    def ingest_typing(self, channel_id: str, user_id: str, name: str) -> None:
        if user_id == (self.backend.me() or {}).get("id"):
            return
        self.hub.publish("typing", channel=channel_id, user=name, user_id=user_id)

    def ingest_presence(self, user_id: str, presence: str) -> None:
        me = (self.backend.me() or {}).get("id")
        if user_id == me:
            self.hub.publish("presence", status=presence)
        self.hub.publish("presence", user=user_id, presence=presence)

    def ingest_dnd(self, state: dict) -> None:
        self.hub.publish("dnd", **state)

    def ingest_emoji(self, name: str, removed: bool = False) -> None:
        self.hub.publish("emoji", name=name, removed=removed)

    def sections_changed(self) -> None:
        self.hub.publish("sections")

    def tree_changed(self) -> None:
        """Channels were added, removed, renamed: the phone should re-bootstrap."""
        self.hub.publish("tree")

    # ------------------------------------------------------------------ unread
    def unread_state(self, channel_id: str, info: dict | None = None) -> dict:  # NOSONAR
        """Merge Slack's counts (info: unread/mentions/confidence/last_read/latest from
        unread.merge_unread) with what the cache knows."""
        info = info if info is not None else (self.backend.channel_info(channel_id) or {})
        slack_read = info.get("last_read")
        latest = ts_max(info.get("latest"), self.store.newest_ts(channel_id))
        last_read = self.store.last_read(channel_id)
        if slack_read and (last_read is None or ts_cmp(slack_read, last_read) > 0):
            self.store.set_last_read(channel_id, slack_read)   # read on another device: follow it
            last_read = slack_read
        if last_read is None:
            last_read = latest or "0"
            self.store.set_last_read(channel_id, last_read)
        cached, cached_mentions = self.store.counts_since(channel_id, last_read)
        same_window = not slack_read or slack_read == last_read
        slack_unread = int(info.get("unread") or 0) if same_window else 0
        slack_mentions = int(info.get("mentions") or 0) if same_window else 0
        unread = max(cached, slack_unread)
        has = unread > 0 or (latest is not None and ts_cmp(latest, last_read) > 0)
        if has and unread == 0:
            unread = 1
        return {
            "unread": unread,
            "mentions": max(cached_mentions, slack_mentions),
            "has_unread": has,
            "last_read": last_read,
            "confidence": info.get("confidence") or ("exact" if cached >= slack_unread else "derived"),
        }

    def _publish_unread(self, channel_id: str, ping: dict | None = None, kind: str | None = None) -> None:
        info = self.backend.channel_info(channel_id) or {}
        state = self.unread_state(channel_id, info)
        fields = {"channel": channel_id, "guild": info.get("guild"), **state}
        if ping and kind:
            fields["ping"] = {
                "author": ping["author"]["name"],
                "text": snippet(ping["text"], 80),
                "channel_name": where(info) if info.get("name") else "",
                "id": ping["id"],
                "thread_ts": ping.get("thread_ts") or "",
                "kind": kind,
            }
        self.hub.publish("unread", **fields)

    def counts_changed(self, channel_id: str) -> None:
        """The backend merged new Slack counts for this conversation."""
        self._publish_unread(channel_id)

    def mark_read(self, channel_id: str, ts: str | None) -> dict:
        info = self._info(channel_id)
        if ts is None:
            ts = ts_max(info.get("latest"), self.store.newest_ts(channel_id))
        if ts:
            self.store.set_last_read(channel_id, ts)
            self._spawn(self.backend.ack(channel_id, ts))   # your other devices stop showing it
        self._publish_unread(channel_id)
        return self.unread_state(channel_id)

    async def unread_from(self, channel_id: str, ts: str) -> dict:
        """Long-press "Mark unread from here": the marker goes just before the message."""
        self._info(channel_id)
        check_ts(ts)
        marker = ts_before(ts)
        self.store.set_last_read(channel_id, marker, force=True)
        await self.backend.ack(channel_id, marker)
        info = dict(self.backend.channel_info(channel_id) or {})
        info["last_read"] = marker
        info["unread"] = max(1, int(info.get("unread") or 0))
        state = self.unread_state(channel_id, info)
        self.hub.publish("unread", channel=channel_id, guild=info.get("guild"), **state)
        return state

    # ------------------------------------------------------------------ queries (pull)
    def _channel_row(self, c: dict) -> dict:
        st = self.unread_state(c["id"], c)
        hidden = {"unread", "mentions", "confidence"}
        return {**{k: v for k, v in c.items() if k not in hidden}, **st}

    def channel_list(self, guild_id: str) -> list[dict]:
        return [self._channel_row(c) for c in self.backend.channels(guild_id)]

    def guild_list(self) -> list[dict]:
        out = []
        for g in self.backend.guilds():
            rows = self.channel_list(g["id"])
            out.append({
                **g,
                "unread": sum(r["unread"] for r in rows if not r.get("muted")),
                "mentions": sum(r["mentions"] for r in rows),
                "has_unread": any(r["has_unread"] and not r.get("muted") for r in rows),
            })
        return out

    def bootstrap(self) -> dict:
        guilds = []
        for g in self.backend.guilds():
            rows = self.channel_list(g["id"])
            guilds.append({
                **g,
                "unread": sum(r["unread"] for r in rows if not r.get("muted")),
                "mentions": sum(r["mentions"] for r in rows),
                "has_unread": any(r["has_unread"] and not r.get("muted") for r in rows),
                "channels": rows,
            })
        me = self.backend.me()
        return {
            "proto": 2,
            "epoch": self.hub.epoch,
            "seq": self.hub.seq,
            "ready": self.backend.ready,
            "signed_in": self.account is None or self.account.signed_in,
            "me": me,
            "team": self.backend.team(),
            "presence": me.get("status", "active"),
            "dnd": self.backend.dnd_state(),
            "sections": self.backend.sections(),
            "top_emoji": self.backend.top_emoji(),
            "dm_guild": DM_GUILD,
            "guilds": guilds,
        }

    # why: a parser/loop whose branches mirror the Slack protocol; splitting it hides the flow
    async def messages(self, channel_id: str, after: str | None = None, before: str | None = None,  # NOSONAR
                       limit: int = 50) -> dict:
        self._info(channel_id)
        limit = max(1, min(100, limit))

        if channel_id not in self._synced:
            page = await self.backend.history(channel_id, limit=50)
            self.store.put_many(page)
            self._synced.add(channel_id)
            self._floor[channel_id] = "" if len(page) < 50 else page[0]["id"]

        floor = self._floor.get(channel_id, "")

        if before is not None:
            local = self.store.before(channel_id, before, limit)
            if len(local) == limit and (not floor or ts_cmp(local[0]["id"], floor) >= 0):
                return {"messages": await self._quoted(local), "more_before": True}
            page = await self.backend.history(channel_id, limit=limit, before=before)
            self.store.put_many(page)
            if floor and ts_cmp(before, floor) >= 0:
                self._floor[channel_id] = "" if len(page) < limit else page[0]["id"]
            return {"messages": await self._quoted(page), "more_before": len(page) == limit}

        if after is not None:
            if floor and ts_cmp(after, floor) < 0:
                # The phone is further behind than our gap-free cache: give it the latest page.
                return {"messages": await self._quoted(self.store.latest(channel_id, limit)), "gap": True}
            newer = self.store.after(channel_id, after, limit + 1)
            if len(newer) > limit:
                return {"messages": await self._quoted(self.store.latest(channel_id, limit)), "gap": True}
            return {"messages": await self._quoted(newer)}

        latest = self.store.latest(channel_id, limit)
        more = len(latest) == limit or (floor != "" and (not latest or ts_cmp(latest[0]["id"], floor) >= 0))
        return {"messages": await self._quoted(latest), "more_before": more,
                "last_read": self.store.last_read(channel_id) or ""}

    async def around(self, channel_id: str, ts: str, limit: int = 40) -> dict:
        """A window of history around one message (a search hit, an activity item, a
        permalink): `latest=ts inclusive` plus what follows."""
        self._info(channel_id)
        check_ts(ts)
        half = max(5, limit // 2)
        older = await self.backend.history(channel_id, limit=half, before=ts_after(ts))
        newer = await self.backend.history(channel_id, limit=half, after=ts)
        seen = set()
        page = []
        for m in older + newer:
            if m["id"] not in seen:
                seen.add(m["id"])
                page.append(m)
        page.sort(key=lambda m: ts_key(m["id"]))
        self.store.put_many(page)
        return {"messages": await self._quoted(page), "more_before": len(older) >= half,
                "more_after": len(newer) >= half, "focus": ts}

    async def thread(self, channel_id: str, thread_ts: str, cursor: str | None = None) -> dict:
        info = self._info(channel_id)
        check_ts(thread_ts, "ts")
        page = await self.backend.replies(channel_id, thread_ts, cursor)
        msgs = page.get("messages") or []
        self.store.put_many(msgs)
        root = next((m for m in msgs if m["id"] == thread_ts), None) or self.store.get(channel_id, thread_ts)
        replies = [m for m in msgs if m["id"] != thread_ts]
        return {
            "channel": channel_id,
            "ts": thread_ts,
            "where": where(info),
            "root": (await self._quoted([root]))[0] if root else None,
            "messages": await self._quoted(replies),
            "more": bool(page.get("cursor")),
            "cursor": page.get("cursor") or "",
            "following": self.backend.following(channel_id, thread_ts),
        }

    # ------------------------------------------------------------------ permalink quotes
    def _quote_cached(self, url: str) -> tuple[bool, dict | None]:
        hit = self._quotes.get(url)
        if hit and time.monotonic() - hit[0] < QUOTE_TTL:
            return True, hit[1]
        return False, None

    async def resolve_permalink(self, url: str) -> dict | None:
        from .render import find_permalinks

        known, q = self._quote_cached(url)
        if known:
            return q
        links = find_permalinks(url)
        q = None
        if links:
            p = links[0]
            info = self.backend.channel_info(p["channel"])
            if info is not None:
                try:
                    found = await self.backend.lookup(p["channel"], p["ts"], p["thread_ts"])
                except BackendError:
                    found = None
                if found:
                    q = quote_of(found, where(info))
                    if p["thread_ts"]:
                        q["thread_ts"] = p["thread_ts"]
        now = time.monotonic()
        # keep the cache bounded: entries past their TTL are dead weight
        for u, (t, _) in list(self._quotes.items()):
            if now - t >= QUOTE_TTL:
                del self._quotes[u]
        self._quotes[url] = (now, q)
        return q

    async def _quoted(self, msgs: list[dict]) -> list[dict]:
        todo = {u for m in msgs for u in (m.get("permalinks") or [])[:1] if not self._quote_cached(u)[0]}
        if todo:
            try:
                await asyncio.wait_for(asyncio.gather(*(self.resolve_permalink(u) for u in todo),
                                                      return_exceptions=True), QUOTE_WAIT)
            except asyncio.TimeoutError:
                pass
        out = []
        for m in msgs:
            links = m.get("permalinks") or []
            if links and m.get("quote") is None:
                known, q = self._quote_cached(links[0])
                if known and q:
                    m = {**m, "quote": q}
            out.append(m)
        return out

    async def _quote_live(self, msg: dict) -> None:
        q = await self.resolve_permalink(msg["permalinks"][0])
        if q:
            cur = self.store.get(msg["channel"], msg["id"]) or msg
            self.ingest_edit({**cur, "quote": q})

    # ------------------------------------------------------------------ actions
    def _expand_mentions(self, channel_id: str, content: str) -> str:
        """'@Aino' typed on the phone becomes a real <@U…> mention for authors seen recently.
        @here/@channel/@everyone are never sent from the phone (broadcast pings are blocked,
        as in Symbiscord): they are escaped so Slack shows them as plain text."""
        content = re.sub(r"(?<![\w<])@(here|channel|everyone)\b", "@​\\1", content)
        authors = self.store.recent_authors(channel_id)
        # Names with spaces first ("@Aino Virtanen", as the phone's autocomplete inserts them),
        # longest first so "@Aino Virtanen" wins over a person called "Aino".
        for name in sorted((n for n in authors if " " in n), key=len, reverse=True):
            content = re.sub(r"(?<![\w<])@" + re.escape(name) + r"(?![\w])",
                             "<@" + authors[name] + ">", content, flags=re.IGNORECASE)

        def sub(m: re.Match) -> str:
            uid = authors.get(m.group(1).lower())
            return "<@" + uid + ">" if uid else m.group(0)

        if authors:
            content = re.sub(r"(?<![\w<])@([^\s@<>:,.!?]+)", sub, content)

        # "#general" becomes a channel link when such a channel exists ("#42" stays text).
        names = {}
        for g in self.backend.guilds():
            for c in self.backend.channels(g["id"]):
                if c.get("kind") in ("text", "private") and c.get("name"):
                    names.setdefault(c["name"].lower(), c["id"])

        def chan(m: re.Match) -> str:
            cid = names.get(m.group(1).lower())
            return "<#" + cid + ">" if cid else m.group(0)

        if names:
            content = re.sub(r"(?<![\w<&#])#([a-z0-9_\-]+)", chan, content, flags=re.IGNORECASE)
        return content

    @staticmethod
    def _escape(content: str) -> str:
        """Phone text is plain text for Slack: only &, < and > need escaping (mrkdwn like
        *bold* stays mrkdwn, as in Slack's own clients)."""
        return content.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def _prepare(self, channel_id: str, content: str, allow_empty: bool = False) -> str:
        content = (content or "").strip()
        if not content and not allow_empty:
            raise BackendError(400, "empty_message")
        if len(content) > MAX_CONTENT:
            raise BackendError(400, "too_long", "max " + str(MAX_CONTENT) + " characters")
        return self._expand_mentions(channel_id, self._escape(content))

    async def send(self, channel_id: str, content: str, nonce: str | None, thread_ts: str | None = None,
                   broadcast: bool = False) -> dict:
        self._info(channel_id)
        if thread_ts:
            check_ts(thread_ts, "thread_ts")
        text = self._prepare(channel_id, content)
        msg = await self._once(nonce, lambda: self.backend.send(channel_id, text, nonce, thread_ts or None,
                                                                bool(broadcast and thread_ts)))
        return msg

    async def send_photo(self, channel_id: str, content: str, nonce: str | None, thread_ts: str | None,
                         data: bytes) -> dict:
        self._info(channel_id)
        if thread_ts:
            check_ts(thread_ts, "thread_ts")
        text = self._prepare(channel_id, content, allow_empty=True)
        try:
            photo = await asyncio.to_thread(clean_photo, data)
        except ValueError as e:
            raise BackendError(400, "bad_photo", str(e))
        return await self._once(nonce, lambda: self.backend.send_photo(
            channel_id, text, nonce, thread_ts or None, photo, "photo.jpg"))

    async def _once(self, nonce: str | None, post) -> dict:
        """Run `post()` once per nonce: a retry of a send already performed (or in flight)
        gets the same answer instead of a second message. Rate limited."""
        now = time.monotonic()
        for k in [k for k, (t, _) in self._sends.items() if now - t > NONCE_TTL]:
            del self._sends[k]
        if nonce and nonce in self._sends:
            return await asyncio.shield(self._sends[nonce][1])

        wait = self.bucket.take()
        if wait:
            raise RateLimited(wait)

        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        if nonce:
            self._sends[nonce] = (now, fut)
        try:
            msg = await post()
        except Exception as e:
            self._sends.pop(nonce or "", None)  # failed: allow a genuine retry
            fut.set_exception(e)
            fut.exception()
            raise
        if nonce:
            msg = {**msg, "nonce": nonce}
        fut.set_result(msg)
        return msg

    def _own_message(self, channel_id: str, ts: str) -> dict:
        self._info(channel_id)
        check_ts(ts, "message")
        msg = self.store.get(channel_id, ts)
        if msg is None:
            raise BackendError(404, "unknown_message")
        if not msg.get("mine"):
            raise BackendError(403, "not_yours", "you can only change your own messages")
        return msg

    async def edit(self, channel_id: str, ts: str, content: str) -> dict:
        old = self._own_message(channel_id, ts)
        text = self._prepare(channel_id, content)
        wait = self.bucket.take()
        if wait:
            raise RateLimited(wait)
        msg = await self.backend.edit(channel_id, ts, text)
        for k in ("thread", "quote", "reactions", "files", "attachments"):
            if not msg.get(k) and old.get(k):
                msg[k] = old[k]
        self.ingest_edit(msg)
        return msg

    async def delete(self, channel_id: str, ts: str) -> None:
        self._own_message(channel_id, ts)
        # A delete is a mutation like an edit: it shares the send budget.
        wait = self.bucket.take()
        if wait:
            raise RateLimited(wait)
        await self.backend.delete(channel_id, ts)
        self.ingest_delete(channel_id, ts)

    async def react(self, channel_id: str, ts: str, name: str, on: bool) -> None:
        name = (name or "").strip(":")
        if not EMOJI_NAME_RE.match(name):
            raise BackendError(400, "bad_emoji")
        self._info(channel_id)
        check_ts(ts, "message")
        wait = self.bucket.take()
        if wait:
            raise RateLimited(wait)
        await self.backend.react(channel_id, ts, name, on)
        # Optimistic: the gateway echo is recognised as already applied (render.apply_reaction).
        self.ingest_reaction(channel_id, ts, name, 1 if on else -1, True)

    async def set_status(self, status: str) -> str:
        if status not in STATUSES:
            raise BackendError(400, "bad_status", "one of " + ", ".join(STATUSES))
        await self.backend.set_presence(status)
        self.hub.publish("presence", status=status)
        return status

    async def typing(self, channel_id: str) -> None:
        self._info(channel_id)
        # Typing indicators are rate-sensitive on Slack too: they share the send
        # budget (the phone already pings at most once per 8 s while composing).
        wait = self.bucket.take()
        if wait:
            raise RateLimited(wait)
        await self.backend.typing(channel_id)

    async def pins(self, channel_id: str) -> dict:
        self._info(channel_id)
        return {"channel": channel_id, "messages": await self.backend.pins(channel_id)}

    async def close_dm(self, channel_id: str) -> None:
        info = self._info(channel_id)
        if info.get("kind") not in ("dm", "group"):
            raise BackendError(400, "not_a_dm", "only DMs and group DMs can be hidden")
        await self.backend.close_dm(channel_id)
        self.tree_changed()

    async def set_muted(self, channel_id: str, muted: bool) -> None:
        self._info(channel_id)
        # A mute is written back to Slack: same send bucket as the discord app's mute.
        wait = self.bucket.take()
        if wait:
            raise RateLimited(wait)
        await self.backend.set_muted(channel_id, muted)
        self.tree_changed()

    # ------------------------------------------------------------------ threads inbox
    async def threads(self, cursor: str | None) -> dict:
        return await self.backend.threads(cursor)

    async def thread_read(self, channel_id: str, thread_ts: str, ts: str | None) -> None:
        self._info(channel_id)
        check_ts(thread_ts, "thread_ts")
        await self.backend.thread_mark(channel_id, thread_ts, check_ts(ts) if ts else thread_ts)
        root = self.store.get(channel_id, thread_ts)
        if root and root.get("thread") and root["thread"].get("unread"):
            root["thread"] = {**root["thread"], "unread": False}
            self.ingest_edit(root)

    async def thread_follow(self, channel_id: str, thread_ts: str, on: bool) -> None:
        self._info(channel_id)
        check_ts(thread_ts, "thread_ts")
        await self.backend.thread_follow(channel_id, thread_ts, on)
        root = self.store.get(channel_id, thread_ts)
        if root and root.get("thread"):
            root["thread"] = {**root["thread"], "following": on, "unread": root["thread"].get("unread") and on}
            self.ingest_edit(root)

    # ------------------------------------------------------------------ activity, search
    async def activity(self, cursor: str | None, view: str | None) -> dict:
        page = await self.backend.activity(cursor, view)
        items = []
        for it in page.get("items") or []:
            info = self.backend.channel_info(it.get("channel") or "")
            if info is None and it.get("channel"):
                continue  # a conversation this relay doesn't show
            it = dict(it)
            it["where"] = where(info) if info else ""
            items.append(it)
        return {"items": items, "more": bool(page.get("cursor")), "next": page.get("cursor") or "",
                "badges": page.get("badges") or {}}

    async def activity_views(self) -> list[dict]:
        return await self.backend.activity_views()

    async def activity_mark(self, entries: list[dict], read: bool) -> None:
        clean = []
        for e in entries[:50]:
            if not isinstance(e, dict):
                continue
            key, typ, feed_ts = str(e.get("key") or ""), str(e.get("type") or ""), str(e.get("feed_ts") or "")
            if not key or not typ or not TS_RE.match(feed_ts):
                raise BackendError(400, "bad_param", "entries")
            clean.append({"key": key[:200], "type": typ[:64], "feed_ts": feed_ts})
        if not clean:
            raise BackendError(400, "missing_param", "entries")
        await self.backend.activity_mark(clean, read)

    async def search(self, query: str, module: str, sort: str, cursor: str | None) -> dict:
        query = (query or "").strip()
        if not query:
            raise BackendError(400, "missing_param", "q")
        if module not in ("messages", "people", "channels", "files"):
            raise BackendError(400, "bad_param", "module")
        if sort not in ("score", "timestamp"):
            raise BackendError(400, "bad_param", "sort")
        wait = self.search_bucket.take()
        if wait:
            raise RateLimited(wait)
        page = await self.backend.search(query[:200], module, sort, cursor)
        items = []
        for it in page.get("items") or []:
            if it.get("channel"):
                info = self.backend.channel_info(it["channel"])
                if info is not None:
                    it = {**it, "where": where(info)}
                elif module == "messages":
                    it = {**it, "where": it.get("where") or "", "openable": False}
            items.append(it)
        return {"module": module, "items": items, "more": bool(page.get("cursor")), "next": page.get("cursor") or ""}

    # ------------------------------------------------------------------ dnd
    def dnd(self) -> dict:
        return self.backend.dnd_state()

    async def set_dnd(self, minutes: int | None) -> dict:
        if minutes is not None and not (1 <= minutes <= 24 * 60):
            raise BackendError(400, "bad_param", "minutes")
        state = await self.backend.set_dnd(minutes)
        self.ingest_dnd(state)
        return state


def ts_after(ts: str) -> str:
    """The ts one microsecond later (to make `latest` inclusive of `ts` itself)."""
    k = ts_key(ts) + 1000
    return "%d.%06d" % (k // 1_000_000_000, (k % 1_000_000_000) // 1000)

