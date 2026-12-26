"""Nothing private in the logs (plan 4.6, item 10), and the docs name every route."""

import logging
import re
from pathlib import Path

from conftest import pair

from sympress_relay.web import API

DOCS = Path(__file__).resolve().parents[2] / "docs"


async def test_logs_hold_no_secrets(client, sites, caplog, settle):
    caplog.set_level(logging.DEBUG)
    code = client.pairing.new_code()
    await client.post(API + "/pair", json={"code": "nope", "name": "Telefoon van Jan"})
    resp = await client.post(API + "/pair", json={"code": code, "name": "Telefoon van Jan"})
    token = (await resp.json())["device_token"]
    phone = await pair(client)
    feed = (await phone("POST", "/feeds", {"url": sites.base + "/rss"}))["feed"]
    rows = (await phone.get("/entries"))["entries"]
    urls = []
    for e in rows:
        d = await phone.get(f"/entries/{e['id']}")
        urls += [d["image_url"]] if d["image_url"] else []
    for url in urls:
        await client.get(url)
    await phone.get("/search?q=gemeente")
    await phone("POST", "/feeds", {"url": sites.base + "/weg"}, status=400)
    sites.status["/rss"] = 500
    await client.relay.refresh_feed(feed["id"])
    await settle()
    text = "\n".join(r.getMessage() for r in caplog.records if r.name != "aiohttp.access")  # off outside tests, see below
    assert "feed 1 fetched, 4 new" in text and "feed 1 failed" in text
    signature = re.search(r"s=([0-9a-f]+)", urls[0])[1]
    for secret in (code, token, phone.headers["Authorization"].split()[1], "Bearer", signature, client.store.get("secret"),
                   "Jan", "Vol artikel", "samenvatting", "gemeente", sites.base):
        assert secret not in text, secret


def test_no_access_log():
    source = (Path(__file__).resolve().parents[1] / "sympress_relay/__main__.py").read_text()
    assert "access_log=None" in source


def test_every_route_is_documented(client):
    text = (DOCS / "PROTOCOL.md").read_text()
    for route in client.app.router.routes():
        path = re.sub(r":[^{}]*(\{[^}]*\})?[^{}]*\}", "}", route.resource.canonical)
        if route.method != "HEAD":
            assert f"{route.method} {path.removeprefix(API)}" in text, (route.method, path)


def test_error_reports_hold_no_reading_data(monkeypatch):
    import sentry_sdk

    from sympress_relay.observability import init_sentry
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert init_sentry() is False
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: seen.update(options))
    seen = {}
    monkeypatch.setenv("SENTRY_DSN", "https://a@sentry.example/1")
    assert init_sentry() is True
    assert seen["auto_enabling_integrations"] is False and seen["trace_propagation_targets"] == []
    data = seen["data_collection"]
    assert not data["user_info"] and not data["stack_frame_variables"] and data["http_bodies"] == []
    assert data["url_query_params"] == data["cookies"] == data["http_headers"]["request"] == {"mode": "off"}


def test_the_pairing_code_is_only_printed_to_a_person():
    from sympress_relay.__main__ import pairing_hint
    from sympress_relay.pairing import Pairing

    pairing = Pairing(lambda: 0)
    shown = pairing_hint(pairing, demo=False, terminal=True)
    assert pairing.current() in shown
    pairing = Pairing(lambda: 0)
    hint = pairing_hint(pairing, demo=False, terminal=False)
    assert not pairing.current() and not re.search(r"\d{6}", hint)
    assert "123456" in pairing_hint(Pairing(lambda: 0, fixed="123456"), demo=True, terminal=False)


def test_error_reports_carry_no_messages():
    from sympress_relay.observability import _without_messages

    event = {"exception": {"values": [{"type": "ValueError", "value": "https://geheim.example/a"}]},
             "logentry": {"message": "background work failed: %s"}}
    assert _without_messages(event, None) == {"exception": {"values": [{"type": "ValueError"}]},
                                             "logentry": {"message": "background work failed: %s"}}
