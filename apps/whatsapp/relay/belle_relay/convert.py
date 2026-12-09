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
    name, tels = "", []
    for line in vcard.replace("\r\n", "\n").split("\n"):
        key, _, value = line.partition(":")
        key = key.split(";", 1)[0].strip().upper()
        value = value.strip()
        if key == "FN" and value and not name:
            name = value
        elif key.endswith("TEL") and value and len(tels) < 5:
            tels.append(value)
    if not name and not tels:
        return "[Contact]"
    return "\n".join([f"Contact: {name[:100]}" if name else "Contact"] + [t[:40] for t in tels])


def message_row(m: dict[str, Any]) -> dict[str, Any]:
    """OpenWA message (history item or webhook data) -> DB row fields.

    VERIFY-LIVE: type names, media.mimetype/filename, contact.pushName, quotedMessage.body, author in groups,
    location.latitude/longitude, vCard bodies. All inferred from OpenWA docs and the fake gateway."""
    wa_type = m.get("type") or "unknown"
    media = m.get("media") or {}
    contact = m.get("contact") or {}
    body = m.get("body") or ""
    t = phone_type(wa_type)
    if wa_type == "location":
        body = location_text(m.get("location") or {})
    elif wa_type in ("contact", "vcard") and body.lstrip().upper().startswith("BEGIN:VCARD"):
        body = contact_text(body)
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
    return out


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
    }
