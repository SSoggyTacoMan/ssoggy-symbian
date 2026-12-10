"""ffmpeg on the relay: at most FFMPEG_SLOTS at once, and a stuck run is killed (docs/PERFORMANCE.md)."""
import asyncio
import shutil

import pytest

from belle_relay import media

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


async def test_conversions_wait_for_a_free_slot(tmp_path, monkeypatch):
    running, peak = 0, 0

    async def fake_run(args, timeout=None):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.05)
        running -= 1
        open(args[-1], "wb").write(b"x")
        return 0, b""

    monkeypatch.setattr(media, "_run", fake_run)
    srcs = []
    for i in range(6):
        src = tmp_path / f"in{i}.ogg"
        src.write_bytes(b"OggS" + bytes(60))
        srcs.append(src)
    await asyncio.gather(*(media._ffmpeg(s, tmp_path / f"out{i}.m4a", []) for i, s in enumerate(srcs)))
    assert peak == media.FFMPEG_SLOTS
    assert all((tmp_path / f"out{i}.m4a").exists() for i in range(6))


@needs_ffmpeg
async def test_a_stuck_conversion_is_killed_and_leaves_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(media, "FFMPEG_TIMEOUT", 0.3)
    src = tmp_path / "in.wav"
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=1", str(src))
    await proc.wait()
    # aloop=loop=-1 repeats the input forever: this conversion never finishes on its own
    dst = tmp_path / "out.m4a"
    with pytest.raises(RuntimeError, match="longer"):
        await media._ffmpeg(src, dst, ["-af", "aloop=loop=-1:size=8000", "-c:a", "aac"])
    assert not dst.exists()
    assert not list(tmp_path.glob("*.tmp*"))
