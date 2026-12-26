"""Discord gateway bridge, signed in as YOUR OWN Discord account (discord.py-self).

This is what Discord calls a self-bot and its Terms forbid: the account can be
terminated. The owner chose that knowingly (see the README's risk section). The
bridge behaves like a quiet client: it reads, sends what you type, marks read, and
never automates anything on its own.

DMs and group DMs appear to the phone as one pseudo-server, DM_GUILD ("0").
"""

from __future__ import annotations

import asyncio
import io
import logging

import aiohttp
import discord

from .core import BackendError, MentionsPage, Relay
from .highlight import HighlightInput
from .render import (MAX_REACTIONS, Resolvers, avatar_path, editable, emoji_view, media_path, message_gif,
                     message_voice, forwarded_html, poll_view, reaction, snippet, sticker_view, to_html, to_text)

log = logging.getLogger("symrelay.discord")

TEXTUAL = (discord.TextChannel, discord.ForumChannel, discord.Thread)  # + announcement/news
PRIVATE = (discord.DMChannel, discord.GroupChannel)
DM_GUILD = 0
DM_LIMIT = 40  # most recent DM conversations shown on the phone


def _color(member) -> str | None:
    c = getattr(member, "color", None)
    return str(c) if c and c.value else None


def _poll_obj_to_dict(poll) -> dict | None:
    """discord.py-self 2.1 exposes Message.poll as a Poll object; render.poll_view wants the
    raw dict shape. Convert via attributes (the raw _data path is preferred by the caller)."""
    if poll is None:
        return None
    if isinstance(poll, dict):
        return poll
    q = getattr(poll, "question", None)
    answers = []
    for a in getattr(poll, "answers", None) or []:
        pm = getattr(a, "poll_media", None)
        answers.append({"answer_id": getattr(a, "answer_id", None),
                        "poll_media": {"text": getattr(pm, "text", "") or ""}})
    results = getattr(poll, "results", None)
    answer_counts = [{"id": getattr(c, "id", None), "count": getattr(c, "count", 0),
                      "me_voted": getattr(c, "me_voted", False)}
                     for c in getattr(results, "answer_counts", None) or []]
    return {"question": {"text": getattr(q, "text", "") or ""},
            "answers": answers,
            "results": {"answer_counts": answer_counts},
            "expiry": str(getattr(poll, "expiry", "") or ""),
            "allow_multiselect": bool(getattr(poll, "allow_multiselect", False))}


def _sticker_obj_to_dict(s) -> dict:
    """StickerItem objects expose attributes (no .get()); normalize to the dict shape
    render.sticker_view expects. Dicts pass through unchanged (direct-mode parity path)."""
    if isinstance(s, dict):
        return s
    return {"id": str(getattr(s, "id", "") or ""),
            "name": str(getattr(s, "name", "") or "sticker"),
            "format_type": getattr(s, "format_type", None)}


def _tag_obj_to_dict(t) -> dict:
    """ForumTag objects in discord.py-self 2.1 are objects, not dicts."""
    if isinstance(t, dict):
        return t
    return {"id": str(getattr(t, "id", "") or ""), "name": str(getattr(t, "name", "") or "")}


class Bridge:
    demo_mode = False

    def __init__(self, token: str, guild_allowlist: set[int] | None = None):
        # User accounts have no intents; member lists are left unrequested (lighter, and
        # less unusual than a client that downloads every member of every server).
        self.client = discord.Client(max_messages=2000, chunk_guilds_at_startup=False)
        self.token = token
        self.allow = guild_allowlist or set()
        self.relay: Relay | None = None
        self.ready = False
        self.gateway_connected = False   # D9: for /health
        self.on_fatal = None  # set by account.Account: called if Discord rejects the token
        self._wire()

    # ------------------------------------------------------------------ plumbing
    def _guild_ok(self, guild: discord.Guild | None) -> bool:
        return guild is not None and (not self.allow or guild.id in self.allow)

    def _readable(self, ch) -> bool:
        if isinstance(ch, PRIVATE):
            return True
        if not isinstance(ch, TEXTUAL) or not self._guild_ok(ch.guild):
            return False
        if ch.guild.me is None:
            return False  # can't check permissions yet: don't guess "readable"
        perms = ch.permissions_for(ch.guild.me)
        return perms.view_channel and perms.read_message_history

    def _wire(self) -> None:
        c = self.client

        @c.event
        async def on_ready():
            log.info("signed in as %s (%s), %d servers", c.user, c.user.id, len(c.guilds))
            self.relay.account_seen(str(c.user.id))
            self.ready = True
            self.relay.set_ready(True)
            self.relay.tree_changed()

        @c.event
        async def on_connect():
            self.gateway_connected = True

        @c.event
        async def on_disconnect():
            self.gateway_connected = False
            if self.ready:
                self.ready = False
                self.relay.set_ready(False)

        @c.event
        async def on_resumed():
            self.ready = True
            self.relay.set_ready(True)

        @c.event
        async def on_message(m: discord.Message):
            if self._readable(m.channel):
                self.relay.ingest(self.render(m))

        @c.event
        async def on_message_edit(_before: discord.Message, after: discord.Message):
            if self._readable(after.channel):
                self.relay.ingest_edit(self.render(after))

        @c.event
        async def on_raw_message_delete(p: discord.RawMessageDeleteEvent):
            self.relay.ingest_delete(p.channel_id, p.message_id)

        def entry(e: discord.PartialEmoji):
            return reaction(e.name, e.id, 1, False)

        def me_id() -> int | None:
            return c.user.id if c.user else None

        @c.event
        async def on_raw_reaction_add(p: discord.RawReactionActionEvent):
            self.relay.ingest_reaction(p.channel_id, p.message_id, entry(p.emoji), 1, p.user_id == me_id())

        @c.event
        async def on_raw_reaction_remove(p: discord.RawReactionActionEvent):
            self.relay.ingest_reaction(p.channel_id, p.message_id, entry(p.emoji), -1, p.user_id == me_id())

        @c.event
        async def on_raw_reaction_clear(p: discord.RawReactionClearEvent):
            self.relay.ingest_reaction_clear(p.channel_id, p.message_id)

        @c.event
        async def on_raw_reaction_clear_emoji(p: discord.RawReactionClearEmojiEvent):
            e = entry(p.emoji)
            if e:
                self.relay.ingest_reaction_clear(p.channel_id, p.message_id, e["key"])

        @c.event
        async def on_typing(channel, user, _when):
            if self._readable(channel):
                name = getattr(user, "display_name", None) or getattr(user, "name", "someone")
                self.relay.ingest_typing(channel.id, user.id, name)

        @c.event
        async def on_raw_message_ack(p):
            # You read this channel on another device: clear it here too.
            self.relay.read_elsewhere(p.channel_id, p.message_id)

        async def tree(*_a):
            self.relay.tree_changed()

        for ev in ("on_guild_join", "on_guild_remove", "on_guild_channel_create",
                   "on_guild_channel_delete", "on_guild_channel_update", "on_guild_update",
                   "on_private_channel_create", "on_private_channel_delete"):
            c.event(_named(tree, ev))

    async def start(self, relay: Relay) -> None:
        self.relay = relay
        import asyncio

        self._task = asyncio.create_task(self.client.start(self.token))

        def done(t):
            if t.cancelled() or not t.exception():
                return
            e = t.exception()
            log.error("Discord client stopped: %r", e)
            if isinstance(e, discord.LoginFailure) and self.on_fatal:
                self.on_fatal("Discord rejected the token")

        self._task.add_done_callback(done)

    async def stop(self) -> None:
        await self.client.close()

    # ------------------------------------------------------------------ rendering
    def _resolvers(self, guild: discord.Guild | None) -> Resolvers:
        def user(i: int):
            m = guild.get_member(i) if guild else None
            u = m or self.client.get_user(i)
            return getattr(u, "display_name", None) if u else None

        return Resolvers(
            user=user,
            role=lambda i: (guild.get_role(i).name if guild and guild.get_role(i) else None),
            channel=lambda i: getattr(self.client.get_channel(i), "name", None),
        )

    def render(self, m: discord.Message) -> dict:
        guild = m.guild
        r = self._resolvers(guild)
        raw = m.content or ""
        # A forward carries the original in a snapshot; show that, under a "Forwarded" label.
        snaps = getattr(m, "message_snapshots", None) or []
        fwd = snaps[0] if snaps and m.reference is not None \
            and m.reference.type == discord.MessageReferenceType.forward else None
        if fwd is not None:
            raw = fwd.content or ""
        src_attachments = fwd.attachments if fwd is not None else m.attachments
        src_embeds = fwd.embeds if fwd is not None else m.embeds
        # Resolve names that only arrive inline with the message (no members intent needed).
        names = {u.id: u.display_name for u in m.mentions}
        base_user = r.user
        r.user = lambda i: names.get(i) or base_user(i)

        if m.type not in (discord.MessageType.default, discord.MessageType.reply):
            sys_text = m.system_content or str(m.type)
        else:
            sys_text = None

        text = to_text(raw, r) if raw else ""
        attachments = []
        for a in src_attachments:
            is_img = (a.content_type or "").startswith("image/")
            attachments.append({
                "name": a.filename,
                "size": a.size,
                "image": is_img,
                "w": a.width, "h": a.height,
                "thumb": media_path(a.proxy_url or a.url, 240) if is_img else None,
                "url": a.url,   # for /attachment downloads (Discord CDN, allow-listed on the relay)
            })
        embeds = []
        for e in src_embeds[:2]:
            title = e.title or (e.author.name if e.author else None)
            desc = e.description or ""
            if title or desc:
                thumb_url = None
                try:
                    th = e.thumbnail
                    if th is not None:
                        thumb_url = th.proxy_url or th.url
                except Exception:
                    thumb_url = None
                embeds.append({
                    "title": to_text(title or "", r),
                    "text": snippet(to_text(desc, r), 280),
                    "color": str(e.colour) if e.colour else None,
                    "thumb": media_path(thumb_url, 200) if thumb_url else None,
                })
        att_dicts = []
        for a in src_attachments:
            d = a.to_dict()
            if getattr(a, "duration", None) is not None:
                d["duration_secs"] = a.duration
            if getattr(a, "waveform", None):
                import base64

                d["waveform"] = base64.b64encode(a.waveform).decode()
            att_dicts.append(d)
        gif = message_gif(att_dicts, [e.to_dict() for e in src_embeds])
        voice = message_voice(att_dicts)
        # A message that is only a GIF link shows just the GIF, like Discord does.
        only_link = bool(gif) and not sys_text and raw.strip() != "" and " " not in raw.strip() \
            and any(raw.strip() == (e.url or "") for e in src_embeds)
        reactions = []
        for rx in m.reactions[:MAX_REACTIONS]:
            e = rx.emoji
            item = reaction(e, None, rx.count, rx.me) if isinstance(e, str) else reaction(e.name, e.id, rx.count, rx.me)
            if item:
                reactions.append(item)
        reply = None
        ref_id = m.reference.message_id if m.reference else None
        resolved = m.reference.resolved if m.reference and fwd is None else None
        if isinstance(resolved, discord.Message):
            reply = {
                "id": str(resolved.id),
                "author": resolved.author.display_name,
                "text": snippet(to_text(resolved.content or "", r) or "[attachment]", 80),
            }

        mine = self.client.user is not None and m.author.id == self.client.user.id
        dm = guild is None
        author = m.author
        av = author.display_avatar.replace(size=64, static_format="png").url if author.display_avatar else None
        highlight = self.relay.is_highlight(HighlightInput(
            text=text,
            author_id=author.id,
            mentioned_user_ids={u.id for u in m.mentions},
            mentioned_role_ids={ro.id for ro in m.role_mentions},
            mentions_everyone=m.mention_everyone,
            reply_to_mine=self.relay.replies_to_mine(ref_id),
            is_mine=mine,
        ), guild.id if guild else None) or (dm and not mine)  # a DM to you always counts

        # Poll: discord.py-self 2.1 hands us a Poll object, not a dict; render.poll_view wants the
        # raw dict shape. Prefer the raw gateway payload, else convert the object's attributes.
        poll_raw = getattr(m, "poll", None)
        if not isinstance(poll_raw, dict) and hasattr(m, "_data"):
            poll_raw = m._data.get("poll")  # type: ignore[attr-defined]
        if not isinstance(poll_raw, dict):
            poll_raw = _poll_obj_to_dict(poll_raw)
        stickers_raw = getattr(m, "stickers", None) or []
        if not all(isinstance(s, dict) for s in stickers_raw):
            stickers_raw = [_sticker_obj_to_dict(s) for s in stickers_raw]
        if hasattr(m, "_data"):
            raw_stickers = m._data.get("sticker_items")  # type: ignore[attr-defined]
            if raw_stickers and not stickers_raw:
                stickers_raw = raw_stickers
        return {
            "id": str(m.id),
            "channel": str(m.channel.id),
            "guild": str(guild.id) if guild else str(DM_GUILD),
            "author": {
                "id": str(author.id),
                "name": author.display_name,
                "avatar": media_path(av, 40, circle=True) if av else avatar_path(author.display_name),
                "color": _color(author),
                "bot": author.bot,
            },
            "text": sys_text or ("" if only_link else text),
            "html": ("<i>" + sys_text + "</i>") if sys_text else forwarded_html("" if only_link else to_html(raw, r))
            if fwd is not None else ("" if only_link else to_html(raw, r)),
            "system": bool(sys_text),
            "ts": int(m.created_at.timestamp()),
            "edited": m.edited_at is not None,
            "mine": mine,
            "highlight": highlight,
            "nonce": str(m.nonce) if m.nonce is not None else None,
            "reply": reply,
            "attachments": attachments,
            "embeds": embeds,
            "gif": gif,
            "voice": voice,
            "reactions": reactions,
            "emojis": emoji_view(raw),   # custom emoji as small static images (D5)
            # Views: in relay mode the phone shows these directly; in direct mode the
            # phone renders the raw gateway payload itself (direct.js pollView/stickerView,
            # mirrors of render.poll_view/sticker_view, kept in parity tests).
            "poll": poll_view(poll_raw, r),
            "stickers": sticker_view(stickers_raw),
            # Discord can't edit a forward.
            **({"raw": editable(raw)} if mine and not sys_text and fwd is None else {}),
        }

    # ------------------------------------------------------------------ Backend API
    def me(self) -> dict:
        u = self.client.user
        if u is None:
            return {"id": None, "name": "(connecting)", "avatar": None}
        av = u.display_avatar.replace(size=64, static_format="png").url
        status = str(self.client.status)
        return {"id": str(u.id), "name": u.display_name, "avatar": media_path(av, 40, circle=True),
                "status": "invisible" if status == "offline" else status}

    def guilds(self) -> list[dict]:
        out = []
        if self.client.private_channels:
            out.append({"id": str(DM_GUILD), "name": "Direct Messages", "icon": avatar_path("@", 48)})
        for g in sorted(self.client.guilds, key=lambda g: g.name.lower()):
            if not self._guild_ok(g):
                continue
            icon = g.icon.replace(size=64, static_format="png").url if g.icon else None
            out.append({
                "id": str(g.id),
                "name": g.name,
                "icon": media_path(icon, 48, circle=True) if icon else avatar_path(g.name, 48),
            })
        return out

    @staticmethod
    def _acked(ch) -> int | None:
        try:
            return ch.read_state.last_acked_id or None
        except Exception:
            return None

    def _chan(self, ch) -> dict:
        if isinstance(ch, PRIVATE):
            icon = None
            if isinstance(ch, discord.DMChannel):
                r = ch.recipient
                name, kind = (r.display_name if r else "Unknown user"), "dm"
                if r is not None and r.display_avatar:
                    av = r.display_avatar.replace(size=64, static_format="png").url
                    icon = media_path(av, 40, circle=True)
            else:
                name = ch.name or ", ".join(u.display_name for u in ch.recipients) or "Group"
                kind = "group"
            return {
                "id": str(ch.id),
                "name": name,
                "kind": kind,
                "icon": icon or avatar_path(name, 40),
                "category": None,
                "position": -(ch.last_message_id or 0),  # most recent conversation first
                "topic": "",
                "guild": str(DM_GUILD),
                "last_message_id": ch.last_message_id,
                "acked_id": self._acked(ch),
            }
        if isinstance(ch, discord.Thread):
            kind, parent = "thread", str(ch.parent_id)
        elif isinstance(ch, discord.ForumChannel):
            kind, parent = "forum", None
        else:
            kind, parent = "text", None
        cat = getattr(ch, "category", None)
        return {
            "id": str(ch.id),
            "name": ch.name,
            "kind": kind,
            "parent": parent,
            "category": cat.name if cat else None,
            "position": (cat.position if cat else -1) * 10000 + getattr(ch, "position", 0),
            "topic": snippet(getattr(ch, "topic", "") or "", 120),
            "guild": str(ch.guild.id),
            "last_message_id": ch.last_message_id,
            "acked_id": self._acked(ch),
        }

    def channels(self, guild_id: int) -> list[dict]:
        if guild_id == DM_GUILD:
            chans = sorted((self._chan(ch) for ch in self.client.private_channels), key=lambda c: c["position"])
            return chans[:DM_LIMIT]
        g = self.client.get_guild(guild_id)
        if not self._guild_ok(g):
            return []
        chans = [self._chan(ch) for ch in g.channels if self._readable(ch)]  # text + forums
        return sorted(chans, key=lambda c: c["position"])

    def channel_info(self, channel_id: int) -> dict | None:
        ch = self.client.get_channel(channel_id)
        return self._chan(ch) if ch is not None and self._readable(ch) else None

    async def channel_info_or_fetch(self, channel_id: int) -> dict | None:
        """channel_info with a REST fallback. Archived threads and forum posts are listed over
        REST and never enter the gateway cache, so get_channel misses them and opening one
        would 404; fetch_channel resolves them."""
        info = self.channel_info(channel_id)
        if info is not None:
            return info
        try:
            ch = await self.client.fetch_channel(channel_id)
        except discord.HTTPException:
            return None
        return self._chan(ch) if ch is not None and self._readable(ch) else None

    async def _achan(self, channel_id: int):
        """_channel with a REST fallback (same reason as channel_info_or_fetch)."""
        ch = self.client.get_channel(channel_id)
        if ch is None or not self._readable(ch):
            try:
                ch = await self.client.fetch_channel(channel_id)
            except discord.NotFound:
                raise BackendError(404, "unknown_channel")
            except discord.Forbidden:
                raise BackendError(403, "forbidden", "you can't read this channel")
            except discord.HTTPException as e:
                raise BackendError(502, "discord_error", str(e.text or e)[:200])
        if ch is None or not self._readable(ch):
            raise BackendError(404, "unknown_channel")
        return ch

    def bot_role_ids(self, guild_id: int) -> set[int]:
        g = self.client.get_guild(guild_id)
        return {r.id for r in g.me.roles} if g and g.me else set()

    def _channel(self, channel_id: int) -> discord.TextChannel:
        ch = self.client.get_channel(channel_id)
        if ch is None or not self._readable(ch):
            raise BackendError(404, "unknown_channel")
        return ch

    async def history(self, channel_id: int, limit: int, before: int | None = None,
                      after: int | None = None) -> list[dict]:
        ch = await self._achan(channel_id)
        kwargs = {"limit": limit}
        if before:
            kwargs["before"] = discord.Object(id=before)
        if after:
            kwargs["after"] = discord.Object(id=after)
            kwargs["oldest_first"] = True
        try:
            msgs = [m async for m in ch.history(**kwargs)]
        except discord.Forbidden:
            raise BackendError(403, "forbidden", "you can't read this channel's history")
        msgs.sort(key=lambda m: m.id)
        return [self.render(m) for m in msgs]

    async def send(self, channel_id: int, content: str, nonce: str | None, reply_to: int | None) -> dict:
        ch = self._channel(channel_id)
        ref = None
        if reply_to:
            ref = discord.MessageReference(message_id=reply_to, channel_id=channel_id, fail_if_not_exists=False)
        try:
            m = await ch.send(
                content,
                nonce=nonce,
                reference=ref,
                mention_author=False,
                # Never let a phone typo mass-ping a server.
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False),
            )
        except discord.Forbidden:
            raise BackendError(403, "forbidden", "you can't send messages here")
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        return self.render(m)

    async def send_photo(self, channel_id: int, content: str, nonce: str | None, reply_to: int | None,
                         data: bytes, filename: str) -> dict:
        ch = self._channel(channel_id)
        ref = None
        if reply_to:
            ref = discord.MessageReference(message_id=reply_to, channel_id=channel_id, fail_if_not_exists=False)
        try:
            m = await ch.send(
                content or None,
                file=discord.File(io.BytesIO(data), filename=filename),
                nonce=nonce,
                reference=ref,
                mention_author=False,
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False),
            )
        except discord.Forbidden:
            raise BackendError(403, "forbidden", "you can't send pictures here")
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        return self.render(m)

    async def edit(self, channel_id: int, message_id: int, content: str) -> dict:
        pm = self._channel(channel_id).get_partial_message(message_id)
        try:
            m = await pm.edit(
                content=content,
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False),
            )
        except discord.NotFound:
            raise BackendError(404, "unknown_message")
        except discord.Forbidden:
            raise BackendError(403, "forbidden", "you can't edit this message")
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        return self.render(m)

    async def delete(self, channel_id: int, message_id: int) -> None:
        pm = self._channel(channel_id).get_partial_message(message_id)
        try:
            await pm.delete()
        except discord.NotFound:
            pass  # already gone: that's what was asked
        except discord.Forbidden:
            raise BackendError(403, "forbidden", "you can't delete this message")
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])

    async def react(self, channel_id: int, message_id: int, emoji: str, on: bool) -> None:
        pm = self._channel(channel_id).get_partial_message(message_id)
        try:
            if on:
                await pm.add_reaction(emoji)
            else:
                await pm.remove_reaction(emoji, self.client.user)
        except discord.NotFound:
            raise BackendError(404, "unknown_message")
        except discord.Forbidden:
            raise BackendError(403, "forbidden", "you can't react here")
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])

    async def set_status(self, status: str) -> None:
        try:
            # edit_settings (the default) saves it to the account, like the official
            # clients do, so it sticks across sessions and devices.
            await self.client.change_presence(status=discord.Status(status))
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])

    async def mentions(self, before: int | None, limit: int) -> MentionsPage:
        try:
            found = [m async for m in self.client.recent_mentions(
                limit=limit, before=discord.Object(id=before) if before else discord.utils.MISSING)]
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        out = []
        for m in found:
            ch = self.client.get_channel(m.channel.id)
            if ch is not None and self._readable(ch):
                out.append(self.render(m))
        return MentionsPage(out, len(found), str(found[-1].id) if found else "")

    async def emojis(self, guild_id: int) -> list[dict]:
        # From the gateway's cache: no request to Discord for opening the picker.
        g = self.client.get_guild(guild_id)
        if g is None:
            return []
        return [{"name": e.name, "id": e.id, "animated": e.animated, "available": e.available} for e in g.emojis]

    async def forward(self, channel_id: int, message_id: int, to_channel: int, nonce: str | None) -> dict:
        src, dst = self._channel(channel_id), self._channel(to_channel)
        # Message.forward() by hand, so the phone's nonce goes to Discord like a normal send.
        ref = src.get_partial_message(message_id).to_reference(
            fail_if_not_exists=True, type=discord.MessageReferenceType.forward)
        try:
            m = await dst.send(reference=ref, nonce=nonce)
        except discord.NotFound:
            raise BackendError(404, "unknown_message")
        except discord.Forbidden:
            raise BackendError(403, "forbidden", "you can't send messages there")
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        return self.render(m)

    async def pins(self, channel_id: int) -> list[dict]:
        ch = self._channel(channel_id)
        try:
            return [self.render(m) async for m in ch.pins(limit=50)]
        except discord.Forbidden:
            raise BackendError(403, "forbidden", "you can't see this channel's pins")
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])

    async def send_voice(self, channel_id: int, nonce: str | None, reply_to: int | None,
                         ogg: bytes, secs: float, waveform: str) -> dict:
        """Discord's voice-message flow: get an upload URL, PUT the OGG there, then post
        a message with flag IS_VOICE_MESSAGE (8192), duration and waveform."""
        from discord.http import Route

        ch = self._channel(channel_id)
        http = self.client.http
        try:
            slot = (await http.get_attachment_urls(
                channel_id, [{"filename": "voice-message.ogg", "file_size": len(ogg), "id": "0"}]))["attachments"][0]
            await http.upload_to_cloud(slot["upload_url"], ogg)
            payload = {
                "flags": 8192,
                "content": "",
                "attachments": [{"id": "0", "filename": "voice-message.ogg",
                                 "uploaded_filename": slot["upload_filename"],
                                 "duration_secs": secs, "waveform": waveform}],
            }
            if nonce:
                payload["nonce"] = nonce
            if reply_to:
                payload["message_reference"] = {"message_id": str(reply_to), "channel_id": str(channel_id),
                                                "fail_if_not_exists": False}
            data = await http.request(Route("POST", "/channels/{channel_id}/messages", channel_id=channel_id),
                                      json=payload)
        except discord.Forbidden:
            raise BackendError(403, "forbidden", "you can't send voice messages here")
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        except (KeyError, IndexError, TypeError):
            raise BackendError(502, "discord_error", "unexpected upload answer from Discord")
        return self.render(discord.Message(state=self.client._connection, channel=ch, data=data))

    async def gifs(self, query: str) -> list[dict]:
        """Discord's own GIF search (Tenor), as the official clients use it."""
        from discord.http import Route

        params = {"media_format": "mp4", "provider": "tenor", "locale": "en-US"}
        try:
            if query:
                params["q"] = query
                data = await self.client.http.request(Route("GET", "/gifs/search"), params=params)
            else:
                data = await self.client.http.request(Route("GET", "/gifs/trending-gifs"), params=params)
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        return data if isinstance(data, list) else []

    async def guild_threads(self, guild_id: int) -> list[dict]:
        """Active threads of a guild: GET /guilds/{id}/threads/active (no pagination, id desc).
        Verified against discord-userdoccers threads/channel docs (docs/VERIFY-LIVE.md)."""
        from discord.http import Route

        if not self._guild_ok(self.client.get_guild(guild_id)):
            return []
        try:
            data = await self.client.http.request(
                Route("GET", "/guilds/{guild_id}/threads/active", guild_id=guild_id))
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        return [t for t in (data.get("threads") or []) if isinstance(t, dict)]

    async def channel_threads(self, channel_id: int, archived: bool) -> list[dict]:
        """Threads of one channel: /threads/active, or /threads/archived/public when archived."""
        from discord.http import Route

        ch = self.client.get_channel(channel_id)
        if ch is None or not self._readable(ch):
            raise BackendError(404, "unknown_channel")
        try:
            if not archived:
                data = await self.client.http.request(
                    Route("GET", "/channels/{channel_id}/threads/active", channel_id=channel_id))
            else:
                data = await self.client.http.request(
                    Route("GET", "/channels/{channel_id}/threads/archived/public", channel_id=channel_id),
                    params={"limit": 50})
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        return [t for t in (data.get("threads") or []) if isinstance(t, dict)]

    async def create_thread(self, channel_id: int, message_id: int, name: str) -> dict:
        """The official client's "Create Thread" on a message (POST .../messages/{id}/threads)."""
        ch = self._channel(channel_id)
        return await self._creating(self.client.http.start_thread_with_message(
            ch.id, message_id, name=name, auto_archive_duration=1440, location="Message"),
            "you can't start threads here")

    @staticmethod
    async def _creating(call, refused: str):
        """Await a call that makes a thread. Only a 4xx says for sure that nothing was made."""
        try:
            return await call
        except discord.Forbidden:
            raise BackendError(403, "forbidden", refused)
        except discord.HTTPException as e:
            if e.status < 500:
                raise BackendError(502, "discord_error", str(e.text or e)[:200])
        except (OSError, asyncio.TimeoutError, aiohttp.ClientError):
            pass
        raise BackendError(502, "unconfirmed", "it may have been posted: check before trying again")

    async def create_post(self, channel_id: int, name: str, content: str, tag: str | None) -> dict:
        ch = self._channel(channel_id)
        if not isinstance(ch, discord.ForumChannel):
            raise BackendError(404, "unknown_channel")
        tags = [t for t in ch.available_tags if str(t.id) == tag]
        if tag and not tags:
            raise BackendError(400, "unknown_tag", "that tag is gone: refresh the forum")
        made = await self._creating(ch.create_thread(
            name=name, content=content, applied_tags=tags,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True),
        ), "you can't post here")
        t = made.thread
        return {"id": str(t.id), "name": t.name, "type": 11, "parent_id": ch.id, "guild_id": ch.guild.id,
                "message_count": 0, "member_count": 1, "last_message_id": str(made.message.id),
                "applied_tags": [str(x.id) for x in t.applied_tags], "thread_metadata": {}}

    async def forum_posts(self, channel_id: int, sort: int, tag: str | None, cursor: int) -> dict:
        """A forum channel's posts: GET /channels/{id}/threads/search with sort_order
        (0 = latest activity, 1 = creation date), optional tags filter, offset paging.
        Also returns the forum's available_tags so the phone can name applied tags."""
        from discord.http import Route

        ch = self.client.get_channel(channel_id)
        if ch is None or not self._readable(ch) or not isinstance(ch, discord.ForumChannel):
            raise BackendError(404, "unknown_channel")
        qs = "sort_order=" + ("0" if not sort else "1") + "&limit=25&offset=" + str(max(0, cursor))
        if tag:
            qs += "&tags=" + str(tag)
        try:
            data = await self.client.http.request(
                Route("GET", "/channels/{channel_id}/threads/search?" + qs, channel_id=channel_id))
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        threads = [t for t in (data.get("threads") or []) if isinstance(t, dict)]
        tags = []
        for t in (getattr(ch, "available_tags", None) or []):
            d = _tag_obj_to_dict(t)
            tags.append({"id": d["id"], "name": d["name"] or d["id"]})
        has_more = bool(data.get("has_more"))
        return {"tags": tags, "threads": threads, "more": has_more,
                "next": max(0, cursor) + len(threads) if has_more else None}

    async def ack(self, channel_id: int, message_id: int) -> None:
        ch = self.client.get_channel(channel_id)
        if ch is not None and self._readable(ch):
            await ch.read_state.ack(message_id)

    async def mark_unread(self, channel_id: int, target_ack_id: int) -> None:
        """Read-states ack with manual=true: moves the read marker backwards, so the
        channel shows unread from that point (verified: userdoccers read-state docs)."""
        from discord.http import Route

        if self.client.get_channel(channel_id) is None or not self._readable(self.client.get_channel(channel_id)):
            raise BackendError(404, "unknown_channel")
        try:
            await self.client.http.request(
                Route("POST", "/channels/{channel_id}/read-states/ack", channel_id=channel_id),
                json={"message_id": str(target_ack_id), "manual": True},
            )
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])

    async def attachment(self, channel_id: int, message_id: int, idx: int) -> dict:
        """One attachment of a cached/fetched message, as /attachment metadata."""
        ch = await self._achan(channel_id)   # REST fallback: archived threads aren't gateway-cached
        try:
            m = await ch.fetch_message(message_id)
        except discord.HTTPException as e:
            raise BackendError(404, "unknown_message", str(e.text or e)[:200])
        atts = list(m.attachments)
        if idx < 0 or idx >= len(atts):
            raise BackendError(404, "unknown_attachment")
        a = atts[idx]
        return {"url": a.url, "name": a.filename, "size": a.size,
                "content_type": a.content_type or "application/octet-stream"}

    async def search(self, query: str, channel_id: int | None, guild_id: int | None,
                     author_id: int | None, has: str | None, offset: int) -> dict:
        """Message search (D6): GET /channels/{id}/messages/search, or /guilds/{id}/messages/search
        for guild-wide. Params verified against discord-userdoccers (docs/VERIFY-LIVE.md):
        content, author_id, has, pinned, limit 1..25, offset <= 9975."""
        from discord.http import Route

        params = {"content": query, "limit": 25, "offset": max(0, min(offset, 9975))}
        if author_id:
            params["author_id"] = str(author_id)
        if has:
            params["has"] = has
        if channel_id is not None:
            self._channel(channel_id)  # raises 404 unknown_channel when unreadable
            route = Route("GET", "/channels/{channel_id}/messages/search", channel_id=channel_id)
        else:
            g = self.client.get_guild(guild_id) if guild_id else None
            if not self._guild_ok(g):
                raise BackendError(404, "unknown_guild")
            route = Route("GET", "/guilds/{guild_id}/messages/search", guild_id=guild_id)
        try:
            data = await self.client.http.request(route, params=params)
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        hits = data.get("messages") or []
        out = []
        for entry in hits:
            raw = entry[0] if isinstance(entry, list) and entry else entry
            if not isinstance(raw, dict):
                continue
            try:
                ch = self.client.get_channel(int(raw.get("channel_id") or 0))
                if ch is None or not self._readable(ch):
                    continue  # never show hits from channels the phone can't open
                out.append(self.render(discord.Message(state=self.client._connection, channel=ch, data=raw)))
            except Exception:
                continue
        total = int(data.get("total_results") or 0)
        nxt = max(0, min(offset, 9975)) + len(hits)
        return {"messages": out, "total": total, "next": nxt if nxt < total else None}

    async def user_profile(self, user_id: int, guild_id: int | None) -> dict:
        """Profile card (D6): GET /users/{id}/profile (bio + mutual guilds, capped at 10),
        the guild member's roles (capped) and presence when the gateway has it. Verified
        endpoint, docs/VERIFY-LIVE.md."""
        from discord.http import Route

        try:
            data = await self.client.http.request(Route("GET", "/users/{user_id}/profile", user_id=user_id))
        except discord.HTTPException as e:
            if e.status == 404:
                raise BackendError(404, "unknown_user")
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        u = data.get("user") or {}
        r = self._resolvers(self.client.get_guild(guild_id) if guild_id else None)
        bio_raw = (data.get("user") or {}).get("bio") or ""
        avatar_hash = u.get("avatar")
        if avatar_hash:
            avatar_url = "https://cdn.discordapp.com/avatars/%d/%s.png" % (user_id, avatar_hash)
        else:
            avatar_url = "https://cdn.discordapp.com/embed/avatars/%d.png" % ((user_id >> 22) % 6)
        roles, status = [], None
        if guild_id:
            g = self.client.get_guild(guild_id)
            if self._guild_ok(g):
                member = g.get_member(user_id)
                if member is None:
                    try:
                        member = await g.fetch_member(user_id)
                    except discord.HTTPException:
                        member = None
                if member is not None:
                    roles = sorted(
                        ({"id": str(ro.id), "name": ro.name, "color": str(ro.colour) if ro.colour else None}
                          for ro in member.roles if not ro.is_default()),
                        key=lambda x: x["name"].lower())[:12]
                    try:
                        status = str(member.status) if member.status is not None else None
                    except Exception:
                        status = None
        mutual = [{"id": str(g.get("id")), "name": str(g.get("name") or "?")}
                  for g in (data.get("mutual_guilds") or [])][:10]
        return {
            "id": str(user_id),
            "name": u.get("global_name") or u.get("username") or "?",
            "username": u.get("username") or "?",
            "avatar": media_path(avatar_url, 80, circle=True),
            "bio": snippet(to_text(bio_raw, r), 280),
            "bot": bool(u.get("bot")),
            "status": status,
            "roles": roles,
            "mutual": mutual,
            "guild": str(guild_id) if guild_id else None,
        }

    async def open_dm(self, user_id: int) -> dict | None:
        """Open or create a DM (D6): POST /users/@me/channels {recipient_id}; Discord
        returns the existing channel when there is one. Verified, docs/VERIFY-LIVE.md."""
        from discord.http import Route

        try:
            data = await self.client.http.request(
                Route("POST", "/users/@me/channels"), json={"recipient_id": str(user_id)})
        except discord.HTTPException as e:
            if e.status in (400, 404):
                return None
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        ch = self.client.get_channel(int(data.get("id") or 0))
        if ch is None:  # not in cache yet: build a DMChannel from the raw payload
            ch = discord.DMChannel(me=self.client.user, state=self.client._connection, data=data)
        return self._chan(ch)

    async def mutes(self, guild_ids: list[int]) -> dict:
        """Synced mutes (D7): GET /users/@me/guilds/{id}/settings per guild (capped by the
        caller) — guild `muted` + `mute_config.end_time`, and `channel_overrides` entries
        that mute a channel. Verified, docs/VERIFY-LIVE.md."""
        from discord.http import Route

        guilds, channels = {}, {}
        for gid in guild_ids[:30]:
            g = self.client.get_guild(gid)
            if not self._guild_ok(g):
                continue
            try:
                data = await self.client.http.request(
                    Route("GET", "/users/@me/guilds/{guild_id}/settings", guild_id=gid))
            except discord.HTTPException:
                continue  # one guild's settings failing must not hide the rest
            muted = bool(data.get("muted"))
            until = None
            mc = data.get("mute_config") or {}
            if mc.get("end_time"):
                until = str(mc["end_time"])
            guilds[str(gid)] = {"muted": muted, "until": until}
            for ov in data.get("channel_overrides") or []:
                if isinstance(ov, dict) and ov.get("muted"):
                    channels[str(ov.get("channel_id"))] = {"muted": True,
                                                           "until": str((ov.get("mute_config") or {}).get("end_time") or "") or None}
        return {"guilds": guilds, "channels": channels}

    async def set_mute(self, kind: str, id: int, guild_id: int | None, on: bool) -> dict:
        """Write a mute (D7): PATCH /users/@me/guilds/{gid}/settings with {muted} for a
        guild, or with channel_overrides [{channel_id, muted}] for a channel."""
        from discord.http import Route

        gid = guild_id if kind == "channel" else id
        body = {"muted": on} if kind == "guild" else {"channel_overrides": [{"channel_id": str(id), "muted": on}]}
        try:
            await self.client.http.request(
                Route("PATCH", "/users/@me/guilds/{guild_id}/settings", guild_id=gid), json=body)
        except discord.HTTPException as e:
            raise BackendError(502, "discord_error", str(e.text or e)[:200])
        return {"kind": kind, "id": str(id), "muted": on}

    async def typing(self, channel_id: int) -> None:
        ch = self._channel(channel_id)
        try:
            await ch.typing()  # one-shot trigger (lasts ~10 s on Discord's side)
        except discord.HTTPException:
            pass


def _named(fn, name):
    async def handler(*a, **k):
        return await fn(*a, **k)

    handler.__name__ = name
    return handler
