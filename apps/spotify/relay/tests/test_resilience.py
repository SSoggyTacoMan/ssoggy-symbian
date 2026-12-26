"""S5: Spotify errors as one catalogue, old copies when Spotify fails, health and canary."""

from __future__ import annotations

import time

import pytest
from aiohttp.test_utils import make_mocked_request

from symspot_relay import health
from symspot_relay.api import REVALIDATE_MAX_S, _cache_key, _same_playlist
from symspot_relay.state import PlayerSync
from symspot_relay.webapi import (
    QUOTA_BACKOFF_S,
    ApiError,
    backoff_seconds,
    error_body,
    phone_error,
)

QUOTA_BODY = {"error": {"status": 429, "message": "Quota exceeded for this account", "reason": "QUOTA_EXCEEDED"}}


@pytest.fixture
def ready(signed_in, auth_headers):
    return auth_headers


def calls_to(spotify, path):
    return sum(1 for c in spotify.calls if c[:2] == ("GET", path))


# --- the catalogue ------------------------------------------------------------


@pytest.mark.parametrize(
    ("exc", "code", "status"),
    [
        (ApiError(429, "rate_limited"), "rate_limited", 503),
        (ApiError(429, "QUOTA_EXCEEDED"), "quota_exceeded", 503),
        (ApiError(403, "PREMIUM_REQUIRED"), "premium_required", 403),
        (ApiError(403, "http_error"), "not_allowed", 403),
        (ApiError(401, "not_signed_in"), "not_signed_in", 503),
        (ApiError(401, "signed_out"), "signed_out", 503),
        (ApiError(404, "NO_ACTIVE_DEVICE"), "no_device", 404),
        (ApiError(404, "http_error"), "not_found", 404),
        (ApiError(0, "network"), "spotify_unreachable", 502),
        (ApiError(500, "http_error"), "spotify_error", 502),
    ],
)
def test_catalogue(exc, code, status):
    assert phone_error(exc) == (code, status)


def test_error_body_carries_the_wait():
    assert error_body(ApiError(429, "rate_limited", "slow", retry_after=42.4)) == {
        "error": "rate_limited", "message": "slow", "retry_s": 42}
    assert "retry_s" not in error_body(ApiError(500, "http_error"))


def test_backoff():
    assert backoff_seconds(ApiError(429, "rate_limited")) == 10
    assert backoff_seconds(ApiError(429, "rate_limited", retry_after=90)) == 90
    assert backoff_seconds(ApiError(429, "QUOTA_EXCEEDED")) == QUOTA_BACKOFF_S
    assert backoff_seconds(ApiError(429, "rate_limited", retry_after=10**6)) == 3600


# --- through the relay ------------------------------------------------------------


async def test_long_retry_after_is_passed_on(client, spotify, ready):
    spotify.fail_next["GET /me/tracks"] = (429, {"error": {"status": 429, "message": "slow down"}},
                                           {"Retry-After": "120"})
    resp = await client.get("/v1/liked", headers=ready)
    assert resp.status == 503
    body = await resp.json()
    assert body["error"] == "rate_limited" and body["retry_s"] == 120
    assert resp.headers["Retry-After"] == "120"


async def test_quota_exceeded_is_not_retried(client, spotify, ready, services):
    spotify.fail_next["GET /me/tracks"] = (429, QUOTA_BODY)
    resp = await client.get("/v1/liked", headers=ready)
    assert (await resp.json())["error"] == "quota_exceeded"
    assert calls_to(spotify, "/me/tracks") == 1  # retrying a used-up quota only burns more
    assert services.main.api.last_limited_reason == "QUOTA_EXCEEDED"


async def test_premium_required(client, spotify, ready):
    spotify.fail_next["GET /me/tracks"] = (403, {"error": {"status": 403, "message": "Premium required"}})
    resp = await client.get("/v1/liked", headers=ready)
    assert resp.status == 403 and (await resp.json())["error"] == "premium_required"


async def test_revoked_sign_in_says_signed_out(client, services, auth_headers):
    services.main.auth.settings.update(client_id="0123456789abcdef0123456789abcdef")
    services.main.auth.tokens.save({"refresh_token": "revoked"})
    resp = await client.get("/v1/liked", headers=auth_headers)
    assert (await resp.json())["error"] == "signed_out"


async def test_stale_copy_when_spotify_is_out_of_quota(client, spotify, ready, services):
    fresh = await (await client.get("/v1/playlists", headers=ready)).json()
    assert "stale" not in fresh
    services.main.cache.entries.clear()  # the TTL ran out
    spotify.fail_next["GET /me/playlists"] = (429, QUOTA_BODY)
    resp = await client.get("/v1/playlists", headers=ready)
    assert resp.status == 200
    body = await resp.json()
    assert body["stale"] is True and body["stale_reason"] == "quota_exceeded"
    assert body["items"] == fresh["items"]
    assert abs(body["saved_ms"] - time.time() * 1000) < 60_000


async def test_no_stale_copy_for_not_found_or_after_an_edit(client, spotify, ready, services):
    await client.get("/v1/playlists", headers=ready)
    services.main.cache.clear()  # a playlist edit: the old copy is wrong now
    spotify.fail_next["GET /me/playlists"] = (429, QUOTA_BODY)
    assert (await client.get("/v1/playlists", headers=ready)).status == 503


PL = "/v1/playlist/" + "p" * 22


async def test_unchanged_playlist_costs_one_small_call(client, spotify, ready, services):
    first = await (await client.get(PL, headers=ready)).json()
    assert first["snapshot_id"] == "snap-1"
    services.main.cache.entries.clear()  # the TTL ran out
    spotify.calls.clear()
    again = await (await client.get(PL, headers=ready)).json()
    assert again["items"] == first["items"]
    paths = [(c[1], c[2].get("fields")) for c in spotify.calls if c[1].startswith("/playlists")]
    assert paths == [("/playlists/" + "p" * 22, "snapshot_id")]


async def test_changed_playlist_is_fetched_again(client, spotify, ready, services):
    await client.get(PL, headers=ready)
    services.main.cache.entries.clear()
    spotify.snapshot = "snap-2"  # edited in another Spotify app
    spotify.calls.clear()
    body = await (await client.get(PL, headers=ready)).json()
    assert body["snapshot_id"] == "snap-2"
    assert calls_to(spotify, "/playlists/" + "p" * 22 + "/items")


async def test_snapshot_check_failing_falls_back_to_a_full_fetch(client, spotify, ready, services):
    await client.get(PL, headers=ready)
    services.main.cache.entries.clear()
    spotify.fail_next["GET /playlists/" + "p" * 22] = (500, {"error": {"status": 500, "message": "x"}})
    resp = await client.get(PL, headers=ready)
    assert resp.status == 200 and (await resp.json())["items"]


async def test_fresh_skips_the_snapshot_shortcut(client, spotify, ready, services):
    await client.get(PL, headers=ready)
    spotify.calls.clear()
    await client.get(PL + "?fresh=1", headers=ready)
    assert calls_to(spotify, "/playlists/" + "p" * 22 + "/items")


async def test_fresh_reload_refreshes_the_normal_copy(client, spotify, ready, services):
    await client.get("/v1/playlists?fresh=1", headers=ready)
    spotify.calls.clear()
    await client.get("/v1/playlists", headers=ready)
    assert not calls_to(spotify, "/me/playlists")  # served from the copy fresh=1 stored


def test_last_good_is_bounded():
    from symspot_relay.api import STALE_MAX, TtlCache

    cache = TtlCache()
    for i in range(STALE_MAX + 20):
        cache.put(f"k{i}", 60, {"n": i})
    assert len(cache.last_good) == STALE_MAX
    assert cache.stale("k0") is None and cache.stale(f"k{STALE_MAX + 19}")[1] == {"n": STALE_MAX + 19}


async def test_poller_backs_off_after_quota(services, spotify, signed_in):
    sync: PlayerSync = services.main.sync
    spotify.fail_next["GET /me/player"] = (429, QUOTA_BODY)
    await sync.poll()
    assert services.main.hub.state["error"] == "quota_exceeded"
    assert sync.interval() > QUOTA_BACKOFF_S - 5
    await sync.poll()  # Spotify answers again: back to normal pace
    assert sync.interval() <= 20


async def test_poller_is_slower_when_the_phone_plays(services, signed_in):
    hub = services.main.hub
    hub.last_watch = time.monotonic()
    await hub.update(signed_in=True, playing=True, device={"is_phone": False})
    assert services.main.sync.interval() == 2.0
    await hub.update(device={"is_phone": True})
    assert services.main.sync.interval() == 5.0


# --- health and canary ------------------------------------------------------------


async def test_status_needs_pairing(client):
    assert (await client.get("/v1/status")).status == 401


async def test_status(client, ready):
    resp = await client.get("/v1/status", headers=ready)
    body = await resp.json()
    assert resp.status == 200
    assert body["canary"]["librespot"] == "missing"  # tests run without librespot
    assert body["tools"]["librespot"] == ""
    assert {"web_api_calls", "last_limited_ms", "last_limited_reason"} <= set(body["quota"])
    assert body["python"] and isinstance(body["disk_free_mb"], int)
    text = await resp.text()
    assert "refresh" not in text and "token" not in text.lower()


def test_canary_states():
    c = health.Canary()
    kw = {"installed": True, "playing_here": True}
    assert c.check(installed=False, status="ready", playing_here=True, flowing=False)["librespot"] == "missing"
    assert c.check(status="needs_login", flowing=False, **kw)["librespot"] == "signed_out"
    assert c.check(status="error", flowing=False, **kw)["librespot"] == "broken"
    assert c.check(status="starting", flowing=False, **kw)["librespot"] == "starting"
    assert c.check(status="ready", flowing=True, **kw)["librespot"] == "ok"
    assert c.check(status="ready", flowing=False, now=100.0, **kw)["detail"] == "loading"
    late = c.check(status="ready", flowing=False, now=100.0 + health.CANARY_SILENCE_S, **kw)
    assert late["librespot"] == "broken" and "no sound" in late["detail"]
    assert c.check(status="ready", flowing=True, now=200.0, **kw)["librespot"] == "ok"
    assert c.check(installed=True, status="ready", playing_here=False, flowing=False)["librespot"] == "idle"


async def test_tool_version_of_a_real_program(tmp_path):
    tool = tmp_path / "fake-librespot"
    tool.write_text("#!/bin/sh\necho 'librespot 9.9.9 build'\n")
    tool.chmod(0o755)
    versions = health.ToolVersions()
    assert await versions.version("librespot", str(tool)) == "librespot 9.9.9 build"
    assert await versions.version("missing", str(tmp_path / "nope")) == ""
    assert await versions.version("none", None) == ""


async def test_unplayable_song_reaches_the_phone(services):
    import asyncio
    from types import SimpleNamespace

    player = services.main.librespot
    stderr = asyncio.StreamReader()
    stderr.feed_data(b"[2026-12-11T10:00:00Z WARN  librespot_playback::player] "
                     b"Skipping to next track, unable to load track <SpotifyId(\"x\")>: ...\n")
    stderr.feed_eof()
    await player._read_stderr(SimpleNamespace(stderr=stderr))
    assert services.main.hub.state["error"] == "track_unavailable"


# --- review fixes -------------------------------------------------------------------------------
async def test_a_refused_snapshot_check_does_not_fetch_the_whole_list(client, spotify, ready, services):
    await client.get(PL, headers=ready)
    services.main.cache.entries.clear()
    spotify.calls.clear()
    spotify.fail_next["GET /playlists/" + "p" * 22] = (429, QUOTA_BODY)
    resp = await client.get(PL, headers=ready)
    assert resp.status == 200 and (await resp.json())["stale"]
    assert not calls_to(spotify, "/playlists/" + "p" * 22 + "/items")


async def test_an_old_copy_is_fetched_again_even_when_unchanged(client, spotify, ready, services):
    await client.get(PL, headers=ready)
    cache = services.main.cache
    cache.entries.clear()
    cache.last_good = {k: (at - REVALIDATE_MAX_S - 1, v) for k, (at, v) in cache.last_good.items()}
    spotify.calls.clear()
    await client.get(PL, headers=ready)
    assert calls_to(spotify, "/playlists/" + "p" * 22 + "/items")


async def test_resume_points_are_never_taken_from_an_old_copy():
    old = {"snapshot_id": "s", "items": [{"kind": "episode", "resume_ms": 1}]}
    assert await _same_playlist(None, None, old) is False


def test_a_repeated_parameter_keys_on_the_value_that_is_used():
    keys = {_cache_key(make_mocked_request("GET", "/v1/liked?" + q))
            for q in ("offset=0&offset=50", "offset=50&offset=0")}
    assert len(keys) == 2


def test_canary_counts_only_silence_without_a_sound_in_between():
    c = health.Canary()
    kw = {"installed": True, "status": "ready", "playing_here": True, "flowing": False}
    assert c.check(now=100.0, last_audio=99.0, **kw)["librespot"] == "ok"
    assert c.check(now=160.0, last_audio=158.0, **kw)["librespot"] == "ok"
    assert c.check(now=185.0, last_audio=158.0, **kw)["librespot"] == "broken"
