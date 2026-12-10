"""Turns OpenWA message/chat objects into the small shapes the phone uses."""

from __future__ import annotations

import json

from typing import Any

SHOWN_KINDS = {"individual", "group"}
ACK_ORDER = {"": 0, "pending": 1, "sent": 2, "delivered": 3, "read": 4, "failed": 5}

_LABELS = {
    "video": "Video",
    "document": "Document",
    "location": "Location",
    "contact": "Contact",
    "poll": "Poll",
    "call": "Call",
    "order": "Order",
    "product": "Product",
    "masked": "Message",
    "unknown": "Message",
}


def phone_type(wa_type: str) -> str:
    if wa_type in ("text", "image", "sticker"):
        return wa_type
    if wa_type in ("audio", "voice"):
        return "audio"
    return "other"


def label(wa_type: str, body: str = "", filename: str = "") -> str:
    """Text shown for messages the phone can't render natively, and for chat-list snippets."""
    if wa_type == "revoked":
        return "This message was deleted"
    if wa_type == "image":
        return body or "Photo"
    if wa_type == "sticker":
        return "Sticker"
    if wa_type in ("audio", "voice"):
        return "Voice message" if wa_type == "voice" else "Audio"
    if wa_type == "text":
        return body
    name = _LABELS.get(wa_type, "Message")
    extra = filename or body
    return f"[{name}: {extra}]" if extra else f"[{name}]"


def snippet(phone_t: str, body: str) -> str:
    """Chat-list preview for a stored message (phone type + stored body)."""
    if phone_t in ("text", "other"):
        return body
    return label({"audio": "voice"}.get(phone_t, phone_t), body)


def number_of(jid: str) -> str:
    user = jid.split("@", 1)[0].split(":", 1)[0]
    return "+" + user if user.isdigit() else user


def initials(name: str) -> str:
    words = [w for w in name.replace("+", " ").split() if w]
    if not words or not any(c.isalpha() for c in name):
        return "#"
    letters = [w[0] for w in words if w[0].isalnum()]
    return ("".join(letters[:2]) or "#").upper()


def location_text(loc: dict[str, Any]) -> str:
    """A shared location as text the phone can use: the place, then a map link the bubble makes
    tappable (the N8's browser opens it). Never the message body: whatsapp-web.js puts the map
    thumbnail there as base64."""
    try:
        lat, lng = float(loc["latitude"]), float(loc["longitude"])
    except (KeyError, TypeError, ValueError):
        return "[Location]"
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return "[Location]"
    place = " - ".join(str(loc[k]).strip() for k in ("description", "address") if str(loc.get(k) or "").strip())
    head = f"Location: {place[:200]}" if place else "Location"
    return f"{head}\nhttps://maps.google.com/?q={lat:.6f},{lng:.6f}"


def contact_text(vcard: str) -> str:
    """A shared contact card (vCard) as its name and phone numbers, which the bubble makes tappable."""
    card = contact_card(vcard)
    if not card:
        return "[Contact]"
    return "\n".join([f"Contact: {card['name']}" if card["name"] else "Contact"] + card["numbers"])


VIEW_ONCE_TEXT = "View once message: open it on your phone"
MAX_POLL_OPTIONS = 12


def _size(media: dict[str, Any]) -> int:
    try:
        return max(0, int(media.get("sizeBytes") or media.get("filesize") or media.get("size") or 0))
    except (TypeError, ValueError):
        return 0


def contact_card(vcard: str) -> dict[str, Any] | None:
    """{name, numbers} from a vCard, or None when it holds neither."""
    name, tels = "", []
    for line in vcard.replace("\r\n", "\n").split("\n"):
        key, _, value = line.partition(":")
        key = key.split(";", 1)[0].strip().upper()
        value = value.strip()
        if key == "FN" and value and not name:
            name = value[:100]
        elif key.endswith("TEL") and value and len(tels) < 5:
            tels.append(value[:40])
    return {"name": name, "numbers": tels} if name or tels else None


def extra_of(m: dict[str, Any], wa_type: str) -> dict[str, Any]:
    """The structured part of a message the phone can show as its own row (W5), all optional.

    VERIFY-LIVE: field names from OpenWA's SDK types (media.sizeBytes/filename/mimetype, location.*,
    poll.{name,options,allowMultipleAnswers}, mentionedIds, ephemeralDuration). isViewOnce/viewOnce and
    isGif/gifPlayback are guesses: OpenWA's Baileys mapper unwraps view-once and has no GIF flag."""
    media = m.get("media") or {}
    out: dict[str, Any] = {}
    if m.get("isViewOnce") or m.get("viewOnce"):
        return {"kind": "viewonce"}
    mime = str(media.get("mimetype") or "")
    if wa_type == "video" or (wa_type == "image" and mime == "image/gif"):
        gif = bool(m.get("isGif") or m.get("gifPlayback") or mime == "image/gif")
        out["kind"] = "gif" if gif else "video"
        out["video"] = {"size": _size(media), "gif": gif}
        try:
            secs = int(media.get("seconds") or media.get("duration") or 0)
            if secs > 0:
                out["video"]["secs"] = secs
        except (TypeError, ValueError):
            pass
    elif wa_type == "document":
        name = str(media.get("filename") or "").replace("/", "_").replace("\\", "_").strip()[:120] or "file"
        out["kind"] = "file"
        out["file"] = {"name": name, "size": _size(media), "mime": mime[:80]}
    elif wa_type == "location":
        loc = m.get("location") or {}
        try:
            lat, lon = float(loc["latitude"]), float(loc["longitude"])
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                label = " - ".join(str(loc[k]).strip() for k in ("description", "address")
                                   if str(loc.get(k) or "").strip())[:200]
                out["kind"] = "location"
                out["location"] = {"lat": round(lat, 6), "lon": round(lon, 6), "label": label}
        except (KeyError, TypeError, ValueError):
            pass
    elif wa_type in ("contact", "vcard"):
        card = contact_card(m.get("body") or "")
        if card:
            out["kind"] = "contact"
            out["contact"] = card
    elif wa_type == "poll":
        poll = m.get("poll") or {}
        q = str(poll.get("name") or "").strip()[:300]
        options = [str(o)[:100] for o in (poll.get("options") or []) if str(o).strip()][:MAX_POLL_OPTIONS]
        if q and options:
            out["kind"] = "poll"
            out["poll"] = {"q": q, "options": options, "multi": bool(poll.get("allowMultipleAnswers"))}
    mentioned = [j for j in (m.get("mentionedIds") or []) if isinstance(j, str) and "@" in j][:20]
    if mentioned:
        out["mentions"] = mentioned
    try:
        eph = int(m.get("ephemeralDuration") or 0)
        if eph > 0:
            out["ephemeral"] = eph
    except (TypeError, ValueError):
        pass
    return out


def message_row(m: dict[str, Any]) -> dict[str, Any]:
    """OpenWA message (history item or webhook data) -> DB row fields.

    VERIFY-LIVE: type names, media.mimetype/filename, contact.pushName, quotedMessage.body, author in groups,
    location.latitude/longitude, vCard bodies. All inferred from OpenWA docs and the fake gateway."""
    wa_type = m.get("type") or "unknown"
    media = m.get("media") or {}
    contact = m.get("contact") or {}
    body = m.get("body") or ""
    t = phone_type(wa_type)
    extra = extra_of(m, wa_type)
    if extra.get("kind") == "viewonce":
        # Never kept: no media saved, no text shown; WhatsApp only opens these on the main phone.
        t, body = "other", VIEW_ONCE_TEXT
    elif wa_type == "location":
        body = location_text(m.get("location") or {})
    elif wa_type in ("contact", "vcard") and body.lstrip().upper().startswith("BEGIN:VCARD"):
        body = contact_text(body)
    elif wa_type == "poll" and extra.get("poll"):
        body = "Poll: " + extra["poll"]["q"]
    elif t == "other":
        body = label(wa_type, body if wa_type != "revoked" else "", media.get("filename") or "")
    quoted = (m.get("quotedMessage") or {}).get("body") or ""
    from_me = bool(m.get("fromMe"))
    sender = m.get("from") or ""
    # In a group "from" is the group itself; only "author" names the person.
    author = m.get("author") or ("" if from_me or sender.endswith("@g.us") else sender)
    author_name = contact.get("name") or contact.get("pushName") or contact.get("shortName") or ""
    return {
        "id": m["id"],
        "chat_id": m.get("chatId") or (m.get("to") if from_me else m.get("from")) or "",
        "from_me": 1 if from_me else 0,
        "author": author,
        "author_name": author_name,
        "type": t,
        "body": body[:8000],
        "ts": int(m.get("timestamp") or 0),
        "ack": "sent" if from_me else "",
        "mime": media.get("mimetype") or "",
        "quoted": quoted[:300],
        "extra": json.dumps(extra, separators=(",", ":")) if extra else "",
    }


def message_out(r: Any) -> dict[str, Any]:
    """DB row -> phone JSON."""
    out = {
        "id": r["id"],
        "chat": r["chat_id"],
        "me": bool(r["from_me"]),
        "type": r["type"],
        "body": r["body"],
        "ts": r["ts"],
    }
    if r["from_me"]:
        out["ack"] = r["ack"] or "sent"
    else:
        out["author"] = r["author_name"] or (number_of(r["author"]) if "@g.us" in r["chat_id"] else "")
    if r["client_id"]:
        out["client_id"] = r["client_id"]
    if r["quoted"]:
        out["quoted"] = r["quoted"]
    if r["edited"]:
        out["edited"] = True
    reactions = reactions_out(r["reactions"])
    if reactions:
        out["reactions"] = reactions
    keys = r.keys()
    extra = _json(r["extra"]) if "extra" in keys else {}
    for k in ("kind", "video", "file", "location", "contact", "poll", "ephemeral"):
        if k in extra:
            out[k] = extra[k]
    if extra.get("mentions_me"):
        out["mentions_me"] = True
    if "starred" in keys and r["starred"]:
        out["starred"] = True
    preview = _json(r["preview"]) if "preview" in keys else {}
    if preview.get("title"):
        out["preview"] = {k: preview[k] for k in ("url", "title", "desc", "thumb") if preview.get(k)}
    return out


def _json(raw: str) -> dict[str, Any]:
    try:
        v = json.loads(raw or "{}")
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def reactions_out(raw: str) -> list[dict[str, Any]]:
    """{reactor: emoji} -> [{"e": emoji, "n": count, "me": bool}], most used first."""
    try:
        by = json.loads(raw or "{}")
    except ValueError:
        return []
    out: dict[str, dict[str, Any]] = {}
    for who, emoji in by.items():
        if not emoji:
            continue
        g = out.setdefault(emoji, {"e": emoji, "n": 0, "me": False})
        g["n"] += 1
        g["me"] = g["me"] or who == "me"
    return sorted(out.values(), key=lambda g: -g["n"])


def chat_out(r: Any) -> dict[str, Any]:
    name = r["name"] or number_of(r["id"])
    return {
        "id": r["id"],
        "name": name,
        "initials": initials(name),
        "group": r["kind"] == "group",
        "snippet": r["snippet"],
        "snippet_type": r["snippet_type"],
        "snippet_me": bool(r["snippet_from_me"]),
        "ts": r["ts"],
        "unread": max(r["unread"], r["marked_unread"] if "marked_unread" in r.keys() else 0, 0),
        "muted": bool(r["muted"]),
        "archived": bool(r["archived"]),
    }


MAX_MEMBERS = 256


def group_out(info: dict, own_number: str) -> dict:
    """GroupInfo from OpenWA -> what the group info page shows: admins first, then names A-Z, you last
    among equals. A member without a name shows as their number, as WhatsApp itself does."""
    members = []
    for p in info.get("participants") or []:
        jid = str(p.get("id") or "")
        number = str(p.get("number") or jid.split("@", 1)[0].split(":", 1)[0])
        if not number:
            continue
        me = bool(own_number) and number == own_number
        name = "You" if me else (str(p.get("name") or "").strip()[:60] or "+" + number)
        members.append({"name": name, "initials": initials(name), "admin": bool(p.get("isAdmin") or p.get("isSuperAdmin")),
                        "owner": bool(p.get("isSuperAdmin")), "me": me})
    members.sort(key=lambda m: (not m["admin"], m["me"], m["name"].lower()))
    out = {"name": str(info.get("name") or "")[:100], "desc": str(info.get("description") or "")[:2000],
           "count": len(members), "members": members[:MAX_MEMBERS]}
    try:
        created = int(info.get("createdAt") or 0)
        if created > 0:
            out["created"] = created
    except (TypeError, ValueError):
        pass
    if info.get("isAnnounce") or info.get("announce"):
        out["announce"] = True  # only admins can send
    return out
