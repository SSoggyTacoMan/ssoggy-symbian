"""Pictures and icons (plan 4.6, item 6)."""

import io

import pytest
from fixtures.fake_feeds import picture
from PIL import Image

from sympress_relay import images


def test_shrink():
    p = images.shrink(picture("PNG", (1600, 900)), 360)
    img = Image.open(io.BytesIO(p.data))
    assert (p.content_type, p.width, p.height, img.format) == ("image/jpeg", 360, 203, "JPEG")
    assert images.shrink(picture("WEBP", (200, 100)), 720).width == 200  # never enlarged
    clear = io.BytesIO()
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(clear, "PNG")
    assert Image.open(io.BytesIO(images.shrink(clear.getvalue(), 360).data)).getpixel((5, 5)) == (255, 255, 255)


def test_metadata_is_removed():
    out = io.BytesIO()
    exif = Image.Exif()
    exif[0x010E] = "geheim"
    Image.new("RGB", (50, 50)).save(out, "JPEG", exif=exif)
    assert b"geheim" in out.getvalue() and b"geheim" not in images.shrink(out.getvalue(), 360).data


@pytest.mark.parametrize("data", [b"", b"geen plaatje", b"<svg xmlns='http://www.w3.org/2000/svg'/>", picture("JPEG")[:60], picture("TIFF")])
def test_bad_pictures(data):
    with pytest.raises(images.BadImage):
        images.shrink(data, 360)


def test_too_many_pixels(monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    with pytest.raises(images.BadImage):
        images.shrink(picture("PNG", (100, 100)), 360)


async def add(client, sites, *paths):
    sites.items = "".join(f'<item><title>{p}</title><guid>{p}</guid><enclosure url="{sites.base}{p}" type="image/jpeg"/></item>' for p in paths)
    await client.relay.add_feed(sites.base + "/rss")
    return [next(e["id"] for e in client.store.entries("unread") if e["title"] == p) for p in paths]


async def test_widths_are_cached(client, sites):
    [entry_id] = await add(client, sites, "/lead.png")
    for width in (360, 720, 1024, 360):
        row = await client.relay.picture(entry_id, 0, width)
        assert (row["width"], row["content_type"]) == (width, "image/jpeg")
    assert sites.hits["/lead.png"] == 1


async def test_same_bytes_are_stored_once(client, sites):
    ids = await add(client, sites, "/plaatje.jpg", "/kopie.jpg")
    for entry_id in ids:
        await client.relay.picture(entry_id, 0, 1024)
    assert client.store.one("SELECT COUNT(*) AS n FROM images WHERE w = 1024")["n"] == 1


async def test_unusable_pictures_are_not_an_error(client, sites, clock):
    ids = await add(client, sites, "/tekening.svg", "/enorm.jpg", "/weg.jpg")
    for entry_id in ids:
        assert await client.relay.picture(entry_id, 0, 360) is None
        assert await client.relay.picture(entry_id, 0, 360) is None
    assert sites.hits["/weg.jpg"] == 1  # a miss is remembered
    clock.now += 7 * 3600
    await client.relay.picture(ids[2], 0, 360)
    assert sites.hits["/weg.jpg"] == 2


async def test_inline_pictures_and_pruning(client, sites, settle):
    feed_id, _ = await client.relay.add_feed(sites.base + "/rss")
    await settle()
    entry_id = next(e["id"] for e in client.store.entries("unread") if e["title"] == "Alleen samenvatting")
    await client.relay.article(entry_id)
    assert (await client.relay.picture(entry_id, 1, 720))["width"] == 300
    assert await client.relay.picture(entry_id, 2, 720) is None
    count = "SELECT COUNT(*) AS n FROM images"
    assert client.store.one(count)["n"] == 3  # kept original, 720 and the feed's icon
    client.store.prune(60, 300)
    assert client.store.one(count)["n"] == 3
    client.store.delete_feed(feed_id)
    client.store.prune(60, 300)
    assert client.store.one(count)["n"] == 0


async def test_icon(client, sites, settle):
    feed_id, _ = await client.relay.add_feed(sites.base + "/rss")
    await settle()
    row = client.store.image(client.store.feed(feed_id)["icon_hash"], images.ICON)
    assert (row["content_type"], row["width"]) == ("image/png", 32)


async def test_icon_from_the_home_page(client, sites, settle):
    sites.status["/favicon.ico"] = 404
    from fixtures import fake_feeds
    fake_feeds.PAGES["/"] = '<html><head><link rel="icon" href="/i.svg"><link rel="shortcut icon" href="/binnen.jpg"></head></html>'
    try:
        feed_id, _ = await client.relay.add_feed(sites.base + "/rss")
        await settle()
    finally:
        del fake_feeds.PAGES["/"]
    assert client.store.feed(feed_id)["icon_hash"]


async def test_icon_from_the_feed(client, sites, settle):
    sites.status["/favicon.ico"] = 404
    sites.items = f"<image><url>{sites.base}/lead.png</url></image>"
    feed_id, _ = await client.relay.add_feed(sites.base + "/rss")
    await settle()
    assert client.store.feed(feed_id)["icon_hash"]
