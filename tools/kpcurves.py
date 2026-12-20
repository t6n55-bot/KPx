"""The KP's per-preset tone curves (fw 1.31, default sliders), computed from the user's own main image with
armlite.py: preset_curves(main) -> {preset id: [R, G, B, Y]}, each 256 x u16 (14 bit)."""
import struct

from armlite import Arm

RAM = 0x40000000
GENERATOR, REVERSAL, CROSS_TABLES = 0x4032c8dc, 0x4032d7bc, 0x4100391c
PARAMS, DST, STACK, END = 0x10000000, 0x10001000, 0x20000000, 0x30000000

# preset id -> (tone slider 1, tone slider 2) as the firmware hands them to the generator at default settings
SLIDERS = {0: (0, 0), 1: (0, 1), 2: (0, 0), 3: (0, 1), 4: (0, 0), 5: (4, -3), 7: (-4, 4), 8: (2, 3), 10: (0, -4),
           11: (0, 0), 12: (0, 0)}
REVERSAL_ID, CROSS_ID = 6, 9
CROSS_RGB = (1, 0, 2)          # which table each of R, G, B takes at the default cross variant


class Curves:
    def __init__(self, main):
        self.img = main
        self.cpu = Arm()
        self.cpu.map(RAM, bytearray(main))
        for a in (PARAMS, STACK):
            self.cpu.map(a, bytearray(0x10000))

    def run(self, func, s1=0, s2=0):
        cpu = self.cpu
        cpu.write(PARAMS, struct.pack("<IiiiiBxxxI", 0, s1, s2, 0, 0, 0, 0x2000))
        cpu.call(func, (0, DST, PARAMS), sp=STACK + 0xF000, end=END)
        return list(struct.unpack("<256H", cpu.read(DST, 512)))

    def table(self, n):
        p = struct.unpack_from("<I", self.img, CROSS_TABLES + 4 * n - RAM)[0]
        return struct.unpack_from("<256H", self.img, p - RAM)


def interpolate(t, x):
    """0x4032d264: t at x >> 6, linear in the low 6 bits, rounding towards zero"""
    i = x >> 6
    if i >= 255:
        return t[255]
    d = (t[i + 1] - t[i]) * (x & 63)
    return (t[i] + (d // 64 if d >= 0 else -(-d // 64))) & 0xFFFF


def preset_curves(main, extra=()):
    """extra: more (tone slider 1, tone slider 2) pairs, each returned under the key ("sliders", s1, s2)"""
    c = Curves(main)
    out = {pid: [c.run(GENERATOR, *s)] * 4 for pid, s in SLIDERS.items()}
    for s in extra:
        out[("sliders",) + tuple(s)] = [c.run(GENERATOR, *s)] * 4
    out[REVERSAL_ID] = [c.run(REVERSAL)] * 4
    neutral = c.run(GENERATOR)
    r, g, b = ([interpolate(c.table(n), x) for x in neutral] for n in CROSS_RGB)
    out[CROSS_ID] = [r, g, b, [(77 * x + 150 * y + 29 * z) >> 8 for x, y, z in zip(r, g, b)]]
    return out
