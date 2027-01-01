#!/usr/bin/env python3
"""lvtime.c together with the camera's firmware code, in the ARM emulator of agent-fast/check_unit.py.
Clock, live view, the camera's own use of the unit and the unit's speed are imitated with known numbers; the report must give
these numbers back. It says nothing about how fast a real camera is.
Needs: pip install unicorn numpy; LLVM; the main program of firmware 1.31 (tools/build_looks.py unpacks it).

    python3 card-src/check_lvtime.py main.bin [CASE ...]
"""
import importlib.util
import re
import struct
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR.parent / "agent-fast"))
import check_unit as cu
from check_unit import API, DRV, HW, LOW, NAMES, SLOTS, w32
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ

spec = importlib.util.spec_from_file_location("card_build", DIR / "build.py")
card = importlib.util.module_from_spec(spec)
spec.loader.exec_module(card)

BASE, VSYNC, FREE = card.SLOTS["lvtime"], 16672, 0x40743D38          # us, 59.98 per second
OWN = (4000, 3000)                                             # the camera's resize: from, for; us in each frame
FIXED, PER_ROW = 300, 4                                        # our runs, us (768 wide)
LV, LCD, BUSY, TIMER, L1 = 0x520A0000, 0x200C4000, 0x200800D4, 0x2C011064, 0x520B0000
FILE = "C:\\KPHB\\LVTIME.TXT"
RUNS = [0, 1, 2, 3, 4, 1, 1, 0]
cu.build = SimpleNamespace(BASE=BASE, API=0)
NAMES.extend(["key_is_down", "stop_requested"])


class Asleep(Exception):
    pass


class Camera(cu.Camera):
    def __init__(self, kph, fw, frames, timer=True, press=0, leave=0, stop=lambda us: False, slow=1, taken=None, hang=False, **kw):
        self.frames, self.us, self.done_at, self.timer_reads, self.long, self.live, self.spare = frames, 0, None, 0, 0, {}, {}
        self.press, self.leave, self.stop, self.slow, self.pressed = press, leave, stop, slow, 0   # press, leave: at which run
        self.taken_from, self.hang = taken, hang               # us from which the busy bit stays set; the run call never returns
        super().__init__(kph, fw, **kw)
        self.files[FILE] = b"an older, longer report\r\n" * 200
        u = self.u
        self.live.clear()                                      # what the driver object itself needed stays
        u.mem_write(FREE, w32(0xEAFFFFFE))
        u.hook_add(UC_HOOK_CODE, lambda uc, *_: uc.emu_stop(), None, FREE, FREE)
        at = lambda n: API + 4 * NAMES.index(n)
        u.mem_write(0x40982BC0, w32(0xE8BD8070))                # L2, a range: back at once
        u.mem_write(0x800, w32(2, 0x74, *(API + 4 * i for i in range(18)), 0, at("key_is_down"), 0, L1, 0, 0, 0, at("stop_requested"), 0))
        u.mem_map(0x2C000000, 0x100000)
        u.mem_write(L1 + 0x2C0 * 4, w32(0x2C000C02 if timer else 0))
        u.mem_write(0x410037CC, b"\1")
        u.mem_write(0x410543E8 + 4, w32(LV))
        for a, v in ((0x100, 3), (0x200, 4), (0x240, 1920)):
            u.mem_write(LCD + a, w32(v))
        for a, f in ((LV + 0x7E8, lambda: w32(self.us // VSYNC & 0xFFFF)), (LCD + 0x210, lambda: w32(0x60000000 + self.us // VSYNC % 4 * 0x100000)),
                     (LCD + 0x204, lambda: w32(480 << 16 | 720 if not self.leave or self.runs < self.leave else 0)), (BUSY, lambda: w32(self.own() or self.done_at is not None)),
                     (TIMER, lambda: w32(-27 * self.us - 12345))):
            u.hook_add(UC_HOOK_MEM_READ, self.reading, (a, f), a, a + 3)

    def put(self, a, data):                                    # the agent's own variables: not here
        pass

    def reading(self, uc, _k, _a, _n, _v, what):
        self.us += 3                                           # looking takes time
        self.timer_reads += what[0] == TIMER
        uc.mem_write(what[0], what[1]())

    def own(self):
        return self.always() or OWN[0] <= self.us % VSYNC < OWN[0] + OWN[1]

    def always(self):
        return self.taken_from is not None and self.us >= self.taken_from

    def outside(self, at, r):
        if at == 0x404597D4:                                   # the unit for itself: waits for a clear busy bit, without a limit
            assert r[1] == 1, "not for itself"
            if self.hang:
                raise Asleep
            assert not self.always(), "the run call waits for ever"
            if self.own():
                self.us += OWN[0] + OWN[1] - self.us % VSYNC
        if at == FREE:
            self.spare.setdefault(self.live.pop(r[0]), []).append(r[0])
            return 0
        if at in cu.NEW:
            a = self.spare[r[0]].pop() if self.spare.get(r[0]) else super().outside(at, r)
            self.live[a] = r[0]
            return a
        if at != cu.START:
            return super().outside(at, r)
        self.runs += 1
        assert self.runs == self.finished + 1
        ctx = next(x for x in range(self.base(), self.base() + 64, 4) if self.words(x + 0x30, "I")[0] == self.wires[-1][2])
        w, h = self.picture(ctx, 0)[2:4]
        frame = self.calls // self.kind
        if frame in (0, self.frames - 1):
            self.work()
        self.wires = []
        self.calls += 1
        if self.answer(self.runs):
            self.done_at, self.listener = self.us + (FIXED + PER_ROW * h) * self.slow, r[1]
        return 0

    def base(self):
        return (max(self.blocks) + 63) & ~63

    def api(self, n, r):
        self.us += 1000 * r[0] if n == "sleep_ms" else 3
        self.t = self.us // 1000
        if n == "sleep_ms":
            self.long += r[0] >= 1000
            if self.long > 5:
                raise Asleep
        if self.done_at is not None and self.us >= self.done_at:
            self.done_at = None
            c, sp = self.u.context_save(), self.u.reg_read(cu.UC_ARM_REG_SP)
            self.call(self.words(self.words(self.listener, "I")[0] + 8, "I")[0], self.listener, 0x3080001, 0, sp=cu.STACK + 0x70000)
            self.u.context_restore(c)
        if n == "ticks_ms":
            return self.t
        if n == "sleep_ms":
            return 0
        if n == "key_is_down":
            assert r[0] in (0x1F, 0x21)
            if self.press and self.runs >= self.press:
                self.pressed = self.pressed or self.us
                return self.us < self.pressed + 400_000
            return 0
        if n == "stop_requested":
            return self.stop(self.us)
        if n == "file_delete":
            self.files.pop(self.text(r[0]), None)
            return 1
        if n == "file_open" and r[1] == 0:
            assert self.text(r[0]) not in self.files, "a new file over an old one keeps the old one's end"
        if n == "file_write":
            text = bytes(self.u.mem_read(r[1], r[2])).decode()
            if m := re.search(r"(nothing by us|runs per frame: (\d))\r\n$", text):
                self.kind, self.calls = int(m[2] or 1), -1    # the first run is on its own
        return super().api(n, r)

    def start(self):
        sp = cu.STACK + 0x40000
        self.u.mem_write(sp - 0x8000, b"\xC3" * 0x8000)
        try:
            self.call(BASE + self.d | 1, 0x800, sp=sp)
        except Asleep:
            pass
        used = bytes(self.u.mem_read(sp - 0x8000, 0x8000))
        self.stack = len(used.lstrip(b"\xC3"))
        assert not self.stray, self.stray[:4]
        assert not self.open and (not self.live or self.runs != self.finished), "memory of the firmware's pool left over"
        return self.files[FILE].decode()


def main(a):
    fw = Path(a[0]).read_bytes()

    def new(frames=24, **kw):                                  # 120 on the camera
        with tempfile.TemporaryDirectory() as d:               # several of these checks may run at the same time
            src = Path(d) / "lvtime.c"
            src.write_text((DIR / "lvtime.c").read_text().replace("../agent-fast/", f"{DIR.parent}/agent-fast/"))
            card.DIR = Path(d)
            kph = card.build_app("lvtime", [src], BASE, 0, card.CARD["lvtime"][1], [f"-DFRAMES={frames}u"]).read_bytes()
        return Camera(kph, fw, frames, **kw)
    three = lambda text, name: [tuple(map(int, m)) for m in re.findall(re.escape(name) + r" *(\d+) / (\d+) / (\d+)", text)]
    near = lambda a, b, d: abs(a - b) <= d

    def whole(text, c):
        assert text.endswith("\r\ndone\r\n") and text.count("picture: exact") == 6 and "WRONG" not in text, text
        assert not c.blocks and c.runs == c.finished

    def good():
        c = new(120)
        text = c.start()
        whole(text, c)
        print(text)
        assert c.runs == 120 * sum(RUNS) + 6, c.runs
        assert text.startswith("KPx live view timing 2.") and text.count("first run: prepared, free, starting, finished\r\n") == 6
        work = three(text, "run: the unit works")
        for (lo, mean, hi), h in zip(work, (480, 480, 480, 480, 128, 960), strict=True):
            assert near(lo, FIXED + PER_ROW * h, 25) and near(mean, lo, 25) and near(hi, lo, 40), (lo, mean, hi, h)
        own = three(text, "busy bit set per frame, us")
        assert len(own) == 2 and all(near(x, OWN[1], 40) for o in own for x in o), own
        off = three(text, "busy bit clear per frame, us") + three(text, "longest clear time in a frame, us")
        # the look at a frame begins up to 1 ms late (wait_vsync sleeps 1 ms at a time)
        assert len(off) == 4 and all(0 <= VSYNC - OWN[1] - o[1] < 1100 for o in off[:2]) and all(near(o[1], VSYNC - sum(OWN), 60) for o in off[2:]), off
        assert text.count("ever clear: 60 of 60\r\n") == 2 and "of 200 looks\r\n" in text
        assert text.count("becomes set, most 1\r\n") == 2 and text.count("VSYNC per s 60.0") + text.count("VSYNC per s 59.9") == 8
        assert text.count("on the screen per s 60.") + text.count("on the screen per s 59.") == 8
        print("   stack:", c.stack, "of", card.CARD["lvtime"][1])
        assert c.stack < card.CARD["lvtime"][1] // 2

    def no_timer():
        c = new(timer=False)
        text = c.start()
        whole(text, c)
        assert c.timer_reads == 0 and "clock 1 ms only" in text
        assert near(three(text, "run: the unit works")[0][1], FIXED + PER_ROW * 480, 150), text

    def slow():                                                # more than a frame allows
        c = new(slow=4)
        text = c.start()
        whole(text, c)
        assert "not done at the next VSYNC: 24 of 24" in text, text

    def wrong():
        text = new(unit="off by one").start()
        assert text.count("WRONG VALUES") == 6 and "exact" not in text

    def silent():
        c = new(answer=lambda n: n != 130)
        text = c.start()
        assert text.endswith("take the battery out for a moment.\r\n") and c.runs == 130 and c.finished == 129 and c.blocks, text

    def never_free():                                          # as on a camera on 31 December 2026, perhaps
        c = new(taken=0)
        text = c.start()
        assert "ever clear: 0 of 12" in text and "hardly ever free in live view: it was not started" in text and "200 of 200" in text, text
        assert text.endswith("\r\ndone\r\n") and not c.runs and not c.blocks

    def no_longer_free():
        c = new(taken=8_000_000)
        text = c.start()
        assert text.endswith("not free for 2 s: not started, tests ended.\r\ndone\r\n") and c.runs == c.finished > 0 and not c.blocks, text

    def hangs():
        text = new(hang=True).start()
        assert text.endswith("  first run: prepared, free, starting, "), text

    def photo():
        c = new(press=30)
        text = c.start()
        whole(text, c)
        assert text.count("  interrupted\r\n") == 1 and text.count("again: ") == 1 and c.runs > 24 * sum(RUNS)

    def left():
        c = new(leave=30, stop=lambda us: us > 15_000_000)
        text = c.start()
        assert "  interrupted\r\n" in text and text.endswith("\r\nstopped\r\n") and not c.blocks and c.runs == c.finished == 30

    def stop():
        c = new(stop=lambda us: us > 10_000_000)
        text = c.start()
        assert text.endswith("\r\nstopped\r\n") and not c.blocks and c.runs == c.finished and c.us < 10_200_000

    def refusals():
        for kw, say in (({"wrong_fw": True}, "is not 1.31"), ({"service": False}, "is not 1.31"), ({"room": 1000}, "No memory")):
            c = new(**kw)
            text = c.start()
            assert say in text and "nothing measured" in text and not c.runs and not c.blocks, text

    cases = {f.__name__: f for f in (good, no_timer, slow, wrong, silent, never_free, no_longer_free, hangs, photo, left, stop, refusals)}
    for n in a[1:] or cases:
        cases[n]()
        print("ok", n, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
