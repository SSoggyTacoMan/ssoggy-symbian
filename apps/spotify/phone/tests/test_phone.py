"""Host tests: cd relay && uv run --python 3.13 --extra dev pytest ../phone/tests."""

import json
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


# --- build variants (the launch problem: which native libraries the .exe imports) -------------

RISKY = {"hswidgetpublisher", "remconcoreapi", "remconinterfacebase",
         "remconmediainformationapi", "remconplayerinformation", "QtMultimedia"}


def variant_build(tmp_path, variant):
    project = Path(__file__).resolve().parents[1] / "shell"
    gcce = tmp_path / "gcce"
    (gcce / "bin").mkdir(parents=True, exist_ok=True)
    for tool in ("g++", "cpp"):
        extension = ".exe" if sys.platform == "win32" else ""
        (gcce / "bin" / f"arm-none-symbianelf-{tool}{extension}").touch()
    return symbuild.Build(tmp_path / "sdk", gcce, project, tmp_path / variant, False, None, variant)


def linked(build):
    return set(build.linked_qt_modules()) | set(build.linked_system_libs())


def test_release_leaves_the_home_screen_widget_out(tmp_path):
    build = variant_build(tmp_path, "release")
    assert "hswidgetpublisher" not in linked(build)
    assert "SYMSPOT_NO_HSWIDGET" in build.defines()
    # Keys and PCM stay in the release.
    assert {"remconcoreapi", "QtMultimedia"} <= linked(build)
    assert "SYMSPOT_NO_PCM" not in build.defines()


def test_safe_variant_imports_none_of_the_untried_libraries(tmp_path):
    build = variant_build(tmp_path, "safe")
    assert not (RISKY & linked(build))
    for macro in ("SYMSPOT_NO_HSWIDGET", "SYMSPOT_NO_REMCON", "SYMSPOT_NO_PCM"):
        assert macro in build.defines()
    # The Qt modules every Symbian Qt app uses are still linked.
    assert {"QtCore", "QtGui", "QtNetwork", "QtDeclarative"} <= linked(build)


def test_full_variant_links_everything(tmp_path):
    build = variant_build(tmp_path, "full")
    assert linked(build) >= RISKY
    assert not [d for d in build.defines() if d.startswith("SYMSPOT_NO_")]


def test_link_uses_the_variant_library_list(tmp_path, monkeypatch):
    build = variant_build(tmp_path, "safe")
    build.lib_dir.mkdir(parents=True)
    for dso in [*build.linked_qt_modules(), *build.linked_system_libs(), "drtaeabi", "dfpaeabi"]:
        (build.lib_dir / f"{dso}.dso").touch()
    commands = []
    monkeypatch.setattr(symbuild, "run", lambda cmd, **kwargs: commands.append(cmd))
    build.link([])
    names = {Path(arg).name for arg in commands[0]}
    assert "QtDeclarative.dso" in names
    assert not {f"{lib}.dso" for lib in RISKY} & names


def test_unknown_variant_is_refused():
    with pytest.raises(ValueError):
        symbuild.features_for({"features": {"pcm": True}}, "tiny")


def test_every_feature_has_a_define_and_libraries():
    cfg = json.loads((Path(__file__).resolve().parents[1] / "shell/project.json").read_text())
    assert set(cfg["features"]) == set(cfg["feature_defines"]) == set(cfg["feature_libs"])
    for libs in cfg["feature_libs"].values():
        assert all(lib in cfg["system_libs"] or lib in cfg["qt_modules"] for lib in libs)
