#!/usr/bin/env python3
"""Read the UID and version a Symbian 9 .sis package declares: what the phone's SIS registry
will report for it once installed (RSisRegistryEntry::VersionL, which Symstore reads).

The build workflows check it against the version make_meta.py picked, so a build whose
package didn't take the build counter fails instead of shipping a version that can't tell
builds apart. Stdlib only; runs on the Windows build runners too.

    sis_version.py C:/build/app/Symchat.sis --root C:/build/app --expect 1.1.64

A .sis is a 16-byte header (three UIDs and a checksum) and one SISContents field. Every
field is a 32-bit type and length, the data, and padding to 4 bytes. SISContents holds the
SISController compressed (zlib); its first field, SISInfo, holds the UID and the SISVersion.
"""

from __future__ import annotations

import argparse
import os
import struct
import sys
import zlib
from pathlib import Path

SIS_UID1 = 0x10201A7A
T_COMPRESSED, T_VERSION, T_UID, T_CONTENTS, T_CONTROLLER, T_INFO = 3, 4, 9, 12, 13, 14


def _fields(buf: bytes, start: int = 0, end: int | None = None):
    """(type, data) of each field in buf[start:end], in order."""
    pos, end = start, len(buf) if end is None else end
    while pos + 8 <= end:
        ftype, length = struct.unpack_from("<II", buf, pos)
        pos += 8
        if length & 0x80000000:
            raise ValueError("field over 2 GB")
        if pos + length > end:
            raise ValueError(f"field type {ftype} runs past its parent")
        yield ftype, buf[pos:pos + length]
        pos += (length + 3) & ~3


def _first(buf: bytes, ftype: int, what: str) -> bytes:
    for t, data in _fields(buf):
        if t == ftype:
            return data
    raise ValueError(f"no {what}")


def read_sis(data: bytes) -> tuple[int, str]:
    """(uid3, "major.minor.build") from a .sis file's bytes."""
    if len(data) < 24 or struct.unpack_from("<I", data, 0)[0] != SIS_UID1:
        raise ValueError("not a Symbian 9 .sis (UID1 0x10201A7A)")
    ftype, length = struct.unpack_from("<II", data, 16)
    if ftype != T_CONTENTS:
        raise ValueError(f"expected SISContents, found field type {ftype}")
    contents = data[24:24 + length]
    compressed = _first(contents, T_COMPRESSED, "compressed SISController")
    algorithm, size = struct.unpack_from("<IQ", compressed, 0)
    raw = compressed[12:]
    if algorithm == 1:
        raw = zlib.decompress(raw)
    elif algorithm != 0:
        raise ValueError(f"unknown compression {algorithm}")
    if len(raw) != size:
        raise ValueError("SISController size does not match")
    controller = _first(raw, T_CONTROLLER, "SISController")
    info = _first(controller, T_INFO, "SISInfo")
    uid = None
    # SISInfo: UID, vendor, names, vendor names, then the version (and non-field bytes after it).
    for t, field in _fields(info):
        if t == T_UID:
            uid = struct.unpack_from("<I", field)[0]
        elif t == T_VERSION:
            major, minor, build = struct.unpack_from("<iii", field)
            if uid is None:
                raise ValueError("SISInfo has no UID")
            return uid, f"{major}.{minor}.{build}"
    raise ValueError("SISInfo has no version")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sis", type=Path)
    ap.add_argument("--root", type=Path, required=True,
                    help="the build output directory: the package must be inside it")
    ap.add_argument("--expect", help="fail unless the package version is exactly this, e.g. 1.1.64")
    args = ap.parse_args(argv)
    # Only a .sis/.sisx file directly inside the build directory is read: the package's own name is taken
    # from the argument and the directory from --root, so no ".." or other directory part can steer the read.
    root = Path(os.path.realpath(args.root))
    sis = root / os.path.basename(args.sis)
    if sis.suffix.lower() not in (".sis", ".sisx") or not sis.is_file() or sis.is_symlink():
        print(f"sis_version: {args.sis} is not a .sis file directly inside {args.root}", file=sys.stderr)
        return 1
    try:
        uid, version = read_sis(sis.read_bytes())
    except (OSError, ValueError, struct.error, zlib.error) as e:
        print(f"sis_version: {sis}: {e}", file=sys.stderr)
        return 1
    print(f"{sis.name}: UID 0x{uid:08X}, version {version}")
    if args.expect and version != args.expect:
        print(f"sis_version: {sis.name} is version {version}, expected {args.expect}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
