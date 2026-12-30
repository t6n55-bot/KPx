"""The looks paper-check.mjs compares with: the two film sets as they are (REF/own) and with every colour negative on paper
1..8 (REF/1..8), each built by tools/kpfilms.py.

    python3 launcher/paper-ref.py REF --pack sigma-dp2m-cfw/data/filmpack.bin --main main.bin
"""
import contextlib
import io
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import kpfilms


def build(p):
    if p:
        for name in ("FILMS", "FILMS2"):
            setattr(kpfilms, name, {k: (f, kpfilms.PAPER[p - 1] if f in kpfilms.NEG else None)
                                    for k, (f, _) in getattr(kpfilms, name).items()})
    with contextlib.redirect_stdout(io.StringIO()):
        kpfilms.main([Path(sys.argv[1]) / (str(p) if p else "own"), "--luts", *sys.argv[2:]])


if __name__ == "__main__":
    with ProcessPoolExecutor() as ex:
        list(ex.map(build, range(9)))
