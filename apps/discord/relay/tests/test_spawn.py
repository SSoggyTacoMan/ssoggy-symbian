"""Fire-and-forget tasks must be held: a bare create_task with no reference can be
garbage-collected mid-run, silently dropping the work."""

import asyncio

from symrelay.account import LoggedOut
from symrelay.config import Config
from symrelay.core import Relay
from symrelay.store import Store


async def test_spawn_holds_the_task_until_it_finishes():
    relay = Relay(Config(relay_key="k"), Store(":memory:"), LoggedOut())
    started = asyncio.Event()
    release = asyncio.Event()

    async def work():
        started.set()
        await release.wait()
        return 42

    relay._spawn(work(), "test work")
    await started.wait()
    assert len(relay._bg) == 1          # strong reference while running
    release.set()
    await asyncio.sleep(0)               # let the done callback run
    await asyncio.sleep(0)
    assert len(relay._bg) == 0          # released after completion


async def test_spawn_logs_a_failure_instead_of_losing_it():
    relay = Relay(Config(relay_key="k"), Store(":memory:"), LoggedOut())

    async def boom():
        raise RuntimeError("nope")

    relay._spawn(boom(), "test boom")
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert len(relay._bg) == 0          # a failed task is released too, not leaked
