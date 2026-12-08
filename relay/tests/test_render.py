"""mrkdwn -> text/StyledText vectors (also the parity vectors for direct mode's render.js)."""

import pytest

from slackrelay.render import (MessageContext, Names, apply_reaction, build_message, editable, find_permalinks,
                               mpim_name, mrkdwn, reactions, snippet, user_name)

NAMES = Names(me="U0ME", user={"U0ME": "Me", "U0AINO": "Aino"}.get, channel={"C0GEN": "general"}.get)

VECTORS = [
    # (source, text, html)
    ("plain", "plain", "plain"),
    ("*bold* _it_ ~gone~ `code`", "bold it gone code",
     '<b>bold</b> <i>it</i> <font color="#75777a">~gone~</font> <font color="#e01e5a">code</font>'),
    ("snake_case_word stays", "snake_case_word stays", "snake_case_word stays"),
    ("hi <@U0AINO> and <@U0ME>", "hi @Aino and @Me",
     'hi <font color="#1d9bd1">@Aino</font> and <font color="#e8912d"><b>@Me</b></font>'),
    ("<#C0GEN> <#C0X|named>", "#general #named",
     '<font color="#1d9bd1">#general</font> <font color="#1d9bd1">#named</font>'),
    ("<!here> <!subteam^S1|@devs>", "@here @devs",
     '<font color="#e8912d"><b>@here</b></font> <font color="#1d9bd1">@devs</font>'),
    ("<https://x.org/a?b=1&amp;c=2|site> <mailto:a@b.c>", "site a@b.c",
     '<font color="#1d9bd1"><u>site</u></font> <font color="#1d9bd1"><u>a@b.c</u></font>'),
    ("a &lt;b&gt; &amp; c", "a <b> & c", "a &lt;b&gt; &amp; c"),
    ("> quoted *line*\nnext", "> quoted line\nnext",
     '<font color="#75777a">| </font><font color="#9a9c9e">quoted <b>line</b></font><br>next'),
    ("```\n*not bold* <@U0AINO>\n```", "*not bold* @Aino",
     '<font color="#e01e5a">*not bold* <font color="#1d9bd1">@Aino</font></font>'),
    (":thumbsup::skin-tone-3:", ":thumbsup:", ":thumbsup:"),
]


@pytest.mark.parametrize("source,text,html", VECTORS)
def test_vectors(source, text, html):
    r = mrkdwn(source, NAMES)
    assert r.text == text
    assert r.html == html


def test_script_injection_is_escaped():
    r = mrkdwn("&lt;script&gt;alert(1)&lt;/script&gt; <img src=x onerror=1>", NAMES)
    assert "<script" not in r.html and "<img" not in r.html
    assert "&lt;script&gt;" in r.html


def test_placeholders_cannot_be_forged():
    r = mrkdwn(" <@U0AINO>", NAMES)
    assert r.text == " @Aino" or r.text == "@Aino"


def test_unicode_emoji_become_shortcodes():
    assert mrkdwn("ok \U0001f44d", NAMES).text == "ok :thumbsup:"      # Slack's alias, not the CLDR name


def test_mentions_flags_and_links():
    r = mrkdwn("<@U0ME> see <https://e.org|e> https://bare.org", NAMES)
    assert r.mentions_me and not r.broadcast and r.links == ["https://e.org", "https://bare.org"]
    assert mrkdwn("<!channel>", NAMES).broadcast


def test_editable_round_trip():
    assert editable("hi <@U0AINO> <https://e.org|e> *b* &amp;", NAMES) == "hi @Aino https://e.org *b* &"


def test_permalinks():
    found = find_permalinks("x https://acme.slack.com/archives/C0GEN/p1700000000000100?thread_ts=1699999999.000100&cid=C0GEN y")
    assert found == [{"url": "https://acme.slack.com/archives/C0GEN/p1700000000000100?thread_ts=1699999999.000100&cid=C0GEN",
                      "channel": "C0GEN", "ts": "1700000000.000100", "thread_ts": "1699999999.000100"}]


def test_names():
    assert mpim_name("mpdm-ann--bob--cy-1") == "ann, bob, cy"
    assert mpim_name("mpdm-a--b--c--d--e-1") == "a, b, c +2"
    assert user_name({"id": "U1", "name": "h", "profile": {"display_name": "", "real_name": "Real"}}) == "Real"
    assert snippet("a  b\nc", 80) == "a b c" and len(snippet("x" * 100, 10)) == 10


def test_reactions_and_echo():
    rs = reactions([{"name": "joy", "users": ["U0ME", "U1"], "count": 2}, {"name": "bad name!", "count": 1}], "U0ME")
    assert rs == [{"key": "joy", "label": ":joy:", "n": 2, "me": True, "img": "/emoji?name=joy&s=16"}]
    assert apply_reaction(rs, "joy", 1, True) == rs                  # echo of our own optimistic add
    assert apply_reaction(rs, "joy", -1, True)[0]["n"] == 1
    assert apply_reaction(rs, "fire", 1, False)[-1]["key"] == "fire"


def ctx():
    users = {"U0AINO": {"id": "U0AINO", "profile": {"display_name": "Aino", "image_72": "https://avatars.slack-edge.com/a.png"}}}
    return MessageContext(channel="C0GEN", guild="T0", me="U0ME", names=NAMES, users=users.get, words=["n8"])


def test_build_message_shape():
    m = build_message({"ts": "1700000000.000100", "user": "U0AINO", "text": "my *N8*", "reply_count": 2,
                       "thread_ts": "1700000000.000100", "latest_reply": "1700000001.000100", "subscribed": True,
                       "last_read": "1700000000.000500", "reply_users": ["U0ME"],
                       "files": [{"id": "F1", "name": "a.jpg", "mimetype": "image/jpeg", "size": 10,
                                  "thumb_360": "https://files.slack.com/t.jpg"}]}, ctx())
    assert m["id"] == m["ts"] == "1700000000.000100" and isinstance(m["ts"], str)
    assert m["highlight"]                               # highlight word
    assert m["thread"] == {"ts": "1700000000.000100", "replies": 2, "latest": "1700000001.000100",
                           "following": True, "unread": True, "users": ["U0ME"]}
    assert m["thread_ts"] == ""                         # a root is not a reply
    assert m["author"]["avatar"].startswith("/media?s=32&u=https%3A%2F%2Favatars")
    assert m["attachments"][0]["image"] and m["attachments"][0]["thumb"].startswith("/media?s=240")


def test_build_system_and_bot_messages():
    j = build_message({"ts": "1.000001", "user": "U0AINO", "subtype": "channel_join", "text": "<@U0AINO> has joined"}, ctx())
    assert j["system"] and j["text"] == "Aino joined"
    b = build_message({"ts": "1.000002", "bot_id": "B1", "username": "CI", "subtype": "bot_message", "text": "done",
                       "attachments": [{"color": "2eb886", "title": "Build", "text": "ok"}]}, ctx())
    assert b["app"] and b["author"]["name"] == "CI" and b["embeds"] == [
        {"title": "Build", "text": "ok", "color": "#2eb886", "url": ""}]
    mine = build_message({"ts": "1.000003", "user": "U0ME", "text": "hi <@U0AINO>", "client_msg_id": "n1"}, ctx())
    assert mine["mine"] and mine["raw"] == "hi @Aino" and mine["nonce"] == "n1"
