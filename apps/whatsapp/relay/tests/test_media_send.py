"""Voice notes and photos from the phone, profile pictures, and history on the Baileys engine."""

import asyncio
import base64
import io
import shutil

import pytest
from PIL import Image

from .conftest import wa_msg

ALICE = "31600000001@c.us"
GROUP = "120363000000009@g.us"
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def jpeg(size=(3000, 2000), exif=True) -> bytes:
    im = Image.new("RGB", size, (10, 120, 200))
    b = io.BytesIO()
    if exif:
        ex = Image.Exif()
        ex[0x8825] = {1: "N", 2: (52.0, 22.0, 0.0)}  # GPS latitude: must not leave the relay
        ex[0x0112] = 6  # rotated: should come out upright
        im.save(b, "JPEG", exif=ex.tobytes())
    else:
        im.save(b, "JPEG")
    return b.getvalue()


async def recording(tmp_path, fmt="amr") -> bytes:
    out = tmp_path / f"rec.{fmt}"
    args = ["-ar", "8000", "-ac", "1", "-c:a", "libopencore_amrnb"] if fmt == "amr" else ["-c:a", "aac"]
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2", *args, str(out))
    await proc.wait()
    if proc.returncode != 0 or not out.exists():
        pytest.skip(f"ffmpeg cannot encode {fmt}")
    return out.read_bytes()


@pytest.fixture
async def ann(env):
    u = env.user("ann")
    await u.link()
    return u


@needs_ffmpeg
@pytest.mark.parametrize("fmt", ["amr", "m4a"])
async def test_voice_note_goes_out_as_opus_ptt(env, ann, tmp_path, fmt):
    rec = await recording(tmp_path, fmt)
    r = await ann.post("/messages/voice", params={"chat": ALICE, "client_id": f"v-{fmt}"}, content=rec)
    assert r.status_code == 202, r.text
    out = r.json()
    assert out["type"] == "audio" and out["me"] and out["ack"] == "pending"
    sent = env.fake.sent[-1]
    assert sent["path"] == "send-audio" and sent["ptt"] is True and sent["mimetype"].startswith("audio/ogg")
    assert base64.b64decode(sent["base64"])[:4] == b"OggS"
    # it plays back on the phone from our own copy, without asking WhatsApp
    play = await ann.get(f"/media/{out['id']}/audio")
    assert play.status_code == 200 and play.content[4:8] == b"ftyp"


@needs_ffmpeg
async def test_voice_note_is_rate_limited_and_idempotent(env, ann, tmp_path):
    rec = await recording(tmp_path, "m4a")
    a = await ann.post("/messages/voice", params={"chat": ALICE, "client_id": "same"}, content=rec)
    b = await ann.post("/messages/voice", params={"chat": ALICE, "client_id": "same"}, content=rec)
    assert a.status_code == 202 and b.status_code == 200 and a.json()["id"] == b.json()["id"]
    c = await ann.post("/messages/voice", params={"chat": ALICE, "client_id": "next"}, content=rec)
    assert c.status_code == 429  # within 3 s of the first
    assert len(env.fake.sent) == 1


async def test_voice_note_refuses_junk_and_bad_ids(env, ann):
    r = await ann.post("/messages/voice", params={"chat": ALICE, "client_id": "x1"}, content=b"not audio at all")
    assert r.status_code == 415
    r = await ann.post("/messages/voice", params={"chat": ALICE, "client_id": "../../etc"}, content=b"x")
    assert r.status_code == 400
    r = await ann.post("/messages/voice", params={"chat": "31699999999@c.us", "client_id": "x2"}, content=b"x")
    assert r.status_code == 404  # only chats that already exist
    assert env.fake.sent == []


async def test_upload_size_cap(env, ann):
    r = await ann.post("/messages/voice", params={"chat": ALICE, "client_id": "big"}, content=b"\0" * 2_000_001)
    assert r.status_code == 413


async def test_photo_is_shrunk_upright_and_stripped(env, ann):
    r = await ann.post("/messages/photo", params={"chat": ALICE, "client_id": "p1", "caption": "view"}, content=jpeg())
    assert r.status_code == 202, r.text
    assert r.json()["type"] == "image" and r.json()["body"] == "view"
    sent = env.fake.sent[-1]
    assert sent["path"] == "send-image" and sent["caption"] == "view"
    im = Image.open(io.BytesIO(base64.b64decode(sent["base64"])))
    assert im.size == (1067, 1600)  # 3000x2000 rotated by EXIF, then max 1600 px
    assert not im.getexif()  # no GPS, no orientation: nothing about the phone leaves
    # shows in the chat from the relay's copy
    thumb = await ann.get(f"/media/{r.json()['id']}", params={"w": 320})
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"


async def test_save_to_phone_size_is_1280_and_stripped(env, ann):
    """W7 "Save to phone" asks for w=1280: a real size step, upright, still without EXIF."""
    from belle_relay.media import WIDTHS, pick_width

    assert 1280 in WIDTHS and pick_width(1280) == 1280 and pick_width(9999) == 1280
    r = await ann.post("/messages/photo", params={"chat": ALICE, "client_id": "p3"}, content=jpeg())
    assert r.status_code == 202, r.text
    big = await ann.get(f"/media/{r.json()['id']}", params={"w": 1280})
    assert big.status_code == 200 and big.headers["content-type"] == "image/jpeg"
    im = Image.open(io.BytesIO(big.content))
    assert max(im.size) == 1280 and im.size[1] > im.size[0]  # portrait after the EXIF turn
    assert not im.getexif()


async def test_photo_refuses_non_images(env, ann):
    r = await ann.post("/messages/photo", params={"chat": ALICE, "client_id": "p2"}, content=b"GIF89a nope")
    assert r.status_code == 415 and env.fake.sent == []


async def test_avatar_from_whatsapp_cdn_only(env, ann):
    env.fake.picture_bytes = jpeg((640, 640), exif=False)
    env.fake.pictures[ALICE] = "https://pps.whatsapp.net/v/t61/abc.jpg?oh=1"
    r = await ann.get(f"/avatar/{ALICE}", params={"s": 48})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    av = Image.open(io.BytesIO(r.content))
    assert av.size == (48, 48) and av.mode == "RGBA" and av.getpixel((0, 0))[3] == 0  # round: corners clear
    assert (await ann.get(f"/avatar/{ALICE}", params={"s": 96})).status_code == 200
    await ann.get(f"/avatar/{ALICE}", params={"s": 48})
    assert len(env.picture_hits) == 2  # cached per size

    # a picture URL anywhere else is never fetched
    env.fake.pictures[ALICE] = "http://169.254.169.254/latest/meta-data"
    env.picture_hits.clear()
    bob = env.user("bob")
    await bob.link()
    assert (await bob.get(f"/avatar/{ALICE}")).status_code == 404
    assert env.picture_hits == []


async def test_avatar_missing_is_remembered(env, ann):
    r = await ann.get(f"/avatar/{ALICE}")
    assert r.status_code == 404
    env.fake.pictures[ALICE] = "https://pps.whatsapp.net/x.jpg"
    assert (await ann.get(f"/avatar/{ALICE}")).status_code == 404  # no re-ask within a day
    assert env.picture_hits == []


async def test_avatar_of_someone_elses_chat_is_404(env, ann):
    bob = env.user("bob")
    await bob.link(chats=[])
    env.fake.pictures[ALICE] = "https://pps.whatsapp.net/x.jpg"
    assert (await bob.get(f"/avatar/{ALICE}")).status_code == 404
    assert env.picture_hits == []


async def test_history_on_baileys_engine_comes_from_the_store(env, ann):
    env.fake.live_history = False
    env.fake.history[(ann.sid, ALICE)] = [
        wa_msg("s1", ALICE, "first", 1_700_000_001),
        wa_msg("s2", ALICE, "mine", 1_700_000_002, from_me=True),
        wa_msg("s3", ALICE, "", 1_700_000_003, type_="image", media={"mimetype": "image/jpeg"}),
    ]
    r = (await ann.get("/messages", params={"chat": ALICE})).json()
    assert [m["id"] for m in r["messages"]] == ["s1", "s2", "s3"]
    assert [m["me"] for m in r["messages"]] == [False, True, False]
    assert r["messages"][2]["type"] == "image"


def test_media_refuses_decompression_bombs():
    """A tiny file claiming 7000x7000 (49 MP): the header is checked before any decoding."""
    import struct

    from belle_relay import media

    bomb = (b"BM" + struct.pack("<IHHI", 54, 0, 0, 54)
            + struct.pack("<IiiHHIIiiII", 40, 7000, 7000, 1, 24, 0, 0, 0, 0, 0, 0))
    assert 7000 * 7000 > media.RECV_MAX_PIXELS and 7000 * 7000 > media.SEND_MAX_PIXELS
    with pytest.raises(ValueError, match="too large"):
        media.shrink_image(bomb, 320, False)
    with pytest.raises(ValueError, match="too large"):
        media.avatar(bomb, 48)
    with pytest.raises(ValueError, match="too large"):
        media.photo_for_send(bomb)
    # a normal photo still converts
    out, ctype = media.shrink_image(jpeg((800, 600), exif=False), 320, False)
    assert ctype == "image/jpeg" and max(Image.open(io.BytesIO(out)).size) <= 320
