"""What the relay really sends to Sentry: the shipped init_sentry() on the real SDK, with a
transport that records the envelopes instead of posting them."""

import asyncio
import logging
import socket

import pytest
from aiohttp import ClientSession, TCPConnector, web
from aiohttp.abc import AbstractResolver

from symmagister_relay import observability

sentry_sdk = pytest.importorskip("sentry_sdk")
Transport = pytest.importorskip("sentry_sdk.transport").Transport

# One marker per way in. None of them may show up in anything that is sent.
SECRETS = {
    "pasted login address": "pasted-oauth-code",
    "local variable": "local-refresh-token",
    "phone token": "header-phone-token",
    "cookie": "cookie-value",
    "page it came from": "referring-page",
    "search words": "sad-songs",
    "message number": "9012345",
    "pupil number": "3100177",
    "school": "mijnschool",
    "text of an exception": "Sam haalde een 3,2",
    "token in a log line": "logged-access-token",
    "client address": "203.0.113.77",
    "client address (IPv6)": "2a00::1234",
    "info log": "signed in as Sam",
    "user agent": "phone-user-agent",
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


class Here(AbstractResolver):
    """Every name is this computer."""
    async def resolve(self, host, port=0, family=socket.AF_INET):
        return [{"hostname": host, "host": "127.0.0.1", "port": port, "family": socket.AF_INET, "proto": 0, "flags": 0}]

    async def close(self):
        pass


async def busy_minute(upstream_saw):
    """A phone's request that asks Magister something, logs, and then fails."""
    log = logging.getLogger("symmagister.test")
    log.setLevel(logging.INFO)

    async def upstream(request):
        upstream_saw.update(request.headers)
        return web.Response(text="ok")

    async def message(request):
        body = await request.json()
        kept = SECRETS["local variable"]
        log.info("%s", SECRETS["info log"])
        log.warning("refused Bearer %s from %s and %s", SECRETS["token in a log line"], SECRETS["client address"],
                    SECRETS["client address (IPv6)"])
        async with ClientSession(connector=TCPConnector(resolver=Here())) as s:
            await s.get(f"http://{SECRETS['school']}.magister.net:{port}/api/personen/{SECRETS['pupil number']}/afspraken",
                        params={"q": SECRETS["search words"]})
        raise RuntimeError(SECRETS["text of an exception"], len(body), len(kept))

    app = web.Application()
    app.router.add_get("/api/personen/{person}/afspraken", upstream)
    app.router.add_post("/api/v1/messages/{id}", message)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    port = runner.addresses[0][1]
    async with ClientSession() as s:
        r = await s.post(
            f"http://127.0.0.1:{port}/api/v1/messages/{SECRETS['message number']}", params={"q": SECRETS["search words"]},
            json={"redirect": SECRETS["pasted login address"]},
            headers={"Authorization": "Bearer " + SECRETS["phone token"], "User-Agent": SECRETS["user agent"],
                     "Cookie": "d=" + SECRETS["cookie"], "Referer": "http://relay/" + SECRETS["page it came from"]})
        assert r.status == 500
    await runner.cleanup()


def test_nothing_private_is_sent_and_the_report_is_still_useful(sent):
    asyncio.run(busy_minute({}))
    report = sent()
    assert [what for what, secret in SECRETS.items() if secret in report] == []
    # What is left has to be enough to find the bug: the error, where, on which route, after what.
    for useful in ("RuntimeError", "test_observability", "/api/v1/messages/{id}", "refused Bearer", "/api/personen/{n}/afspraken"):
        assert useful in report, useful


def test_magister_never_sees_sentry_headers(sent):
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


def test_a_logged_error_is_reported(sent):
    logging.getLogger("symmagister.test").error("an answer from Magister couldn't be read: %s", "KeyError at normalize.py:1")
    assert "KeyError at normalize.py:1" in sent()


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


@pytest.mark.parametrize("text, kept", [
    ("https://mijnschool.magister.net/api/personen/31001/afspraken?van=1", "https://[school].magister.net/api/personen/{n}/afspraken?[query]"),
    ("https://accounts.magister.net/connect/token", "https://accounts.magister.net/connect/token"),
    ("from ::1", "from [ip]"), ("at 12:30:45", "at 12:30:45"), ("Magister answered 429 on /personen/{n}", "Magister answered 429 on /personen/{n}"),
    ("symmagister-relay/0.1.0", "symmagister-relay/0.1.0"),
])
def test_schools_numbers_and_addresses_are_scrubbed(text, kept):
    assert observability.scrub(text) == kept
