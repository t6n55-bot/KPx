""".cube -> KP look (fw 1.31) for one Custom Image preset, plus a model for `kplut.py fit --hw`.

Usage:
  python3 cube2kp.py fit IN.cube OUTDIR [--preset ID] [--mc pre|post] [--smooth S]
  python3 cube2kp.py calib

Writes OUTDIR/model.json, OUTDIR/KPHB/FILMS/Pnn.LK, Pnn.TN and OUTDIR/KPHB/LOOK.BIN, and prints a fit report.
"""
import json
import math
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kpcurves
import kpfilms  # noqa: E402
import kplut  # noqa: E402

MCYC_CB = (-43, -85, 128)
MCYC_CR = (128, -107, -21)
MCB_A, MCB_B = kpfilms.MCB_AB
QUAD = kpfilms.QUAD_SECTORS            # zone (q, bin) -> sector; ring order 1..11, 0 = hue 0..360 in 30 deg steps
RING = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 0]
BASIS = ((1.0, -1.0, 0.0), (0.0, 1.0, -1.0))   # sum-zero directions: rows keep summing to 1 (white stays neutral)


# --- curves --------------------------------------------------------------------------------------------------

def stock_inputs():
    img = kpfilms.MAIN.read_bytes()
    T = struct.unpack_from(f"<{kpfilms.N}H", img, kpfilms.TONE - kpfilms.RAM)
    curves = kpcurves.preset_curves(img)
    return img, T, curves


def knots_stock(T, C):
    """display value (0..1) per gamma index k for the stock path: T[C(k)] / 64 / 255 (8-bit LUT, unrounded)"""
    return [min(255.0, T[min(16384, C[k])] / 64.0) / 255.0 for k in range(256)]


def curve(g, x):
    u = min(max(x, 0.0), 1.0) * 255.0
    i = min(int(u), 254)
    f = u - i
    return g[i] + (g[i + 1] - g[i]) * f


def curve_inv(g, v):
    """x with curve(g, x) = v for a non-decreasing g; flat runs give their midpoint; clipped -> (x, True)"""
    if v <= g[0]:
        return 0.0, v < g[0] - 1e-9 or g[1] == g[0]
    if v >= g[255]:
        return 1.0, True
    lo, hi = 0, 255
    while hi - lo > 1:
        m = (lo + hi) // 2
        if g[m] <= v:
            lo = m
        else:
            hi = m
    if g[hi] == g[lo]:
        return (lo + 0.5) / 255.0, False
    return (lo + (v - g[lo]) / (g[hi] - g[lo])) / 255.0, False


def fit_curve(pairs, smooth=2.0):
    """least-squares piecewise-linear curve on 256 knots from (x, target, weight), 2nd-difference smoothing, then
    made non-decreasing and clamped to [0, 1]"""
    n = 256
    A = [[0.0] * n for _ in range(n)]
    b = [0.0] * n
    for x, t, w in pairs:
        u = min(max(x, 0.0), 1.0) * 255.0
        i = min(int(u), 254)
        f = u - i
        for (p, wp) in ((i, 1 - f), (i + 1, f)):
            b[p] += w * wp * t
            A[p][i] += w * wp * (1 - f)
            A[p][i + 1] += w * wp * f
    for k in range(1, n - 1):            # smooth * (g[k-1] - 2 g[k] + g[k+1])^2
        c = (k - 1, k, k + 1)
        d = (1.0, -2.0, 1.0)
        for a in range(3):
            for e in range(3):
                A[c[a]][c[e]] += smooth * d[a] * d[e]
    for k in range(n):
        A[k][k] += 1e-6
    g = solve_dense(A, b)
    for k in range(1, n):
        g[k] = max(g[k], g[k - 1])
    return [min(max(v, 0.0), 1.0) for v in g]


def solve_dense(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        piv = M[c][c]
        if abs(piv) < 1e-15:
            continue
        lo = max(0, c - 4)
        for r in range(c + 1, n):
            f = M[r][c] / piv
            if f:
                Mr, Mc = M[r], M[c]
                for k in range(c, n + 1):
                    Mr[k] -= f * Mc[k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        s = M[r][n] - sum(M[r][k] * x[k] for k in range(r + 1, n))
        x[r] = s / M[r][r] if abs(M[r][r]) > 1e-15 else 0.0
    return x


# --- hue zones -----------------------------------------------------------------------------------------------

def sector_of(v, quad=QUAD, a_cut=MCB_A, b_cut=MCB_B):
    cb = sum(c * x for c, x in zip(MCYC_CB, v))
    cr = sum(c * x for c, x in zip(MCYC_CR, v))
    if cb >= 0 and cr >= 0:
        q, start = 0, cb
    elif cb < 0 and cr >= 0:
        q, start = 1, cr
    elif cb < 0 and cr < 0:
        q, start = 2, cb
    else:
        q, start = 3, cr
    den = abs(cb) + abs(cr)
    ratio = abs(start) * 2048.0 / den if den else 0.0
    b = 0 if ratio >= a_cut else 1 if ratio >= b_cut else 2
    return quad[q][b]


def mat_apply(m, v):
    return [m[0] * v[0] + m[1] * v[1] + m[2] * v[2], m[3] * v[0] + m[4] * v[1] + m[5] * v[2],
            m[6] * v[0] + m[7] * v[1] + m[8] * v[2]]


IDENT = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]


# --- the model -----------------------------------------------------------------------------------------------

def forward(model, x):
    """linear x -> display rgb of the hardware look"""
    z = mat_apply(model["M"], x)
    if model["mc"] == "pre":
        z = mat_apply(model["S"][sector_of(z)], z)
        return [curve(model["G"], v) for v in z]
    o = [curve(model["G"], v) for v in z]
    return [min(max(v, 0.0), 1.0) for v in mat_apply(model["S"][sector_of(o)], o)]


def eval_hw(model, rgb):
    """stock display rgb -> (hardware look rgb, clipped) for kplut's residual fit"""
    x, clip = [], False
    for v in rgb:
        xi, c = curve_inv(model["Gs"], v)
        x.append(xi)
        clip |= c
    out = forward(model, x)
    return [min(max(v, 0.0), 1.0) for v in out], clip


def load_model(path):
    d = json.loads(Path(path).read_text())
    return d["quantised"]


def samples(cube, Gs):
    out = []
    n = kplut.N_GRID
    for ir in range(n):
        for ig in range(n):
            for ib in range(n):
                rgb = [ir / (n - 1), ig / (n - 1), ib / (n - 1)]
                xs = [curve_inv(Gs, v) for v in rgb]
                clip = any(c for _, c in xs)
                out.append(([v for v, _ in xs], cube.eval(rgb), 0.15 if clip else 1.0, rgb))
    for k in range(kplut.N_GRAY):
        g = k / (kplut.N_GRAY - 1)
        xs = [curve_inv(Gs, g)[0]] * 3
        out.append((xs, cube.eval([g, g, g]), 2.5, [g, g, g]))
    return out


def solve_rows_sum1(groups, ridge, neigh, nsec):
    """per output row: unknown sum-zero offsets u_s (2 per group) from identity; data (v, y, w) per group;
    ridge * |u_s|^2 + neigh * |u_s - u_s'|^2 over ring neighbours. Returns nsec x 9 matrices."""
    mats = [IDENT[:] for _ in range(nsec)]
    for r in range(3):
        n = 2 * nsec
        A = [[0.0] * n for _ in range(n)]
        b = [0.0] * n
        for s in range(nsec):
            for v, y, w in groups[s]:
                if not isinstance(w, float):
                    w = w[r]                                  # per-row weight (display-space slope of the curve)
                base = v[r]                                   # identity row r applied to v
                phi = [sum(BASIS[j][c] * v[c] for c in range(3)) for j in range(2)]
                res = y[r] - base
                for j in range(2):
                    b[2 * s + j] += w * phi[j] * res
                    for k in range(2):
                        A[2 * s + j][2 * s + k] += w * phi[j] * phi[k]
            G = [[sum(BASIS[j][c] * BASIS[k][c] for c in range(3)) for k in range(2)] for j in range(2)]
            for j in range(2):
                for k in range(2):
                    A[2 * s + j][2 * s + k] += ridge * G[j][k]
        if nsec > 1:
            for i in range(nsec):
                s, t = RING[i], RING[(i + 1) % nsec]
                for j in range(2):
                    for k in range(2):
                        g = neigh * sum(BASIS[j][c] * BASIS[k][c] for c in range(3))
                        A[2 * s + j][2 * s + k] += g
                        A[2 * t + j][2 * t + k] += g
                        A[2 * s + j][2 * t + k] -= g
                        A[2 * t + j][2 * s + k] -= g
        u = solve_dense(A, b)
        for s in range(nsec):
            for c in range(3):
                mats[s][3 * r + c] += u[2 * s] * BASIS[0][c] + u[2 * s + 1] * BASIS[1][c]
    return mats


def slope(g, y):
    """display change per linear change at y (for Gauss-Newton weights), floored so dark/flat parts still count"""
    h = 1.0 / 255.0
    d = (curve(g, y + h) - curve(g, y - h)) / (2 * h)
    return max(d, 0.05)


def fit(cube, Gs, mc="pre", iters=6, smooth=2.0, ridge_m=1e-3, ridge_s=0.02, neigh=0.5, log=print):
    """alternating least squares; the linear-domain solves are weighted by the curve's slope squared so that they
    approximate errors in display values. Keeps the best iteration (YCbCr MAE)."""
    data = samples(cube, Gs)
    model = {"M": IDENT[:], "S": [IDENT[:] for _ in range(12)], "G": Gs[:], "Gs": Gs, "mc": mc}
    best, best_e = None, None
    for it in range(iters):
        G = model["G"]
        if mc == "pre":
            lin = []
            for _, tgt, w, _ in data:
                inv = [curve_inv(G, t) for t in tgt]
                y = [v for v, _ in inv]
                wc = w * (0.15 if any(c for _, c in inv) else 1.0)
                lin.append((y, tuple(wc * slope(G, v) ** 2 for v in y)))
            model["M"] = solve_rows_sum1([[(x, y, w) for (x, _, _, _), (y, w) in zip(data, lin)]], ridge_m, 0, 1)[0]
            groups = [[] for _ in range(12)]
            for (x, _, _, _), (y, w) in zip(data, lin):
                z = mat_apply(model["M"], x)
                groups[sector_of(z)].append((z, y, w))
            model["S"] = solve_rows_sum1(groups, ridge_s, neigh, 12)
            pairs = []
            for x, tgt, w, _ in data:
                z = mat_apply(model["M"], x)
                z = mat_apply(model["S"][sector_of(z)], z)
                for c in range(3):
                    pairs.append((z[c], tgt[c], w))
            model["G"] = fit_curve(pairs, smooth)
        else:
            # post: o = G(M x) (display), out = S_zone(o) o. S in display space (exact LS), then G on S^-1 t,
            # then M on G^-1(S^-1 t) (slope-weighted). Starts from M = I.
            groups = [[] for _ in range(12)]
            for x, tgt, w, _ in data:
                o = [curve(G, v) for v in mat_apply(model["M"], x)]
                groups[sector_of(o)].append((o, tgt, w))
            model["S"] = solve_rows_sum1(groups, ridge_s, neigh, 12)
            pairs, lin = [], []
            for x, tgt, w, _ in data:
                z = mat_apply(model["M"], x)
                o = [curve(G, v) for v in z]
                want = [min(max(v, 0.0), 1.0) for v in mat_apply(inv3(model["S"][sector_of(o)]), tgt)]
                for c in range(3):
                    pairs.append((z[c], want[c], w))
            model["G"] = fit_curve(pairs, smooth)
            G = model["G"]
            for x, tgt, w, _ in data:
                o = [curve(G, v) for v in mat_apply(model["M"], x)]
                want = [min(max(v, 0.0), 1.0) for v in mat_apply(inv3(model["S"][sector_of(o)]), tgt)]
                inv = [curve_inv(G, t) for t in want]
                y = [v for v, _ in inv]
                wc = w * (0.15 if any(c for _, c in inv) else 1.0)
                lin.append((x, y, tuple(wc * slope(G, v) ** 2 for v in y)))
            model["M"] = solve_rows_sum1([lin], ridge_m, 0, 1)[0]
        e = report(model, data, None)
        log(f"  iter {it + 1}: dE76 mean {e['de_mean']:.2f} p95 {e['de_p95']:.2f}  YCbCr MAE {e['ycc_mae']:.2f}")
        if best_e is None or e["ycc_mae"] < best_e:
            best_e = e["ycc_mae"]
            best = {k: (json.loads(json.dumps(v)) if k != "Gs" else v) for k, v in model.items()}
    return best, data


def inv3(m):
    a, b, c, d, e, f, g, h, i = m
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    if abs(det) < 1e-12:
        return IDENT[:]
    return [(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det,
            (f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det,
            (d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det]


# --- colour error --------------------------------------------------------------------------------------------

def srgb_to_lab(rgb):
    def lin(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(min(max(v, 0.0), 1.0)) for v in rgb)
    X = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    Y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    Z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    fx, fy, fz = f(X), f(Y), f(Z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def report(model, data, label):
    des, ycc = [], []
    n = kplut.N_GRID ** 3
    for i, (x, tgt, w, rgb) in enumerate(data[:n]):
        out = forward(model, x) if model is not None else rgb
        a, b = srgb_to_lab(out), srgb_to_lab(tgt)
        des.append(math.dist(a, b))
        yo, yt = kplut.rgb_to_ycbcr(out), kplut.rgb_to_ycbcr(tgt)
        ycc += [abs(p - q) for p, q in zip(yo, yt)]
    des.sort()
    r = {"de_mean": sum(des) / len(des), "de_p95": des[len(des) * 95 // 100], "de_max": des[-1],
         "ycc_mae": sum(ycc) / len(ycc)}
    if label:
        print(f"{label:28s} dE76 mean {r['de_mean']:5.2f}  p95 {r['de_p95']:5.2f}  max {r['de_max']:5.2f}   "
              f"YCbCr MAE {r['ycc_mae']:.2f} levels")
    return r


# --- quantise and write --------------------------------------------------------------------------------------

def q_rows(m, one, lim):
    out = []
    for r in range(3):
        row = [round(v * one) for v in m[3 * r:3 * r + 3]]
        row[r] += one - sum(row)
        out += [max(-lim, min(lim, v)) for v in row]
    return out


def quantise(model, T_stock, C_preset):
    Mq = q_rows(model["M"], 8192, 32767)
    Sq = [q_rows(s, 1024, 2047) for s in model["S"]]
    W = [model["G"][k] * 255.0 * 64.0 for k in range(256)]     # 14-bit scale wanted at index k
    for k in range(1, 256):
        W[k] = max(W[k], W[k - 1])
    T = tone_from_w(W, C_preset)
    Gq = [min(255, T[min(16384, C_preset[k])] >> 6) / 255.0 for k in range(256)]
    q = {"M": [v / 8192 for v in Mq], "S": [[v / 1024 for v in s] for s in Sq], "G": Gq, "Gs": model["Gs"],
         "mc": model["mc"]}
    return q, Mq, Sq, T


def tone_from_w(W, C):
    """T[x] = W(C^-1(x)) as kpfilms.tone_table (C non-decreasing, linear between knots)"""
    C = list(C)
    for k in range(1, 256):
        C[k] = max(C[k], C[k - 1])
    T, k = [], 0
    for x in range(kpfilms.N):
        while k < 254 and C[k + 1] <= x:
            k += 1
        lo, hi = C[k], C[k + 1]
        if x >= C[255]:
            v = W[255]
        elif hi == lo:
            v = W[k]
        else:
            v = W[k] + (W[k + 1] - W[k]) * (x - lo) / (hi - lo)
        T.append(min(16383, max(0, round(v))))
    return T


def write_outputs(outdir, pid, img, Mq, Sq, T, model_json):
    k = outdir / "KPHB"
    (k / "FILMS").mkdir(parents=True, exist_ok=True)
    stock_sectors = list(struct.unpack_from("<108i", img, kpfilms.SECT - kpfilms.RAM))
    mc = [v for s in Sq for v in s]
    (k / "FILMS" / f"P{pid:02d}.LK").write_bytes(kpfilms.words_of(kpfilms.mc_words(mc, stock_sectors)))
    (k / "FILMS" / f"P{pid:02d}.TN").write_bytes(struct.pack(f"<{kpfilms.N}H", *T))
    lo, hi = kpfilms.MAT0 & ~3, (kpfilms.MAT0 + 11 * 18 + 3) & ~3
    region = bytearray(img[lo - kpfilms.RAM:hi - kpfilms.RAM])
    struct.pack_into("<9h", region, kpfilms.MAT0 + 18 * kpfilms.SLOT[pid] - lo, *Mq)
    boot = [(lo + i, int.from_bytes(region[i:i + 4], "little")) for i in range(0, len(region), 4)
            if region[i:i + 4] != img[lo - kpfilms.RAM + i:lo - kpfilms.RAM + i + 4]]
    (k / "LOOK.BIN").write_bytes(kpfilms.words_of(boot))
    (outdir / "model.json").write_text(json.dumps(model_json))
    return len(boot)


# --- calibration against camera measurements -----------------------------------------------------------------

def phi_of(rgb):
    y, cb, cr = kplut.rgb_to_ycbcr(rgb)
    return math.degrees(math.atan2(cr - 128, cb - 128)) % 360, math.hypot(cb - 128, cr - 128)


def calib():
    img, T, curves = stock_inputs()
    Gs = knots_stock(T, curves[0][0])
    d = kpfilms.PACK.read_bytes()
    to = struct.unpack_from(">108h", d, 32 + 72)
    S = [[v / 1024 for v in to[9 * s:9 * s + 9]] for s in range(12)]
    quad_to = [(1, 1, 3), (4, 5, 1), (7, 8, 9), (1, 1, 1)]          # 13p/13r Teal & Orange layout (A 30, B 60 deg)
    print("Teal & Orange (13r): measured chroma B/A x1.20-1.29 at output phi 105-165, x1.00 at 165-180")
    res = {}
    for mc in ("pre", "post"):
        bins = {}
        shift = []
        n = 22
        for ir in range(n):
            for ig in range(n):
                for ib in range(n):
                    x = [((ir + 0.5) / n) ** 2 * 0.9, ((ig + 0.5) / n) ** 2 * 0.9, ((ib + 0.5) / n) ** 2 * 0.9]
                    a = [curve(Gs, v) for v in x]
                    if mc == "pre":
                        b = [curve(Gs, v) for v in mat_apply(S[sector_of(x, quad_to, 1298, 750)], x)]
                    else:
                        b = [min(max(v, 0.0), 1.0) for v in mat_apply(S[sector_of(a, quad_to, 1298, 750)], a)]
                    pa, ca = phi_of(a)
                    pb, cb = phi_of(b)
                    if ca < 12:
                        continue
                    bins.setdefault(int(pa // 15) * 15, []).append(cb / ca)
                    # 13m: hue shift MC input -> output near red (MC input phi 80..115)
                    cbi = sum(c * v for c, v in zip(MCYC_CB, x))
                    cri = sum(c * v for c, v in zip(MCYC_CR, x))
                    pin = math.degrees(math.atan2(cri, cbi)) % 360
                    if 80 <= pin <= 115:
                        shift.append(((pa - pin + 180) % 360) - 180)
        line = []
        for k in range(90, 195, 15):
            v = sorted(bins.get(k, [1.0]))
            line.append(f"{k}-{k + 15}: x{v[len(v) // 2]:.2f}")
        sh = sorted(shift)[len(shift) // 2] if shift else float("nan")
        print(f"  MC {mc:4s}: " + "  ".join(line))
        res[mc] = sh
    print("13m: measured output window ~+5 deg above the predicted MC-input window near red")
    print(f"  pre-gamma model: median shift output - MC input (input 80..115 deg) = {res['pre']:+.1f} deg "
          f"(the post-gamma model has no shift by construction: zone from the output values)")


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ("fit", "calib"):
        print(__doc__)
        sys.exit(2)
    if a[0] == "calib":
        calib()
        return
    cube = kplut.CubeLut(Path(a[1]).read_text())
    outdir = Path(a[2])
    pid = int(a[a.index("--preset") + 1]) if "--preset" in a else 0
    mc = a[a.index("--mc") + 1] if "--mc" in a else "pre"
    smooth = float(a[a.index("--smooth") + 1]) if "--smooth" in a else 2.0
    if pid not in kpfilms.SLOT:
        sys.exit(f"preset {pid} has no ROM matrix slot; choose one of {sorted(kpfilms.SLOT)}")
    img, T, curves = stock_inputs()
    Gs = knots_stock(T, curves[0][0])
    Cp = curves[pid][0]
    assert curves[pid][0] == curves[pid][1] == curves[pid][2], "preset with per-channel curves"
    print(f"cube {Path(a[1]).name} ({cube.size}^3) -> preset {pid} {kpfilms.PRESET[pid]}, MC {mc}-gamma")
    model, data = fit(cube, Gs, mc, smooth=smooth)
    q, Mq, Sq, Tq = quantise(model, T, Cp)
    print()
    report(None, data, "stock (no look)")
    report(model, data, "hardware fit (float)")
    rq = report(q, data, "hardware fit (quantised)")
    n = write_outputs(outdir, pid, img, Mq, Sq, Tq,
                      {"cube": Path(a[1]).name, "preset": pid, "mc": mc, "float": model, "quantised": q,
                       "matrix_q13": Mq, "sectors_q10": Sq, "report": rq})
    print(f"\nmatrix (Q2.13) {Mq[0:3]} {Mq[3:6]} {Mq[6:9]}")
    strong = [s for s in range(12) if max(abs(v - (1024 if i in (0, 4, 8) else 0)) for i, v in enumerate(Sq[s])) > 64]
    print(f"sectors differing from identity by > 64/1024: {strong}")
    print(f"curve 8-bit at k 0/16/32/64/128/255: {[round(q['G'][k] * 255) for k in (0, 16, 32, 64, 128, 255)]}"
          f"  (stock {[round(Gs[k] * 255) for k in (0, 16, 32, 64, 128, 255)]})")
    print(f"wrote {outdir}/model.json, KPHB/FILMS/P{pid:02d}.LK + .TN, KPHB/LOOK.BIN ({n} words)")


if __name__ == "__main__":
    main()
