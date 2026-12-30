#!/usr/bin/env python3
"""Prepare a screenshot or photo for a manual: crop it, cover private details, add numbered markers and frames.

    annotate_image.py in.png out.png --mark 120,80 --mark 400,220 --box 300,180,520,260 \\
        [--crop x1,y1,x2,y2] [--cover x1,y1,x2,y2] [--accent "#2bb8a0"] [--size 34]

All positions are pixels of the original picture. Markers are numbered in the order given: use the same numbers in the
table or steps beside the picture. --cover paints a solid block (blurred text can be recovered, a block cannot).
The result is upright and carries no metadata. Needs Pillow.
"""
import argparse
from PIL import Image, ImageDraw, ImageFont, ImageOps


def numbers(n):
    def parse(t):
        v = [int(float(x)) for x in t.split(",")]
        if len(v) != n:
            raise argparse.ArgumentTypeError(f"needs {n} numbers, got '{t}'")
        return v
    return parse


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source")
    ap.add_argument("target")
    ap.add_argument("--mark", type=numbers(2), action="append", default=[], metavar="X,Y")
    ap.add_argument("--box", type=numbers(4), action="append", default=[], metavar="X1,Y1,X2,Y2")
    ap.add_argument("--cover", type=numbers(4), action="append", default=[], metavar="X1,Y1,X2,Y2")
    ap.add_argument("--crop", type=numbers(4), metavar="X1,Y1,X2,Y2")
    ap.add_argument("--accent", default="#2bb8a0")
    ap.add_argument("--size", type=int, help="marker diameter in pixels; by default 1/22 of the final width")
    a = ap.parse_args()

    with Image.open(a.source) as im:
        pic = ImageOps.exif_transpose(im).convert("RGB")
    d = a.size or max(22, (a.crop[2] - a.crop[0] if a.crop else pic.width) // 22)
    k = 4                                   # markers are drawn four times larger, then reduced: smooth edges
    draw = ImageDraw.Draw(pic)
    for b in a.cover:
        draw.rectangle(b, fill="#777777")
    for b in a.box:
        draw.rounded_rectangle(b, radius=d // 4, outline=a.accent, width=max(3, d // 9))
    font = ImageFont.load_default(size=d * k * .62)
    for n, (x, y) in enumerate(a.mark, 1):
        m = Image.new("RGBA", (d * k, d * k))
        g = ImageDraw.Draw(m)
        g.ellipse((0, 0, d * k - 1, d * k - 1), fill="#ffffff")
        g.ellipse((k * 2, k * 2, d * k - k * 2, d * k - k * 2), fill="#111111")
        g.text((d * k / 2, d * k / 2), str(n), font=font, fill="#ffffff", anchor="mm")
        m = m.resize((d, d), Image.LANCZOS)
        pic.paste(m, (x - d // 2, y - d // 2), m)
    if a.crop:
        pic = pic.crop(a.crop)
    clean = Image.new("RGB", pic.size)      # a new picture holds pixels only: no EXIF, GPS or comments
    clean.paste(pic)
    clean.save(a.target)
    print(f"{a.target}: {clean.width} x {clean.height}, {len(a.mark)} markers")


if __name__ == "__main__":
    main()
