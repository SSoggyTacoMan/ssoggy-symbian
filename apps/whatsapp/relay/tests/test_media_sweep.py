"""The age sweep of the media cache: old files go, fresh ones stay, and a swept file is fetched again
or reported as expired, only ever to the account that owns the message."""

import io
import os
import time

import pytest
from PIL import Image

from belle_relay import config, media

from .conftest import wa_msg

ALICE = "31600000001@c.us"
DAY = 86400


def png_bytes() -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (800, 600), (200, 30, 30)).save(b, "PNG")
    return b.getvalue()


def age(path, days: float) -> None:
    then = time.time() - days * DAY
    os.utime(path, (then, then), follow_symlinks=False)


def put(path, days: float):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 10)
    age(path, days)
    return path


def files_of(root):
    return sorted(p for p in root.rglob("*") if p.is_file())


@pytest.mark.parametrize("suffix", [".raw", ".160.jpg", ".320.jpg", ".640.jpg", ".1280.jpg", ".320.png",
                                    ".m4a", ".360.mp4", ".thumb.jpg", ".jpg", ".48.png", ".none"])
def test_every_kind_of_cached_file_ages_out(tmp_path, suffix):
    old = put(media.cache_path(tmp_path, 1, "old", suffix), 31)
    new = put(media.cache_path(tmp_path, 1, "new", suffix), 29)
    assert media.sweep(tmp_path, 30, time.time()) == (1, 10, 0)
    assert not old.exists()
    assert new.exists()


def test_zero_days_keeps_everything(tmp_path):
    old = put(media.cache_path(tmp_path, 1, "old", ".raw"), 4000)
    assert media.sweep(tmp_path, 0, time.time()) == (0, 0, 0)
    assert old.exists()


def test_sweep_stays_inside_the_account_folders(tmp_path):
    root = tmp_path / "media"
    shared = put(root / "emoji" / "1f600.32.png", 400)
    stray = put(root / "notes.txt", 400)
    outside = put(tmp_path / "relay.db", 400)
    (root / "1").mkdir()
    (root / "1" / "link").symlink_to(tmp_path, target_is_directory=True)
    age(root / "1" / "link", 1)  # a fresh link: neither it nor what it points at goes
    (root / "7").symlink_to(root / "emoji", target_is_directory=True)
    assert media.sweep(root, 30, time.time()) == (0, 0, 0)
    assert shared.exists()
    assert stray.exists()
    assert outside.exists()


def test_no_cache_folder_yet(tmp_path):
    assert media.sweep(tmp_path / "media", 30, time.time()) == (0, 0, 0)


@pytest.mark.parametrize("value,days", [(None, 30), ("", 30), ("0", 0), ("7", 7)])
def test_setting(monkeypatch, value, days):
    monkeypatch.setenv("OPENWA_KEY", "k")
    monkeypatch.delenv("RELAY_MEDIA_DAYS", raising=False)
    if value is not None:
        monkeypatch.setenv("RELAY_MEDIA_DAYS", value)
    assert config.load().media_days == days


def test_negative_setting_refused(monkeypatch):
    monkeypatch.setenv("OPENWA_KEY", "k")
    monkeypatch.setenv("RELAY_MEDIA_DAYS", "-1")
    with pytest.raises(SystemExit):
        config.load()


@pytest.fixture
async def ab(env):
    """Ann has an old picture, an old voice note and a picture from just now; Bob has nothing of hers."""
    a, b = env.user("ann"), env.user("bob")
    await a.link()
    await b.link(chats=[])
    env.fake.history[(a.sid, ALICE)] = [
        wa_msg("a-img", ALICE, "", 1_700_000_001, type_="image", media={"mimetype": "image/png"}),
        wa_msg("a-voice", ALICE, "", 1_700_000_002, type_="voice", media={"mimetype": "audio/ogg; codecs=opus"}),
        wa_msg("a-new", ALICE, "", int(time.time()), type_="image", media={"mimetype": "image/png"}),
    ]
    env.fake.media["a-img"] = (png_bytes(), "image/png")
    assert len((await a.get("/messages", params={"chat": ALICE})).json()["messages"]) == 3
    return a, b


async def swept(env, a):
    """Ann opens her old picture, the files grow old, the housekeeping step runs."""
    assert (await a.get("/media/a-img")).status_code == 200
    mine = files_of(env.settings.media_dir / str(a.id))
    assert len(mine) == 2  # original and 320 px copy
    for p in mine:
        age(p, 31)
    await env.app.state.sweep_media(int(time.time()))
    assert not any(p.exists() for p in mine)


async def test_a_swept_picture_is_fetched_again(env, ab):
    a, _ = ab
    await swept(env, a)
    assert (await a.get("/media/a-img")).status_code == 200


async def test_gone_from_the_gateway_too_says_expired(env, ab):
    a, _ = ab
    await swept(env, a)
    del env.fake.media["a-img"]
    for path in ("/media/a-img", "/media/a-voice/audio"):
        r = await a.get(path)
        assert r.status_code == 410, (path, r.text)
        assert r.json() == {"error": "Expired: open it on your main phone"}


async def test_a_recent_message_without_media_is_still_404(env, ab):
    a, _ = ab
    assert (await a.get("/media/a-new")).status_code == 404


async def test_an_expired_copy_without_a_gateway_id(env, ab):
    a, _ = ab
    env.db.x("UPDATE messages SET id='fwd-c1' WHERE user_id=? AND id='a-img'", (a.id,))
    assert (await a.get("/media/fwd-c1")).status_code == 410


async def test_without_a_sweep_nothing_is_called_expired(env, ab):
    a, _ = ab
    object.__setattr__(env.settings, "media_days", 0)  # frozen, and the routes read it on each request
    assert (await a.get("/media/a-voice/audio")).status_code == 404


async def test_the_other_account_is_untouched_and_learns_nothing(env, ab):
    a, b = ab
    theirs = put(media.cache_path(env.settings.media_dir, b.id, "b-img", ".raw"), 29)
    await swept(env, a)
    del env.fake.media["a-img"]
    assert theirs.exists()
    for path in ("/media/a-img", "/media/a-voice/audio"):
        assert (await b.get(path)).status_code == 404, path
