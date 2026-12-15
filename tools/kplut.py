""".cube -> 3D LUT for the KP (a port of sigma-dp2m-cfw `crates/dp2m/src/lut.rs`; the solver, lattice,
interpolation and file layout are that project's work, MIT License, Copyright (c) 2026 Shaurya Singh; keep this notice
with the code).

Usage:
  python3 kplut.py fit IN.cube OUT.LUT [--tag NAME]
"""
import json
import math
import struct
import sys
from pathlib import Path

NY, NCB, NCR = 17, 9, 9
N_VERT = NY * NCB * NCR
D2ML_LEN = 0x1040
LAMBDA_MEMBRANE = 0.10
LAMBDA_TIKHONOV = 0.005
EDGE_W_Y = 1.0
EDGE_W_C = 0.25
N_GRID = 17
N_GRAY = 65


def rgb_to_ycbcr(rgb):
    r, g, b = rgb[0] * 255.0, rgb[1] * 255.0, rgb[2] * 255.0
    return [
        min(max(0.299 * r + 0.587 * g + 0.114 * b, 0.0), 255.0),
        min(max(-0.168736 * r - 0.331264 * g + 0.500 * b + 128.0, 0.0), 255.0),
        min(max(0.500 * r - 0.418688 * g - 0.081312 * b + 128.0, 0.0), 255.0),
    ]


def ycbcr_to_rgb(ycc):
    y, cb, cr = ycc[0], ycc[1] - 128.0, ycc[2] - 128.0
    return [min(max((y + 1.402 * cr) / 255.0, 0.0), 1.0),
            min(max((y - 0.344136 * cb - 0.714136 * cr) / 255.0, 0.0), 1.0),
            min(max((y + 1.772 * cb) / 255.0, 0.0), 1.0)]


class CubeLut:
    def __init__(self, text):
        size, title = None, None
        dmin, dmax = [0.0] * 3, [1.0] * 3
        rows = []
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("TITLE"):
                t = line[5:].strip().strip('"').strip()
                title = t or title
                continue
            if line.startswith("DOMAIN_MIN"):
                dmin = [float(v) for v in line[10:].split()]
                continue
            if line.startswith("DOMAIN_MAX"):
                dmax = [float(v) for v in line[10:].split()]
                continue
            if line.startswith("LUT_3D_INPUT_RANGE"):
                lo, hi = (float(v) for v in line[18:].split())
                dmin, dmax = [lo] * 3, [hi] * 3
                continue
            if line.startswith("LUT_3D_SIZE"):
                size = int(line[11:].strip())
                if not 2 <= size <= 256:
                    raise ValueError(f"invalid LUT_3D_SIZE {size}")
                continue
            if line.startswith("LUT_1D_"):
                raise ValueError("1D .cube LUTs are not supported; export a 3D .cube LUT")
            parts = line.split()
            if len(parts) == 3:
                try:
                    rows.append([float(p) for p in parts])
                except ValueError:
                    pass
        if size is None:
            raise ValueError("missing LUT_3D_SIZE in .cube")
        if len(rows) != size ** 3:
            raise ValueError(f"invalid .cube LUT: size={size}, rows={len(rows)} (expected {size ** 3})")
        self.size, self.title, self.dmin, self.dmax, self.data = size, title, dmin, dmax, rows

    def eval(self, rgb):
        s = self.size
        sm1 = float(s - 1)
        p = [0.0] * 3
        for c in range(3):
            norm = min(max((rgb[c] - self.dmin[c]) / (self.dmax[c] - self.dmin[c]), 0.0), 1.0)
            p[c] = norm * sm1
        i0 = [min(int(math.floor(v)), s - 2) for v in p]
        f = [p[0] - i0[0], p[1] - i0[1], p[2] - i0[2]]
        d = self.data

        def at(r, g, b):
            return d[(b * s + g) * s + r]

        def lerp(a, b, t):
            return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]

        r0, g0, b0 = i0
        c00 = lerp(at(r0, g0, b0), at(r0 + 1, g0, b0), f[0])
        c01 = lerp(at(r0, g0, b0 + 1), at(r0 + 1, g0, b0 + 1), f[0])
        c10 = lerp(at(r0, g0 + 1, b0), at(r0 + 1, g0 + 1, b0), f[0])
        c11 = lerp(at(r0, g0 + 1, b0 + 1), at(r0 + 1, g0 + 1, b0 + 1), f[0])
        c0 = lerp(c00, c10, f[1])
        c1 = lerp(c01, c11, f[1])
        return [min(max(v, 0.0), 1.0) for v in lerp(c0, c1, f[2])]


SY, SCB, SCR = NCB * NCR, NCR, 1


def tetra_weights(ycc):
    y = min(max(ycc[0], 0.0), 255.0)
    cb = min(max(ycc[1], 0.0), 255.0)
    cr = min(max(ycc[2], 0.0), 255.0)
    iy = min(int(math.floor(y / 16.0)), NY - 2)
    icb = min(int(math.floor(cb / 32.0)), NCB - 2)
    icr = min(int(math.floor(cr / 32.0)), NCR - 2)
    fx = (y - iy * 16.0) / 16.0
    fy = (cb - icb * 32.0) / 32.0
    fz = (cr - icr * 32.0) / 32.0
    p0 = iy * SY + icb * SCB + icr * SCR
    p3 = p0 + SY + SCB + SCR
    if fx >= fy and fy >= fz:
        d1, d2, a, b, c = SY, SY + SCB, fx, fy, fz
    elif fx >= fz and fz > fy:
        d1, d2, a, b, c = SY, SY + SCR, fx, fz, fy
    elif fz > fx and fx >= fy:
        d1, d2, a, b, c = SCR, SY + SCR, fz, fx, fy
    elif fz >= fy and fy > fx:
        d1, d2, a, b, c = SCR, SCB + SCR, fz, fy, fx
    elif fy > fz and fz >= fx:
        d1, d2, a, b, c = SCB, SCB + SCR, fy, fz, fx
    else:
        d1, d2, a, b, c = SCB, SY + SCB, fy, fx, fz
    return (p0, p0 + d1, p0 + d2, p3), (1.0 - a, a - b, b - c, c)


class System:
    def __init__(self, samples, lambda_membrane):
        self.rows = []
        for ycc, sw in samples:
            idx, w = tetra_weights(ycc)
            self.rows.append((idx, w, sw))
        self.nbrs = [[] for _ in range(N_VERT)]
        self.deg_w = [0.0] * N_VERT
        for iy in range(NY):
            for icb in range(NCB):
                for icr in range(NCR):
                    u = (iy * NCB + icb) * NCR + icr
                    for dy, dcb, dcr, ew in ((-1, 0, 0, EDGE_W_Y), (1, 0, 0, EDGE_W_Y), (0, -1, 0, EDGE_W_C),
                                             (0, 1, 0, EDGE_W_C), (0, 0, -1, EDGE_W_C), (0, 0, 1, EDGE_W_C)):
                        ny, ncb, ncr = iy + dy, icb + dcb, icr + dcr
                        if 0 <= ny < NY and 0 <= ncb < NCB and 0 <= ncr < NCR:
                            self.nbrs[u].append(((ny * NCB + ncb) * NCR + ncr, ew))
                            self.deg_w[u] += ew
        diag = [0.0] * N_VERT
        for idx, w, sw in self.rows:
            for k in range(4):
                diag[idx[k]] += sw * w[k] * w[k]
        for u in range(N_VERT):
            diag[u] += lambda_membrane * self.deg_w[u] + LAMBDA_TIKHONOV
        self.diag = diag
        self.lm = lambda_membrane

    def apply(self, x, out):
        for i in range(N_VERT):
            out[i] = 0.0
        for idx, w, sw in self.rows:
            i0, i1, i2, i3 = idx
            ax = sw * (w[0] * x[i0] + w[1] * x[i1] + w[2] * x[i2] + w[3] * x[i3])
            out[i0] += w[0] * ax
            out[i1] += w[1] * ax
            out[i2] += w[2] * ax
            out[i3] += w[3] * ax
        lm, deg = self.lm, self.deg_w
        for u in range(N_VERT):
            s = deg[u] * x[u]
            for v, ew in self.nbrs[u]:
                s -= ew * x[v]
            out[u] += lm * s + LAMBDA_TIKHONOV * x[u]

    def solve_pcg(self, rhs):
        n = N_VERT
        x = [0.0] * n
        r = list(rhs)
        diag = self.diag
        z = [r[i] / diag[i] for i in range(n)]
        p = list(z)
        ap = [0.0] * n
        rz = 0.0
        for a, b in zip(r, z):
            rz += a * b
        for _ in range(400):
            if rz < 1e-18:
                break
            self.apply(p, ap)
            pap = 0.0
            for a, b in zip(p, ap):
                pap += a * b
            if pap <= 0.0:
                break
            alpha = rz / pap
            for i in range(n):
                x[i] += alpha * p[i]
                r[i] -= alpha * ap[i]
                z[i] = r[i] / diag[i]
            rz_new = 0.0
            for a, b in zip(r, z):
                rz_new += a * b
            beta = rz_new / rz
            for i in range(n):
                p[i] = z[i] + beta * p[i]
            rz = rz_new
        return x


def solve_ycc_3dlut_q1(eval_in, eval_ref, lambda_membrane):
    ycc_in, ycc_out = [], []
    for ir in range(N_GRID):
        for ig in range(N_GRID):
            for ib in range(N_GRID):
                rgb = [ir / float(N_GRID - 1), ig / float(N_GRID - 1), ib / float(N_GRID - 1)]
                src, clipped = eval_in(rgb)
                ycc_in.append((rgb_to_ycbcr(src), 0.15 if clipped else 1.0))
                ycc_out.append(rgb_to_ycbcr(eval_ref(rgb)))
    for k in range(N_GRAY):
        g = k / float(N_GRAY - 1)
        src, _ = eval_in([g, g, g])
        ycc_in.append((rgb_to_ycbcr(src), 2.5))
        ycc_out.append(rgb_to_ycbcr(eval_ref([g, g, g])))
    sys_ = System(ycc_in, lambda_membrane)
    out = bytearray(N_VERT * 3)
    for ch in range(3):
        rhs = [0.0] * N_VERT
        for row_i, (idx, w, sw) in enumerate(sys_.rows):
            d = sw * (ycc_out[row_i][ch] - ycc_in[row_i][0][ch])
            for k in range(4):
                rhs[idx[k]] += w[k] * d
        for u, v in enumerate(sys_.solve_pcg(rhs)):
            q = int(min(max(float(round(v * 2.0)), -126.0), 126.0))
            out[u * 3 + ch] = q & 0xFF
    return sys_, ycc_in, ycc_out, bytes(out)


def i8(b):
    return b - 256 if b > 127 else b


def eval_lut_float(lut, ycc):
    idx, w = tetra_weights(ycc)
    return [min(max(ycc[ch] + sum(w[k] * i8(lut[idx[k] * 3 + ch]) * 0.5 for k in range(4)), 0.0), 255.0)
            for ch in range(3)]


def fit_stats(sys_, ycc_in, ycc_out, lut):
    n_cube = N_GRID ** 3
    errs, gray_sum = [], 0.0
    for row_i, (idx, w, _) in enumerate(sys_.rows):
        for ch in range(3):
            delta = sum(w[k] * i8(lut[idx[k] * 3 + ch]) * 0.5 for k in range(4))
            pred = min(max(ycc_in[row_i][0][ch] + delta, 0.0), 255.0)
            e = abs(pred - ycc_out[row_i][ch])
            if row_i < n_cube:
                errs.append(e)
            else:
                gray_sum += e
    errs.sort()
    return {"mae": sum(errs) / len(errs), "p95": errs[len(errs) * 95 // 100], "max": errs[-1],
            "gray_mae": gray_sum / (N_GRAY * 3)}


def d2ml_blob(lut, tag):
    blob = bytearray(D2ML_LEN)
    blob[0:4] = b"D2ML"
    blob[4] = 1
    t = bytes(c for c in tag.encode("ascii", "replace") if 0x20 <= c < 0x7F)[:7]
    blob[9:9 + len(t)] = t
    blob[0x10:0x10 + N_VERT * 3] = lut
    return bytes(blob)


def main():
    a = sys.argv[1:]
    if len(a) < 3 or a[0] != "fit":
        print(__doc__)
        sys.exit(2)
    cube = CubeLut(Path(a[1]).read_text())
    tag = a[a.index("--tag") + 1] if "--tag" in a else (cube.title or Path(a[1]).stem)
    sys_, yi, yo, lut = solve_ycc_3dlut_q1(lambda rgb: (rgb, False), cube.eval, LAMBDA_MEMBRANE)
    st = fit_stats(sys_, yi, yo, lut)
    blob = d2ml_blob(lut, tag)
    Path(a[2]).write_bytes(blob)
    print(f"Wrote {a[2]} ({len(blob)} B, cube {cube.size}^3): YCbCr MAE={st['mae']:.2f} P95={st['p95']:.2f} "
          f"max={st['max']:.2f} LSB")


if __name__ == "__main__":
    main()
