"""Signing in at (a fake) Magister, and keeping the token fresh. Plan §6.8 items 1-3."""

import asyncio
import base64
import hashlib
from urllib.parse import parse_qs, urlsplit

import pytest

from symmagister_relay.auth import CODE, authorize_url, challenge, parse_paste, school_host
from symmagister_relay.config import Config
from symmagister_relay.errors import RelayError

from .conftest import ALL, OPERATOR

CODE_VALUE = "9A1BC2D3E4F5061728394A5B6C7D8E9F-1"
REDIRECT = f"m6loapp://oauth2redirect/#code={CODE_VALUE}&id_token=aaa.bbb.ccc&scope=openid%20profile&state=S0&session_state=x"


# ---------------------------------------------------------------- the address
def test_challenge_is_the_rfc_7636_example():
    assert challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_authorize_url_has_every_parameter():
    url = authorize_url(Config(), "v" * 50, "s" * 50, "n" * 32)
    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "accounts.magister.net", "/connect/authorize")
    assert {k: v[0] for k, v in parse_qs(parts.query).items()} == {
        "client_id": "M6LOAPP", "redirect_uri": "m6loapp://oauth2redirect/", "response_type": "code id_token",
        "scope": "openid profile offline_access magister.mobile magister.ecs", "state": "s" * 50, "nonce": "n" * 32,
        "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(b"v" * 50).digest()).decode().rstrip("="),
        "code_challenge_method": "S256"}
    assert "redirect_uri=m6loapp%3A%2F%2Foauth2redirect%2F" in url and "scope=openid%20profile%20" in url


def test_authorize_url_with_school_and_name():
    q = parse_qs(urlsplit(authorize_url(Config(), "v", "s", "n", "mijnschool.magister.net", "12345")).query)
    assert q["acr_values"] == ["tenant:mijnschool.magister.net"]
    assert q["prompt"] == ["select_account"] and q["login_hint"] == ["12345"]


@pytest.mark.parametrize("typed", ["mijnschool", " MijnSchool ", "mijnschool.magister.net",
                                   "https://mijnschool.magister.net/magister/#/vandaag"])
def test_school_spellings(typed):
    assert school_host(typed) == "mijnschool.magister.net"


@pytest.mark.parametrize("typed", ["a b", "evil.example", "x.magister.net.evil.example", "-x", "accounts",
                                   "x.y.magister.net", "mijnschool.magister.net@evil.example"])
def test_not_a_school(typed):
    with pytest.raises(RelayError) as e:
        school_host(typed)
    assert e.value.code == "bad_school"


# ---------------------------------------------------------------- the paste
@pytest.mark.parametrize("pasted", [
    REDIRECT,
    REDIRECT.replace("#", "?"),
    REDIRECT.replace("&", "&amp;"),
    REDIRECT.replace("&", "&amp;amp;"),
    f'  "{REDIRECT}"\n',
    REDIRECT[:40] + "\n" + REDIRECT[40:],                   # wrapped by a mail program
    REDIRECT.split("#")[1],                                 # only the end of the address
    "m6loapp%3A%2F%2Foauth2redirect%2F%23code%3D" + CODE_VALUE + "%26state%3DS0",
    f"Failed to launch '{REDIRECT}' because the scheme does not have a registered handler.",                # Chrome, Edge
    f"login:1 Failed to launch '{REDIRECT.split('&session')[0]}' because the scheme does not have a registered handler.",
    f"Prevented navigation to \u201c{REDIRECT}\u201d due to an unknown protocol. login:42:7",                # Firefox
    f"Location: {REDIRECT}",
    REDIRECT.replace("&session_state=x", "&session_st\u2026"),                                             # shortened
])
def test_paste_with_state(pasted):
    assert parse_paste(pasted) == (CODE_VALUE, "S0")


def test_paste_of_only_the_code():
    assert parse_paste(f" {CODE_VALUE} ") == (CODE_VALUE, None)
    assert CODE.fullmatch(CODE_VALUE)


@pytest.mark.parametrize("pasted, code", [
    ("", "bad_paste"), ("hallo", "bad_paste"), ("https://accounts.magister.net/account/login?x=1", "bad_paste"),
    ("Failed to launch 'm6loapp://oauth2redirect/#code=ABCDEF\u2026' because", "bad_paste"),
    ("m6loapp://oauth2redirect/", "bad_paste"), ("m6loapp://oauth2redirect/#code=<script>", "bad_paste"),
    ("m6loapp://oauth2redirect/#error=access_denied&state=S0", "login_refused")])
def test_paste_without_a_code(pasted, code):
    with pytest.raises(RelayError) as e:
        parse_paste(pasted)
    assert e.value.code == code


def test_a_shortened_address_loses_only_its_last_value():
    assert parse_paste(f"m6loapp://oauth2redirect/#code={CODE_VALUE}&state=S\u2026") == (CODE_VALUE, None)
    with pytest.raises(RelayError) as e:
        parse_paste("m6loapp://oauth2redirect/#code=ABC\u2026")
    assert "afgekapt" in e.value.message


# ---------------------------------------------------------------- signing in
async def test_login_happy_path(fresh):
    r = await fresh.client.post("/login/start", json={"school": "mijnschool", "username": "123"}, headers=OPERATOR)
    start = await r.json()
    assert "acr_values=tenant%3Amijnschool.magister.net" in start["url"] and start["expires_in"] == 900
    done = await fresh.complete(start["login_id"], fresh.fake.browser(start["url"]))
    assert done["account"]["name"] == "Sam de Vries" and done["account"]["state"] == "ok"
    assert done["capabilities"] == ALL
    form = fresh.fake.token_calls[0]
    assert set(form) == {"code", "redirect_uri", "client_id", "grant_type", "code_verifier"}
    assert len(form["code_verifier"]) == 50 and form["code_verifier"].isalnum()
    assert fresh.fake.of("account")[0].query == {"noCache": "0"}
    assert fresh.store.kv_items("login:") == []


@pytest.mark.parametrize("href", ["/", "", "/api", "/api/"])
async def test_discovery_with_and_without_api_path(fresh, href):
    fresh.fake.api_href = href
    await fresh.sign_in()
    assert fresh.store.account()["api_base"] == fresh.fake.base + "/api/"


async def test_discovery_to_another_host_is_refused(fresh):
    fresh.fake.base, real = "http://evil.example", fresh.fake.base
    start = fresh.auth.start_login()
    fresh.fake.base = real
    redirect = fresh.fake.browser(start["url"])
    fresh.fake.base = "http://evil.example"
    assert (await fresh.complete(start["login_id"], redirect, 502))["error"]["code"] == "upstream_changed"
    assert fresh.store.account() is None and fresh.fake.calls == []


async def test_wrong_state_is_refused_before_the_code_is_used(fresh):
    one, two = fresh.auth.start_login(), fresh.auth.start_login()
    redirect = fresh.fake.browser(two["url"])
    assert (await fresh.complete(one["login_id"], redirect, 400))["error"]["code"] == "bad_state"
    assert fresh.fake.token_calls == []
    await fresh.complete(two["login_id"], redirect)


async def test_reused_code(fresh):
    start = fresh.auth.start_login()
    redirect = fresh.fake.browser(start["url"])
    fresh.fake.grants.clear()               # Magister has seen this code already
    assert (await fresh.complete(start["login_id"], redirect, 400))["error"]["code"] == "code_used"
    await fresh.complete(start["login_id"], fresh.fake.browser(start["url"]))      # the same link gives a new code


async def test_login_expires(fresh, clock):
    start = fresh.auth.start_login()
    redirect = fresh.fake.browser(start["url"])
    clock.forward(minutes=15)
    assert (await fresh.complete(start["login_id"], redirect, 400))["error"]["code"] == "login_expired"
    assert (await fresh.complete("nonsense", redirect, 400))["error"]["code"] == "login_expired"


async def test_pending_logins_are_bounded_and_sealed(fresh):
    for _ in range(12):
        fresh.auth.start_login()
    rows = fresh.store.kv_items("login:")
    assert len(rows) == 5 and all(v.startswith("enc:") and "verifier" not in v for _, v in rows)


async def test_name_needs_a_school(fresh):
    r = await fresh.client.post("/login/start", json={"username": "123"}, headers=OPERATOR)
    assert r.status == 400 and (await r.json())["error"]["code"] == "bad_school"


async def test_token_service_down_keeps_the_login_open(fresh):
    start = fresh.auth.start_login()
    redirect = fresh.fake.browser(start["url"])
    fresh.fake.fail["connect/token"] = [(503, "")]
    assert (await fresh.complete(start["login_id"], redirect, 502))["error"]["code"] == "upstream_unavailable"
    await fresh.complete(start["login_id"], redirect)


async def test_parent_account(fresh):
    fresh.fake.school.children = [(41, "Noor"), (42, "Finn")]
    done = await fresh.sign_in()
    assert done["account"]["children"] == [{"id": "41", "name": "Noor de Vries"}, {"id": "42", "name": "Finn de Vries"}]
    fresh.phone = await fresh.pair()
    await fresh.get("/schedule")
    await fresh.get("/grades?child=42")
    assert {c.path.split("/")[1] for c in fresh.fake.of("afspraken")} == {"41"}
    assert {c.path.split("/")[1] for c in fresh.fake.of("aanmeldingen")} == {"42"}
    assert (await fresh.get("/grades?child=43", 404))["error"]["code"] == "not_found"


async def test_somebody_else_signs_in(live):
    await live.get("/messages")
    assert live.store.cache_keys("messages:")
    live.fake.school._account = lambda: {"Persoon": {"Id": 7, "Roepnaam": "Iemand"}, "Groep": []}
    await live.sign_in()
    assert live.store.cache_keys("") == [] and [e["type"] for e in live.events()] == ["account.changed"]
    assert (await live.get("/session"))["capabilities"] == []
    assert (await live.get("/messages", 403))["error"]["code"] == "not_allowed"


# ---------------------------------------------------------------- refreshing
async def test_refresh_before_the_token_runs_out(live, clock):
    await live.get("/messages")
    assert live.fake.token_calls == []
    first, old = live.fake.access, live.fake.refresh
    clock.forward(minutes=59, seconds=1)
    await live.get("/messages")
    assert live.fake.token_calls == [{"grant_type": "refresh_token", "refresh_token": old, "client_id": "M6LOAPP"}]
    access, refresh, expires_at = live.store.tokens()
    assert access == live.fake.access != first and refresh == live.fake.refresh != old
    assert expires_at == int(clock()) + 3600


async def test_refresh_token_that_does_not_rotate_is_kept(live, clock):
    live.fake.rotate = False
    old = live.fake.refresh
    clock.forward(hours=2)
    await live.get("/messages")
    assert live.store.tokens()[1] == old


async def test_expired_early_is_retried_once(live):
    live.fake.revoke_access()
    await live.get("/schedule?from=2026-12-15&to=2026-12-15")
    assert len(live.fake.token_calls) == 1 and len(live.fake.of("afspraken")) == 2


async def test_still_refused_after_the_refresh(live):
    live.fake.fail["afspraken"] = [(401, "SecurityToken Expired")] * 5
    assert (await live.get("/schedule?from=2026-12-15&to=2026-12-15", 502))["error"]["code"] == "upstream_refused"
    assert len(live.fake.token_calls) == 1 and len(live.fake.of("afspraken")) == 2
    assert live.store.account()["state"] == "ok"


async def test_concurrent_requests_share_one_refresh(live, clock):
    clock.forward(hours=2)
    await asyncio.gather(live.get("/schedule"), live.get("/grades"), live.get("/messages"))
    assert len(live.fake.token_calls) == 1


async def test_refreshes_never_overlap(live, clock):
    """A second refresh with the same token would be refused, and that would sign the account out."""
    clock.forward(hours=2)
    old = live.store.tokens()[0]
    tokens = await asyncio.gather(*(live.auth.access_token() for _ in range(5)))        # all before any answer
    assert set(tokens) == {live.fake.access} and len(live.fake.token_calls) == 1
    assert await live.auth.refresh(old) == live.fake.access             # late: its request was sent before the refresh
    assert len(live.fake.token_calls) == 1 and live.store.account()["state"] == "ok"


async def test_signing_in_again_during_a_refresh_wins(live, clock):
    clock.forward(hours=2)
    waiting = asyncio.create_task(live.auth.access_token())
    while not live.fake.token_calls:
        await asyncio.sleep(0)
    live.store.save_tokens("newer-access", "newer-refresh", int(clock()) + 3600)
    with pytest.raises(RelayError) as e:
        await waiting
    assert e.value.code == "upstream_unavailable" and live.store.tokens()[:2] == ("newer-access", "newer-refresh")


async def test_invalid_grant_needs_a_new_login(live, clock):
    await live.get("/messages")
    live.fake.refresh = "something else"
    clock.forward(hours=2)
    body = await live.get("/messages")              # the old list stays readable
    assert body["stale"] and body["items"]
    assert (await live.get("/grades", 409))["error"]["code"] == "needs_login"
    assert [e["type"] for e in live.events()] == ["account.changed", "auth.expired"]
    assert (await live.get("/session"))["account"]["state"] == "needs_login"
    assert len(live.fake.token_calls) == 1          # and it isn't tried again and again
    await live.sign_in()
    assert live.events()[-1]["type"] == "account.changed"       # the phone takes its banner down
    assert (await live.get("/messages"))["stale"] is False


async def test_token_service_down_does_not_sign_out(live, clock):
    clock.forward(hours=2)
    live.fake.fail["connect/token"] = [(502, "")]
    assert (await live.get("/grades", 502))["error"]["code"] == "upstream_unavailable"
    assert live.store.account()["state"] == "ok"
    await live.get("/messages")


async def test_a_hung_up_phone_does_not_lose_the_rotated_token(live, clock):
    clock.forward(hours=2)
    waiting = asyncio.create_task(live.auth.access_token())
    await asyncio.sleep(0)
    waiting.cancel()
    await live.auth.close()
    assert live.store.tokens()[1] == live.fake.refresh and live.fake.token_calls
