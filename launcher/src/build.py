#!/usr/bin/env python3
"""Build the launcher for the card: menu.c (with its headers here) -> MENU.KPH.  Needs clang, ld.lld, llvm-objcopy,
llvm-nm and llvm-readelf (LLVM). The build and link steps are those of pentax-kp-fw's mods/assets/kphb/build.py.

    python3 launcher/src/build.py [OUT]      # default: launcher/src/MENU.KPH; copy it to KPHB/MENU.KPH on the card
"""
import shutil
import struct
import subprocess
import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
KPHB_MAGIC = 0x4248504B
KPHB_API_VER = 2
MENU_SLOT = 0x48A00000


def tool(name):
    for d in ("/opt/homebrew/opt/llvm/bin", "/opt/homebrew/opt/lld/bin", "/usr/local/opt/llvm/bin", "/usr/local/opt/lld/bin"):
        if (Path(d) / name).exists():
            return str(Path(d) / name)
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"{name} not found (install LLVM and lld)")
    return found


CFLAGS_COMMON = [
    "--target=armv7a-none-eabi",
    "-mcpu=cortex-a9",
    "-mfpu=vfpv3-d16",
    "-mfloat-abi=soft",
    "-Os",
    "-ffreestanding",
    "-nostdlib",
    "-fno-builtin",
    "-fno-stack-protector",
    "-fno-asynchronous-unwind-tables",
    "-Wall",
    "-Wextra",
    f"-I{DIR}",
]


def run(cmd):
    r = subprocess.run([tool(cmd[0]), *cmd[1:]], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"command failed ({r.returncode}): {' '.join(cmd)}\n{r.stderr}")
    return r


def pack_kphb(raw_bin: bytes, load_addr: int, entry: int, bss_size: int = 0,
              flags: int = 0, stack_size: int = 65536, relocs: list[int] | None = None) -> bytes:
    """Header + image; with `relocs` the KPHB_FLAG_RELOC flag and, after the image, the count and the entries."""
    tail = b""
    if relocs is not None:
        flags |= KPHB_FLAG_RELOC
        tail = struct.pack(f"<{1 + len(relocs)}I", len(relocs), *relocs)
    hdr = struct.pack("<8I", KPHB_MAGIC, KPHB_API_VER, load_addr, len(raw_bin),
                      bss_size, entry, flags, stack_size)
    return hdr + raw_bin + tail


# Relocatable images (KPHB_FLAG_RELOC): the loader puts the image into a block of the firmware's memory pool, since
# the pool also hands out the fixed slots above (the KP's movie buffers overwrote MENU at 0x48A00000). It moves the
# image by a multiple of 64 KB, so only absolute words and MOVT high halves change; MOVW low halves stay. One entry
# per place: offset in the image | kind << 30.
KPHB_FLAG_RELOC = 1 << 1
REL_ABS32, REL_THM_MOVT, REL_ARM_MOVT = 0, 1, 2
REL_KIND = {"R_ARM_ABS32": REL_ABS32, "R_ARM_THM_MOVT_ABS": REL_THM_MOVT, "R_ARM_MOVT_ABS": REL_ARM_MOVT}
REL_SAME = {"R_ARM_THM_MOVW_ABS_NC", "R_ARM_MOVW_ABS_NC", "R_ARM_THM_CALL", "R_ARM_THM_JUMP24", "R_ARM_THM_JUMP19",
            "R_ARM_THM_JUMP11", "R_ARM_THM_JUMP8", "R_ARM_CALL", "R_ARM_JUMP24", "R_ARM_REL32", "R_ARM_PREL31",
            "R_ARM_THM_PC8", "R_ARM_THM_PC12", "R_ARM_THM_ALU_PREL_11_0", "R_ARM_V4BX", "R_ARM_NONE"}
VERIFY_SHIFT = 0x01230000   # the second link for the self-check: 64 KB multiple, carries into the MOVT halves


def relocate(img: bytearray, relocs: list[int], delta: int) -> None:
    """What the loader does (loader.c kphb_relocate): move the image by `delta` (a multiple of 0x10000)."""
    assert delta % 0x10000 == 0
    hi = (delta >> 16) & 0xFFFF
    for e in relocs:
        off, kind = e & 0x3FFFFFFF, e >> 30
        if kind == REL_ABS32:
            w = int.from_bytes(img[off:off + 4], "little")
            img[off:off + 4] = ((w + delta) & 0xFFFFFFFF).to_bytes(4, "little")
        elif kind == REL_THM_MOVT:
            h0, h1 = struct.unpack_from("<HH", img, off)
            imm = ((h0 & 0xF) << 12) | (((h0 >> 10) & 1) << 11) | (((h1 >> 12) & 7) << 8) | (h1 & 0xFF)
            imm = (imm + hi) & 0xFFFF
            h0 = (h0 & ~0x040F) | (imm >> 12) | (((imm >> 11) & 1) << 10)
            h1 = (h1 & ~0x70FF) | (((imm >> 8) & 7) << 12) | (imm & 0xFF)
            struct.pack_into("<HH", img, off, h0, h1)
        else:
            w = int.from_bytes(img[off:off + 4], "little")
            imm = (((w >> 16) & 0xF) << 12) | (w & 0xFFF)
            imm = (imm + hi) & 0xFFFF
            w = (w & ~0x000F0FFF) | ((imm >> 12) << 16) | (imm & 0xFFF)
            img[off:off + 4] = w.to_bytes(4, "little")


def link_relocs(elf: Path, base: int, size: int) -> list[int]:
    """Relocation entries for the loaded image of an ELF linked with --emit-relocs."""
    out = []
    for line in run(["llvm-readelf", "-r", "--wide", str(elf)]).stdout.splitlines():
        f = line.split()
        if len(f) < 3 or not f[2].startswith("R_ARM_"):
            continue
        va, kind = int(f[0], 16), f[2]
        if not base <= va < base + size:
            continue   # debug sections, .bss
        if kind in REL_SAME:
            continue
        if kind not in REL_KIND:
            raise RuntimeError(f"{elf.name}: relocation {kind} at {va:#x} cannot be moved by the loader")
        if va % 2 or va + 4 > base + size:   # loader.c load_kphb refuses such a table
            raise RuntimeError(f"{elf.name}: relocation {kind} at {va:#x} is odd or runs past the image")
        out.append((va - base) | REL_KIND[kind] << 30)
    return sorted(out)


def link_image(name: str, objs: list[Path], ld_script: str, base: int, extra=()) -> tuple[bytes, dict, list[int]]:
    """Link at `base` and check the relocation table: the image linked VERIFY_SHIFT higher must equal the image
    moved by the table. Returns (raw image, symbols, relocations)."""
    def link(at):
        ld = DIR / f"{name}.{at:08x}.ld"
        elf = DIR / f"{name}.{at:08x}.elf"
        raw = DIR / f"{name}.{at:08x}.raw"
        ld.write_text(ld_script.replace("@BASE@", f"0x{at:08x}"))
        try:
            run(["ld.lld", *extra, "--emit-relocs", "-T", str(ld), *map(str, objs), "-o", str(elf)])
            run(["llvm-objcopy", "-O", "binary", str(elf), str(raw)])
            syms = {}
            for line in run(["llvm-nm", str(elf)]).stdout.splitlines():
                parts = line.split()
                if len(parts) == 3:
                    syms[parts[2]] = int(parts[0], 16)
            img = raw.read_bytes()
            return img, syms, link_relocs(elf, at, len(img))
        finally:
            for p in (ld, elf, raw):
                p.unlink(missing_ok=True)
    img, syms, relocs = link(base)
    moved, _, _ = link(base + VERIFY_SHIFT)
    check = bytearray(img)
    relocate(check, relocs, VERIFY_SHIFT)
    if bytes(check) != moved:
        bad = next(i for i in range(len(moved)) if check[i] != moved[i])
        raise RuntimeError(f"{name}: relocation table misses the word at {base + bad:#x}")
    return img, syms, relocs


APP_LD = """ENTRY(app_main)
SECTIONS {
    . = @BASE@;
    .text : { *(.text.entry) *(.text*) }
    .rodata : ALIGN(4) { *(.rodata*) }
    .data : ALIGN(4) { *(.data*) }
    __bss_start = ALIGN(4);
    .bss : ALIGN(4) { *(.bss*) *(COMMON) }
    __bss_end = ALIGN(4);
    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) *(.note*) }
}
"""


def link_app(objs: list[Path], load_addr: int, flags: int, stack_size: int, out: Path, extra=()) -> None:
    """Link a relocatable .kphb app (Thumb entry app_main, linked at `load_addr`, a multiple of 64 KB)."""
    assert load_addr % 0x10000 == 0
    img, syms, relocs = link_image(out.stem, objs, APP_LD, load_addr, extra)
    entry = syms["app_main"] | 1  # Thumb entry
    bss_size = syms["__bss_end"] - syms["__bss_start"]
    out.write_bytes(pack_kphb(img, load_addr, entry, bss_size, flags, stack_size, relocs))
    print(f"built {out.name}: {out.stat().st_size} bytes (link=0x{load_addr:08x}, entry=0x{entry:08x}, "
          f"bss={bss_size}, relocs={len(relocs)})")


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DIR / "MENU.KPH"
    obj = DIR / "menu.o"
    run(["clang", *CFLAGS_COMMON, "-mthumb", "-c", str(DIR / "menu.c"), "-o", str(obj)])
    try:
        link_app([obj], MENU_SLOT, 0, 32768, out)
    finally:
        obj.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
