"""Configuration and CLI selection for the two relay modes."""

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from slackrelay import __main__ as cli
from slackrelay.config import Config


def test_per_phone_environment_settings(monkeypatch):
    monkeypatch.setenv("SLACK_WORKSPACES", " Acme , T0TEAM,, E0GRID ")
    monkeypatch.setenv("RELAY_USERS_DIR", "/var/lib/symbslack/phones")
    monkeypatch.setenv("RELAY_MAX_USERS", "12")
    monkeypatch.setenv("RELAY_PUBLIC_URL", "https://relay.example/slack///")

    cfg = Config.from_env(None)

    assert cfg.workspaces == ["acme", "t0team", "e0grid"]
    assert cfg.users_dir == Path("/var/lib/symbslack/phones")
    assert cfg.max_users == 12
    assert cfg.public_url == "https://relay.example/slack"


async def test_empty_key_runs_per_phone_mode(monkeypatch):
    run_users = AsyncMock()
    monkeypatch.setattr(cli, "run_users", run_users)
    cfg = Config(relay_key="")

    await cli.run(cfg)

    run_users.assert_awaited_once_with(cfg)


async def test_short_nonempty_key_is_rejected(monkeypatch):
    run_users = AsyncMock()
    monkeypatch.setattr(cli, "run_users", run_users)

    with pytest.raises(SystemExit, match=r"RELAY_KEY must be 16\+ characters"):
        await cli.run(Config(relay_key="short"))

    run_users.assert_not_awaited()


@pytest.mark.parametrize("flag", ["--set-token", "--sign-out"])
def test_single_account_commands_require_a_key(monkeypatch, tmp_path, flag):
    token_file = tmp_path / "session.json"
    token_file.write_text("saved session")
    monkeypatch.setenv("RELAY_TOKEN_FILE", str(token_file))
    monkeypatch.setenv("RELAY_KEY", "")
    monkeypatch.setattr("sys.argv", ["slackrelay", "--env", str(tmp_path / "no.env"), flag])

    with pytest.raises(SystemExit, match="single-account relay"):
        cli.main()

    assert token_file.read_text() == "saved session"


def test_bad_numeric_env_var_is_a_clear_error(monkeypatch):
    monkeypatch.setenv("RELAY_PORT", "eighty")
    with pytest.raises(SystemExit, match="RELAY_PORT must be a whole number"):
        Config.from_env(None)
