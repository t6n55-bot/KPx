#!/usr/bin/env python3
"""Pentax KP firmware update file tool (unpack and verify). Pure Python, no deps.

Do NOT flash output of pack/roundtrip.

Usage:
  kpfw.py verify   FW.bin
  kpfw.py unpack   FW.bin main.bin sub.bin
  kpfw.py pack     TEMPLATE_FW.bin main.bin sub.bin OUT.bin
  kpfw.py roundtrip FW.bin OUT.bin
"""
import sys, struct, array

M32 = 0xffffffff
RAW_LEN = 0x6000            # bytes of output per block (stock firmware)
STORED = 0xE000             # block-length marker for a stored block
MAX_BLOCK = 0x8000          # largest compressed block the decoder accepts
WINDOW = 0x1fff             # 13-bit offset
APP_START = 0x300000        # app part of main image covered by hdr 0x38
APP_CONST = 0xFF * 0x2ffff8 # empirically fitted constant (identical across 3 versions)
MAIN_SLOT_END = 0x7e0200    # sub-image starts here; compressed main must end before it
SUB_SLOT_END = 0x800200     # resource FS starts here

def word_sum(d):
    a = array.array('I', bytes(d[:len(d)//4*4]))
    if sys.byteorder != 'little': a.byteswap()
    return sum(a) & M32

# ---------------------------------------------------------------- decompress
def decompress_block(src, p, n, out):
    end = p + n - 2
    mask = 0; cmap = 0
    while p < end:
        if mask == 0:
            cmap = (src[p] << 8) | src[p+1]; p += 2; mask = 0x8000
            continue
        if cmap & mask:
            s0, s1 = src[p], src[p+1]; p += 2
            ln = (s0 & 7) + 3
            if ln == 10:
                while True:
                    b = src[p]; p += 1; ln += b
                    if b != 0xFF: break
            off = ((s0 & 0xF8) << 5) | s1
            if off == 0: raise ValueError('zero offset at src %#x' % p)
            st = len(out) - off
            if st < 0: raise ValueError('offset before start of output at src %#x' % p)
            if off >= ln: out += out[st:st+ln]
            else:
                for i in range(ln): out.append(out[st+i])
        else:
            out.append(src[p]); p += 1
        mask >>= 1
    if src[p] | src[p+1]: raise ValueError('missing block end at %#x' % p)

def decompress(d, start=0x200, verbose=False):
    out = bytearray(); p = start; blocks = 0; raw = 0
    while True:
        n = (d[p] << 8) | d[p+1]; p += 2
        if n == 0: break
        if n == STORED:
            out += d[p:p+RAW_LEN]; p += RAW_LEN; blocks += 1; raw += 1; continue
        if n > MAX_BLOCK: raise ValueError('bad block len %#x at %#x' % (n, p-2))
        decompress_block(d, p, n, out); p += n; blocks += 1
    if verbose: print('blocks', blocks, 'stored', raw, 'compressed end', hex(p), 'out', hex(len(out)))
    return bytes(out), p          # p = offset just past the 0x0000 stream terminator

# ---------------------------------------------------------------- compress
def _emit_block(items):
    """items: list of ('L', byte) or ('C', length, offset) -> block body incl. trailing 0x0000."""
    body = bytearray()
    for i in range(0, len(items), 16):
        grp = items[i:i+16]; cmap = 0; payload = bytearray()
        for j, it in enumerate(grp):
            if it[0] == 'L':
                payload.append(it[1])
            else:
                _, ln, off = it
                cmap |= 0x8000 >> j
                if ln < 10:
                    payload += bytes(((off >> 5) & 0xF8 | (ln - 3), off & 0xFF))
                else:
                    payload += bytes(((off >> 5) & 0xF8 | 7, off & 0xFF))
                    rest = ln - 10
                    while rest >= 0xFF: payload.append(0xFF); rest -= 0xFF
                    payload.append(rest)
        body += struct.pack('>H', cmap) + payload
    return bytes(body) + b'\0\0'

def compress(data, chain=24, max_len=0x2000, verbose=False):
    """Greedy LZ with hash chains; back-references may reach into previous blocks
    (as in stock firmware).  Returns stream incl. the final 0x0000 terminator."""
    n = len(data); out = bytearray(); heads = {}
    pos = 0; blocks = 0; stored = 0
    while pos < n:
        bstart = pos; bend = min(pos + RAW_LEN, n); items = []
        while pos < bend:
            best_len = 0; best_off = 0
            if pos + 3 <= bend:
                key = data[pos:pos+3]
                cand = heads.get(key)
                if cand:
                    lim = min(max_len, bend - pos)
                    for c in reversed(cand[-chain:]):
                        off = pos - c
                        if off > WINDOW: break
                        l = 3
                        while l < lim and data[c+l] == data[pos+l]: l += 1
                        if l > best_len:
                            best_len, best_off = l, off
                            if l == lim: break
            take = best_len if best_len >= 3 else 1
            if best_len >= 3: items.append(('C', best_len, best_off))
            else: items.append(('L', data[pos]))
            for q in range(pos, min(pos + take, n - 2)):
                k = data[q:q+3]; lst = heads.get(k)
                if lst is None: heads[k] = [q]
                else:
                    lst.append(q)
                    if len(lst) > 4 * chain: del lst[:len(lst) - chain]
            pos += take
        body = _emit_block(items)
        if (bend - bstart) == RAW_LEN and len(body) >= RAW_LEN:
            out += struct.pack('>H', STORED) + data[bstart:bend]; stored += 1
        else:
            if len(body) > MAX_BLOCK: raise ValueError('block too large')
            out += struct.pack('>H', len(body)) + body
        blocks += 1
        if verbose and blocks % 100 == 0:
            print('  %d blocks, in %#x / %#x, out %#x' % (blocks, pos, n, len(out)), flush=True)
    out += b'\0\0'
    if verbose: print('  done: %d blocks (%d stored), %#x -> %#x' % (blocks, stored, n, len(out)))
    return bytes(out)

# ---------------------------------------------------------------- container
def resources(d, base=0x800200):
    cnt = struct.unpack_from('<I', d, base)[0]; res = []
    for i in range(cnt):
        pos = base + 32*i + 16
        name = d[pos:pos+24].split(b'\0')[0].decode('latin1')
        off, ln = struct.unpack_from('<II', d, pos+24)
        res.append((name, base+off, ln))
    return res

def app_checksum(main):
    return (sum(main[APP_START:]) + APP_CONST) & M32

def verify(d):
    """Recompute every integrity field; return (rows, main, sub). rows = (name, stored, computed)."""
    u = lambda o: struct.unpack_from('<I', d, o)[0]
    main, mend = decompress(d, u(0x30))
    sub, send = decompress(d, u(0x3c))
    proj = u(0x18)
    r = [
        ('file size @0x20',          u(0x20), len(d)),
        ('main decomp size @0x34',   u(0x34), len(main)),
        ('main app sum @0x38',       u(0x38), app_checksum(main)),
        ('main comp len @0xa0',      u(0xa0), mend - u(0x30)),
        ('main comp bytesum @0xa4',  u(0xa4), sum(d[u(0x30):mend]) & M32),
        ('boot bytesum @0xb0',       u(0xb0), sum(main[:u(0xac)]) & M32),
        ('sub decomp size @0x40',    u(0x40), len(sub)),
        ('sub decomp bytesum @0x44', u(0x44), sum(sub) & M32),
        ('sub comp len @0x1f0',      u(0x1f0), send - u(0x3c)),
        ('sub u32BE word sum',       0, sum(struct.unpack('>%dI' % (len(sub)//4), sub[:len(sub)//4*4])) & M32),
        ('head project*0x10001',     u(0x1f8), (proj * 0x10001) & M32),
        ('head magic',               u(0x1fc), 0xa55a5aa5),
        ('main fits slot',           1, int(mend <= MAIN_SLOT_END)),
        ('sub fits slot',            1, int(send <= SUB_SLOT_END)),
        ('tail project*0x10001',     u(len(d)-16), (proj * 0x10001) & M32),
        ('tail magic',               u(len(d)-12), 0xa55a5aa5),
        ('whole-file u32 word sum',  0, word_sum(d)),
    ]
    return r, main, sub

def pack(template, main, sub, main_stream=None, sub_stream=None, verbose=False):
    """Build a firmware file: header + resources copied from `template`, new main/sub images."""
    d = bytearray(template)
    u = lambda o: struct.unpack_from('<I', d, o)[0]
    if main_stream is None: main_stream = compress(main, verbose=verbose)
    if sub_stream is None: sub_stream = compress(sub, verbose=verbose)
    mo, so = u(0x30), u(0x3c)
    if mo + len(main_stream) > so: raise ValueError('compressed main %#x overflows slot' % len(main_stream))
    if so + len(sub_stream) > SUB_SLOT_END: raise ValueError('compressed sub overflows slot')
    d[mo:so] = main_stream + bytes(so - mo - len(main_stream))
    d[so:SUB_SLOT_END] = sub_stream + bytes(SUB_SLOT_END - so - len(sub_stream))
    put = lambda o, v: struct.pack_into('<I', d, o, v & M32)
    put(0x34, len(main)); put(0x38, app_checksum(main))
    put(0xa0, len(main_stream)); put(0xa4, sum(main_stream))
    put(0xb0, sum(main[:u(0xac)]))
    put(0x40, len(sub)); put(0x44, sum(sub)); put(0x1f0, len(sub_stream))
    proj = u(0x18); L = len(d)
    put(L-16, proj * 0x10001); put(L-12, 0xa55a5aa5); put(L-8, 0); put(L-4, 0)
    put(L-4, -word_sum(d))
    return bytes(d)

def _print_verify(d):
    rows, main, sub = verify(d); ok = True
    for name, a, b in rows:
        good = a == b; ok &= good
        print('  %-26s stored %#010x  computed %#010x  %s' % (name, a, b, 'OK' if good else 'MISMATCH'))
    return ok, main, sub

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'verify':
        ok, _, _ = _print_verify(open(sys.argv[2], 'rb').read()); sys.exit(0 if ok else 1)
    elif cmd == 'unpack':
        ok, main, sub = _print_verify(open(sys.argv[2], 'rb').read())
        open(sys.argv[3], 'wb').write(main); open(sys.argv[4], 'wb').write(sub)
        print('wrote', sys.argv[3], sys.argv[4])
    elif cmd == 'pack':
        t = open(sys.argv[2], 'rb').read()
        out = pack(t, open(sys.argv[3], 'rb').read(), open(sys.argv[4], 'rb').read(), verbose=True)
        open(sys.argv[5], 'wb').write(out); print('wrote', sys.argv[5])
        ok, _, _ = _print_verify(out); sys.exit(0 if ok else 1)
    elif cmd == 'roundtrip':
        t = open(sys.argv[2], 'rb').read()
        _, main, sub = verify(t)
        out = pack(t, main, sub, verbose=True)
        open(sys.argv[3], 'wb').write(out); print('wrote', sys.argv[3])
        ok, m2, s2 = _print_verify(out)
        same = (m2 == main and s2 == sub)
        print('  decompressed images identical to original:', same)
        u = lambda b, o: struct.unpack_from('<I', b, o)[0]
        for o in (0x34, 0x38, 0x40, 0x44, 0xb0, 0x1f0):
            print('  hdr %#04x original %#010x repacked %#010x %s' % (o, u(t, o), u(out, o), 'same' if u(t, o) == u(out, o) else 'DIFF'))
        sys.exit(0 if (ok and same) else 1)
    else:
        print(__doc__); sys.exit(2)
