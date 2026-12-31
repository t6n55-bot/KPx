#!/usr/bin/env python3
"""Run the agent's old pixel loops and the new ones on the same pictures in an ARM emulator, with each of the three table
sizes. precise: the LUT must match the old loop byte for byte. balanced, fast: the same calculation in numpy, with colours rounded
to the middle of their cell. Grain: luma 1 apart at most. Also: the setting file, and changing the size between pictures.
And the look set "custom": the tone table of a look moved to another preset, against tools/kpfilms.py.
Needs: pip install unicorn numpy

    python3 agent-fast/check.py [PART ...] [Pnn.LUT ...]     also with these LUTs (from tools/build_looks.py)

PART: none, balanced, fast, precise (the LUT loop without memory for a table, and with each size), custom (the moved tone
tables), other (all the rest).
Without one all run, side by side.
"""
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
from unicorn import (UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MODE_ARM,
                     Uc)
from unicorn.arm_const import *

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build

RET, PIX, STACK, TILE, HEAP = 0x10000000, 0x60000000, 0x50000000, 0x51000000, 0x70000000
STRIDE = 6144
SIZES = {"balanced": (0, 1 << 22, (1, 2)), "fast": (1, 1 << 20, (1, 4)), "precise": (2, 1 << 24, (1, 1))}   # want_size, colours, cell


class Agent:
    def __init__(self, kph, delta=0):
        """delta: moved in memory like the loader does it (relocation entries)"""
        h = struct.unpack_from("<8I", kph)
        img = bytearray(kph[32:32 + h[3]])
        tail = kph[32 + h[3]:]
        for e in struct.unpack_from(f"<{struct.unpack_from('<I', tail)[0]}I", tail, 4):
            off, kind = e & 0x3FFFFFFF, e >> 30
            w = struct.unpack_from("<I", img, off)[0]
            if kind == 0:
                w = (w + delta) & 0xFFFFFFFF
            elif kind == 1:
                h0, h1 = w & 0xFFFF, w >> 16
                v = ((h0 & 15) << 12 | (h0 >> 10 & 1) << 11 | (h1 >> 12 & 7) << 8 | h1 & 255) + (delta >> 16) & 0xFFFF
                w = (h0 & ~0x40F) | v >> 12 | (v >> 11 & 1) << 10 | ((h1 & ~0x70FF) | (v >> 8 & 7) << 12 | v & 255) << 16
            else:
                v = ((w >> 16 & 15) << 12 | w & 0xFFF) + (delta >> 16) & 0xFFFF
                w = (w & ~0xF0FFF) | (v >> 12) << 16 | v & 0xFFF
            struct.pack_into("<I", img, off, w)
        self.d = delta
        u = self.u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A9)
        u.mem_map(build.BASE + delta, (h[3] + h[4] + 0x10000) & ~0xFFF)
        u.mem_write(build.BASE + delta, bytes(img))
        if delta:
            def aligned(_u, _kind, at, size, *_):      # the new loops must not rely on unaligned accesses
                assert at % size == 0, f"unaligned access: {at:#x}, {size} B"
            u.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, aligned, None, PIX, PIX + 0x3FFFFFF)
            u.hook_add(UC_HOOK_MEM_READ, aligned, None, TILE, TILE + 0x1FFFF)
        for a, n in ((RET, 0x1000), (STACK, 0x10000), (TILE, 0x20000), (PIX, 0x4000000)):
            u.mem_map(a, n)
        self.n = 0

    def call(self, addr, *args, count=False):
        u = self.u
        sp = STACK + 0x8000
        for i, a in enumerate(args[4:]):
            u.mem_write(sp + 4 * i, struct.pack("<I", a & 0xFFFFFFFF))
        u.reg_write(UC_ARM_REG_SP, sp)
        u.reg_write(UC_ARM_REG_LR, RET)
        keep = [0x11111111 * i for i in range(4, 12)]
        regs = [UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11]
        for r, v in zip(regs, keep):
            u.reg_write(r, v & 0xFFFFFFFF)
        for r, a in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            u.reg_write(r, a & 0xFFFFFFFF)
        self.n, hook = 0, None
        if count:
            def f(*_):
                self.n += 1
            hook = u.hook_add(UC_HOOK_CODE, f)
            u.ctl_flush_tb()      # code translated before has no counter in it
        u.emu_start(addr + self.d, RET)
        if hook:
            u.hook_del(hook)
        assert u.reg_read(UC_ARM_REG_SP) == sp and [u.reg_read(r) for r in regs] == [k & 0xFFFFFFFF for k in keep]
        return self.n

    def grain_tables(self):
        """the agent's own code: strength tables, then the noise tile as in its grain set-up"""
        env = build.GRAIN_ENV
        self.call(0x48D033CC | 1, env + self.d, 1)
        self.call(0x48D033CC | 1, env + 512 + self.d, 3)
        u = self.u
        u.reg_write(UC_ARM_REG_R0, 123456)
        u.reg_write(UC_ARM_REG_R11, TILE)
        u.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        u.emu_start(0x48D03124 + self.d | 1, 0x48D031FE + self.d)


def picture(kind, h, w, rng):
    if kind == "random":
        return rng.integers(0, 256, (h, w, 3), np.uint8)
    y, x = np.mgrid[0:h, 0:w].astype(float)
    t = kind == "noisy"
    f = [128 + 120 * np.sin(x / 700 + y / 90), 128 + 60 * np.sin(x / 1100 + 1) + y / 9, 128 + 70 * np.cos(x / 900 - y / 60)]
    return np.stack([np.clip(np.round(p + rng.normal(0, (6 if t else 1.2) / (1 if i == 0 else 2), p.shape)), 0, 255)
                     for i, p in enumerate(f)], 2).astype(np.uint8)


def planes(img, swap):
    h, w = img.shape[:2]
    yp = np.full((h, STRIDE), 0xA5, np.uint8)
    cp = yp.copy()
    yp[:, :w] = img[..., 0]
    cp[:, 0:w:2], cp[:, 1:w:2] = (img[:, ::2, 2], img[:, ::2, 1]) if swap else (img[:, ::2, 1], img[:, ::2, 2])
    return yp, cp


def reference(yp, cp, w, lut, swap, cell):
    """The LUT pass in numpy. cell: size of the table's cells in y and in cb, cr; colours are rounded to their middle"""
    y, c = yp[:, :w].astype(int), cp[:, :w].astype(int)
    m = y[:, ::2] + y[:, 1::2] + 1 >> 1
    b, r = (c[:, 1::2], c[:, ::2]) if swap else (c[:, ::2], c[:, 1::2])
    q = [v // n * n + n // 2 for v, n in zip((m, b, r), (cell[0], cell[1], cell[1]))]
    f = np.stack([(q[0] & 15) * 2, q[1] & 31, q[2] & 31])
    order = np.argsort(-f, 0, kind="stable")
    f = np.take_along_axis(f, order, 0)
    at = (q[0] >> 4) * 81 + (q[1] >> 5) * 9 + (q[2] >> 5)
    v = lut.reshape(-1, 3)
    d = (32 - f[0])[..., None] * v[at]
    for k in range(3):
        at = at + np.array([81, 9, 1])[order[k]]
        d = d + (f[k] - (f[k + 1] if k < 2 else 0))[..., None] * v[at]
    d = d + 32 >> 6
    yp, cp = yp.copy(), cp.copy()
    yp[:, :w] = np.clip(y + np.repeat(d[..., 0], 2, 1), 0, 255)
    cb, cr = np.clip(b + d[..., 1], 0, 255), np.clip(r + d[..., 2], 0, 255)
    cp[:, :w:2], cp[:, 1:w:2] = (cr, cb) if swap else (cb, cr)
    return yp.tobytes(), cp.tobytes()


def near(want, got):
    """no byte more than 1 apart"""
    a, b = (np.frombuffer(x, np.uint8).astype(int) for x in (want, got))
    return abs(a - b).max() <= 1


PARTS = ("none", *SIZES, "custom", "other")


TONE_MOVED, RW_WINDOW, TONE_TABLE = 0x48D0B79E, 0x48D0344C, 0xC0B90CAC    # the table as the agent writes it


def custom():
    """tone_table_moved in the agent: the look of preset A for preset B, at full strength and blended"""
    sys.path.insert(0, str(build.DIR.parent / "tools"))
    from kpfilms import N, tone_table
    a = Agent(build.patch((build.DIR / "AGENT-base.KPH").read_bytes())[0], 0x01230000)
    u, rng = a.u, np.random.default_rng(2)
    k = np.arange(256)
    # curves like the camera's, and awkward ones: flat ends, steps back, jumps
    curves = [np.clip(np.round(16383 * (k / 255) ** g * (1 + s * np.sin(k / 40.6))), 0, 16383).astype(int)
              for g, s in ((0.45, 0), (0.5, 0.05), (0.4, -0.06), (0.6, 0.02), (0.5, 0.1), (0.35, 0), (0.7, -0.1), (0.55, 0.08))]
    curves += [np.minimum(16383, k * 90), np.maximum(0, k * 70 - 3000), np.where(k < 128, 300, 15000), rng.integers(0, 16384, 256)]
    looks = [16383 / (1 + np.exp(-(k - 90) / 25)), 16383 * (k / 255) ** 0.4, np.minimum(16383, 900 + k * 80.0), np.zeros(256)]
    stock = np.array(tone_table(list(16383 * (k / 255) ** 0.5), list(curves[0]))[0])
    u.mem_map(0xC0B90000, 0x9000)
    u.mem_map(0x40982000, 0x1000)
    u.mem_write(0x40982A88, b"\x1e\xff\x2f\xe1")             # cache routines (ARM bx lr)
    u.mem_write(0x40982AEC, b"\x1e\xff\x2f\xe1")
    u.hook_add(UC_HOOK_INTR, lambda *_: None)
    u.mem_write(RW_WINDOW + a.d, b"\x70\x47")
    u.mem_write(build.API + a.d, struct.pack("<I", STACK))
    words = {8: 0x200, 9: 0x210, 10: 0x220, 13: 0x230}         # api: open, close, read, size
    for n, at in words.items():
        u.mem_write(STACK + 4 * n, struct.pack("<I", STACK + at + 1))
        u.mem_write(STACK + at, b"\x70\x47")
    files, handles = {"C:\\KPHB\\FILMS\\STOCK.TN": stock.astype("<u2").tobytes(),
                      "C:\\KPHB\\FILMS\\CURVES.BIN": np.array(curves).astype("<u2").tobytes()}, {}

    def api(u, at, *_):
        r0, r1, r2 = (u.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        n, ret = {STACK + v: n for n, v in words.items()}.get(at), 1
        if n == 8:
            name = bytes(u.mem_read(r0, 64)).split(b"\0")[0].decode()
            ret = int(name in files)
            if ret:
                h = next(i for i in range(1, 9) if i not in handles)
                handles[h] = [files[name], 0]
                u.mem_write(r2, struct.pack("<I", h))
        elif n == 13:
            u.mem_write(r1, struct.pack("<I", len(handles[r0][0])))
        elif n == 10:
            data, pos = handles[r0]
            assert pos + r2 <= len(data), "read past the end of a file"
            u.mem_write(r1, data[pos:pos + r2])
            handles[r0][1] += r2
        elif n == 9:
            del handles[r0]
        u.reg_write(UC_ARM_REG_R0, ret)
    u.hook_add(UC_HOOK_CODE, api, None, STACK + 0x200, STACK + 0x231)
    name = STACK + 0x300
    u.mem_write(name, b"C:\\KPHB\\X\\P01.TN\0")

    def move(src, dst, pct):
        a.call(TONE_MOVED | 1, name, src, dst, pct)
        assert not handles, "a file stays open"
        return struct.unpack("<i", struct.pack("<I", u.reg_read(UC_ARM_REG_R0)))[0], np.frombuffer(bytes(u.mem_read(TONE_TABLE, 2 * N)), "<u2").astype(int)

    print("look set custom: tone tables for another preset")
    worst, runs = 0, 0
    for li, W in enumerate(looks):
        for src in range(12):
            table = np.array(tone_table(list(W), list(curves[src]))[0])
            files["C:\\KPHB\\X\\P01.TN"] = table.astype("<u2").tobytes()
            for dst in {(src + 1 + li) % 12, (src + 7) % 12} - {src}:
                # what a build for dst gives, from the values the source table holds
                got_w = table[np.minimum(np.maximum.accumulate(curves[src]), N - 1)]
                want = np.array(tone_table([float(v) for v in got_w], list(curves[dst]))[0])
                rc, got = move(src, dst, 100)
                assert rc == 0
                worst = max(worst, abs(got - want).max())
                assert abs(got - want).max() <= 1, (li, src, dst, abs(got - want).max())
                runs += 1
                if runs % 8 == 0:
                    rc, got = move(src, dst, 40)
                    assert rc == 0 and abs(got - (stock + (want - stock) * 0.4)).max() <= 2, (li, src, dst)
    for gone in list(files):                                   # any file missing, or too short: an error, nothing open
        keep = files.pop(gone)
        assert move(0, 1, 40)[0] == -1, gone
        files[gone] = keep[:-2]
        if "STOCK" not in gone:
            assert move(0, 1, 40)[0] == -1, gone
        files[gone] = keep
    print(f"  {runs} tables, {worst} of 16383 apart at most; blended with the camera's own; missing files are refused")


def main(parts, files):
    if "custom" in parts:
        custom()
        parts = parts - {"custom"}
        if not parts:
            return
    old_kph = (build.DIR / "AGENT-base.KPH").read_bytes()
    new_kph, syms = build.patch(old_kph)
    rng = np.random.default_rng(1)
    old, new = Agent(old_kph), Agent(new_kph, 0x01230000)      # the new one at another address, as on the camera
    old.grain_tables()
    new.grain_tables()
    env = bytes(old.u.mem_read(build.GRAIN_ENV, 1024))
    assert env == bytes(new.u.mem_read(build.GRAIN_ENV + new.d, 1024)) and any(env)
    assert old.u.mem_read(TILE, 0x20000) == new.u.mem_read(TILE, 0x20000)
    # the agent's cache routine: firmware calls that do not exist here -> return at once
    for a in (old, new):
        a.u.mem_write(build.CACHE_SYNC + a.d, b"\x70\x47")
    # api->alloc: hands out HEAP (Thumb: ldr r0, [pc]; bx lr; .word HEAP), or nothing in the run without memory
    new.u.mem_map(HEAP, 0x4000000)
    new.u.mem_write(STACK, struct.pack("<7I", *[0] * 6, STACK + 0x41))
    new.u.mem_write(build.API + new.d, struct.pack("<I", STACK))

    old.u.mem_write(STACK, struct.pack("<7I", *[0] * 6, STACK + 0x41))
    # api->free (word 7), and a count of what is taken: one table at a time, of the right size
    new.u.mem_write(STACK + 28, struct.pack("<I", STACK + 0x51))
    new.u.mem_write(STACK + 0x50, b"\x70\x47")
    new.u.mem_write(STACK + 12, struct.pack("<I", STACK + 0x61))
    new.u.mem_write(STACK + 0x60, b"\x05\x20\x70\x47")          # api->ticks_ms: 5
    taken, log = [], []

    def memory(u, at, *_):
        r0 = u.reg_read(UC_ARM_REG_R0)
        if at == STACK + 0x40:
            log.append(r0)
            if bytes(u.mem_read(STACK + 0x40, 1)) == b"\x00" and u.mem_read(STACK + 0x41, 1) == b"\x48":
                assert not taken, "a second table without giving the first one back"
                taken.append(r0)
        elif at == STACK + 0x50:
            assert taken and r0 == HEAP, "gave back what it does not have"
            taken.pop()
    new.u.hook_add(UC_HOOK_CODE, memory, None, STACK + 0x40, STACK + 0x51)

    def choose(size):
        new.u.mem_write(syms["want_size"] + new.d, struct.pack("<I", SIZES[size][0]))

    old.u.mem_write(build.API, struct.pack("<I", STACK))
    code = {"heap": b"\x00\x48\x70\x47" + struct.pack("<I", HEAP), "none": b"\x00\x20\x70\x47"}
    c_at = PIX + 0x2000000

    def set_lut(a, lut, swap):
        v = (lut + 128).reshape(-1, 3).astype(np.uint32)
        tab = np.stack([v[:, 0] | v[:, 1] << 16, v[:, 2]], 1).astype("<u4").tobytes()
        a.u.mem_write(build.LUT_TABLE + a.d, tab + struct.pack("<I", swap))

    def load(a, yp, cp):
        a.u.mem_write(PIX, yp.tobytes())
        a.u.mem_write(c_at, cp.tobytes())

    def result(a, n):
        return bytes(a.u.mem_read(PIX, n)), bytes(a.u.mem_read(c_at, n))

    iy, ib, ir = np.mgrid[0:17, 0:9, 0:9]
    film = np.stack([40 * np.sin(iy / 3) + 9 * np.cos(ib), 30 * np.sin(ib / 2 + iy / 5), 35 * np.cos(ir / 2 - iy / 6)], 3)
    luts = {"film-like": np.round(film).astype(int), "extreme": rng.integers(-128, 128, (17, 9, 9, 3)),
            "neutral": np.zeros((17, 9, 9, 3), int)}
    cases = [("smooth", 24, 6016), ("noisy", 24, 6016), ("random", 16, 6016), ("random", 9, 5890), ("smooth", 5, 34), ("random", 3, 2)]
    pics = [(k, picture(k, h, w, rng)) for k, h, w in cases]
    for f in files:
        luts[f] = np.frombuffer(Path(f).read_bytes(), np.int8, 17 * 9 * 9 * 3, 16).reshape(17, 9, 9, 3).astype(int)

    if parts != {"other"}:
        print("LUT loop")
    for mem in ("none", "heap"):
        new.u.mem_write(STACK + 0x40, code[mem])
        new.u.ctl_flush_tb()
        for size, (_, n_colours, cell) in SIZES.items():
            if (mem if mem == "none" else size) not in parts:
                continue
            choose(size)
            log.clear()
            for lname, lut in luts.items():
                for swap in (0, 1):
                    set_lut(old, lut, swap)
                    set_lut(new, lut, swap)
                    for name, img in pics:
                        h, w = img.shape[:2]
                        yp, cp = planes(img, swap)
                        load(old, yp, cp)
                        old.call(build.LUT_LOOP, PIX, c_at, w, h, STRIDE, STRIDE, swap)
                        load(new, yp, cp)
                        new.call(syms["fast_begin"], PIX, yp.size)
                        new.call(build.LUT_LOOP, PIX, c_at, w, h, STRIDE, STRIDE, swap)
                        want = result(old, yp.size)
                        if lname != "extreme":     # there the agent's 16-bit sums are not those of numpy
                            assert want == reference(yp, cp, w, lut, swap, (1, 1)), f"numpy differs: {lname} {name}"
                        if size != "precise" and mem == "heap":
                            if lname == "extreme":
                                continue
                            want = reference(yp, cp, w, lut, swap, cell)
                        assert want == result(new, yp.size), f"LUT differs: {size} {lname} {name} swap {swap} memory {mem}"
                        assert lname == "neutral" or want[0] != yp.tobytes()
            assert set(log) == {n_colours * 4} and (mem == "none" or len(log) == 1), (size, log[:5])
            print(f"  {size}, {f'a table of {n_colours * 4 >> 20} MB' if mem == 'heap' else 'no memory for the table'}: as it should be, "
                  f"{len(luts)} LUTs, 2 orders, {len(pics)} pictures")
    if "other" not in parts:
        return
    print("changing the size between pictures")
    h, w = pics[1][1].shape[:2]
    yp, cp = planes(pics[1][1], 0)
    set_lut(new, luts["film-like"], 0)
    seen = {}
    for size in ("fast", "precise", "balanced", "precise", "fast", "balanced", "fast"):
        choose(size)
        for _ in range(2):                         # new colours, then known ones
            load(new, yp, cp)
            new.call(syms["fast_begin"], PIX, yp.size)
            new.call(build.LUT_LOOP, PIX, c_at, w, h, STRIDE, STRIDE, 0)
            got = result(new, yp.size)
            assert got == reference(yp, cp, w, luts["film-like"], 0, SIZES[size][2]), size
            assert seen.setdefault(size, got) == got and taken == [SIZES[size][1] * 4]
    assert len(set(seen.values())) == 3
    # a change that arrives while a picture is graded waits for the next one
    load(new, yp, cp)
    new.call(syms["fast_begin"], PIX, yp.size)
    choose("precise")
    new.call(build.LUT_LOOP, PIX, c_at, w, h, STRIDE, STRIDE, 0)
    assert result(new, yp.size) == seen["fast"]
    print("  as it should be; one table at a time, the old one is given back")
    # instructions: one row whose colours are new / known
    set_lut(old, luts["film-like"], 0)
    yp, cp = planes(pics[1][1][:1], 0)
    load(old, yp, cp)
    print(f"  instructions/pixel: old {old.call(build.LUT_LOOP, PIX, c_at, 6016, 1, STRIDE, STRIDE, 0, count=True) / 6016:.1f}")
    for size in SIZES:
        choose(size)
        set_lut(new, luts["neutral"], 0)
        new.call(syms["fast_begin"], PIX, STRIDE)
        set_lut(new, luts["film-like"], 0)
        n = []
        for _ in range(2):
            load(new, yp, cp)
            new.call(syms["fast_begin"], PIX, STRIDE)
            n.append(new.call(build.LUT_LOOP, PIX, c_at, 6016, 1, STRIDE, STRIDE, 0, count=True) / 6016)
        print(f"  {size}: colours not seen yet {n[0]:.1f}, seen {n[1]:.1f}")

    print("grain loop")
    for k in (0, 1):
        for name, img in pics:
            h, w = min(img.shape[0], 24), img.shape[1]
            yp, _ = planes(img[:h], 0)
            for a in (old, new):
                a.u.mem_write(PIX, yp.tobytes())
                for row in range(h):     # rows across the 256-row tiles
                    a.call(build.GRAIN_LOOP | 1, PIX + row * STRIDE, w, row * 97, TILE + 0x10000 * k,
                           build.GRAIN_ENV + a.d + 512 * k, 0xDEADBEEF)
            want = bytes(old.u.mem_read(PIX, yp.size))
            assert near(want, bytes(new.u.mem_read(PIX, yp.size))) and want != yp.tobytes(), f"grain differs: {k} {name}"
    n = [a.call(build.GRAIN_LOOP | 1, PIX, 6016, 0, TILE, build.GRAIN_ENV + a.d, 1, count=True) / 6016 for a in (old, new)]
    print(f"  1 apart at most: 2 strengths, {len(pics)} pictures; instructions/pixel: old {n[0]:.1f}, new {n[1]:.1f}")

    print("the agent's own function for a still, with both loops in it")
    img = pics[1][1]
    h, w = img.shape[0] - 3, img.shape[1]       # 21 rows, and 3 behind them that must stay as they are
    yp, cp = planes(img, 0)
    steps = []
    for a in (old, new):
        u, w4 = a.u, lambda at, v, a=a: a.u.mem_write(at, struct.pack("<I", v))
        u.mem_write(build.CACHE_SYNC + a.d, build.OLD_SYNC)      # its real code again; the firmware below it is stubs
        u.ctl_flush_tb()
        u.mem_map(0x40982000, 0x1000)
        u.mem_write(0x40982A88, b"\x1e\xff\x2f\xe1")             # cache clean (ARM bx lr)
        u.mem_write(0x40982AEC, b"\x1e\xff\x2f\xe1")
        u.mem_map(0x41084000, 0x1000)
        u.mem_write(0x410848F6, b"\x02")                         # Custom Image 2
        u.mem_map(0xF8102000, 0x1000)
        u.hook_add(UC_HOOK_INTR, lambda *_: None)
        u.mem_write(STACK + 0x40, code["heap"])
        u.mem_write(STACK + 0x60, b"\x05\x20\x70\x47")          # api->ticks_ms: 5
        w4(STACK + 12, STACK + 0x61)
        d = a.d
        for at, v in ((0x48D0D600, 1), (0x48D0D7C8, 1), (0x48D0D7CC, STACK), (0x48D0D7D0, TILE), (0x48D10708, 1)):
            w4(at + d, v)
        w4(STACK, 1)
        job, arg, req = STACK + 0x100, STACK + 0x140, STACK + 0x180
        u.mem_write(job, struct.pack("<4I3H", 0, PIX, c_at, 0, w, h, STRIDE))
        u.mem_write(arg + 0x10, b"\x01")
        steps.append((job, arg, req))

    def still(a, grain, picture):
        a.u.mem_write(0x48D0D7D4 + a.d, bytes([grain] * 12))
        a.u.mem_write(0x48D106F0 + a.d, struct.pack("<I", max(grain - 1, 0)))   # pictures with grain so far: part of the seed
        load(a, *picture)
        a.call(0x48D01D20 | 1, *steps[0])
        return result(a, yp.size)
    for size, (_, _, cell) in SIZES.items():
        choose(size)
        set_lut(new, luts["film-like"], 0)
        # the old agent, given what this table makes of the picture
        yl, cl = (np.frombuffer(p, np.uint8).reshape(h, STRIDE) for p in reference(yp[:h], cp[:h], w, luts["film-like"], 0, cell))
        set_lut(old, luts["neutral"], 0)
        out = {g: (still(old, g, (np.vstack([yl, yp[h:]]), np.vstack([cl, cp[h:]]))), still(new, g, (yp, cp))) for g in range(5)}
        for g, (x, y) in out.items():
            assert (near(x[0], y[0]) if g else x[0] == y[0]) and x[1] == y[1] != cp.tobytes(), f"still differs: {size}, grain {g}"
        assert len({v[1][0] for v in out.values()}) == 5
        if size == "precise":
            set_lut(old, luts["film-like"], 0)
            assert still(old, 0, (yp, cp)) == out[0][1], "precise is not the old picture"
        print(f"  {size}: as it should be, with grain off, weak small, weak large, strong small, strong large")

    print("the setting file")
    u, files, opened = new.u, {}, []
    words = {8: 0x200, 9: 0x210, 10: 0x220, 13: 0x230}         # api: open, close, read, size
    for k, at in words.items():
        u.mem_write(STACK + 4 * k, struct.pack("<I", STACK + at + 1))
        u.mem_write(STACK + at, b"\x70\x47")

    def api(u, at, *_):
        r0, r1, r2 = (u.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        k = {STACK + v: k for k, v in words.items()}.get(at)
        ret = 1
        if k == 8:
            name = bytes(u.mem_read(r0, 40)).split(b"\0")[0].decode()
            assert r1 == 1, "opened for something else than reading"
            opened.append(name)
            ret = int(name in files)
            if ret:
                u.mem_write(r2, struct.pack("<I", 77))
        elif k == 13:
            u.mem_write(r1, struct.pack("<I", len(files[opened[-1]])))
        elif k == 10:
            assert r0 == 77 and r2 <= len(files[opened[-1]])
            u.mem_write(r1, files[opened[-1]][:r2])
        elif k == 9:
            closed.append(r0)
        u.reg_write(UC_ARM_REG_R0, ret)
    u.hook_add(UC_HOOK_CODE, api, None, STACK + 0x200, STACK + 0x231)
    u.ctl_flush_tb()
    size_file, grain_file = "C:\\KPHB\\LUTSIZE.CFG", "C:\\KPHB\\GRAIN.CFG"
    for text, want in ((None, 0), (b"fast\r\n", 0), (b"balanced\r\n", 0), (b"precise\r\n", 2), (b"", 0), (b"f", 0), (b"p", 2), (b"64\r\n", 0), (b"unit\r\n", 0), (b"\xff" * 900, 0)):
        for grain in (None, b"000000000000\r\n", b"010000000004\r\n"):
            files.clear(), opened.clear()
            closed = []
            files.update({k: v for k, v in ((size_file, text), (grain_file, grain)) if v is not None})
            choose("precise" if want != 2 else "fast")
            new.call(syms["fast_settings"])
            assert opened == [size_file, grain_file] and len(closed) == len(files), opened
            assert struct.unpack("<I", u.mem_read(syms["want_size"] + new.d, 4))[0] == want, text
            assert u.reg_read(UC_ARM_REG_R0) == int(grain is not None and b"4" in grain)
            assert bytes(u.mem_read(0x48D0D7D4 + new.d, 12)) == bytes(c - 48 for c in (grain or b"0" * 12)[:12])
    # both places in the agent that load the grain settings go through it
    for at in (build.LOAD_BOOT, build.LOAD_COMMAND):
        h0, h1 = struct.unpack("<HH", bytes(u.mem_read(at + new.d, 4)))
        off = (h0 & 0x3FF) << 12 | (h1 & 0x7FE) << 1
        s_, i1, i2 = h0 >> 10 & 1, 1 - ((h1 >> 13 & 1) ^ (h0 >> 10 & 1)), 1 - ((h1 >> 11 & 1) ^ (h0 >> 10 & 1))
        off |= i1 << 23 | i2 << 22
        assert ((at + 4) & ~3) + off - (s_ << 24) == syms["fast_settings"]
    print("  as it should be: no file, the three names, an empty and a wrong file; the grain settings are read as before")


if __name__ == "__main__":
    chosen, luts = [a for a in sys.argv[1:] if a in PARTS], [a for a in sys.argv[1:] if a not in PARTS]
    if chosen:
        main(set(chosen), luts)
    else:
        runs = [subprocess.Popen([sys.executable, __file__, p, *luts], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for p in PARTS]
        for run in runs:
            print(run.communicate()[0], end="")
        if any(run.returncode for run in runs):
            sys.exit("FAILED: " + ", ".join(p for p, run in zip(PARTS, runs) if run.returncode))
        print("all as it should be")
