#!/usr/bin/env python3
"""The agent's still function with the image unit (unit.h), together with the camera's firmware code, in an ARM emulator.
The firmware's constructors, wiring, waiting, run and finish calls are the real ones; what the unit makes of a picture is the
calculation that matched it on a camera. Times are invented. What this cannot show: the camera's own use of the unit meanwhile.
Needs: pip install unicorn numpy; the main program of firmware 1.31 (tools/build_looks.py unpacks it).

    python3 agent-fast/check_unit.py main.bin Pnn.LUT [CASE ...]        Pnn.IIP (tools/kpunit.py) next to it
"""
import struct
import sys
from pathlib import Path

import numpy as np
from unicorn import *
from unicorn.arm_const import *

DIR = Path(__file__).resolve().parent
sys.path[:0] = [str(DIR), str(DIR.parent / "tools"), str(DIR.parent / "card-src")]
import build
import check
import kpunit

APP, API, STACK, HEAP, POOL, POOL_SIZE = 0x50010000, 0x1000, 0x51000000, 0x52000000, 0x60000000, 0xA000000
FACT, DRV, LOW, HW, SLOTS, TILE = 0x41054834, 0x52000100, 0x52001000, 0x52002000, 0x52080000, 0x51080000
STUB = {0x40707EE4: 0, 0x40707FD8: 0, 0x407345B8: 0, 0x407346C0: 1, 0x40734410: 1, 0x40740E74: 1, 0x40741954: 0, 0x4074036C: 0,
        0x404597D4: 0, 0x40724CAC: 0}
DELAY, NEW, ASSERT, START, CONNECT, FINISH, RELEASE, REG = (0x4074036C, (0x40743C98, 0x40743D5C), (0x40742290, 0x40743B60), 0x40459F60,
                                                            0x40722C14, 0x40724D04, 0x4045A284, 0x4073ED9C)
NAMES = ("printf ticks_ms sleep_ms exit_task alloc free file_open file_close file_read file_write file_seek file_size file_mkdir "
         "file_delete nand_read_raw dcache_clean osd_get_fb osd_set_fb").split()
R = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
LUT_PRE, STILL_LR = 0x48D01D20, 0x403B2ED4
w32 = lambda *v: struct.pack(f"<{len(v)}I", *(x & 0xFFFFFFFF for x in v))


class Camera:
    def __init__(self, kph, fw, unit="good", room=1 << 30, answer=lambda n: True, wrong_fw=False, service=True):
        self.unit, self.room, self.answer = unit, room, answer
        self.t, self.files, self.open, self.blocks, self.heap, self.pend = 0, {}, {}, {}, HEAP + 0x90000, None
        self.wires, self.runs, self.finished, self.stray, self.taken, self.others, self.low = [], 0, 0, [], [], 0, {}
        u = self.u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A9)
        for a, n in ((0x40000000, 0x2000000), (0, 0x10000), (0x50000000, 0x100000), (STACK, 0x100000), (HEAP, 0x100000), (POOL, POOL_SIZE),
                     (0xF8102000, 0x1000), (0x20000000, 0x200000), (0x24000000, 0x200000)):
            u.mem_map(a, n)
        u.mem_write(0x40000000, fw)
        u.mem_write(API, w32(0xEAFFFFFE) * 1024)
        u.mem_write(0xF8102000, w32(1))

        def trap(_u, number, *_):
            assert number == 2, f"exception {number} at {u.reg_read(UC_ARM_REG_PC):#x} (VFP or an unknown instruction?)"
        u.hook_add(UC_HOOK_INTR, trap)
        stop = lambda uc, *_: uc.emu_stop()
        u.hook_add(UC_HOOK_CODE, stop, None, API, API + 0xFFF)
        self.stops = {*STUB, RELEASE, REG, START, *NEW, *ASSERT}
        for a in self.stops:
            u.mem_write(a, w32(0xEAFFFFFE))
            u.hook_add(UC_HOOK_CODE, stop, None, a, a)
        u.hook_add(UC_HOOK_CODE, self.on_connect, None, CONNECT, CONNECT)
        u.hook_add(UC_HOOK_CODE, self.on_finish, None, FINISH, FINISH)
        u.mem_write(0x40982A8C, w32(0xE8BD8070))        # L2 as a whole: back at once
        u.mem_write(0x40982AEC, w32(0xE12FFF1E))        # L2, a range

        def strict(uc, _k, a, n, *_):
            ok = (0x20080000 <= a < 0x200C0000 or HEAP <= a < HEAP + 0x100000 or STACK <= a < STACK + 0x100000 or
                  APP <= a < APP + 0x60000 or 0x41000000 <= a < 0x41200000)
            if not ok:
                self.stray.append((hex(a), hex(uc.reg_read(UC_ARM_REG_PC))))
        for lo, hi in ((0, 0x1FFFFFFF), (0x20000000, 0x2007FFFF), (0x200C0000, 0x40FFFFFF), (0x41200000, 0x4FFFFFFF)):
            u.hook_add(UC_HOOK_MEM_WRITE, strict, None, lo, hi)
        # the driver object as the firmware makes it: its own constructor and init
        self.call(0x40723CD8, DRV)
        self.call(0x40723D70, DRV, 0)
        u.mem_write(DRV + 0x7C, w32(LOW))
        u.mem_write(LOW + 0x18, w32(HW, 0, SLOTS + 0x1000, SLOTS))
        for k in range(16):
            u.mem_write(HW + 0x1000 * k + 0x10, w32(*(0x20080000 + 0x1000 * i for i in range(24))))
            u.mem_write(SLOTS + 0x10 + 8 * k, w32(0x200A0000 + 0x40 * k))
        u.mem_write(0x410038C0, b"\1")
        u.mem_write(FACT + 0x34, w32(DRV if service else 0))
        if wrong_fw:
            u.mem_write(0x405521E4, w32(0))
        h = struct.unpack_from("<8I", kph)
        self.d = APP - build.BASE
        img, tail = bytearray(kph[32:32 + h[3]]), kph[32 + h[3]:]
        import importlib.util
        spec = importlib.util.spec_from_file_location("card_build", DIR.parent / "card-src" / "build.py")
        card = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(card)
        card.relocate(img, list(struct.unpack_from(f"<{struct.unpack_from('<I', tail)[0]}I", tail, 4)), self.d)
        u.mem_write(APP, bytes(img))
        u.mem_write(0x800, w32(2, 0x90, *(API + 4 * i for i in range(len(NAMES)))))
        self.put(build.API, w32(0x800))
        self.put(0x48D0D600, w32(1))                    # g_lut_master
        self.put(0x48D0D7D0, w32(TILE))                 # noise tiles

    def on_connect(self, uc, *_):
        r = [uc.reg_read(x) for x in R]
        self.wires.append((r[1], r[2], r[3], self.words(uc.reg_read(UC_ARM_REG_SP), "I")[0]))

    def on_finish(self, *_):
        self.finished += 1

    def words(self, a, f):
        return struct.unpack("<" + f, self.u.mem_read(a, struct.calcsize("<" + f)))

    def get(self, a):
        return self.words(a + self.d, "I")[0]

    def put(self, a, data):
        self.u.mem_write(a + self.d, data)

    def text(self, a):
        return bytes(self.u.mem_read(a, 80)).split(b"\0")[0].decode("latin1")

    def block(self, size):
        if sum(self.blocks.values()) + size > self.room:
            return 0
        a = POOL
        for b, n in sorted(self.blocks.items()):         # first gap
            if a + size <= b:
                break
            a = (b + n + 0x3F) & ~0x1F
        assert a + size <= POOL + POOL_SIZE
        self.blocks[a] = size
        return a

    def call(self, f, *a, sp=STACK + 0x80000):
        self.u.reg_write(UC_ARM_REG_SP, sp)
        self.u.reg_write(UC_ARM_REG_LR, API + 0x300)
        for q, v in zip(R, a):
            self.u.reg_write(q, v & 0xFFFFFFFF)
        pc = f
        while True:
            self.u.emu_start(pc, API + 0xFF0)
            at = self.u.reg_read(UC_ARM_REG_PC) & ~1
            if at == API + 0x300:
                return self.u.reg_read(R[0])
            r = [self.u.reg_read(x) for x in R]
            self.low[at] = min(self.low.get(at, 1 << 32), self.u.reg_read(UC_ARM_REG_SP))
            self.u.reg_write(R[0], self.outside(at, r) & 0xFFFFFFFF)
            pc = self.u.reg_read(UC_ARM_REG_LR)

    def outside(self, at, r):
        if API <= at < API + 4 * len(NAMES):
            return self.api(NAMES[(at - API) // 4], r)
        if at == DELAY:                                  # the firmware waits for the unit: the other user is ready some time
            self.others -= 1
            if self.others == 0:
                self.u.mem_write(DRV + 0x5C, b"\0")
            assert self.others >= 0, "waits for ever"
        if at in STUB:
            return STUB[at]
        if at in NEW:
            self.heap += (r[0] + 15) & ~7
            return self.heap - ((r[0] + 15) & ~7)
        if at in ASSERT:
            assert r[0], f"firmware assertion: {self.text(r[2])}:{r[3]} {self.text(r[1])}"
            return 0
        if at == REG:
            return {0x106: SLOTS}.get(r[1], HW + 0x1000 * (r[1] - 0x100))
        if at == RELEASE:                                # gives back the picture slots on the list
            for i in range(self.words(r[2] + 0x7D, "B")[0]):
                q = SLOTS + 0x14 + 8 * self.words(r[2] + 0x3C + 2 * i, "H")[0]
                assert self.words(q, "B")[0]
                self.u.mem_write(q, b"\0")
            return 0
        assert at == START, hex(at)
        self.runs += 1
        assert self.runs == self.finished + 1
        if self.answer(self.runs):
            self.work()
            self.pend = (r[1], self.t)
        else:
            self.wires = []
        return 0

    def api(self, n, r):
        if n == "ticks_ms":
            return self.t
        if n == "sleep_ms":
            self.t += r[0]
            if self.pend and self.t - self.pend[1] >= 40:
                listener, self.pend = self.pend[0], None
                c, sp = self.u.context_save(), self.u.reg_read(UC_ARM_REG_SP)
                self.call(self.words(self.words(listener, "I")[0] + 8, "I")[0], listener, 0x3080001, 0, sp=STACK + 0x70000)
                self.u.context_restore(c)
        elif n == "alloc":
            self.taken.append(r[0])
            return self.block(r[0])
        elif n == "free":
            del self.blocks[r[0]]
        elif n == "file_open":
            f = self.text(r[0])
            if r[1] == 0:
                self.files[f] = b""
            if f not in self.files:
                return 0
            assert r[1] in (0, 1, 3)
            h = next(i for i in range(1, 9) if i not in self.open)
            self.open[h] = [f, 0]
            self.u.mem_write(r[2], w32(h))
            return 1
        elif n == "file_size":
            self.u.mem_write(r[1], w32(len(self.files[self.open[r[0]][0]])))
            return 1
        elif n == "file_read":
            f, pos = self.open[r[0]]
            assert pos + r[2] <= len(self.files[f]), "read past the end"
            self.u.mem_write(r[1], self.files[f][pos:pos + r[2]])
            self.open[r[0]][1] += r[2]
            return 1
        elif n == "file_write":
            self.files[self.open[r[0]][0]] += bytes(self.u.mem_read(r[1], r[2]))
            return 1
        elif n == "file_close":
            del self.open[r[0]]
            return 1
        elif n != "printf":
            raise AssertionError("unexpected " + n)
        return 0

    # --- the unit: follow the wires back from the store ---
    def picture(self, ctx, i):
        d = self.words(ctx + 0x74 + 4 * i, "I")[0]
        w, h, y = self.words(d + 0x3C, "3I")
        c, (st, sc) = self.words(d + 0x48, "I")[0], self.words(d + 0x2C, "2I")
        assert min(st, sc) >= w
        for a, s in ((y, st), (c, sc)):
            assert a % 64 == 0 and any(b <= a and a + s * (h - 1) + w <= b + n for b, n in self.blocks.items()), "outside its memory"
        return y, c, w, h, st, sc

    def plane(self, at, pitch, w, h):
        return np.lib.stride_tricks.as_strided(np.frombuffer(self.u.mem_read(at, pitch * (h - 1) + w), "u1"), (h, w), (pitch, 1))

    def set_plane(self, at, pitch, p):                   # what lies between the rows stays
        h, w = p.shape
        o = np.frombuffer(self.u.mem_read(at, pitch * (h - 1) + w), "u1").copy()
        np.lib.stride_tricks.as_strided(o, (h, w), (pitch, 1))[:] = p
        self.u.mem_write(at, o.tobytes())

    def work(self):
        store = self.wires[-1][2]
        base, n = next((a, n) for a, n in self.blocks.items() if a <= store < a + n)
        ctx = next(x for x in range((base + 63) & ~63, store, 4) if self.words(x + 0x30, "I")[0] == store)
        src = {(d, p): (f, o) for f, o, d, p in self.wires}
        assert len(self.wires) == 8

        def value(o, port):
            kind = self.words(o, "I")[0]
            if kind == 0x40E005A4:                       # loader
                y, c, w, h, *s = self.picture(ctx, self.words(o + 0x16, "H")[0])
                assert self.words(o + 0x24, "2I") == (w - 1, h - 1)
                Y, C = (self.plane(q, st, w, h).astype("i4") for q, st in zip((y, c), s))
                D = C.reshape(h, -1, 2).repeat(2, 1)
                return [Y, D[:, :, 0], D[:, :, 1]]
            if kind == 0x40E00790:                       # matrix
                m, q = self.words(o + 0x18, "16h"), value(*src[o, 0])
                assert self.words(o + 0x38, "2B") == (1, 1) and self.words(o + 0x3C, "I")[0] == 128 and max(map(abs, m)) < 16384
                return [sum(m[4 * i + j] * q[j] for j in range(3)) + m[4 * i + 3] * 128 + 2048 >> 12 for i in range(3)]
            if kind == 0x40E00E94:                       # curves
                q, out = value(*src[o, port]), []
                for i in range(3):
                    k = 3 * port + i
                    assert self.words(o + 0x40 + 4 * k, "I")[0] == 8 and self.words(o + 0x58 + k, "B")[0] == 1
                    out.append(np.array(self.words(self.words(o + 0x28 + 4 * k, "I")[0], "256H"), "i4")[np.clip(q[i], 0, 255)])
                return out
            assert kind == 0x40E022CC and self.words(o + 0x18, "B")[0] == 1
            a, b, wa, wb = value(*src[o, 0]), value(*src[o, 1]), self.words(o + 0x26, "3h"), self.words(o + 0x2E, "3h")
            return [a[i] * wa[i] + b[i] * wb[i] >> 8 for i in range(3)]
        assert self.words(store, "I")[0] == 0x40E02AB0
        q = [np.clip(x, 0, 255).astype("u1") for x in value(*src[store, 0])]
        if self.unit == "off by one":
            q[0] = q[0] ^ 1
        y, c, w, h, *s = self.picture(ctx, self.words(store + 0x1A, "H")[0])
        self.set_plane(y, s[0], q[0])
        self.set_plane(c, s[1], np.stack([q[1][:, ::2], q[2][:, ::2]], 2).reshape(h, w))
        self.wires = []

    # --- what the agent does ---
    def setting(self, text):
        self.files.pop("C:\\KPHB\\LUTSIZE.CFG", None)
        if text is not None:
            self.files["C:\\KPHB\\LUTSIZE.CFG"] = text
        self.call(self.syms["fast_settings"] + self.d)

    def load(self, path="C:\\KPHB\\LUTS\\P06.LUT"):
        self.u.mem_write(0x700, path.encode() + b"\0")
        rc = self.call(self.syms["fast_load"] + self.d, 0x700)
        self.put(0x48D0D7C8, w32(rc == 0))               # g_lut_on
        assert not self.open
        return rc

    def still(self, img, pitch, grain=0, shift=0):
        """-> the graded picture, the ms it took and the stack it needed"""
        h, w = img.shape[:2]
        n = pitch * h
        at = self.block(2 * n + 256)
        base = ((at + 63) & ~63) + shift
        planes = np.full((2 * h, pitch), 0xA5, "u1")
        planes[:h, :w], planes[h:, 0:w:2], planes[h:, 1:w:2] = img[..., 0], img[:, ::2, 1], img[:, ::2, 2]
        self.u.mem_write(base, planes.tobytes() + b"\x5A" * 64)
        self.put(0x48D0D7D4, bytes([grain] * 12))
        self.put(0x48D106F0, w32(0))
        self.u.mem_write(0x410848F6, b"\2")
        sp, t0 = STACK + 0x40000, self.t
        self.u.mem_write(sp - 0x4000, b"\xC3" * 0x4000)
        self.u.mem_write(sp, b"\0" * 0x100)
        self.u.mem_write(sp + 0x54, w32(STILL_LR))
        job, arg = 0x900, 0x940
        self.u.mem_write(job, struct.pack("<4I3H", 0, base, base + n, 0, w, h, pitch))
        self.u.mem_write(arg + 0x10, b"\1")
        self.low.clear()
        self.call(LUT_PRE + self.d | 1, job, arg, sp, sp=sp)
        got = np.frombuffer(self.u.mem_read(base, 2 * n + 64), "u1")
        assert (got[2 * n:] == 0x5A).all(), "wrote behind the picture"
        got = got[:2 * n].reshape(2 * h, pitch)
        assert (got[:, w:] == 0xA5).all(), "wrote behind a row"
        assert not self.stray, self.stray[:4]
        assert self.runs == self.finished or self.get(self.syms["unit_off"]), "a run without its finish call"
        if self.runs == self.finished:
            assert not any(self.words(SLOTS + 0x14 + 8 * i, "B")[0] for i in range(16)) and self.words(DRV + 0x5C, "B")[0] == 0
        del self.blocks[at]
        used = bytes(self.u.mem_read(sp - 0x4000, 0x4000))
        self.stack = 0x4000 - len(used) + len(used.lstrip(b"\xC3"))
        self.reach = {hex(a): sp - s for a, s in self.low.items()}
        return got[:, :w].copy(), self.t - t0

    def tick(self, n=80):
        for _ in range(n):
            self.t += 50
            self.call(self.syms["fast_tick"] + self.d)
        assert not self.open
        return self.files.get("C:\\KPHB\\UNIT.TXT", b"").decode()


def flat(img):
    h, w = img.shape[:2]
    out = np.zeros((2 * h, w), "u1")
    out[:h], out[h:, ::2], out[h:, 1::2] = img[..., 0], img[:, ::2, 1], img[:, ::2, 2]
    return out


def picture(h, w, seed=1):
    rng = np.random.default_rng(seed)
    img = check.picture("noisy", h, w, rng)
    img[: h // 3] = rng.integers(0, 256, (h // 3, w, 3))
    img[:, 1::2, 1:] = img[:, ::2, 1:]
    return img


def main(a):
    fw, lut_path = Path(a[0]).read_bytes(), Path(a[1])
    lut, iip = lut_path.read_bytes(), lut_path.with_suffix(".IIP").read_bytes()
    old_kph = (DIR / "AGENT-base.KPH").read_bytes()
    kph, syms = build.patch(old_kph)
    P, A = "C:\\KPHB\\LUTS\\P06", 6144
    grid = np.frombuffer(lut, np.int8, 4131, 16).reshape(17, 9, 9, 3).astype(int)

    def camera(iip=iip, lut=lut, mode=b"balanced\r\n", pct=100, tiles=False, **kw):
        c = Camera(kph, fw, **kw)
        c.syms = syms
        c.files.update({P + ".LUT": lut, **({P + ".IIP": iip} if iip else {})})
        c.put(build.PCT, w32(pct))
        if tiles:
            rng = np.random.default_rng(4)
            c.u.mem_write(TILE, rng.integers(-90, 90, 0x20000).astype("i1").tobytes())
            c.call(0x48D033CC + c.d | 1, build.GRAIN_ENV + c.d, 1)
            c.call(0x48D033CC + c.d | 1, build.GRAIN_ENV + 512 + c.d, 3)
        c.setting(mode)
        assert c.load() == 0
        return c

    def table(img, cell=(1, 2)):
        h, w = img.shape[:2]
        p = np.full((2 * h, 6144), 0xA5, "u1")
        p[:, :w] = flat(img)
        y, c = check.reference(p[:h], p[h:], w, grid, 0, cell)
        return np.vstack([np.frombuffer(q, "u1").reshape(h, -1)[:, :w] for q in (y, c)])
    img = picture(1100, 1536)
    small = picture(480, 720, 3)
    unit = lambda i, pct=100: flat(kpunit.apply(iip, i, pct))

    def good():
        c = camera()
        got, ms = c.still(img, 1536)
        assert (got == unit(img)).all() and c.runs == 8 and len(c.taken) == 1, (c.runs, c.taken)
        depth = c.stack, c.reach
        got, _ = c.still(small, 768)                     # preview: the CPU, every colour worked out
        assert (got == table(small, (1, 1))).all() and c.runs == 8
        for _ in range(5):
            assert (c.still(img, 1536)[0] == unit(img)).all()
        log = c.tick()
        assert log.count("image unit") == 6 and log.count("check: exact") >= 1 and "1536x1100: image unit 320 ms, all 320 ms\r\n" in log, log
        for _ in range(4):
            c.still(img, 1536)
            log = c.tick()
        assert log.count("check: exact") == 4 and "WRONG" not in log
        print(f"   stack: {depth[0]} bytes; at the firmware's inner calls {depth[1]}")

    def grain():
        c = camera(tiles=True)
        o = camera(mode=b"precise\r\n", tiles=True, lut=lut[:16] + bytes(4131) + lut[16 + 4131:], iip=None)
        for g in (1, 4):
            c.t = o.t = 1000 * g
            want, _ = o.still(img_of(unit(img)), 1536, g)
            got, _ = c.still(img, 1536, g)
            assert (got == want).all() and (got != unit(img)).any(), g
        assert c.runs == 16

    def img_of(p):
        h = p.shape[0] // 2
        return np.stack([p[:h], p[h:, ::2].repeat(2, 1), p[h:, 1::2].repeat(2, 1)], 2)

    def strength():
        for pct in (40, 85):
            c = camera(pct=pct)
            assert (c.still(img, 1536)[0] == unit(img, pct)).all()

    def full():
        big = picture(4000, 6016)
        c = camera()
        got, ms = c.still(big, 6144)
        assert (got == unit(big)).all() and c.runs == 16
        assert "check: exact" in c.tick()

    def fallbacks():
        for name, kw, why in (("no .IIP", dict(iip=None), "no .IIP file"), ("damaged", dict(iip=iip[:900] + b"\7" + iip[901:]), "no .IIP file"),
                              ("short", dict(iip=iip[:-1]), "no .IIP file"), ("other LUT", dict(lut=lut[:40] + bytes([lut[40] ^ 1]) + lut[41:]), "no .IIP file"),
                              ("firmware", dict(wrong_fw=True), "firmware"), ("service", dict(service=False), "firmware"),
                              ("mode precise", dict(mode=b"precise\r\n"), "colour table, all")):
            c = camera(**kw)
            got, _ = c.still(img, 1536)
            if name != "other LUT":
                assert (got == table(img, (1, 1) if name == "mode precise" else (1, 2))).all(), name
            assert c.runs == 0 and why in c.tick() and "image unit" not in c.tick(), (name, c.tick())
        # no memory for the unit, enough for nothing: every pair is interpolated
        c = camera(room=5_000_000)
        assert (c.still(img, 1536)[0] == table(img, (1, 1))).all() and "no memory" in c.tick()
        for w, pitch, shift in ((1500, 1536, 0), (1536, 1552, 0), (1536, 1536, 32), (1536, 6208, 0)):
            c = camera()
            i = picture(300, w)
            assert (c.still(i, pitch, shift=shift)[0] == table(i)).all() and c.runs == 0 and "size or place" in c.tick(), (w, pitch, shift)

    def no_answer():
        for n in (1, 3, 4, 6, 8):                        # the unit stops in this run (two bands of four)
            for g in (0, 1):
                c = camera(answer=lambda k, n=n: k != n, tiles=True)
                got, ms = c.still(img, 1536, g)
                done = 550 * (n // 4)
                want = np.vstack([p for k in (0, 1100) for p in (unit(img)[k:k + done], table(img)[k + done:k + 1100])])
                if n % 4 == 0:                           # nothing was written here by run 4
                    k = done - 550
                    want[k:done], want[1100 + k:1100 + done] = flat(img)[k:done], flat(img)[1100 + k:1100 + done]
                if not g:
                    assert (got == want).all(), n
                assert (got[1100:] == want[1100:]).all() and 4000 < ms < 4500
                assert "DID NOT ANSWER" in c.tick() and c.unit
                assert (c.still(img, 1536)[0] == table(img)).all() and c.runs == n       # not used again
                assert any(x > 12_000_000 for x in c.blocks.values()), "gave back memory the unit may still write"

    def busy():
        c = camera()
        c.u.mem_write(DRV + 0x5C, b"\1")                  # the camera is using the unit
        c.others = 25
        assert (c.still(img, 1536)[0] == unit(img)).all() and c.others == 0

    def wrong():
        c = camera(unit="off by one")
        c.still(img, 1536)
        assert "check: WRONG VALUES" in c.tick()
        assert (c.still(img, 1536)[0] == table(img)).all() and c.runs == 8 and "check failed before" in c.tick()

    def switching():
        for old in (None, b"", b"fast\r\n", b"unit\r\n"):  # no file, or a choice saved by another version: balanced
            c = camera(mode=old)
            assert (c.still(img, 1536)[0] == unit(img)).all() and c.runs == 8, old
        c = camera(mode=b"precise\r\n")
        c.files[P[:-1] + "7.LUT"] = lut[:16] + bytes(4131) + lut[16 + 4131:]      # a LUT that changes nothing, without .IIP
        size = lambda: sorted(x for x in c.blocks.values())
        assert (c.still(img, 1536)[0] == table(img, (1, 1))).all() and size() == [1 << 26]
        c.setting(b"balanced\r\n")                            # takes effect without choosing the look again
        assert (c.still(img, 1536)[0] == unit(img)).all() and len(size()) == 1 and size()[0] < 1 << 24
        assert c.load(P[:-1] + "7.LUT") == 0
        assert (c.still(img, 1536)[0] == flat(img)).all()
        assert (c.still(small, 768)[0] == flat(small)).all()
        assert c.load() == 0
        assert (c.still(small, 768)[0] == table(small)).all()                    # the table is still there: emptied for this LUT
        assert (c.still(img, 1536)[0] == unit(img)).all() and len(size()) == 1
        c.setting(b"precise\r\n")
        assert (c.still(img, 1536)[0] == table(img, (1, 1))).all()
        assert c.load("C:\\KPHB\\LUTS\\P05.LUT") != 0     # a missing file is reported as before

    cases = {f.__name__: f for f in (good, grain, strength, full, fallbacks, no_answer, busy, wrong, switching)}
    for name in a[2:] or cases:
        cases[name]()
        print(f"ok {name}", flush=True)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    main(sys.argv[1:])
