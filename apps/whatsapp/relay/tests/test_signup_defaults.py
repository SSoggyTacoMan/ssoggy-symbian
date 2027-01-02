"""The public signup configuration and download page agree on how to join."""

import httpx
import pytest

from belle_relay import config
from belle_relay.app import create_app
from belle_relay.config import Settings


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, "open"), ("", "open"), ("OPEN", "open"), (" invite\t", "invite")],
)
def test_signup_environment_normalization(monkeypatch, value, expected):
    monkeypatch.setenv("OPENWA_KEY", "test-key")
    if value is None:
        monkeypatch.delenv("RELAY_SIGNUP", raising=False)
    else:
        monkeypatch.setenv("RELAY_SIGNUP", value)
    assert config.load().signup == expected


@pytest.mark.parametrize("value", ["   ", "unexpected", "invte"])
def test_invalid_signup_environment_fails_closed(monkeypatch, value):
    monkeypatch.setenv("OPENWA_KEY", "test-key")
    monkeypatch.setenv("RELAY_SIGNUP", value)
    with pytest.raises(SystemExit, match="RELAY_SIGNUP"):
        config.load()


def test_settings_constructed_without_signup_are_open(tmp_path):
    settings = Settings("http://openwa/api", "key", "http://relay", tmp_path, False)
    assert settings.signup == "open"


@pytest.mark.parametrize("mode", ["open", "invite"])
async def test_loaded_signup_mode_controls_health_and_signup(env, monkeypatch, mode):
    monkeypatch.setenv("OPENWA_KEY", "test-key")
    monkeypatch.setenv("RELAY_DATA", str(env.settings.data_dir))
    if mode == "open":
        monkeypatch.delenv("RELAY_SIGNUP", raising=False)
    else:
        monkeypatch.setenv("RELAY_SIGNUP", " Invite ")
    settings = config.load()
    app = create_app(settings, wa=env.wa, db=env.db)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://relay") as client:
        assert (await client.get("/health")).json()["signup"] == mode
        response = await client.post("/signup")
        if mode == "open":
            assert response.status_code == 200
            assert (await client.get("/me", headers={"X-Api-Key": response.json()["key"]})).status_code == 200
        else:
            assert response.status_code == 403
            assert response.json()["signup"] == "invite"


@pytest.mark.parametrize("mode", ["open", "invite"])
@pytest.mark.parametrize("has_build", [False, True])
async def test_download_page_instructions_and_build_link(env, mode, has_build):
    import dataclasses

    settings = dataclasses.replace(env.settings, signup=mode)
    if has_build:
        settings.app_sis.write_bytes(b"test build")
    app = create_app(settings, wa=env.wa, db=env.db)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://relay") as client:
        page = await client.get("/dl")
        assert page.status_code == 200
        assert "text/html" in page.headers["content-type"]
        if mode == "open":
            assert "scan the code" in page.text
            assert "invite code" not in page.text
        else:
            assert "type the invite code" in page.text
            assert "scan the code" not in page.text
        assert ('href="/dl/app.sis"' in page.text) is has_build
        assert ("The app isn't on this server yet." in page.text) is not has_build
        download = await client.get("/dl/app.sis")
        assert download.status_code == (200 if has_build else 404)
        if has_build:
            assert download.content == b"test build"
