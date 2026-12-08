"""Host tests: cd relay && uv run --python 3.13 --extra dev pytest ../phone/tests."""

from pathlib import Path
import shutil
import subprocess
import sys

import pytest


TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
try:
    import symbuild
finally:
    sys.path.remove(str(TOOLS))


DESTRUCTOR = b"IMPORT_C virtual ~HsException();"
FIXED_DESTRUCTOR = b"IMPORT_C virtual ~HsException() throw();"


@pytest.fixture
def build(tmp_path):
    project = Path(__file__).resolve().parents[1] / "shell"
    gcce = tmp_path / "gcce"
    (gcce / "bin").mkdir(parents=True)
    for tool in ("g++", "cpp"):
        extension = ".exe" if sys.platform == "win32" else ""
        (gcce / "bin" / f"arm-none-symbianelf-{tool}{extension}").touch()
    return symbuild.Build(tmp_path / "sdk", gcce, project, tmp_path / "out", False)


def write_header(build, contents):
    header = build.epoc / "include/platform/mw/hsexception.h"
    header.parent.mkdir(parents=True)
    header.write_bytes(contents)
    return header


def test_compiler_prefers_overlay_and_preserves_sdk_header(build, monkeypatch):
    original = (
        b"class HsException : public std::exception {\r\npublic:\r\n    "
        + DESTRUCTOR
        + b"\r\n    IMPORT_C int errorCode() const;\r\n};\r\n"
    )
    header = write_header(build, original)
    commands = []
    monkeypatch.setattr(symbuild, "run", lambda cmd, **kwargs: commands.append(cmd))

    build.compile([build.project / "src/nowplaying.cpp", build.project / "src/main.cpp"])

    assert len(commands) == 2
    include_dirs = [Path(arg[2:]) for arg in commands[0] if arg.startswith("-I")]
    overlay = include_dirs[0]
    assert overlay.is_relative_to(build.out)
    assert header.parent in include_dirs[1:]
    assert [arg for arg in commands[1] if arg.startswith("-I")][0] == f"-I{symbuild.p(overlay)}"
    assert (overlay / header.name).read_bytes() == original.replace(DESTRUCTOR, FIXED_DESTRUCTOR)
    assert header.read_bytes() == original


@pytest.mark.parametrize(
    "contents",
    [None, FIXED_DESTRUCTOR, DESTRUCTOR + b"\n" + DESTRUCTOR],
    ids=["header missing", "already compatible", "ambiguous declaration"],
)
def test_overlay_is_not_created_when_no_unique_edit_is_possible(build, contents):
    header = write_header(build, contents) if contents is not None else None

    assert build.compat_include_dirs() == []
    assert not build.out.exists()
    if header is not None:
        assert header.read_bytes() == contents


def test_local_playback_javascript():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js with the built-in test runner is required")
    result = subprocess.run(
        [node, "--test", str(Path(__file__).with_name("local_playback.test.cjs"))],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
