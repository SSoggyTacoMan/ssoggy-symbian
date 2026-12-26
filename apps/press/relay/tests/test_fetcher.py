"""Limits on outgoing requests (plan 4.6, item 3)."""

import time

import pytest

from sympress_relay.fetcher import Fetcher, FetchError, GuardedResolver, Robots, address_allowed


@pytest.fixture
async def fetcher():
    f = Fetcher(allow_private=True)
    yield f
    await f.close()


async def code_of(coro) -> str:
    with pytest.raises(FetchError) as e:
        await coro
    return e.value.code


@pytest.mark.parametrize("address", ["127.0.0.1", "10.1.2.3", "192.168.1.1", "172.16.0.1", "169.254.169.254", "100.64.0.1", "0.0.0.0",
                                     "224.0.0.1", "::1", "fe80::1%en0", "fd00::1", "::ffff:127.0.0.1", "64:ff9b::a00:1", "2002:7f00:1::"])
def test_private_addresses(address):
    assert not address_allowed(address)


def test_public_addresses():
    assert address_allowed("145.58.28.1") and address_allowed("2a02:898::1") and address_allowed("64:ff9b::913a:1c01")


@pytest.mark.parametrize("url", ["ftp://a.example/x", "file:///etc/passwd", "javascript:alert(1)", "https://", "http://u:p@a.example/", "http://[::1", "http://a.example:99999/"])
async def test_bad_urls(url):
    assert await code_of(Fetcher().get(url, 10)) == "bad_url"


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://[::1]/", "http://localhost/", "http://x.localhost/", "http://192.168.178.1/", "http://169.254.169.254/latest",
                                 "http://①②⑦.0.0.1/", "http://[::ffff:7f00:1]/", "http://localhost./"])
async def test_private_urls(url):
    assert await code_of(Fetcher().get(url, 10)) == "blocked"


async def test_names_for_private_addresses(monkeypatch):
    """A public name (or an odd spelling of an IP) that resolves to this machine."""
    fetcher = Fetcher()
    async def lookup(self, host, port=0, family=0):
        return [{"hostname": host, "host": "127.0.0.1", "port": port, "family": 2, "proto": 0, "flags": 0}]
    monkeypatch.setattr("aiohttp.resolver.DefaultResolver.resolve", lookup)
    for url in ("http://sneaky.example/", "http://0x7f.1/"):
        assert await code_of(fetcher.get(url, 10)) == "blocked"
    for url in ("http://2130706433/", "http://127.1/", "http://127.0.0.1./"):
        assert await code_of(fetcher.get(url, 10)) == "bad_url"
    assert isinstance(fetcher.session().connector._resolver, GuardedResolver)
    await fetcher.close()


async def test_redirect_to_private_address(sites, monkeypatch):
    fetcher = Fetcher(allow_private=True)
    fetcher.session()
    fetcher.allow_private = False  # the first hop is the test server itself
    first = sites.base
    check = fetcher.check_url
    monkeypatch.setattr(fetcher, "check_url", lambda url: url if url.startswith(first) else check(url))
    assert await code_of(fetcher.get(first + "/naar-prive", 1000)) == "blocked"
    await fetcher.close()


async def test_redirects(fetcher, sites):
    resp = await fetcher.get(sites.base + "/rondje/4", 10_000)
    assert resp.status == 200 and resp.url.endswith("/atom")
    assert await code_of(fetcher.get(sites.base + "/rondje/5", 10_000)) == "redirects"


async def test_size_gzip_and_bomb(fetcher, sites):
    assert b"Atoomblog" in (await fetcher.get(sites.base + "/gzip", 10_000)).body
    assert await code_of(fetcher.get(sites.base + "/rss", 500)) == "too_big"
    assert await code_of(fetcher.get(sites.base + "/gzip-bom", 2_000_000)) == "too_big"


async def test_timeout_and_dead_host(sites):
    fetcher = Fetcher(allow_private=True, total_timeout=0.2)
    began = time.monotonic()
    assert await code_of(fetcher.get(sites.base + "/traag", 100)) == "timeout"
    assert time.monotonic() - began < 2
    assert await code_of(fetcher.get("http://127.0.0.1:1/", 100)) == "network"
    await fetcher.close()


async def test_user_agent_and_no_cookies(fetcher, sites):
    await fetcher.get(sites.base + "/atom", 10_000)
    sent = sites.seen_headers["/atom"]
    assert sent["User-Agent"].startswith("SympressRelay/") and "Cookie" not in sent


def test_robots_rules():
    r = Robots("User-agent: *\nDisallow: /zoeken\nAllow: /zoeken/ok$\nDisallow: /*?utm\nDisallow: /*.pdf$\n\nUser-agent: Anders\nDisallow: /")
    allowed = {"/": True, "/zoeken/x": False, "/zoeken/ok": True, "/zoeken/ok/1": False, "/a?utm=1": False, "/b.pdf": False, "/b.pdf?x": True}
    assert {p: r.allows("https://a.example" + p) for p in allowed} == allowed
    assert not Robots("User-agent: SympressRelay\nUser-agent: x\nDisallow: /\n\nUser-agent: *\nAllow: /").allows("https://a.example/a")
    assert Robots("").allows("https://a.example/a") and Robots("<html>geen robots</html>").allows("https://a.example/a")
    slow = Robots("User-agent: *\nDisallow: /" + "*a" * 200 + "$")
    began = time.monotonic()
    slow.allows("https://a.example/" + "a" * 2000 + "b")
    assert time.monotonic() - began < 0.5


async def test_robots_fetch(fetcher, sites):
    assert await fetcher.robots_allow(sites.base + "/artikel/pagina")
    assert await code_of(fetcher.get(sites.base + "/artikel/verboden", 10_000, robots=True)) == "robots"
    assert sites.hits["/robots.txt"] == 1 and "/artikel/verboden" not in sites.hits


@pytest.mark.parametrize(("status", "allowed"), [(404, True), (403, True), (500, False)])
async def test_robots_missing_or_broken(fetcher, sites, status, allowed):
    sites.status["/robots.txt"] = status
    assert await fetcher.robots_allow(sites.base + "/artikel/verboden") is allowed


@pytest.mark.parametrize("url", ["http://0x7f000001/", "http://017700000001/", "http://0x7f.0.0.1/", "http://127.0.1/"])
async def test_legacy_number_hosts_stay_out(url):
    fetcher = Fetcher()
    assert await code_of(fetcher.get(url, 10)) in ("blocked", "bad_url")
    await fetcher.close()


async def test_stream_ends_when_the_site_goes_quiet(sites):
    fetcher = Fetcher(allow_private=True, idle_timeout=0.2)
    began = time.monotonic()
    with pytest.raises(FetchError) as e:
        async with fetcher.stream(sites.base + "/traag") as resp:
            await resp.read()
    assert e.value.code == "timeout" and time.monotonic() - began < 2
    await fetcher.close()
