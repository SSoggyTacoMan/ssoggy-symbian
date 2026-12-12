"""A fake Slack, so the phone UI can be built and tested with no Slack account.

`python -m slackrelay --demo` serves one small workspace where a few friendly fake users
chat, type, @mention you, reply in threads and react to what you send. Messages are
Slack-shaped raw objects rendered by the same render.build_message as the real bridge,
so the demo exercises the real mrkdwn, thread, reaction and permalink paths.

Test hooks: sending `/fail` is refused like Slack would refuse it; the activity feed,
threads inbox, search, DND, pins, sections, custom emoji and presence all answer.
"""

from __future__ import annotations

import asyncio
import itertools
import random
import time

from .core import BackendError, Relay
from .ids import DM_GUILD, ts_cmp, ts_key
from .render import (MessageContext, Names, apply_reaction, build_message, emoji_img, group_name,
                     letter_avatar_path, plain, snippet)

TEAM = {"id": "T0DEMO", "name": "Nokia Nostalgia", "domain": "nokia-nostalgia", "icon": None}
ME = "U0DEMOME"
USERS = {
    ME: "You",
    "U0AINO": "Aino",
    "U0VILLE": "Ville",
    "U0KAISA": "Kaisa",
    "U0PETTERI": "Petteri",
}
BOT = ("B0DEPLOY", "Deploy Bot")
# (id, name, kind, section)
CONVS = [
    ("C0GENERAL", "general", "text", "channels"),
    ("C0SYMBDEV", "symbian-dev", "text", "starred"),
    ("C0PHOTOS", "n8-photos", "text", "nokia"),
    ("C0RANDOM", "random", "text", "nokia"),
    ("G0SECRET", "secret-lab", "private", "channels"),
    ("C0QUIET", "quiet-corner", "text", "channels"),
    ("D0AINO", "U0AINO", "dm", "direct_messages"),
    ("D0VILLE", "U0VILLE", "dm", "direct_messages"),
    ("C0MPDM", "mpdm-aino--ville--you-1", "group", "direct_messages"),
]
SECTIONS = [
    ("starred", "Starred", "stars"),
    ("nokia", "Nokia things", "standard"),
    ("channels", "Channels", "channels"),
    ("direct_messages", "Direct messages", "direct_messages"),
]
LINES = [
    "anyone still daily-driving an N8? :slightly_smiling_face:",
    "the *Belle* refresh honestly aged well",
    "just flashed Delight again, `InstallServer` is a lifesaver",
    "that AMOLED in a dark room though :heart_eyes:",
    "who wants to see my 12MP xenon shots",
    "_carl zeiss_ supremacy",
    "pushing a fix for the QML listview tonight",
    "brb, charging :battery:",
    "lol",
    "check <https://example.org/nokia-archive|the Nokia archive>",
    "> 2011 called\nand it wants its phone back. no wait, I want it back",
    "~ovi store~ rip :partyparrot:",
    "```\nsis signing still hurts\n```",
    "who's around for <#C0SYMBDEV>?",
]
REPLIES = ["nice", "haha same", "agreed", "wait really?", ":+1:", "on it", "sending from a Symbian phone?? legend"]
CUSTOM_EMOJI = {"partyparrot": "https://emoji.slack-edge.com/T0DEMO/partyparrot/0.gif",
                "nokia": "https://emoji.slack-edge.com/T0DEMO/nokia/0.png", "shipit": "alias:squirrel"}
TOP_EMOJI = ["+1", "joy", "heart", "eyes", "partyparrot", "white_check_mark", "fire", "pray"]

_last = 0.0


def make_ts(t: float | None = None) -> str:
    """Slack-shaped ts. Like Slack's, ts made for "now" only ever grow."""
    global _last
    if t is not None:
        return "%.6f" % t        # seeded history: exactly when it says
    t = time.time()
    if t <= _last:
        t = _last + 0.000001
    _last = t
    return "%.6f" % t


class DemoBackend:
    def __init__(self, autoplay: bool = True, seed: int | None = None):  # NOSONAR
        self.ready = False
        self.autoplay = autoplay
        self.rng = random.Random(seed)
        self.relay: Relay | None = None
        self._tasks: list[asyncio.Task] = []
        self.status = "active"
        self._dnd = {"active": False, "until": "", "snoozed": False}
        self.muted: set[str] = {"C0RANDOM"}
        self.subs: set[tuple[str, str]] = set()
        self.convs: dict[str, dict] = {}
        self.raw: dict[str, list[dict]] = {}       # channel -> raw Slack messages, oldest first
        self.read: dict[str, str] = {}             # channel -> last_read ts at "Slack"
        self.activity_read: set[str] = set()
        self.last_photo: bytes | None = None
        for i, (cid, name, kind, section) in enumerate(CONVS):
            if kind == "dm":
                label = USERS[name]
            elif kind == "group":
                label = group_name(name, {v.lower(): v for v in USERS.values()}, "you")
            else:
                label = name
            if name == "U0AINO":
                presence = "active"
            else:
                presence = "away" if kind == "dm" else ""
            self.convs[cid] = {
                "id": cid, "name": label, "kind": kind, "guild": DM_GUILD if kind in ("dm", "group") else TEAM["id"],
                "private": kind != "text", "muted": cid in self.muted, "topic": "", "purpose": "",
                "member_count": 5, "user": name if kind == "dm" else "", "section": section,
                "category": {s[0]: s[1] for s in SECTIONS}[section], "position": i,
                "icon": letter_avatar_path(name, label, 40) if kind == "dm" else None,
                "presence": presence,
                "preview": "", "preview_ts": "",
            }
            self.raw[cid] = []
        self.convs["C0GENERAL"]["topic"] = "All things Nokia. Be nice."
        self.convs["C0SYMBDEV"]["topic"] = "Qt 4.7, QML 1.1, and pain"
        self._seed()

    # ---------------------------------------------------------------- seeding
    def _msg(self, cid: str, user: str, text: str, t: float | None = None, **extra) -> dict:
        raw = {"type": "message", "ts": make_ts(t), "user": user, "text": text, **extra}
        if user == BOT[0]:
            raw.pop("user")
            raw.update(bot_id=BOT[0], username=BOT[1], subtype="bot_message")
        return raw

    def _author_for(self, cid: str, seeding: bool = False) -> str:
        c = self.convs[cid]
        others = [u for u in USERS if u != ME]
        if c["kind"] == "dm":
            return self.rng.choice([c["user"], ME]) if seeding else c["user"]
        if c["kind"] == "group":
            pool = ["U0AINO", "U0VILLE"]
            return self.rng.choice(pool + [ME]) if seeding else self.rng.choice(pool)
        return self.rng.choice(others + ([ME] if seeding else []))

    def _seed(self) -> None:  # NOSONAR
        now = time.time()
        for cid in self.convs:
            if cid == "C0QUIET":
                continue          # one empty conversation: the "say hi" state
            t = now - 3 * 3600
            for _ in range(self.rng.randint(25, 60)):
                t += self.rng.randint(20, 240)
                self.raw[cid].append(self._msg(cid, self._author_for(cid, True), self.rng.choice(LINES), t))
        general = self.raw["C0GENERAL"]
        # A followed thread with an unread reply, and one you don't follow.
        for root, follow in ((general[-12], True), (general[-20], False)):
            root.update(thread_ts=root["ts"], reply_count=0, reply_users=[], subscribed=follow)
            t = float(root["ts"])
            for who in ("U0KAISA", ME, "U0PETTERI"):
                t += 30
                self._add_reply("C0GENERAL", root, self._msg("C0GENERAL", who, self.rng.choice(REPLIES), t,
                                                             thread_ts=root["ts"]))
            if follow:
                root["last_read"] = root["replies"][-2]["ts"]
                self.subs.add(("C0GENERAL", root["ts"]))
        # Mentions, reactions, a permalink quote, an app message, a file, a system row.
        general[-3].update(user="U0KAISA", text="hey <@%s>, did the relay survive the night?" % ME)
        general[-6].update(user="U0VILLE", text="<!here> pizza in 10")
        mine = next(m for m in reversed(general) if m.get("user") == ME)
        mine["reactions"] = [{"name": "+1", "users": ["U0AINO", "U0VILLE"], "count": 2},
                             {"name": "partyparrot", "users": ["U0KAISA"], "count": 1}]
        general[-9]["reactions"] = [{"name": "joy", "users": [ME, "U0AINO"], "count": 2}]
        target = self.raw["C0SYMBDEV"][-5]
        # Slack wraps every link it sends in <...>; the relay shortens the shown text.
        general[-4]["text"] = "this one: <https://%s.slack.com/archives/C0SYMBDEV/p%s>" % (
            TEAM["domain"], target["ts"].replace(".", ""))
        general[-5].update(user="U0AINO", text=":tada::fire:")  # emoji-only: drawn big
        dev = self.raw["C0SYMBDEV"]
        dev.append(self._msg("C0SYMBDEV", BOT[0], "Build *#412* finished", float(dev[-1]["ts"]) + 5,
                             attachments=[{"color": "2eb886", "title": "symbslack.sis", "title_link": "https://example.org/b/412",
                                           "text": "signed, 412 KB"}]))
        dev.insert(3, self._msg("C0SYMBDEV", "U0VILLE", "", float(dev[2]["ts"]) + 1, subtype="channel_join"))
        photos = self.raw["C0PHOTOS"]
        photos.append(self._msg("C0PHOTOS", "U0PETTERI", "sunset from the ferry", float(photos[-1]["ts"]) + 5,
                                files=[{"id": "F0SUNSET", "name": "sunset.pdf", "mimetype": "application/pdf",
                                        "size": 482133}]))
        self.raw["D0AINO"][-1].update(user="U0AINO", text="are you coming to the meetup on Saturday?")
        # Read markers: most things read, a few unread.
        for cid, msgs in self.raw.items():
            if not msgs:
                continue
            back = {"C0GENERAL": 7, "D0AINO": 1, "C0SYMBDEV": 2, "C0RANDOM": 4}.get(cid, 0)
            self.read[cid] = msgs[-1 - back]["ts"] if len(msgs) > back else msgs[0]["ts"]
        for c in self.convs.values():
            self._preview(c["id"])

    def _add_reply(self, cid: str, root: dict, reply: dict) -> None:  # NOSONAR
        root.setdefault("replies", []).append(reply)
        root["reply_count"] = len(root["replies"])
        users = root.get("reply_users") or []
        uid = reply.get("user") or reply.get("bot_id")
        if uid not in users:
            users.append(uid)
        root["reply_users"] = users[-5:]
        root["latest_reply"] = reply["ts"]

    def _preview(self, cid: str) -> None:
        msgs = self.raw[cid]
        c = self.convs[cid]
        if msgs:
            c["preview"] = snippet(plain(msgs[-1].get("text") or "", self.names()), 80)
            c["preview_ts"] = msgs[-1]["ts"]

    # ---------------------------------------------------------------- rendering
    def names(self) -> Names:
        return Names(me=ME, user=lambda u: USERS.get(u), channel=lambda c: (self.convs.get(c) or {}).get("name"),
                     emoji=lambda n: n in CUSTOM_EMOJI)

    def _user(self, uid: str) -> dict | None:
        if uid not in USERS:
            return None
        return {"id": uid, "name": USERS[uid].lower(), "real_name": USERS[uid], "profile": {"display_name": USERS[uid]}}

    def build(self, cid: str, raw: dict) -> dict:
        r = {k: v for k, v in raw.items() if k != "replies"}
        if r.get("thread_ts") == r.get("ts"):
            r["subscribed"] = (cid, r["ts"]) in self.subs
        ctx = MessageContext(channel=cid, guild=self.convs[cid]["guild"], me=ME, names=self.names(),
                             users=self._user, words=["symbian"])
        return build_message(r, ctx)

    def _find(self, cid: str, ts: str) -> tuple[dict, dict | None]:
        """-> (raw, root it is a reply of or None)."""
        for m in self.raw.get(cid, []):
            if m["ts"] == ts:
                return m, None
            for r in m.get("replies") or []:
                if r["ts"] == ts:
                    return r, m
        raise BackendError(404, "unknown_message")

    # ---------------------------------------------------------------- Backend: state
    async def start(self, relay: Relay) -> None:
        self.relay = relay
        self.ready = True
        # why: Backend interface is async
        relay.set_ready(True)  # NOSONAR
        if self.autoplay:
            self._tasks.append(asyncio.get_running_loop().create_task(self._chatter()))

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        self._tasks.clear()

    def session_headers(self) -> dict:
        return {}

    def me(self) -> dict:
        return {"id": ME, "name": USERS[ME], "avatar": letter_avatar_path(ME, "You", 64), "status": self.status}

    def team(self) -> dict:
        return dict(TEAM)

    def guilds(self) -> list[dict]:
        return [{"id": TEAM["id"], "name": TEAM["name"], "icon": None},
                {"id": DM_GUILD, "name": "Direct messages", "icon": None}]

    def _row(self, c: dict) -> dict:
        msgs = self.raw[c["id"]]
        latest = msgs[-1]["ts"] if msgs else None
        last_read = self.read.get(c["id"])
        unread = [m for m in msgs if last_read and ts_cmp(m["ts"], last_read) > 0 and m.get("user") != ME]
        mentions = sum(1 for m in unread if "<@" + ME in (m.get("text") or "") or c["kind"] in ("dm", "group"))
        return {**c, "unread": len(unread), "mentions": mentions, "confidence": "exact",
                "last_read": last_read, "latest": latest}

    def channels(self, guild_id: str) -> list[dict]:
        rows = [self._row(c) for c in self.convs.values() if c["guild"] == guild_id]
        if guild_id == DM_GUILD:
            rows.sort(key=lambda r: -ts_key(r.get("latest")))
        return rows

    def channel_info(self, channel_id: str) -> dict | None:
        c = self.convs.get(channel_id)
        return self._row(c) if c else None

    def sections(self) -> list[dict]:
        out = []
        for sid, title, stype in SECTIONS:
            ids = [c["id"] for c in sorted(self.convs.values(), key=lambda c: c["position"]) if c["section"] == sid]
            out.append({"id": sid, "title": title, "type": stype, "hidden": False, "channels": ids})
        return out

    def dnd_state(self) -> dict:
        if self._dnd["active"] and self._dnd["until"] and int(self._dnd["until"]) <= time.time():
            self._dnd = {"active": False, "until": "", "snoozed": False}
        return dict(self._dnd)

    def top_emoji(self) -> list[str]:
        return list(TOP_EMOJI)

    def following(self, channel_id: str, thread_ts: str) -> bool:
        return (channel_id, thread_ts) in self.subs

    def emoji_url(self, name: str) -> str | None:
        # The demo can't fetch from slack-edge: custom emoji draw as lettered tiles.
        return None

    # ---------------------------------------------------------------- Backend: reading
    async def history(self, channel_id: str, limit: int, before: str | None = None,  # NOSONAR
                      after: str | None = None) -> list[dict]:
        msgs = self.raw.get(channel_id, [])
        if before is not None:
            msgs = [m for m in msgs if ts_cmp(m["ts"], before) < 0][-limit:]
        elif after is not None:
            msgs = [m for m in msgs if ts_cmp(m["ts"], after) > 0][:limit]
        else:
            msgs = msgs[-limit:]
        return [self.build(channel_id, m) for m in msgs]

    async def replies(self, channel_id: str, thread_ts: str, cursor: str | None) -> dict:
        root, parent = self._find(channel_id, thread_ts)
        if parent is not None:
            root = parent
        return {"messages": [self.build(channel_id, m) for m in [root] + list(root.get("replies") or [])],
                "cursor": ""}

    async def lookup(self, channel_id: str, ts: str, thread_ts: str | None) -> dict | None:
        try:
            raw, _ = self._find(channel_id, ts)
        except BackendError:
            return None
        return self.build(channel_id, raw)

    # why: Backend interface is async
    async def pins(self, channel_id: str) -> list[dict]:  # NOSONAR
        msgs = self.raw.get(channel_id, [])
        return [self.build(channel_id, m) for m in msgs[:2]] if channel_id == "C0GENERAL" else []

    # ---------------------------------------------------------------- Backend: writing
    def _post(self, cid: str, raw: dict, root: dict | None = None) -> dict:
        if root is not None:
            self._add_reply(cid, root, raw)
        else:
            self.raw[cid].append(raw)
            self._preview(cid)
        msg = self.build(cid, raw)
        assert self.relay is not None
        self.relay.ingest(msg)
        return msg

    async def send(self, channel_id: str, text: str, nonce: str | None, thread_ts: str | None,
                   broadcast: bool) -> dict:
        if text.strip().lower() == "/fail":
            raise BackendError(403, "slack_error", "demo: pretend Slack refused this")
        await asyncio.sleep(0.15)
        root = None
        extra = {"client_msg_id": nonce} if nonce else {}
        if thread_ts:
            root, parent = self._find(channel_id, thread_ts)
            root = parent or root
            root.setdefault("thread_ts", root["ts"])
            extra["thread_ts"] = root["ts"]
            if broadcast:
                extra["subtype"] = "thread_broadcast"
            self.subs.add((channel_id, root["ts"]))
        raw = self._msg(channel_id, ME, text, **extra)
        msg = self._post(channel_id, raw, root)
        if broadcast and root is not None:
            self.raw[channel_id].append(raw)
        self.read[channel_id] = raw["ts"] if not thread_ts else self.read.get(channel_id, raw["ts"])
        if self.autoplay:
            self._tasks.append(asyncio.get_running_loop().create_task(
                self._respond(channel_id, root["ts"] if root is not None else None)))
        return msg

    async def send_photo(self, channel_id: str, text: str, nonce: str | None, thread_ts: str | None,
                         data: bytes, filename: str) -> dict:
        await asyncio.sleep(0.15)
        self.last_photo = data
        raw = self._msg(channel_id, ME, text, files=[{"id": "F0UP%d" % len(data), "name": filename,
                                                       "mimetype": "image/jpeg", "size": len(data)}],
                        **({"client_msg_id": nonce} if nonce else {}))
        root = None
        if thread_ts:
            root, parent = self._find(channel_id, thread_ts)
            root = parent or root
            raw["thread_ts"] = root["ts"]
        return self._post(channel_id, raw, root)

    async def edit(self, channel_id: str, ts: str, text: str) -> dict:  # NOSONAR
        raw, _ = self._find(channel_id, ts)
        raw["text"] = text
        raw["edited"] = {"user": ME, "ts": make_ts()}
        return self.build(channel_id, raw)

    async def delete(self, channel_id: str, ts: str) -> None:
        raw, root = self._find(channel_id, ts)
        if root is not None:
            root["replies"].remove(raw)
            root["reply_count"] = len(root["replies"])
        else:
            self.raw[channel_id].remove(raw)

    async def react(self, channel_id: str, ts: str, name: str, on: bool) -> None:  # NOSONAR
        raw, _ = self._find(channel_id, ts)
        rs = raw.setdefault("reactions", [])
        r = next((x for x in rs if x["name"] == name), None)
        if on:
            if r is None:
                rs.append({"name": name, "users": [ME], "count": 1})
            elif ME not in r["users"]:
                r["users"].append(ME)
                r["count"] += 1
        elif r is not None and ME in r["users"]:
            r["users"].remove(ME)
            r["count"] -= 1
            if r["count"] <= 0:
                rs.remove(r)

    async def ack(self, channel_id: str, ts: str) -> None:
        self.read[channel_id] = ts
  # why: Backend interface is async
  # NOSONAR
    # why: Backend interface is async
    async def set_presence(self, presence: str) -> None:  # NOSONAR
        self.status = presence
  # why: Backend interface is async
  # NOSONAR
    async def typing(self, channel_id: str) -> None:
        return None
  # why: Backend interface is async
  # NOSONAR
    async def close_dm(self, channel_id: str) -> None:
        self.convs.pop(channel_id, None)

    async def set_muted(self, channel_id: str, muted: bool) -> None:
        (self.muted.add if muted else self.muted.discard)(channel_id)
        self.convs[channel_id]["muted"] = muted

    # ---------------------------------------------------------------- threads inbox
    # why: Backend interface is async
    async def threads(self, cursor: str | None) -> dict:  # NOSONAR
        items = []
        for cid, tts in sorted(self.subs, key=lambda k: -ts_key(k[1])):
            try:
                root, _ = self._find(cid, tts)
            except BackendError:
                continue
            reps = root.get("replies") or []
            last_read = root.get("last_read") or ""
            unread = [r for r in reps if r.get("user") != ME and (not last_read or ts_cmp(r["ts"], last_read) > 0)]
            items.append({"channel": cid, "ts": tts, "root": self.build(cid, root),
                          "replies": [self.build(cid, r) for r in reps[-2:]], "unread": len(unread),
                          "latest": root.get("latest_reply") or tts})
        items.sort(key=lambda i: -ts_key(i["latest"]))
        return {"items": items, "more": False, "next": ""}

    async def thread_mark(self, channel_id: str, thread_ts: str, ts: str) -> None:
        root, _ = self._find(channel_id, thread_ts)
        root["last_read"] = ts if ts != thread_ts else (root.get("latest_reply") or ts)

    async def thread_follow(self, channel_id: str, thread_ts: str, on: bool) -> None:
        (self.subs.add if on else self.subs.discard)((channel_id, thread_ts))

    # ---------------------------------------------------------------- activity
    async def activity_views(self) -> list[dict]:
        return [{"id": "all", "title": "All", "types": []},
                {"id": "mentions", "title": "Mentions", "types": ["at_user", "at_channel"]},
                {"id": "threads", "title": "Threads", "types": ["thread_v2"]},
                {"id": "reactions", "title": "Reactions", "types": ["message_reaction"]}]

    def _entries(self) -> list[dict]:  # NOSONAR
        out = []
        for cid, msgs in self.raw.items():
            for m in msgs:
                text = m.get("text") or ""
                uid = m.get("user") or ""
                if uid != ME and ("<@" + ME) in text:
                    out.append(("at_user", "mention", "mentioned you", cid, m, m["ts"], "", uid, ""))
                elif uid != ME and "<!here>" in text:
                    out.append(("at_channel", "mention", "mentioned a channel", cid, m, m["ts"], "", uid, ""))
                if uid == ME:
                    for r in m.get("reactions") or []:
                        for who in r["users"]:
                            if who != ME:
                                out.append(("message_reaction", "reaction", "reacted to your message", cid, m,
                                            "%.6f" % (float(m["ts"]) + 1), "", who, r["name"]))
                if (cid, m["ts"]) in self.subs and m.get("replies"):
                    last = m["replies"][-1]
                    if last.get("user") != ME:
                        out.append(("thread_v2", "thread", "replied in a thread", cid, last, last["ts"], m["ts"],
                                    last.get("user") or "", ""))
        return out

    async def activity(self, cursor: str | None, view: str | None) -> dict:
        types = {v["id"]: v["types"] for v in await self.activity_views()}
        if view and view not in types:
            raise BackendError(400, "bad_param", "view")
        want = set(types.get(view or "all") or [])
        items = []
        for typ, kind, label, cid, m, feed_ts, tts, uid, reaction in self._entries():
            if want and typ not in want:
                continue
            key = "%s-%s-%s-%s" % (typ, cid, m["ts"], uid)
            items.append({
                "id": key, "key": key, "type": typ, "kind": kind, "label": label, "feed_ts": feed_ts,
                "channel": cid, "message_ts": m["ts"], "thread_ts": tts, "reaction": reaction,
                "reaction_img": emoji_img(reaction) if reaction else "",
                "text": snippet(plain(m.get("text") or "", self.names()), 120),
                "unread": key not in self.activity_read and ts_cmp(feed_ts, self.read.get(cid)) > 0,
                "count": 1, "author": {"id": uid, "name": USERS.get(uid, "Slack"),
                                       "avatar": letter_avatar_path(uid, USERS.get(uid, "S"), 36)},
                "title": USERS.get(uid, "Someone") + " " + label,
            })
        items.sort(key=lambda i: -ts_key(i["feed_ts"]))
        start = int(cursor or 0)
        page = items[start:start + 20]
        nxt = str(start + 20) if start + 20 < len(items) else ""
        unread = sum(1 for i in items if i["unread"])
        return {"items": page, "cursor": nxt, "badges": {"any": unread > 0, "by_type": {"all": unread}}}

    async def activity_mark(self, entries: list[dict], read: bool) -> None:  # NOSONAR
        for e in entries:
            (self.activity_read.add if read else self.activity_read.discard)(e["key"])

    # ---------------------------------------------------------------- search, emoji, dnd
    async def search(self, query: str, module: str, sort: str, cursor: str | None) -> dict:
        q = query.lower()
        items = []
        if module == "messages":
            for cid, msgs in self.raw.items():
                for m in msgs:
                    if q in (m.get("text") or "").lower():
                        uid = m.get("user") or BOT[0]
                        author = USERS.get(uid, BOT[1])
                        items.append({"kind": "message", "channel": cid, "ts": m["ts"], "thread_ts": "",
                                      "where": "", "author": author, "user": uid,
                                      "avatar": letter_avatar_path(uid, author, 36),
                                      "text": snippet(plain(m.get("text") or "", self.names()), 160)})
            items.sort(key=lambda i: -ts_key(i["ts"]))
        elif module == "people":
            for uid, name in USERS.items():
                if q in name.lower() and uid != ME:
                    dm = next((c["id"] for c in self.convs.values() if c["user"] == uid), "")
                    items.append({"kind": "person", "user": uid, "name": name, "dm": dm,
                                  "avatar": letter_avatar_path(uid, name, 36), "text": "Nokia fan"})
        elif module == "channels":
            for c in self.convs.values():
                if c["kind"] in ("text", "private") and q in c["name"].lower():
                    items.append({"kind": "channel", "channel": c["id"], "name": "#" + c["name"],
                                  "member": True, "text": c["topic"]})
        else:
            for m in self.raw["C0PHOTOS"]:
                for f in m.get("files") or []:
                    if q in f["name"].lower():
                        items.append({"kind": "file", "id": f["id"], "name": f["name"], "size": f["size"],
                                      "text": "pdf"})
        start = int(cursor or 0)
        nxt = str(start + 20) if start + 20 < len(items) else ""
        return {"items": items[start:start + 20], "cursor": nxt}

    async def emoji_list(self) -> list[dict]:
        return [{"name": n, "custom": True, "alias_for": v[6:] if v.startswith("alias:") else "",
                 "img": emoji_img(n, 32)} for n, v in sorted(CUSTOM_EMOJI.items())]

    async def set_dnd(self, minutes: int | None) -> dict:
        if minutes is None:
            self._dnd = {"active": False, "until": "", "snoozed": False}
        else:
            self._dnd = {"active": True, "until": str(int(time.time()) + minutes * 60), "snoozed": True}
        return dict(self._dnd)

    # ---------------------------------------------------------------- fake activity
    async def _respond(self, cid: str, thread_ts: str | None) -> None:
        uid = self._author_for(cid)
        await asyncio.sleep(1.5)
        self.relay.ingest_typing(cid, uid, USERS[uid])
        await asyncio.sleep(2.5)
        root = self._find(cid, thread_ts)[0] if thread_ts else None
        raw = self._msg(cid, uid, self.rng.choice(REPLIES), **({"thread_ts": thread_ts} if thread_ts else {}))
        self._post(cid, raw, root)

    async def _chatter(self) -> None:
        texty = [c for c in self.convs if c != "C0QUIET"]
        for n in itertools.count():
            await asyncio.sleep(self.rng.uniform(6, 14))
            # DMs ping you every time, so keep them rare.
            chans = [c for c in texty if c in self.convs and self.convs[c]["kind"] in ("text", "private")]
            dms = [c for c in texty if c in self.convs and self.convs[c]["kind"] in ("dm", "group")]
            cid = self.rng.choice(dms if (n % 7 == 6 and dms) else chans)
            uid = self._author_for(cid)
            self.relay.ingest_typing(cid, uid, USERS[uid])
            await asyncio.sleep(self.rng.uniform(1.5, 3.5))
            if n % 6 == 3 and self.subs:
                tcid, tts = sorted(self.subs)[0]
                try:
                    root, _ = self._find(tcid, tts)
                except BackendError:
                    continue
                self._post(tcid, self._msg(tcid, uid, self.rng.choice(REPLIES), thread_ts=tts), root)
                continue
            line = self.rng.choice(LINES)
            if n % 5 == 4:
                line = "hey <@%s> you around?" % ME
            self._post(cid, self._msg(cid, uid, line))
            if n % 4 == 1:
                mine = [m for m in self.raw[cid][-15:] if m.get("user") == ME]
                if mine:
                    m = mine[-1]
                    await self.react_as(cid, m["ts"], uid, self.rng.choice(["+1", "joy", "heart"]))

    async def react_as(self, cid: str, ts: str, uid: str, name: str) -> None:
        raw, _ = self._find(cid, ts)
        rs = raw.setdefault("reactions", [])
        r = next((x for x in rs if x["name"] == name), None)
        if r is None:
            rs.append({"name": name, "users": [uid], "count": 1})
        elif uid not in r["users"]:
            r["users"].append(uid)
            r["count"] += 1
        else:
            return
        self.relay.ingest_reaction(cid, ts, name, 1, False)


# re-exported for tests
__all__ = ["DemoBackend", "ME", "TEAM", "make_ts", "apply_reaction"]
