"""Host-side tests for the plain files shipped with the Symbian package."""

import os
from pathlib import Path

import pytest

import symbuild

PHONE = Path(__file__).resolve().parents[1]


@pytest.fixture
def build(tmp_path):
    # Build only checks for compiler files at construction. No SDK is run.
    gcce = tmp_path / "gcce"
    (gcce / "bin").mkdir(parents=True)
    suffix = ".exe" if os.name == "nt" else ""
    for tool in ("g++", "cpp"):
        (gcce / "bin" / f"arm-none-symbianelf-{tool}{suffix}").touch()
    out = tmp_path / "build"
    out.mkdir()
    return symbuild.Build(tmp_path / "sdk", gcce, PHONE / "shell", out, debug=False)


def test_package_includes_license_and_notice_and_copies_them_to_output(build, monkeypatch):
    monkeypatch.setattr(symbuild, "run", lambda *args, **kwargs: None)
    build.package(build.out / f"{build.target}.exe", [])

    manifest = (build.out / f"{build.target}.pkg").read_text().splitlines()
    for original, packaged in [("LICENSE", "LICENSE.txt"), ("NOTICE.md", "NOTICE.txt")]:
        copied = build.out / packaged
        assert copied.read_bytes() == (PHONE.parent / original).read_bytes()
        destination = rf"!:\data\Symspot\{packaged}"
        assert f'"{copied}" - "{destination}"' in manifest


def test_missing_package_file_stops_the_build(build, monkeypatch):
    missing = "missing-notice.txt"
    build.cfg["files"] = [{"src": missing, "install": r"!:\data\Symspot\NOTICE.txt"}]

    def unexpected_tool(*args, **kwargs):
        pytest.fail("Packaging tools must not run when an input is missing")

    monkeypatch.setattr(symbuild, "run", unexpected_tool)
    with pytest.raises(SystemExit, match=missing):
        build.package(build.out / f"{build.target}.exe", [])


def test_package_header_carries_the_version(build, monkeypatch):
    monkeypatch.setattr(symbuild, "run", lambda *args, **kwargs: None)
    build.cfg["version"] = symbuild.parse_version("0.3.61")
    build.package(build.out / f"{build.target}.exe", [])

    header = (build.out / f"{build.target}.pkg").read_text().splitlines()[2]
    assert header == f'#{{"Symspot"}},({build.uid3}),0,3,61'


@pytest.mark.parametrize("bad", ["0.3", "0.3.x", "1.2.3.4", "0.3.32768", "0.100.1"])
def test_parse_version_refuses_what_a_sis_cannot_hold(bad):
    with pytest.raises(ValueError):
        symbuild.parse_version(bad)


def test_release_build_never_loads_qml_from_the_memory_card(build):
    """dev.txt HTTP QML loading is a dev feature: release builds (NDEBUG) must not have it."""
    assert "NDEBUG" in build.defines() and "QT_NO_DEBUG" in build.defines()
    src = (PHONE / "shell" / "src" / "main.cpp").read_text()
    i = src.index("static QString devQmlBase()")
    body = src[i:src.index("\n}\n", i)]
    assert "#ifndef NDEBUG" in body and "#endif" in body, \
        "devQmlBase must be compiled out under NDEBUG (release .sis: no QML from the card)"
