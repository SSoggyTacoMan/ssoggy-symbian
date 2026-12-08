"""Print render.py's output for a fixed corpus as JSON, for phone/tests/render.test.mjs.

Direct mode's js/render.js must give the same bytes as the relay's render.py. The Node test
runs this with the relay's virtualenv and compares field by field:

    relay/.venv/bin/python phone/tests/render_vectors.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "relay"))

from slackrelay import render  # noqa: E402

USERS = {
    "U0ME": {"id": "U0ME", "name": "me", "profile": {"display_name": "Me", "image_72": "https://avatars.slack-edge.com/me_72.png"}},
    "U0AINO": {"id": "U0AINO", "name": "aino", "profile": {"display_name": "", "real_name": "Aino Virtanen"}},
    "U0BOT": {"id": "U0BOT", "name": "deploy", "is_bot": True, "profile": {"display_name": "Deploy"}},
}
CHANNELS = {"C0GENERAL": "general", "C0DEV": "symbian-dev"}
NAMES = render.Names(me="U0ME", user=lambda u: render.user_name(USERS.get(u)) or None, channel=CHANNELS.get)

TEXTS = [
    "", "plain words", "*bold* _italic_ ~strike~ `code`", "*bold _nested italic_*",
    "snake_case_name and _real italic_", "`_not italic_` and a_b_c",
    "```\nfenced *not bold* <@U0AINO>\n```", "before ```inline fence``` after",
    "> quoted *bold*\nnot quoted", ">no space quote",
    "hi <@U0AINO> and <@U0ME> and <@U0NOBODY> and <@U0X|Label>",
    "<#C0GENERAL> <#C0DEV|dev> <#C0UNKNOWN>", "<!here> <!channel> <!everyone> <!subteam^S1|@design> <!subteam^S2>",
    "<!date^1700000000^{date}|Nov 14> and <!other|thing>",
    "<https://example.org/a/very/long/path/that/goes/on/and/on?x=1|the docs>",
    "<https://nokia-nostalgia.slack.com/archives/C0SYMBDEV/p1796726923396250>",
    "<https://www.example.org/> <mailto:a@b.c> <tel:+358401234567>",
    "bare https://example.org/x and <https://example.org/x>",
    "&lt;script&gt;alert(1)&lt;/script&gt; &amp; \"quotes\" 'apos'",
    "ship it :rocket: at 12:30:45", ":tada::fire:", " :+1: ", ":a::b::c::d:", "x:a::b: y",
    ":thumbsup::skin-tone-3:", "nice :tada: party", "emoji 👍 ❤️ 🇫🇮 1️⃣ 👍🏽 done",
    "😀", "café_au_lait _ok_", "line one\nline two\n\nline four", "tabs\tand   spaces",
    " placeholder smuggling ", "*unclosed bold and `unclosed code",
    "~~double~~ **double**", "a*b*c", "<@U0AINO|aino> said `<@U0ME>`",
]

RAW_MESSAGES = [
    {"type": "message", "ts": "1700000000.000100", "user": "U0AINO", "text": "hey <@U0ME> :wave:"},
    {"type": "message", "ts": "1700000001.000200", "user": "U0ME", "text": "mine *bold* <https://x.org|x>",
     "edited": {"ts": "1"}, "client_msg_id": "abc-123"},
    {"type": "message", "ts": "1700000002.000300", "user": "U0AINO", "text": "root", "thread_ts": "1700000002.000300",
     "reply_count": 3, "latest_reply": "1700000099.000000", "last_read": "1700000050.000000", "subscribed": True,
     "reply_users": ["U0AINO", "U0ME", "U0X", "U0Y", "U0Z", "U0W"]},
    {"type": "message", "ts": "1700000003.000400", "user": "U0AINO", "text": "reply", "thread_ts": "1700000002.000300",
     "subtype": "thread_broadcast"},
    {"type": "message", "ts": "1700000004.000500", "user": "U0AINO", "subtype": "channel_join", "text": "<@U0AINO> has joined"},
    {"type": "message", "ts": "1700000005.000600", "user": "U0AINO", "subtype": "channel_topic", "topic": "*new* topic", "text": ""},
    {"type": "message", "ts": "1700000006.000700", "bot_id": "B0BOT", "subtype": "bot_message", "username": "CI",
     "text": "Build *#412*", "attachments": [{"color": "2eb886", "title": "symbslack.sis", "title_link": "https://e.org/b",
                                             "text": "signed, 412 KB"}, {"is_msg_unfurl": True, "text": "x"},
                                            {"color": "warning", "fallback": "fb only"}],
     "bot_profile": {"name": "CI", "icons": {"image_48": "https://a.slack-edge.com/ci.png"}}},
    {"type": "message", "ts": "1700000007.000800", "user": "U0AINO", "text": "",
     "files": [{"id": "F1", "name": "a.jpg", "mimetype": "image/jpeg", "size": 1234, "thumb_360": "https://files.slack.com/t360",
                "thumb_720": "https://files.slack.com/t720", "thumb_360_w": 360, "thumb_360_h": 240},
               {"id": "F2", "name": "doc.pdf", "mimetype": "application/pdf", "size": 99, "url_private": "https://files.slack.com/d"},
               {"id": "F3", "mode": "tombstone"}]},
    {"type": "message", "ts": "1700000008.000900", "user": "U0AINO", "text": ":partyparrot::fire:",
     "reactions": [{"name": "+1", "users": ["U0ME", "U0AINO"], "count": 2}, {"name": "bad name!", "users": []},
                   {"name": "thumbsup::skin-tone-2", "users": ["U0AINO"], "count": 1}]},
    {"type": "message", "ts": "1700000009.001000", "user": "U0AINO",
     "text": "see https://acme.slack.com/archives/C0DEV/p1700000001000200?thread_ts=1700000000.000100&cid=C0DEV"},
    {"type": "message", "ts": "1700000010.001100", "user": "U0AINO", "text": "the Relay is down again"},
    {"type": "message", "ts": "1700000011.001200", "user": "U0BOT", "text": "<!here> deploy"},
]


def mrkdwn_vector(src: str) -> dict:
    r = render.mrkdwn(src, NAMES)
    return {"src": src, "text": r.text, "html": r.html, "links": r.links,
            "mentionsMe": r.mentions_me, "broadcast": r.broadcast}


def main() -> None:
    ctx = render.MessageContext(channel="C0GENERAL", guild="T0TEAM", me="U0ME", names=NAMES,
                                users=USERS.get, words=["relay"])
    out = {
        "users": USERS,
        "channels": CHANNELS,
        "mrkdwn": [mrkdwn_vector(t) for t in TEXTS],
        "plainNoNames": [{"src": t, "text": render.plain(t)} for t in TEXTS],
        "editable": [{"src": t, "text": render.editable(t, NAMES)} for t in TEXTS],
        "messages": [{"raw": raw, "out": render.build_message(raw, ctx)} for raw in RAW_MESSAGES],
        "snippet": [{"src": t, "out": render.snippet(t, 20)} for t in TEXTS],
        "shortUrl": [{"src": u, "out": render.short_url(u)} for u in (
            "https://a.b/", "https://www.example.org/x", "https://" + "h" * 40 + ".com/p",
            "https://nokia-nostalgia.slack.com/archives/C0SYMBDEV/p1796726923396250", "mailto:someone@example.org")],
        "mpim": [{"src": n, "out": render.mpim_name(n)} for n in (
            "mpdm-ann--bob--cy-1", "mpdm-a--b--c--d--e-1", "general", "mpdm--1")],
        "groupName": [{"src": n, "me": me, "out": render.group_name(n, {"ann": "Ann", "bob": "Bobby B"}, me)}
                      for n, me in (("mpdm-ann--bob--me-1", "me"), ("mpdm-ann--bob--cy--dd--me-1", "me"),
                                    ("mpdm-me-1", "me"), ("mpdm-ann--zed-1", ""), ("general", "me"),
                                    ("mpdm--1", "me"))],
        "avatarColor": [{"src": u, "out": render.avatar_color(u)} for u in ("U0AINO", "", "W0Ä", "U0ME")],
        "permalinks": [{"src": t, "out": render.find_permalinks(t)} for t in (
            "https://x.slack.com/archives/C1/p1700000000000100",
            "https://x.slack.com/archives/C1/p1700000000000100?thread_ts=1699.1&cid=C1 and https://y.slack.com/archives/D2/p17000000001",
            "nothing here")],
    }
    json.dump(out, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
