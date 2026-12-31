#!/usr/bin/env python3
"""EXPERIMENTAL: 3D LUTs for the camera's image unit (agent-fast/unit.h): Pnn.LUT -> Pnn.IIP next to it.

    python3 kpunit.py fit OUT.npz (--cube IN.cube | --lut Pnn.LUT)     works the numbers out: seconds per LUT with a C compiler
    python3 kpunit.py pack IN.npz Pnn.LUT [...]                        writes Pnn.IIP for each .LUT made from the same LUT
    python3 kpunit.py card KPHB [TRIES]                                 all looks and print papers of a card folder that have no
                                                                       .IIP yet; the best of TRIES starts (3) for each LUT

Give `fit` the .cube the .LUT was made from: that is closer to the LUT than the .LUT itself. The .IIP file names its .LUT by a
checksum; the camera does not use it with another one. Needs numpy.
"""
import ctypes
import multiprocessing
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kplut

BRANCHES, K, F32 = 4, 33, np.float32       # K: points per curve while fitting


def fnv(data):
    h = 2166136261
    for b in data:
        h = (h ^ b) * 16777619 & 0xFFFFFFFF
    return h


def numbers(net):
    """-> matrices [4][3][3 x 4] (4096 = 1.0, offsets 32 = one level), curves [4][6][256]"""
    x, g = np.arange(256) / 255, np.linspace(0, 1, K)
    m, c = np.zeros((BRANCHES, 3, 3, 4), int), np.zeros((BRANCHES, 6, 256), int)
    for b in range(BRANCHES):
        s = slice(3 * b, 3 * b + 3)
        for i, (a, o) in enumerate(((net["M1"][:, s], net["b1"][s]), (net["M2"][b], net["b2"][b]), (net["M3"][b], net["b3"][b]))):
            m[b, i, :, :3], m[b, i, :, 3] = np.rint(a.T * 4096), np.rint(o * 255 * 32)
        for i, r in enumerate((*net["L1"][s], *net["L2"][s])):
            c[b, i] = np.rint(np.clip(np.interp(x, g, r), 0, 1) * 255)
    if abs(m).max() > 16383:
        raise SystemExit("a matrix is out of the unit's range")
    return m, c


def blob(net, lut_file):
    m, c = numbers(net)
    if len(lut_file) != kplut.D2ML_LEN or lut_file[:5] != b"D2ML\x01":
        raise SystemExit("not a .LUT file")
    data = m.astype("<i2").tobytes() + c.astype(np.uint8).tobytes()
    return struct.pack("<4sHHII", b"KPXU", 1, BRANCHES, fnv(lut_file), fnv(data)) + data


def apply(data, img, pct=100):
    """What the unit does with an .IIP file, in whole numbers (checked on a camera). img: [..., (y, cb, cr)]"""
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


# --- the fit ---

def to_ycc(rgb):
    r, g, b = (rgb[:, i] * 255.0 for i in range(3))
    return np.clip(np.stack([.299 * r + .587 * g + .114 * b, -.168736 * r - .331264 * g + .5 * b + 128,
                             .5 * r - .418688 * g - .081312 * b + 128], 1), 0, 255)


def to_rgb(ycc):
    y, cb, cr = ycc[:, 0], ycc[:, 1] - 128.0, ycc[:, 2] - 128.0
    return np.clip(np.stack([y + 1.402 * cr, y - .344136 * cb - .714136 * cr, y + 1.772 * cb], 1) / 255, 0, 1)


def cube_target(path):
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


def lut_target(path):
    v = np.frombuffer(Path(path).read_bytes(), np.int8, kplut.N_VERT * 3, 16).reshape(-1, 3) / 2.0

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


class Net:
    def __init__(self, rng):
        n = 3 * BRANCHES
        m1 = rng.normal(size=(3, n)) * .5
        for b in range(BRANCHES):
            m1[:, 3 * b:3 * b + 3] += np.array([[1, 1, 1], [-.2, -.35, 1.2], [1.1, -.5, -.1]]) * .8
        line = lambda: np.tile(np.linspace(0, 1, K), (n, 1)) + rng.normal(size=(n, K)) * .02
        p = dict(M1=m1, b1=.5 - m1.sum(0) * .5, L1=line(),
                 M2=np.stack([np.eye(3) + rng.normal(size=(3, 3)) * .35 for _ in range(BRANCHES)]), L2=line(),
                 M3=rng.normal(size=(BRANCHES, 3, 3)) * .05, b3=np.zeros((BRANCHES, 3)))
        p["b2"] = .5 - p["M2"].sum(1) * .5
        self.p = {k: v.astype(F32) for k, v in p.items()}
        self.off = (np.arange(n) * K).astype(np.int32)
        self.m, self.v = ({k: np.zeros_like(v) for k, v in self.p.items()} for _ in range(2))
        self.t = 0

    def look(self, table, h):
        q = np.clip(h, 0, 1) * (K - 1)
        i = np.minimum(q.astype(np.int32), K - 2)
        f, j, flat = q - i, i + self.off, table.ravel()
        d = flat[j + 1] - flat[j]
        return flat[j] + f * d, (j, f, d * (K - 1) * np.where((h < 0) | (h > 1), F32(.05), F32(1)))

    def step(self, x, want, rate, rng):
        """one step (Adam) on a batch; noise of one level stands for the rounding between the parts"""
        p, n = self.p, len(x)
        noise = lambda a: a + (rng.random(a.shape, dtype=F32) - F32(.5)) * F32(1 / 255)
        y1, c1 = self.look(p["L1"], noise(x @ p["M1"] + p["b1"]))
        y1 = noise(y1).reshape(n, BRANCHES, 3)
        y2, c2 = self.look(p["L2"], noise((np.einsum("nbi,bij->nbj", y1, p["M2"]) + p["b2"]).reshape(n, -1)))
        y2 = noise(y2).reshape(n, BRANCHES, 3)
        o = np.einsum("nbi,bij->nbj", y2, p["M3"]) + p["b3"]
        acc, mask = x, []
        for b in range(BRANCHES):
            z = acc + o[:, b]
            mask.append(np.where((z < 0) | (z > 1), F32(.05), F32(1)))
            acc = np.clip(z, 0, 1)
        e = acc - want
        ec = np.clip(e, -.15, .15)
        g, go = np.array([2, 1, 1], F32) * (2 * e + 4 * ec ** 3 / .0009) / n, np.empty_like(o)
        for b in range(BRANCHES - 1, -1, -1):
            g = g * mask[b]
            go[:, b] = g

        def back(table, c, gy):
            j, f, d = c
            gy, size = gy.reshape(n, -1), table.size
            s = np.bincount(j.ravel(), (gy * (1 - f)).ravel(), size) + np.bincount((j + 1).ravel(), (gy * f).ravel(), size)
            return s.reshape(table.shape).astype(F32), gy * d
        grad = {"M3": np.einsum("nbi,nbj->bij", y2, go), "b3": go.sum(0)}
        grad["L2"], gh = back(p["L2"], c2, np.einsum("nbj,bij->nbi", go, p["M3"]))
        gh = gh.reshape(n, BRANCHES, 3)
        grad["M2"], grad["b2"] = np.einsum("nbi,nbj->bij", y1, gh), gh.sum(0)
        grad["L1"], gh = back(p["L1"], c1, np.einsum("nbj,bij->nbi", gh, p["M2"]))
        grad["M1"], grad["b1"] = x.T @ gh, gh.sum(0)
        for k in ("L1", "L2"):                  # curves without kinks: smoother skies
            d2 = np.diff(p[k], 2, 1) * 4e-6
            grad[k][:, :-2] += d2
            grad[k][:, 1:-1] -= 2 * d2
            grad[k][:, 2:] += d2
        self.t += 1
        for k in p:
            self.m[k] = .9 * self.m[k] + .1 * grad[k]
            self.v[k] = .999 * self.v[k] + .001 * grad[k] ** 2
            p[k] -= F32(rate) * (self.m[k] / (1 - .9 ** self.t)) / (np.sqrt(self.v[k] / (1 - .999 ** self.t)) + 1e-9)
        for k in ("L1", "L2"):
            np.clip(p[k], 0, 1, out=p[k])
        for k in ("M1", "M2", "M3"):
            np.clip(p[k], -3.9, 3.9, out=p[k])
        return float((e * e).mean())


def fast():
    """kpunit_fit.c, compiled; None without a C compiler: then the same in numpy, circa 40 times slower"""
    cc = shutil.which("clang") or shutil.which("gcc") or shutil.which("cc")
    if not cc:
        return None
    with tempfile.TemporaryDirectory() as t:
        so = Path(t) / "fit.so"
        r = subprocess.run([cc, "-O3", "-ffast-math", "-march=native", "-shared", "-fPIC", str(Path(__file__).with_name("kpunit_fit.c")), "-o", str(so), "-lm"],
                           capture_output=True)
        return None if r.returncode else ctypes.CDLL(str(so))


def fit(target, steps=24000, seed=1, count=600000):
    rng = np.random.default_rng(seed)
    a, half = rng.random((count, 3)), count // 2       # half of the colours everywhere, half pale as in most photos
    a[:half] = np.clip(rng.random((half, 1)) + rng.gamma(1.2, .12, (half, 1)) * rng.normal(size=(half, 3)), 0, 1)
    pool = to_ycc(a)
    want, x, net = (target(pool) / 255).astype(F32), (pool / 255).astype(F32), Net(rng)
    lib = fast()
    if lib:
        p, s3 = net.p, lambda b: slice(3 * b, 3 * b + 3)
        flat = np.concatenate([np.concatenate([q.ravel() for q in (
            p["M1"][:, s3(b)], p["b1"][s3(b)], p["L1"][s3(b)], p["M2"][b], p["b2"][b], p["L2"][s3(b)], p["M3"][b], p["b3"][b])])
            for b in range(BRANCHES)]).astype(F32)
        ptr = lambda q: q.ctypes.data_as(ctypes.c_void_p)
        x, want = np.ascontiguousarray(x), np.ascontiguousarray(want)
        lib.fit(ptr(flat), ptr(x), ptr(want), count, steps, 3072, ctypes.c_uint64(seed + 1))
        out = {k: np.empty_like(v) for k, v in p.items()}
        for b, f in enumerate(flat.reshape(BRANCHES, -1)):
            m1, b1, l1, m2, b2, l2, m3, b3 = np.split(f, np.cumsum([9, 3, 3 * K, 9, 3, 3 * K, 9]))
            out["M1"][:, s3(b)], out["b1"][s3(b)], out["L1"][s3(b)] = m1.reshape(3, 3), b1, l1.reshape(3, K)
            out["M2"][b], out["b2"][b], out["L2"][s3(b)] = m2.reshape(3, 3), b2, l2.reshape(3, K)
            out["M3"][b], out["b3"][b] = m3.reshape(3, 3), b3
        return out
    for i in range(steps):
        rate = 4e-3 * min(1, (i + 1) / 300) * (.5 * (1 + np.cos(np.pi * i / steps)) + .004)
        j = rng.integers(0, count, 3072)
        net.step(x[j], want[j], rate, rng)
        if i % 4000 == 3999:
            print(f"  {i + 1} of {steps}", flush=True)
    return net.p


def off(data, target, count=60000):
    """how far an .IIP file is from the LUT: the mean over all colours, over pale ones, and what 99 % of all stay below"""
    r = np.random.default_rng(9)
    pale = np.clip(r.random((count, 1)) + r.gamma(1.2, .05, (count, 1)) * r.normal(size=(count, 3)), 0, 1)
    x = [np.rint(to_ycc(c)).astype(int) for c in (r.random((count, 3)), pale)]
    e = [abs(apply(data, c) - target(c.astype(float))) for c in x]
    return float(e[0].mean()), float(e[1].mean()), float(np.percentile(e[0], 99))


def one_fit(job):
    lut, seed = job
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "a.LUT"
        f.write_bytes(lut)
        target = lut_target(f)
        data = blob(fit(target, seed=seed), lut)
        return lut, data, off(data, target)


def paper_lut(b):
    """the .LUT inside PAPER/Pnnp.BIN (kpfilms.py paper_blob)"""
    n = struct.unpack_from("<3I", b, 8) if b[:4] == b"KPP1" else (0, 0, 0)
    return b[len(b) - n[2]:] if n[2] and len(b) == 40 + sum(n) else None


def card(root, tries):
    luts = {}                                   # .IIP file -> its .LUT
    for f in sorted(root.rglob("*")):
        if f.name[:2] != "._" and f.suffix == ".LUT":
            luts[f.with_suffix(".IIP")] = f.read_bytes()
        elif f.name[:2] != "._" and f.suffix == ".BIN" and f.parent.name in ("PAPER", "PAPER2"):
            luts[f.with_suffix(".IIP")] = paper_lut(f.read_bytes())
    luts = {f: v for f, v in luts.items() if v}
    have = {}
    for f in root.rglob("*.IIP"):
        b = b"" if f.name[:2] == "._" else f.read_bytes()
        if len(b) == 6448 and b[:4] == b"KPXU" and struct.unpack_from("<I", b, 12)[0] == fnv(b[16:]):
            have[struct.unpack_from("<I", b, 8)[0]] = b
    todo = [v for v in dict.fromkeys(luts.values()) if fnv(v) not in have]
    print(f"{len(luts)} files, {len(set(luts.values()))} different LUTs, {len(todo)} to work out", flush=True)
    best, done = {}, {}
    with multiprocessing.Pool() as pool:
        for lut, data, e in pool.imap_unordered(one_fit, [(v, s) for v in todo for s in range(1, tries + 1)]):
            done[lut] = done.get(lut, 0) + 1
            if lut not in best or e[0] + 2 * e[1] < best[lut][1][0] + 2 * best[lut][1][1]:     # pale colours count more
                best[lut] = data, e
            if done[lut] == tries:
                data, e = best[lut]
                files = [f for f, v in luts.items() if v == lut]
                for f in files:
                    f.write_bytes(data)
                print(f"{' '.join(f'{f.parent.name}/{f.stem}' for f in files)}: off by {e[0]:.2f} levels of 255 on average, "
                      f"pale colours {e[1]:.2f}, 99 % below {e[2]:.1f}", flush=True)
    for f, v in luts.items():
        if fnv(v) in have and not (f.exists() and f.read_bytes() == have[fnv(v)]):
            f.write_bytes(have[fnv(v)])


def main(a):
    if len(a) >= 4 and a[0] == "fit" and a[2] in ("--cube", "--lut"):
        target = (cube_target if a[2] == "--cube" else lut_target)(a[3])
        net = fit(target, int(a[4]) if len(a) > 4 else 24000)
        np.savez(a[1], **net)
        x = np.rint(to_ycc(np.random.default_rng(9).random((100000, 3)))).astype(int)
        lut = b"D2ML\x01".ljust(kplut.D2ML_LEN, b"\0")
        e = abs(apply(blob(net, lut), x) - target(x.astype(float)))
        print(f"over all colours: off by {e.mean():.2f} levels of 255 on average, 99 % below {np.percentile(e, 99):.1f}")
    elif len(a) in (2, 3) and a[0] == "card":
        card(Path(a[1]), int(a[2]) if len(a) > 2 else 3)
    elif len(a) >= 3 and a[0] == "pack":
        net = np.load(a[1])
        for f in map(Path, a[2:]):
            f.with_suffix(".IIP").write_bytes(blob(net, f.read_bytes()))
            print(f"Wrote {f.with_suffix('.IIP')}")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
