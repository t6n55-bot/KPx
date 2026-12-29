"""Film looks for the KP (fw 1.31): one film per Custom Image preset, in two sets, "film" and "films 2".

Usage: python3 kpfilms.py OUTDIR [--pack film_pack.bin] [--main main.bin] [--luts] [--no-mono]
Writes OUTDIR/KPHB/LOOK.BIN, OUTDIR/KPHB/FILMS/Pnn.LK + Pnn.TN per film preset, STOCK.LK + STOCK.TN and
FILMS.TXT (the mapping); with --luts also FILMS/Pnn.LUT (3D LUTs, kplut.py). For the menu's "print paper":
PAPER/PAPERS.TXT and PAPER/Pnnp.BIN, each colour negative of the set on each of the eight papers.
"films 2" is the same in FILMS2/ and PAPER2/, its matrices in FILMS2/MATRIX.BIN and its mapping in FILMS2/FILMS.TXT.
Monochrome (preset 11) gets a black-and-white print look (--no-mono keeps it stock)."""
import struct, sys
from pathlib import Path

import kpcurves

HERE = Path(__file__).resolve().parent
PACK = HERE.parents[1] / "sigma-dp2m-cfw/data/filmpack.bin"   # or --pack
MAIN = HERE.parents[1] / "kp-mods/unpacked/main.bin"            # or --main

REV = ["Velvia 100", "Provia 100F", "Ektachrome 100", "Kodachrome 64"]
NEG = ["Portra 160", "Portra 400", "Portra 800", "Portra 800 +1", "Portra 800 +2", "Gold 200", "UltraMax 400",
       "Ektar 100", "Verita 200D", "Vision3 50D", "Vision3 250D", "Vision3 200T", "Vision3 500T", "Pro 400H",
       "Superia X-TRA", "Fujicolor C200"]
PAPER = ["Endura Premier", "Ektacolor Edge", "Supra Endura", "Portra Endura", "Crystal Archive", "Kodak 2383",
         "Kodak 2393", "Ultra Endura"]
# as they stand in the JPEGs' EXIF tag for a paper that is not the film's own: the agent leaves 10 to 18 characters for
# "film/paper" (launcher menu.c PAPERS has the papers' short names)
# a film's name in EXIF: 11 characters at most
EXIF_FILM = {"Vision3 500T": "V3 500T", "Vision3 250D": "V3 250D", "Vision3 200T": "V3 200T", "Vision3 50D": "V3 50D",
             "Verita 200D": "Verita", "Superia X-TRA": "Superia"}
# as the menu shows them: a film and its paper fit in one row
SHOWN = {"UltraMax 400": "UltraMax", "Superia X-TRA": "Fuji Superia", "Fujicolor C200": "Fuji C200"}
PRESET = {0: "Natural", 1: "Bright", 2: "Portrait", 3: "Landscape", 4: "Vibrant", 5: "Muted", 6: "Reversal Film",
          7: "Bleach Bypass", 8: "Radiant", 9: "Cross Processing", 10: "Flat", 11: "Monochrome"}
SLOT = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 10: 6, 5: 7, 6: 8, 7: 9, 8: 10}   # preset id -> ROM matrix entry

# preset id -> (film, paper or None = the pack's default paper for that negative)
# "film": Natural, Vibrant and Cross Processing stay stock here; build_looks.py puts Photoshop's LUTs on them
FILMS = {1: ("Gold 200", None), 2: ("Portra 400", None), 3: ("Velvia 100", None), 5: ("Pro 400H", None),
         6: ("Kodachrome 64", None), 7: ("Vision3 500T", "Kodak 2383"), 8: ("Ektar 100", None),
         10: ("Provia 100F", None)}
# "films 2": none of the films above
FILMS2 = {0: ("Vision3 250D", "Kodak 2383"), 1: ("UltraMax 400", None), 2: ("Portra 160", None), 3: ("Superia X-TRA", None),
          4: ("Ektachrome 100", None), 5: ("Fujicolor C200", None),
          6: ("Vision3 50D", "Kodak 2393"), 7: ("Vision3 200T", "Kodak 2383"), 8: ("Verita 200D", None),
          10: ("Portra 800", None)}
# Cross Processing (preset 9) of "films 2": slide film in the chemistry for negatives. The camera has no matrix of its own for
# it, it takes Vibrant's (preset 4), so the film is the one there; the curves per channel are the camera's; the film's 3D LUT
# goes on top.
CROSS_PRESET, CROSS_OF, CROSS_NAME = 9, 4, "Ektachrome X-pro"

# Black-and-white film print for Monochrome (preset 11): a classic contrasty Tri-X look.
# Negative: Kodak Tri-X 400 (datasheet F-4017), D-76 stock, ~7 min 20 C: base + fog 0.30, contrast index 0.62, toe
# reaching the straight line ~0.4 log H above the ISO speed point (D = fog + 0.10); no shoulder in the KP's range.
# Metered scene grey sits ~1.07 log H above the speed point (ISO 6: H_m = 0.8/S, grey ~ 9.4/S).
# Print: graded fibre/RC paper at grade 3 (ISO range R 90 = 0.90 log H between D = 0.04 over paper white and
# 0.9 x Dmax), Dmax 2.05 over paper white (glossy); exposed so that scene grey prints at D 0.80 (a little darker than
# 18 %: the printer's weight). Viewed as the print: reflectance relative to paper white, black point compensated
# (Dmax -> 0, as a scan of the print), sRGB encoded.
MONO = {"name": "Tri-X 400 (D-76, CI 0.62) / grade 3 paper", "fog": 0.30, "ci": 0.62, "toe": 0.13, "grey": 1.07,
        "paper_dmax": 2.05, "paper_r": 0.90, "print_grey": 0.80}
# "films 2": a softer print with a longer grey scale. Negative: Eastman Double-X 5222 (datasheet H-1-5222), D-96, 6 1/2 min
# 21 C: fog, gamma and toe fitted to the sheet's daylight curve (gamma 0.66); scene grey at its daylight index, EI 250.
# Print (chosen, not from the sheet): grade 2 paper (ISO range R 110), scene grey at 18 % (D 0.745).
MONO2 = dict(MONO, name="Double-X / grade 2", fog=0.18, ci=0.66, toe=0.22, grey=1.26, paper_r=1.10,
             print_grey=0.745)
MONO_PRESET = 11

RAM = 0x40000000
MAT0 = 0x40B76622
SECT = 0x40B9D358
SETS = (0x41056928, 0x41056998)
TONE = 0x40B90CAC
N = 16385
IDENT = [1024, 0, 0, 0, 1024, 0, 0, 0, 1024]
MCB_AB = (0x512, 0x2ED)
QUAD_SECTORS = [(1, 2, 3), (4, 5, 6), (7, 8, 9), (10, 11, 0)]
TAIL_FILM = [0x0, 0x40B9D650, 0x40B9D600, 0x40B9D600]
TAIL_STOCK = [0x20, 0x40B9D628, 0x40B9D634, 0x40B9D640]


def pack_recipes(path):
    d = path.read_bytes()
    assert d[:4] == b"D2MP"
    p = 32 + 4 * 9 * 2 + 108 * 2
    neg_default = d[p:p + 16]
    p += 16 + 256 + 768
    rec = 18 + 216 + 216 + 4096 * 2 + 4131 * 2 + 4
    out = {}
    for i in range(132):
        r = p + i * rec
        cm = struct.unpack_from(">9h", d, r)
        mc = struct.unpack_from(">108h", d, r + 18)
        lut = d[r + 18 + 432:r + 18 + 432 + 4096]
        l3 = d[r + 18 + 432 + 2 * 4096:r + 18 + 432 + 2 * 4096 + 4131]   # lut3d_srgb_q1 (signed i8)
        out[i] = (cm, mc, lut, l3)
    return out, neg_default


def recipe_index(film, paper, neg_default):
    if film in REV:
        return REV.index(film)
    n = NEG.index(film)
    p = neg_default[n] if paper is None else PAPER.index(paper)
    return 4 + n * 8 + p


def d2ml_of(l3, tag):
    """D2ML v1 (4160 B, kplut.py / Sigma lut.rs layout): magic, version 1, no grain/halo, 7-char tag, the residual."""
    assert len(l3) == 4131
    blob = bytearray(0x1040)
    blob[0:5] = b"D2ML\x01"
    t = tag.encode("ascii")[:7]
    blob[9:9 + len(t)] = t
    blob[0x10:0x10 + 4131] = l3
    return bytes(blob)


def lut_tag(film):
    """7 ASCII chars from the film name, e.g. Portra 400 -> PORT400, Vision3 500T -> VISI500"""
    w = film.upper().replace("+", "P").split()
    head = "".join(c for c in w[0] if c.isalnum())
    tail = "".join(c for c in "".join(w[1:]) if c.isalnum())
    return (head[:7 - min(len(tail), 3)] + tail[:3])[:7]


def words_of(blob_by_addr):
    return b"KLK1" + struct.pack("<I", len(blob_by_addr)) + b"".join(struct.pack("<II", a, v & 0xFFFFFFFF)
                                                                    for a, v in blob_by_addr)


def matrix_q13(cm):
    rows = []
    for r in range(3):
        row = cm[3 * r:3 * r + 3]
        s = sum(row)
        q = [round(x / s * 8192) for x in row]
        q[r] += 8192 - sum(q)          # exact row sum 8192 (white stays neutral), error on the diagonal
        rows += q
    return rows


def film_W(cm, lut):
    """the recipe's JPEG curve: W(k) = lut(g k 0.18/32) * 64.25 (k = 32 is scene grey), 14-bit, monotone"""
    g = sum(cm) / 3 / 1024

    def L(x):
        pos = x * 2048
        if pos <= 0: return lut[0]
        if pos >= 4095: return lut[4095]
        i = int(pos); f = pos - i
        return lut[i] * (1 - f) + lut[i + 1] * f

    return [L(g * k * 0.18 / 32) * 64.25 for k in range(256)], g


def bw_print(m=MONO):
    """W(k) for a black-and-white negative printed on graded paper (MONO), k = 32 is scene grey, 14-bit"""
    import math
    fog, ci, toe = m["fog"], m["ci"], m["toe"]
    sp = lambda u: u if u > 30 else math.log1p(math.exp(u))
    x0 = -toe * math.log(math.expm1(0.10 / (ci * toe)))        # softplus toe through D = fog + 0.10 at x = 0

    def neg(x):                                                # negative density, x = log H over the speed point
        return fog + ci * toe * sp((x - x0) / toe)
    logit = lambda f: math.log(f / (1 - f))
    dmax = m["paper_dmax"]
    w = m["paper_r"] / (logit(0.9) - logit(0.04 / dmax))       # logistic paper: R spans D 0.04 .. 0.9 Dmax

    def paper(y):                                              # print density over paper white, y = log print exposure
        u = y / w
        return dmax / (1 + math.exp(-u)) if u > -700 else 0.0
    # print exposure P: scene grey -> print density print_grey
    lo, hi = -10.0, 10.0
    for _ in range(100):
        P = (lo + hi) / 2
        if paper(P - neg(m["grey"])) < m["print_grey"]: lo = P
        else: hi = P
    rmin = 10 ** -dmax

    def srgb(v):
        return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055

    W = []
    for k in range(256):
        x = m["grey"] + math.log10(k / 32) if k else -20.0
        rho = (10 ** -paper(P - neg(x)) - rmin) / (1 - rmin)
        W.append(srgb(max(0.0, rho)) * 255 * 64.25)
    return W


def tone_table(W, curve):
    """T with T[C(k)] = W(k): the develop pass builds its LUT as T[C(k)] >> 6, C = the preset's own curve"""
    W = [min(16383.0, v) for v in W]
    for k in range(1, 256): W[k] = max(W[k], W[k - 1])
    C = list(curve)
    for k in range(1, 256): C[k] = max(C[k], C[k - 1])
    T, k = [], 0
    for x in range(N):
        while k < 254 and C[k + 1] <= x: k += 1      # C[k] <= x < C[k+1] (or the top segment)
        lo, hi = C[k], C[k + 1]
        if x >= C[255]: v = W[255]
        elif hi == lo: v = W[k]
        else: v = W[k] + (W[k + 1] - W[k]) * (x - lo) / (hi - lo)
        T.append(min(16383, max(0, round(v))))
    return T, W


def mc_words(mc, stock_sectors):
    out = []
    mcb = []
    for q in range(4): mcb += [MCB_AB[0], MCB_AB[1], 0, 0]
    mcid = []
    for q in range(4): mcid += list(QUAD_SECTORS[q]) + [QUAD_SECTORS[q][2]] * 2
    for S in SETS:
        out += [(S + 4 + 4 * i, v) for i, v in enumerate(mcb)]
        out += [(S + 0x44 + 4 * w, int.from_bytes(bytes(mcid[4 * w:4 * w + 4]), "little")) for w in range(5)]
        out += [(S + 0x60 + 4 * w, v) for w, v in enumerate(TAIL_FILM)]
    out += [(SECT + 4 * i, v) for i, v in enumerate(mc if mc else stock_sectors)]
    return out


def stock_words(stock_sectors):
    out = []
    for S in SETS:
        out += [(S + 4 + 4 * i, 0) for i in range(16)]
        out += [(S + 0x44 + 4 * w, 0) for w in range(5)]
        out += [(S + 0x60 + 4 * w, v) for w, v in enumerate(TAIL_STOCK)]
    out += [(SECT + 4 * i, v) for i, v in enumerate(stock_sectors)]
    return out


def look_of(recipe, curve, stock_sectors):
    """-> matrix (9 x Q13), .LK, .TN, W(k), gain of a recipe on a preset with this tone curve"""
    cm, mc, lut, _ = recipe
    W, gain = film_W(cm, lut)
    T, W = tone_table(W, curve)
    return matrix_q13(cm), words_of(mc_words(list(mc), stock_sectors)), struct.pack(f"<{N}H", *T), W, gain


def paper_blob(pid, q, lk, tn, l3):
    """PAPER/Pnnp.BIN (menu.c paper_put): "KPP1", address of the preset's matrix, sizes of .LK, .TN and .LUT, the
    matrix (9 x int16, 2 bytes to fill up), then the three files"""
    return (b"KPP1" + struct.pack("<4I9h2x", MAT0 + 18 * SLOT[pid], len(lk), len(tn), len(l3), *q) + lk + tn + l3)


def main(argv=None):
    a = sys.argv[1:] if argv is None else [str(x) for x in argv]
    outdir = Path(a[0])
    pack = Path(a[a.index("--pack") + 1]) if "--pack" in a else PACK
    main_bin = Path(a[a.index("--main") + 1]) if "--main" in a else MAIN
    luts = "--luts" in a
    mono = "--no-mono" not in a
    img = main_bin.read_bytes()
    curves = kpcurves.preset_curves(img)
    recipes, neg_default = pack_recipes(pack)
    stock_sectors = list(struct.unpack_from("<108i", img, SECT - RAM))
    stock_tone = img[TONE - RAM:TONE - RAM + 2 * N]

    k = outdir / "KPHB"
    for d in ("FILMS", "PAPER", "FILMS2", "PAPER2"):
        (k / d).mkdir(parents=True, exist_ok=True)

    def film_set(folder, papers_dir, title, films, cross, mono_look):
        """the looks of one set and its papers -> the file of its matrices, its FILMS.TXT"""
        # matrices, as whole words (the entries are 2-byte aligned; neighbours keep their stock bytes)
        lo, hi = MAT0 & ~3, (MAT0 + 11 * 18 + 3) & ~3
        region = bytearray(img[lo - RAM:hi - RAM])
        txt, papers = list(title), []
        for pid, (film, paper) in sorted(films.items()):
            idx = recipe_index(film, paper, neg_default)
            l3, shown = recipes[idx][3], SHOWN.get(film, film)
            r, g, b, y = curves[pid]
            assert r == g == b == y, f"preset {pid}: channel curves differ"
            q, lk, tn, W, gain = look_of(recipes[idx], g, stock_sectors)
            struct.pack_into("<9h", region, MAT0 + 18 * SLOT[pid] - lo, *q)
            (folder / f"P{pid:02d}.TN").write_bytes(tn)
            (folder / f"P{pid:02d}.LK").write_bytes(lk)
            lut_note = ""
            if luts:
                (folder / f"P{pid:02d}.LUT").write_bytes(d2ml_of(l3, lut_tag(film)))
                d = [abs(b - 256 if b > 127 else b) for b in l3]
                lut_note = f", 3D LUT {lut_tag(film)} mean |d| {sum(d) / len(d) / 2:.2f} max {max(d) / 2:.1f} levels"
            if film in NEG:                                       # the same film on every paper
                for p in range(len(PAPER)):
                    rec = recipes[recipe_index(film, PAPER[p], neg_default)]
                    blob = paper_blob(pid, *look_of(rec, g, stock_sectors)[:3], d2ml_of(rec[3], lut_tag(film)) if luts else b"")
                    (papers_dir / f"P{pid:02d}{p + 1}.BIN").write_bytes(blob)
                exif = EXIF_FILM.get(film, shown)
                assert len(shown) < 20 and len(exif) < 12, film          # paper_t in menu.c
                papers.append(f"{pid:02d} {(idx - 4) % 8 + 1} {shown}|{exif}")
            paper_name = "" if film in REV else f" / {PAPER[idx - 4 - NEG.index(film) * 8]}"
            w8 = [round(W[i]) >> 6 for i in (0, 16, 32, 64, 128, 255)]
            # the line is short: the agent looks for the film's name (EXIF tag) in the first 2047 characters of the file
            line = f"{PRESET[pid]:14s} -> {shown}{paper_name}  ({'with 3D LUT, ' if luts else ''}recipe {idx})"
            txt.append(line)
            print(f"{line} gain {gain:.3f}, 8-bit at k 0/16/32/64/128/255 = {w8}{lut_note}")
        if cross:
            if luts:
                l3 = recipes[recipe_index(films[CROSS_OF][0], None, neg_default)][3]
                (folder / f"P{CROSS_PRESET:02d}.LUT").write_bytes(d2ml_of(l3, "EKTAXPR"))
            line = f"{PRESET[CROSS_PRESET]:14s} -> {cross}  ({'with 3D LUT, ' if luts else ''}{PRESET[CROSS_OF]}'s matrix, the camera's curves)"
            txt.append(line)
            print(line)
        if mono:
            r, g, b, y = curves[MONO_PRESET]
            assert r == g == b == y, "Monochrome: channel curves differ"
            T, W = tone_table(bw_print(mono_look), g)
            Ts = struct.unpack(f"<{N}H", stock_tone)              # stock Monochrome with Shadow Correction on
            (folder / f"P{MONO_PRESET:02d}.TN").write_bytes(struct.pack(f"<{N}H", *T))
            (folder / f"P{MONO_PRESET:02d}.LK").write_bytes(words_of(stock_words(stock_sectors)))
            if luts and (folder / f"P{MONO_PRESET:02d}.LUT").exists():
                (folder / f"P{MONO_PRESET:02d}.LUT").unlink()   # no residual: the planes are grey at the hook
            ks = (0, 1, 4, 8, 16, 32, 64, 128, 255)
            line = f"{PRESET[MONO_PRESET]:14s} -> {mono_look['name']}  (tone only; Filter Effect sets the film's colour response)"
            txt.append(line)
            print(f"{line} 8-bit at k {'/'.join(map(str, ks))} = {[round(W[i]) >> 6 for i in ks]}, "
                  f"stock {[min(255, Ts[min(g[i], N - 1)] >> 6) for i in ks]}")
        assert len("\r\n".join(txt)) < 2000, "FILMS.TXT: the agent would not see its last films"
        # "<preset id> <its own paper, 1..8> <film>|<film in EXIF>"
        (papers_dir / "PAPERS.TXT").write_bytes("".join(line + "\r\n" for line in papers).encode())
        # all of the region, also words that are stock now: the menu changes a preset's matrix in the file (print paper)
        boot = [(lo + i, int.from_bytes(region[i:i + 4], "little")) for i in range(0, len(region), 4)]
        # the launcher menu's looks tab presets (pentax-kp-fw menu.c load_films) reads the "<style>  -> <film>  (" lines
        return words_of(boot), "\r\n".join(txt) + "\r\n"

    look, txt = film_set(k / "FILMS", k / "PAPER",
                         ["KP film looks (Custom Image preset -> film). Shadow Correction must stay on. Select the preset after boot.",
                          "Presets not listed stay stock. RAM only: without the card files the camera is stock.", ""], FILMS, None, MONO)
    # look set "custom": the agent fits a look's tone table to another preset with these (12 x 256 u16, by preset id)
    (k / "FILMS" / "CURVES.BIN").write_bytes(b"".join(struct.pack("<256H", *curves[pid][1]) for pid in range(12)))
    (k / "LOOK.BIN").write_bytes(look)
    (k / "FILMS.TXT").write_text(txt)
    look, txt = film_set(k / "FILMS2", k / "PAPER2", ["KP film looks, films 2", ""], FILMS2, CROSS_NAME, MONO2)
    (k / "FILMS2" / "MATRIX.BIN").write_bytes(look)
    (k / "FILMS2" / "FILMS.TXT").write_text(txt)
    (k / "FILMS" / "STOCK.LK").write_bytes(words_of(stock_words(stock_sectors)))
    (k / "FILMS" / "STOCK.TN").write_bytes(stock_tone)


if __name__ == "__main__":
    main()
