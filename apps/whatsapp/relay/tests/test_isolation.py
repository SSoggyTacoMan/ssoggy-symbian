"""Key A and key B on one relay: B must not see, touch or hear anything of A's. 404, never 403."""

import asyncio
import io
import shutil

import pytest
from PIL import Image

from .conftest import wa_msg

ALICE = "31600000001@c.us"


def png_bytes() -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (800, 600), (200, 30, 30)).save(b, "PNG")
    return b.getvalue()


@pytest.fixture
async def ab(env):
    a, b = env.user("ann"), env.user("bob")
    await a.link()
    await b.link(chats=[])  # bob has no chats at all
    env.fake.history[(a.sid, ALICE)] = [
        wa_msg("a-img", ALICE, "", 1_700_000_001, type_="image", media={"mimetype": "image/png"}),
        wa_msg("a-voice", ALICE, "", 1_700_000_002, type_="voice", media={"mimetype": "audio/ogg; codecs=opus"}),
        wa_msg("a-text", ALICE, "secret", 1_700_000_003),
    ]
    env.fake.media["a-img"] = (png_bytes(), "image/png")
    assert len((await a.get("/messages", params={"chat": ALICE})).json()["messages"]) == 3
    return a, b


async def test_sessions_are_separate(env, ab):
    a, b = ab
    assert a.sid != b.sid
    hooks_b = env.fake.sessions[b.sid]["webhooks"]
    assert hooks_b[0]["url"].endswith(f"/hook/{b.id}")


@pytest.mark.parametrize("method,path,kw", [
    ("get", "/messages", {"params": {"chat": ALICE}}),
    ("get", "/messages", {"params": {"chat": ALICE, "before": "a-text"}}),
    ("get", "/media/a-img", {}),
    ("get", "/media/a-voice/audio", {}),
    ("delete", "/messages/a-text", {}),
    ("post", f"/chats/{ALICE}/read", {}),
    ("post", f"/chats/{ALICE}/mute", {"json": {"muted": True}}),
    ("delete", f"/chats/{ALICE}", {}),
    ("post", "/messages", {"json": {"chat": ALICE, "text": "hi", "client_id": "x1"}}),
])
async def test_b_gets_404_for_a_things(env, ab, method, path, kw):
    a, b = ab
    r = await getattr(b, method)(path, **kw)
    assert r.status_code == 404, (path, r.status_code, r.text)
    assert env.fake.sent == []


async def test_b_chat_list_and_events_stay_empty(env, ab):
    a, b = ab
    assert (await b.get("/chats")).json()["chats"] == []
    await a.hook("message.received", wa_msg("a-live", ALICE, "for ann only", 1_700_000_010))
    evs = (await b.get("/events", params={"since": 0})).json()["events"]
    assert all(e["kind"] == "session" for e in evs)
    assert "for ann only" not in str(evs)


async def test_a_long_poll_does_not_wake_for_b(env, ab):
    a, b = ab
    seq = (await b.get("/me")).json()["last_seq"]
    poll = asyncio.create_task(b.get("/events", params={"since": seq}))
    await a.hook("message.received", wa_msg("a-live2", ALICE, "x", 1_700_000_011))
    r = await asyncio.wait_for(poll, 3)
    assert r.json()["events"] == []


async def test_b_cannot_forge_a_webhook(env, ab):
    a, b = ab
    # signed with B's secret, posted to A's hook URL
    secret_b = env.db.user(b.id)["hook_secret"]
    r = await a.hook("message.received", wa_msg("forged", ALICE, "x", 1), secret=secret_b)
    assert r.status_code == 401
    # signed correctly by A but claiming B's session: ignored
    r = await a.hook("message.received", wa_msg("forged2", ALICE, "x", 1), session=b.sid)
    assert r.json() == {"ok": False}


async def test_link_calls_for_b_never_touch_a(env, ab):
    a, b = ab
    before = [c for c in env.fake.calls if a.sid in c]
    await b.post("/link/start")
    await b.post("/link/reset")
    assert [c for c in env.fake.calls if a.sid in c] == before
    assert (await a.get("/me")).json()["state"] == "ready"


async def test_revoked_key_is_cut_off_mid_poll(env, ab):
    a, _ = ab
    seq = (await a.get("/me")).json()["last_seq"]
    poll = asyncio.create_task(a.get("/events", params={"since": seq}))
    await asyncio.sleep(0.1)
    env.db.x("UPDATE users SET revoked=1 WHERE id=?", (a.id,))
    r = await asyncio.wait_for(poll, 4)
    assert r.status_code == 401
    assert (await a.get("/chats")).status_code == 401


async def test_media_for_owner(env, ab):
    a, _ = ab
    r = await a.get("/media/a-img", params={"w": 300})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    im = Image.open(io.BytesIO(r.content))
    assert max(im.size) == 320
    big = await a.get("/media/a-img", params={"w": 640})
    assert max(Image.open(io.BytesIO(big.content)).size) == 640
    assert (await a.get("/media/a-text")).status_code == 404  # not an image


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
async def test_voice_note_to_m4a(env, ab, tmp_path):
    a, _ = ab
    src = tmp_path / "v.ogg"
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
        "-c:a", "libopus", "-b:a", "16k", str(src))
    await proc.wait()
    env.fake.media["a-voice"] = (src.read_bytes(), "audio/ogg; codecs=opus")
    r = await a.get("/media/a-voice/audio")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mp4"
    assert r.content[4:8] == b"ftyp"


async def test_sticker_becomes_png(env, ab):
    a, _ = ab
    b = io.BytesIO()
    Image.new("RGBA", (512, 512), (0, 0, 255, 128)).save(b, "WEBP")
    await a.hook("message.received", wa_msg("stk", ALICE, "", 1_700_000_020, type_="sticker",
                                            media={"mimetype": "image/webp"}))
    env.fake.media["stk"] = (b.getvalue(), "image/webp")
    r = await a.get("/media/stk", params={"w": 160})
    assert r.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(r.content)).mode == "RGBA"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
async def test_playlist_disguised_as_voice_note_is_refused(env, ab, tmp_path):
    a, _ = ab
    secret = tmp_path / "secret.txt"
    secret.write_text("do not leak")
    for payload in (b"#EXTM3U\n#EXTINF:1,\nfile://" + str(secret).encode() + b"\n",
                    b"ffconcat version 1.0\nfile " + str(secret).encode() + b"\n"):
        env.fake.media["a-voice"] = (payload, "audio/ogg")
        for p in (tmp_path / "media").rglob("*"):
            if p.is_file():
                p.unlink()
        r = await a.get("/media/a-voice/audio")
        assert r.status_code == 415
