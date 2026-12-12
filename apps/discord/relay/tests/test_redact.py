"""The token and relay key must never reach the logs, even inside an exception."""

import logging

import pytest

from symrelay.redact import RedactFilter, redact

TOKEN = "MTIzNDU2Nzg5YWJjZGVmZ2hpamtsbW5vcA.Gq9xyzAbCdEfGhIjKlMnOpQrStUv"  # discord user token shape
KEY = "sekrit-relay-key-0123456789"


@pytest.mark.parametrize("text", [
    "login failed with Authorization: " + TOKEN,
    'headers {"Authorization": "' + TOKEN + '"}',
    "GET /x?token=" + TOKEN + "&y=1",
    "GET /media/abc?key=" + KEY + "&s=64",
    "relay key X-Relay-Key: " + KEY,
    "Bearer " + TOKEN,
    "ticket mfa.AbCdEf-GhIjKlMn",
])
def test_redact_removes_secrets(text):
    out = redact(text)
    assert TOKEN not in out and KEY not in out and "AbCdEf" not in out
    assert "[REDACTED]" in out


def test_redact_leaves_normal_text_alone():
    assert redact("message from alice in #general") == "message from alice in #general"
    assert redact("status 429 rate_limited, retry_after 1.5") == "status 429 rate_limited, retry_after 1.5"


def test_redact_filter_covers_args_and_tracebacks():
    log = logging.getLogger("symrelay.test")
    h = logging.Handler()
    seen = []
    h.emit = lambda rec: seen.append(rec.getMessage() + (rec.exc_text or ""))
    h.addFilter(RedactFilter())
    log.addHandler(h)
    try:
        log.warning("sign-in failed, Authorization: %s", TOKEN)
        try:
            raise RuntimeError("bad header X-Relay-Key: " + KEY)
        except RuntimeError:
            log.exception("boom")
    finally:
        log.removeHandler(h)
    text = "\n".join(seen)
    assert TOKEN not in text and KEY not in text and "RuntimeError" in text
