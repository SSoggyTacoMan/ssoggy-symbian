import json
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer
from fixtures.fake_feeds import FakeSites

from sympress_relay.config import Config
from sympress_relay.fetcher import Fetcher
from sympress_relay.store import Store
from sympress_relay.web import API, PAIRING, RELAY, make_app

START = 1798196400  # Friday 25 December 2026, 12:00 in Amsterdam


class Clock:
    def __init__(self, now=START):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
async def sites():
    fake = FakeSites()
    async with TestServer(fake.app()) as server:
        fake.base = str(server.make_url("")).rstrip("/")
        yield fake


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path, allow_private=True)


class Phone:
    """A paired phone: requests with the token, JSON in and out."""

    def __init__(self, client, token):
        self.client, self.headers = client, {"Authorization": f"Bearer {token}"}

    async def raw(self, method, path, **kw):
        return await self.client.request(method, path if path.startswith("/api") else API + path, headers=self.headers, **kw)

    async def __call__(self, method, path, data=None, status=200):
        resp = await self.raw(method, path, **({} if data is None else {"json": data}))
        text = await resp.text()
        assert resp.status == status, text
        return json.loads(text) if text else None

    async def get(self, path, status=200):
        return await self(method="GET", path=path, status=status)


@pytest.fixture
async def client(config, clock):
    store = Store(":memory:", clock)
    async with TestClient(TestServer(make_app(config, store, Fetcher(allow_private=True), background=False))) as c:
        c.relay, c.store, c.pairing = c.app[RELAY], store, c.app[PAIRING]
        yield c
    store.close()


async def pair(client, name="N8") -> Phone:
    resp = await client.post(API + "/pair", json={"code": client.pairing.new_code(), "name": name})
    assert resp.status == 200
    return Phone(client, (await resp.json())["device_token"])


@pytest.fixture
async def phone(client):
    return await pair(client)


@pytest.fixture
async def settle(client):
    """Wait until the relay's background work is done."""
    import asyncio

    async def go():
        end = time.monotonic() + 5
        while (client.relay._tasks or client.relay._running) and time.monotonic() < end:
            await asyncio.sleep(0.01)
        assert not client.relay._tasks

    return go
