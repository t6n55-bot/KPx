#!/usr/bin/env python3
"""Run IIPTEST.KPH in an ARM emulator together with the firmware's own code for the job: mailbox, service, FrameLut and
the listener. Only the image unit is a model here, so this shows that the app and its job are right, not what the unit does.
Needs: pip install unicorn numpy, and main.bin of firmware 1.31 (not part of KPx).

    python3 iip-test/check.py MAIN.BIN [SCREEN.png]
"""
import struct
import sys
from pathlib import Path

import numpy as np
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM, Uc
from unicorn.arm_const import *

DIR = Path(__file__).resolve().parent
FW = Path(sys.argv[1]).read_bytes()
KPH = (DIR / "IIPTEST.KPH").read_bytes()
APP, API, STK, SVC, OP, POOL, POOL_N = 0x50010000, 0x1000, 0x51000000, 0x52000000, 0x52001000, 0x60000000, 0x6000000
BLOCK = 0x52002000
NAMES = ("printf ticks_ms sleep_ms exit_task alloc free file_open file_close file_read file_write file_seek file_size "
         "file_mkdir file_delete nand_read_raw dcache_clean osd_get_fb osd_set_fb").split()
KEY_API = API + 0x100
REGS = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
# firmware calls around the job that need the running system: return this value
STUBS = {0x40413668: BLOCK, 0x40729C4C: 0, 0x40729D38: 0, 0x404597D4: 0, 0x4045A7F8: 0, 0x4045A814: 0, 0x407410EC: 0,
         0x40741154: 0, 0x4045A284: 0, 0x4074135C: 1, 0x4073F994: 0, 0x40982A88: 0}
SEND, LUT_CFG, LOAD_CFG, STORE_CFG, START, ASSERT, ASSERT2 = (0x404C73C8, 0x4048EFA4, 0x4048E738, 0x4042245C, 0x40459F60,
                                                             0x40742290, 0x40743B60)
MENU, OK, MAIN = 0x22, 0, 0x23


def w32(*v):
    return struct.pack(f"<{len(v)}I", *(x & 0xFFFFFFFF for x in v))


class Cam:
    def __init__(self, unit="line", pool=POOL_N, service=True, fw_ok=True, keys="ok", ms=30):
        self.unit, self.room, self.ms, self.keys = unit, pool, ms, keys
        self.t, self.files, self.open, self.blocks, self.next = 0, {}, {}, {}, POOL
        self.pending = self.busy = None
        self.jobs, self.done, self.freed_busy, self.shots = [], False, False, []
        self.fb = 0
        self.presses = 0
        u = self.u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A9)
        u.mem_map(0x40000000, 0x2000000)
        u.mem_write(0x40000000, FW)
        for a, n in ((0, 0x10000), (0x50000000, 0x100000), (STK, 0x100000), (SVC, 0x10000), (POOL, POOL_N), (0xF8102000, 0x1000)):
            u.mem_map(a, n)
        u.mem_write(0xF8102000, w32(1))
        if not fw_ok:
            u.mem_write(0x403C00E0, w32(0))
        u.mem_write(0x41002D70, b"\1")                       # the backend package exists
        u.mem_write(0x4104E0D0 + 0x34, w32(SVC if service else 0))
        u.mem_write(SVC + 0x2C, w32(5))                      # mailbox id
        u.mem_write(SVC + 0x44, w32(OP))
        h = struct.unpack_from("<8I", KPH)
        img, delta = bytearray(KPH[32:32 + h[3]]), APP - h[2]
        sys.path.insert(0, str(DIR.parent / "launcher" / "src"))
        import build as kphb
        rel = KPH[32 + h[3]:]
        kphb.relocate(img, list(struct.unpack_from(f"<{struct.unpack_from('<I', rel)[0]}I", rel, 4)), delta)
        u.mem_write(APP, bytes(img))
        table = [2, 0x90] + [API + 4 * i for i in range(len(NAMES))] + [0, KEY_API, 0, 0]
        table += [0] * (0x90 // 4 - len(table))
        u.mem_write(0x800, w32(*table))
        self.entry = h[5] + delta
        u.hook_add(UC_HOOK_INTR, lambda *_: None)
        stop = lambda uc, at, *_: uc.emu_stop()
        u.hook_add(UC_HOOK_CODE, stop, None, API, API + 0xFFF)
        for a in [*STUBS, SEND, LUT_CFG, LOAD_CFG, STORE_CFG, START, ASSERT, ASSERT2]:
            u.hook_add(UC_HOOK_CODE, stop, None, a, a)

    def rd(self, a, f):
        return struct.unpack("<" + f, self.u.mem_read(a, struct.calcsize("<" + f)))

    def text(self, a):
        return bytes(self.u.mem_read(a, 80)).split(b"\0")[0].decode()

    def ret(self, v=0):
        lr = self.u.reg_read(UC_ARM_REG_LR)
        self.u.reg_write(UC_ARM_REG_R0, v & 0xFFFFFFFF)
        return lr

    def run(self, pc, until=None):
        """until: return address that ends this run"""
        while True:
            thumb = pc & 1 or 0
            self.u.emu_start(pc, API + 0xFF0)
            at = self.u.reg_read(UC_ARM_REG_PC) & ~1
            if at == until:
                return
            r = [self.u.reg_read(x) for x in REGS]
            if API <= at < API + 0x200:
                v = self.api(at, r)
                if self.done:
                    return
                pc = self.ret(v)
            elif at in STUBS:
                pc = self.ret(STUBS[at])
            elif at == SEND:
                self.pending = (self.rd(r[1] + 8, "I")[0], self.t)
                pc = self.ret(0)
            elif at in (ASSERT, ASSERT2):
                assert r[0], f"firmware assertion: {self.text(r[2])} {self.text(r[1])}"
                pc = self.ret(0)
            elif at in (LUT_CFG, LOAD_CFG, STORE_CFG, START):
                self.config(at, r)
                pc = self.ret(0)
            else:
                raise SystemExit(f"stopped at {at:#x} (thumb {thumb})")

    # --- the loader's API ---
    def api(self, at, r):
        if at == KEY_API:
            return self.key(r[0])
        n = NAMES[(at - API) // 4]
        if n == "ticks_ms":
            return self.t
        if n == "sleep_ms":
            self.t += r[0]
            if self.pending and self.unit != "hang" and self.t - self.pending[1] >= self.ms:
                ev, self.pending = self.pending[0], None
                ctx = self.u.context_save()
                self.u.reg_write(UC_ARM_REG_SP, STK + 0x80000)
                self.u.reg_write(UC_ARM_REG_LR, API + 0x300)
                self.u.reg_write(UC_ARM_REG_R0, SVC)
                self.u.reg_write(UC_ARM_REG_R1, ev)
                self.cfg = {}
                self.run(0x403B2200, API + 0x300)
                self.u.context_restore(ctx)
            return 0
        if n == "exit_task":
            self.done = True
        elif n == "alloc":
            if sum(self.blocks.values()) + r[0] > self.room:
                return 0
            at = max([a + s for a, s in self.blocks.items()], default=POOL) + 0x3F & ~0x1F   # only 32-byte aligned
            self.blocks[at] = r[0]
            return at
        elif n == "free":
            if self.pending and r[0] != self.fb_block():
                self.freed_busy = True
            del self.blocks[r[0]]
        elif n == "file_delete":
            self.files.pop(self.text(r[0]), None)
        elif n == "file_open":
            name = self.text(r[0])
            assert name.startswith("C:\\KPHB\\IIPTEST."), name
            assert not self.open, "two files open"
            if r[1] == 0:
                self.files[name] = b""
            self.open[7] = name
            self.u.mem_write(r[2], w32(7))
            return 1
        elif n == "file_write":
            self.files[self.open[r[0]]] += bytes(self.u.mem_read(r[1], r[2]))
            return 1
        elif n == "file_close":
            del self.open[r[0]]
            return 1
        elif n == "osd_get_fb":
            for p, v in zip(r, (720, 480, 2880)):
                self.u.mem_write(p, w32(v))
            return 0x43000000
        elif n == "osd_set_fb":
            self.fb = r[0]
            if r[0] >= POOL:
                self.shots.append(bytes(self.u.mem_read(r[0], 720 * 480 * 4)))
        elif n != "dcache_clean":
            raise SystemExit(f"unexpected call: {n}")
        return 0

    def fb_block(self):
        return next(iter(self.blocks), 0)

    def key(self, k):
        self.presses += 1
        if k == MAIN:
            return int(self.keys != "off" or self.presses < 20)
        return int(self.presses % 40 > 30 and k == {"ok": OK, "menu": MENU}.get(self.keys))

    # --- the image unit ---
    def config(self, at, r):
        if at == LUT_CFG:
            ptr, en, bits = {}, {}, {}
            for i in range(6):
                o = r[1] + 0x18 + 24 * i
                bits[i], en[i], ptr[i] = self.rd(o, "H")[0], self.rd(o + 2, "B")[0], self.rd(o + 0x14, "I")[0]
            assert [en[i] for i in (0, 2, 4)] == [1, 1, 1]
            self.cfg["bits"] = bits[0]
            self.cfg["lut"] = [np.array(self.rd(ptr[i], "1024H")) for i in (0, 2, 4)]
            self.rd(ptr[1], "1024H")
        elif at == LOAD_CFG:
            self.cfg.setdefault("loads", []).append(self.frame(self.rd(r[1] + 0x18, "I")[0]))
        elif at == STORE_CFG:
            self.cfg["store"] = self.frame(self.rd(r[1] + 0x4C, "I")[0])
        else:
            self.work()

    def frame(self, f):
        org, chroma = self.rd(f + 5, "2B")
        assert (org, chroma) == (2, 1), "three full planes"
        return dict(depth=self.rd(f + 8, "B")[0], stride=self.rd(f + 0x1C, "I")[0], size=self.rd(f + 0x20, "2H"), at=self.rd(f + 0x24, "3I"))

    def work(self):
        c = self.cfg
        assert len(c["loads"]) == 3 and c["loads"][0] == c["loads"][1] == c["loads"][2]
        s, t = c["loads"][0], c["store"]
        (w, h), n = s["size"], s["size"][0] * s["size"][1]
        assert t["size"] == (w, h) and s["stride"] == t["stride"] == w
        size = {0: n, 1: n * 3 // 2, 2: 2 * n}
        spans = [(a, a + size[f["depth"]]) for f in (s, t) for a in f["at"]]
        for i, (a, b) in enumerate(spans):
            assert a % 32 == 0 and any(x <= a and b <= x + m for x, m in self.blocks.items()), "outside its memory"
            assert all(b <= x or y <= a for x, y in spans[:i]), "planes overlap"
        self.jobs.append((s["depth"], t["depth"], c["bits"], w, h))
        for p in range(3):
            raw = np.frombuffer(self.u.mem_read(s["at"][p], size[s["depth"]]), "u1")
            if s["depth"] == 0:
                v = raw.astype("i4")
            elif s["depth"] == 1:
                b = raw.reshape(-1, 3).astype("i4")
                v = np.stack([b[:, 0] | (b[:, 1] & 15) << 8, b[:, 1] >> 4 | b[:, 2] << 4], 1).ravel()
            else:
                v = raw.view("<u2").astype("i4")
                v = v >> 4 if self.unit == "upper" else v & 0xFFF
            lut = c["lut"][{0: 0, 1: 2, 2: 1}[p] if self.unit == "swap" else p]
            if c["bits"] == 8:
                o = lut[v]
            else:
                i, f = v >> 2, v & 3
                o = lut[i]
                if self.unit != "cut":
                    o = lut[i] + ((lut[np.minimum(i + 1, 1023)] - lut[i]) * f >> 2)
            if t["depth"] == 0:
                o = o.astype("u1")
                if self.unit == "wrong":
                    o[1000] ^= 1
                out = o.tobytes()
            elif t["depth"] == 1:
                a, b = o[::2], o[1::2]
                out = np.stack([a & 255, a >> 8 | (b & 15) << 4, b >> 4], 1).astype("u1").tobytes()
            else:
                out = (o << 4 if self.unit == "upper" else o).astype("<u2").tobytes()
            self.u.mem_write(t["at"][p], out)

    def go(self):
        self.u.reg_write(UC_ARM_REG_SP, STK + 0x40000)
        self.u.reg_write(UC_ARM_REG_LR, API + 0x400)
        self.u.reg_write(UC_ARM_REG_R0, 0x800)
        self.run(self.entry)
        assert self.fb == 0x43000000, "the camera's screen is back"
        if self.pending:                                   # only a job that never came back may keep memory
            assert self.blocks and not self.freed_busy
        else:
            assert not self.blocks, "memory not freed"
        return self.files.get("C:\\KPHB\\IIPTEST.TXT", b"").decode()


SMALL = 0xB00000    # room for 125 rows only: quicker
CASES = [
    ("line", dict(pool=POOL_N), ["1 curves, 8 bit, 512 x 64: OK, all bytes. Planes use curves 123", "6016 x 1000: best 30 ms", "24 MP in about 120 ms, all bytes right", "bit: INTERPOLATED\r", "Done."]),
    ("cut", dict(pool=SMALL), ["CUT to 1024 steps\r", "= 24 MP in about 960 ms", "Done."]),
    ("upper", dict(pool=SMALL), ["value in the upper bits", "Done."]),
    ("swap", dict(pool=SMALL), ["Planes use curves 132", "all bytes right", "Done."]),
    ("wrong", dict(pool=SMALL), ["WRONG, up to 1 of 32768 per plane"]),
    ("hang", dict(pool=SMALL), ["1 curves, 8 bit, 512 x 64: NO ANSWER within 4 s", "Take the battery out now."]),
    ("line", dict(pool=0x200000), ["Not enough free memory."]),
    ("line", dict(service=False), ["service is not running"]),
    ("line", dict(fw_ok=False), ["Not firmware 1.31"]),
    ("line", dict(keys="menu"), []),
    ("line", dict(keys="off"), []),
]


def main():
    for i, (unit, kw, want) in enumerate(CASES):
        cam = Cam(unit, **kw)
        got = cam.go()
        for s in want:
            assert s in got, (unit, kw, s, got)
        assert want or not cam.jobs and not cam.files, "started without OK"
        print(f"ok  unit: {unit:6} {kw or ''}  jobs: {len(cam.jobs)}")
        if i == 0:
            print(got.replace("\r", ""))
            print("jobs (depth in, out, index bits, size):", *sorted(set(cam.jobs)), sep="\n  ")
            print("IIPTEST.BIN:", len(cam.files["C:\\KPHB\\IIPTEST.BIN"]), "bytes")
            if len(sys.argv) > 2:
                from PIL import Image
                for k, s in ((0, "start"), (-1, "end")):
                    p = Path(sys.argv[2])
                    shot = cam.shots[-1] if k else [x for x in cam.shots if x][7]
                    Image.frombytes("RGBA", (720, 480), shot).convert("RGB").save(p.with_name(f"{p.stem}-{s}{p.suffix}"))
    print("all as expected")


main()
