"""W5: videos, GIFs, documents, locations, contacts, polls, mentions, view-once and disappearing messages.

Payload shapes follow OpenWA's SDK types (MIT, read only). isViewOnce and gifPlayback are guesses
(VERIFY-LIVE): OpenWA's Baileys mapper unwraps view-once and has no GIF flag."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from belle_relay import convert, media

from .conftest import wa_msg

ALICE = "31600000001@c.us"
GROUP = "1203630@g.us"


async def messages(u, chat=ALICE) -> dict:
    r = await u.get("/messages", params={"chat": chat, "limit": 50})
    assert r.status_code == 200, r.text
    return {m["id"]: m for m in r.json()["messages"]}


async def receive(u, m: dict) -> None:
    assert (await u.hook("message.received", m)).status_code == 200


def x264() -> bool:
    if not shutil.which("ffmpeg"):
        return False
    out = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    return "libx264" in out


def sample_video(tmp_path, seconds=1, size="640x480") -> bytes:
    p = tmp_path / "in.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=440", "-t", str(seconds), "-c:v", "libx264",
                    "-c:a", "aac", "-shortest", str(p)], check=True)
    return p.read_bytes()


# -- convert: what the phone gets ------------------------------------------------------------------
def test_old_phones_still_get_a_readable_label():
    row = convert.message_row(wa_msg("V1", ALICE, "look", 1, type_="video",
                                     media={"mimetype": "video/mp4", "sizeBytes": 1234}))
    assert row["type"] == "other" and row["body"]
    out = convert.message_out({**row, "user_id": 1, "client_id": None, "deleted": 0, "edited": 0,
                               "reactions": "{}", "preview": ""})
    assert out["type"] == "other" and out["kind"] == "video"
    assert out["video"] == {"size": 1234, "gif": False}


def test_document_name_is_sanitised():
    row = convert.message_row(wa_msg("D1", ALICE, "", 1, type_="document",
                                     media={"mimetype": "application/pdf", "filename": "../../etc/passwd.pdf",
                                            "sizeBytes": 99}))
    import json
    extra = json.loads(row["extra"])
    assert extra["kind"] == "file" and "/" not in extra["file"]["name"]
    assert media.safe_filename('a<b>:c?"d|.pdf') == "a_b__c__d_.pdf"
    assert media.safe_filename("noext", "application/pdf") == "noext.pdf"
    assert media.safe_filename("..") == "file"
    assert len(media.safe_filename("x" * 300 + ".docx")) <= 80


@pytest.mark.parametrize("loc", [{"latitude": 91, "longitude": 0}, {"latitude": "x", "longitude": 1}, {}])
def test_bad_location_gets_no_map(loc):
    extra = convert.extra_of({"location": loc}, "location")
    assert "location" not in extra


def test_poll_is_read_only_and_capped():
    m = wa_msg("P1", GROUP, "", 1, type_="poll",
               poll={"name": "Lunch?", "options": [f"o{i}" for i in range(30)], "allowMultipleAnswers": True})
    row = convert.message_row(m)
    assert row["body"] == "Poll: Lunch?"
    extra = convert.extra_of(m, "poll")
    assert len(extra["poll"]["options"]) == convert.MAX_POLL_OPTIONS and extra["poll"]["multi"] is True


# -- through the relay ---------------------------------------------------------------------------
async def test_kinds_arrive_with_structured_fields(env):
    a = env.user("ann")
    await a.link()
    await receive(a, wa_msg("L1", ALICE, "", 10, type_="location",
                            location={"latitude": 52.37, "longitude": 4.89, "description": "Dam", "address": "Amsterdam"}))
    await receive(a, wa_msg("C1", ALICE, "BEGIN:VCARD\nFN:Bob\nTEL;type=CELL:+31 6 1234\nEND:VCARD", 11, type_="vcard"))
    await receive(a, wa_msg("D1", ALICE, "", 12, type_="document",
                            media={"mimetype": "application/pdf", "filename": "menu.pdf", "sizeBytes": 2048}))
    await receive(a, wa_msg("E1", ALICE, "gone soon", 13, ephemeralDuration=86400))
    got = await messages(a)
    assert got["L1"]["kind"] == "location"
    assert got["L1"]["location"] == {"lat": 52.37, "lon": 4.89, "label": "Dam - Amsterdam"}
    assert got["L1"]["body"].startswith("Location: ")  # older phones show the text and link
    assert got["C1"]["contact"] == {"name": "Bob", "numbers": ["+31 6 1234"]}
    assert got["D1"]["file"] == {"name": "menu.pdf", "size": 2048, "mime": "application/pdf"}
    assert got["E1"]["ephemeral"] == 86400 and got["E1"]["body"] == "gone soon"


async def test_view_once_is_never_stored_or_served(env):
    a = env.user("ann")
    await a.link()
    env.fake.media["VO1"] = (b"\xff\xd8secret", "image/jpeg")
    m = wa_msg("VO1", ALICE, "a caption that must not be kept", 10, type_="image", isViewOnce=True,
               media={"mimetype": "image/jpeg", "data": "/9jzZWNyZXQ="})
    await receive(a, m)
    got = (await messages(a))["VO1"]
    assert got["kind"] == "viewonce" and got["type"] == "other"
    assert got["body"] == convert.VIEW_ONCE_TEXT
    row = env.db.one("SELECT body FROM messages WHERE user_id=? AND id=?", (a.id, "VO1"))
    assert "caption" not in row["body"]
    for path in ("/media/VO1", "/media/VO1/video", "/media/VO1/thumb", "/media/VO1/file", "/media/VO1/audio"):
        assert (await a.get(path)).status_code == 404, path
    assert not list(env.settings.media_dir.rglob("*.raw"))


async def test_mentions_become_names_and_flag_me(env):
    a = env.user("ann")
    await a.link()
    env.fake.sessions[a.sid]["phone"] = "+31 6 99999999"
    await a.get("/me")
    await receive(a, wa_msg("G0", GROUP, "hi all", 10, author="31611111111@c.us",
                            sender={"pushName": "Carol"}, contact={"name": "Carol"}))
    await receive(a, wa_msg("G1", GROUP, "@31611111111 and @31699999999 look", 11, author="31622222222@c.us",
                            mentionedIds=["31611111111@c.us", "31699999999@c.us"]))
    await receive(a, wa_msg("G2", GROUP, "@31633333333 who?", 12, author="31622222222@c.us",
                            mentionedIds=["31633333333@c.us"]))
    got = await messages(a, GROUP)
    assert got["G1"]["mentions_me"] is True
    assert "@you" in got["G1"]["body"]
    assert "mentions_me" not in got["G2"] and got["G2"]["body"].startswith("@31633333333")  # unknown: left alone
    assert "mentions" not in got["G1"]  # raw ids stay on the relay


async def test_document_download_is_named_and_capped(env, monkeypatch):
    a = env.user("ann")
    await a.link()
    env.fake.media["D1"] = (b"%PDF-1.4 hello", "application/pdf")
    await receive(a, wa_msg("D1", ALICE, "", 12, type_="document",
                            media={"mimetype": "application/pdf", "filename": "Menü <draft>.pdf", "sizeBytes": 14}))
    r = await a.get("/media/D1/file")
    assert r.status_code == 200 and r.content == b"%PDF-1.4 hello"
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert 'filename="Men_ _draft_.pdf"' in r.headers["content-disposition"]
    assert "filename*=UTF-8''Men%C3%BC%20_draft_.pdf" in r.headers["content-disposition"]
    # a document WhatsApp says is too big is refused before anything is fetched
    env.fake.media["D2"] = (b"x" * 10, "application/zip")
    await receive(a, wa_msg("D2", ALICE, "", 13, type_="document",
                            media={"mimetype": "application/zip", "filename": "big.zip", "sizeBytes": 100 * 2**20}))
    assert (await a.get("/media/D2/file")).status_code == 413
    # and one that lied about its size is refused once fetched
    monkeypatch.setattr(media, "MAX_FILE_BYTES", 5)
    env.fake.media["D3"] = (b"x" * 10, "application/zip")
    await receive(a, wa_msg("D3", ALICE, "", 14, type_="document",
                            media={"mimetype": "application/zip", "filename": "s.zip", "sizeBytes": 1}))
    assert (await a.get("/media/D3/file")).status_code == 413
    # not a document: no file route
    assert (await a.get("/media/D1/video")).status_code == 404


async def test_media_routes_are_per_user(env):
    a, b = env.user("ann"), env.user("bob")
    await a.link()
    await b.link()
    env.fake.media["D1"] = (b"%PDF", "application/pdf")
    await receive(a, wa_msg("D1", ALICE, "", 12, type_="document", media={"mimetype": "application/pdf", "filename": "x.pdf"}))
    for path in ("/media/D1/file", "/media/D1/video", "/media/D1/thumb"):
        assert (await b.get(path)).status_code == 404


@pytest.mark.skipif(not x264(), reason="ffmpeg without libx264")
async def test_video_becomes_360p_baseline_with_thumb(env, tmp_path):
    a = env.user("ann")
    await a.link()
    env.fake.media["V1"] = (sample_video(tmp_path), "video/mp4")
    await receive(a, wa_msg("V1", ALICE, "clip", 10, type_="video", media={"mimetype": "video/mp4"}))
    assert (await messages(a))["V1"]["kind"] == "video"
    r = await a.get("/media/V1/video")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
    out = tmp_path / "out.mp4"
    out.write_bytes(r.content)
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=height,profile,codec_name", "-of", "csv=p=0", str(out)],
                           capture_output=True, text=True).stdout.strip()
    codec, profile, height = probe.split(",")
    assert codec == "h264" and "Baseline" in profile and int(height) == 360
    assert out.read_bytes()[:64].find(b"ftyp") >= 0
    t = await a.get("/media/V1/thumb")
    assert t.status_code == 200 and t.content[:2] == b"\xff\xd8"


async def test_video_too_big_is_refused_before_fetch(env):
    a = env.user("ann")
    await a.link()
    await receive(a, wa_msg("V2", ALICE, "", 10, type_="video",
                            media={"mimetype": "video/mp4", "sizeBytes": media.MAX_VIDEO_SOURCE + 1}))
    assert (await a.get("/media/V2/video")).status_code == 413
    assert (await a.get("/media/V2/thumb")).status_code == 413


async def test_playlist_disguised_as_video_is_refused(env):
    a = env.user("ann")
    await a.link()
    env.fake.media["V3"] = (b"#EXTM3U\nfile:///etc/passwd\n", "video/mp4")
    await receive(a, wa_msg("V3", ALICE, "", 10, type_="video", media={"mimetype": "video/mp4"}))
    assert (await a.get("/media/V3/video")).status_code == 415


# -- security review follow-ups ------------------------------------------------------------------
async def test_revoked_or_deleted_media_is_gone(env, tmp_path):
    a = env.user("ann")
    await a.link()
    env.fake.media["D1"] = (b"%PDF old", "application/pdf")
    await receive(a, wa_msg("D1", ALICE, "", 12, type_="document", media={"mimetype": "application/pdf", "filename": "x.pdf"}))
    assert (await a.get("/media/D1/file")).status_code == 200
    assert list(env.settings.media_dir.rglob("*.raw"))
    await a.hook("message.revoked", {"revokedId": "D1", "chatId": ALICE})
    got = (await messages(a))["D1"]
    assert "kind" not in got and "file" not in got
    assert (await a.get("/media/D1/file")).status_code == 404
    assert not list(env.settings.media_dir.rglob("*.raw"))
    # deleted on this phone only: same
    env.fake.media["D2"] = (b"%PDF", "application/pdf")
    await receive(a, wa_msg("D2", ALICE, "", 13, type_="document", media={"mimetype": "application/pdf", "filename": "y.pdf"}))
    assert (await a.get("/media/D2/file")).status_code == 200
    assert (await a.delete("/messages/D2")).status_code == 200
    assert not list(env.settings.media_dir.rglob("*.raw"))


async def test_oversized_download_is_abandoned_and_not_kept(env, monkeypatch):
    a = env.user("ann")
    await a.link()
    monkeypatch.setattr(media, "MAX_FILE_BYTES", 1000)
    env.fake.media["D9"] = (b"x" * 5000, "application/zip")  # WhatsApp gave no size
    await receive(a, wa_msg("D9", ALICE, "", 12, type_="document", media={"mimetype": "application/zip", "filename": "z.zip"}))
    assert (await a.get("/media/D9/file")).status_code == 413
    assert not list(env.settings.media_dir.rglob("*.raw"))


@pytest.mark.skipif(not x264(), reason="ffmpeg without libx264")
async def test_huge_frame_video_is_refused_by_the_decoder(env, tmp_path):
    a = env.user("ann")
    await a.link()
    p = tmp_path / "big.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=5000x5000:d=0.1",
                    "-c:v", "libx264", "-frames:v", "1", str(p)], check=True)
    env.fake.media["VB"] = (p.read_bytes(), "video/mp4")
    await receive(a, wa_msg("VB", ALICE, "", 10, type_="video", media={"mimetype": "video/mp4"}))
    assert (await a.get("/media/VB/thumb")).status_code == 415
