#!/usr/bin/env python3
"""Put the faster pixel loops (fastpix.c) into an AGENT.KPH.  Needs clang, ld.lld, llvm-objcopy and llvm-nm (LLVM).

    python3 agent-fast/build.py [IN] [OUT]     IN: the agent without them (default agent-fast/AGENT-base.KPH)
                                               OUT: default agent-fast/AGENT.KPH; it goes into web/kp-card.zip

The agent itself stays as it is. The new code goes behind its memory, and nine places in it are changed (the last four: unit.h, experimental):
the first instructions of the LUT loop and of the grain loop (jumps to the new ones), one call per picture, and the two calls
that read the grain settings (the table size is read there too).
Works with exactly one build of the agent (AGENT_SHA256); for another one the addresses below have to be found again.
"""
import hashlib
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

DIR = Path(__file__).resolve().parent
AGENT_SHA256 = "0b7b1b425d741eeb0a092779424f46c6a05d79a1fb75e9acf2ad22fbff8a2fd3"
BASE = 0x48D00000
LUT_LOOP, GRAIN_LOOP, BEGIN_CALL, CACHE_SYNC = 0x48D02038, 0x48D02294, 0x48D01E64, 0x48D01FEE
GRAIN_LOAD, LOAD_BOOT, LOAD_COMMAND = 0x48D03072, 0x48D09E66, 0x48D00370
LUT_LOAD, LUT_CALLS = 0x48D02F0E, (0x48D0035C, 0x48D0101C, 0x48D0A4CA)     # the three places that load a LUT
RPC, RPC_CALL = 0x48D02508, 0x48D00816                                     # a step of the main loop
PCT, BUSY, CALLS, EVENTS = 0x48D0D60C, 0x48D0D7C4, 0x48D0D7C0, 0x48D0D640
API, LUT_TABLE, GRAIN_ENV = 0x48D0D7E0, 0x48D0D7E4, 0x48D102F0
OLD = {LUT_LOOP: "f04f2de92cd04de2", GRAIN_LOOP: "2de9f04f83b08046", BEGIN_CALL: "00f0c3f8",
       LOAD_BOOT: "f9f704f9", LOAD_COMMAND: "02f07ffe",
       LUT_CALLS[0]: "02f0d7fd", LUT_CALLS[1]: "01f077ff", LUT_CALLS[2]: "f8f720fd", RPC_CALL: "01f077fe"}
OLD_SYNC = bytes.fromhex("11b3")   # first instruction at CACHE_SYNC (check.py)
CFLAGS = ["--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mfpu=none", "-mfloat-abi=soft", "-marm", "-O2", "-fpie",
          "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-fno-asynchronous-unwind-tables",
          "-mno-unaligned-access", "-Wall", "-Wextra", "-Werror"]
LD = """SECTIONS {
    . = @AT@;
    .text : { *(.text*) *(.rodata*) }
    . = ALIGN(32);
    __end = .;
    .bss (NOLOAD) : { *(.bss*) *(COMMON) }
    __bss_end = .;
    .data : { *(.data*) }
    /DISCARD/ : { *(.ARM.*) *(.comment*) *(.note*) }
    ASSERT(!DEFINED(_GLOBAL_OFFSET_TABLE_), "the code must not need a GOT")
    ASSERT(SIZEOF(.data) == 0, "no .data: it is not in the file, and pointers in it would need relocations")
}
"""


def tool(name):
    for d in ("/opt/homebrew/opt/llvm/bin", "/opt/homebrew/opt/lld/bin", "/usr/local/opt/llvm/bin", "/usr/local/opt/lld/bin"):
        if (Path(d) / name).exists():
            return str(Path(d) / name)
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"{name} not found (install LLVM and lld)")
    return found


def run(cmd):
    r = subprocess.run([tool(cmd[0]), *map(str, cmd[1:])], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"command failed: {' '.join(map(str, cmd))}\n{r.stderr}")
    return r.stdout


def compile_at(at):
    """-> (code linked at `at`, padded to its bss; symbols)"""
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        run(["clang", *CFLAGS, "-c", DIR / "fastpix.c", "-o", t / "f.o"])
        (t / "f.ld").write_text(LD.replace("@AT@", hex(at)))
        run(["ld.lld", "-T", t / "f.ld", f"--defsym=agent_lut={LUT_TABLE:#x}", f"--defsym=agent_env={GRAIN_ENV:#x}",
             f"--defsym=agent_api={API:#x}", f"--defsym=agent_grain_load={GRAIN_LOAD | 1:#x}", f"--defsym=agent_cache_sync={CACHE_SYNC | 1:#x}",
             f"--defsym=agent_lut_load={LUT_LOAD | 1:#x}", f"--defsym=agent_rpc={RPC | 1:#x}", f"--defsym=agent_pct={PCT:#x}",
             f"--defsym=agent_busy={BUSY:#x}", f"--defsym=agent_calls={CALLS:#x}", f"--defsym=agent_events={EVENTS:#x}", t / "f.o", "-o", t / "f.elf"])
        run(["llvm-objcopy", "-O", "binary", "-j", ".text", t / "f.elf", t / "f.bin"])
        code = (t / "f.bin").read_bytes()
        syms = {}
        for line in run(["llvm-nm", t / "f.elf"]).splitlines():
            f = line.split()
            if len(f) == 3:
                syms[f[2]] = int(f[0], 16)
    return code.ljust(syms["__end"] - at, b"\0"), syms


def arm_b(at, to):
    return struct.pack("<I", 0xEA000000 | ((to - at - 8) >> 2) & 0xFFFFFF)


def thumb_blx(at, to):
    off = to - ((at + 4) & ~3)
    assert off % 4 == 0 and abs(off) < 1 << 24
    s, i1, i2 = (off >> 24) & 1, (off >> 23) & 1, (off >> 22) & 1
    j1, j2 = 1 - (i1 ^ s), 1 - (i2 ^ s)
    return struct.pack("<HH", 0xF000 | s << 10 | (off >> 12) & 0x3FF, 0xC000 | j1 << 13 | j2 << 11 | (off >> 1) & 0x7FE)


def patch(agent):
    if hashlib.sha256(agent).hexdigest() != AGENT_SHA256:
        raise SystemExit("this is not the AGENT.KPH these addresses belong to (AGENT_SHA256)")
    hdr = list(struct.unpack_from("<8I", agent))
    size, bss = hdr[3], hdr[4]
    img, relocs = bytearray(agent[32:32 + size]), agent[32 + size:]
    at = (BASE + size + bss + 31) & ~31
    code, syms = compile_at(at)

    def put(addr, new):
        o = addr - BASE
        old = bytes.fromhex(OLD[addr])
        assert img[o:o + len(old)] == old, f"unexpected code at {addr:#x}"
        img[o:o + len(new)] = new

    put(LUT_LOOP, arm_b(LUT_LOOP, syms["fast_lut"]))
    # called in Thumb state: bx pc; nop -> ARM state at + 4
    put(GRAIN_LOOP, bytes.fromhex("784700bf") + arm_b(GRAIN_LOOP + 4, syms["fast_grain"]))
    put(BEGIN_CALL, thumb_blx(BEGIN_CALL, syms["fast_begin"]))
    for call in (LOAD_BOOT, LOAD_COMMAND):
        put(call, thumb_blx(call, syms["fast_settings"]))
    for call in LUT_CALLS:
        put(call, thumb_blx(call, syms["fast_load"]))
    put(RPC_CALL, thumb_blx(RPC_CALL, syms["fast_tick"]))
    img = img.ljust(at - BASE, b"\0") + code        # the old bss becomes zeros in the file
    hdr[3], hdr[4] = len(img), syms["__bss_end"] - syms["__end"]
    return struct.pack("<8I", *hdr) + img + relocs, syms


def main():
    a = sys.argv[1:]
    if any(x.startswith("-") for x in a) or len(a) > 2:
        raise SystemExit(__doc__)
    src = Path(a[0]) if a else DIR / "AGENT-base.KPH"
    out = Path(a[1]) if len(a) > 1 else DIR / "AGENT.KPH"
    new, syms = patch(src.read_bytes())
    out.write_bytes(new)
    print(f"Wrote {out}: {len(new)} B, {struct.unpack_from('<I', new, 16)[0]} B bss")


if __name__ == "__main__":
    main()
