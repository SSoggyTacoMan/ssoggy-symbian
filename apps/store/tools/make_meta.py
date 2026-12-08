#!/usr/bin/env python3
"""Write the meta.json that rides along with an app's .sis build artifact.

The store release job (.github/workflows/store-release.yml) reads it to learn which
build an artifact is: the integer build counter (versionCode), the version and the commit.
Stdlib only; runs on the Windows build runners too.

The version is major.minor from the project file with the build counter as its third
field (VERSION = 1.1.0 and build 64 make 1.1.64). The build workflows run this first and
build the package with that version, so the phone's SIS registry reports the build that
is installed (TVersion.iBuild, hence the 32767 limit) and catalog.json says the same.

    make_meta.py --app symchat --version-from apps/whatsapp/client/app/Symchat.pro \\
                 --version-code 64 --commit "$GITHUB_SHA" --out C:/build/app/meta.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

VERSION_RE = re.compile(r"^\d+(\.\d+){1,2}$")
PRO_VERSION_RE = re.compile(r"^\s*VERSION\s*=\s*(\S+)\s*$", re.MULTILINE)
# A SIS package's build field is a TInt16 (TVersion.iBuild); makesis refuses more.
MAX_BUILD = 32767


def version_from_pro(text: str) -> str:
    """VERSION = x.y.z from a qmake .pro file (first one wins)."""
    m = PRO_VERSION_RE.search(text)
    if not m:
        raise ValueError("no VERSION = ... line")
    return m.group(1)


def version_from_project_json(text: str) -> str:
    """The "version": [major, minor, patch] array of symbuild's project.json."""
    parts = json.loads(text)["version"]
    if not isinstance(parts, list) or not parts:
        raise ValueError('"version" is not a non-empty list')
    return ".".join(str(int(p)) for p in parts)


def read_version(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return version_from_project_json(text) if path.suffix == ".json" else version_from_pro(text)


def with_build(version: str, build: int) -> str:
    """major.minor of version with build as the third field: ("1.1.0", 64) -> "1.1.64"."""
    if not VERSION_RE.match(version):
        raise ValueError(f"version {version!r} is not like 1.2 or 1.2.3")
    major, minor = version.split(".")[:2]
    return f"{int(major)}.{int(minor)}.{build}"


def make_meta(app: str, version: str, version_code: int, commit: str, signer: str | None) -> dict:
    if version_code < 1:
        raise ValueError("versionCode must be a positive integer")
    if version_code > MAX_BUILD:
        raise ValueError(f"versionCode {version_code} does not fit a SIS build field (max {MAX_BUILD})")
    version = with_build(version, version_code)
    meta = {
        "schema": 1,
        "id": app,
        "version": version,
        "versionCode": version_code,
        "commit": commit[:40],
    }
    if signer:
        meta["signer"] = signer
    return meta


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--app", required=True, help="app id from catalog/apps.json")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--version", help="version string, e.g. 1.1.0 (only major.minor is kept)")
    src.add_argument("--version-from", type=Path, help=".pro file or symbuild project.json to read it from")
    ap.add_argument("--version-code", type=int, required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--signer", help="who signed the .sis (the release refuses a wrong one where the app requires it)")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        version = args.version or read_version(args.version_from)
        meta = make_meta(args.app, version, args.version_code, args.commit, args.signer)
    except (OSError, ValueError, KeyError) as e:
        print(f"make_meta: {e}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.out}: {json.dumps(meta)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
