import pytest

from slackrelay.config import Config
from slackrelay.core import Relay
from slackrelay.slack_bridge import Bridge
from slackrelay.store import Store

from .fake_slack import FAKE_D, FAKE_TOKEN, FakeSlack, boot_responses


@pytest.fixture(autouse=True)
def _clear_code_fails():
    """The wrong-handoff-code cap is process-global; reset it around every test."""
    from slackrelay import api
    api._code_fails.clear()
    yield
    api._code_fails.clear()


@pytest.fixture
async def fake(aiohttp_server):
    fs = FakeSlack(responses=boot_responses())
    server = await aiohttp_server(fs.app())
    fs.base = str(server.make_url("/api/"))
    fs.ws = str(server.make_url("/ws")).replace("http://", "ws://")
    fs.server = server
    return fs


def make_config(fake, **kw) -> Config:
    return Config(api_base=fake.base, ws_url=fake.ws, live=kw.pop("live", "poll"), relay_key="k" * 16, **kw)


@pytest.fixture
async def bridged(fake, tmp_path):
    """A Relay over a Bridge over the fake Slack, booted, live mode = polling."""
    cfg = make_config(fake)
    store = Store(":memory:")
    bridge = Bridge({"token": FAKE_TOKEN, "d": FAKE_D, "team_id": "T0TEAM", "user_id": "U0ME"}, cfg, store)
    relay = Relay(cfg, store, bridge)
    await bridge.start(relay)
    yield fake, relay, bridge
    await bridge.stop()
