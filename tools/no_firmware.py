#!/usr/bin/env python3
"""No camera firmware in this repository, ever: looks for it in every version of every file, also inside zip, gz and xz files.

    python3 tools/no_firmware.py                      the whole history
    python3 tools/no_firmware.py --push               what a push would add (.githooks/pre-push)
    python3 tools/no_firmware.py --firmware main.bin  also compares with the real firmware, 32 bytes at a time: finds small pieces

Without the real firmware it goes by names and by what is in Ricoh's update files and in the programs in them; a small piece or an
encrypted file is not noticed. Once per clone:  git config core.hooksPath .githooks
"""
import bz2
import gzip
import hashlib
import io
import lzma
import re
import subprocess
import sys
import zipfile
from pathlib import Path

NAME = re.compile(r"(^|/)(fwdc[^/]*\.bin|main\.bin|subcpu\.bin|[^/]*\.(nand|dmp|adj|frm|pfm))$", re.I)
SOURCE = re.compile(rb"[A-Z][A-Za-z0-9]{4,50}\.cpp\0")        # the firmware names its source files in about 1000 places
MARKS = b"RICOH IMAGING COMPANY, LTD", b"FirmwareLoaderService_Update", b"OIOSMUON"
PACKED = (b"\x1f\x8b", gzip.decompress), (b"\xfd7zXZ", lzma.decompress), (b"BZh", bz2.decompress)
N = 32


def git(*a, **kw):
    return subprocess.run(["git", *a], capture_output=True, check=True, **kw).stdout


def inside(name, data, depth=0):
    """the file and, when it is packed, what is in it"""
    yield name, data
    if depth > 3:
        return
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for m in z.infolist():
                yield from inside(f"{name}/{m.filename}", z.read(m), depth + 1)
    for magic, unpack in PACKED:
        if data.startswith(magic):
            yield from inside(name + "/", unpack(data), depth + 1)


def telling(b):                                             # not filler, not a row of numbers that count up
    return len(set(b)) >= 12 and len({(y - x) & 255 for x, y in zip(b, b[1:])}) >= 8


def firmware_parts(path):
    fw = Path(path).read_bytes()
    parts = {c for i in range(0, len(fw) - N, N) if telling(c := fw[i:i + N])}
    return parts, {c[:8] for c in parts}


def why(name, data, known=None):
    if NAME.search(name):
        return "its name"
    if data[:8] == b"PENTAX K" and b"\0" in data[:32]:
        return "the head of an update file"
    if b"\0" in data:
        if len(set(SOURCE.findall(data))) >= 5:
            return "source file names of the firmware"
        if any(m in data for m in MARKS):
            return "a text of the firmware"
    if known:
        parts, heads = known
        for i in range(len(data) - N + 1):
            if data[i:i + 8] in heads and data[i:i + N] in parts:
                return f"bytes of the firmware at {i:#x}"


def pushed():
    """git's lines for a pre-push hook: local ref, local commit, remote ref, remote commit"""
    for line in sys.stdin:
        new = line.split()[1]
        if set(new) != {"0"}:
            yield new


def main(a):
    which = [*pushed(), "--not", "--remotes"] if "--push" in a else ["--all"]
    if which[0] == "--not":                                 # only branches are deleted
        return
    known = firmware_parts(a[a.index("--firmware") + 1]) if "--firmware" in a else None
    names = dict(x.partition(" ")[::2] for x in git("rev-list", "--objects", *which).decode("utf-8", "replace").splitlines())
    kinds = git("cat-file", "--batch-check=%(objecttype) %(objectname)", input="\n".join(names).encode()).decode().split("\n")
    seen, bad = set(), 0
    for h in (x.split()[1] for x in kinds if x.startswith("blob ")):
        for name, data in inside(names[h], git("cat-file", "blob", h)):
            key = name.rsplit("/", 1)[-1], hashlib.sha1(data).digest()
            if key in seen:
                continue
            seen.add(key)
            if reason := why(name, data, known):
                bad += 1
                print(f"FIRMWARE? {name} (blob {h[:10]}): {reason}")
    print(f"{len(seen)} files looked at, {bad} with camera firmware")
    if bad:
        raise SystemExit("Nothing of this may be published. Take it out of the commits themselves: deleting it in a later commit is not enough.")


if __name__ == "__main__":
    main(sys.argv[1:])
