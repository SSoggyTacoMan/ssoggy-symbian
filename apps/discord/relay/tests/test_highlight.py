"""is_highlight policy: Discord's own defaults (see highlight.py)."""

from symrelay.highlight import HighlightInput, HighlightRules, is_highlight

BOT = 100
ME = 200
RULES = HighlightRules(bot_id=BOT, user_ids={ME}, words=["deploy", "pizza friday"], bot_role_ids={900})


def inp(**kw):
    base = dict(text="hello there", author_id=1, mentioned_user_ids=set(), mentioned_role_ids=set(),
                mentions_everyone=False, reply_to_mine=False, is_mine=False)
    base.update(kw)
    return HighlightInput(**base)


def test_own_messages_never_highlight():
    assert is_highlight(inp(is_mine=True, mentioned_user_ids={ME}), RULES) is False


def test_explicit_user_and_bot_pings():
    assert is_highlight(inp(mentioned_user_ids={ME}), RULES) is True
    assert is_highlight(inp(mentioned_user_ids={BOT}), RULES) is True
    assert is_highlight(inp(mentioned_user_ids={999}), RULES) is False


def test_reply_to_my_phone_message_counts():
    assert is_highlight(inp(reply_to_mine=True), RULES) is True


def test_everyone_here_alone_does_not_ping():
    assert is_highlight(inp(mentions_everyone=True, text="@everyone meeting at 5"), RULES) is False


def test_role_ping_counts_only_when_bot_holds_the_role():
    assert is_highlight(inp(mentioned_role_ids={900}), RULES) is True
    assert is_highlight(inp(mentioned_role_ids={901}), RULES) is False


def test_keywords_match_whole_words_case_insensitively():
    assert is_highlight(inp(text="DEPLOY is green"), RULES) is True
    assert is_highlight(inp(text="pizza friday!"), RULES) is True
    assert is_highlight(inp(text="deployment went fine"), RULES) is False   # "deploy" is not a whole word
    assert is_highlight(inp(text="impaler"), RULES) is False
    assert is_highlight(inp(text="nothing relevant"), RULES) is False


def test_keyword_with_regex_metachars_is_literal():
    rules = HighlightRules(bot_id=BOT, user_ids=set(), words=["c++"], bot_role_ids=set())
    assert is_highlight(inp(text="i like c++ a lot"), rules) is True
    assert is_highlight(inp(text="c plus plus"), rules) is False
