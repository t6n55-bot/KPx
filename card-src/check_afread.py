#!/usr/bin/env python3
"""afread.c together with the camera's firmware code, in an ARM emulator.
The AF processor's objects are made by its own start-up code, filled and read back by its own functions; the app's numbers must agree.
Keys, clock, screen and the measurements are imitated. What this cannot show: how a real camera's cache, sensor and lens behave.
Needs: pip install unicorn; LLVM; the main program of firmware 1.31 (tools/build_looks.py unpacks it).

    python3 card-src/check_afread.py main.bin [CASE ...]         --png FOLDER also writes the box as pictures (needs Pillow)
"""
import importlib.util
import random
import re
import struct
import sys
import tempfile
from pathlib import Path

from unicorn import *
from unicorn.arm_const import *

DIR = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("card_build", DIR / "build.py")
card = importlib.util.module_from_spec(spec)
spec.loader.exec_module(card)

APP, API, STACK, POOL, CC_HEAP, FB = 0x50010000, 0x1000, 0x51000000, 0x60000000, 0x7FFC0000, 0x58000000
LCD, L1, GUI, LENSES = 0x200C4000, 0x52000000, 0x52010000, 0x52020000
NEW, ASSERT, LOG = 0x400E4C8C, 0x4002A650, 0x4002A278
NAMES = ("printf ticks_ms sleep_ms exit_task alloc free file_open file_close file_read file_write file_seek file_size file_mkdir file_delete "
         "nand_read_raw dcache_clean osd_get_fb osd_set_fb").split()
OFFSET = {n: 8 + 4 * i for i, n in enumerate(NAMES)}
OFFSET.update(key_is_down=0x54, stop_requested=0x6C)
CALLS = list(OFFSET)
R = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
SWS, MENU, OK = 0x21, 0x22, 0
TXT, BIN = "C:\\KPHB\\AFREAD.TXT", "C:\\KPHB\\AFLINES.BIN"
BOX = (152, 104, 416, 272)
w32 = lambda *v: struct.pack(f"<{len(v)}I", *(x & 0xFFFFFFFF for x in v))


class Camera:
    def __init__(self, kph, fw, script=None, build=True, wrong=False):
        self.t, self.files, self.open, self.blocks, self.cc, self.heap = 0, {}, {}, {}, set(), CC_HEAP
        self.script, self.stray, self.keys, self.log, self.rng, self.step, self.starting = script, [], set(), [], random.Random(5), None, False
        u = self.u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A9)
        for a, n in ((0x40000000, 0x2000000), (0, 0x10000), (0x50000000, 0x100000), (STACK, 0x100000), (L1, 0x100000), (FB, 0x400000),
                     (POOL, 0x1000000), (0x7FF00000, 0x100000), (0x200C0000, 0x10000)):
            u.mem_map(a, n)
        u.mem_write(0x40000000, fw)
        u.mem_write(API, w32(0xEAFFFFFE) * 1024)
        for a in (NEW, ASSERT, LOG):
            u.mem_write(a, w32(0xEAFFFFFE))
            u.hook_add(UC_HOOK_CODE, lambda uc, *_: uc.emu_stop(), None, a, a)
        u.hook_add(UC_HOOK_CODE, lambda uc, *_: uc.emu_stop(), None, API, API + 0xFFF)
        u.hook_add(UC_HOOK_INTR, self.trap)
        if build:
            self.start_af()
        u.mem_write(L1 + 0x400 * 4, w32(*((a << 20 | 0xC02) for a in range(0x400, 0x800))))
        u.mem_write(0x4101FDE4, w32(GUI))
        u.mem_write(GUI + 0xAC, w32(GUI + 0x1000))
        self.screen(1)
        u.mem_write(LCD + 0x240, w32(1920))
        for i, a in enumerate((FB, FB + 0x200000)):
            u.mem_write(a, b"".join(w32(0xFF000000 | (x * 7 + y * 13 + i) & 0xFFFFFF) for y in range(480) for x in range(720)))
        self.fb = FB
        # the lens: the double buffer that LensInformationService keeps, see 0x4072A2B4
        u.mem_write(0x41001518, b"\1")
        u.mem_write(0x41049D88, w32(LENSES))
        u.mem_write(LENSES, w32(0, LENSES + 0x100, LENSES + 0x200, 0, 0))
        if wrong:
            u.mem_write(0x40731B88, w32(0))
        h = struct.unpack_from("<8I", kph)
        img, tail = bytearray(kph[32:32 + h[3]]), kph[32 + h[3]:]
        card.relocate(img, list(struct.unpack_from(f"<{struct.unpack_from('<I', tail)[0]}I", tail, 4)), APP - card.SLOTS["afread"])
        u.mem_write(APP, bytes(img))
        table = bytearray(0x74)
        struct.pack_into("<2I", table, 0, 2, 0x74)
        for i, n in enumerate(CALLS):
            struct.pack_into("<I", table, OFFSET[n], API + 4 * i)
        struct.pack_into("<I", table, 0x5C, L1)
        u.mem_write(0x800, bytes(table))

    def start_af(self):
        self.pkg = self.call(0x40061CFC)
        assert self.pkg == 0x40205840
        self.starting = True
        self.call(0x4005FB38, self.pkg)                        # every object ...
        self.starting = False
        self.acc, self.core, lens, self.wave = (self.word(self.pkg + o) for o in (0x74, 0x18, 0x38, 0x370))
        self.call(0x4004F274, self.acc)                        # ... and the records the accessor works with
        self.call(0x400A451C, self.wave)                       # the sensor's lines
        self.lines = self.word(self.wave + 0x18)
        data = self.new(0x20)
        self.u.mem_write(lens + 0x1C, w32(data))
        self.u.mem_write(data + 0xC, struct.pack("<H", 50 * 8))
        assert self.call(0x40066A04, lens) == 400

    def new(self, n):
        a = self.heap = (self.heap + 15) & ~15
        self.heap += n
        return a

    def trap(self, u, number, *_):
        assert number == 2, f"exception {number} at {u.reg_read(UC_ARM_REG_PC):#x}"
        pc = u.reg_read(UC_ARM_REG_PC)                         # behind the svc, Thumb
        assert u.reg_read(UC_ARM_REG_CPSR) & 0x20 and bytes(u.mem_read(pc - 2, 2)) == b"\x0d\xdf"
        a, n = u.reg_read(R[0]), u.reg_read(R[1])
        assert a % 32 == 0 and n % 32 == 0
        self.cc.update(range(a, a + n, 32))
        for r in (*R, UC_ARM_REG_R12):
            u.reg_write(r, 0xDEADBEEF)

    def word(self, a, f="I"):
        return struct.unpack("<" + f, self.u.mem_read(a, struct.calcsize("<" + f)))[0]

    def text(self, a):
        return bytes(self.u.mem_read(a, 200)).split(b"\0")[0].decode("latin1")

    def call(self, f, *a, sp=STACK + 0x80000):
        self.u.reg_write(UC_ARM_REG_SP, sp)
        self.u.reg_write(UC_ARM_REG_LR, API + 0x300)
        self.u.reg_write(UC_ARM_REG_CPSR, self.u.reg_read(UC_ARM_REG_CPSR) & ~0x20)
        for q, v in zip(R, a):
            self.u.reg_write(q, v & 0xFFFFFFFF)
        while True:
            self.u.emu_start(f, 0)
            at = self.u.reg_read(UC_ARM_REG_PC) & ~1
            if at == API + 0x300:
                return self.u.reg_read(R[0])
            r = [self.u.reg_read(x) for x in R]
            self.u.reg_write(R[0], self.outside(at, r) & 0xFFFFFFFF)
            f = self.u.reg_read(UC_ARM_REG_LR)

    def outside(self, at, r):
        if at == NEW:
            return self.new(r[0])
        if at == LOG:
            raise AssertionError("the firmware logs an error: " + self.text(r[2]))
        if at in (ASSERT, 0) and self.starting:                # the sensor's drivers do not exist here
            return 0
        if at == ASSERT:
            assert r[0], f"firmware assertion: {self.text(r[2])}:{r[3]} {self.text(r[1])}"
            return 0
        assert API <= at < API + 4 * len(CALLS), hex(at)
        return self.api(CALLS[(at - API) // 4], r)

    # --- the app's side ---
    def api(self, n, r):
        u = self.u
        if n == "ticks_ms":
            return self.t
        if n == "sleep_ms":
            self.t += r[0]
            self.cc.clear()                                    # the other CPU may have written meanwhile
            next(self.step, None)
        elif n == "stop_requested":
            return self.stop
        elif n == "key_is_down":
            return r[0] in self.keys
        elif n == "osd_get_fb":
            for p, v in zip(r, (720, 480, 2880)):
                if p:
                    u.mem_write(p, w32(v))
            return self.fb
        elif n == "alloc":
            a = max([POOL, *(b + s for b, s in self.blocks.items())]) + 63 & ~63
            self.blocks[a] = r[0]
            self.forbid(a + r[0], POOL + 0x1000000)            # once in this app
            return a
        elif n == "free":
            del self.blocks[r[0]]
        elif n == "file_open":
            f = self.text(r[0])
            if r[1] == 0:
                self.files[f] = b""
            if f not in self.files:
                return 0
            self.open[len(self.open) + 1] = f
            u.mem_write(r[2], w32(len(self.open)))
            return 1
        elif n == "file_write":
            self.files[self.open[r[0]]] += bytes(u.mem_read(r[1], r[2]))
            return 1
        elif n == "file_close":
            del self.open[r[0]]
        elif n == "printf":
            self.log.append(self.text(r[0]))
        elif n != "dcache_clean":
            raise AssertionError("unexpected " + n)
        return 0

    def run(self):
        u = self.u

        def wrong(uc, _k, a, *_):
            pc = uc.reg_read(UC_ARM_REG_PC)
            if APP <= pc < APP + 0x10000:
                self.stray.append(("write", hex(a), hex(pc)))
        self.forbid = lambda a, b: u.hook_add(UC_HOOK_MEM_WRITE, wrong, None, a, b - 1)
        for a, b in ((0x800, APP), (APP + 0x10000, STACK), (STACK + 0x100000, FB), (FB + 0x400000, POOL), (POOL + 0x1000000, 1 << 32)):
            self.forbid(a, b)

        def seen(uc, _k, a, n, *_):
            pc = uc.reg_read(UC_ARM_REG_PC)
            if a & ~31 not in self.cc and APP <= pc < APP + 0x10000:
                self.stray.append(("stale read", hex(a), hex(pc)))
        for lo, hi in ((0x40200000, 0x402FFFFF), (0x7FFA0000, 0x7FFFFFFF)):
            u.hook_add(UC_HOOK_MEM_READ, seen, None, lo, hi)
        self.stop, self.step = 0, self.play()
        sp = STACK + 0x40000
        u.mem_write(sp - 0x4000, b"\xC3" * 0x4000)
        self.call(APP | 1, 0x800, sp=sp)
        used = bytes(u.mem_read(sp - 0x4000, 0x4000))
        self.stack = len(used.lstrip(b"\xC3"))
        assert not self.stray, self.stray[:4]
        assert not self.open and not self.blocks, "something left open"
        return self.files.get(TXT, b"").decode()

    def play(self):
        yield from self.script(self)
        self.stop = 1

    # --- what happens to the camera ---
    def screen(self, mode):
        self.u.mem_write(GUI + 0x1000 + 0x3918, struct.pack("<H", mode))

    def live(self, on):
        for a, v in ((0x100, 3), (0x200, 4), (0x204, 480 << 16 | 720)):
            self.u.mem_write(LCD + a, w32(v if on else 0))

    def lens(self, series, number, which=0):
        raw = bytearray(128)
        raw[1], raw[2], raw[4], raw[5] = 0x50 | series, number >> 14 << 2, 0xC0 & 0 | number >> 8 & 0x3F, number & 0xFF
        self.u.mem_write(LENSES + 0xC, w32(which))
        self.u.mem_write(LENSES + 0x100 * (1 + which) + 4, bytes(raw))
        self.u.mem_write(LENSES + 0x100 * (2 - which) + 4, b"\x77" * 128)

    def adjust(self, on, value):
        self.u.mem_write(self.core + 0x31, struct.pack("<Bh", on, value))

    def record(self, i):
        return self.word(self.acc + (0x178 if i == 0x55 else 0x24 + 4 * i))

    def measure(self, d, field=12, ng=0):
        """one measurement: the chosen field is a copy of its own record, as 0x4004F724 makes it"""
        for i in (field, 0x55):
            a = self.record(i)
            self.u.mem_write(a + 0xB8, struct.pack("<hhi", d, 0, d))
            self.u.mem_write(a + 0xC8, bytes([field, 0]))
            self.u.mem_write(a + 0x20, bytes([ng]))
            self.u.mem_write(a + 0xA5, b"\1")
            self.u.mem_write(a + 0xAA, struct.pack("<H", self.rng.randrange(1, 9999)))

    def press(self, d, ms=1200, noise=2, start=None, **kw):
        self.keys.add(SWS)
        for i in range(ms // 40):
            if i % 2 == 0:
                base = start if start is not None and i < 5 else d
                self.measure(base + self.rng.randint(-noise, noise), **kw)
            yield
        self.keys.discard(SWS)
        yield from self.wait(800)

    def wait(self, ms):
        for _ in range(ms // 40):
            yield

    def round(self, d, presses=3, **kw):
        self.live(1)
        yield from self.wait(400)
        self.live(0)
        yield from self.wait(200)
        for _ in range(presses):
            yield from self.press(d, **kw)

    def box(self, fb=None):
        x, y, w, h = BOX
        m = self.u.mem_read(fb or self.fb, 720 * 480 * 4)
        return b"".join(bytes(m[(720 * j + x) * 4:(720 * j + x + w) * 4]) for j in range(y, y + h))


def main(a):
    png = Path(a.pop(a.index("--png") + 1)) if "--png" in a else None
    a = [x for x in a if x != "--png"]
    fw = Path(a[0]).read_bytes()
    with tempfile.TemporaryDirectory() as t:
        kph = card.build_app("afread", [DIR / "afread.c"], card.SLOTS["afread"], 0, 16384).replace(Path(t) / "x").read_bytes()
    results = lambda t: re.findall(r"^round .*", t, re.M)

    def picture(c, name):
        if png:
            from PIL import Image
            png.mkdir(exist_ok=True)
            Image.frombytes("RGBA", (720, 480), bytes(c.u.mem_read(c.fb, 720 * 480 * 4))).convert("RGB").resize((1440, 960), 0).save(png / f"{name}.png")

    def fill_lines(c):
        v = []
        for e in range(2):
            for n in [96] * 10 + [32] * 6 + [70] * 10 + [42] * 4:
                side = len(v)
                v += [int(3000 + 9000 * (abs((i - 20 - side % 7) % 31 - 15) / 15) ** 2 + 400 * e) for i in range(n)]
        c.u.mem_write(c.lines, struct.pack("<4040H", *v))
        return v

    def three_rounds():
        """-12 units with +3 in use: 3 + 12 / 2.5 = 7.8"""
        def script(c):
            fill_lines(c)
            c.adjust(1, 3)
            c.lens(8, 0x2FD)
            yield from c.press(40)                             # before the first live view: a reading, not a round
            for k in range(3):
                yield from c.round(-12, start=-13)
                if k == 2:
                    picture(c, "three_rounds")
        c = Camera(kph, fw, script)
        t = c.run()
        got = results(t)
        assert "focus in live view" in t[:400]
        assert len(got) == 9 and re.match(r"round 1, press 1: \+(7\.[48]|8\.2) so far", got[0]), got
        assert got[-1].startswith("round 3, press 3: set +8, spread 0."), got
        assert "in use 3  lens 8/765  50 mm" in t and "MOVED" not in t, t[:900]
        assert re.search(r"field 12  reading -1[123]  \(-14\.\.-10, n 1\d, first -1[1-5]\)", t), t[:900]
        assert c.files[BIN] == bytes(c.u.mem_read(c.lines, 8080))
        print(f"   stack {c.stack} bytes\n   " + got[-1])
        assert c.stack < 5000

    def same_numbers():
        """all 85 fields, the correction and the lens as the firmware's own functions see them"""
        want = {}

        def script(c):
            for i in range(85):
                v = c.rng.randint(-3000, 3000)
                c.u.mem_write(0x400, struct.pack("<hhi", v, 0, v))
                cpu = c.u.context_save()
                c.call(0x40053A5C, c.acc, 0x400, i, 1, sp=STACK + 0x90000)
                c.u.context_restore(cpu)
                want[i] = v
            for which, (s, n) in enumerate(((15, 0x3FFF), (3, 0xC123))):
                c.lens(s, n, which)
                yield from c.press(-7, field=33)
                want[33] = None
        c = Camera(kph, fw, script)
        t = c.run()
        rows = dict(re.findall(r"(\d+):(-?\d+)/", t[t.index("\n0:"):t.index("t ", t.index("\n0:"))]))
        assert len(rows) == 85 and all(int(rows[str(i)]) == v for i, v in want.items() if v is not None)
        assert all(struct.unpack("<h", w32(c.call(0x4004FEE4, c.acc, i, 1))[:2])[0] == int(rows[str(i)]) for i in range(85) if i != 33)
        keys = re.findall(r"lens (\d+)/(\d+)", t)
        for which, (s, n) in enumerate(((15, 0x3FFF), (3, 0xC123))):
            c.lens(s, n, which)
            info, svc = 0x52040000, 0x52050000
            c.call(0x4072A1C0, info)
            c.call(0x4072A2B4, LENSES, info)
            c.call(0x40731B88, svc, info)
            assert (c.word(svc + 0x58E8, "B"), c.word(svc + 0x58EA, "H")) == (s, n) == tuple(map(int, keys[which])), (keys, s, n)

    def steps():
        """the camera's own code turns the setting into 2.5 units a step (0x400981F0 -> 0x40097FC4)"""
        c = Camera(kph, fw)
        p = c.new(0x80)
        c.u.mem_write(p + 0x10, w32(c.core))
        got = []
        for v in range(-30, 31):
            c.adjust(1, v)
            c.u.reg_write(UC_ARM_REG_SP, STACK + 0x80000)
            c.u.reg_write(R[0], p)
            c.u.emu_start(0x400981F0, 0x40098240)
            got.append(struct.unpack("<i", w32(c.u.reg_read(R[1])))[0])
        assert got == [int(v * 10 / 4) for v in range(-30, 31)], got
        c.adjust(0, 5)
        assert c.call(0x400981F0, p) == 0

    def lines():
        """where each field begins in the sensor's lines (0x400A469C) lies in the line that the app draws"""
        src = (DIR / "afread.c").read_text()
        body = src[src.index("static uint32_t line_of"):]
        body = body[:body.index("\n}\n") + 3]
        test = DIR / "afread_test.c"
        test.write_text("#include <stdint.h>\n" + body + "__attribute__((section(\".text.entry\"))) uint32_t app_main(uint32_t f) "
                        "{ uint32_t h, l = line_of(f, &h); return l << 8 | h; }\n")
        try:
            img = card.build_app("afread_test", [test], 0x49F00000).read_bytes()
        finally:
            test.unlink()
            (DIR / "afread_test.kphb").unlink(missing_ok=True)
        c = Camera(kph, fw)
        c.u.mem_map(0x49F00000, 0x10000)
        c.u.mem_write(0x49F00000, img[32:32 + struct.unpack_from("<I", img, 12)[0]])
        for f in range(85):
            at, second = ((c.call(0x400A469C, c.wave, f, e) - c.lines) // 2 for e in (0, 1))
            ref = (c.call(0x400A494C, c.wave, f, 0) - c.lines) // 2
            r = c.call(0x49F00001, f)
            line, half = r >> 8, r & 0xFF
            assert second == at + 2020 and ref == at + half and line <= at < line + half, (f, at, ref, line, half)

    def off_and_beyond():
        def script(c):
            c.adjust(0, 7)
            for _ in range(3):
                yield from c.round(-40, presses=1)
            c.adjust(1, -10)
            for _ in range(3):
                yield from c.round(0, presses=2, noise=0)
        t = Camera(kph, fw, script).run()
        got = results(t)
        assert "in use 0 (off)" in t and got[2].startswith("round 3, press 1: BEYOND +-10: +16"), got
        assert got[-1].startswith("round 6") and "no lens data" in t, got      # the mean of +16 and -10

    def moved():
        def script(c):
            yield from c.round(0, start=80, presses=1)
        t = Camera(kph, fw, script).run()
        assert "LENS MOVED?" in t

    def other_lens():
        def script(c):
            c.lens(3, 100)
            yield from c.round(-10)
            c.lens(3, 101)
            yield from c.press(-10)
            yield from c.round(-20)
        got = results(Camera(kph, fw, script).run())
        assert len(got) == 6 and re.match(r"round 1, press 1: \+(7\.[26]|8\.[048]) ", got[3]), got

    def nothing_new():
        """the AF processor does not measure: no number, no round"""
        def script(c):
            c.measure(5)
            yield from c.round(0, presses=0)
            c.keys.add(SWS)
            yield from c.wait(2000)
            c.keys.discard(SWS)
            yield from c.wait(1000)
        assert Camera(kph, fw, script).run() == ""

    def screen():
        """the box goes away and the camera's picture is back; what the camera drew meanwhile stays"""
        def script(c):
            before = c.box()
            fill_lines(c)
            yield from c.press(-30, ng=1)
            assert c.box() != before
            picture(c, "low_contrast")
            c.u.mem_write(FB + (720 * 200 + 300) * 4, w32(0xFF123456) * 20)
            yield from c.wait(7000)
            now = c.box()
            at = (416 * 96 + 148) * 4
            assert now[:at] == before[:at] and now[at:at + 80] == w32(0xFF123456) * 20 and now[at + 80:] == before[at + 80:]
            c.u.mem_write(FB + (720 * 200 + 300) * 4, before[at:at + 80])
            for key in (MENU, OK):                             # a key: at once
                yield from c.press(5)
                assert c.box() != before
                c.keys.add(key)
                yield from c.wait(120)
                assert c.box() == before
                c.keys.discard(key)
            yield from c.press(5)
            c.fb = FB + 0x200000                               # the camera turns to its other buffer
            other = c.box()
            yield from c.wait(400)
            assert c.box(FB) == before and c.box() != other
            c.screen(0x22)                                     # another screen of the camera
            yield from c.wait(120)
            assert c.box() == other
            c.screen(1)
            yield from c.press(5)                              # stopped while it is shown
            self.update(before=other)
        self = {}
        c = Camera(kph, fw, script)
        c.run()
        assert c.box() == self["before"]

    def no_data():
        c = Camera(kph, fw, lambda c: c.wait(400), build=False)
        assert "not where it should be" in c.run() and c.t == 0
        c = Camera(kph, fw, lambda c: c.wait(400))
        c.u.mem_write(c.acc + 0x178, w32(0x12345678))
        assert "not where it should be" in c.run() and c.t == 0
        c = Camera(kph, fw, lambda c: c.wait(400), wrong=True)
        assert c.run() == "" and "another firmware" in c.log[0]

    cases = {f.__name__: f for f in (three_rounds, same_numbers, steps, lines, off_and_beyond, moved, other_lens, nothing_new, screen, no_data)}
    for name in a[1:] or cases:
        print(name, flush=True)
        cases[name]()
    print("all good")


if __name__ == "__main__":
    main(sys.argv[1:])
