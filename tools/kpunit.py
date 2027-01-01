#!/usr/bin/env python3
"""3D LUTs for the camera's image unit (agent-fast/unit.h, LUT quality "balanced"): Pnn.LUT -> Pnn.IIP next to it.

    python3 kpunit.py card KPHB [TRIES]      every look and print paper of a card folder that has no .IIP yet
    python3 kpunit.py check KPHB             how close the .IIP files are to their LUTs (needs numpy)
    python3 kpunit.py live KPHB [TRIES]      for card-src/lvlook.c: Pnn.LV1 next to the looks' Pnn.IIP, one branch instead of four (3 tries)
    python3 kpunit.py wasm                   for the web page: kpunit_fit.c -> kpunit_fit.wasm (needs LLVM)
    python3 kpunit.py films KPHB             for the repository: the film looks' and papers' files -> film-units.zip

build_looks.py does the first one by itself. The files for the looks and papers made from the film pack of sigma-dp2m-cfw (MIT License,
Copyright (c) 2026 Shaurya Singh) are in film-units.zip. Any other LUT is worked out with kpunit_fit.c, about 12 s for each try; that needs a
C compiler. Without one, and for a LUT without a file, the camera uses a slower table. An .IIP file names its .LUT by a
checksum; the camera does not use it with another one.
"""
import ctypes
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kplut

BRANCHES, SIZE = 4, 6432                    # SIZE: matrices int16 [4][3][3 x 4] (4096 = 1.0, offsets 32 = one level), curves [4][6][256]
FILMS = HERE / "film-units.zip"
MADE = {}                                   # the web page: name of a Photoshop LUT -> its numbers, worked out in the browser


def fnv(data):
    h = 2166136261
    for b in data:
        h = (h ^ b) * 16777619 & 0xFFFFFFFF
    return h


def unit_file(numbers, lut_file):
    if len(lut_file) != kplut.D2ML_LEN or lut_file[:5] != b"D2ML\x01" or len(numbers) != SIZE:
        raise ValueError("not a .LUT file")
    return struct.pack("<4sHHII", b"KPXU", 1, BRANCHES, fnv(lut_file), fnv(numbers)) + numbers


def names_lut(b):
    """the checksum of the .LUT an .IIP file is for; None: damaged"""
    if len(b) == 16 + SIZE and b[:8] == struct.pack("<4sHH", b"KPXU", 1, BRANCHES) and struct.unpack_from("<I", b, 12)[0] == fnv(b[16:]):
        return struct.unpack_from("<I", b, 8)[0]


# --- working the numbers out: kpunit_fit.c ---

_lib = None


def library():
    """kpunit_fit.c, compiled; None without a C compiler"""
    global _lib
    cc = next((c for c in map(shutil.which, ("clang", "gcc", "cc")) if c), None)
    if _lib is None and cc:
        out = Path(tempfile.mkdtemp(prefix="kpunit-")) / ("fit.dll" if os.name == "nt" else "fit.so")
        for native in (["-march=native"], []):
            r = subprocess.run([cc, "-O3", "-ffast-math", *native, "-shared", *([] if os.name == "nt" else ["-fPIC"]),
                                str(HERE / "kpunit_fit.c"), "-o", str(out)], capture_output=True)
            if r.returncode == 0:
                _lib = ctypes.CDLL(str(out))
                break
        if os.name != "nt":
            shutil.rmtree(out.parent)
    return _lib


def numbers(cube=None, lut=None, seed=1):
    """for a kplut.CubeLut, or a .LUT file: a .cube is closer to what was meant"""
    out, c = ctypes.create_string_buffer(SIZE), None
    if cube:
        c, dom = colours(cube), (ctypes.c_float * 6)(*cube.dmin, *cube.dmax)
        ok = library().unit_numbers(c, cube.size, dom, None, seed, out)
    else:
        ok = library().unit_numbers(None, 0, None, lut[16:16 + 3 * kplut.N_VERT], seed, out)
    if not ok:
        raise ValueError("a matrix is out of the unit's range")
    return out.raw


def colours(cube):
    return (ctypes.c_float * (3 * cube.size ** 3))(*(v for p in cube.data for v in p))


def cube_numbers(cubes):
    """{name: CubeLut} -> {name: numbers}; {} without a C compiler"""
    if MADE:
        return {n: MADE[n] for n in cubes if n in MADE}
    if not library():
        return {}
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        return dict(zip(cubes, pool.map(lambda c: numbers(cube=c), cubes.values())))


def live(root, tries=3):
    """Pnn.LV1: a look for one pass of the unit, for the live view. Less exact than the .IIP file (2.5 levels off on average, not 1.2)"""
    cc = next((c for c in map(shutil.which, ("clang", "gcc", "cc")) if c), None)
    if not cc:
        raise SystemExit("needs a C compiler")
    luts = {f: v for f, v in luts_of(root).items() if f.parent.name not in ("PAPER", "PAPER2")}
    with tempfile.TemporaryDirectory() as d:
        so = Path(d) / "one.so"
        subprocess.run([cc, "-O3", "-ffast-math", "-DPARTS=1", "-shared", "-fPIC", str(HERE / "kpunit_fit.c"), "-o", str(so)], check=True)
        lib = ctypes.CDLL(str(so))

        def one(job):
            out = ctypes.create_string_buffer(1608)
            return job[0], out.raw if lib.unit_numbers(None, 0, None, job[0][16:16 + 3 * kplut.N_VERT], job[1], out) else None
        best = {}
        with ThreadPoolExecutor(4) as pool:
            for lut, n in pool.map(one, [(v, s) for v in dict.fromkeys(luts.values()) for s in range(1, tries + 1)]):
                if n:
                    four = unit_file(n[:72] + bytes(216) + n[72:] + bytes(4608), lut)     # the same as four branches, three of them empty
                    e = sum(off(four, lut_target(lut), 15000)[:2])
                    if lut not in best or e < best[lut][0]:
                        best[lut] = e, struct.pack("<4sHHII", b"KPXU", 1, 1, fnv(lut), fnv(n)) + n
    for f, v in luts.items():
        if v in best:
            f.with_suffix(".LV1").write_bytes(best[v][1])
    return sum(v in best for v in luts.values())


# --- a card folder ---

def paper_lut(b):
    """the .LUT inside PAPER/Pnnp.BIN (kpfilms.py paper_blob)"""
    n = struct.unpack_from("<3I", b, 8) if b[:4] == b"KPP1" else (0, 0, 0)
    return b[len(b) - n[2]:] if n[2] and len(b) == 40 + sum(n) else None


def luts_of(root):
    """{.IIP file: its .LUT file's content} of the looks and papers in a KPHB folder"""
    luts = {}
    for f in sorted(root.rglob("*")):
        if f.name[:2] == "._":
            continue
        if f.suffix == ".LUT":
            luts[f.with_suffix(".IIP")] = f.read_bytes()
        elif f.suffix == ".BIN" and f.parent.name in ("PAPER", "PAPER2"):
            luts[f.with_suffix(".IIP")] = paper_lut(f.read_bytes())
    return {f: v for f, v in luts.items() if v}


def card(root, tries=1, more=()):
    """writes the .IIP files that are missing. more: .IIP files' contents that may be used, before those of film-units.zip"""
    luts, have = luts_of(root), {}
    if FILMS.is_file():
        with zipfile.ZipFile(FILMS) as z:
            have = {names_lut(b): b for b in map(z.read, z.namelist())}
    have.update((names_lut(b), b) for b in more)
    have.update((names_lut(b), b) for b in (f.read_bytes() for f in root.rglob("*.IIP") if f.name[:2] != "._"))
    have.pop(None, None)
    todo = [v for v in dict.fromkeys(luts.values()) if fnv(v) not in have]
    if todo and library():
        print(f"working out {len(todo)} 3D LUTs for the image unit", flush=True)

        def one(job):
            return job[0], unit_file(numbers(lut=job[0], seed=job[1]), job[0])
        best = {}
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            for lut, b in pool.map(one, [(v, s) for v in todo for s in range(1, tries + 1)]):
                e = sum(off(b, lut_target(lut))[:2]) if tries > 1 else 0
                if lut not in best or e < best[lut][0]:
                    best[lut] = e, b
                    have[fnv(lut)] = b
    for f, v in luts.items():
        b = have.get(fnv(v))
        if b and not (f.exists() and f.read_bytes() == b):
            f.write_bytes(b)
    slow = [f"{f.parent.name}/{f.stem}" for f, v in luts.items() if fnv(v) not in have]
    if slow:
        print(f"no file for the image unit (needs a C compiler), these take longer in the camera: {', '.join(slow)}")
    return len(luts) - len(slow)


# --- what the unit makes of it (needs numpy) ---

def apply(data, img, pct=100):
    """What the unit does with an .IIP file, in whole numbers (checked on a camera). img: [..., (y, cb, cr)]"""
    import numpy as np
    m = np.frombuffer(data, "<i2", 144, 16).reshape(BRANCHES, 3, 3, 4).astype(int)
    c = np.frombuffer(data, np.uint8, 6144, 304).reshape(BRANCHES, 6, 256).astype(int)
    img = np.asarray(img, int)
    acc = img
    step = lambda k, v: v @ k[:, :3].T + k[:, 3] * 128 + 2048 >> 12
    for b in range(BRANCHES):
        v = img
        for s in range(2):
            v = np.clip(step(m[b, s], v), 0, 255)
            v = np.stack([c[b, 3 * s + i][v[..., i]] for i in range(3)], -1)
        last = m[b, 2] if pct == 100 else m[b, 2] * pct * 42949673 + (1 << 31) >> 32
        acc = np.clip(acc + step(last, v), 0, 255)
    return acc


def to_ycc(rgb):
    import numpy as np
    r, g, b = (rgb[:, i] * 255.0 for i in range(3))
    return np.clip(np.stack([.299 * r + .587 * g + .114 * b, -.168736 * r - .331264 * g + .5 * b + 128,
                             .5 * r - .418688 * g - .081312 * b + 128], 1), 0, 255)


def to_rgb(ycc):
    import numpy as np
    y, cb, cr = ycc[:, 0], ycc[:, 1] - 128.0, ycc[:, 2] - 128.0
    return np.clip(np.stack([y + 1.402 * cr, y - .344136 * cb - .714136 * cr, y + 1.772 * cb], 1) / 255, 0, 1)


def cube_target(path):
    import numpy as np
    c = kplut.CubeLut(Path(path).read_text())
    n, d, lo, hi = c.size, np.array(c.data).reshape(c.size, c.size, c.size, 3), np.array(c.dmin), np.array(c.dmax)

    def f(ycc):
        p = np.clip((to_rgb(ycc) - lo) / (hi - lo), 0, 1) * (n - 1)
        i = np.minimum(p.astype(int), n - 2)
        t, out = p - i, 0
        for k in range(8):
            o = np.array([k & 1, k >> 1 & 1, k >> 2])
            w = np.where(o, t, 1 - t).prod(1)
            out = out + w[:, None] * d[i[:, 2] + o[2], i[:, 1] + o[1], i[:, 0] + o[0]]
        return to_ycc(np.clip(out, 0, 1))
    return f


def lut_target(lut):
    import numpy as np
    v = np.frombuffer(lut, np.int8, kplut.N_VERT * 3, 16).reshape(-1, 3) / 2.0

    def f(ycc):
        q = ycc / (16.0, 32.0, 32.0)
        i = np.minimum(q.astype(int), (15, 7, 7))
        t, at = q - i, i @ np.array([81, 9, 1])
        order = np.argsort(-t, 1, kind="stable")
        t = np.take_along_axis(t, order, 1)
        d = (1 - t[:, :1]) * v[at]
        for k in range(3):
            at = at + np.array([81, 9, 1])[order[:, k]]
            d = d + (t[:, k:k + 1] - (t[:, k + 1:k + 2] if k < 2 else 0)) * v[at]
        return np.clip(ycc + d, 0, 255)
    return f


def off(data, target, count=60000):
    """how far an .IIP file is from the LUT: the mean over all colours, over pale ones, and what 99 % of all stay below"""
    import numpy as np
    r = np.random.default_rng(9)
    pale = np.clip(r.random((count, 1)) + r.gamma(1.2, .05, (count, 1)) * r.normal(size=(count, 3)), 0, 1)
    x = [np.rint(to_ycc(c)).astype(int) for c in (r.random((count, 3)), pale)]
    e = [abs(apply(data, c) - target(c.astype(float))) for c in x]
    return float(e[0].mean()), float(e[1].mean()), float(np.percentile(e[0], 99))


def main(a):
    if len(a) in (2, 3) and a[0] == "card":
        print(f"{card(Path(a[1]), int(a[2]) if len(a) > 2 else 1)} looks and papers have their file for the image unit")
    elif len(a) == 2 and a[0] == "check":
        seen = {}
        for f, v in luts_of(Path(a[1])).items():
            b = f.read_bytes() if f.exists() else b""
            if names_lut(b) != fnv(v):
                print(f"{f.parent.name}/{f.stem}: no file for this LUT")
                continue
            e = seen[v] = seen.get(v) or off(b, lut_target(v))
            print(f"{f.parent.name}/{f.stem}: off by {e[0]:.2f} levels of 255 on average, pale colours {e[1]:.2f}, 99 % below {e[2]:.1f}")
    elif len(a) in (2, 3) and a[0] == "live":
        print(f"{live(Path(a[1]), int(a[2]) if len(a) > 2 else 3)} looks have their file for the live view")
    elif a == ["wasm"]:
        subprocess.run(["clang", "--target=wasm32", "-O3", "-ffast-math", "-msimd128", "-mbulk-memory", "-ffreestanding", "-fno-builtin", "-nostdlib",
                        "-Wall", "-Wextra", "-Wl,--no-entry", "-Wl,--strip-all", "-Wl,-z,stack-size=131072", str(HERE / "kpunit_fit.c"),
                        "-o", str(HERE / "kpunit_fit.wasm")], check=True)
    elif len(a) == 2 and a[0] == "films":
        files = {}                          # nothing made from Photoshop's LUTs: not LUTS, not the looks film shares with it
        luts = {f: v for f, v in luts_of(Path(a[1])).items()}
        photoshop = {v for f, v in luts.items() if f.parent.name == "LUTS"}
        for f, v in luts.items():
            if v not in photoshop and f.parent.name in ("FILMS", "FILMS2", "PAPER", "PAPER2", "MODERN"):
                b = f.read_bytes()
                assert names_lut(b) == fnv(v), f
                files[f"{fnv(v):08x}.IIP"] = b
        with zipfile.ZipFile(FILMS, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for n in sorted(files):
                z.writestr(zipfile.ZipInfo(n, (2026, 12, 31, 12, 0, 0)), files[n], zipfile.ZIP_DEFLATED, 9)
        print(f"{FILMS.name}: {len(files)} files")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
