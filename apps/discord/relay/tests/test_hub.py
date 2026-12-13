import asyncio

import pytest

from symrelay.hub import Hub, HubBusy


async def test_hub_waiter_cap(monkeypatch):
    monkeypatch.setattr("symrelay.hub.MAX_WAITERS", 2)
    h = Hub()
    h.publish("boot")
    t1 = asyncio.create_task(h.wait(since=h.seq, epoch=h.epoch, channel=None, timeout=5))
    t2 = asyncio.create_task(h.wait(since=h.seq, epoch=h.epoch, channel=None, timeout=5))
    await asyncio.sleep(0.05)               # both are parked in wait()
    with pytest.raises(HubBusy):
        await h.wait(since=h.seq, epoch=h.epoch, channel=None, timeout=5)
    h.publish("something")                 # wakes the two parked waits
    await asyncio.gather(t1, t2)
    assert h._waiting == 0                   # the counter is released
    # and a fresh wait works again
    r = await h.wait(since=h.seq, epoch=h.epoch, channel=None, timeout=0.01)
    assert r["events"] == []
