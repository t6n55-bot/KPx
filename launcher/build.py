"""The launcher preview's files: menu.wasm (the launcher itself, built by kp-mods
mods/assets/kphb/sim/build_sim.py) and card.js (the card files it starts with: APPS.INI and MODS.OFF from
web/kp-card.zip, and look lists for each set, names only).

    python3 launcher/build.py [path/to/menu.wasm]
"""
import json
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WASM = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "kp-mods/mods/assets/kphb/sim/menu.wasm"

# the look sets as the card builder names them (README tables); "(lut only)": a 3D LUT alone, stock with LUTs off
LOOKS = {
    "C:\\KPHB\\FILMS.TXT": """KP film looks
Bright         -> Gold 200 / Ektacolor Edge  (with 3D LUT)
Natural        -> Kodak 5218 (Vision3 500T) / Kodak 2383 print  (lut only)
Portrait       -> Portra 400 / Portra Endura  (with 3D LUT)
Landscape      -> Velvia 100  (with 3D LUT)
Vibrant        -> Fuji F125 / Kodak 2395 print  (lut only)
Radiant        -> Ektar 100 / Supra Endura  (with 3D LUT)
Muted          -> Pro 400H / Crystal Archive  (with 3D LUT)
Flat           -> Provia 100F  (with 3D LUT)
Bleach Bypass  -> Vision3 500T / Kodak 2383  (with 3D LUT)
Reversal Film  -> Kodachrome 64  (with 3D LUT)
Monochrome     -> Tri-X 400 (D-76) / grade 3 paper
Cross Processing -> Fuji ETERNA 250D / Kodak 2395 print  (lut only)
""",
    "C:\\KPHB\\PAPER\\PAPERS.TXT": """01 2 Gold 200|Gold 200
02 4 Portra 400|Portra 400
05 5 Pro 400H|Pro 400H
07 6 Vision3 500T|V3 500T
08 3 Ektar 100|Ektar 100
""",
    "C:\\KPHB\\FILMS2\\FILMS.TXT": """KP film looks, films 2
Bright         -> UltraMax / Ektacolor Edge  (with 3D LUT)
Natural        -> Vision3 250D / Kodak 2383  (with 3D LUT)
Portrait       -> Portra 160 / Portra Endura  (with 3D LUT)
Landscape      -> Fuji Superia / Crystal Archive  (with 3D LUT)
Vibrant        -> Ektachrome 100  (with 3D LUT)
Radiant        -> Verita 200D / Endura Premier  (with 3D LUT)
Muted          -> Fuji C200 / Crystal Archive  (with 3D LUT)
Flat           -> Portra 800 / Portra Endura  (with 3D LUT)
Bleach Bypass  -> Vision3 200T / Kodak 2383  (with 3D LUT)
Reversal Film  -> Vision3 50D / Kodak 2393  (with 3D LUT)
Monochrome     -> Double-X / grade 2
Cross Processing -> Ektachrome X-pro  (with 3D LUT)
""",
    "C:\\KPHB\\PAPER2\\PAPERS.TXT": """00 6 Vision3 250D|V3 250D
01 2 UltraMax|UltraMax
02 4 Portra 160|Portra 160
03 5 Fuji Superia|Superia
05 5 Fuji C200|Fuji C200
06 7 Vision3 50D|V3 50D
07 6 Vision3 200T|V3 200T
08 1 Verita 200D|Verita
10 4 Portra 800|Portra 800
""",
    "C:\\KPHB\\MODERN\\FILMS.TXT": """Modern looks
Natural        -> Rich  (with 3D LUT)
Bright         -> Warm Gold  (with 3D LUT)
Portrait       -> Soft Punch
Landscape      -> Forest Green
Vibrant        -> Sunset Red
Muted          -> Clean Punch
Reversal Film  -> FOV Classic Yellow
Bleach Bypass  -> Cinema
Radiant        -> Teal & Orange
Cross Processing -> Sunset Red colours
Flat           -> 709 Look
Monochrome     -> B&W, grade 4 punch
""",
    "C:\\KPHB\\KF\\FILMS.TXT": """Pentax KF looks
Bright         -> Gold
Landscape      -> Katen (summer sky)
Muted          -> Fuyuno (winter)
Reversal Film  -> Kyushu (autumn)
Radiant        -> Harubeni (spring)
Flat           -> Satobi
""",
    "C:\\KPHB\\LUTS\\FILMS.TXT": """3D LUTs
Natural        -> Kodak 5218 Kodak 2383  (lut only)
Bright         -> Kodak 5218 Kodak 2395  (lut only)
Portrait       -> Fuji REALA 500D Kodak 2393  (lut only)
Landscape      -> Fuji F125 Kodak 2393  (lut only)
Vibrant        -> Fuji F125 Kodak 2395  (lut only)
Muted          -> Fuji ETERNA 250D Fuji 3510  (lut only)
Reversal Film  -> Kodak 5205 Fuji 3510  (lut only)
Bleach Bypass  -> Candlelight  (lut only)
Radiant        -> NightFromDay  (lut only)
Cross Processing -> Fuji ETERNA 250D Kodak 2395  (lut only)
""",
}


def main():
    card = {}
    with zipfile.ZipFile(ROOT / "web/kp-card.zip") as z:
        for name in ("APPS.INI", "MODS.OFF"):
            card["C:\\KPHB\\" + name] = z.read("2-install/KPHB/" + name).decode()
        assert "2-install/KPHB/PATCHER.KPH" in z.namelist()
    card["C:\\KPHB\\PATCHER.KPH"] = "(the mods' patcher: present on the card)"
    card["C:\\KPHB\\FILMS\\CURVES.BIN"] = "(the presets' tone curves: present on the card)"
    for path, text in LOOKS.items():
        card[path] = text.replace("\n", "\r\n")
    (HERE / "card.js").write_text("// made by launcher/build.py: the card files the preview starts with\n"
                                  "const CARD = " + json.dumps(card, indent=1) + ";\n")
    if WASM.resolve() != HERE / "menu.wasm":
        shutil.copyfile(WASM, HERE / "menu.wasm")
    print(f"launcher/card.js ({len(card)} files), launcher/menu.wasm ({(HERE / 'menu.wasm').stat().st_size} bytes)")


if __name__ == "__main__":
    main()
