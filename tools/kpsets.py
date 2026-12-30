"""Look sets for the KP (fw 1.31) beside the film set of kpfilms.py: modern, 3D LUTs (from your own Photoshop LUTs)
and special looks (from your own KF firmware file).

Usage: python3 kpsets.py FILMDIR [--pack filmpack.bin] [--fp fp_profiles.bin] [--lut-fits LUTDIR] [--main main.bin] [--kf fwdc245b.bin]
Writes FILMS/STOCK.MX, MODERN/, LUTS/ and KF/ below FILMDIR/KPHB. The film files of kpfilms.py are not touched."""
import hashlib, struct, sys
from pathlib import Path

import kpcurves
import kpfilms as kf

HERE = Path(__file__).resolve().parent
FP = HERE.parent / "data/fp_profiles.bin"
LUT_FITS = HERE.parents[1] / "kp-mods/ext/films/lut-fits"   # kplut.py fit of Photoshop 3DLUTs, local only
TEAL_CMCM = [1092, 59, -127, 257, 392, 375, -17, -43, 1084]   # sigma-dp2m-cfw m5 DP2Q_TEAL_ORANGE_CMCM_Q10
FP_NAMES = ["Powder Blue", "Warm Gold", "Rich", "Calm", "709 Look"]
QUATTRO = ["FOV Classic Yellow", "Cinema", "Sunset Red", "Forest Green"]
NEUTRAL = [1024, 0, 0, 0, 1024, 0, 0, 0, 1024]
W8 = 255 * 64.25   # 14-bit W value of 8-bit white

# preset id -> (look, punch: share of a smoothstep S in the display curve, saturation factor on the matrix)
MODERN = {0: ("Rich", 0.20, 1.0), 1: ("Warm Gold", 0.20, 1.0), 2: ("Soft Punch", 0.22, 1.06), 3: ("Forest Green", 0.32, 1.08),
          4: ("Sunset Red", 0.35, 1.12), 5: ("Clean Punch", 0.38, 1.18), 6: ("FOV Classic Yellow", 0.30, 1.05),
          7: ("Cinema", 0.28, 1.0), 8: ("Teal & Orange", 0.30, 1.0), 10: ("709 Look", 0.10, 1.0)}
# the modern black-and-white print: kpfilms' Tri-X chain on grade 4 paper
MODERN_MONO = dict(kf.MONO, name="B&W, grade 4 punch", paper_r=0.74, print_grey=0.76)

# preset id -> Photoshop 3D LUT (the .BIN of kplut.py fit), on a Natural base so it looks as the LUT was meant
SET_LUTS = {0: "Kodak 5218 Kodak 2383", 1: "Kodak 5218 Kodak 2395", 2: "Fuji REALA 500D Kodak 2393",
            3: "Fuji F125 Kodak 2393", 4: "Fuji F125 Kodak 2395", 5: "Fuji ETERNA 250D Fuji 3510",
            6: "Kodak 5205 Fuji 3510", 7: "Candlelight", 8: "NightFromDay", 9: "Fuji ETERNA 250D Kodak 2395"}


# The six looks of the Pentax KF: colour matrices (Q2.13, rows 8192; the KP's list has the same format), read from the
# user's own KF 1.33 firmware (--kf) at these addresses of its main image. preset id -> (look, address, tone). Tone =
# the look's default (key, contrast) on the KF, -4..+4 as on the camera; the KF builds its curve from them exactly as
# the KP does, so the KP's curve generator gives each look its own KF curve. (The KF's highlight/shadow defaults only
# apply with the camera's highlight/shadow adjustment switched on, which is off by default.) Hue stage off, as for the
# camera's own presets.
KF_SHA256 = "1454bbe4b16d66df0e7673cf665920b36e7c11046a44edd3dc79164e9bf28b1f"
KF_LOOKS = {1: ("Gold", 0x40a27d4e, (0, 0)), 3: ("Katen (summer sky)", 0x40a27d18, (0, 4)),
            8: ("Harubeni (spring)", 0x40a27d06, (0, 2)), 6: ("Kyushu (autumns)", 0x40a27d2a, (-1, 1)),
            5: ("Fuyuno (winter)", 0x40a27d3c, (3, 4)), 10: ("Satobi", 0x40a27cf4, (0, 2))}


# unpacking a KP / KF update file: decompress(file bytes)[0] is the main image
RAW_LEN, STORED, MAX_BLOCK = 0x6000, 0xE000, 0x8000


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

def decompress(d, start=0x200):
    out = bytearray(); p = start; blocks = 0; raw = 0
    while True:
        n = (d[p] << 8) | d[p+1]; p += 2
        if n == 0: break
        if n == STORED:
            out += d[p:p+RAW_LEN]; p += RAW_LEN; blocks += 1; raw += 1; continue
        if n > MAX_BLOCK: raise ValueError('bad block len %#x at %#x' % (n, p-2))
        decompress_block(d, p, n, out); p += n; blocks += 1
    return bytes(out), p          # p = offset just past the 0x0000 stream terminator


def kf_matrices(path):
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == KF_SHA256, f"{path}: not the Pentax KF 1.33 update file"
    main = decompress(data)[0]
    out = {pid: (name, struct.unpack_from("<9h", main, a - kf.RAM)) for pid, (name, a, _) in KF_LOOKS.items()}
    assert all(sum(q[3 * r:3 * r + 3]) == 8192 for _, q in out.values() for r in range(3)), "KF matrices not found"
    return out


def fp_profiles(path):
    d = path.read_bytes()
    rec = 18 + 2 + 216 + 4096 + 4131
    assert len(d) == 5 * rec, "fp_profiles.bin: wrong size"
    out = {}
    for i, name in enumerate(FP_NAMES):
        r = d[i * rec:(i + 1) * rec]
        has_mck, has_lut = r[18], r[19]
        mck = list(struct.unpack_from(">108h", r, 20))
        lut = r[236:236 + 4096]
        out[name] = (list(struct.unpack_from(">9h", r, 0)), mck if has_mck else None, lut,
                     r[236 + 4096:] if has_lut else None)
    return out


def matrix_tinted(cm, sat):
    """Q10 -> Q2.13 keeping the look's white tint: rows scaled by the mean row sum (that gain goes to the curve)."""
    g = sum(cm) / 3 / 1024
    m = [v / 1024 / g for v in cm]
    luma = (0.299, 0.587, 0.114)
    mix = [sat * (r == c) + (1 - sat) * luma[c] for r in range(3) for c in range(3)]
    m = [sum(mix[3 * r + k] * m[3 * k + c] for k in range(3)) for r in range(3) for c in range(3)]
    return [max(-32768, min(32767, round(v * 8192))) for v in m], g


def punch(W, a):
    """black point to 0 (the fp curves lift it: the faded look), then a share a of a smoothstep S"""
    lift = min(W)
    W = [(w - lift) * W8 / (W8 - lift) for w in W]
    out = []
    for w in W:
        u = min(1.0, max(0.0, w / W8))
        out.append(((1 - a) * u + a * u * u * (3 - 2 * u)) * W8 + max(0.0, w - W8))
    return out


def gained(W, g):
    """W(g k): the matrix gain put into the curve"""
    def at(x):
        i = min(int(x), 254)
        return W[i] + (W[i + 1] - W[i]) * min(1.0, x - i)
    return [at(min(255.0, g * k)) for k in range(256)]


def names_txt(title, rows):
    return "\r\n".join([title] + [f"{kf.PRESET[p]:14s} -> {n}  ({note})" for p, n, note in rows]) + "\r\n"


class Set:
    def __init__(self, root, img, curves):
        self.dir, self.img, self.curves, self.rows = root, img, curves, []
        root.mkdir(parents=True, exist_ok=True)
        for f in root.glob("*"):
            if f.is_file():
                f.unlink()
        self.lo, hi = kf.MAT0 & ~3, (kf.MAT0 + 11 * 18 + 3) & ~3
        self.region = bytearray(img[self.lo - kf.RAM:hi - kf.RAM])
        self.stock_sectors = list(struct.unpack_from("<108i", img, kf.SECT - kf.RAM))

    def matrix(self, pid, q):
        if pid in kf.SLOT:
            struct.pack_into("<9h", self.region, kf.MAT0 + 18 * kf.SLOT[pid] - self.lo, *q)

    def look(self, pid, mc):
        # no hue table: identity in all 12. The stock ROM table has a half-gain grey matrix in sector A, which the
        # film zone layout would hit.
        (self.dir / f"P{pid:02d}.LK").write_bytes(kf.words_of(kf.mc_words(mc or kf.IDENT * 12, self.stock_sectors)))

    def tone(self, pid, W):
        r, g, b, y = self.curves[pid]
        assert r == g == b == y, f"preset {pid}: channel curves differ"
        T, _ = kf.tone_table(W, g)
        (self.dir / f"P{pid:02d}.TN").write_bytes(struct.pack(f"<{kf.N}H", *T))

    def finish(self, title):
        words = [(self.lo + i, int.from_bytes(self.region[i:i + 4], "little")) for i in range(0, len(self.region), 4)
                 if self.region[i:i + 4] != self.img[self.lo - kf.RAM + i:self.lo - kf.RAM + i + 4]]
        if words:
            (self.dir / "MATRIX.BIN").write_bytes(kf.words_of(words))
        (self.dir / "FILMS.TXT").write_text(names_txt(title, sorted(self.rows)))


def luts_set(k, img, curves, lut_dir, nat):
    s = Set(k / "LUTS", img, curves)
    identity = [8192 if r == c else 0 for r in range(3) for c in range(3)]
    for pid, name in SET_LUTS.items():
        blob = (lut_dir / f"{name}.BIN").read_bytes()
        assert len(blob) == 0x1040 and blob[:5] == b"D2ML\x01", name
        (s.dir / f"P{pid:02d}.LUT").write_bytes(blob)
        if pid != 9:                             # Cross Processing: own channel curves, shares Vibrant's matrix
            s.matrix(pid, identity)
            s.look(pid, None)
            s.tone(pid, nat)
        s.rows.append((pid, name, "lut only"))
    s.finish("Photoshop film LUTs")


def main(argv=None):
    a = sys.argv[1:] if argv is None else [str(x) for x in argv]
    opt = lambda k, d: Path(a[a.index(k) + 1]) if k in a else d
    k = Path(a[0]) / "KPHB"
    pack, fp_path = opt("--pack", kf.PACK), opt("--fp", FP)
    lut_dir, main_bin = opt("--lut-fits", LUT_FITS), opt("--main", kf.MAIN)
    kf_fw = opt("--kf", None)
    img = main_bin.read_bytes()
    curves = kpcurves.preset_curves(img, [t for _, _, t in KF_LOOKS.values()] if kf_fw else ())
    stock_tone = img[kf.TONE - kf.RAM:kf.TONE - kf.RAM + 2 * kf.N]
    T = struct.unpack(f"<{kf.N}H", stock_tone)
    nat = [T[min(c, kf.N - 1)] for c in curves[0][1]]

    # the stock matrix window, every word
    lo, hi = kf.MAT0 & ~3, (kf.MAT0 + 11 * 18 + 3) & ~3
    (k / "FILMS").mkdir(parents=True, exist_ok=True)
    (k / "FILMS" / "STOCK.MX").write_bytes(kf.words_of(
        [(x, int.from_bytes(img[x - kf.RAM:x - kf.RAM + 4], "little")) for x in range(lo, hi, 4)]))

    pk = pack.read_bytes()
    quattro = {n: list(struct.unpack_from(">9h", pk, 32 + 18 * i)) for i, n in enumerate(QUATTRO)}
    teal_mc = list(struct.unpack_from(">108h", pk, 32 + 72))
    fp = fp_profiles(fp_path) if fp_path.is_file() else {}
    if not fp:
        print("no fp profiles: the fp/BF presets of the modern set stay stock")

    s = Set(k / "MODERN", img, curves)
    for pid, (name, a_s, sat) in MODERN.items():
        if name in FP_NAMES and name not in fp:
            continue
        if name in fp:
            cm, mc, lut, l3 = fp[name]
            q, g = matrix_tinted(cm, sat)
            W = kf.film_W(cm, lut)[0]            # film_W applies the gain itself
        else:
            cm, mc = (TEAL_CMCM, teal_mc) if name == "Teal & Orange" else (quattro.get(name, NEUTRAL), None)
            l3 = None
            q, g = matrix_tinted(cm, sat)
            W = gained(nat, g)
        s.matrix(pid, q)
        s.look(pid, mc)
        s.tone(pid, punch(W, a_s))
        if l3:
            (s.dir / f"P{pid:02d}.LUT").write_bytes(kf.d2ml_of(l3, kf.lut_tag(name)))
        s.rows.append((pid, name, "Sigma Merrill Custom Firmware, with 3D LUT" if l3 else
                       "Sigma Merrill Custom Firmware" if name in QUATTRO or name in fp or name == "Teal & Orange" else
                       "contrast and saturation adjustment"))
    s.tone(kf.MONO_PRESET, kf.bw_print(MODERN_MONO))
    (s.dir / f"P{kf.MONO_PRESET:02d}.LK").write_bytes(kf.words_of(kf.stock_words(s.stock_sectors)))
    s.rows.append((kf.MONO_PRESET, MODERN_MONO["name"], "tone only"))
    s.rows.append((9, "Sunset Red colours", "Sigma Merrill Custom Firmware; its matrix is Vibrant's, the camera's cross-processing curves"))
    s.finish("Modern looks")

    if lut_dir.is_dir():
        luts_set(k, img, curves, lut_dir, nat)

    if kf_fw:
        s = Set(k / "KF", img, curves)
        for pid, (name, q) in kf_matrices(kf_fw).items():
            s.matrix(pid, q)
            (s.dir / f"P{pid:02d}.LK").write_bytes(kf.words_of(kf.stock_words(s.stock_sectors)))
            s.tone(pid, [T[min(c, kf.N - 1)] for c in curves[("sliders",) + KF_LOOKS[pid][2]][1]])
            s.rows.append((pid, name, "KF 1.33 colour and tone"))
        s.finish("Pentax KF looks")

    for d in ("MODERN", "LUTS", "KF"):
        if (k / d / "FILMS.TXT").exists():
            print((k / d / "FILMS.TXT").read_text(), end="")


if __name__ == "__main__":
    main()
