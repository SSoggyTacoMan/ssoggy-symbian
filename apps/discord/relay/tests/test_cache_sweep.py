"""The on-disk media cache must not grow forever: age sweep (X6 relay hygiene).

  .venv/bin/python -m pytest -q tests/test_cache_sweep.py
"""

import os
import time
from pathlib import Path

from symrelay.config import Config
from symrelay.media import MediaCache


def _touch(path: Path, age_days: float, size: int = 10) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    old = time.time() - age_days * 86400
    os.utime(path, (old, old))


def test_sweep_removes_only_old_files(tmp_path):
    cache = MediaCache(tmp_path / "cache")
    _touch(tmp_path / "cache" / "ab" / "old.jpg", 40)
    _touch(tmp_path / "cache" / "cd" / "new.jpg", 1)
    removed, freed, failed = cache.sweep(30, now=time.time())
    assert (removed, freed, failed) == (1, 10, 0)
    assert not (tmp_path / "cache" / "ab" / "old.jpg").exists()
    assert (tmp_path / "cache" / "cd" / "new.jpg").exists()


def test_sweep_zero_days_and_missing_dir_are_noops(tmp_path):
    cache = MediaCache(tmp_path / "cache")
    _touch(tmp_path / "cache" / "ab" / "old.jpg", 400)
    assert cache.sweep(0, now=time.time()) == (0, 0, 0)
    assert (tmp_path / "cache" / "ab" / "old.jpg").exists()
    assert MediaCache(tmp_path / "nope").sweep(30, now=time.time()) == (0, 0, 0)


def test_sweep_does_not_follow_symlinks(tmp_path):
    cache = MediaCache(tmp_path / "cache")
    outside = tmp_path / "outside.jpg"
    _touch(outside, 400)
    link = tmp_path / "cache" / "ab" / "link.jpg"
    link.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(outside, link)
    old = time.time() - 400 * 86400
    os.utime(link, (old, old), follow_symlinks=False)
    removed, _, _ = cache.sweep(30, now=time.time())
    assert removed == 1                      # the link itself goes
    assert outside.exists()                  # what it pointed at stays


def test_config_media_days_default_and_env(monkeypatch):
    monkeypatch.delenv("RELAY_MEDIA_DAYS", raising=False)
    assert Config.from_env(None).media_days == 30
    monkeypatch.setenv("RELAY_MEDIA_DAYS", "7")
    assert Config.from_env(None).media_days == 7
    monkeypatch.setenv("RELAY_MEDIA_DAYS", "-3")
    assert Config.from_env(None).media_days == 0   # clamped: 0 means "keep forever"


def test_cache_root_is_created_0700(tmp_path):
    """The cache holds decrypted CDN images: other local users must not read them."""
    import stat

    MediaCache(tmp_path / "cache")
    mode = stat.S_IMODE(os.stat(tmp_path / "cache").st_mode)
    assert mode == 0o700, oct(mode)


def test_bad_numeric_env_var_is_a_clear_error(monkeypatch):
    import pytest

    from symrelay.config import Config

    monkeypatch.setenv("SEND_INTERVAL", "fast")
    with pytest.raises(SystemExit, match="SEND_INTERVAL must be a number"):
        Config.from_env(None)
