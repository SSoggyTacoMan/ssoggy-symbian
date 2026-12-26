"""What the relay really sends to Sentry: the shipped init_sentry() on the real SDK, with a
transport that records the envelopes instead of posting them."""

import asyncio
import logging
import socket
import os
import sys

import pytest
from aiohttp import ClientSession, TCPConnector, web
from aiohttp.abc import AbstractResolver

from slackrelay import observability
from slackrelay.__main__ import main

from .fake_slack import FAKE_D, FAKE_TOKEN

sentry_sdk = pytest.importorskip("sentry_sdk")
Transport = pytest.importorskip("sentry_sdk.transport").Transport

# One marker per way in. None of them may show up in anything that is sent.
SECRETS = {
    "message text": "see you at eight",
    "local variable": "local-session",
    "relay key header": "header-relay-key",
    "authorization header": "header-slack-token",
    "cookie": "cookie-value",
    "page it came from": "referring-page",
    "relay key in the URL": "query-relay-key",
    "code in the path": "KQ7M4HXT",
    "token in an exception": FAKE_TOKEN,
    "cookie in an exception": FAKE_D,
    "signed link in a log line": "signed-file-link",
    "client address": "203.0.113.77",
    "info log": "alice@acme",
    "search words": "birthday-plans",
    "program argument": "argument-token",
    "user agent": "phone-user-agent",
    "file name in a logged link": "holiday-in-logs",
    "file name in a fetch": "holiday-fetched",
    "client address (IPv6, short)": "2a00::1234",
}


@pytest.fixture
def sent(monkeypatch):
    envelopes = []

    class Recorder(Transport):
        def capture_envelope(self, envelope):
            envelopes.append(envelope.serialize().decode())

    init = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: init(transport=Recorder, **options))
    monkeypatch.setenv("SENTRY_DSN", "https://public@sentry.invalid/1")
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", "1")
    assert observability.init_sentry()

    def read():
        sentry_sdk.flush()
        return "\n".join(envelopes)

    yield read
    sentry_sdk.get_global_scope().set_client(None)


class Loopback(AbstractResolver):
    """A file host's name, answered by the test's own server."""

    async def resolve(self, host, port=0, family=socket.AF_INET):
        return [{"hostname": host, "host": "127.0.0.1", "port": port, "family": family, "proto": 0, "flags": 0}]

    async def close(self):
        pass


async def busy_minute(upstream_saw):
    """A phone request that calls upstream, logs, starts a program and then fails."""
    log = logging.getLogger("slackrelay.test")
    log.setLevel(logging.INFO)

    async def upstream(request):
        upstream_saw.update(request.headers)
        return web.Response(text="ok")

    async def send_message(request):
        body = await request.json()
        kept = SECRETS["local variable"]
        log.info("signed in as %s", SECRETS["info log"])
        log.warning("media fetch failed for https://files.example/a.png?t=%s from %s",
                    SECRETS["signed link in a log line"], SECRETS["client address"])
        log.warning("refused %s", SECRETS["client address (IPv6, short)"])
        log.warning("media fetch failed for https://files.slack.com/attachments/1/%s.png: 404", SECRETS["file name in a logged link"])
        async with ClientSession(connector=TCPConnector(resolver=Loopback())) as s:
            await s.get(f"http://files.slack.com:{port}/attachments/1/{SECRETS['file name in a fetch']}.png")
        async with ClientSession() as s:
            await s.get(f"http://127.0.0.1:{port}/api/search.messages", params={"query": SECRETS["search words"]})
        program = await asyncio.create_subprocess_exec(sys.executable, "-c", "", SECRETS["program argument"])
        await program.wait()
        log.error("unhandled error on %s", request.path)
        raise RuntimeError(f"refused {FAKE_TOKEN} with d={FAKE_D}", len(body), len(kept))

    app = web.Application()
    app.router.add_get("/attachments/{a}/{b}", upstream)
    app.router.add_get("/api/search.messages", upstream)
    app.router.add_post("/auth/{code}", send_message)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    port = runner.addresses[0][1]
    async with ClientSession() as s:
        r = await s.post(
            f"http://127.0.0.1:{port}/auth/{SECRETS['code in the path']}",
            params={"key": SECRETS["relay key in the URL"], "k": SECRETS["relay key in the URL"]},
            json={"text": SECRETS["message text"]},
            headers={"X-Relay-Key": SECRETS["relay key header"], "Authorization": SECRETS["authorization header"],
                     "User-Agent": SECRETS["user agent"], "Cookie": "d=" + SECRETS["cookie"], "Referer": "http://relay/" + SECRETS["page it came from"]})
        assert r.status == 500
    await runner.cleanup()


def test_nothing_private_is_sent_and_the_report_is_still_useful(sent):
    asyncio.run(busy_minute({}))
    report = sent()
    assert [what for what, secret in SECRETS.items() if secret in report] == []
    # What is left has to be enough to find the bug: the error, where, on which route, after what.
    for useful in ("RuntimeError", "send_message", "/auth/{code}", "media fetch failed", "/api/search.messages"):
        assert useful in report


def test_upstream_never_sees_sentry_headers(sent):
    saw = {}
    asyncio.run(busy_minute(saw))
    assert saw and not {"sentry-trace", "baggage"} & {name.lower() for name in saw}


def test_a_span_that_cannot_be_scrubbed_goes_out_empty(sent, monkeypatch):
    # The SDK sends the original span when the hook raises, so the hook must not.
    def broken(_text):
        raise ValueError("no")

    monkeypatch.setattr(observability, "redact", broken)
    with sentry_sdk.start_span(name="span-name", attributes={"url.full": "span-attribute"}):
        pass
    report = sent()
    assert "span-name" not in report and "span-attribute" not in report


def test_off_without_a_dsn(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.setattr(sentry_sdk, "init", lambda **_options: pytest.fail("started without a DSN"))
    assert observability.init_sentry() is False


@pytest.mark.parametrize("environment, rate, expected", [
    ("", "", 0.1), ("development", "", 1.0), ("", "0.5", 0.5), ("", "2", 0.1), ("", "often", 0.1),
])
def test_sample_rate(monkeypatch, environment, rate, expected):
    options = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **given: options.update(given))
    monkeypatch.setenv("SENTRY_DSN", "https://public@sentry.invalid/1")
    monkeypatch.setenv("SENTRY_ENVIRONMENT", environment)
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", rate)
    assert observability.init_sentry()
    assert options["traces_sample_rate"] == expected


def test_the_dsn_may_be_in_the_env_file(monkeypatch, tmp_path):
    monkeypatch.setenv("SENTRY_DSN", "")
    monkeypatch.delenv("SENTRY_DSN")   # set first, so that what main() loads is undone afterwards
    (tmp_path / ".env").write_text("SENTRY_DSN=https://public@sentry.invalid/1\n")
    seen = []
    monkeypatch.setattr(observability, "init_sentry", lambda: seen.append(os.environ.get("SENTRY_DSN")))
    monkeypatch.setattr("slackrelay.redact.install", lambda: None)
    monkeypatch.setattr(asyncio, "run", lambda job: job.close())
    monkeypatch.setattr(sys, "argv", ["slackrelay", "--demo", "--env", str(tmp_path / ".env")])
    main()
    assert seen == ["https://public@sentry.invalid/1"]


@pytest.mark.parametrize("text, kept", [
    ("from 2a00::1234 port", "from [ip] port"), ("fe80::1%wlan0", "[ip]%wlan0"), ("[2001:db8::]:443", "[[ip]]:443"),
    ("from ::1", "from [ip]"), ("[::1]:8080", "[[ip]]:8080"), ("::ffff:10.0.0.1", "[ip][ip]"), ("rows[::2]", "rows[::2]"),
    ("at 12:30:45", "at 12:30:45"), ("rows[::-1]", "rows[::-1]"), ("std::string", "std::string"),
])
def test_addresses_are_scrubbed_and_code_is_not(text, kept):
    assert observability.scrub(text) == kept
