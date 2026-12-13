"""Command dispatch: the phone may send only whitelisted ops (POST /v1/cmd)."""

from __future__ import annotations

import asyncio

import pytest

from symspot_relay.commands import OPS, Commands, CommandError


def test_whitelist_matches_the_handlers_exactly():
    # every whitelisted op resolves to a coroutine handler on the class...
    for op in OPS:
        handler = getattr(Commands, "op_" + op, None)
        assert handler is not None and asyncio.iscoroutinefunction(handler), op
    # ...and every op_* method on the class is whitelisted (nothing accidentally exposed)
    for name in dir(Commands):
        if name.startswith("op_"):
            assert name[3:] in OPS, f"{name} is reachable via getattr but not in OPS"


async def test_run_refuses_ops_outside_the_whitelist():
    commands = Commands(None, None, None, None)  # a refused op never touches these
    for bad in ("play_x", "__class__", "", "PLAY", "play;rm", "x" * 100):
        with pytest.raises(CommandError) as ei:
            await commands.run(bad, {})
        assert ei.value.code == "bad_op"
