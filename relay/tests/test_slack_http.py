"""SlackHttp pins the call shapes of slacklet's Retrofit interfaces."""

import pytest

from slackrelay.slack_http import Session, SlackError, SlackHttp, _form, d_cookie

from .fake_slack import FAKE_D, FAKE_TOKEN


@pytest.fixture
async def http(fake):
    h = SlackHttp(fake.base, Session(FAKE_TOKEN, FAKE_D))
    waits = []

    async def no_sleep(s):
        waits.append(s)

    h.sleep = no_sleep
    h.waits = waits
    yield h
    await h.close()


async def test_auth_headers_and_user_agent(fake, http):
    await http.call("conversations.info", {"channel": "C0X"}, "get")
    c = fake.last("conversations.info")
    assert c.verb == "GET" and c.kind == "get" and c.params == {"channel": "C0X"}
    assert c.headers["Authorization"] == "Bearer " + FAKE_TOKEN
    assert c.headers["Cookie"] == "d=" + FAKE_D
    assert "Mozilla" in c.headers["User-Agent"]


async def test_form_and_json_bodies(fake, http):
    await http.call("chat.postMessage", {"channel": "C0X", "text": "hi", "thread_ts": None, "flag": True})
    c = fake.last("chat.postMessage")
    assert c.kind == "form" and c.params == {"channel": "C0X", "text": "hi", "flag": "true"}
    await http.call("client.counts", {"include_all_unreads": True}, "json")
    c = fake.last("client.counts")
    assert c.kind == "json" and c.params == {"include_all_unreads": True}


async def test_unauthenticated_calls_send_no_session(fake, http):
    await http.call("auth.findTeam", {"domain": "acme"}, auth=False)
    c = fake.last("auth.findTeam")
    assert "Authorization" not in c.headers and "Cookie" not in c.headers


async def test_lists_go_as_json_in_forms():
    assert _form({"types": ["a", "b"], "n": 3, "none": None}) == {"types": '["a","b"]', "n": "3"}


async def test_ok_false_raises(fake, http):
    fake.responses["chat.delete"] = {"ok": False, "error": "message_not_found"}
    with pytest.raises(SlackError) as e:
        await http.call("chat.delete", {})
    assert e.value.error == "message_not_found" and not e.value.auth
    fake.responses["auth.test"] = {"ok": False, "error": "invalid_auth"}
    with pytest.raises(SlackError) as e:
        await http.call("auth.test", {})
    assert e.value.auth


async def test_429_retries_twice_with_retry_after(fake, http):
    """RateLimitInterceptor: honour Retry-After, at most two retries."""
    fake.status["conversations.history"] = [(429, {"Retry-After": "2"}), (429, {"Retry-After": "3"})]
    fake.responses["conversations.history"] = {"messages": []}
    data = await http.call("conversations.history", {"channel": "C0X"}, "get")
    assert data["messages"] == [] and http.waits[-2:] == [2.0, 3.0]
    assert len(fake.of("conversations.history")) == 3


async def test_429_gives_up_after_two_retries(fake, http):
    fake.status["chat.postMessage"] = [(429, {"Retry-After": "1"})] * 3
    with pytest.raises(SlackError) as e:
        await http.call("chat.postMessage", {})
    assert e.value.error == "ratelimited" and len(fake.of("chat.postMessage")) == 3


async def test_429_with_long_wait_is_not_retried(fake, http):
    fake.status["chat.postMessage"] = [(429, {"Retry-After": "120"})]
    with pytest.raises(SlackError) as e:
        await http.call("chat.postMessage", {})
    assert e.value.error == "ratelimited" and e.value.retry == 120 and len(fake.of("chat.postMessage")) == 1


async def test_network_error_is_a_slack_error():
    h = SlackHttp("http://127.0.0.1:9/api/", Session(FAKE_TOKEN, FAKE_D))
    with pytest.raises(SlackError) as e:
        await h.call("auth.test")
    assert e.value.error == "network"
    assert FAKE_TOKEN not in repr(e.value.__cause__)
    await h.close()


def test_d_cookie_and_session_repr():
    assert d_cookie(["b=1; Path=/", "d=" + FAKE_D + "; Domain=.slack.com; HttpOnly"]) == FAKE_D
    assert d_cookie(["x=1"]) is None and d_cookie(["d=; Path=/"]) is None
    assert FAKE_TOKEN not in repr(Session(FAKE_TOKEN, FAKE_D))
