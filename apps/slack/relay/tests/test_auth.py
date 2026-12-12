"""Sign-in flows (slacklet InternalSlackAuthenticator) and the session file."""

import os
import stat
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from slackrelay import slack_auth
from slackrelay.account import Account, LoggedOut, forget_session, read_session, write_session
from slackrelay.config import Config
from slackrelay.core import Relay
from slackrelay.slack_auth import AuthFailed, SignIn, looks_like_session, magic_token_from
from slackrelay.slack_http import SlackError
from slackrelay.store import Store

from .fake_slack import FAKE_D, FAKE_TOKEN


@pytest.fixture
def signin(fake):
    got = []

    async def on_session(creds):
        got.append(creds)

    s = SignIn(fake.base, on_session)
    s.got = got
    fake.responses["auth.findTeam"] = {"team_id": "T0TEAM", "team_name": "Acme", "sso": False}
    return s


def test_magic_token_from():
    assert magic_token_from("ul-slack://magic-login-sso/tok123") == "tok123"
    assert magic_token_from("https://app.slack.com/magic-login-sso/tok456?x=1") == "tok456"
    assert magic_token_from("https://acme.slack.com/x?magic_token=tok789") == "tok789"
    assert magic_token_from("ul-slack://login#token=tokabc") == "tokabc"
    assert magic_token_from("https://acme.slack.com/z-app-T0TEAM-123-abcdef") == "z-app-T0TEAM-123-abcdef"
    assert magic_token_from("  rawtoken99 ") == "rawtoken99"
    assert magic_token_from("") is None and magic_token_from("https://example.org/") is None


def test_looks_like_session():
    assert looks_like_session(FAKE_TOKEN, FAKE_D)
    assert not looks_like_session("xoxb-bot-token-1234567890", FAKE_D)
    assert not looks_like_session(FAKE_TOKEN, "")


async def test_email_flow(fake, signin):
    st = await signin.find_team("https://acme.slack.com/")
    assert fake.last("auth.findTeam").params == {"domain": "acme"}
    assert "Authorization" not in fake.last("auth.findTeam").headers
    assert st["step"] == "team" and st["team"] == "Acme"
    st = await signin.send_email(" me@acme.org ")
    assert fake.last("auth.emailToken").params == {"user": "me@acme.org", "email": "me@acme.org", "team": "T0TEAM"}
    assert st["step"] == "email_sent"
    fake.responses["auth.loginMagic"] = {"token": FAKE_TOKEN, "user": "U0ME", "team": "T0TEAM"}
    fake.cookies["auth.loginMagic"] = "d=" + FAKE_D + "; Domain=.slack.com; Path=/; HttpOnly"
    st = await signin.redeem("https://acme.slack.com/x?magic_token=tok1")
    assert fake.last("auth.loginMagic").params == {"team": "T0TEAM", "magic_token": "tok1"}
    assert signin.got == [{"token": FAKE_TOKEN, "d": FAKE_D, "team_id": "T0TEAM", "user_id": "U0ME", "domain": "acme"}]
    assert st["step"] == "done"
    assert FAKE_TOKEN not in str(st) and FAKE_D not in str(st)


async def test_two_factor(fake, signin):
    await signin.find_team("acme")
    fake.responses["auth.loginMagic"] = [{"ok": False, "error": "two_factor_required"},
                                         {"token": FAKE_TOKEN, "user": "U0ME", "team": "T0TEAM"}]
    fake.cookies["auth.loginMagic"] = "d=" + FAKE_D
    st = await signin.redeem("tok-2fa")
    assert st["step"] == "two_factor"
    st = await signin.redeem("", "123 456")
    p = fake.last("auth.loginMagic").params
    assert p["magic_token"] == "tok-2fa" and p["two_factor_pin"] == "123456"
    assert st["step"] == "done" and signin.got


async def test_errors_are_friendly(fake, signin):
    fake.responses["auth.findTeam"] = {"ok": False, "error": "team_not_found"}
    with pytest.raises(AuthFailed) as e:
        await signin.find_team("nope")
    assert "doesn't know" in e.value.message and signin.state.public()["error"] == "team_not_found"
    with pytest.raises(AuthFailed):
        await signin.send_email("me@x.org")             # no team chosen


async def test_missing_cookie_is_refused(fake, signin):
    await signin.find_team("acme")
    fake.responses["auth.loginMagic"] = {"token": FAKE_TOKEN, "user": "U0ME", "team": "T0TEAM"}
    with pytest.raises(AuthFailed) as e:
        await signin.redeem("tok-123")
    assert e.value.code == "no_cookie" and not signin.got


async def test_sso_flow(fake, signin):
    fake.responses["auth.findTeam"] = {"team_id": "T0TEAM", "team_name": "Acme", "sso": True, "sso_required": "true"}
    st = await signin.find_team("acme")
    assert st["sso"] and st["sso_required"]
    fake.responses["auth.sso"] = {"url": "https://idp.example/start?x=1"}
    st = await signin.sso_start()
    assert fake.last("auth.sso").params == {"team": "T0TEAM", "redir": "ul-slack://", "v2": "true"}
    assert st["step"] == "sso" and len(st["handoff"]) == 6 and signin.handoff_ok(st["handoff"].lower())
    fake.responses["auth.loginMagicSSO"] = {"token": FAKE_TOKEN, "user": "U0ME", "team": "T0TEAM"}
    fake.cookies["auth.loginMagicSSO"] = "d=" + FAKE_D
    await signin.sso_finish("ul-slack://magic-login-sso/ssotok")
    assert fake.last("auth.loginMagicSSO").params == {"team": "T0TEAM", "magic_token": "ssotok"}
    assert signin.got[0]["token"] == FAKE_TOKEN


@pytest.fixture
def unit_sso(monkeypatch):
    complete = AsyncMock()
    signin = SignIn("https://slack.example/api", complete)
    call = AsyncMock()
    monkeypatch.setattr(signin, "http", lambda: SimpleNamespace(call=call))
    return signin, call, complete


async def test_fresh_sso_requires_workspace_before_calling_slack(unit_sso):
    signin, call, _ = unit_sso
    with pytest.raises(AuthFailed) as exc:
        await signin.fresh_sso_url()
    assert exc.value.code == "no_team"
    call.assert_not_awaited()


async def test_fresh_sso_leaves_existing_handoff_and_deadline_intact(unit_sso, monkeypatch):
    signin, call, complete = unit_sso
    clock = SimpleNamespace(now=1000)
    monkeypatch.setattr(slack_auth, "time", SimpleNamespace(time=lambda: clock.now))
    signin.state.team_id = "T0TEAM"
    call.return_value = {"url": "https://idp.example/initial"}
    initial = await signin.sso_start()

    clock.now += 60
    call.reset_mock()
    call.return_value = {"url": "https://idp.example/fresh"}
    assert await signin.fresh_sso_url() == "https://idp.example/fresh"
    call.assert_awaited_once_with("auth.sso", {"team": "T0TEAM", "redir": "ul-slack://", "v2": "true"}, auth=False)
    assert signin.state.sso_url == "https://idp.example/fresh"
    assert signin.state.public() == initial
    complete.assert_not_awaited()


@pytest.mark.parametrize("error_code", ["no_sso_url", "sso_not_enabled"])
async def test_sso_start_does_not_issue_handoff_on_refresh_error(unit_sso, error_code):
    signin, call, complete = unit_sso
    signin.state.team_id = "T0TEAM"
    if error_code == "no_sso_url":
        call.return_value = {"url": ""}
    else:
        call.side_effect = SlackError(error_code)

    with pytest.raises(AuthFailed) as exc:
        await signin.sso_start()

    assert exc.value.code == signin.state.public()["error"] == error_code
    assert signin.state.public()["handoff"] == ""
    assert signin.state.sso_url == ""
    complete.assert_not_awaited()


async def test_token_paste_checks_auth_test(fake, signin):
    fake.responses["auth.test"] = {"user_id": "U0ME", "team_id": "T0TEAM", "team": "Acme", "url": "https://acme.slack.com/"}
    st = await signin.use_session(FAKE_TOKEN, "d=" + FAKE_D)
    c = fake.last("auth.test")
    assert c.headers["Authorization"] == "Bearer " + FAKE_TOKEN and c.headers["Cookie"] == "d=" + FAKE_D
    assert signin.got[0] == {"token": FAKE_TOKEN, "d": FAKE_D, "team_id": "T0TEAM", "user_id": "U0ME", "domain": "acme"}
    assert st["step"] == "done"
    fake.responses["auth.test"] = {"ok": False, "error": "invalid_auth"}
    with pytest.raises(AuthFailed):
        await signin.use_session(FAKE_TOKEN, FAKE_D)


def test_session_file_is_owner_only(tmp_path):
    p = tmp_path / "sub" / "session.json"
    write_session(p, {"token": FAKE_TOKEN, "d": FAKE_D, "team_id": "T", "extra": "dropped"})
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    assert read_session(p) == {"token": FAKE_TOKEN, "d": FAKE_D, "team_id": "T", "user_id": "", "domain": ""}
    forget_session(p)
    assert read_session(p) == {} and not p.exists()
    p.write_text("not json")
    assert read_session(p) == {}


class FakeBackend:
    def __init__(self, creds):
        self.creds, self.started, self.stopped, self.on_fatal = creds, False, False, None
        self.ready = True

    async def start(self, relay):
        self.started = True

    async def stop(self):
        self.stopped = True

    def me(self):
        return {"id": "U0ME", "name": "Me", "avatar": None, "status": "active"}

    def team(self):
        return {"id": "T0TEAM", "name": "Acme", "domain": "acme", "icon": None}


async def test_account_sign_in_out_and_fatal(fake, tmp_path):
    cfg = Config(token_file=tmp_path / "session.json", api_base=fake.base)
    store = Store(":memory:")
    relay = Relay(cfg, store, LoggedOut())
    acc = relay.account = Account(relay, cfg.token_file, FakeBackend, fake.base)
    await acc.start()
    assert not acc.signed_in and acc.status()["signed_in"] is False
    await acc.sign_in({"token": FAKE_TOKEN, "d": FAKE_D, "team_id": "T0TEAM"})
    assert acc.signed_in and relay.backend.started and read_session(cfg.token_file)["token"] == FAKE_TOKEN
    st = acc.status()
    assert st["user"] == "Me" and st["team"] == "Acme" and FAKE_TOKEN not in str(st)
    store.kv_set("account_id", "U0ME")
    # Slack refuses the session -> it is deleted and the relay is signed out
    b = relay.backend
    await acc._fail("invalid_auth", b)
    assert not acc.signed_in and b.stopped and not cfg.token_file.exists() and acc.status()["ended"] == "invalid_auth"
    assert store.kv_get("account_id") is None
    # sign-out revokes at Slack
    await acc.sign_in({"token": FAKE_TOKEN, "d": FAKE_D})
    await acc.sign_out()
    assert fake.last("auth.signout").params == {"token": FAKE_TOKEN, "reason": "symbslack_sign_out"}
    assert not cfg.token_file.exists()


async def test_late_failure_from_old_backend_is_ignored(fake, tmp_path):
    cfg = Config(token_file=tmp_path / "s.json", api_base=fake.base)
    relay = Relay(cfg, Store(":memory:"), LoggedOut())
    acc = relay.account = Account(relay, cfg.token_file, FakeBackend, fake.base)
    await acc.sign_in({"token": FAKE_TOKEN, "d": FAKE_D})
    old = relay.backend
    await acc.sign_in({"token": FAKE_TOKEN, "d": FAKE_D})
    await acc._fail("invalid_auth", old)
    assert acc.signed_in


async def test_handoff_claim_is_exclusive_until_released_or_ended(fake, signin):
    fake.responses["auth.findTeam"] = {"team_id": "T0TEAM", "team_name": "Acme", "sso": True}
    await signin.find_team("acme")
    fake.responses["auth.sso"] = {"url": "https://idp.example/start?x=1"}
    code = (await signin.sso_start())["handoff"]
    assert signin.claim_handoff(code) and not signin.claim_handoff(code)   # second taker is turned away
    assert not signin.claim_handoff("WRONG1")
    signin.release_handoff()
    assert signin.claim_handoff(code.lower())                              # a failed attempt can retry
    signin.end_handoff()
    assert not signin.handoff_ok(code) and not signin.claim_handoff(code)  # consumed
    assert signin.claim_handoff(signin.new_handoff())                     # ending also frees the slot


def test_handoff_claim_rejects_wrong_code_and_expires_at_deadline(signin, monkeypatch):
    clock = SimpleNamespace(now=1000)
    monkeypatch.setattr(slack_auth, "time", SimpleNamespace(time=lambda: clock.now))

    assert not signin.claim_handoff("")
    code = signin.new_handoff()
    assert not signin.claim_handoff("WRONG1")
    clock.now += slack_auth.HANDOFF_TTL - 1
    assert signin.claim_handoff(f" {code.lower()} ")   # failed claims leave the valid code available
    signin.release_handoff()
    clock.now += 1
    assert not signin.claim_handoff(code)


async def test_saved_session_check_retries_temporary_failures_but_not_refusals(fake, tmp_path, monkeypatch):
    from slackrelay import account as account_mod
    from slackrelay.slack_auth import AuthFailed
    monkeypatch.setattr(account_mod, "RECHECK_PAUSES", (0, 0, 0))
    cfg = Config(token_file=tmp_path / "s.json", api_base=fake.base)
    relay = Relay(cfg, Store(":memory:"), LoggedOut())
    acc = relay.account = Account(relay, cfg.token_file, FakeBackend, fake.base)
    creds = {"token": FAKE_TOKEN, "d": FAKE_D}
    answers = [AuthFailed("ratelimited"), AuthFailed("network_error"), creds]

    async def check(_creds):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    acc._check_workspace = check
    assert await acc._recheck_saved(creds) == creds and not answers
    answers[:] = [AuthFailed("workspace_not_allowed"), creds]
    assert await acc._recheck_saved(creds) is None and len(answers) == 1      # refused: no second try
    answers[:] = [AuthFailed("ratelimited")] * 3
    assert await acc._recheck_saved(creds) is None and not answers           # gave up, session untouched
