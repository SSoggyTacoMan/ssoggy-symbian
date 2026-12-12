#!/usr/bin/env python3
"""Turn a live OpenWA session into test fixtures, without leaking anything.

The relay records when started with RELAY_RECORD_DIR set (belle_relay/record.py): every OpenWA REST
reply and webhook, already redacted. This tool works on those files:

  check DIR                  scan recordings for anything that still looks like a phone number, key,
                             secret or embedded media; exit 1 if something is found
  fixtures DIR OUT --version V
                             one example per (event, message type) and per REST route, as pretty JSON in
                             OUT/V/, ready for relay/tests (they say "recorded OpenWA vV", not "guessed")
  redact FILE                redact a JSON file captured by hand (e.g. copied from OpenWA's dashboard)
                             and print it

Typical owner session (docs/VERIFY-LIVE.md, step 0):

  # on the server, in gateway/.env:  RELAY_RECORD_DIR=/data/record
  docker compose up -d relay
  ... run the checklist on the phone ...
  docker compose cp relay:/data/record ./record
  python tools/record_openwa.py check ./record
  python tools/record_openwa.py fixtures ./record relay/tests/recorded --version 0.35.0

Remove RELAY_RECORD_DIR afterwards: recordings grow with every message.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "relay"))

from belle_relay.redact import KEEP_KEYS, LOCATION_KEYS, NAME_KEYS, TEXT_KEYS, Redactor  # noqa: E402

# What the redactor writes for a number: "1" then a zero-padded counter. Anything else of phone length leaks.
FAKE_NUMBER = re.compile(r"^\+?10{2,}\d{1,6}$")
NUMBER = re.compile(r"(?<![A-Za-z0-9.])\+?\d{7,15}(?![0-9])")
LEAKS = [
    ("relay key", re.compile(r"\bbc_[A-Za-z0-9_-]{12,}")),
    ("hex secret", re.compile(r"\b[0-9a-f]{32,}\b")),
    ("embedded media", re.compile(r"data:[a-z]+/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]{16,}")),
    ("long base64", re.compile(r"[A-Za-z0-9+/]{200,}={0,2}")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("credential", re.compile(r"(?i)\b(bearer|x-api-key|api[_-]?key|secret|signature|token)[\"']?\s*[:=]\s*[\"']?(?!\[redacted\])[^\s\"',;]{6,}")),
    ("coordinates", re.compile(r"-?\d{1,3}\.\d{3,}\s*,\s*-?\d{1,3}\.\d{3,}")),
    ("web address", re.compile(r"(?i)\b(?:https?|wss?)://(?!example\.com/redacted)[^\s\"'<>]+")),
]
# Free text is only allowed as the redactor's placeholders.
PLACEHOLDER = re.compile(r"^(\[text \d+\]|Name \d+|BEGIN:VCARD\n.*)$", re.S)
PHONE_KEYS = {"phone", "phonenumber", "number", "wid", "jid", "user"}  # numeric fields that can hold a number


def _strings(obj, key=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v, key)
    elif isinstance(obj, str):
        yield key, obj
    elif isinstance(obj, int) and not isinstance(obj, bool) and key.lower() in PHONE_KEYS:
        yield key, str(obj)


def _numbers(obj, key=""):
    """Location values that are still set."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _numbers(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from _numbers(v, key)
    elif key.lower() in LOCATION_KEYS and isinstance(obj, (int, float, str)) and not isinstance(obj, bool):
        try:
            yield key, float(obj)
        except ValueError:
            yield key, 1.0


def scan(entry) -> list[str]:
    found = []
    for key, s in _strings(entry):
        for what, rx in LEAKS:
            if rx.search(s):
                found.append(f"{what} under {key!r}")
        for m in NUMBER.finditer(s):
            if not FAKE_NUMBER.match(m.group(0)):
                found.append(f"phone-like number under {key!r}")
        k = key.lower()
        if k in KEEP_KEYS:
            continue
        if (k in TEXT_KEYS or k in NAME_KEYS or " " in s.strip()) and s and not PLACEHOLDER.match(s):
            found.append(f"free text under {key!r}")
    for key, v in _numbers(entry):
        if v != 0:
            found.append(f"location under {key!r}")
    return found


def entries(folder: Path):
    for f in sorted(folder.glob("*.jsonl")):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if line.strip():
                yield f, n, json.loads(line)


def cmd_check(args) -> int:
    bad = 0
    total = 0
    for f, n, e in entries(Path(args.dir)):
        total += 1
        for problem in scan(e):
            bad += 1
            print(f"{f.name}:{n}: {problem}")  # where, never the value itself
    print(f"{total} entries, {bad} problem(s)")
    return 1 if bad else 0


def cmd_fixtures(args) -> int:
    out = Path(args.out) / args.version
    out.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    written = 0
    for f, n, e in entries(Path(args.dir)):
        if scan(e):
            print(f"skipping {f.name}:{n}: failed the leak check")
            continue
        if e.get("kind") == "hook":
            data = (e.get("body") or {}).get("data") or {}
            name = f"hook-{e.get('event', 'unknown')}" + (f"-{data['type']}" if isinstance(data, dict) and data.get("type") else "")
        else:
            route = re.sub(r"[^a-z0-9]+", "-", e.get("route", "").lower()).strip("-")
            name = f"rest-{e.get('method', 'GET').lower()}-{route}-{e.get('status')}"
        if name in seen:
            continue
        seen.add(name)
        (out / f"{name}.json").write_text(json.dumps(e, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written += 1
    print(f"wrote {written} fixture(s) to {out}")
    return 0


def cmd_redact(args) -> int:
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    clean = Redactor().walk(data)
    problems = scan(clean)
    print(json.dumps(clean, indent=2, ensure_ascii=False))
    if problems:
        print("still suspicious: " + ", ".join(problems), file=sys.stderr)
        return 1
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("dir")
    c.set_defaults(fn=cmd_check)
    x = sub.add_parser("fixtures")
    x.add_argument("dir")
    x.add_argument("out")
    x.add_argument("--version", required=True, help="OpenWA version the recording came from, e.g. 0.35.0")
    x.set_defaults(fn=cmd_fixtures)
    r = sub.add_parser("redact")
    r.add_argument("file")
    r.set_defaults(fn=cmd_redact)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
