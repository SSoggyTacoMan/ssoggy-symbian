"""Opt-in recording of what OpenWA really sends, for turning into test fixtures later.

Off unless RELAY_RECORD_DIR is set. Then every OpenWA REST reply and every webhook the relay
receives is written, **redacted** (redact.Redactor: phone numbers swapped for stable stand-ins,
names and message text replaced, secrets, QR data and media bytes dropped), one JSON object per
line, to RELAY_RECORD_DIR/openwa-YYYYMMDD.jsonl. Meant for the owner's live session in
docs/VERIFY-LIVE.md; tools/record_openwa.py checks the files and turns them into fixtures.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .redact import Redactor

# OpenWA paths carry session ids, chat ids and message ids: keep the route, not the values.
_PATH_PARTS = [
    (re.compile(r"/sessions/[^/]+"), "/sessions/{sid}"),
    (re.compile(r"/(messages|contacts|groups)/[^/]+@[^/]+"), r"/\1/{chat}"),
    (re.compile(r"/(messages/\{chat\})/[^/]+/media"), r"/\1/{msg}/media"),
    (re.compile(r"/webhooks/[^/]+"), "/webhooks/{hook}"),
]


def route_of(path: str) -> str:
    path = unquote(path)  # the client quotes ids ("%40c.us")
    for rx, sub in _PATH_PARTS:
        path = rx.sub(sub, path)
    return path


class Recording:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.folder.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.folder, 0o700)  # chat content, redacted but still private
        except OSError:
            pass
        self.redactor = Redactor()
        self.lock = threading.Lock()

    def _write(self, entry: dict[str, Any]) -> None:
        line = json.dumps(entry, separators=(",", ":"), ensure_ascii=False)
        name = self.folder / time.strftime("openwa-%Y%m%d.jsonl")
        with self.lock, name.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def rest(self, method: str, path: str, status: int, body: Any, content_type: str = "") -> None:
        """One OpenWA REST reply. Binary replies (media, pictures) are recorded as their size only."""
        if not content_type.startswith("application/json"):
            body = {"[bytes]": len(body) if isinstance(body, (bytes, bytearray)) else 0, "content_type": content_type}
        self._write({"t": int(time.time()), "kind": "rest", "method": method, "route": self.redactor.string(route_of(path)),
                     "status": status, "body": self.redactor.walk(body)})

    def hook(self, event: str, payload: Any) -> None:
        self._write({"t": int(time.time()), "kind": "hook", "event": event, "body": self.redactor.walk(payload)})
