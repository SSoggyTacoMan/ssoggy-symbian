"""Keep secrets and phone numbers out of logs and recordings.

Two tools:
  * mask(text): for log lines. Digit runs that could be a phone number become "+31…78"-style
    stubs; relay keys, hex secrets and bearer values disappear.
  * Redactor: for recorded OpenWA payloads (tools/record_openwa.py). Walks JSON and replaces
    every phone number with a stable stand-in (the same number always gets the same stand-in, so a
    recorded conversation still hangs together), names and message text with placeholders, and
    drops secrets, QR data and media bytes. What stays is the *shape* of the payload: the part a
    fake gateway needs.
"""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

# 7+ digits, optionally behind a "+", not part of a longer word. Shorter runs (counts, ports,
# years, epoch milliseconds are longer but sit in numeric JSON fields, not text) are left alone.
_NUMBER = re.compile(r"(?<![A-Za-z0-9])\+?\d{7,15}(?![0-9])")
_RELAY_KEY = re.compile(r"\bbc_[A-Za-z0-9_-]{8,}")
_HEX_SECRET = re.compile(r"\b[0-9a-fA-F]{32,}\b")
_BEARER = re.compile(r"(?i)\b(bearer|x-api-key|api[_-]?key|secret|signature)([\"']?\s*[:=]\s*[\"']?)([^\s\"',;]+)")
_DATA_URL = re.compile(r"data:[a-z]+/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]+")
# Any web address: CDN links carry signed tokens in the query and ids in the path.
URL = re.compile(r"(?i)\b(?:https?|wss?)://[^\s\"'<>]+")
# "52.3702, 4.8952": a place written as text (a maps link's query, a caption, a log line).
COORDS = re.compile(r"-?\d{1,3}\.\d{3,}\s*,\s*-?\d{1,3}\.\d{3,}")
# What may stay under KEEP_KEYS: short enum-like words ("ready", "image", "audio/ogg; codecs=opus").
_ENUM = re.compile(r"^[A-Za-z0-9_./+:;= -]{0,48}$")


def _stub(digits: str) -> str:
    d = digits.lstrip("+")
    return ("+" if digits.startswith("+") else "") + d[:2] + "…" + d[-2:]


def mask(text: str) -> str:
    """For log lines: secrets out, phone numbers shortened to their first and last two digits."""
    text = _DATA_URL.sub("data:…", text)
    text = _BEARER.sub(lambda m: m.group(1) + m.group(2) + "[redacted]", text)
    text = _RELAY_KEY.sub("bc_[redacted]", text)
    text = _HEX_SECRET.sub("[redacted]", text)
    return _NUMBER.sub(lambda m: _stub(m.group(0)), text)


class MaskFilter(logging.Filter):
    """Masks every record of the relay's loggers before any handler sees it."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # a broken format string: let logging report it as usual
            return True
        record.msg, record.args = mask(msg), None
        return True


def install_log_mask(logger: logging.Logger) -> None:
    if not any(isinstance(f, MaskFilter) for f in logger.filters):
        logger.addFilter(MaskFilter())


# -- recordings --------------------------------------------------------------------------------

# Keys whose value is a secret or bulk bytes: dropped whatever they hold.
SECRET_KEYS = {"secret", "apikey", "api_key", "x-api-key", "authorization", "token", "password",
               "hook_secret", "qrcode", "qr", "pairingcode", "code", "signature", "x-openwa-signature"}
BYTES_KEYS = {"data", "base64", "thumbnail", "jpegthumbnail", "thumb", "file", "buffer"}
# Keys whose value is something a person wrote or is called: kept as a placeholder of the same kind.
TEXT_KEYS = {"body", "caption", "text", "lastmessage", "description", "address", "title", "quotedbody",
             "reaction_text", "filename", "vcard", "content", "comment", "message", "error", "reason",
             "conversation", "displayname", "about"}
NAME_KEYS = {"name", "pushname", "shortname", "notifyname", "verifiedname", "chatname", "formattedname",
             "subject", "author_name", "notify", "vname"}
# Where someone is: always replaced by 0.0, whatever the number.
LOCATION_KEYS = {"latitude", "longitude", "lat", "lng", "lon", "degreeslatitude", "degreeslongitude",
                 "location", "loc", "coords", "coordinates"}
KEEP_KEYS = {"type", "kind", "status", "event", "direction", "mimetype", "mediamimetype", "ack", "state",
             "content_type", "method"}


class Redactor:
    def __init__(self, salt: str = "") -> None:
        self.salt = salt
        self.numbers: dict[str, str] = {}
        self.names: dict[str, str] = {}

    def number(self, digits: str) -> str:
        """A stable fake number of the same length: 1 followed by a counter, never a real prefix."""
        d = digits.lstrip("+")
        if d not in self.numbers:
            n = len(self.numbers) + 1
            self.numbers[d] = ("1" + str(n).zfill(max(len(d) - 1, 6)))[: max(len(d), 7)]
        return ("+" if digits.startswith("+") else "") + self.numbers[d]

    def name(self, value: str) -> str:
        if not value:
            return value
        if value not in self.names:
            self.names[value] = f"Name {len(self.names) + 1}"
        return self.names[value]

    def text(self, value: str) -> str:
        if not value:
            return value
        # Keep what a parser could care about: a vCard stays a vCard, a link stays a link.
        if value.lstrip().upper().startswith("BEGIN:VCARD"):
            return "BEGIN:VCARD\nVERSION:3.0\nFN:Name\nTEL;type=CELL:+10000000000\nEND:VCARD"
        if re.match(r"https?://", value):
            return "https://example.com/redacted"
        return f"[text {len(value)}]"

    def string(self, value: str) -> str:
        """A string not under a known key: secrets dropped, links replaced, numbers swapped. Anything with a
        space in it reads like something a person wrote and becomes a text placeholder."""
        value = _DATA_URL.sub("data:…", value)
        value = URL.sub("https://example.com/redacted", value)
        value = COORDS.sub("0.0,0.0", value)
        value = _BEARER.sub(lambda m: m.group(1) + m.group(2) + "[redacted]", value)
        value = _RELAY_KEY.sub("bc_[redacted]", value)
        value = _HEX_SECRET.sub("[redacted]", value)
        value = _NUMBER.sub(lambda m: self.number(m.group(0)), value)
        if " " in value.strip():
            return f"[text {len(value)}]"
        return value

    def walk(self, obj: Any, key: str = "") -> Any:
        k = key.lower()
        if isinstance(obj, dict):
            return {kk: self.walk(v, kk) for kk, v in obj.items()}
        if isinstance(obj, list):
            return [self.walk(v, key) for v in obj]
        if isinstance(obj, str):
            if k in SECRET_KEYS:
                return "[redacted]" if obj else obj
            if k in BYTES_KEYS:
                return f"[bytes {len(obj)}]" if obj else obj
            if k in NAME_KEYS:
                return self.name(obj)
            if k in TEXT_KEYS:
                return self.text(obj)
            if k in KEEP_KEYS and _ENUM.match(obj) and not _NUMBER.search(obj):
                return obj
            if k in LOCATION_KEYS:
                return "0.0"
            return self.string(obj)
        if isinstance(obj, (int, float)) and not isinstance(obj, bool) and k in LOCATION_KEYS:
            return 0.0
        if isinstance(obj, int) and not isinstance(obj, bool) and 1_000_000 <= obj and k in ("phone", "phonenumber", "number"):
            return int(self.number(str(obj)))
        return obj


def fingerprint(text: str) -> str:
    """Short, non-reversible tag for a value that must be compared but never shown."""
    return hashlib.sha256(text.encode()).hexdigest()[:10]
