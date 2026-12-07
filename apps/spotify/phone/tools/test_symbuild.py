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
