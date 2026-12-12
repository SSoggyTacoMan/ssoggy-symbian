"""A fake slack.com for the UI harness's direct-mode scenario.

Serves relay/tests/fake_slack.py (the relay tests' fake, same call shapes) on a local port,
with a little history so the screens have something to show. Never talks to Slack.

  python tools/uiharness/fake_slack_server.py PORT
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "relay" / "tests"))

from aiohttp import web  # noqa: E402
from fake_slack import FakeSlack, boot_responses  # noqa: E402


START = time.time()   # history is fixed at start, so every call sees the same ids
POSTED: dict[str, list[dict]] = {}   # what the phone sent, so history keeps showing it like Slack


def ts(ago_s: float) -> str:
    return "%.6f" % (START - ago_s)


def history(call) -> dict:
    ch = call.params.get("channel")
    if ch == "C0GENERAL":
        msgs = [
            {"type": "message", "user": "U0AINO", "text": "morning! the relay is off today, I'm on *direct mode*", "ts": ts(3600)},
            {"type": "message", "user": "U0VILLE", "text": "straight to slack.com from an N8? :exploding_head:", "ts": ts(3500)},
            {"type": "message", "user": "U0AINO", "text": "TLS 1.2 on Reborn CFW, <@U0ME> can confirm", "ts": ts(3400),
             "reactions": [{"name": "+1", "count": 2, "users": ["U0VILLE", "U0ME"]}]},
            {"type": "message", "user": "U0ME", "text": "confirmed, no server at home", "ts": ts(120)},
        ]
    elif ch == "D0AINO":
        msgs = [{"type": "message", "user": "U0AINO", "text": "hey you", "ts": ts(600)}]
    else:
        msgs = []
    # Without this the direct-mode poll (rightly) reads a sent message as deleted.
    msgs = msgs + POSTED.get(ch, [])
    # Answer like Slack: newest first, within oldest/latest, at most `limit`.
    oldest, latest = call.params.get("oldest"), call.params.get("latest")
    msgs = [m for m in msgs if (not oldest or float(m["ts"]) > float(oldest))
            and (not latest or float(m["ts"]) < float(latest))]
    msgs = list(reversed(msgs))
    limit = int(call.params.get("limit") or 100)
    return {"messages": msgs[:limit], "has_more": len(msgs) > limit}


def post(call) -> dict:
    now = "%.6f" % time.time()
    msg = {"type": "message", "user": "U0ME", "text": call.params.get("text", ""), "ts": now}
    POSTED.setdefault(call.params.get("channel"), []).append(msg)
    return {"channel": call.params.get("channel"), "ts": now, "message": msg}


def main() -> None:
    port = int(sys.argv[1])
    responses = boot_responses()
    responses["conversations.history"] = history
    responses["chat.postMessage"] = post
    responses["auth.findTeam"] = {"team_id": "T0TEAM", "team_name": "Acme"}   # keyless relay sign-in
    fake = FakeSlack(responses=responses)
    web.run_app(fake.app(), host="127.0.0.1", port=port, print=None)


if __name__ == "__main__":
    main()
