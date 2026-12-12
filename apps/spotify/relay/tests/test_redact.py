"""Phone tokens, pairing codes and Spotify credentials must never reach the logs."""

import logging

from symspot_relay.redact import RedactFilter, install, redact

PHONE_TOKEN = "abc123def456ghi789jkl012mno345pqr678"
SPOTIFY_TOKEN = "BQD3x8kL2mN9pQ4rS7tU1vW6yZ0aB5cD8eF3gH6jK9lM2nP4qR7sT0uV3wX6"
REFRESH_TOKEN = "AQB8rT2yU5vW9xZ1aC4dE7fG0hI3jK6lM9nO2pQ5rS8tU1vW4xY7zA0bC3dE6fG9"
CLIENT_SECRET = "9f8e7d6c5b4a3210fedcba9876543210"
PAIRING_CODE = "KQ7M4HXT"
CSRF = "csrf-abcdef0123456789-_"
HOOK_KEY = "hookkey-abcdef0123456789-_"


def test_redact_removes_phone_token():
    assert PHONE_TOKEN not in redact("header X-Symspot-Token: " + PHONE_TOKEN)
    assert PHONE_TOKEN not in redact('headers {"X-Symspot-Token": "' + PHONE_TOKEN + '"}')
    assert PHONE_TOKEN not in redact("GET /v1/art/track/xyz?t=" + PHONE_TOKEN + "&w=64")


def test_redact_removes_spotify_credentials():
    assert SPOTIFY_TOKEN not in redact("Authorization: Bearer " + SPOTIFY_TOKEN)
    assert SPOTIFY_TOKEN not in redact('{"Authorization": "Bearer ' + SPOTIFY_TOKEN + '"}')
    assert REFRESH_TOKEN not in redact('{"refresh_token": "' + REFRESH_TOKEN + '"}')
    assert REFRESH_TOKEN not in redact("grant_type=refresh_token&refresh_token=" + REFRESH_TOKEN)
    assert CLIENT_SECRET not in redact("client_secret=" + CLIENT_SECRET)
    assert CLIENT_SECRET not in redact('{"client_secret": "' + CLIENT_SECRET + '"}')


def test_redact_removes_pairing_and_site_secrets():
    assert PAIRING_CODE not in redact("GET /pair?code=" + PAIRING_CODE.lower())
    assert CSRF not in redact("X-Symspot-CSRF: " + CSRF)
    assert HOOK_KEY not in redact("X-Hook-Key: " + HOOK_KEY)
    assert "token=" + PHONE_TOKEN not in redact("POST /pair/poll token=" + PHONE_TOKEN)


def test_redact_leaves_normal_text_alone():
    assert redact("playback of track 4 Ky on account main") == "playback of track 4 Ky on account main"
    assert redact("status 429, Retry-After: 2") == "status 429, Retry-After: 2"
    assert redact("GET /v1/search?q=abba&type=track") == "GET /v1/search?q=abba&type=track"
    assert redact("code 200 OK") == "code 200 OK"


def test_redact_filter_covers_args_and_tracebacks():
    log = logging.getLogger("symspot_relay.test")
    h = logging.Handler()
    seen = []
    h.emit = lambda rec: seen.append(rec.getMessage() + (rec.exc_text or ""))
    h.addFilter(RedactFilter())
    log.addHandler(h)
    try:
        log.warning("request failed, X-Symspot-Token: %s", PHONE_TOKEN)
        try:
            raise RuntimeError("upstream said Authorization: Bearer " + SPOTIFY_TOKEN)
        except RuntimeError:
            log.exception("boom")
    finally:
        log.removeHandler(h)
    text = "\n".join(seen)
    assert PHONE_TOKEN not in text and SPOTIFY_TOKEN not in text and "RuntimeError" in text


def test_install_attaches_once_to_root_handlers():
    root = logging.getLogger()
    before = len(root.handlers)
    install()
    install()  # a second call must not stack filters
    for h in root.handlers:
        n = sum(isinstance(x, RedactFilter) for x in h.filters)
        assert n <= 1
    assert len(root.handlers) == before or not root.handlers
