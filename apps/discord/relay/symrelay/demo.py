"""A fake Discord, so the phone UI can be built and tested with no bot token.

`python -m symrelay --demo` serves two small servers where a few friendly
fake users chat, type, @mention you and react to what you send.
"""

from __future__ import annotations

import asyncio
import itertools
import random
import time

from .core import BackendError, MentionsPage, Relay
from .highlight import HighlightInput
from .render import (Resolvers, apply_reaction, avatar_path, editable, emoji_view, forwarded_html, poll_view,
                     reaction, sticker_view, to_html, to_text)

DISCORD_EPOCH_MS = 1420070400000
ME_ID = 900000000000000001

USERS = {
    910000000000000001: ("Aino", "#f47fff"),
    910000000000000002: ("Ville", "#57f287"),
    910000000000000003: ("Kaisa", None),
    910000000000000004: ("Petteri", "#fee75c"),
}
DM_GUILD = 0
GUILDS = [
    # Direct messages, shown to the phone as one pseudo-server like the real bridge does.
    (DM_GUILD, "Direct Messages", [
        (940000000000000001, "Aino", None),
        (940000000000000002, "Ville", None),
    ]),
    (920000000000000001, "Nokia Nostalgia", [
        (930000000000000001, "general", "Text"),
        (930000000000000002, "symbian-dev", "Text"),
        (930000000000000003, "n8-photos", "Media"),
        (930000000000000015, "releases", "Forum"),   # forum channel (type 15)
    ]),
    (920000000000000002, "Night Owls", [
        (930000000000000011, "lounge", None),
        (930000000000000012, "music", None),
    ]),
]
LINES = [
    "anyone still daily-driving an N8? :)",
    "the **Belle** refresh honestly aged well",
    "just flashed Delight again, `InstallServer` is a lifesaver",
    "that AMOLED in a dark room though \U0001f60d",
    "who wants to see my 12MP xenon shots",
    "_carl zeiss_ supremacy",
    "pushing a fix for the QML listview tonight",
    "brb, charging",
    "lol",
    "check https://example.org/nokia-archive",
    "> 2011 called\nand it wants its phone back. no wait, I want it back",
    "ok but ||the E7 keyboard|| tho",
]
REPLIES = ["nice", "haha same", "agreed", "wait really?", "\U0001f44d", "on it", "sending from a Symbian phone?? legend"]


_last_snowflake = 0


def snowflake(ts: float | None = None) -> int:
    """Discord-shaped id. Like real snowflakes, ids made for "now" only ever grow
    (Discord's low bits hold an increment, not noise); unread counts depend on it."""
    global _last_snowflake
    ms = int((ts if ts is not None else time.time()) * 1000)
    sf = ((ms - DISCORD_EPOCH_MS) << 22) | random.randint(0, (1 << 12) - 1)
    if ts is None:
        sf = max(sf, _last_snowflake + 1)
        _last_snowflake = sf
    return sf


class DemoBackend:
    demo_mode = True  # /media draws placeholders for emoji CDN urls instead of fetching them
    gateway_connected = False  # no gateway in demo mode (D9 /health)

    def __init__(self, autoplay: bool = True, seed: int | None = None):
        self.ready = False
        self.autoplay = autoplay
        self.rng = random.Random(seed)
        self.relay: Relay | None = None
        self._task: asyncio.Task | None = None
        self._bg: set[asyncio.Task] = set()   # strong refs for fire-and-forget tasks
        self._channels = {
            cid: {"id": str(cid), "name": name, "category": cat, "position": i, "topic": "",
                  "guild": str(gid), "last_message_id": None, "kind": "dm" if gid == DM_GUILD else "text",
                  **({"icon": avatar_path(name, 40)} if gid == DM_GUILD else {})}
            for gid, _, chans in GUILDS
            for i, (cid, name, cat) in enumerate(chans)
        }
        self._base_channels = set(self._channels)  # GUILDS channels only; threads get added later
        self._history: dict[int, list[dict]] = {cid: [] for cid in self._channels}
        self._status = "online"
        self._pinned: dict[int, list[int]] = {}
        self._seed_history()  # also sets self._pinned (curated messages)

    # Threads of #general and posts of the #releases forum, for the thread/forum scenarios.
    THREADS = [
        # (thread id, parent, name, archived, locked, message_count, member_count, tags)
        (935000000000000001, 930000000000000001, "N8 firmware leak discussion", False, False, 12, 5, []),
        (935000000000000002, 930000000000000001, "old Belle vs Anna", True, False, 34, 9, []),
        (935000000000000010, 930000000000000015, "Belle FP2 is out", False, False, 8, 4, ["960000000000000001"]),
        (935000000000000011, 930000000000000015, "Anna update bricked my N8", False, False, 21, 7, ["960000000000000002"]),
        (935000000000000012, 930000000000000015, "Post your N8 homescreens", False, True, 56, 18, ["960000000000000001", "960000000000000003"]),
    ]
    FORUM_TAGS = [  # available_tags of the #releases forum
        {"id": "960000000000000001", "name": "announcement"},
        {"id": "960000000000000002", "name": "bug"},
        {"id": "960000000000000003", "name": "showcase"},
    ]

    def _seed_threads(self) -> None:
        now = time.time()
        for tid, parent, name, archived, locked, mcount, memcount, tags in self.THREADS:
            is_post = parent == 930000000000000015
            self._channels[tid] = {
                "id": str(tid), "name": name, "kind": "forum_post" if is_post else "thread",
                "parent": str(parent), "category": None, "position": 0, "topic": "",
                "guild": str(self._channels[parent]["guild"]),
                "last_message_id": None, "archived": archived, "locked": locked,
                "replies": mcount, "members": memcount, "tags": tags,
            }
            self._history[tid] = []
            t = now - 1800
            for _ in range(mcount):
                t += 60
                self._history[tid].append(self._make(tid, self._author_for(parent, seeding=True),
                                                     self.rng.choice(LINES), ts=t))
            self._channels[tid]["last_message_id"] = int(self._history[tid][-1]["id"]) if mcount else None
        # the forum channel itself
        forum = self._channels[930000000000000015]
        forum["kind"] = "forum"
        forum["tags"] = self.FORUM_TAGS

    async def create_thread(self, channel_id: int, message_id: int, name: str) -> dict:
        return self._new_thread(channel_id, name, None, [])

    async def create_post(self, channel_id: int, name: str, content: str, tag: str | None) -> dict:
        if tag and tag not in [t["id"] for t in self._channels[channel_id].get("tags", [])]:
            raise BackendError(400, "unknown_tag", "that tag is gone: refresh the forum")
        return self._new_thread(channel_id, name, content, [tag] if tag else [])

    def _new_thread(self, parent: int, name: str, content: str | None, tags: list[str]) -> dict:
        tid = int(snowflake(time.time()))
        post = self._channels[parent]["kind"] == "forum"
        self._channels[tid] = {
            "id": str(tid), "name": name, "kind": "forum_post" if post else "thread", "parent": str(parent),
            "category": None, "position": 0, "topic": "", "guild": str(self._channels[parent]["guild"]),
            "last_message_id": None, "archived": False, "locked": False,
        }
        self._history[tid] = []
        if content is not None:
            self._post(tid, self._make(tid, ME_ID, content))
        count = len(self._history[tid])
        self.THREADS = [*self.THREADS, (tid, parent, name, False, False, count, 1, tags)]   # this run's copy
        return next(r for r in self._thread_raws(parent=parent) if r["id"] == str(tid))

    def _thread_raws(self, parent: int | None = None, archived: bool = False,
                     posts: bool = True) -> list[dict]:
        """Raw Discord thread channel dicts (core applies render.thread_view itself)."""
        rows = []
        for tid, par, name, arch, locked, mcount, memcount, tags in self.THREADS:
            is_post = par == 930000000000000015
            if parent is not None and par != parent:
                continue
            if parent is None and is_post and not posts:
                continue  # guild-wide listing: active threads only, never forum posts
            if archived and not arch:
                continue
            if not archived and arch:
                continue  # /threads/active lists only non-archived threads
            c = self._channels[tid]
            rows.append({"id": str(tid), "name": name, "type": 11, "parent_id": par,
                         "guild_id": int(c["guild"]), "message_count": mcount, "member_count": memcount,
                         "last_message_id": str(c["last_message_id"]) if c["last_message_id"] else None,
                         "applied_tags": tags,
                         "thread_metadata": {"archived": arch, "locked": locked,
                                             "archive_timestamp": "2026-12-01T00:00:00+00:00",
                                             "auto_archive_duration": 10080}})
        rows.sort(key=lambda r: int(r["last_message_id"] or 0), reverse=True)
        return rows

    async def attachment(self, channel_id: int, message_id: int, idx: int) -> dict:
        """Demo: the curated PDF's bytes are generated (there is no real CDN here)."""
        msg = next((m for m in self._history.get(channel_id, []) if m["id"] == str(message_id)), None)
        if msg is None:
            raise BackendError(404, "unknown_message")
        atts = msg.get("attachments") or []
        if idx < 0 or idx >= len(atts):
            raise BackendError(404, "unknown_attachment")
        a = atts[idx]
        content = None
        if a.get("name", "").endswith(".pdf"):
            content = b"%PDF-1.4\ndemo attachment: " + a["name"].encode() + b"\n%%EOF\n"
        return {"url": a.get("url"), "name": a.get("name"), "size": a.get("size") or 0,
                "content_type": "application/pdf" if content else "application/octet-stream",
                "content": content}

    async def guild_threads(self, guild_id: int) -> list[dict]:
        # channel-list rows: active threads only, never forum posts or archived ones
        if str(guild_id) != "920000000000000001":
            return []
        return [r for r in self._thread_raws(posts=False) if not r["thread_metadata"]["archived"]]

    async def channel_threads(self, channel_id: int, archived: bool) -> list[dict]:
        if channel_id not in self._channels:
            raise BackendError(404, "unknown_channel")
        return self._thread_raws(parent=channel_id, archived=archived)

    async def forum_posts(self, channel_id: int, sort: int, tag: str | None, cursor: int) -> dict:
        if channel_id != 930000000000000015:
            raise BackendError(404, "unknown_channel")
        rows = [r for r in self._thread_raws(parent=channel_id)
                if tag is None or str(tag) in [str(t) for t in r["applied_tags"]]]
        if sort:
            rows.sort(key=lambda r: int(r["id"]), reverse=True)
        page = rows[max(0, cursor):max(0, cursor) + 25]
        more = max(0, cursor) + 25 < len(rows)
        return {"tags": [{"id": t["id"], "name": t["name"]} for t in self.FORUM_TAGS],
                "threads": page, "more": more, "next": (max(0, cursor) + 25) if more else None}

    # ---------------------------------------------------------------- rendering
    def _resolvers(self) -> Resolvers:
        return Resolvers(
            user=lambda i: "you" if i == ME_ID else (USERS.get(i) or (None,))[0],
            channel=lambda i: (self._channels.get(i) or {}).get("name"),
        )

    def _make(self, cid: int, author_id: int, raw: str, ts: float | None = None,
              nonce: str | None = None, reply_to: int | None = None, extra: dict | None = None) -> dict:
        r = self._resolvers()
        mine = author_id == ME_ID
        name, color = ("you", None) if mine else USERS[author_id]
        mid = snowflake(ts)
        text = to_text(raw, r)
        reply = None
        if reply_to:
            ref = next((m for m in self._history[cid] if m["id"] == str(reply_to)), None)
            if ref:
                reply = {"id": ref["id"], "author": ref["author"]["name"], "text": ref["text"][:80]}
        mentioned = {ME_ID} if "<@" + str(ME_ID) + ">" in raw else set()
        guild_id = int(self._channels[cid]["guild"])
        highlight = False
        if self.relay is not None:
            highlight = self.relay.is_highlight(HighlightInput(
                text=text, author_id=author_id, mentioned_user_ids=mentioned, mentioned_role_ids=set(),
                mentions_everyone="@everyone" in raw, reply_to_mine=self.relay.replies_to_mine(reply_to),
                is_mine=mine), guild_id or None) or (guild_id == DM_GUILD and not mine)
        msg = {
            "id": str(mid), "channel": str(cid), "guild": str(guild_id),
            "author": {"id": str(author_id), "name": name, "avatar": avatar_path(name), "color": color, "bot": False},
            "text": text, "html": to_html(raw, r), "ts": int((ts or time.time())), "edited": False,
            "mine": mine, "highlight": highlight, "nonce": nonce, "reply": reply,
            "attachments": [], "embeds": [], "reactions": [], "emojis": emoji_view(raw),
            **({"raw": editable(raw)} if mine else {}),
        }
        if extra:
            msg.update(extra)
        return msg

    def _author_for(self, cid: int, seeding: bool = False) -> int:
        """Anyone in a server channel; in a DM only the other person (or you, in history)."""
        if self._channels[cid]["guild"] != str(DM_GUILD):
            return self.rng.choice(list(USERS))
        partner = next(u for u, (n, _) in USERS.items() if n == self._channels[cid]["name"])
        return self.rng.choice([partner, ME_ID]) if seeding else partner

    def _seed_history(self) -> None:
        import os

        now = time.time()
        long = os.environ.get("SYMRELAY_DEMO_LONG", "") not in ("", "0")
        for cid in self._channels:
            t = now - 3600 * 3
            count = 200 if (long and cid == 930000000000000001) else self.rng.randint(25, 70)
            for _ in range(count):
                t = min(t + self.rng.randint(20, 240), now - 120)  # leave the newest ids to the curated set
                author = self._author_for(cid, seeding=True)
                msg = self._make(cid, author, self.rng.choice(LINES), ts=t)
                self._history[cid].append(msg)
            self._channels[cid]["last_message_id"] = int(self._history[cid][-1]["id"])
        # Leave one channel empty to exercise the "say hi" state.
        self._history[930000000000000012] = []
        self._channels[930000000000000012]["last_message_id"] = None
        self._seed_curated()
        self._seed_threads()

    def _seed_curated(self) -> None:
        """A few fixed messages so UI scenarios have every shape to render: an embed,
        a PDF attachment, an edited message, a GIF, a voice message, a reply, a custom-emoji
        reaction and a mention."""
        general = 930000000000000001
        now = time.time()
        base = now - 600
        aino, ville, kaisa, petteri = (910000000000000001, 910000000000000002,
                                      910000000000000003, 910000000000000004)
        msgs = [
            self._make(general, aino, "have you seen the new Nokia N8 firmware leak?", ts=base),
            self._make(general, ville, "yes yes, link: https://example.org/n8-firmware", ts=base + 10,
                       extra={"embeds": [{"title": "N8 firmware leak", "text": "Mirror of the Belle FP2 drop, with notes.",
                                          "color": "#5865f2",
                                          "thumbnail": {"proxy_url": "https://cdn.discordapp.com/embed/avatars/3.png",
                                                        "url": "https://cdn.discordapp.com/embed/avatars/3.png"}}]}),
            self._make(general, kaisa, "here is the full changelog", ts=base + 20,
                       extra={"attachments": [{"name": "changelog.pdf", "size": 241_000, "image": False,
                                               "w": None, "h": None, "thumb": None,
                                               "url": "https://cdn.discordapp.com/attachments/9/9/changelog.pdf"}]}),
            self._make(general, aino, "typo in section 3", ts=base + 30),
            self._make(general, aino, "fixed it, see section 3", ts=base + 40, extra={"edited": True}),
            self._make(general, petteri, "https://tenor.com/view/demo-cat-0", ts=base + 50,
                       extra={"gif": {"src": "/gif?s=200&u=https%3A%2F%2Fmedia.tenor.com%2Fdemo0abcdeAAAAC%2Fdemo-cat.gif",
                                      "thumb": "/media?s=240&u=https%3A%2F%2Fcdn.discordapp.com%2Fembed%2Favatars%2F0.png",
                                      "w": 220, "h": 160}}),
            self._make(general, ville, "", ts=base + 60,
                       extra={"voice": {"src": "/voice?u=https%3A%2F%2Fcdn.discordapp.com%2Fdemo%2Fvoice-message.ogg",
                                         "secs": 7, "wave": "5937153915937159357", "opus": True}}),
            self._make(general, kaisa, "good point, agreed", ts=base + 70, reply_to=None),
            self._make(general, aino, "hey <@" + str(ME_ID) + "> quick question", ts=base + 80),
            self._make(general, ville, "nice <:symbian:940000000000000001> <a:spin:940000000000000002> ship it",
                       ts=base + 82),
            self._make(general, ville,
                       "## Release checklist\n1. flash the image\n2. run the tests\n- signed build\n-# only on Fridays",
                       ts=base + 85),
            self._make(general, aino, "quick poll", ts=base + 90,
                       extra={"poll": {
                           "question": {"text": "Which build do we flash tonight?"},
                           "answers": [{"answer_id": 1, "poll_media": {"text": "Belle FP2"}},
                                       {"answer_id": 2, "poll_media": {"text": "Anna"}}],
                           "expiry": "2030-01-01T00:00:00.000000+00:00",
                           "allow_multiselect": False,
                           "results": {"answer_counts": [
                               {"id": 1, "count": 3, "me_voted": True},
                               {"id": 2, "count": 1, "me_voted": False}]}}}),
            self._make(general, kaisa, "", ts=base + 95,
                       extra={"sticker_items": [
                           {"id": "950000000000000010", "name": "nokia_happy", "format_type": 1},
                           {"id": "950000000000000011", "name": "nokia_lottie", "format_type": 3}]}),
        ]
        # a reply to the first message, and a custom-emoji reaction on it
        first = msgs[0]
        reply = self._make(general, kaisa, "what does it change?", ts=base + 65)
        # _make() looks the reply up in history, which doesn't hold `first` yet: set it directly.
        reply["reply"] = {"id": first["id"], "author": first["author"]["name"], "text": first["text"][:80]}
        msgs.append(reply)
        entry = reaction("nokia_tune", 950000000000000001, 2, False)
        if entry:
            msgs[0]["reactions"] = apply_reaction([], entry, 1, False)
            msgs[0]["reactions"] = apply_reaction(msgs[0]["reactions"], entry, 1, False)
        # Seeding runs before the relay exists, so _make() leaves highlight off; the
        # mention must be a ping for the Mentions inbox to have data.
        msgs[8]["highlight"] = True
        # The demo speaks the relay's wire format directly: poll/stickers go out as views.
        for m in msgs:
            if "poll" in m:
                m["poll"] = poll_view(m["poll"], self._resolvers())
            if "sticker_items" in m:
                m["stickers"] = sticker_view(m.pop("sticker_items"))
                for st in m["stickers"]:
                    # the demo has no real CDN: render a generated still instead of a 404
                    if st.get("thumb"):
                        st["thumb"] = avatar_path("sticker " + st["name"], 160)
        for m in msgs:
            self._history[general].append(m)
        self._channels[general]["last_message_id"] = int(msgs[-1]["id"])
        self._pinned = {general: [msgs[0]["id"], msgs[3]["id"]]}

    # ---------------------------------------------------------------- Backend API
    async def start(self, relay: Relay) -> None:
        self.relay = relay
        self.ready = True
        relay.set_ready(True)
        if self.autoplay:
            self._task = asyncio.create_task(self._chatter())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    def me(self) -> dict:
        return {"id": str(ME_ID), "name": "You (demo)", "avatar": avatar_path("Y"), "status": self._status}

    def guilds(self) -> list[dict]:
        return [{"id": str(gid), "name": name, "icon": avatar_path("@" if gid == DM_GUILD else name, 48)}
                for gid, name, _ in GUILDS]

    def channels(self, guild_id: int) -> list[dict]:
        return [dict(c) for cid, c in self._channels.items()
                if c["guild"] == str(guild_id) and cid in self._base_channels]

    def channel_info(self, channel_id: int) -> dict | None:
        c = self._channels.get(channel_id)
        return dict(c) if c else None

    async def channel_info_or_fetch(self, channel_id: int) -> dict | None:
        return self.channel_info(channel_id)

    def bot_role_ids(self, guild_id: int) -> set[int]:
        return set()

    async def search(self, query, channel_id, guild_id, author_id, has, offset):
        """Demo search (D6): substring match over the seeded history, rendered like the bridge."""
        q = query.lower()
        cids = [channel_id] if channel_id is not None else (
            [int(c["id"]) for c in self._channels.values()
             if c["guild"] == str(guild_id)] if guild_id is not None else list(self._channels))
        hits = []
        for cid in cids:
            for m in self._history.get(cid, []):
                if q in (m.get("text") or "").lower():
                    if author_id is None or int(m["author"]["id"]) == author_id:
                        hits.append(m)
        hits.sort(key=lambda m: int(m["id"]), reverse=True)
        total = len(hits)
        page = hits[max(0, offset):max(0, offset) + 25]
        nxt = max(0, offset) + len(page)
        return {"messages": page, "total": total, "next": nxt if nxt < total else None}

    async def user_profile(self, user_id, guild_id=None):
        """Demo profile (D6): canned card from USERS/GUILDS."""
        if user_id == ME_ID:
            name, color = "You", "#5865f2"
        elif user_id in USERS:
            name, color = USERS[user_id]
        else:
            raise BackendError(404, "unknown_user")
        roles = []
        if guild_id and str(guild_id) == "920000000000000001":
            roles = [{"id": "950000000000000001", "name": "regulars", "color": color or "#57f287"}]
        mutual = [{"id": str(gid), "name": gname}
                  for gid, gname, _ in GUILDS if gid != DM_GUILD][:10]
        return {
            "id": str(user_id), "name": name, "username": name.lower(),
            "avatar": avatar_path(name, 80),
            "bio": "demo account — " + ("the owner" if user_id == ME_ID else "a N8 enjoyer"),
            "bot": False, "status": "online" if user_id != ME_ID else self._status,
            "roles": roles, "mutual": mutual,
            "guild": str(guild_id) if guild_id else None,
        }

    async def open_dm(self, user_id):
        """Demo new-DM (D6): a DM channel already exists for every demo user; a new one
        is created for anyone else."""
        if user_id != ME_ID and user_id not in USERS:
            return None
        for _cid, c in self._channels.items():
            if c["guild"] == str(DM_GUILD) and c["name"] == (USERS.get(user_id, ("You",))[0]
                                                              if user_id != ME_ID else "You"):
                return dict(c)
        cid = snowflake()
        name = USERS[user_id][0] if user_id in USERS else "You"
        self._channels[cid] = {"id": str(cid), "name": name, "kind": "dm", "category": None,
                               "position": 0, "topic": "", "guild": str(DM_GUILD),
                               "last_message_id": None, "icon": avatar_path(name, 40)}
        self._history[cid] = []
        return dict(self._channels[cid])

    # D7: synced mutes. The demo starts with one muted guild + one muted channel, like an
    # account that muted something in the official app.
    _mutes = {"920000000000000002": {"muted": True, "until": None},
              "930000000000000003": {"muted": True, "until": None}}   # channel override in guild 1

    async def mutes(self, guild_ids):
        guilds, channels = {}, {}
        for gid in guild_ids:
            g = self._mutes.get(str(gid))
            if g and g.get("muted"):
                guilds[str(gid)] = {"muted": True, "until": g.get("until")}
        for cid, m in self._mutes.items():
            c = self._channels.get(int(cid))
            if c and c["guild"] != str(DM_GUILD) and m.get("muted"):
                channels[cid] = {"muted": True, "until": m.get("until")}
        return {"guilds": guilds, "channels": channels}

    async def set_mute(self, kind, id, guild_id, on):
        key = str(id)
        if kind == "channel":
            if self._channels.get(id) is None:
                raise BackendError(404, "unknown_channel")
        else:
            if not any(str(g) == str(id) for g, _, _ in GUILDS):
                raise BackendError(404, "unknown_guild")
        self._mutes[key] = {"muted": bool(on), "until": None}
        return {"kind": kind, "id": key, "muted": bool(on)}

    async def history(self, channel_id: int, limit: int, before: int | None = None,
                      after: int | None = None) -> list[dict]:
        msgs = self._history.get(channel_id, [])
        if before is not None:
            msgs = [m for m in msgs if int(m["id"]) < before]
            return msgs[-limit:]
        if after is not None:
            return [m for m in msgs if int(m["id"]) > after][:limit]
        return msgs[-limit:]

    def _post(self, cid: int, msg: dict) -> None:
        self._history[cid].append(msg)
        self._channels[cid]["last_message_id"] = int(msg["id"])
        assert self.relay is not None
        self.relay.ingest(msg)

    async def send(self, channel_id: int, content: str, nonce: str | None, reply_to: int | None) -> dict:
        if content.strip().lower() == "/fail":
            raise BackendError(403, "forbidden", "demo: pretend Discord refused this")
        await asyncio.sleep(0.15)  # a touch of realistic latency
        msg = self._make(channel_id, ME_ID, content, nonce=nonce, reply_to=reply_to)
        self._post(channel_id, msg)
        if self.autoplay:
            t = asyncio.create_task(self._respond(channel_id, int(msg["id"])))
            self._bg.add(t)
            t.add_done_callback(self._bg.discard)
        return msg

    async def send_photo(self, channel_id: int, content: str, nonce: str | None, reply_to: int | None,
                         data: bytes, filename: str) -> dict:
        await asyncio.sleep(0.15)
        self.last_photo = data
        msg = self._make(channel_id, ME_ID, content, nonce=nonce, reply_to=reply_to)
        msg["attachments"] = [{"name": filename, "size": len(data), "image": True, "w": None, "h": None,
                               "thumb": None}]
        self._post(channel_id, msg)
        return msg

    async def typing(self, channel_id: int) -> None:
        return None

    def _find(self, channel_id: int, message_id: int) -> dict:
        msg = next((m for m in self._history.get(channel_id, []) if m["id"] == str(message_id)), None)
        if msg is None:
            raise BackendError(404, "unknown_message")
        return msg

    async def edit(self, channel_id: int, message_id: int, content: str) -> dict:
        old = self._find(channel_id, message_id)
        new = self._make(channel_id, ME_ID, content, reply_to=int(old["reply"]["id"]) if old.get("reply") else None)
        new.update(id=old["id"], ts=old["ts"], edited=True, reactions=old.get("reactions", []),
                   attachments=old.get("attachments", []))
        self._history[channel_id][self._history[channel_id].index(old)] = new
        return new

    async def delete(self, channel_id: int, message_id: int) -> None:
        self._history[channel_id].remove(self._find(channel_id, message_id))

    async def react(self, channel_id: int, message_id: int, emoji: str, on: bool) -> None:
        msg = self._find(channel_id, message_id)
        assert self.relay is not None
        # What Discord's gateway would echo back to us.
        name, _, emoji_id = emoji.partition(":")
        entry = reaction(name, emoji_id or None, 1, False)
        if entry is not None:
            delta = 1 if on else -1
            reactions = apply_reaction(msg.get("reactions"), entry, delta, True)
            history = self._history[channel_id]
            history[history.index(msg)] = dict(msg, reactions=reactions)
            self.relay.ingest_reaction(channel_id, message_id, entry, delta, True)

    async def set_status(self, status: str) -> None:
        self._status = status

    async def mark_unread(self, channel_id: int, target_ack_id: int) -> None:
        self.last_unread_ack = (channel_id, target_ack_id)  # observable in tests/harness

    async def mentions(self, before: int | None, limit: int) -> MentionsPage:
        found = [m for msgs in self._history.values() for m in msgs
                 if m["highlight"] and not m["mine"] and (before is None or int(m["id"]) < before)]
        found.sort(key=lambda m: int(m["id"]), reverse=True)
        page = found[:limit]
        return MentionsPage(page, len(page), page[-1]["id"] if page else "")

    async def forward(self, channel_id: int, message_id: int, to_channel: int, nonce: str | None) -> dict:
        src = self._find(channel_id, message_id)
        if to_channel not in self._channels:
            raise BackendError(404, "unknown_channel")
        msg = self._make(to_channel, ME_ID, "", nonce=nonce)
        msg.pop("raw", None)  # a forward can't be edited
        # Forwarding a forward passes on the original, under one label.
        body, label = src["html"], forwarded_html("")
        if body == label or body.startswith(label + "<br>"):
            body = body[len(label) + 4:]
        msg.update(text=src["text"], html=forwarded_html(body), attachments=list(src.get("attachments", [])))
        self._post(to_channel, msg)
        return msg

    async def emojis(self, guild_id: int) -> list[dict]:
        if guild_id != 920000000000000001:
            return []
        return [{"name": "nokia_tune", "id": 950000000000000001, "animated": False},
                {"name": "n8", "id": 950000000000000002, "animated": False},
                {"name": "spinning_snake", "id": 950000000000000003, "animated": True},
                {"name": "retired", "id": 950000000000000004, "available": False}]

    async def pins(self, channel_id: int) -> list[dict]:
        ids = self._pinned.get(channel_id, [])
        return [m for m in reversed(self._history.get(channel_id, [])) if m["id"] in ids]

    async def send_voice(self, channel_id: int, nonce: str | None, reply_to: int | None,
                         ogg: bytes, secs: float, waveform: str) -> dict:
        self.last_voice = (ogg, secs, waveform)
        msg = self._make(channel_id, ME_ID, "", nonce=nonce, reply_to=reply_to)
        msg["text"] = msg["html"] = ""
        msg["voice"] = {"src": "/voice?u=https%3A%2F%2Fcdn.discordapp.com%2Fdemo%2Fvoice-message.ogg",
                        "secs": int(secs + 0.5), "wave": "", "opus": True}
        self._post(channel_id, msg)
        return msg

    async def gifs(self, query: str) -> list[dict]:
        words = [(query or "trending").replace(" ", "-"), "cat", "dance"]
        return [{"id": str(i), "title": w, "url": "https://tenor.com/view/" + w + "-" + str(i),
                 "src": "https://media.tenor.com/demo" + str(i) + "abcdeAAAPo/" + w + ".mp4",
                 "gif_src": "https://media.tenor.com/demo" + str(i) + "abcdeAAAAC/" + w + ".gif",
                 # a real CDN still, so the harness's media proxy can actually fetch it
                 "preview": "https://cdn.discordapp.com/embed/avatars/" + str(i % 5) + ".png",
                 "width": 220, "height": 160} for i, w in enumerate(words)]

    # ---------------------------------------------------------------- fake activity
    async def _respond(self, cid: int, reply_to: int) -> None:
        uid = self._author_for(cid)
        await asyncio.sleep(1.5)
        self.relay.ingest_typing(cid, uid, USERS[uid][0])
        await asyncio.sleep(2.5)
        self._post(cid, self._make(cid, uid, self.rng.choice(REPLIES), reply_to=reply_to))

    async def _chatter(self) -> None:
        texty = [c for c in self._channels if c != 930000000000000012]
        for n in itertools.count():
            await asyncio.sleep(self.rng.uniform(6, 14))
            # DMs ping you every time, so keep them rare.
            cid = self.rng.choice(texty if n % 7 == 6 else [c for c in texty if c < 940000000000000000])
            uid = self._author_for(cid)
            self.relay.ingest_typing(cid, uid, USERS[uid][0])
            await asyncio.sleep(self.rng.uniform(1.5, 3.5))
            line = self.rng.choice(LINES)
            if n % 5 == 4:
                line = "hey <@" + str(ME_ID) + "> you around?"
            self._post(cid, self._make(cid, uid, line))
