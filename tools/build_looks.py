"""Build every KP look set on your own computer from your own files; nothing made from them is in this repository.

Usage: python3 build_looks.py --kp fwdc232b.bin --sigma sigma-dp2m-cfw/ --out CARD/
                              [--kf fwdc245b.bin] [--luts "/Applications/Adobe Photoshop 2027"]

--kp         Pentax KP update file 1.31, from Ricoh (stock tables, matrices, tone curves)
--sigma      a clone of https://github.com/shaunsingh/sigma-dp2m-cfw (MIT): the film pack and fp/BF colour data
--kf         optional: Pentax KF update file 1.33, from Ricoh (the "special looks" set)
--luts       optional: your Photoshop folder or its Presets/3DLUTs folder (the "3D LUTs" set and the "film" set's
             Natural, Vibrant and Cross Processing)
--out        the card's root; KPHB/ is written there

Needs only Python 3. With a C compiler the Photoshop LUTs also get their files for the camera's image unit (kpunit.py; without them they
take longer in the camera). With Rust (`cargo`) the three fp/BF presets of "modern" are built too."""
import argparse, hashlib, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kpfilms
import kplut
import kpsets
import kpunit

KP_SHA256 = "6c3cb0301b4d06b315f39c934d7b0b1dd963e1960861bb3a628008fb69734bb3"
SIGMA_COMMIT = "9ae4b6e"                      # the newest commit these tools were tested with
# Photoshop's 3D LUT file (Presets/3DLUTs) -> our name (kpsets.SET_LUTS)
CUBE_FILES = {f"{n} (by Adobe).cube": n for n in (
    "Kodak 5218 Kodak 2383", "Kodak 5218 Kodak 2395", "Fuji REALA 500D Kodak 2393", "Fuji F125 Kodak 2393",
    "Fuji F125 Kodak 2395", "Fuji ETERNA 250D Fuji 3510", "Kodak 5205 Fuji 3510", "Fuji ETERNA 250D Kodak 2395")}
CUBE_FILES.update({"Candlelight.CUBE": "Candlelight", "NightFromDay.CUBE": "NightFromDay"})
# "film" set: preset id, LUT, the FILMS.TXT line (the menu reads "(lut only" as: stock when 3D LUTs are off)
FILM_LUTS = (
    (0, "Kodak 5218 Kodak 2383", "Natural          -> Kodak 5218 (Vision3 500T) / Kodak 2383 print   (lut only, kplut fit)"),
    (4, "Fuji F125 Kodak 2395", "Vibrant          -> Fuji F125 / Kodak 2395 print                   (lut only)"),
    (9, "Fuji ETERNA 250D Kodak 2395", "Cross Processing -> Fuji ETERNA 250D / Kodak 2395 print            (lut only)"),
)
DUMPER = """//! writes the five fp/BF profiles of sigma-dp2m-cfw fp_profiles() for kpsets.py (format: its docstring)
#![allow(dead_code, unused)]
#[path = "@SRC@/fp.rs"] mod fp;
#[path = "@SRC@/lut.rs"] mod lut;
#[path = "@SRC@/pack.rs"] mod pack;
use std::io::Write;
fn main() {
    let p = fp::fp_profiles();
    let mut o = std::fs::File::create(std::env::args().nth(1).unwrap()).unwrap();
    for c in &p.color {
        for v in c.cmcm_q10 { o.write_all(&v.to_be_bytes()).unwrap(); }
        o.write_all(&[c.mck_srgb_q10.is_some() as u8, c.lut3d_srgb_q1.is_some() as u8]).unwrap();
        for v in c.mck_srgb_q10.unwrap_or([0; 108]) { o.write_all(&v.to_be_bytes()).unwrap(); }
        o.write_all(&c.lut_srgb_raw).unwrap();
        o.write_all(&c.lut3d_srgb_q1.unwrap_or([0; 4131])).unwrap();
    }
}
"""


def run(*cmd, **kw):
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def fp_dump(sigma, tmp):
    """fp_profiles.bin from the user's clone, or None without cargo"""
    if not shutil.which("cargo"):
        return None
    crate = tmp / "fpdump"
    (crate / "src").mkdir(parents=True)
    (crate / "Cargo.toml").write_text('[package]\nname = "fpdump"\nversion = "0.1.0"\nedition = "2024"\n[dependencies]\n')
    src = (sigma / "crates/dp2m/src").resolve().as_posix()
    (crate / "src/main.rs").write_text(DUMPER.replace("@SRC@", src))
    out = tmp / "fp_profiles.bin"
    run("cargo", "run", "--quiet", "--release", "--manifest-path", crate / "Cargo.toml", "--", out,
        env=dict(os.environ, CARGO_TARGET_DIR=str(tmp / "target"), RUSTFLAGS="-Awarnings"))
    return out


def fit_cubes(folder, out):
    luts = next((d for d in (folder / "Presets/3DLUTs", folder) if list(d.glob("*.cube"))), None)
    assert luts, f"{folder}: no Presets/3DLUTs with .cube files"
    out.mkdir()
    cubes = {name: kplut.CubeLut((luts / cube_name).read_text()) for cube_name, name in CUBE_FILES.items()}
    units = kpunit.cube_numbers(cubes)
    for cube_name, name in CUBE_FILES.items():
        cube = cubes[name]
        sys_, yi, yo, lut = kplut.solve_ycc_3dlut_q1(lambda rgb: (rgb, False), cube.eval, kplut.LAMBDA_MEMBRANE)
        blob = bytes(kplut.d2ml_blob(lut, name.replace(" ", "")))
        (out / f"{name}.BIN").write_bytes(blob)
        if name in units:
            (out / f"{name}.IIP").write_bytes(kpunit.unit_file(units[name], blob))
        print(f"fitted {name}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kp", type=Path, required=True)
    ap.add_argument("--sigma", type=Path, required=True)
    ap.add_argument("--kf", type=Path)
    ap.add_argument("--luts", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)

    kp = a.kp.read_bytes()
    if hashlib.sha256(kp).hexdigest() != KP_SHA256:
        sys.exit(f"{a.kp}: not the Pentax KP 1.31 update file (fwdc232b.bin)")
    if a.kf and not (a.kf.is_file() and hashlib.sha256(a.kf.read_bytes()).hexdigest() == kpsets.KF_SHA256):
        sys.exit(f"{a.kf}: not the Pentax KF 1.33 update file (fwdc245b.bin)")
    pack = a.sigma / "data/filmpack.bin"
    if not pack.is_file():
        sys.exit(f"{a.sigma}: no data/filmpack.bin; clone sigma-dp2m-cfw (commit {SIGMA_COMMIT})")

    with tempfile.TemporaryDirectory(prefix="kp-looks-") as td:
        tmp = Path(td)
        main_bin, build = tmp / "main.bin", tmp / "card"
        main_bin.write_bytes(kpsets.decompress(kp)[0])
        lut_fits = tmp / "lut-fits"
        if a.luts:
            fit_cubes(a.luts, lut_fits)
        fp = fp_dump(a.sigma, tmp)

        kpfilms.main([build, "--luts", "--pack", pack, "--main", main_bin])
        k = build / "KPHB"
        if a.luts:
            for pid, name, _ in FILM_LUTS:
                shutil.copyfile(lut_fits / f"{name}.BIN", k / "FILMS" / f"P{pid:02d}.LUT")
            txt = (k / "FILMS.TXT").read_bytes() + "".join(line + "\r\n" for _, _, line in FILM_LUTS).encode()
            assert len(txt) < 2048, "FILMS.TXT: the agent would not see its last films"
            (k / "FILMS.TXT").write_bytes(txt)
        kpsets.main([build, "--pack", pack, "--main", main_bin,
                     "--fp", fp or tmp / "none", "--lut-fits", lut_fits, *(["--kf", a.kf] if a.kf else [])])

        kpunit.card(k, more=[f.read_bytes() for f in lut_fits.glob("*.IIP")])

        card = a.out / "KPHB"
        card.mkdir(parents=True, exist_ok=True)
        for name in ("FILMS", "PAPER", "FILMS2", "PAPER2", "MODERN", "LUTS", "KF"):      # no stale looks from an earlier build
            for old in (card / name).glob("*"):
                if old.suffix in (".LK", ".TN", ".LUT", ".IIP", ".MX", ".BIN", ".TXT"):
                    old.unlink()
            if (k / name).is_dir():
                (card / name).mkdir(exist_ok=True)
                for f in (k / name).iterdir():
                    shutil.copyfile(f, card / name / f.name)
        for name in ("LOOK.BIN", "FILMS.TXT"):
            shutil.copyfile(k / name, card / name)
        if not (card / "STYLE.CFG").exists():                 # keep the choice made in the camera's menu
            (card / "STYLE.CFG").write_bytes(b"film 100\r\n")
    print(f"done: {card}")


if __name__ == "__main__":
    main()
