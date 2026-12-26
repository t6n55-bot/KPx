#!/usr/bin/env python3
"""Run the agent's old pixel loops and the new ones on the same pictures in an ARM emulator; every byte must match.
Prints the instructions per pixel of both.  Needs: pip install unicorn numpy

    python3 agent-fast/check.py [Pnn.LUT ...]     also with these LUTs (from tools/build_looks.py)
"""
import struct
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
        self.call(0x48D03114 | 1, env + self.d, 1)
        self.call(0x48D03114 | 1, env + 512 + self.d, 3)
        u = self.u
        u.reg_write(UC_ARM_REG_R0, 123456)
        u.reg_write(UC_ARM_REG_R11, TILE)
        u.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        u.emu_start(0x48D02E6A + self.d | 1, 0x48D02F44 + self.d)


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


def main():
    old_kph = build.read_agent(build.DIR.parent / "web" / "kp-card.zip")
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
    for f in sys.argv[1:]:
        luts[f] = np.frombuffer(Path(f).read_bytes(), np.int8, 17 * 9 * 9 * 3, 16).reshape(17, 9, 9, 3).astype(int)

    print("LUT loop")
    for mem in ("none", "heap"):
        new.u.mem_write(STACK + 0x40, code[mem])
        new.u.ctl_flush_tb()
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
                    assert want == result(new, yp.size), f"LUT differs: {lname} {name} swap {swap} memory {mem}"
                    assert lname == "neutral" or want[0] != yp.tobytes()
        print(f"  same with {'the colour table' if mem == 'heap' else 'no memory for the table'}: {len(luts)} LUTs, 2 orders, {len(pics)} pictures")
    # instructions: one row whose colours are new / known
    set_lut(old, luts["film-like"], 0)
    set_lut(new, luts["film-like"], 0)
    yp, cp = planes(pics[1][1][:1], 0)
    n = []
    for a in (old, new, new):
        load(a, yp, cp)
        if not n or a is new and len(n) == 1:
            if a is new:
                a.call(syms["fast_begin"], PIX, 64)
        n.append(a.call(build.LUT_LOOP, PIX, c_at, 6016, 1, STRIDE, STRIDE, 0, count=True) / 6016)
    print(f"  instructions/pixel: old {n[0]:.1f}; new, colours not seen yet {n[1]:.1f}, seen {n[2]:.1f}")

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
            assert want == bytes(new.u.mem_read(PIX, yp.size)) and want != yp.tobytes(), f"grain differs: {k} {name}"
    n = [a.call(build.GRAIN_LOOP | 1, PIX, 6016, 0, TILE, build.GRAIN_ENV + a.d, 1, count=True) / 6016 for a in (old, new)]
    print(f"  same: 2 strengths, {len(pics)} pictures; instructions/pixel: old {n[0]:.1f}, new {n[1]:.1f}")

    print("the agent's own function for a still, with both loops in it")
    img = pics[1][1]
    h, w = img.shape[:2]
    yp, cp = planes(img, 0)
    out = {}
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
        for at, v in ((0x48D0CE08, 1), (0x48D0CFD0, 1), (0x48D0CFD4, STACK), (0x48D0CFD8, TILE), (0x48D0FF10, 1)):
            w4(at + d, v)
        w4(STACK, 1)
        job, arg, req = STACK + 0x100, STACK + 0x140, STACK + 0x180
        u.mem_write(job, struct.pack("<4I3H", 0, PIX, c_at, 0, w, h, STRIDE))
        u.mem_write(arg + 0x10, b"\x01")
        for grain in range(5):
            u.mem_write(0x48D0CFDC + d, bytes([grain] * 12))
            load(a, yp, cp)
            a.call(0x48D01B34 | 1, job, arg, req)
            out.setdefault(grain, []).append(result(a, yp.size))
    for grain, (x, y) in out.items():
        assert x == y and x[1] != cp.tobytes(), f"still differs: grain {grain}"
    assert len({v[0] for v in out.values()}) == 5
    print("  same: LUT with grain off, weak small, weak large, strong small, strong large")
    print("all the same")


if __name__ == "__main__":
    main()
