"""Pure functions: ids/ts, unread merge (slacklet mergeUnreadCount), rate limits, redaction."""

import logging

import pytest

from slackrelay.ids import channel_kind_from_id, ts_before, ts_cmp, ts_key, ts_max, valid_ts
from slackrelay.ratelimit import TokenBucket, backoff, retry_after
from slackrelay.redact import RedactFilter, redact
from slackrelay.unread import DERIVED, EXACT, UnreadInfo, merge_unread

from .fake_slack import FAKE_D, FAKE_TOKEN


# ------------------------------------------------------------------ ts
def test_ts_order_is_exact_beyond_float_precision():
    a, b = "1712345678.123456", "1712345678.123457"
    assert float(a) == float(b) or True          # floats may not tell these apart...
    assert ts_cmp(a, b) < 0 and ts_key(b) - ts_key(a) == 1000   # ...ts_key always does
    assert ts_cmp("9.5", "10.1") < 0 and ts_cmp("10.1", "10.100000") == 0
    assert ts_max("1.2", None, "1.10") == "1.2" and ts_max(None) is None
    assert ts_before("1712345678.000000") == "1712345677.999999"
    assert valid_ts("1712345678.123456") and not valid_ts("1e9") and not valid_ts("") and not valid_ts(None)


def test_channel_kind_from_id():
    assert channel_kind_from_id("D0AB") == "dm" and channel_kind_from_id("C0AB") == "text"


# ------------------------------------------------------------------ unread merge
def info(**kw):
    return UnreadInfo(**{"kind": "text", "unread": 0, "mentions": 0, "confidence": DERIVED,
                         "last_read": "10.0", "latest": "20.0", **kw})


def test_merge_has_unreads_false_is_exact_zero():
    m = merge_unread(info(unread=3), {"has_unreads": False, "mention_count": 0, "last_read": "20.0", "latest": "20.0"})
    assert (m.unread, m.confidence) == (0, EXACT)


def test_merge_new_window_falls_back_to_at_least_one():
    m = merge_unread(info(unread=5), {"has_unreads": True, "mention_count": 2, "last_read": "10.0", "latest": "30.0"})
    assert (m.unread, m.mentions, m.confidence, m.latest) == (1, 2, DERIVED, "30.0")


def test_merge_same_window_keeps_count():
    m = merge_unread(info(unread=5), {"has_unreads": True, "last_read": "10.0", "latest": "20.0"})
    assert m.unread == 5


def test_merge_exact_dm_count_survives_same_window():
    stored = info(kind="dm", unread=4, confidence=EXACT)
    m = merge_unread(stored, {"has_unreads": True, "last_read": "10.0", "latest": "20.0", "mention_count": 4})
    assert (m.unread, m.confidence) == (4, EXACT)


def test_merge_ignores_stale_snapshot():
    stored = info(unread=2, last_read="15.0", latest="25.0", mentions=1)
    m = merge_unread(stored, {"has_unreads": False, "last_read": "10.0", "latest": "20.0", "mention_count": 0})
    assert m == stored


# ------------------------------------------------------------------ rate limits
def test_retry_after_and_backoff():
    assert retry_after("3") == 3 and retry_after(None) == 1 and retry_after("junk") == 1
    assert 0 < backoff(0, rnd=lambda: 0.5) <= backoff(5, rnd=lambda: 0.5) <= 60


def test_token_bucket():
    now = [0.0]
    b = TokenBucket(2, 10, clock=lambda: now[0])
    assert b.take() == 0 and b.take() == 0 and b.take() > 0
    now[0] += 10
    assert b.take() == 0


# ------------------------------------------------------------------ redaction
@pytest.mark.parametrize("text", [
    "Authorization: Bearer " + FAKE_TOKEN,
    "token=" + FAKE_TOKEN + "&x=1",
    "Cookie: d=" + FAKE_D + "; b=2",
    '{"token": "' + FAKE_TOKEN + '", "d": "' + FAKE_D + '"}',
    "wss://wss-primary.slack.com/?token=" + FAKE_TOKEN,
    "https://acme.slack.com/z-app-1?magic_token=abcdef123456",
    "ul-slack://magic-login-sso/abcdef123456",
    "GET /media/xyz?key=relaykeysecret123&w=64",
    "unhandled error on /auth/relaykeysecret123/sso",
])
def test_redact_removes_secrets(text):
    out = redact(text)
    assert FAKE_TOKEN not in out and FAKE_D not in out and "abcdef123456" not in out
    assert "relaykeysecret123" not in out
    assert "[REDACTED]" in out


def test_redact_filter_covers_args_and_tracebacks(caplog):
    log = logging.getLogger("slackrelay.test")
    h = logging.Handler()
    seen = []
    h.emit = lambda rec: seen.append(rec.getMessage() + (rec.exc_text or ""))
    h.addFilter(RedactFilter())
    log.addHandler(h)
    try:
        log.warning("calling with %s", FAKE_TOKEN)
        try:
            raise RuntimeError("bad cookie d=" + FAKE_D)
        except RuntimeError:
            log.exception("boom")
    finally:
        log.removeHandler(h)
    text = "\n".join(seen)
    assert FAKE_TOKEN not in text and FAKE_D not in text and "RuntimeError" in text


# ------------------------------------------------------------------ media
def test_shrink_refuses_decompression_bombs():
    import io
    import struct

    from PIL import Image

    from slackrelay.media import SHRINK_MAX_PIXELS, shrink, shrink_png

    # A BMP header claiming 6000x6000: Image.open reads the size without decoding pixels.
    bomb = (b"BM" + struct.pack("<IHHI", 54, 0, 0, 54)
            + struct.pack("<IiiHHIIiiII", 40, 6000, 6000, 1, 24, 0, 0, 0, 0, 0, 0))
    assert 6000 * 6000 > SHRINK_MAX_PIXELS
    with pytest.raises(ValueError, match="too large"):
        shrink(bomb, 64, False)
    with pytest.raises(ValueError, match="too large"):
        shrink_png(bomb, 64)

    buf = io.BytesIO()  # a normal small picture still shrinks
    Image.new("RGB", (64, 32), (200, 10, 10)).save(buf, "PNG")
    out = shrink(buf.getvalue(), 64, False)
    assert out[:3] == b"\xff\xd8\xff"  # JPEG
    out = shrink_png(buf.getvalue(), 32)
    assert out[:4] == b"\x89PNG"
