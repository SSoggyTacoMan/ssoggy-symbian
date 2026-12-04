"""Find and carve 7z archives embedded in an installer binary.

The Qt SDK 1.x offline installer is a Qt Installer Framework executable with its
component payloads (7z archives) appended. Every 7z archive starts with a 32-byte
signature header that records where its end header sits, so each archive's exact
length can be computed and carved out without running the GUI installer.

Usage:
  python -I carve7z.py <installer.exe>            # list archives + option strings
  python -I carve7z.py <installer.exe> <out_dir>  # also write each archive to out_dir
"""
import mmap
import os
import re
import struct
import sys
import zlib

SIG = b"7z\xbc\xaf\x27\x1c"


def find_archives(mm):
    size = len(mm)
    pos = mm.find(SIG)
    while pos != -1:
        if pos + 32 <= size:
            start_crc, = struct.unpack_from("<I", mm, pos + 8)
            hdr = mm[pos + 12:pos + 32]
            if zlib.crc32(hdr) & 0xFFFFFFFF == start_crc:
                next_off, next_size, _ = struct.unpack("<QQI", hdr)
                total = 32 + next_off + next_size
                if pos + total <= size and next_size > 0:
                    yield pos, total
                    pos = mm.find(SIG, pos + total)
                    continue
        pos = mm.find(SIG, pos + 1)


def option_strings(mm, limit=64 * 1024 * 1024):
    """Command-line-looking strings in the first `limit` bytes (the installer code)."""
    head = mm[:min(limit, len(mm))]
    found = set()
    for m in re.finditer(rb"--[a-z][a-z0-9-]{2,30}", head):
        found.add(m.group().decode())
    for m in re.finditer(rb"(?:-\x00-\x00)(?:[a-z0-9]\x00|-\x00){3,31}", head):
        found.add(m.group().decode("utf-16-le", "ignore"))
    return sorted(found)


def main():
    path = sys.argv[1]
    out_dir = sys.argv[2] if len(sys.argv) > 2 else None
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        print("file size: %d" % len(mm))
        print("option-like strings:", " ".join(option_strings(mm)))
        archives = list(find_archives(mm))
        print("embedded 7z archives: %d, total %.1f MB" % (len(archives), sum(t for _, t in archives) / 1e6))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        for i, (off, total) in enumerate(archives):
            print("  #%03d offset=%d size=%.2f MB" % (i, off, total / 1e6))
            if out_dir:
                with open(os.path.join(out_dir, "part%03d.7z" % i), "wb") as o:
                    o.write(mm[off:off + total])


if __name__ == "__main__":
    main()
