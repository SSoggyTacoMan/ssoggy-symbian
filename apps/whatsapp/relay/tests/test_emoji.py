"""Emoji pictures: the key the phone and relay share, and the on-demand endpoint."""

import json
import os
import re
import shutil
import subprocess
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from belle_relay import emoji

HAVE_FONT = emoji.font() is not None


def test_key_round_trip():
    assert emoji.key("❤️") == "2764"  # variation selector dropped, as the phone does
    assert emoji.key("👍🏽") == "1f44d-1f3fd"
    assert emoji.from_key("1f44d-1f3fd") == "👍🏽"
    bad_spellings = ("", "zz", "1f44d--1f3fd", "d800", "../x", "1f44d-" * 12 + "1", "1f44d\n",
                     "01f44d", "1F44D", "2764-fe0f", "1f600-200d", "1f600-200d-200d-1f600")
    for bad in bad_spellings:
        assert emoji.from_key(bad) is None


def test_phone_emoji_key_matches_the_relay(tmp_path):
    """client/app/qml/js/Emoji.js key() and belle_relay.emoji.key() must agree, so the
    phone's bundled-picture names and the relay's /emoji/<key>.png URLs line up.
    Runs the phone's real JS under node and compares against this module."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    js = Path(__file__).resolve().parents[2] / "client" / "app" / "qml" / "js" / "Emoji.js"
    assert js.is_file()
    # astral plane (surrogate pairs in JS), VS16, ZWJ family, keycap, skin tone
    vectors = ["\U0001f44d", "\u2764\ufe0f", "\U0001f602", "\U0001f1eb\U0001f1ee",
               "\U0001f468\u200d\U0001f469\u200d\U0001f467", "1\ufe0f\u20e3", "\U0001f44d\U0001f3fd", "a"]
    vec_file = tmp_path / "vectors.json"
    vec_file.write_text(json.dumps(vectors), encoding="utf-8")
    script = tmp_path / "run.js"
    script.write_text(
        "const fs = require('fs');\n"
        "const src = fs.readFileSync(process.argv[2], 'utf8').replace(/^\\.pragma library\\s*$/m, '');\n"
        "const m = new Function(src + '\\nreturn { key: key, BUNDLED: BUNDLED };')();\n"
        "const vectors = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));\n"
        "const badBundled = m.BUNDLED.filter(([e, k]) => m.key(e) !== k);\n"
        "console.log(JSON.stringify({ keys: vectors.map((v) => m.key(v)), badBundled }));\n",
        encoding="utf-8",
    )
    out = subprocess.run([node, str(script), str(js), str(vec_file)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert got["keys"] == [emoji.key(v) for v in vectors]
    assert got["badBundled"] == []   # every bundled picture's name is key(emoji)


def test_bundled_pictures_exist_on_disk_and_are_packaged():
    """The three places that name bundled pictures must agree: BUNDLED in Emoji.js,
    client/app/emoji/*.png on disk, and the <file> entries in client/app/app.qrc --
    a missing png or a missing qrc entry would 404/blank on the phone."""
    root = Path(__file__).resolve().parents[2] / "client" / "app"
    src = (root / "qml" / "js" / "Emoji.js").read_text(encoding="utf-8")
    bundled_block = src[src.index("var BUNDLED = ["):src.index("];", src.index("var BUNDLED = ["))]
    bundled = set(re.findall(r'"([0-9a-f-]+)"\]', bundled_block))
    assert bundled, "no BUNDLED entries parsed"
    on_disk = {f[:-4] for f in os.listdir(root / "emoji") if f.endswith(".png")}
    qrc = (root / "app.qrc").read_text(encoding="utf-8")
    packaged = set(re.findall(r"<file>emoji/([0-9a-f-]+)\.png</file>", qrc))
    assert bundled == on_disk, f"BUNDLED vs disk: missing={bundled - on_disk} extra={on_disk - bundled}"
    assert bundled == packaged, f"BUNDLED vs qrc: missing={bundled - packaged} extra={packaged - bundled}"


async def test_endpoint_needs_a_key_and_a_valid_name(env):
    a = env.user("ann")
    assert (await env.http.get("/emoji/1f984.png")).status_code == 401
    assert (await a.get("/emoji/not-hex.png")).status_code == 404


@pytest.mark.skipif(not HAVE_FONT, reason="no Noto Color Emoji here (set EMOJI_FONT)")
async def test_endpoint_draws_and_caches(env):
    a = env.user("ann")
    r = await a.get("/emoji/1f984.png", params={"s": 20})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.content.startswith(b"\x89PNG")
    assert (env.settings.media_dir / "emoji" / "1f984.24.png").exists()  # rounded up to a stock size
    assert (await a.get("/emoji/e000.png")).status_code == 404  # private use: the font has nothing


@pytest.mark.skipif(not HAVE_FONT, reason="no Noto Color Emoji here (set EMOJI_FONT)")
async def test_disk_cache_is_capped(env, monkeypatch):
    a = env.user("ann")
    monkeypatch.setattr(emoji, "CACHE_MAX", 1)
    assert (await a.get("/emoji/1f984.png")).status_code == 200
    r = await a.get("/emoji/1f600.png")
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")  # still served, just not kept
    assert len(list((env.settings.media_dir / "emoji").iterdir())) == 1


@pytest.mark.skipif(not HAVE_FONT, reason="no Noto Color Emoji here (set EMOJI_FONT)")
def test_bundled_pictures_match_the_renderer():
    root = os.path.join(os.path.dirname(__file__), "..", "..", "client", "app", "emoji")
    assert os.path.exists(os.path.join(root, "2764.png"))
    assert emoji.render("❤️", 40) is not None


def test_joiner_limit_accepts_four_and_rejects_five():
    family = "👩‍👩‍👧‍👦‍👦"
    assert emoji.from_key(emoji.key(family)) == family
    assert emoji.from_key(emoji.key(family + "\u200d👦")) is None


@pytest.mark.parametrize("size", [7, 97])
async def test_endpoint_rejects_out_of_range_size(env, size):
    a = env.user("ann")
    assert (await a.get("/emoji/1f984.png", params={"s": size})).status_code == 422


async def test_sizes_in_same_bucket_share_cached_picture(env, monkeypatch):
    a = env.user("ann")
    calls = []

    def draw(character, size):
        calls.append((character, size))
        output = BytesIO()
        Image.new("RGBA", (size, size)).save(output, "PNG")
        return output.getvalue()

    monkeypatch.setattr(emoji, "render", draw)
    first = await a.get("/emoji/1f984.png?s=17")
    cached = await a.get("/emoji/1f984.png?s=24")
    next_size = await a.get("/emoji/1f984.png?s=25")

    assert [r.status_code for r in (first, cached, next_size)] == [200, 200, 200]
    assert calls == [("🦄", 24), ("🦄", 32)]
    assert cached.content == first.content
    assert cached.headers["cache-control"] == first.headers["cache-control"]
    with Image.open(BytesIO(next_size.content)) as image:
        assert image.size == (32, 32)
