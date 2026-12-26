"""What the relay really sends to Sentry: the shipped init_sentry() on the real SDK, with a
transport that records the envelopes instead of posting them."""

import logging
import subprocess
import sys

import httpx
import pytest
from fastapi import FastAPI, Request

from belle_relay import observability
from belle_relay.openwa import OpenWA, OpenWAError

sentry_sdk = pytest.importorskip("sentry_sdk")
Transport = pytest.importorskip("sentry_sdk.transport").Transport

# One marker per way in. None of them may show up in anything that is sent.
SECRETS = {
    "message text": "see you at eight",
    "local variable": "local-contact-name",
    "phone's key": "bc_header-phone-key",
    "signature header": "header-signature",
    "cookie": "cookie-value",
    "page it came from": "referring-page",
    "value in the URL": "query-value",
    "phone number in the path": "31612345678",
    "phone number in an exception": "31687654321",
    "phone number in a log line": "31611112222",
    "phone number in the gateway path": "31633334444",
    "signed link in a log line": "signed-picture-link",
    "client address": "203.0.113.77",
    "client address (IPv6)": "2001:db8:85a3::8a2e:370:7334",
    "info log": "invited-alice",
    "search words": "birthday-plans",
    "program argument": "argument-file-name",
    "user agent": "phone-user-agent",
    "picture path on WhatsApp's servers": "profile-picture-path",
    "gateway answer": "gateway-echoed-text",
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
    monkeypatch.setenv("SENTRY_RELEASE", "b8c39a37b9d36b153f0e2384e31e480aa572fef4")
    assert observability.init_sentry()

    def read():
        sentry_sdk.flush()
        return "\n".join(envelopes)

    yield read
    sentry_sdk.get_global_scope().set_client(None)


async def busy_minute(gateway_saw):
    """A phone request that calls the gateway, logs, starts a program and then fails."""
    log = logging.getLogger("belle.test")
    log.setLevel(logging.INFO)
    app = FastAPI()

    def gateway(request):
        gateway_saw.update(request.headers)
        return httpx.Response(200)

    @app.post("/chats/{chat}/typing")
    async def typing(chat: str, request: Request):
        body = await request.json()
        kept = SECRETS["local variable"]
        log.info("invite redeemed for %s", SECRETS["info log"])
        log.warning("picture of %s@c.us failed: https://pps.example/v/a.jpg?oh=%s from %s and %s",
                    SECRETS["phone number in a log line"], SECRETS["signed link in a log line"],
                    SECRETS["client address"], SECRETS["client address (IPv6)"])
        log.warning("refused %s", SECRETS["client address (IPv6, short)"])
        async with httpx.AsyncClient(transport=httpx.MockTransport(gateway)) as openwa:
            await openwa.get(f"http://openwa/api/chats/{SECRETS['phone number in the gateway path']}%40c.us/messages",
                             params={"q": SECRETS["search words"]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(gateway)) as cdn:
            await cdn.get(f"https://pps.whatsapp.net/v/{SECRETS['picture path on WhatsApp\'s servers']}.jpg")
        refusing = OpenWA("http://openwa/api", "gateway-key", transport=httpx.MockTransport(
            lambda _: httpx.Response(500, text=SECRETS["gateway answer"])))
        try:
            await refusing._req("POST", "/sessions/s/messages/send-text")
        except OpenWAError as e:
            log.warning("send failed: %s", e)
        finally:
            await refusing.close()
        subprocess.run([sys.executable, "-c", "", SECRETS["program argument"]], check=True)
        raise RuntimeError(f"no chat {SECRETS['phone number in an exception']}@c.us", len(body), len(kept))

    asgi = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=asgi, base_url="http://relay") as phone:
        headers = {"Authorization": "Bearer " + SECRETS["phone's key"], "X-Signature": SECRETS["signature header"],
                   "User-Agent": SECRETS["user agent"], "Cookie": "d=" + SECRETS["cookie"], "Referer": "http://relay/" + SECRETS["page it came from"]}
        r = await phone.post(f"/chats/{SECRETS['phone number in the path']}@c.us/typing",
                             params={"v": SECRETS["value in the URL"]},
                             json={"text": SECRETS["message text"]}, headers=headers)
        assert r.status_code == 500
        # No route: here the SDK falls back to naming the request by its address.
        assert (await phone.get(f"/chat/{SECRETS['phone number in the path']}@c.us")).status_code == 404


async def test_nothing_private_is_sent_and_the_report_is_still_useful(sent):
    await busy_minute({})
    report = sent()
    assert [what for what, secret in SECRETS.items() if secret in report] == []
    # What is left has to be enough to find the bug: the error, where, on which route, after what.
    for useful in ("RuntimeError", '"typing"', "/chats/{chat}/typing", "@c.us failed: https://pps.example/v/a.jpg?[query]",
                   "http://openwa/api/chats/", '"release":"b8c39a37b9d36b153f0e2384e31e480aa572fef4"'):
        assert useful in report


async def test_the_gateway_never_sees_sentry_headers(sent):
    saw = {}
    await busy_minute(saw)
    assert saw and not {"sentry-trace", "baggage"} & {name.lower() for name in saw}


def test_a_span_that_cannot_be_scrubbed_goes_out_empty(sent, monkeypatch):
    # The SDK sends the original span when the hook raises, so the hook must not.
    def broken(_text):
        raise ValueError("no")

    monkeypatch.setattr(observability, "mask", broken)
    with sentry_sdk.start_span(name="span-name", attributes={"url.full": "span-attribute"}):
        pass
    report = sent()
    assert "span-name" not in report and "span-attribute" not in report


def test_ids_survive_the_mask():
    trace_id = "148c396284474036831638318734b5f0"
    assert observability.scrub({"contexts": {"trace": {"trace_id": trace_id}}}) == {"contexts": {"trace": {"trace_id": trace_id}}}
    assert trace_id not in observability.scrub("secret " + trace_id)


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
    ("from 2a00::1234 port", "from [ip] port"), ("fe80::1%wlan0", "[ip]%wlan0"), ("[2001:db8::]:443", "[[ip]]:443"),
    ("from ::1", "from [ip]"), ("[::1]:8080", "[[ip]]:8080"), ("::ffff:10.0.0.1", "[ip][ip]"), ("rows[::2]", "rows[::2]"),
    ("at 12:30:45", "at 12:30:45"), ("rows[::-1]", "rows[::-1]"), ("std::string", "std::string"),
])
def test_addresses_are_scrubbed_and_code_is_not(text, kept):
    assert observability.scrub(text) == kept
