"""Turn Slack messages into phone-friendly JSON.

Two text outputs per message:
  text  plain text (copy, previews, notification snippets): entities resolved, markup removed
  html  the tiny subset of HTML that Qt Quick 1.1's Text.StyledText renders cheaply:
        <b>, <i>, <u>, <font color>, <br>. No tables, no images, no CSS, everything escaped.

The mrkdwn rules are a port of slacklet's Markdown.kt (feature/conversation): code fences
first and never re-parsed, then per line a `>` quote, then inline `code`, *bold*, ~strike~
and _italic_ (underscores inside words are not italics), nesting allowed. Slack's own
entities (<@U…>, <#C…|name>, <!here>, <!subteam^S…|@grp>, <url|label>) are resolved first, as
slacklet's Mappers.flattenMarkup does. Qt 4.7's StyledText has no strike-through, so ~text~
keeps its tildes and is dimmed.

Doing this on the relay, not the phone, is deliberate: regex-heavy parsing in QML's JS
engine on a 680 MHz ARM11 would cost frames during scroll. Direct mode has a JS port
(phone/qml/js/render.js) that must produce the same bytes (phone/tests/render_parity.py).
"""

from __future__ import annotations

import html as _html
import re
from itertools import islice
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import quote as _quote

from .ids import ts_cmp

try:  # Symbian fonts have no colour emoji; unicode emoji become :shortcodes:.
    import emoji as _emoji
except ImportError:  # pragma: no cover
    _emoji = None

# Colours: Slack's dark palette (slacklet core/designsystem Color.kt).
MENTION_COLOR = "#1d9bd1"   # sky blue, like Slack's mention chips
MENTION_ME_COLOR = "#e8912d"
CODE_COLOR = "#f2658b"      # raspberry, lifted to 7:1 on black (#e01e5a was 4.5:1)
LINK_COLOR = "#1d9bd1"
DIM_COLOR = "#8e9093"     # theme.js text3
EMOJI_COLOR = "#abadb0"   # theme.js text2
QUOTE_COLOR = "#abadb0"

ENTITY_RE = re.compile(r"<([^<>\n]{1,500})>")
FENCE_RE = re.compile(r"```([\s\S]*?)```")
INLINE_RE = re.compile(
    r"`([^`\n]+?)`"
    r"|\*([^*\n]+?)\*"
    r"|~([^~\n]+?)~"
    r"|(?<![\w`])_([^_\n]+?)_(?![\w`])"
)
SKIN_TONE_RE = re.compile(r":skin-tone-[2-6]:")
PERMALINK_RE = re.compile(r"https://[A-Za-z0-9-]+\.slack\.com/archives/([A-Z0-9]+)/p(\d{10,})(\?[^\s|>]*)?")
URL_RE = re.compile(r"(?:https?://|mailto:|tel:)[^\s<>|]+")
# A :shortcode: in text. Needs a letter, so clock times like 12:30:45 never match.
SHORTCODE_RE = re.compile(r"(?<!\w):((?=[a-z0-9_+'\-]*[a-z+])[a-z0-9_+'\-]{1,64}(?:::skin-tone-[2-6])?):(?![\w])")
# Emoji-only messages ("jumbomoji" in Slack) of at most this many are drawn as big images.
JUMBO_MAX = 3
JUMBO_SIZE = 40
# Workspace emoji the phone may draw inline in one message.
CUSTOM_MAX = 20
LINK_LABEL_MAX = 38
PH_BASE = 0xE000           # private-use placeholders for resolved entities
EMOJI_NAME_RE = re.compile(r"^[a-z0-9_+'\-]{1,80}(::skin-tone-[2-6])?$")

# Letter-avatar colours: slacklet's AvatarPalette, chosen deterministically by user id.
AVATAR_PALETTE = [
    "#1264a3", "#007a5a", "#e8912d", "#4a154b", "#167d8e",
    "#c05b8c", "#608813", "#de8969", "#921d21", "#112377",
]

SYSTEM_SUBTYPES = {
    "channel_join", "channel_leave", "channel_topic", "channel_purpose", "channel_name",
    "channel_archive", "channel_unarchive", "group_join", "group_leave", "group_topic",
    "group_purpose", "group_name", "pinned_item", "unpinned_item", "channel_convert_to_private",
}


def esc(s: str) -> str:
    return _html.escape(s, quote=True)


def demojize(text: str) -> str:
    if _emoji is None or not text:
        return text
    return _emoji.demojize(text, language="alias")


def emoji_char(name: str) -> str | None:
    """Slack shortcode (smile, +1, thumbsup::skin-tone-2) -> the unicode emoji, or None."""
    if _emoji is None:
        return None
    base = name.split("::", 1)[0]
    for lang in ("alias", "en"):
        ch = _emoji.emojize(":" + base + ":", language=lang)
        if ch != ":" + base + ":":
            return ch
    return None


def avatar_color(uid: str) -> str:
    h = 0
    for c in uid or "?":
        h = (h * 31 + ord(c)) & 0x7FFFFFFF
    return AVATAR_PALETTE[h % len(AVATAR_PALETTE)]


def snippet(text: str, n: int = 80) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


@dataclass
class Names:
    """How to show ids found in message text."""

    me: str = ""
    user: Callable[[str], "str | None"] = lambda _id: None
    channel: Callable[[str], "str | None"] = lambda _id: None
    # A workspace (custom) emoji name: the phone draws those as pictures from /emoji.
    emoji: Callable[[str], bool] = lambda _name: False


@dataclass
class _Entity:
    text: str
    html: str
    url: str | None = None
    mentions_me: bool = False
    broadcast: bool = False


def _font(color: str, inner: str) -> str:
    return '<font color="%s">%s</font>' % (color, inner)


def _user_entity(body: str, names: Names) -> _Entity:
    uid, _, label = body.partition("|")
    if names.me and uid == names.me:
        name = names.user(uid) or label or "you"
        return _Entity("@" + name, _font(MENTION_ME_COLOR, "<b>@%s</b>" % esc(name)), mentions_me=True)
    name = label or names.user(uid) or "someone"
    return _Entity("@" + name, _font(MENTION_COLOR, "@" + esc(name)))


def _channel_entity(body: str, names: Names) -> _Entity:
    cid, _, label = body.partition("|")
    name = label or names.channel(cid) or "channel"
    return _Entity("#" + name, _font(MENTION_COLOR, "#" + esc(name)))


def _special_entity(body: str) -> _Entity:
    inner, _, label = body.partition("|")
    if inner in ("here", "channel", "everyone"):
        return _Entity("@" + inner, _font(MENTION_ME_COLOR, "<b>@%s</b>" % inner), broadcast=True)
    if inner.startswith("subteam^"):
        name = label or "@group"
        if not name.startswith("@"):
            name = "@" + name
        return _Entity(name, _font(MENTION_COLOR, esc(name)))
    if inner.startswith("date^"):
        text = label or inner.split("^")[-1]
        return _Entity(text, esc(text))
    return _Entity(label or "", esc(label or ""))


def _entity(body: str, names: Names) -> _Entity | None:
    if body.startswith("@"):
        return _user_entity(body[1:], names)
    if body.startswith("#"):
        return _channel_entity(body[1:], names)
    if body.startswith("!"):
        return _special_entity(body[1:])
    m = re.match(r"^((?:https?://|mailto:|tel:)[^|]+)(?:\|(.*))?$", body, re.S)
    if m:
        url, label = m.group(1), m.group(2)
        shown = label if label else short_url(url)
        return _Entity(shown, _font(LINK_COLOR, "<u>%s</u>" % esc(shown)), url=url)
    return None


def short_url(url: str, n: int = LINK_LABEL_MAX) -> str:
    """How an unlabelled link is shown: no scheme or www., and long paths cut to fit one line
    on a 360 px screen ("nokia.slack.com/archives/C0SYMB…"). The tap still opens `url`."""
    s = re.sub(r"^(?:https?://|mailto:)", "", url)
    s = re.sub(r"^www\.", "", s).rstrip("/")
    if len(s) <= n:
        return s
    host, slash, rest = s.partition("/")
    if not slash or len(host) >= n - 4:
        return s[: n - 1] + "…"
    return host + "/" + rest[: n - len(host) - 2] + "…"


def dim_shortcodes(html: str) -> str:
    """Grey out :shortcodes: in already-escaped html: Symbian fonts have no colour emoji, so
    they stay text, but quiet text that doesn't fight the words around it."""
    return SHORTCODE_RE.sub(lambda m: _font(EMOJI_COLOR, m.group(0)), html)


def jumbo(text: str) -> list[str]:
    """Emoji names when the message is only 1..JUMBO_MAX emoji (skin tones kept), else []."""
    rest = SHORTCODE_RE.sub(" ", text or "")
    if rest.strip():
        return []
    names = [m.group(1) for m in SHORTCODE_RE.finditer(text or "")]
    return names if 0 < len(names) <= JUMBO_MAX else []


def custom_in(text: str, names: Names) -> list[str]:
    """The workspace emoji named in `text` (no skin tones, each once, at most CUSTOM_MAX)."""
    out: list[str] = []
    for m in SHORTCODE_RE.finditer(text or ""):
        n = m.group(1).split("::", 1)[0]
        if n not in out and names.emoji(n):
            out.append(n)
            if len(out) >= CUSTOM_MAX:
                break
    return out


def unescape(s: str) -> str:
    """Slack escapes exactly these three in message text."""
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


@dataclass
class Rendered:
    text: str
    html: str
    links: list[str] = field(default_factory=list)
    mentions_me: bool = False
    broadcast: bool = False


# why: one pass over Slack mrkdwn, mirrored by js/render.js; parity tests guard it
def mrkdwn(source: str, names: Names | None = None) -> Rendered:  # NOSONAR
    """Slack mrkdwn -> (plain text, StyledText html)."""
    names = names or Names()
    source = demojize(source or "")
    # Our placeholders must never come from the message itself.
    source = re.sub("[\ue000-\uf8ff]", "", source)
    entities: list[_Entity] = []
    links: list[str] = []

    def take(m: re.Match) -> str:
        ent = _entity(m.group(1), names)
        if ent is None:
            return m.group(0)
        entities.append(ent)
        if ent.url and ent.url not in links:
            links.append(ent.url)
        return chr(PH_BASE + len(entities) - 1)

    work = ENTITY_RE.sub(take, source)
    work = unescape(work)
    work = SKIN_TONE_RE.sub("", work)
    for m in URL_RE.finditer(work):  # bare URLs (rare: Slack wraps links itself)
        if m.group(0) not in links:
            links.append(m.group(0))

    def expand(s: str, as_html: bool) -> str:
        out = []
        for ch in s:
            o = ord(ch)
            if PH_BASE <= o < PH_BASE + len(entities):
                e = entities[o - PH_BASE]
                out.append(e.html if as_html else e.text)
            else:
                out.append(esc(ch) if as_html else ch)
        return "".join(out)

    def words(s: str, as_html: bool) -> str:  # text outside code: shortcodes dimmed
        return dim_shortcodes(expand(s, True)) if as_html else expand(s, False)

    def inline(s: str, as_html: bool) -> str:
        out = []
        cursor = 0
        for m in INLINE_RE.finditer(s):
            out.append(words(s[cursor:m.start()], as_html))
            code, bold, strike, italic = m.group(1), m.group(2), m.group(3), m.group(4)
            if code is not None:
                out.append(_font(CODE_COLOR, expand(code, True)) if as_html
                           else expand(code, False))
            elif bold is not None:
                out.append("<b>" + inline(bold, True) + "</b>" if as_html else inline(bold, False))
            elif strike is not None:
                out.append(_font(DIM_COLOR, "~%s~" % inline(strike, True)) if as_html
                           else inline(strike, False))
            else:
                out.append("<i>" + inline(italic, True) + "</i>" if as_html else inline(italic, False))
            cursor = m.end()
        out.append(words(s[cursor:], as_html))
        return "".join(out)

    def lines(s: str, as_html: bool) -> str:
        if not s:
            return ""
        out = []
        for i, line in enumerate(s.split("\n")):
            if i:
                out.append("<br>" if as_html else "\n")
            if line.startswith(">"):
                body = line[1:]
                if body.startswith(" "):
                    body = body[1:]
                if as_html:
                    out.append('<font color="%s">| </font><font color="%s">%s</font>'
                               % (DIM_COLOR, QUOTE_COLOR, inline(body, True)))
                else:
                    out.append("> " + inline(body, False))
            else:
                out.append(inline(line, as_html))
        return "".join(out)

    def render(as_html: bool) -> str:
        out = []
        cursor = 0
        for m in FENCE_RE.finditer(work):
            out.append(lines(work[cursor:m.start()], as_html))
            code = m.group(1).strip("\n")
            if as_html:
                out.append(_font(CODE_COLOR, expand(code, True).replace("\n", "<br>")))
            else:
                out.append(expand(code, False))
            cursor = m.end()
        out.append(lines(work[cursor:], as_html))
        return "".join(out)

    return Rendered(
        text=render(False).strip(),
        html=render(True),
        links=links,
        mentions_me=any(e.mentions_me for e in entities),
        broadcast=any(e.broadcast for e in entities),
    )


def plain(source: str, names: Names | None = None) -> str:
    return mrkdwn(source, names).text


def editable(source: str, names: Names | None = None) -> str:
    """Your own message as the edit box should show it: entities as @Name / #name / the
    URL, everything else (including *markup*) untouched."""
    names = names or Names()

    def sub(m: re.Match) -> str:
        body = m.group(1)
        if body.startswith(("http://", "https://", "mailto:")):
            return body.split("|", 1)[0]
        ent = _entity(body, names)
        return ent.text if ent else m.group(0)

    return unescape(ENTITY_RE.sub(sub, source or ""))


# ------------------------------------------------------------------ permalinks
def find_permalinks(text: str) -> list[dict]:
    """https://x.slack.com/archives/C123/p1700000000000100[?thread_ts=…] -> channel + ts.
    Port of slacklet core/model SlackPermalink.kt."""
    out = []
    for m in PERMALINK_RE.finditer(text or ""):
        digits = m.group(2)
        if len(digits) <= 6:
            continue
        ts = digits[:-6] + "." + digits[-6:]
        thread = None
        if m.group(3):
            for part in m.group(3)[1:].split("&"):
                if part.startswith("thread_ts="):
                    thread = part[len("thread_ts="):]
        out.append({"url": m.group(0), "channel": m.group(1), "ts": ts, "thread_ts": thread})
    return out


# ------------------------------------------------------------------ names
def mpim_name(name: str, max_named: int = 3) -> str:
    """mpdm-ann--bob--cy-1 -> "ann, bob, cy" (+N past three), as slacklet Conversation.displayName."""
    if not name.startswith("mpdm-"):
        return name
    core = name[len("mpdm-"):]
    if core.endswith("-1"):
        core = core[:-2]
    members = [p for p in core.split("--") if p]
    if not members:
        return name
    if len(members) <= max_named:
        return ", ".join(members)
    return ", ".join(members[:max_named]) + " +" + str(len(members) - max_named)


def group_name(name: str, names: dict[str, str], me_handle: str = "", max_named: int = 3) -> str:
    """A group DM's title the way Slack shows it: the other people's display names, without you.

    `names` maps Slack handles (the parts of "mpdm-ann--bob--me-1") to display names; a handle
    nobody knows yet stays as it is."""
    if not name.startswith("mpdm-"):
        return name
    core = name[len("mpdm-"):]
    if core.endswith("-1"):
        core = core[:-2]
    handles = [p for p in core.split("--") if p]
    others = [h for h in handles if h != me_handle] or handles
    if not others:
        return name
    shown = [names.get(h) or h for h in others]
    if len(shown) <= max_named:
        return ", ".join(shown)
    return ", ".join(shown[:max_named]) + " +" + str(len(shown) - max_named)


def user_name(user: dict | None) -> str:
    """Display name the way Slack shows it: profile display name, else real name, else handle."""
    if not user:
        return ""
    p = user.get("profile") or {}
    for v in (p.get("display_name"), p.get("real_name"), user.get("real_name"), user.get("name")):
        if v and str(v).strip():
            return str(v).strip()
    return user.get("id", "")


def emoji_img(name: str, size: int = 16) -> str:
    return "/emoji?name=" + _quote(name.split("::", 1)[0], safe="") + "&s=" + str(size)


def reactions(raw: list | None, me: str) -> list[dict]:
    out = []
    for r in raw or []:
        name = r.get("name") or ""
        if not EMOJI_NAME_RE.match(name):
            continue
        users = r.get("users") or []
        out.append({
            "key": name,
            "label": ":" + name + ":",
            "n": int(r.get("count") or len(users) or 0),
            "me": me in users,
            "img": emoji_img(name),
        })
    return out


def apply_reaction(rs: list[dict] | None, name: str, delta: int, mine: bool) -> list[dict]:
    """One reaction event applied to a message's reaction list (live updates)."""
    rs = [dict(r) for r in rs or []]
    for r in rs:
        if r["key"] == name:
            if mine and (delta > 0) == bool(r.get("me")):
                break  # our own change, already applied (the echo of an optimistic update)
            r["n"] = max(0, r["n"] + delta)
            if mine:
                r["me"] = delta > 0
            break
    else:
        if delta > 0:
            rs.append({"key": name, "label": ":" + name + ":", "n": 1, "me": mine, "img": emoji_img(name)})
    return [r for r in rs if r["n"] > 0]


# ------------------------------------------------------------------ messages
def media_path(url: str, size: int, circle: bool = False) -> str:
    return "/media?s=" + str(size) + "&u=" + _quote(url, safe="") + ("&shape=circle" if circle else "")


def letter_avatar_path(uid: str, name: str, size: int) -> str:
    return "/avatar?s=" + str(size) + "&id=" + _quote(uid or "", safe="") + "&name=" + _quote((name or "?")[:32], safe="")


def author_of(raw: dict, users: Callable[[str], "dict | None"]) -> dict:
    uid = raw.get("user") or raw.get("bot_id") or ""
    bot = bool(raw.get("bot_id")) or raw.get("subtype") == "bot_message"
    u = users(raw["user"]) if raw.get("user") else None
    name = user_name(u)
    if not name:
        bp = raw.get("bot_profile") or {}
        name = raw.get("username") or bp.get("name") or ("App" if bot else uid or "?")
    prof = (u or {}).get("profile") or {}
    icons = (raw.get("bot_profile") or {}).get("icons") or {}
    img = prof.get("image_72") or prof.get("image_48") or icons.get("image_72") or icons.get("image_48")
    if u and u.get("is_bot"):
        bot = True
    return {
        "id": uid,
        "name": name,
        "avatar": media_path(img, 32, circle=True) if img else letter_avatar_path(uid, name, 32),
        "color": "",
        "bot": bot,
    }


def file_info(f: dict) -> dict:
    mime = f.get("mimetype") or ""
    image = mime.startswith("image/") and mime != "image/svg+xml"
    thumb = f.get("thumb_360") or f.get("thumb_480") or (f.get("url_private") if image else None)
    full = f.get("thumb_720") or f.get("thumb_1024") or f.get("url_private")
    out = {
        "id": f.get("id") or "",
        "name": f.get("name") or f.get("title") or "file",
        "size": int(f.get("size") or 0),
        "image": bool(image and thumb),
        "w": int(f.get("thumb_360_w") or f.get("original_w") or 0),
        "h": int(f.get("thumb_360_h") or f.get("original_h") or 0),
    }
    if out["image"]:
        out["thumb"] = media_path(thumb, 240)
        out["full"] = media_path(full or thumb, 360)
    return out


def _embed_color(raw_color) -> str:
    color = str(raw_color or "")
    if color and not color.startswith("#"):
        color = "#" + color if re.match(r"^[0-9a-fA-F]{6}$", color) else ""
    return color


def _embeds(raw: dict, names: Names) -> list[dict]:
    out = []
    for a in raw.get("attachments") or []:
        if a.get("is_msg_unfurl"):
            continue  # a permalink: shown as the quote card instead
        title = a.get("title") or a.get("author_name") or ""
        text = a.get("text") or a.get("fallback") or ""
        if not (title or text):
            continue
        color = _embed_color(a.get("color"))
        out.append({"title": snippet(plain(title, names), 120), "text": snippet(plain(text, names), 300),
                    "color": color, "url": a.get("title_link") or a.get("from_url") or ""})
    return out[:3]


def system_text(raw: dict, author: str) -> str:
    st = raw.get("subtype")
    if st in ("channel_join", "group_join"):
        return author + " joined"
    if st in ("channel_leave", "group_leave"):
        return author + " left"
    if st in ("channel_topic", "group_topic"):
        return author + " set the topic: " + plain(raw.get("topic") or "")
    if st in ("channel_purpose", "group_purpose"):
        return author + " set the description: " + plain(raw.get("purpose") or "")
    if st in ("channel_name", "group_name"):
        return author + " renamed the channel to #" + (raw.get("name") or "")
    if st == "channel_archive":
        return author + " archived the channel"
    if st == "pinned_item":
        return author + " pinned a message"
    return ""


@dataclass
class MessageContext:
    channel: str
    guild: str
    me: str
    names: Names
    users: Callable[[str], "dict | None"]
    words: list[str] = field(default_factory=list)


def _highlighted(r: Rendered, text: str, words: list[str]) -> bool:
    if r.mentions_me or r.broadcast:
        return True
    if not words:
        return False
    low = text.lower()
    # lookarounds, not \b: a word ending in punctuation ("c++") has no boundary after it
    return any(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", low) for w in words)


def _thread_info(raw: dict, ts: str, thread_ts: str) -> dict | None:
    if not (raw.get("reply_count") and thread_ts == ts):
        return None
    latest = raw.get("latest_reply") or ""
    last_read = raw.get("last_read") or ""
    following = bool(raw.get("subscribed"))
    return {
        "ts": ts,
        "replies": int(raw.get("reply_count") or 0),
        "latest": latest,
        "following": following,
        "unread": following and bool(latest) and (not last_read or ts_cmp(latest, last_read) > 0),
        "users": list(islice(raw.get("reply_users") or [], 5)),
    }


def build_message(raw: dict, ctx: MessageContext) -> dict:
    """A Slack message object (conversations.history / replies / gateway `message`) -> the
    protocol's message object (docs/PROTOCOL.md)."""
    ts = raw.get("ts") or ""
    author = author_of(raw, ctx.users)
    r = mrkdwn(raw.get("text") or "", ctx.names)
    subtype = raw.get("subtype") or ""
    system = subtype in SYSTEM_SUBTYPES
    text, body_html = r.text, r.html
    if system:
        text = system_text(raw, author["name"]) or text
        body_html = esc(text)
    mine = bool(ctx.me) and raw.get("user") == ctx.me
    highlight = not mine and not system and _highlighted(r, text, ctx.words)
    thread_ts = raw.get("thread_ts") or ""
    thread = _thread_info(raw, ts, thread_ts)
    files = [file_info(f) for f in (raw.get("files") or []) if f.get("mode") != "tombstone"]
    if not text and files and not system:
        text = files[0]["name"]
    msg = {
        "id": ts,
        "ts": ts,
        "channel": ctx.channel,
        "guild": ctx.guild,
        "author": author,
        "text": text,
        "html": body_html,
        "edited": bool(raw.get("edited")),
        "mine": mine,
        "highlight": highlight,
        "system": system,
        "subtype": subtype,
        "app": author["bot"],
        "nonce": raw.get("client_msg_id") or None,
        "thread_ts": thread_ts if thread_ts and thread_ts != ts else "",
        "broadcast": subtype == "thread_broadcast",
        "thread": thread,
        "reply": None,
        "quote": None,
        "files": files,
        "attachments": [
            {"name": f["name"], "size": f["size"], "image": f["image"], "w": f["w"], "h": f["h"],
             **({"thumb": f["thumb"], "full": f["full"]} if f.get("thumb") else {})}
            for f in files
        ],
        "embeds": _embeds(raw, ctx.names),
        "reactions": reactions(raw.get("reactions"), ctx.me),
        "links": r.links[:5],
        "jumbo": [] if system else [emoji_img(n, JUMBO_SIZE) for n in jumbo(text)],
        "emoji": [] if system else custom_in(text, ctx.names),
        "permalinks": [p["url"] for p in find_permalinks(raw.get("text") or "")][:2],
    }
    if mine:
        msg["raw"] = editable(raw.get("text") or "", ctx.names)
    return msg


def quote_of(msg: dict, label: str) -> dict:
    """A resolved permalink, as the `quote` object on the message that links to it."""
    return {
        "channel": msg["channel"],
        "ts": msg["id"],
        "where": label,
        "author": msg["author"]["name"],
        "avatar": msg["author"]["avatar"],
        "text": snippet(msg["text"], 200),
    }
