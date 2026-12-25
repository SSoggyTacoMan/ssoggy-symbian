from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import pytest
from aiohttp.test_utils import TestClient, TestServer

from symmagister_relay.__main__ import build
from symmagister_relay.config import Config
from symmagister_relay.demo import PAIR_CODE
from symmagister_relay.normalize import AMSTERDAM
from symmagister_relay.web import AUTH, RELAY

from .fixtures.fake_magister import FakeMagister

KEY = "operator-key-for-tests"
SECRET = "secret-key-for-the-tests"
OPERATOR = {"X-Relay-Key": KEY}


ALL = ["schedule", "grades", "messages", "assignments", "studies", "activities", "absences", "compose"]


class Clock:
    """Wall time for the store, tokens and demo school: Tuesday 15 December 2026, 10:00 in Amsterdam."""

    def __init__(self):
        self.t = datetime(2026, 12, 15, 10, 0, tzinfo=AMSTERDAM).timestamp()

    def __call__(self) -> float:
        return self.t

    def forward(self, **kw) -> None:
        self.t += kw.get("seconds", 0) + 60 * kw.get("minutes", 0) + 3600 * kw.get("hours", 0) + 86400 * kw.get("days", 0)


@dataclass
class Env:
    client: TestClient
    clock: Clock
    fake: FakeMagister | None = None
    phone: dict | None = None               # Authorization header of a paired phone

    @property
    def relay(self):
        return self.client.app[RELAY]

    @property
    def store(self):
        return self.relay.store

    @property
    def auth(self):
        return self.client.app[AUTH]

    @property
    def governor(self):
        return self.relay.upstream.governor

    async def pair(self, name: str = "N8") -> dict:
        code = PAIR_CODE
        if not self.relay.config.demo:
            code = (await (await self.client.post("/pair/new", headers=OPERATOR)).json())["code"]
        r = await self.client.post("/api/v1/pair", json={"code": code, "name": name})
        assert r.status == 200, await r.text()
        return {"Authorization": "Bearer " + (await r.json())["device_token"]}

    async def sign_in(self, school: str = "") -> dict:
        start = await (await self.client.post("/login/start", json={"school": school}, headers=OPERATOR)).json()
        return await self.complete(start["login_id"], self.fake.browser(start["url"]))

    async def complete(self, login_id: str, redirect: str, status: int = 200) -> dict:
        r = await self.client.post("/login/complete", json={"login_id": login_id, "redirect": redirect}, headers=OPERATOR)
        assert r.status == status, await r.text()
        return await r.json()

    async def get(self, path: str, status: int = 200) -> dict:
        r = await self.client.get("/api/v1" + path, headers=self.phone)
        assert r.status == status, f"{r.status}: {await r.text()}"
        return await r.json() if status != 204 else {}

    async def post(self, path: str, body: dict | None = None, status: int = 200) -> dict:
        r = await self.client.post("/api/v1" + path, json=body or {}, headers=self.phone)
        assert r.status == status, f"{r.status}: {await r.text()}"
        return await r.json()

    def events(self, since: int = 0) -> list[dict]:
        return self.store.events_after(since)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
async def make_env(tmp_path, clock):
    clients = []

    async def make(cfg: Config, fake: FakeMagister | None = None) -> Env:
        app, _ = await build(cfg, clock)
        client = TestClient(TestServer(app))        # TestServer has handler_cancellation on, like __main__.run
        await client.start_server()
        clients.append(client)
        return Env(client, clock, fake)

    yield make
    for client in clients:
        await client.close()


@pytest.fixture
async def demo(make_env):
    """The demo school with a paired phone."""
    env = await make_env(Config(demo=True, relay_key=KEY))
    env.phone = await env.pair()
    return env


@pytest.fixture
async def fake(aiohttp_server, clock):
    from symmagister_relay.demo import DemoSchool

    fake = FakeMagister(DemoSchool(clock))
    server = await aiohttp_server(fake.app())
    fake.base = str(server.make_url("")).rstrip("/")
    return fake


@pytest.fixture
async def fresh(make_env, fake, tmp_path):
    """A relay against the fake Magister: nobody signed in, no phone paired."""
    return await make_env(Config(host="127.0.0.1", data_dir=tmp_path / "data", secret_key=SECRET, relay_key=KEY,
                                 fake_upstream=fake.base), fake)


@pytest.fixture
async def live(fresh):
    """The same relay, signed in, with a paired phone. The bucket is roomy; pacing has its own tests."""
    fresh.governor.burst = fresh.governor.tokens = 1000.0
    await fresh.sign_in()
    fresh.phone = await fresh.pair()
    fresh.fake.calls.clear()
    fresh.fake.token_calls.clear()
    return fresh
