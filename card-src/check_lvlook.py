#!/usr/bin/env python3
"""lvlook.c together with the camera's firmware code, in the ARM emulator of agent-fast/check_unit.py.
Real firmware code: the resize task's message handler, the resize function that keeps the unit or lets it go (0x403BCD04), and all that
our runs call. Imitated: who owns the unit (taking it twice, running without owning it and giving it back twice are errors here; on a
camera the first would wait for ever), the picture, the live view's messages, the clock. It cannot show times, nor whether a
camera's unit starts again in time for its next picture.
Needs: pip install unicorn numpy; LLVM; the main program of firmware 1.31 (tools/build_looks.py unpacks it); an .IIP file.

    python3 card-src/check_lvlook.py main.bin Pnn.IIP [CASE ...]
"""
import importlib.util
import re
import struct
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR.parent / "agent-fast"))
import check_unit as cu
from check_unit import API, DRV, LOW, NAMES, R, SLOTS, w32
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_SP

spec = importlib.util.spec_from_file_location("card_build", DIR / "build.py")
card = importlib.util.module_from_spec(spec)
spec.loader.exec_module(card)

BASE = card.SLOTS["lvlook"]
LV, MSG, CFG, SRC, DST, TO, SERVICE, RESIZER = (0x520A0000, 0x520B0000, 0x520B0100, 0x520B0200, 0x520B0300, 0x520B0400, 0x520C0000, 0x520D0000)
TASK, TASK_TABLE, L1 = SERVICE + 8, 0x40E1C9A8, 0x520E0000
LCD, BUSY, TIMER = 0x200C4000, 0x200800D4, 0x2C011064
SCREENS, PITCH = 0x58000000, 1920
FILE, FILMS = "C:\\KPHB\\LVLOOK.TXT", "C:\\KPHB\\FILMS\\P06.IIP"
TAKE, START, RESTART, RELEASE, PART, FREE = 0x404597D4, cu.START, 0x4045A15C, cu.RELEASE, 0x4045A5E8, 0x40743D38
# parts that set the unit's registers for the camera's own picture, and its trace
NOTHING = (RESTART, PART, 0x4045B654, 0x4045B5E8, 0x4042245C, 0x4050CC20, 0x40729C4C, 0x40729D38)
WAIT, SET, CLEAR, FLAG_END = 0x40741154, 0x40741084, 0x407410EC, 0x40740D18
RUN_US, FRAME = 900, 33333
cu.build = SimpleNamespace(BASE=BASE, API=0)
NAMES.extend(["key_is_down", "stop_requested", "listener"])
DONE_PICTURE, DONE_END = 0x20F0003, 0x20F0006


class Camera(cu.Camera):
    def __init__(self, kph, fw, stop, height=480, leave=(), timer=True, beside=False, other=(), mute=False, at=(), keep=25, **kw):
        self.us, self.stop, self.leave, self.beside, self.other = 0, stop, list(leave), beside, set(other)
        self.at, self.keep = sorted(at, key=lambda e: e[0]), keep
        self.owner, self.started, self.next, self.count, self.deep = None, False, 0, 0, 0
        self.live, self.spare, self.events, self.shots, self.on, self.phase, self.times = {}, {}, [], [], True, 0, []
        self.flags, self.busy, self.in_task, self.kept, self.mute = {}, 0, False, False, mute
        super().__init__(kph, fw, **kw)
        u = self.u
        self.live.clear()
        for a in (TAKE, *NOTHING, WAIT, SET, CLEAR, FLAG_END, FREE):
            u.mem_write(a, w32(fw_word(fw, a)))                # the app compares some of these: they stay as they are
            u.hook_add(UC_HOOK_CODE, lambda uc, *_: uc.emu_stop(), None, a, a)
            self.stops.add(a)
        u.mem_write(0x40740E74, w32(fw_word(fw, 0x40740E74)))
        u.mem_write(RELEASE, w32(fw_word(fw, RELEASE)))
        u.mem_write(0x40982BC0, w32(0xE8BD8070))               # L2, a range: back at once
        at = lambda n: API + 4 * NAMES.index(n)
        u.mem_write(0x800, w32(2, 0x74, *(API + 4 * i for i in range(18)), 0, at("key_is_down"), 0, L1, 0, 0, 0, at("stop_requested"), 0))
        u.mem_map(0x2C000000, 0x100000)
        u.mem_write(L1 + 0x2C0 * 4, w32(0x2C000C02 if timer else 0))
        u.mem_write(0x410037CC, b"\1")
        u.mem_write(0x410543E8 + 4, w32(LV))
        u.mem_write(0x410848F6, b"\6")
        u.mem_write(LV + 0x9B8, w32(0x708002))
        u.mem_write(LV + 0x9E4, w32(TASK))
        u.mem_write(SERVICE, w32(0x40E1C970))
        u.mem_write(TASK, w32(TASK_TABLE))
        u.mem_write(SERVICE + 0x3C, w32(RESIZER))
        u.mem_write(RESIZER + 0x34, w32(LOW))
        u.mem_write(TO, w32(TO + 0x10))
        u.mem_write(TO + 0x18, w32(at("listener")))
        for a, v in ((0x100, 3), (0x200, 4), (0x240, PITCH)):
            u.mem_write(LCD + a, w32(v))
        for a, f in ((LCD + 0x204, lambda: w32(480 << 16 | 720 if self.on else 0)), (TIMER, lambda: w32(-27 * self.us))):
            u.hook_add(UC_HOOK_MEM_READ, self.reading, (a, f), a, a + 3)
        self.height = height
        self.size = PITCH * 480 * 3 // 2
        u.mem_map(SCREENS, 0x1000000)
        self.screen = [SCREENS + (i * 960 if beside else i * 0x200000) for i in range(2 if beside else 4)]
        self.rng = np.random.default_rng(5)
        self.pictures = [self.rng.integers(0, 256, (720, 720), "u1") for _ in self.screen]

    def put(self, a, data):
        pass

    def reading(self, uc, _k, _a, _n, _v, what):
        self.us += 1
        uc.mem_write(what[0], what[1]())

    def picture(self, ctx, i):                                 # the screen's memory is allowed too
        self.blocks[SCREENS] = 0x1000000
        try:
            return super().picture(ctx, i)
        finally:
            del self.blocks[SCREENS]

    # --- who has the unit ---
    def set_owner(self, who):
        self.owner = who
        self.u.mem_write(LOW + 0xB0, bytes([who is not None]))
        if who is None:
            self.started = False
        self.u.mem_write(BUSY, w32(self.started))

    def outside(self, at, r):
        ours = self.owner == "look"
        if at == TAKE:
            assert self.in_task, "taken in our own task"
            assert self.owner is None, f"waits for ever: {self.owner} has the unit"
            self.set_owner("look" if r[1] else "view")
            return 0
        if at == START:
            assert self.owner and not self.started
            self.started = True
            self.set_owner(self.owner)
            if ours:
                self.runs += 1
                assert self.runs == self.finished + 1
                if self.answer(self.runs):
                    self.work()
                    self.busy, self.listener = self.us + RUN_US, r[1]
                else:
                    self.wires, self.busy = [], None
            return 0
        if at == RESTART:
            assert self.owner == "view" and self.started, "goes on without having the unit"
        if at == PART:
            assert self.owner == "view"
        if at == RELEASE:
            assert self.owner, "given back twice"
            if ours:
                super().outside(at, r)
            self.set_owner(None)
            if self.count in self.other and not ours:
                self.set_owner("somebody else")                 # a still picture, for a moment
            return 0
        if at == CLEAR:
            self.flags[r[0]] = 0
            return 0
        if at == SET:
            self.flags[r[0]] = 1
            return 0
        if at == WAIT:
            if r[0] == RESIZER + 0x40:                         # the camera's own picture
                self.draw()
                return 1
            assert ours and r[3] == 500 and r[2] == 0
            if self.busy is None:
                self.us += 500_000
                return 0
            self.us = max(self.us, self.busy)
            self.inner(self.words(self.words(self.listener, "I")[0] + 8, "I")[0], self.listener, 0x3080001, 0, sp=cu.STACK + 0x70000)
            assert self.flags[r[0]] == 1
            return 1
        if at in NOTHING or at == FLAG_END:
            return 0
        if at == FREE:
            self.spare.setdefault(self.live.pop(r[0]), []).append(r[0])
            return 0
        if at in cu.NEW:
            a = self.spare[r[0]].pop() if self.spare.get(r[0]) else super().outside(at, r)
            self.live[a] = r[0]
            return a
        return super().outside(at, r)

    def inner(self, *a, sp):
        c, old = self.u.context_save(), self.u.reg_read(UC_ARM_REG_SP)
        self.call(*a, sp=sp)
        self.u.context_restore(c)
        assert self.u.reg_read(UC_ARM_REG_SP) == old

    # --- the live view ---
    def draw(self):
        y, c = self.words(DST + 4, "2I")
        p = self.pictures[self.count % len(self.screen)]
        self.set_plane(y, PITCH, p[:self.height])
        self.set_plane(c, PITCH, p[480:480 + self.height // 2])
        self.us += 9000

    def message(self, what, arg, answer):
        """into the resize task, as its main loop does; on a stack of its own, 4 KB"""
        sp = cu.STACK + 0x60000
        self.u.mem_write(sp - 0x2000, b"\xC3" * 0x2000)
        self.u.mem_write(MSG, w32(0, TO, CFG, what, arg))
        self.events.clear()
        self.in_task = True
        self.inner(self.words(self.words(TASK, "I")[0] + 12, "I")[0], TASK, MSG, sp=sp)
        self.in_task = False
        assert self.events == [(answer, arg)], self.events
        used = bytes(self.u.mem_read(sp - 0x2000, 0x2000))
        self.deep = max(self.deep, len(used.lstrip(b"\xC3")))

    def frame(self):
        k = self.count % len(self.screen)
        y = self.screen[k]
        pic = lambda w, h, pitch, y, c: struct.pack("<4B3I6HB3x", 2, 0, 0, 0, y, c, 0, w, h, pitch, 480, 0, 0, 2)
        self.u.mem_write(SRC, pic(1440, 960, 1472, 0x5C000000, 0x5C200000))
        self.u.mem_write(DST, pic(720, self.height, PITCH, y, y + PITCH * 480))
        cfg = bytearray(0x64)
        struct.pack_into("<2I", cfg, 0, SRC, DST)
        cfg[0x2C], cfg[0x34], cfg[0x38], cfg[0x39] = 1, 1, self.phase, 4     # as a KP reported them
        self.u.mem_write(CFG, bytes(cfg))
        self.message(0x708002, 77, DONE_PICTURE)
        assert self.words(CFG + 0x38, "B")[0] == self.phase and self.words(MSG + 4, "I")[0] == TO, "not put back"
        assert self.owner in ("view", None, "somebody else") or self.busy is None, self.owner
        self.phase, self.kept = 1, True
        got = np.concatenate([self.plane(y, PITCH, 720, 480), self.plane(y + PITCH * 480, PITCH, 720, 240)])
        self.times.append(self.us)
        self.shots.append((self.count, self.runs, got if self.count % self.keep == 0 or len(self.shots) < 4 else None))
        self.count += 1
        if self.owner == "somebody else":
            self.set_owner(None)

    def switch(self, on):
        if not on and self.kept:                               # the camera ends its live view
            self.message(0x708005, 78, DONE_END)
            assert self.owner is None, "the unit was not given back"
            self.kept, self.phase = False, 0
        self.on = on

    def api(self, n, r):
        if n == "listener":
            assert r[0] == TO and self.in_task
            self.events.append((r[1], r[2]))
            return 0
        if n == "sleep_ms":
            to = self.us + 1000 * r[0]
            while self.next <= to:
                self.us = max(self.us, self.next)
                self.next = max(self.next + FRAME, self.us)
                while self.at and self.us >= self.at[0][0]:
                    self.at.pop(0)[1](self)
                if self.leave and self.us >= self.leave[0]:
                    self.switch(not self.on)
                    self.leave.pop(0)
                if self.on and self.owner != "look" and not self.mute:
                    self.frame()
                elif self.on and self.us > 60_000_000:
                    raise EOFError
            self.us = max(self.us, to)
            return 0
        self.us += 3
        if n == "ticks_ms":
            return self.us // 1000
        if n == "stop_requested":
            return self.stop(self.us)
        if n == "file_delete":
            self.files.pop(self.text(r[0]), None)
            return 1
        return super().api(n, r)

    def start(self):
        try:
            self.call(BASE + self.d | 1, 0x800, sp=cu.STACK + 0x40000)
        except EOFError:
            return self.files[FILE].decode()
        assert self.words(TASK, "I")[0] == TASK_TABLE, "the camera's table was not put back"
        assert not self.open and not self.blocks and not self.live and not self.stray, (self.open, self.blocks, self.stray[:4])
        for _ in range(3):                                     # and the live view goes on, and ends, without us
            if self.on:
                self.frame()
        self.switch(False)
        return self.files[FILE].decode()


def fw_word(fw, a):
    return struct.unpack_from("<I", fw, a - 0x40000000)[0]


def another(iip):
    """a different look with a good checksum"""
    b = bytearray(iip)
    b[16 + 288:16 + 288 + 256] = bytes(255 - v for v in b[16 + 288:16 + 288 + 256])
    h = 2166136261
    for v in b[16:]:
        h = (h ^ v) * 16777619 & 0xFFFFFFFF
    b[12:16] = w32(h)
    return bytes(b)


def one_pass(iip, lut_sum=None):
    """its first branch as a Pnn.LV1 file"""
    body = iip[16:16 + 72] + iip[304:304 + 1536]
    h = 2166136261
    for v in body:
        h = (h ^ v) * 16777619 & 0xFFFFFFFF
    return struct.pack("<4sHHII", b"KPXU", 1, 1, struct.unpack_from("<I", iip, 8)[0] if lut_sum is None else lut_sum, h) + body


def weaker(iip, pct):
    """at this strength, as the app should do it"""
    b = bytearray(iip)
    m = np.frombuffer(b, "<i2", 4 * 36, 16).reshape(4, 3, 12)
    m[:, 2] = (m[:, 2].astype("i8") * pct * 42949673 + (1 << 31)) >> 32
    return bytes(b)


def graded(p, iip, branches, h=480):
    """the picture p (rows of Y, then of CbCr) with the look: even rows and odd rows of Y each on their own"""
    m = np.frombuffer(iip, "<i2", 4 * 36, 16).reshape(4, 3, 12).astype("i4")
    curve = np.frombuffer(iip, "u1", 4 * 6 * 256, 16 + 288).reshape(4, 6, 256).astype("i4")
    out = p.copy()
    C = p[480:480 + h // 2].reshape(h // 2, 360, 2).repeat(2, 1).astype("i4")
    for f in range(2):
        src = np.dstack([p[f:h:2].astype("i4"), C])
        acc = src
        for b in range(branches):
            mul = lambda k, v: np.stack([(v * m[b, k, 4 * i:4 * i + 3]).sum(-1) + m[b, k, 4 * i + 3] * 128 + 2048 >> 12 for i in range(3)], -1)
            v = src
            for k in range(2):
                v = np.clip(mul(k, v), 0, 255)
                v = np.stack([curve[b, 3 * k + i][v[..., i]] for i in range(3)], -1)
            acc = np.clip(acc + mul(2, v), 0, 255)
        out[f:h:2] = acc[..., 0]
    out[480:480 + h // 2] = acc[:, ::2, 1:].reshape(h // 2, 720)
    return out


def main(a):
    fw, iip = Path(a[0]).read_bytes(), Path(a[1]).read_bytes()
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "lvlook.c"
        src.write_text((DIR / "lvlook.c").read_text().replace("../agent-fast/", f"{DIR.parent}/agent-fast/"))
        card.DIR = Path(d)
        kph = card.build_app("lvlook", [src], BASE, 0, card.CARD["lvlook"][1], ["-DSTAGE_MS=300u", "-DREPORT_MS=1000u"]).read_bytes()

    def new(seconds=12, look=True, **kw):
        c = Camera(kph, fw, lambda us: us > seconds * 1e6, **kw)
        c.files[FILE] = b"an older, longer report\r\n" * 200
        if look:
            c.files[FILMS] = iip
        return c

    def whole(text):
        assert text.endswith("stopped, the live view is as before\r\ndone\r\n") and "stays on" in text, text

    def compare(c, h):
        """every picture that was kept, at the moment it goes to the screen -> with how many branches"""
        last, seen, rows = 0, set(), [*range(h), *range(480, 480 + h // 2)]
        for n, runs, got in c.shots:
            k, last = (runs - last) // 2, runs
            p = c.pictures[n % len(c.screen)]
            assert 0 <= k <= 4
            if got is not None:
                seen.add(k)
                assert (got == (graded(p, iip, k, h) if k else p))[rows].all(), f"picture {n}, {k} branches"
                assert not np.delete(got, rows, 0).any(), "wrote outside the picture"
        return seen

    def good():
        c = new()
        text = c.start()
        print(text)
        whole(text)
        assert "look: " + FILMS in text and text.count("unit in use after letting go: 0 of") == 2 and "picture 720 x 480 at 0, 0" in text
        assert "DOES NOT FIT" not in text and "did not fit" not in text and "by others" not in text
        seen = compare(c, 480)
        assert seen >= {0, 4} and {(b[1] - a[1]) // 2 for a, b in zip(c.shots, c.shots[1:])} == {0, 4}, seen
        assert c.shots[-1][1] == c.shots[-3][1], "graded after the end"
        print("   pictures compared:", sum(s[2] is not None for s in c.shots), "stack of the camera's task:", c.deep, "of 4096")
        assert c.deep < 3000

    def stock_stack():                                         # how much the camera itself needs there, without what is imitated
        c = new(seconds=0.5)
        c.start()
        print("   stack without us:", c.deep)

    def ends():                                                # live view off and on again in the middle of it, twice
        c = new(20, leave=[3_500_000, 5_000_000, 14_000_000, 15_000_000])
        text = c.start()
        whole(text)
        assert "  interrupted\r\n" in text and c.runs == c.finished

    def off_at_the_end():
        c = new(14, leave=[12_000_000])
        whole(c.start())

    def others():                                              # a still takes the unit as soon as it is free
        c = new(other=range(0, 1000, 3))
        text = c.start()
        whole(text)
        assert int(re.search(r"by others: (\d+)", text)[1]) > 0

    def silent():
        c = new(answer=lambda n: n != 21)
        text = c.start()
        assert "THE UNIT DID NOT ANSWER" in text and c.runs == 21 and c.finished == 20 and c.blocks, text

    def made_up():
        text = new(look=False).start()
        whole(text)
        assert "look: no file " + FILMS in text and "with the look 0, late" in text, text

    def switching():                                           # preset, set, strength, custom set, 3D LUTs off, while the live view runs
        two, path = another(iip), lambda d, n: f"C:\\KPHB\\{d}\\P{n:02}.IIP"
        preset = lambda n: lambda c: c.u.mem_write(0x410848F6, bytes([n]))
        def put(name, data):
            return lambda c: c.files.update({"C:\\KPHB\\" + name: data})
        s = 1_000_000
        plan = [(7 * s, preset(7), two), (9 * s, put("STYLE.CFG", b"modern 100\r\n"), iip), (12 * s, put("STYLE.CFG", b"modern 50\r\n"), weaker(iip, 50)),
                (15 * s, put("STYLE.CFG", b"stock 100\r\n"), None), (18 * s, put("STYLE.CFG", b"custom 100\r\n"), two),
                (21 * s, put("LUT.OFF", b""), None), (24 * s, lambda c: c.files.pop("C:\\KPHB\\LUT.OFF"), two), (27 * s, preset(9), None)]
        c = new(29, at=[e[:2] for e in plan], keep=6)
        c.files.update({path("FILMS", 7): two, path("MODERN", 7): iip, path("LUTS", 3): two,
                        "C:\\KPHB\\CUSTOM.CFG": b"100 101 102 103 104 105 106 303 108 009 110 111\r\n"})
        text = c.start()
        whole(text)
        rows, now, old, last, hits = [*range(720)], iip, iip, 0, 0
        for (n, runs, got), t in zip(c.shots, c.times):
            k, last = (runs - last) // 2, runs
            passed = [e for e in plan if e[0] <= t]
            now, old = (passed[-1][2] if passed else iip), (passed[-2][2] if len(passed) > 1 else iip)
            settled = not passed or t - passed[-1][0] > 2.6 * s
            if t < 6.5 * s or t > 28.9 * s:                    # measuring; the end
                continue
            assert k in ({4 if now else 0} if settled else {4 if x else 0 for x in (now, old)}), (n, t, k)
            if got is not None:
                p = c.pictures[n % len(c.screen)]
                fine = [(got == (graded(p, x, 4) if x else p))[rows].all() for x in ((now,) if settled else (now, old))]
                assert any(fine), f"picture {n} at {t} us is neither the old nor the new look"
                hits += 1
        assert text.count(", loaded in ") == len(plan), text
        print("   pictures compared:", hits)

    def one():                                                 # a file for one pass; then a preset whose file is for another LUT
        c = new(9, at=[(7_000_000, lambda c: c.u.mem_write(0x410848F6, b"\7"))])
        c.files.update({FILMS[:-3] + "LV1": one_pass(iip), FILMS.replace("P06", "P07"): iip, FILMS.replace("P06.IIP", "P07.LV1"): one_pass(iip, 5)})
        text = c.start()
        whole(text)
        assert "P06.IIP 100 %, passes 1" in text and "P07.IIP 100 %, passes 4" in text, text
        seen = compare(c, 480)
        n = [(b[1] - a[1]) // 2 for a, b in zip(c.shots, c.shots[1:])]
        assert seen >= {0, 1, 4} and sorted(set(n)) == [0, 1, 4] and n.index(4) > n.index(1), (seen, set(n))

    def strips():                                              # 16:9 in the middle
        c = new(height=404)
        whole(c.start())
        assert compare(c, 404) >= {0, 4}

    def side_by_side():
        c = new(beside=True)
        seen = []
        keep = c.picture
        c.picture = lambda ctx, i: seen.append(keep(ctx, i)) or seen[-1]
        whole(c.start())
        assert {s[2] for s in seen} == {704}

    def no_timer():
        text = new(timer=False).start()
        whole(text)
        assert "1 ms only" in text

    def refusals():
        for kw, say in (({"wrong_fw": True}, "is not 1.31"), ({"service": False}, "is not 1.31"), ({"room": 1000}, "No memory")):
            text = new(**kw).start()
            assert say in text and "nothing done" in text, text
        text = new(mute=True).start()
        assert "does not make its pictures the way" in text and "battery" not in text, text
        c = new()
        c.u.mem_write(LV + 0x9B8, w32(1))
        assert "not what was expected: nothing done" in c.start()

    cases = {f.__name__: f for f in (good, stock_stack, ends, off_at_the_end, others, silent, made_up, one, switching, strips, side_by_side, no_timer, refusals)}
    for n in a[2:] or cases:
        cases[n]()
        print("ok", n, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
