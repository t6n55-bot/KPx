"""A small ARM (A32) interpreter in plain Python, enough to run the KP firmware's tone curve code (kpcurves.py)
without Unicorn, so the looks can be built anywhere Python runs, the browser included.

Integer instructions only: data processing, MOVW/MOVT, MUL/MLA/long multiplies, SMULxy/SMLAxy, CLZ, loads and
stores (word, byte, halfword, signed), LDM/STM, B/BL/BX/BLX. Anything else raises Unsupported, so it can never
silently compute something different from the camera."""
import struct

M32 = 0xFFFFFFFF


class Unsupported(Exception):
    pass


def _s32(x):
    return x - (1 << 32) if x & 0x80000000 else x


class Arm:
    def __init__(self):
        self.r = [0] * 16
        self.n = self.z = self.c = self.v = 0
        self.regions = []                # (start, end, bytearray)
        self.cache = {}

    # memory
    def map(self, base, data):
        self.regions.append((base, base + len(data), data if isinstance(data, bytearray) else bytearray(data)))

    def _find(self, a, n):
        for s, e, b in self.regions:
            if s <= a and a + n <= e:
                return b, a - s
        raise Unsupported(f"memory access at {a:#x}")

    def read(self, a, n):
        b, o = self._find(a, n)
        return bytes(b[o:o + n])

    def write(self, a, data):
        b, o = self._find(a, len(data))
        b[o:o + len(data)] = data

    def ld(self, a, n, signed=False):
        b, o = self._find(a, n)
        return int.from_bytes(b[o:o + n], "little", signed=signed) & M32

    def st(self, a, n, v):
        b, o = self._find(a, n)
        b[o:o + n] = (v & ((1 << 8 * n) - 1)).to_bytes(n, "little")

    # flags
    def cond(self, c):
        n, z, cf, v = self.n, self.z, self.c, self.v
        if c == 14: return True
        if c == 0: return z
        if c == 1: return not z
        if c == 2: return cf
        if c == 3: return not cf
        if c == 4: return n
        if c == 5: return not n
        if c == 6: return v
        if c == 7: return not v
        if c == 8: return cf and not z
        if c == 9: return not cf or z
        if c == 10: return n == v
        if c == 11: return n != v
        if c == 12: return not z and n == v
        if c == 13: return z or n != v
        raise Unsupported("condition 15")

    def nz(self, x):
        self.n, self.z = x >> 31, int(x == 0)

    # run fn(r0, r1, r2, r3) until it returns to `end`
    def call(self, pc, args, sp, end=0xFFFFFFF0, limit=5_000_000):
        r = self.r
        for i, a in enumerate(args):
            r[i] = a & M32
        r[13], r[14] = sp, end
        for _ in range(limit):
            if pc == end:
                return r[0]
            step = self.cache.get(pc)
            if step is None:
                step = self.cache[pc] = self.decode(pc, struct.unpack("<I", self.read(pc, 4))[0])
            pc = step()
        raise Unsupported("instruction limit reached")

    # shifter: returns (value, carry out)
    def shift(self, v, typ, amt, by_reg):
        c = self.c
        if by_reg:
            amt &= 0xFF
            if amt == 0:
                return v, c
        elif amt == 0:
            if typ == 0:
                return v, c
            if typ in (1, 2):
                amt = 32
            else:                                            # RRX
                return ((c << 31) | (v >> 1)), v & 1
        if typ == 0:                                         # LSL
            if amt > 32: return 0, 0
            return (v << amt) & M32, (v >> (32 - amt)) & 1
        if typ == 1:                                         # LSR
            if amt > 32: return 0, 0
            if amt == 32: return 0, v >> 31
            return v >> amt, (v >> (amt - 1)) & 1
        if typ == 2:                                         # ASR
            sv = _s32(v)
            if amt >= 32: return (M32 if sv < 0 else 0), (1 if sv < 0 else 0)
            return (sv >> amt) & M32, (sv >> (amt - 1)) & 1
        amt &= 31                                            # ROR
        if amt == 0:
            return v, v >> 31
        x = ((v >> amt) | (v << (32 - amt))) & M32
        return x, x >> 31

    def decode(self, pc, ins):
        cond = ins >> 28
        nxt = pc + 4
        if cond == 15:
            raise Unsupported(f"{pc:#x}: {ins:08x}")
        body = self._body(pc, ins)

        def step():
            if cond == 14 or self.cond(cond):
                t = body()
                return nxt if t is None else t
            return nxt
        return step

    def _reg(self, pc, n):
        return (pc + 8) & M32 if n == 15 else self.r[n]

    def _body(self, pc, ins):
        r = self.r
        rn, rd, rs, rm = (ins >> 16) & 15, (ins >> 12) & 15, (ins >> 8) & 15, ins & 15
        get = lambda n: (pc + 8) & M32 if n == 15 else r[n]

        # branches
        if (ins >> 25) & 7 == 5:
            off = ins & 0xFFFFFF
            off = (off - (1 << 24) if off & 0x800000 else off) << 2
            target, link = (pc + 8 + off) & M32, (ins >> 24) & 1

            def b():
                if link:
                    r[14] = pc + 4
                return target
            return b
        if ins & 0x0FFFFFD0 == 0x012FFF10:                  # BX / BLX register
            link = (ins >> 5) & 1

            def bx():
                t = r[rm]
                if t & 1:
                    raise Unsupported(f"{pc:#x}: switch to Thumb")
                if link:
                    r[14] = pc + 4
                return t
            return bx
        if ins & 0x0FFF0FF0 == 0x016F0F10:                  # CLZ
            def clz():
                v = r[rm]
                r[rd] = 32 - v.bit_length()
            return clz
        if ins & 0x0FB00000 == 0x03000000:                  # MOVW / MOVT
            imm = ((ins >> 4) & 0xF000) | (ins & 0xFFF)
            top = (ins >> 22) & 1

            def movw():
                r[rd] = ((r[rd] & 0xFFFF) | (imm << 16)) if top else imm
            return movw

        if (ins >> 26) & 3 == 0 and not (ins >> 25) & 1 and (ins & 0x90) == 0x90:
            return self._extra(pc, ins, get)
        if ins & 0x0F900090 == 0x01000080:                  # SMLAxy / SMULxy (signed 16 x 16)
            op = (ins >> 21) & 3
            x, y = (ins >> 5) & 1, (ins >> 6) & 1
            rdx, rnx = (ins >> 16) & 15, (ins >> 12) & 15
            if op not in (0, 3):
                raise Unsupported(f"{pc:#x}: {ins:08x}")

            def smul():
                a = r[rm] >> 16 if x else r[rm]
                b = r[rs] >> 16 if y else r[rs]
                a = (a & 0xFFFF) - ((a & 0x8000) << 1)
                b = (b & 0xFFFF) - ((b & 0x8000) << 1)
                p = a * b
                if op == 0:
                    t = p + _s32(r[rnx])
                    if not -(1 << 31) <= t < (1 << 31):
                        raise Unsupported(f"{pc:#x}: SMLA overflow (Q flag)")
                    p = t
                r[rdx] = p & M32
            return smul
        if (ins >> 26) & 3 == 0:
            return self._dp(pc, ins, get)
        if (ins >> 26) & 3 == 1:
            return self._ldst(pc, ins, get)
        if (ins >> 25) & 7 == 4:
            return self._block(pc, ins)
        raise Unsupported(f"{pc:#x}: {ins:08x}")

    def _extra(self, pc, ins, get):
        """multiplies (bits 7:4 = 1001) and halfword / signed transfers"""
        r = self.r
        rn, rd, rs, rm = (ins >> 16) & 15, (ins >> 12) & 15, (ins >> 8) & 15, ins & 15
        sh = (ins >> 5) & 3
        S = (ins >> 20) & 1
        if sh == 0:
            if (ins >> 23) & 31 == 0:                        # MUL / MLA (Rd is bits 19:16)
                acc = (ins >> 21) & 1
                if (ins >> 22) & 1:
                    raise Unsupported(f"{pc:#x}: {ins:08x}")

                def mul():
                    x = (r[rm] * r[rs] + (r[rd] if acc else 0)) & M32
                    r[rn] = x
                    if S:
                        self.nz(x)
                return mul
            if (ins >> 23) & 31 == 1:                        # UMULL / UMLAL / SMULL / SMLAL
                signed, acc = (ins >> 22) & 1, (ins >> 21) & 1

                def mull():
                    a, b = r[rm], r[rs]
                    if signed:
                        a, b = _s32(a), _s32(b)
                    x = a * b
                    if acc:
                        x += (r[rn] << 32) | r[rd]
                    x &= (1 << 64) - 1
                    r[rd], r[rn] = x & M32, x >> 32
                    if S:
                        self.n, self.z = x >> 63, int(x == 0)
                return mull
            raise Unsupported(f"{pc:#x}: {ins:08x}")
        P, U, I, W, L = (ins >> 24) & 1, (ins >> 23) & 1, (ins >> 22) & 1, (ins >> 21) & 1, S
        imm = ((ins >> 4) & 0xF0) | (ins & 15)
        if not L and sh != 1:
            raise Unsupported(f"{pc:#x}: LDRD/STRD")
        size, signed = {1: (2, False), 2: (1, True), 3: (2, True)}[sh]
        if rd == 15:
            raise Unsupported(f"{pc:#x}: halfword load to pc")

        def half():
            off = imm if I else r[rm]
            base = get(rn)
            a = (base + off if U else base - off) & M32
            ea = a if P else base
            if L:
                v = self.ld(ea, size, signed)
            else:
                self.st(ea, size, r[rd])
            if not P or W:
                r[rn] = a
            if L:
                r[rd] = v
        return half

    def _dp(self, pc, ins, get):
        r = self.r
        rn, rd, rs, rm = (ins >> 16) & 15, (ins >> 12) & 15, (ins >> 8) & 15, ins & 15
        op, S, I = (ins >> 21) & 15, (ins >> 20) & 1, (ins >> 25) & 1
        if 8 <= op <= 11 and not S:
            raise Unsupported(f"{pc:#x}: MRS/MSR {ins:08x}")
        if S and rd == 15:
            raise Unsupported(f"{pc:#x}: flag-setting write to pc")
        if I:
            rot = ((ins >> 8) & 15) * 2
            imm = ins & 0xFF
            imm = ((imm >> rot) | (imm << (32 - rot))) & M32 if rot else imm

            def op2():
                return imm, (imm >> 31 if rot else self.c)
        else:
            typ, by_reg = (ins >> 5) & 3, (ins >> 4) & 1
            amt = (ins >> 7) & 31
            if by_reg and (ins >> 7) & 1:
                raise Unsupported(f"{pc:#x}: {ins:08x}")

            def op2():
                v = (pc + 12) & M32 if (rm == 15 and by_reg) else get(rm)
                return self.shift(v, typ, r[rs] if by_reg else amt, by_reg)
        logical = op in (0, 1, 8, 9, 12, 13, 14, 15)
        write = not 8 <= op <= 11

        def dp():
            b, sc = op2()
            a = get(rn)
            c, v = self.c, self.v
            if op == 0: x = a & b
            elif op == 1: x = a ^ b
            elif op == 2 or op == 10:
                x = a - b; c = int(x >= 0); v = int(((a ^ b) & (a ^ x)) >> 31 & 1)
            elif op == 3:
                x = b - a; c = int(x >= 0); v = int(((b ^ a) & (b ^ x)) >> 31 & 1)
            elif op == 4 or op == 11:
                x = a + b; c = int(x > M32); v = int((~(a ^ b) & (a ^ x)) >> 31 & 1)
            elif op == 5:
                x = a + b + self.c; c = int(x > M32); v = int((~(a ^ b) & (a ^ x)) >> 31 & 1)
            elif op == 6:
                x = a - b - (1 - self.c); c = int(x >= 0); v = int(((a ^ b) & (a ^ x)) >> 31 & 1)
            elif op == 7:
                x = b - a - (1 - self.c); c = int(x >= 0); v = int(((b ^ a) & (b ^ x)) >> 31 & 1)
            elif op == 8: x = a & b
            elif op == 9: x = a ^ b
            elif op == 12: x = a | b
            elif op == 13: x = b
            elif op == 14: x = a & ~b
            else: x = ~b
            x &= M32
            if S:
                self.n, self.z = x >> 31, int(x == 0)
                self.c, self.v = (sc, self.v) if logical else (c, v)
            if write:
                if rd == 15:
                    if x & 1:
                        raise Unsupported(f"{pc:#x}: switch to Thumb")
                    return x
                r[rd] = x
        return dp

    def _ldst(self, pc, ins, get):
        r = self.r
        rn, rd, rm = (ins >> 16) & 15, (ins >> 12) & 15, ins & 15
        I, P, U, B, W, L = ((ins >> k) & 1 for k in (25, 24, 23, 22, 21, 20))
        if I and (ins >> 4) & 1:
            raise Unsupported(f"{pc:#x}: media instruction {ins:08x}")
        typ, amt = (ins >> 5) & 3, (ins >> 7) & 31
        imm = ins & 0xFFF
        n = 1 if B else 4

        def ldst():
            off = self.shift(r[rm], typ, amt, False)[0] if I else imm
            base = get(rn)
            a = (base + off if U else base - off) & M32
            ea = a if P else base
            if L:
                v = self.ld(ea, n)
            else:
                self.st(ea, n, get(rd) if rd != 15 else pc + 12)
            if not P or W:
                r[rn] = a
            if L:
                if rd == 15:
                    if v & 1:
                        raise Unsupported(f"{pc:#x}: switch to Thumb")
                    return v
                r[rd] = v
        return ldst

    def _block(self, pc, ins):
        r = self.r
        rn = (ins >> 16) & 15
        P, U, S, W, L = ((ins >> k) & 1 for k in (24, 23, 22, 21, 20))
        regs = [i for i in range(16) if ins >> i & 1]
        if S or rn == 15 or not regs:
            raise Unsupported(f"{pc:#x}: {ins:08x}")
        k = 4 * len(regs)

        def block():
            base = r[rn]
            start = base + (0 if U else -k) + ((4 if U else 0) if P else (0 if U else 4))
            a = start & M32
            newpc = None
            if L:
                vals = [self.ld(a + 4 * i, 4) for i in range(len(regs))]
                if W:
                    r[rn] = (base + (k if U else -k)) & M32
                for reg, v in zip(regs, vals):
                    if reg == 15:
                        if v & 1:
                            raise Unsupported(f"{pc:#x}: switch to Thumb")
                        newpc = v
                    else:
                        r[reg] = v
            else:
                for i, reg in enumerate(regs):
                    self.st(a + 4 * i, 4, pc + 12 if reg == 15 else r[reg])
                if W:
                    r[rn] = (base + (k if U else -k)) & M32
            return newpc
        return block
