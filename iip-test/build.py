#!/usr/bin/env python3
"""Build IIPTEST.KPH from iiptest.c.  Needs LLVM like launcher/src/build.py, whose build steps it uses.

    python3 iip-test/build.py [OUT]      # default: iip-test/IIPTEST.KPH
"""
import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR.parent / "launcher" / "src"))
import build as kphb  # noqa: E402

LINK = 0x4A200000   # link address only: the loader puts the app where there is room


def main():
    out = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DIR / "IIPTEST.KPH"
    kphb.DIR = out.parent   # for the linker's temporary files
    obj = out.with_suffix(".o")
    kphb.run(["clang", *kphb.CFLAGS_COMMON, "-Werror", "-O2", "-mthumb", "-mno-unaligned-access", "-c", str(DIR / "iiptest.c"), "-o", str(obj)])
    try:
        kphb.link_app([obj], LINK, 0, 16384, out)
    finally:
        obj.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
