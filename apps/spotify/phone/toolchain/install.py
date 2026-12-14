#!/usr/bin/env python3
"""Download, verify and unpack the archived Symbian toolchain listed in manifest.json.

    python install.py --dest <dir>

Leaves <dest>/SymbianSR1Qt474 (Qt 4.7.4 Belle SDK + epoc32 tools) and
<dest>/arm-2012.03 (GCCE 4.6.3). Needs 7z on PATH for the .7z archive.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def download(url: str, dst: Path, attempts: int = 4) -> None:
    for attempt in range(1, attempts + 1):
        try:
            print(f"downloading {url} (attempt {attempt})", flush=True)
            req = urllib.request.Request(url, headers={"User-Agent": "symspot-ci/1.0"})
            with urllib.request.urlopen(req, timeout=120) as resp, open(dst, "wb") as out:
                shutil.copyfileobj(resp, out, length=1024 * 1024)
            return
        except OSError as exc:
            print(f"  failed: {exc}", flush=True)
            if attempt == attempts:
                raise
            time.sleep(10 * attempt)


def sha1_of(path: Path) -> str:
    h = hashlib.sha1(usedforsecurity=False)  # verifying against the manifest's pinned upstream SHA-1s (no SHA-256 published for these archives)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_tar_members(tar: tarfile.TarFile, dest: Path):
    root = dest.resolve()
    for m in tar.getmembers():
        target = (dest / m.name).resolve()
        if root not in target.parents and target != root:
            sys.exit(f"refusing to extract outside {dest}: {m.name}")
        if m.issym() or m.islnk():
            continue  # Windows toolchain has no links we need
        yield m


def extract(entry: dict, archive: Path, dest: Path) -> None:
    kind = entry["extract"]["kind"]
    if kind == "7z":
        seven = shutil.which("7z") or shutil.which("7za") or shutil.which("7zz")
        if not seven:
            sys.exit("7z not found on PATH")
        subprocess.run([seven, "x", "-y", "-bso0", "-bsp0", f"-o{dest}", str(archive)], check=True)
    elif kind == "zip-member-tarbz2":
        with zipfile.ZipFile(archive) as z:
            data = z.read(entry["extract"]["member"])
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:bz2") as tar:
            tar.extractall(dest, members=safe_tar_members(tar, dest), filter="data")
    else:
        sys.exit(f"unknown extract kind {kind}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", type=Path, required=True)
    ap.add_argument("--downloads", type=Path, help="keep archives here (default: <dest>/_downloads)")
    args = ap.parse_args()

    manifest = json.loads((HERE / "manifest.json").read_text())
    dest = args.dest.resolve()
    downloads = (args.downloads or dest / "_downloads").resolve()
    dest.mkdir(parents=True, exist_ok=True)
    downloads.mkdir(parents=True, exist_ok=True)

    for entry in manifest["files"]:
        if (dest / entry["provides"]).is_dir():
            print(f"{entry['provides']} already installed", flush=True)
            continue
        archive = downloads / entry["name"]
        if not archive.exists() or archive.stat().st_size != entry["size"]:
            download(entry["url"], archive)
        actual = sha1_of(archive)
        if actual != entry["sha1"] or archive.stat().st_size != entry["size"]:
            archive.unlink()
            sys.exit(f"checksum mismatch for {entry['name']}: {actual}")
        print(f"verified {entry['name']}", flush=True)
        extract(entry, archive, dest)
        if not (dest / entry["provides"]).is_dir():
            sys.exit(f"{entry['name']} did not provide {entry['provides']}")
        print(f"installed {entry['provides']}", flush=True)

    shutil.rmtree(downloads, ignore_errors=True)


if __name__ == "__main__":
    main()
