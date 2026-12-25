"""No credentials, and no school data, in the logs. Plan §6.7 and §6.8 item 9."""

import json
import logging

import pytest

from symmagister_relay import redact
from symmagister_relay.observability import DATA_COLLECTION, init_sentry, scrub

from .conftest import KEY, OPERATOR, SECRET
from .test_api import settle

JWT = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiIxMjM0NSJ9.c2lnbmF0dXJl"


@pytest.mark.parametrize("line", [
    "m6loapp://oauth2redirect/#code=GEHEIM&id_token=GEHEIM&state=GEHEIM",
    "https://accounts.magister.net/connect/authorize?client_id=M6LOAPP&state=GEHEIM&nonce=GEHEIM&code_challenge=GEHEIM&login_hint=GEHEIM",
    "code=GEHEIM&redirect_uri=x&client_id=M6LOAPP&code_verifier=GEHEIM",
    "refresh_token=GEHEIM&grant_type=refresh_token",
    '{"access_token": "GEHEIM", "refresh_token":"GEHEIM", "expires_in": 3600, "id_token": "GEHEIM"}',
    "{'access_token': 'GEHEIM', 'refresh_token': 'GEHEIM'}",
    "Authorization: Bearer GEHEIM", "{'Authorization': 'Bearer GEHEIM'}", "bearer GEHEIM", '"authorization": "GEHEIM"',
    "Cookie: XSRF-TOKEN=GEHEIM; idsrv.session=GEHEIM", "Set-Cookie: a=GEHEIM; path=/", "X-XSRF-TOKEN: GEHEIM",
    "X-Relay-Key: GEHEIM", '{"device_token":"GEHEIM"}', "password=GEHEIM&username=GEHEIM",
])
def test_credentials_are_redacted(line):
    clean = redact.redact(line)
    assert "GEHEIM" not in clean and redact.REDACTED in clean


def test_a_bare_jwt_is_redacted():
    assert redact.redact(f"token was {JWT} ok") == f"token was {redact.REDACTED} ok"


@pytest.mark.parametrize("line", ["Magister answered 429 on /personen/{n}/afspraken", "signed in to Magister",
                                  "listening on 0.0.0.0:8787", "error code 5 in state machine"])
def test_ordinary_lines_stay_readable(line):
    assert redact.redact(line) == line


def _logger(stream):
    handler = logging.StreamHandler(stream)
    handler.addFilter(redact.RedactFilter())
    logger = logging.Logger("test")
    logger.addHandler(handler)
    return logger


def test_filter_covers_arguments_and_exceptions(capsys):
    import sys
    logger = _logger(sys.stderr)
    logger.info("got %s", {"access_token": "GEHEIM"})
    try:
        raise ValueError("refresh_token=GEHEIM")
    except ValueError:
        logger.exception("oops code=GEHEIM")
    logger.info("%d", "not a number")
    err = capsys.readouterr().err
    assert "GEHEIM" not in err and "ValueError" in err and "Traceback" in err and "unprintable" in err


async def test_nothing_private_is_logged(fresh, caplog, clock):
    """Every flow, at DEBUG, before any redaction: the relay's own lines must not need the filter."""
    caplog.set_level(logging.DEBUG)
    fresh.governor.burst = fresh.governor.tokens = 1000.0
    start = await (await fresh.client.post("/login/start", json={"school": "mijnschool", "username": "leerling77"},
                                           headers=OPERATOR)).json()
    redirect = fresh.fake.browser(start["url"])
    await fresh.complete(start["login_id"], "m6loapp://oauth2redirect/#error=x", 400)
    await fresh.complete(start["login_id"], redirect)
    fresh.phone = await fresh.pair("Telefoon van Sam")
    secrets = [KEY, SECRET, fresh.fake.access, fresh.fake.refresh, redirect.split("code=")[1].split("&")[0],
               fresh.fake.token_calls[0]["code_verifier"], start["login_id"], fresh.phone["Authorization"].split()[1]]
    fresh.fake.fail = {"afspraken": [(500, "")], "extracijferkolominfo": [(404, "")]}
    await fresh.get("/schedule", 502)
    fresh.governor.blocked_until = 0
    for path in ("/session", "/schedule", "/grades", "/messages?q=museum", "/messages", "/messages/9012"):
        await fresh.get(path)
    await settle(fresh)
    await fresh.client.get("/api/v1/messages/9012/attachments/8101", headers=fresh.phone)
    await fresh.post("/messages/9012/read")
    for path in ("/assignments", "/studiewijzers", "/studiewijzers/8201/sections/82011", "/activities", "/activities/8401",
                 "/absences", "/contacts?q=Kuipers"):
        await fresh.get(path)
    await fresh.post("/activities/8401/elements/8501/subscribe")
    await fresh.post("/messages", {"nonce": "redaction-nonce-1", "to": ["603"], "subject": "Onderwerp-geheim",
                                   "body": "Inhoud-geheim"})
    await fresh.get("/messages/9010")
    fresh.fake.fail = {"berichten/berichten": [(500, "")]}
    await fresh.post("/messages", {"nonce": "redaction-nonce-2", "body": "Inhoud-geheim", "reply_to": "9010"}, 409)
    fresh.governor.blocked_until = 0
    clock.forward(hours=2)
    await fresh.get("/messages")
    secrets += [fresh.fake.access, fresh.fake.refresh]
    fresh.fake.refresh = "gone"
    clock.forward(hours=2)
    fresh.fake.fail = {"mappen/alle": [(429, {"secondsLeft": 5})]}
    await fresh.get("/messages")
    await fresh.relay.poll_once()
    await fresh.post("/unpair")
    # Not aiohttp.access: __main__ turns the access log off (its lines have ids and searches in them).
    lines = [r.getMessage() for r in caplog.records if r.name.startswith(("symmagister", "aiohttp"))
             and r.name != "aiohttp.access"]
    text = "\n".join(lines)
    assert "Magister answered 500 on personen/{n}/afspraken" in text and "a new login is needed" in text
    school = ["Sam", "Vries", "31001", "Wiskunde", "wisb", "Proefwerk", "stadsmuseum", "museum", "Yilmaz", "7,5", "7.5", "9012",
              "inpaklijst", "leerling77", "mijnschool", "Telefoon van",
              "Kuipers", "geheim", "Uitleguur", "samenvatting", "Berlijn", "veerconstante", "Gouden"]
    for private in secrets + school:
        assert private not in text, private


# ---------------------------------------------------------------- Sentry
def test_sentry_is_off_without_a_dsn(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert init_sentry() is False


def test_sentry_gets_no_bodies_queries_or_variables(monkeypatch):
    """A real SDK client with a transport that keeps what would have been sent."""
    sentry_sdk = pytest.importorskip("sentry_sdk")
    sent = []

    class Keep(sentry_sdk.transport.Transport):
        def capture_envelope(self, envelope):
            sent.append(envelope)

    real = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: real(**kw, transport=Keep))
    monkeypatch.setenv("SENTRY_DSN", "https://key@sentry.example/1")
    assert init_sentry() is True
    grade = "".join(["8,", "25"])       # a local variable. Source lines are sent along, so it isn't written out here.
    secret = "refresh_token=" + "x" * 30
    try:
        try:
            raise RuntimeError(f"{secret} {len(grade)}")
        except RuntimeError:
            logging.getLogger("symmagister.test").exception("failed with %s", secret)
        sentry_sdk.flush()
        body = b"".join(e.serialize() for e in sent)
        assert b"RuntimeError" in body and b"x" * 30 not in body and grade.encode() not in body
        event = next(i.payload.json for e in sent for i in e.items if i.type == "event")
        frames = event["exception"]["values"][0]["stacktrace"]["frames"]
        assert all("vars" not in f for f in frames)
    finally:
        sentry_sdk.get_client().close(timeout=0)
        real(dsn=None)


def test_scrub_and_settings():
    assert scrub({"a": ["code=GEHEIM", 5, None], "b": ("x",)}) == {"a": [f"code={redact.REDACTED}", 5, None], "b": ["x"]}
    assert DATA_COLLECTION["http_bodies"] == [] and DATA_COLLECTION["stack_frame_variables"] is False
    json.dumps(DATA_COLLECTION)
