"""Runs in the browser (Pyodide), called by worker.js: sorts the dropped files and builds the card zip with
tools/build_looks.py. Nothing leaves the browser."""
import ctypes, hashlib, io, random, shutil, sys, zipfile
from pathlib import Path

sys.path.insert(0, "/kp/tools")
import build_looks
import kplut
import kpsets
import kpunit

CUBES = {name.lower(): name for name in build_looks.CUBE_FILES}  # lower-case file name -> Photoshop's name
found = {"kp": None, "kf": None, "cubes": {}, "wrong": ""}


def _take(name, data, depth=0):
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    low = base.lower()
    if low.endswith(".zip") and depth < 2:
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            return
        for i in z.infolist():
            if i.file_size < 300_000_000 and i.filename.lower().endswith((".bin", ".cube", ".zip")):
                _take(i.filename, z.read(i), depth + 1)
    elif low.endswith(".bin"):
        h = hashlib.sha256(data).hexdigest()
        if h == build_looks.KP_SHA256:
            found["kp"] = data
        elif h == kpsets.KF_SHA256:
            found["kf"] = data
        elif low.startswith("fwdc"):
            found["wrong"] = base                                        # another version, or a modified file
    elif low in CUBES:
        found["cubes"][CUBES[low]] = data


def add(path, name):
    """one dropped file, already written to `path` in Pyodide's file system"""
    p = Path(path)
    _take(name, p.read_bytes())
    p.unlink()
    return state()


def state():
    return {"kp": found["kp"] is not None, "kf": found["kf"] is not None,
            "luts": len(found["cubes"]), "luts_all": len(CUBES), "wrong": found["wrong"]}


def unit_jobs():
    """The Photoshop LUTs, for unit-worker.js: name, size, the domain and the colours (float32) of each"""
    if not found["kp"] or len(found["cubes"]) != len(CUBES):
        return []
    cubes = {build_looks.CUBE_FILES[n]: kplut.CubeLut(d.decode()) for n, d in found["cubes"].items()}
    return [(name, c.size, bytes((ctypes.c_float * 6)(*c.dmin, *c.dmax)), bytes(kpunit.colours(c))) for name, c in cubes.items()]


def unit_made(name, numbers):
    kpunit.MADE[name] = bytes(numbers.to_py())


THEMES = ("mint", "pink", "blue", "yellow", "mixed")   # the launcher's menu theme (menu.c THEMES[].cfg), one at random per card


def build(filmpack_path, card_zip_path, theme=""):
    """-> path of the finished zip: the card files, the menu theme (the page's, else one at random) and, with the KP firmware, the looks
    built into 2-install/KPHB (without it: the launcher alone, with the camera's own looks)"""
    work = Path("/work")
    shutil.rmtree(work, ignore_errors=True)
    card = work / "card"
    zipfile.ZipFile(card_zip_path).extractall(card)
    install = _install_dir(card)
    theme = theme if theme in THEMES else random.choice(THEMES)
    (install / "KPHB/THEME.CFG").write_bytes(theme.encode() + b"\r\n")
    menu = hashlib.sha256((install / "KPHB/MENU.KPH").read_bytes()).hexdigest()[:8]
    print(f"launcher {menu}, menu theme {theme}")   # shown in the page's log: says which card files were used
    if found["kp"]:
        _looks(work, install, filmpack_path)
    out = work / "kp-card.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(card.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(card).as_posix())
    return str(out)


def _install_dir(card):
    """The zip's folder with KPHB/ and script/: 2-install, or 2-setup in a zip from before 2026-12-20"""
    for name in ("2-install", "2-setup"):
        if (card / name / "KPHB").is_dir():
            return card / name
    raise FileNotFoundError("kp-card.zip has no 2-install/KPHB folder")


def _looks(work, install, filmpack_path):
    (work / "sigma/data").mkdir(parents=True)
    shutil.copyfile(filmpack_path, work / "sigma/data/filmpack.bin")
    (work / "kp.bin").write_bytes(found["kp"])
    argv = ["--kp", work / "kp.bin", "--sigma", work / "sigma", "--out", install]
    if found["kf"]:
        (work / "kf.bin").write_bytes(found["kf"])
        argv += ["--kf", work / "kf.bin"]
    if len(found["cubes"]) == len(CUBES):
        luts = work / "luts"
        luts.mkdir()
        for name, data in found["cubes"].items():
            (luts / name).write_bytes(data)
        argv += ["--luts", luts]
    build_looks.main([str(a) for a in argv])
