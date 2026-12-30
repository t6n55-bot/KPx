"""The KPx manual from one source (src/*.html, one chapter each) in three forms:

    manual/KPx-Manual.pdf    A5 print edition (WeasyPrint): cover, contents, thumb-index tabs
    manual/KPx-Manual.epub   e-reader edition (EPUB 3, with an EPUB 2 toc.ncx)
    manual/index.html        the web edition, served by GitHub Pages at /KPx/manual/

Needs WeasyPrint and poppler's pdftoppm (for the EPUB cover image), on the maintainer's computer:

    python3 -m venv venv && venv/bin/pip install weasyprint
    venv/bin/python manual/build.py
"""
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import xml.dom.minidom as minidom
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
IMAGES = HERE.parent / "images"
VERSION = "1.00"
EDITION = "December 2026"
TITLE = "KPx: mods and film simulations for the Pentax KP"
SUB = "Mods and film simulations for the Pentax KP"
PDF_NAME, EPUB_NAME = "KPx-Manual.pdf", "KPx-Manual.epub"
MINT = "#3CF5C8"
CH = ["about"] + [f"ch{i:02d}" for i in range(1, 16)]
TABS = ["INTRO", "INSTALL", "LAUNCHER", "LOOKS", "MODS", "LOOKS GUIDE", "HELP", "MORE", "APPENDIX"]
TAB_OF = {"ch01": 0, "ch02": 0, "ch03": 1, "ch04": 1, "ch05": 2, "ch06": 3, "ch07": 3, "ch08": 4, "ch09": 4,
          "ch10": 4, "ch11": 5, "ch12": 6, "ch13": 7, "ch14": 8, "ch15": 8}
ARROWS = (("LEFT", "◀"), ("RIGHT", "▶"), ("UP", "▲"), ("DOWN", "▼"))
esc = lambda t: html.escape(t, quote=True)


def body(n):
    return (SRC / f"{n}.html").read_text(encoding="utf-8")


def xhtml(title, inner, css="style.css"):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="en" xml:lang="en">'
            f'<head><meta charset="utf-8"/><title>{esc(title)}</title>'
            f'<link rel="stylesheet" type="text/css" href="{css}"/></head><body>{inner}</body></html>')


def plain(t):
    return html.unescape(re.sub(r"<[^>]+>", "", t)).strip()


def heads(n):
    s = body(n)
    h1 = plain(re.search(r"<h1[^>]*>(.*?)</h1>", s, re.S).group(1))
    h2 = [(i, plain(t)) for i, t in re.findall(r'<h2[^>]*id="([^"]+)"[^>]*>(.*?)</h2>', s, re.S)]
    return h1, h2


def merged(n, arrows=True):
    """a chapter's body for the one-document editions: ids prefixed with the chapter, links to anchors, a thead,
    arrow glyphs"""
    b = body(n)
    b = re.sub(r'\bid="([^"]+)"', lambda m: f'id="{n}-{m.group(1)}"', b)
    b = re.sub(r'href="#([^"]+)"', lambda m: f'href="#{n}-{m.group(1)}"', b)   # links within the chapter
    b = re.sub(r'href="(ch\d\d|about)\.xhtml#([^"]+)"', r'href="#\1-\2"', b)
    b = re.sub(r'href="(ch\d\d|about)\.xhtml"', r'href="#\1"', b)
    b = re.sub(r"(<table[^>]*>)\s*(<tr><th.*?</tr>)", r"\1<thead>\2</thead>", b, flags=re.S)
    if arrows:
        for w, g in ARROWS:
            b = b.replace(f'<span class="b">{w}</span>', f'<span class="b arrow" title="{w}">{g}</span>')
    return b


# --- 1. well-formed chapters -------------------------------------------------------------------------------------
for n in CH:
    try:
        minidom.parseString(xhtml(n, body(n)).encode())
    except Exception as e:
        sys.exit(f"{n}.html: {e}")

# --- 2. shared CSS -----------------------------------------------------------------------------------------------
BASE_CSS = """
body { font-family: Arial, 'Helvetica Neue', Helvetica, sans-serif; line-height: 1.45; }
h1 { font-size: 1.6em; margin: 0 0 .4em; }
h2 { font-size: 1.1em; margin: 1.4em 0 .5em; }
h3 { font-size: 1em; margin: 1.2em 0 .4em; }
.tag { font-weight: normal; font-size: .8em; color: #666; margin-left: .4em; }
.lead { color: #555; }
table { border-collapse: collapse; width: 100%; margin: .4em 0 1em; }
th { text-align: left; }
th, td { vertical-align: top; padding: .25em .4em; }
td { border-bottom: 1px solid #bbb; }
td.grp { font-weight: bold; border-bottom: 0; padding-top: .6em; }
pre, code { font-family: Menlo, 'DejaVu Sans Mono', monospace; }
pre { white-space: pre-wrap; background: #f1f1f1; padding: .5em .7em; }
.b { display: inline-block; border: 1px solid #000; border-radius: .5em; padding: 0 .35em; font-size: .78em;
     line-height: 1.35; font-weight: bold; }
.note { border: 1px solid #000; padding: .4em .8em; margin: .8em 0; }
.note .nt { font-weight: bold; letter-spacing: .06em; font-size: .85em; margin: .2em 0; }
.note ul { margin: .2em 0 .3em; padding-left: 1.1em; }
.quote { font-style: italic; border-left: 3px solid #999; padding-left: .7em; }
.cap { font-size: .85em; color: #444; }
.small { font-size: .8em; }
b.star { color: #00977a; }   /* needs 3D LUTs: the accent colour, dark enough for paper */
.opt { font-weight: normal; }
.figs { margin: .5em 0; }
.lcd img { width: 100%; }
table.looks, table.open { table-layout: fixed; }
.looks td, .open td { border-bottom: 0; }
.looks img, .open img { display: block; width: 100%; }
.looks p { margin: .3em 0 .5em; font-size: .85em; line-height: 1.25; }
.open .o1 { width: 60%; }
.open .cap { margin: .4em 0 0; }
.screen { background: #000; color: #3CF5C8; font-family: Menlo, 'DejaVu Sans Mono', monospace; font-size: .8em;
          padding: .5em .8em; margin: .6em 0 .2em; }
.screen p { margin: .15em 0; }
.screen .s-r { float: right; color: #279F82; }
.screen .s-v { margin-left: 2em; }
.screen .s-tabs span { display: inline-block; border: 1px solid #279F82; padding: 0 .5em; margin-right: .3em; }
.screen .s-tabs span.s-on { background: #3CF5C8; color: #000; }
.screen .s-h { color: #fff; border-bottom: 1px solid #279F82; }
.screen .s-row { padding-left: .5em; }
.screen .s-con { border-top: 1px solid #279F82; padding-top: .3em; margin-top: .4em; }
"""

# --- 3. EPUB -----------------------------------------------------------------------------------------------------
from weasyprint import CSS, HTML  # noqa: E402

COVER_HTML = f"""<html><head><style>
@page {{ size: 1200px 1600px; margin: 0; }}
body {{ margin: 0; background: #000; color: #fff; font-family: Arial, Helvetica, sans-serif; width: 1200px;
       height: 1600px; position: relative; }}
.k {{ position: absolute; left: 86px; top: 210px; font-size: 330px; font-weight: 800; letter-spacing: -14px;
      line-height: 1; }}
.k i {{ color: {MINT}; }}
.sub {{ position: absolute; left: 92px; top: 600px; width: 1000px; font-size: 64px; line-height: 1.15; }}
.rule {{ position: absolute; left: 92px; top: 820px; width: 300px; border-top: 8px solid {MINT}; }}
.man {{ position: absolute; left: 92px; top: 880px; font-weight: bold; letter-spacing: .18em; font-size: 40px; }}
.fw {{ position: absolute; left: 92px; top: 945px; font-size: 32px; letter-spacing: .08em; color: #bbb; }}
.ed {{ position: absolute; left: 92px; top: 1420px; font-weight: bold; letter-spacing: .2em; font-size: 29px; }}
</style></head><body><div class="k">KP<i>x</i></div><div class="sub">{SUB}</div><div class="rule"></div>
<div class="man">USER'S MANUAL</div><div class="fw">FOR PENTAX KP FIRMWARE 1.31 ONLY</div>
<div class="ed">E-READER EDITION · KPx V{VERSION}</div></body></html>"""

EPUB_CSS = BASE_CSS + """
body { margin: 0 .3em; }
h1 { border-bottom: 2px solid #000; padding-bottom: .2em; }
h2 { border-left: .35em solid #000; padding-left: .4em; }
th { background: #000; color: #fff; }
img.cover { width: 100%; }
nav ol { list-style: none; padding-left: 0; } nav ol ol { padding-left: 1.2em; }
"""


def build_epub(out):
    work = Path(tempfile.mkdtemp(prefix="kpx-epub-"))
    o = work / "OEBPS"
    (o / "images").mkdir(parents=True)
    (work / "META-INF").mkdir()
    (work / "mimetype").write_text("application/epub+zip")
    (work / "META-INF/container.xml").write_text(
        '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>'
        '</container>')
    (o / "style.css").write_text(EPUB_CSS)
    for f in IMAGES.glob("launcher-*-mixed.png"):
        shutil.copy(f, o / "images" / f.name)
    shutil.copytree(IMAGES / "looks", o / "images/looks", ignore=shutil.ignore_patterns(".*"))
    # cover image: the cover page rendered to PDF, then to PNG
    cpdf = work / "cover.pdf"
    HTML(string=COVER_HTML).write_pdf(cpdf)
    subprocess.run(["pdftoppm", "-png", "-r", "72", "-singlefile", str(cpdf), str(o / "images/cover")], check=True)
    cpdf.unlink()
    (o / "cover.xhtml").write_text(xhtml("Cover", '<img class="cover" src="images/cover.png" alt="KPx manual"/>'))
    for n in CH:
        (o / f"{n}.xhtml").write_text(xhtml(heads(n)[0], body(n)))
    items, ncx = ['<li><a href="cover.xhtml">Cover</a></li>'], []
    for k, n in enumerate(CH, 1):
        t, subs = heads(n)
        sub = "".join(f'<li><a href="{n}.xhtml#{i}">{esc(st)}</a></li>' for i, st in subs)
        items.append(f'<li><a href="{n}.xhtml">{esc(t)}</a>' + (f"<ol>{sub}</ol>" if sub else "") + "</li>")
        ncx.append(f'<navPoint id="np{k}" playOrder="{k}"><navLabel><text>{esc(t)}</text></navLabel>'
                   f'<content src="{n}.xhtml"/></navPoint>')
    (o / "nav.xhtml").write_text(xhtml("Contents", f'<nav epub:type="toc" id="toc"><h1>Contents</h1>'
                                                   f'<ol>{"".join(items)}</ol></nav>'))
    uid = "urn:kpx:manual:" + VERSION
    (o / "toc.ncx").write_text(
        '<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
        f'<head><meta name="dtb:uid" content="{uid}"/></head><docTitle><text>{esc(TITLE)}</text></docTitle>'
        f'<navMap>{"".join(ncx)}</navMap></ncx>')
    manifest = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
                '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
                '<item id="css" href="style.css" media-type="text/css"/>',
                '<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>',
                '<item id="cover-img" href="images/cover.png" media-type="image/png" properties="cover-image"/>']
    manifest += [f'<item id="img{k}" href="images/{f.name}" media-type="image/png"/>'
                 for k, f in enumerate(sorted((o / "images").glob("launcher-*.png")))]
    manifest += [f'<item id="look{k}" href="images/looks/{f.name}" media-type="image/jpeg"/>'
                 for k, f in enumerate(sorted((o / "images/looks").glob("*.jpg")))]
    manifest += [f'<item id="{n}" href="{n}.xhtml" media-type="application/xhtml+xml"/>' for n in CH]
    spine = '<itemref idref="cover"/><itemref idref="nav"/>' + "".join(f'<itemref idref="{n}"/>' for n in CH)
    (o / "content.opf").write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" xml:lang="en">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">{uid}</dc:identifier><dc:title>{esc(TITLE)}</dc:title>'
        '<dc:creator>KPx contributors</dc:creator><dc:language>en</dc:language>'
        '<meta property="dcterms:modified">2026-12-19T12:00:00Z</meta><meta name="cover" content="cover-img"/>'
        f'</metadata><manifest>{"".join(manifest)}</manifest><spine toc="ncx">{spine}</spine></package>')
    for f in list(o.glob("*.xhtml")) + [o / "toc.ncx", o / "content.opf"]:
        minidom.parse(str(f))
    with zipfile.ZipFile(out, "w") as z:
        z.write(work / "mimetype", "mimetype", compress_type=zipfile.ZIP_STORED)
        for p in sorted(work.rglob("*")):
            a = p.relative_to(work).as_posix()
            if p.is_file() and a != "mimetype":
                z.write(p, a, compress_type=zipfile.ZIP_DEFLATED)
    shutil.rmtree(work)


# --- 4. PDF ------------------------------------------------------------------------------------------------------
TAB_W, TAB_H, GAP = 8.0, 178.0, 1.6        # mm: strip width, strip height, gap


def tab_svg(active, tabdir):
    h = (TAB_H - GAP * (len(TABS) - 1)) / len(TABS)
    parts = []
    for i, name in enumerate(TABS):
        y, on = i * (h + GAP), i == active
        parts.append(f'<rect x="0" y="{y:.2f}" width="{TAB_W}" height="{h:.2f}" fill="{"#000" if on else "#e6e6e6"}"/>')
        cx, cy = TAB_W / 2, y + h / 2
        parts.append(f'<text x="{cx:.2f}" y="{cy:.2f}" transform="rotate(90 {cx:.2f} {cy:.2f})" text-anchor="middle" '
                     f'dominant-baseline="central" font-family="Helvetica, Arial, sans-serif" font-size="2.1" '
                     f'letter-spacing="0.06" font-weight="{"bold" if on else "normal"}" '
                     f'fill="{MINT if on else "#9a9a9a"}">{esc(name)}</text>')
    p = Path(tabdir) / f"tab{active}.svg"
    p.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{TAB_W}mm" height="{TAB_H}mm" '
                 f'viewBox="0 0 {TAB_W} {TAB_H}">{"".join(parts)}</svg>')
    return p.as_uri()


def tab_strip(active, tabdir):
    """the thumb index of a chapter: the strip, with a link on each tab to the tab's first chapter"""
    h = (TAB_H - GAP * (len(TABS) - 1)) / len(TABS)
    first = {}
    for n in CH[1:]:
        first.setdefault(TAB_OF[n], n)
    links = "".join(f'<a href="#{first[i]}" title="{esc(name)}" style="top: {i * (h + GAP):.2f}mm; height: {h:.2f}mm"></a>'
                    for i, name in enumerate(TABS))
    return f'<div class="tabs"><img src="{tab_svg(active, tabdir)}" alt=""/>{links}</div>'


PRINT_CSS = f"""
@page {{ size: 148mm 210mm; margin: 16mm 15mm 16mm 12mm;
  @top-left {{ content: string(chap); font: 7.5pt Arial, sans-serif; color: #444; }}
  @top-right {{ content: "KPx v{VERSION} manual"; font: 7.5pt Arial, sans-serif; color: #444; }}
  @bottom-right {{ content: counter(page); font: bold 8pt Arial, sans-serif; }} }}
@page cover {{ margin: 0; @top-left {{ content: none }} @top-right {{ content: none }} @bottom-right {{ content: none }} }}
@page front {{ @top-left {{ content: none }} @top-right {{ content: none }} @bottom-right {{ content: none }} }}
body {{ font-size: 8.5pt; margin: 0; color: #151515; }}
section.chap {{ break-before: page; }}
section.chap > h1 {{ string-set: chap content(text); font-size: 17pt; margin: 0 0 2.5mm; border: 0; }}
.lead {{ margin-bottom: 5mm; }}
h2 {{ font-size: 10pt; border-left: 1.6mm solid {MINT}; background: #ececec; padding: 1.4mm 2mm; margin: 6mm 0 2.5mm;
      break-after: avoid; }}
h3 {{ font-size: 9pt; margin: 4.5mm 0 1.5mm; break-after: avoid; }}
.tag {{ font-weight: normal; font-size: 7pt; color: #666; letter-spacing: .03em; margin-left: 1.5mm; }}
th {{ background: #000; color: #fff; padding: 1mm 1.4mm; }}
td {{ border-bottom: .4pt solid #bbb; padding: 1mm 1.4mm; }}
table {{ font-size: 7.8pt; }}
thead {{ display: table-header-group; }}
tr {{ break-inside: avoid; }}
pre {{ font-size: 7pt; background: #111; color: #eee; border-left: 1mm solid {MINT}; break-inside: avoid; }}
code {{ font-size: 7.4pt; }}
.b {{ border-width: .7pt; border-radius: 2mm; padding: 0 1.3mm; font-size: 6.2pt; vertical-align: .4pt; }}
.b.arrow {{ border-radius: 50%; padding: 0 .8mm; font-size: 5.4pt; font-family: 'Apple Symbols', 'DejaVu Sans', sans-serif; }}
ol.steps {{ list-style: none; counter-reset: st; padding-left: 6mm; }}
ol.steps > li {{ counter-increment: st; position: relative; margin-bottom: 1.2mm; }}
ol.steps > li::before {{ content: counter(st); position: absolute; left: -6mm; top: .1mm; width: 3.9mm; height: 3.9mm;
  line-height: 3.9mm; border-radius: 50%; background: #000; color: {MINT}; font-size: 6.4pt; font-weight: bold;
  text-align: center; }}
.note {{ border: .8pt solid #000; padding: 1.8mm 2.6mm; break-inside: avoid; }}
.figs {{ display: table; width: 100%; table-layout: fixed; }}
.figs > .lcd {{ display: table-cell; width: 50%; vertical-align: top; padding: 0 1.5mm; }}
.figs > .lcd:first-child {{ padding-left: 0; }} .figs > .lcd:last-child {{ padding-right: 0; }}
.lcd img {{ border-radius: 1.6mm; }}
.looks img, .open img {{ border-radius: .8mm; }}
/* a look set opens a page: one large picture (61 x 92 mm), then its table */
#ch11-film, #ch11-films2, #ch11-modern, #ch11-kf, #ch11-luts, #ch11-pentax {{ break-before: page; margin-top: 0; }}
.open {{ margin: 0 0 2mm; }}
.open td {{ padding: 0; }}
.open .o1 {{ width: 64mm; }} .open .o1 img {{ width: 61mm; height: 92mm; }}
.open .o2 img {{ width: 40mm; height: 60.4mm; }}
/* all looks: nine to a page (39 x 45 mm each) */
#ch15 > .lead {{ margin-bottom: 2mm; }}
#ch15 > h2 {{ font-size: 8pt; background: none; border-left-width: 1.2mm; padding: 0 0 0 1.5mm; margin: 0 0 1mm; }}
.looks {{ margin: 0; }}
.looks td {{ padding: 0 1mm 1.4mm 0; }}
.looks img {{ width: 39mm; height: 45mm; }}
.looks p {{ margin: .7mm 0 0; font-size: 7pt; line-height: 1.2; font-weight: bold; }}
.screen {{ font-size: 7pt; border-radius: 1.6mm; break-inside: avoid; }}
/* the thumb index: a running element, so that its links work on every page */
.tabs {{ position: running(tabs); width: {TAB_W}mm; height: {TAB_H}mm; margin: 0 0 0 auto; }}
.tabs img {{ display: block; width: {TAB_W}mm; height: {TAB_H}mm; }}
.tabs a {{ position: absolute; right: 0; width: {TAB_W}mm; }}
section.cover {{ page: cover; }}
/* the cover: the e-reader cover's design at A5 */
section.cover, div.cover {{ background: #000; color: #fff; width: 148mm; height: 210mm; position: relative; padding: 0;
  box-sizing: border-box; font-family: Arial, Helvetica, sans-serif; }}
.cover .k {{ position: absolute; left: 10.6mm; top: 25.9mm; font-size: 40.7mm; font-weight: 800; letter-spacing: -1.73mm;
  line-height: 1; margin: 0; }}
.cover .k i {{ color: {MINT}; }}
.cover .sub {{ position: absolute; left: 11.3mm; top: 74mm; width: 123mm; font-size: 7.9mm; line-height: 1.15; margin: 0;
  color: #fff; max-width: none; }}
.cover .rule {{ position: absolute; left: 11.3mm; top: 101.1mm; width: 37mm; border-top: 1mm solid {MINT}; margin: 0; }}
.cover .man {{ position: absolute; left: 11.3mm; top: 108.5mm; font-weight: bold; letter-spacing: .18em; font-size: 4.93mm; }}
.cover .fw {{ position: absolute; left: 11.3mm; top: 116.5mm; font-size: 3.95mm; letter-spacing: .08em; color: #bbb;
  margin: 0; }}
.cover .ed {{ position: absolute; left: 11.3mm; bottom: 19mm; font-weight: bold; letter-spacing: .2em; font-size: 3.58mm; }}
section.about {{ page: front; break-before: page; font-size: 8pt; }}
section.about h1 {{ display: none; }}
section.toc {{ page: front; break-before: page; }}
section.toc h1 {{ font-size: 17pt; }}
section.toc ol {{ list-style: none; padding: 0; font-size: 10pt; }}
section.toc li {{ margin: 0 0 2.6mm; }}
section.toc a {{ text-decoration: none; color: #000; }}
section.toc a::after {{ content: leader('.') target-counter(attr(href), page); }}
a {{ color: #000; text-decoration-color: {MINT}; }}
"""


def build_pdf(out):
    tabdir = tempfile.mkdtemp(prefix="kpx-tabs-")
    tab_pages = "".join(
        f"@page tab{i} {{ @right-middle {{ content: element(tabs); width: 12mm; vertical-align: middle; }} }}\n"
        for i in range(len(TABS)))
    chapters = []
    for n in CH[1:]:
        chapters.append(f'<section id="{n}" class="chap" style="page: tab{TAB_OF[n]}">'
                        f'{tab_strip(TAB_OF[n], tabdir)}{merged(n)}</section>')
    cover = (f'<section class="cover"><div class="k">KP<i>x</i></div><div class="sub">{SUB}</div><div class="rule"></div>'
             f'<div class="man">USER\'S MANUAL</div><div class="fw">FOR PENTAX KP FIRMWARE 1.31 ONLY</div>'
             f'<div class="ed">PRINT EDITION · {EDITION.upper()} · KPx V{VERSION}</div></section>')
    toc = "".join(f'<li><a href="#{n}">{esc(heads(n)[0])}</a></li>' for n in CH[1:])
    doc = (f'<html lang="en"><head><meta charset="utf-8"/><title>{esc(TITLE)}</title></head><body>{cover}'
           f'<section class="about">{merged("about")}</section>'
           f'<section class="toc"><h1>Contents</h1><ol>{toc}</ol></section>{"".join(chapters)}</body></html>')
    HTML(string=doc, base_url=str(HERE.parent) + "/").write_pdf(
        out, stylesheets=[CSS(string=BASE_CSS), CSS(string=PRINT_CSS + tab_pages)])
    shutil.rmtree(tabdir)


# --- 5. web page -------------------------------------------------------------------------------------------------
WEB_CSS = """
:root { --fg: #f2f2f2; --dim: #9a9a9a; --bg: #0b0b0b; --hi: #3cf5c8; --line: #2a2a2a; --panel: #141414; }
html[data-theme="pink"] { --hi: #ff91a4; }
html[data-theme="blue"] { --hi: #008cff; }
* { box-sizing: border-box; }
html { background: var(--bg); color: var(--fg); scroll-padding-top: 1em; }
body { margin: 0; font: 16px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }
a { color: inherit; text-decoration-color: var(--hi); text-underline-offset: 2px; }
.wrap { display: grid; grid-template-columns: 17rem minmax(0, 1fr); max-width: 1200px; margin: 0 auto; }
nav.side { position: sticky; top: 0; height: 100vh; overflow-y: auto; padding: 2rem 1.2rem 2rem 1.5rem;
           border-right: 1px solid var(--line); font-size: .92rem; }
nav.side a.logo { color: var(--fg); font-size: 3.4rem; font-weight: 800; letter-spacing: -.05em; line-height: .9; text-decoration: none; }
nav.side .logo em { color: var(--hi); }
nav.side .ver { color: var(--dim); font-size: .8rem; margin: .4rem 0 1.2rem; }
nav.side ol { list-style: none; padding: 0; margin: 0; }
nav.side li { margin: .3rem 0; }
nav.side a { text-decoration: none; color: var(--dim); }
nav.side a:hover, nav.side a.on { color: var(--fg); }
nav.side a.on::before { content: "● "; color: var(--hi); }
.dl { display: flex; gap: .5rem; flex-wrap: wrap; margin: 0 0 1.5rem; }
.dl a { background: var(--hi); color: #000; text-decoration: none; font-weight: 700; padding: .3em .7em;
        border-radius: .25em; font-size: .9rem; }
.dl a.ghost { background: none; color: var(--fg); border: 1px solid var(--line); }
main { padding: 2.5rem 5vw 6rem; max-width: 52rem; }
header.top h1 { font-size: clamp(3rem, 9vw, 6.5rem); line-height: .9; letter-spacing: -.05em; margin: 0 0 .2em;
                font-weight: 800; }
header.top h1 em { color: var(--hi); }
header.top p { font-size: 1.3rem; color: var(--dim); margin: 0 0 1.5rem; }
section.chap { border-top: 1px solid var(--line); padding-top: 2rem; margin-top: 3rem; }
section.chap > h1 { font-size: 2.2rem; letter-spacing: -.02em; margin: 0 0 .5rem; }
section.chap > h1 .tab { display: block; font-size: .75rem; letter-spacing: .2em; color: var(--hi); font-weight: 600;
                         margin-bottom: .4rem; }
h2 { font-size: 1.2rem; margin: 2rem 0 .6rem; padding-left: .6rem; border-left: 4px solid var(--hi); }
h3 { font-size: 1.05rem; margin: 1.6rem 0 .4rem; }
.tag { font-weight: 500; font-size: .75em; color: var(--dim, #888); margin-left: .5rem; }
.lead { color: #c8c8c8; font-size: 1.1rem; }
table { border-collapse: collapse; width: 100%; margin: .6rem 0 1.2rem; font-size: .93rem; display: block;
        overflow-x: auto; }
th { text-align: left; color: var(--dim); font-weight: 600; border-bottom: 1px solid var(--fg); padding: .4rem .6rem; }
td { border-bottom: 1px solid var(--line); padding: .4rem .6rem; vertical-align: top; }
td.grp { color: var(--hi); font-weight: 700; border-bottom: 0; padding-top: 1rem; }
pre { background: var(--panel); border-left: 3px solid var(--hi); padding: .8rem 1rem; overflow-x: auto; font-size: .85rem; }
code, pre { font-family: ui-monospace, Menlo, monospace; }
code { overflow-wrap: anywhere; }
.b { display: inline-block; border: 1px solid var(--fg); border-radius: .55em; padding: 0 .4em; font-size: .75em;
     font-weight: 700; line-height: 1.5; vertical-align: .08em; }
.b.arrow { border-radius: 50%; padding: 0 .35em; }
ol.steps { list-style: none; counter-reset: st; padding-left: 2.2rem; }
ol.steps > li { counter-increment: st; position: relative; margin-bottom: .5rem; }
ol.steps > li::before { content: counter(st); position: absolute; left: -2.2rem; top: .05rem; width: 1.5rem;
  height: 1.5rem; line-height: 1.5rem; border-radius: 50%; background: var(--hi); color: #000; font-weight: 800;
  font-size: .85rem; text-align: center; }
.note { border: 1px solid var(--line); border-left: 4px solid var(--hi); background: var(--panel); padding: .6rem 1rem;
        margin: 1rem 0; }
.note .nt { font-weight: 700; letter-spacing: .08em; font-size: .8rem; margin: .2rem 0 .3rem; color: var(--hi); }
.note ul { margin: 0; padding-left: 1.2rem; }
.quote { font-style: italic; border-left: 3px solid var(--line); padding-left: .8rem; color: #c8c8c8; }
.cap { color: var(--dim); font-size: .85rem; }
.small { font-size: .82rem; color: #bbb; }
.figs { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }
.lcd img { width: 100%; border-radius: .5rem; display: block; }
.lcd .cap { margin: .4rem 0 0; }
table.looks, table.open { display: table; table-layout: fixed; width: calc(100% + .8rem); margin: .6rem -.4rem 1.2rem; }
.looks td, .open td { border-bottom: 0; padding: 0 .4rem .8rem; }
.looks img, .open img { display: block; width: 100%; height: auto; border-radius: .3rem; }
.looks img { aspect-ratio: auto 600 / 692; }   /* room for pictures not loaded yet, so that links land right */
.open img { aspect-ratio: auto 1060 / 1600; }
.looks td:target img { outline: 3px solid var(--hi); outline-offset: 2px; }
.looks p { margin: .4rem 0 0; font-size: .85rem; line-height: 1.3; }
b.star { color: var(--hi); }
.open .o1 { width: 60%; }
.open .cap { margin: .4rem 0 0; }
.screen { background: #000; border: 1px solid var(--line); color: var(--hi); font: .85rem/1.5 ui-monospace, Menlo, monospace;
          padding: .8rem 1rem; border-radius: .4rem; max-width: 34rem; }
.screen p { margin: .15rem 0; }
.screen .s-r { float: right; opacity: .6; }
.screen .s-v { margin-left: 2em; }
.screen .s-tabs span { display: inline-block; border: 1px solid; padding: 0 .5em; margin-right: .3em; opacity: .75; }
.screen .s-tabs span.s-on { background: var(--hi); color: #000; opacity: 1; }
.screen .s-h { color: #fff; border-bottom: 1px solid; }
.screen .s-con { border-top: 1px solid; padding-top: .3rem; margin-top: .5rem; }
.menu-btn { display: none; }
@media (max-width: 820px) {
  .wrap { display: block; }
  nav.side { position: static; height: auto; border-right: 0; border-bottom: 1px solid var(--line); padding: 1.2rem 5vw; }
  nav.side ol { display: none; } nav.side.open ol { display: block; }
  .menu-btn { display: inline-block; background: none; color: var(--fg); border: 1px solid var(--line);
              border-radius: .25em; padding: .2em .6em; font: inherit; cursor: pointer; }
  .figs { grid-template-columns: 1fr; }
  main { padding-top: 1.2rem; }
}
"""

WEB_JS = """
const THEMES = ["mint", "pink", "blue"];
document.documentElement.dataset.theme = THEMES[Math.floor(Math.random() * THEMES.length)];
document.querySelector(".menu-btn").addEventListener("click", () => document.querySelector("nav.side").classList.toggle("open"));
const links = [...document.querySelectorAll("nav.side ol a")];
const obs = new IntersectionObserver((es) => es.forEach((e) => {
  if (!e.isIntersecting) return;
  links.forEach((a) => a.classList.toggle("on", a.getAttribute("href") === "#" + e.target.id));
}), { rootMargin: "0px 0px -70% 0px" });
document.querySelectorAll("section.chap").forEach((s) => obs.observe(s));
"""


def build_web(out):
    secs, nav = [], []
    for n in CH:
        b = merged(n).replace('src="images/', 'src="../images/').replace('<img src="../images/looks/', '<img loading="lazy" src="../images/looks/')
        if n != "about":
            b = b.replace("<h1>", f'<h1><span class="tab">{TABS[TAB_OF[n]]}</span>', 1)
        secs.append(f'<section id="{n}" class="chap">{b}</section>')
        nav.append(f'<li><a href="#{n}">{esc(heads(n)[0])}</a></li>')
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>KPx manual</title>
<meta name="description" content="{esc(TITLE)}: user's manual for KPx v{VERSION}.">
<style>{WEB_CSS}</style>
</head>
<body>
<div class="wrap">
<nav class="side">
  <a class="logo" href="../">KP<em>x</em></a>
  <div class="ver">manual · v{VERSION} · firmware 1.31 only</div>
  <button class="menu-btn" type="button">contents</button>
  <ol>{"".join(nav)}</ol>
</nav>
<main>
<header class="top">
  <h1>KP<em>x</em> manual</h1>
  <p>{SUB}. Version {VERSION}, {EDITION}.</p>
  <div class="dl"><a href="{PDF_NAME}" download>PDF (A5)</a><a href="{EPUB_NAME}" download>EPUB</a>
    <a class="ghost" href="../">Build your card</a></div>
</header>
{"".join(secs)}
</main>
</div>
<script>{WEB_JS}</script>
</body>
</html>
"""
    Path(out).write_text(page, encoding="utf-8")


if __name__ == "__main__":
    build_epub(HERE / EPUB_NAME)
    build_pdf(HERE / PDF_NAME)
    build_web(HERE / "index.html")
    print("ok:", EPUB_NAME, PDF_NAME, "index.html")
