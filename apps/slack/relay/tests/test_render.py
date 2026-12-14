"""mrkdwn -> text/StyledText vectors (also the parity vectors for direct mode's render.js)."""

import pytest

from slackrelay import render

from slackrelay.render import (MessageContext, Names, apply_reaction, build_message, editable, find_permalinks,
                               mpim_name, mrkdwn, reactions, snippet, user_name)

NAMES = Names(me="U0ME", user={"U0ME": "Me", "U0AINO": "Aino"}.get, channel={"C0GEN": "general"}.get)

VECTORS = [
    # (source, text, html)
    ("plain", "plain", "plain"),
    ("*bold* _it_ ~gone~ `code`", "bold it gone code",
     '<b>bold</b> <i>it</i> <font color="#8e9093">~gone~</font> <font color="#f2658b">code</font>'),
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
     '<font color="#8e9093">| </font><font color="#abadb0">quoted <b>line</b></font><br>next'),
    ("```\n*not bold* <@U0AINO>\n```", "*not bold* @Aino",
     '<font color="#f2658b">*not bold* <font color="#1d9bd1">@Aino</font></font>'),
    (":thumbsup::skin-tone-3:", ":thumbsup:", '<font color="#abadb0">:thumbsup:</font>'),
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


# ---- presentation polish: quiet shortcodes, jumbomoji, short link text ----------------------
def test_shortcodes_are_dimmed_but_not_times_or_code():
    from slackrelay.render import EMOJI_COLOR
    html = render.mrkdwn("ship it :rocket: at 12:30:45 `:not_me:`").html
    assert '<font color="%s">:rocket:</font>' % EMOJI_COLOR in html
    assert "12:30:45" in html and ">:30:<" not in html
    assert '<font color="%s">:not_me:</font>' % EMOJI_COLOR not in html


def test_jumbo_only_for_short_emoji_only_messages():
    assert render.jumbo(":tada::fire:") == ["tada", "fire"]
    assert render.jumbo(" :+1: ") == ["+1"]
    assert render.jumbo(":a::b::c::d:") == []
    assert render.jumbo("nice :tada:") == []
    assert render.jumbo("") == []


def test_messages_list_the_workspace_emoji_they_use():
    names = render.Names(emoji=lambda n: n in {"partyparrot", "hackclub"})
    ctx = render.MessageContext(channel="C1", guild="T1", me="U0", names=names, users=lambda _u: None, words=[])
    msg = render.build_message({"ts": "1.0", "user": "U1",
                                "text": "go :partyparrot: :fire: :partyparrot::skin-tone-2: :hackclub:"}, ctx)
    assert msg["emoji"] == ["partyparrot", "hackclub"]
    assert render.build_message({"ts": "2.0", "user": "U1", "text": "no emoji"}, ctx)["emoji"] == []
    many = " ".join(":partyparrot:" if i % 2 else ":hackclub:" for i in range(50))
    assert len(render.custom_in(many, names)) == 2


def test_unlabelled_links_are_shortened_labels_kept():
    r = render.mrkdwn("<https://nokia-nostalgia.slack.com/archives/C0SYMBDEV/p1796726923396250>")
    assert r.links == ["https://nokia-nostalgia.slack.com/archives/C0SYMBDEV/p1796726923396250"]
    assert r.text.startswith("nokia-nostalgia.slack.com/archives/") and r.text.endswith("…")
    assert len(r.text) <= render.LINK_LABEL_MAX
    assert render.mrkdwn("<https://www.example.org/>").text == "example.org"
    assert render.mrkdwn("<https://example.org/a/very/long/path/indeed/yes|the docs>").text == "the docs"


def test_highlight_words_match_whole_words_including_punctuation():
    def hl(text, words):
        return build_message({"ts": "1700000000.000100", "user": "U0AINO", "text": text},
                             MessageContext(channel="C0GEN", guild="T0", me="U0ME", names=NAMES,
                                            users=lambda _u: None, words=words))["highlight"]
    assert hl("my *N8*", ["n8"])
    assert not hl("the n8x is new", ["n8"])          # no substring match
    assert hl("i like c++ a lot", ["c++"])           # \b would never match after '+'
    assert not hl("deployment went fine", ["deploy"])
    assert not hl("nothing here", ["n8"])
