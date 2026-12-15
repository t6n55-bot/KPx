"""MANUAL.pdf for the card zip: the card's README.txt (Markdown) as an A5 manual with a cover, contents and numbered
sections. Runs on the maintainer's computer (pandoc and Google Chrome), not in the browser; the page only copies the
finished PDF from web/kp-card.zip.

    python3 web/manual.py              # README.txt in web/kp-card.zip -> MANUAL.pdf in the same zip
    python3 web/manual.py --out X.pdf  # only write the PDF
"""
import argparse
import datetime
import io
import subprocess
import tempfile
import zipfile
from pathlib import Path

ZIP = Path(__file__).resolve().parent / "kp-card.zip"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
MINT = "#3CF5C8"

CSS = """
@page { size: A5; margin: 18mm 15mm 20mm 15mm;
        @bottom-left { content: "KPx v0.33 \\2014 manual"; font: 7pt -apple-system, "Helvetica Neue", sans-serif; color: #888; }
        @bottom-right { content: counter(page); font: 600 8pt -apple-system, "Helvetica Neue", sans-serif; color: #111; } }
@page :first { margin: 0; @bottom-left { content: none; } @bottom-right { content: none; } }
html { font: 9.2pt/1.45 -apple-system, "Helvetica Neue", Helvetica, Arial, sans-serif; color: #151515; }
body { margin: 0; }
.cover { height: 210mm; width: 148mm; background: #000; color: #fff; box-sizing: border-box; padding: 26mm 14mm 16mm;
         display: flex; flex-direction: column; break-after: page; }
.cover .brand { font: 700 10pt ui-monospace, Menlo, monospace; color: MINT; letter-spacing: .08em; }
.cover h1 { font-size: 27pt; line-height: 1.08; margin: 12mm 0 4mm; font-weight: 750; letter-spacing: -.01em; }
.cover h1 span { color: MINT; }
.cover .sub { font-size: 10pt; color: #bbb; max-width: 105mm; }
.cover .bar { height: 3px; background: MINT; width: 40mm; margin: 10mm 0; }
.cover .foot { margin-top: auto; font: 8pt ui-monospace, Menlo, monospace; color: #888; }
nav#TOC { break-after: page; }
nav#TOC::before { content: "Contents"; display: block; font-size: 15pt; font-weight: 750; margin: 0 0 5mm;
                  padding-bottom: 2mm; border-bottom: 2px solid #111; }
nav#TOC ul { list-style: none; padding-left: 0; margin: 0; }
nav#TOC li { margin: 1.6mm 0; }
nav#TOC a { color: #151515; text-decoration: none; }
nav#TOC .toc-section-number { display: inline-block; width: 8mm; font-weight: 700; }
h2 { font-size: 14pt; font-weight: 750; margin: 0 0 4mm; padding: 0 0 2mm; border-bottom: 2px solid #111;
     break-after: avoid; }
h2 .header-section-number { display: inline-block; background: MINT; color: #000; padding: 0 2mm; margin-right: 3mm; }
section.level2 { margin-top: 8mm; }
section.level2:first-of-type { margin-top: 0; }
h3 { font-size: 10.5pt; margin: 5mm 0 2mm; break-after: avoid; }
p { margin: 0 0 2.6mm; }
ul, ol { margin: 0 0 3mm; padding-left: 5mm; }
li { margin: 0 0 1.4mm; }
ol > li::marker { font-weight: 700; }
strong { font-weight: 700; }
code { font: 8.2pt ui-monospace, Menlo, monospace; background: #f1f1f1; padding: 0 .6mm; border-radius: 1px; }
pre { background: #111; color: #eee; padding: 3mm; font-size: 7.6pt; white-space: pre-wrap; word-break: break-all;
      border-left: 3px solid MINT; break-inside: avoid; }
pre code { background: none; color: inherit; padding: 0; }
a { color: #151515; text-decoration-color: MINT; text-decoration-thickness: 1.5px; }
/* the safety section: a caution box */
section#read-before-you-use-it { border: 2px solid #111; padding: 4mm 4mm 1mm; }
section#read-before-you-use-it h2 { border: none; padding: 0; }
section#read-before-you-use-it h2::after { content: "CAUTION"; margin-left: 3mm; font: 700 8pt ui-monospace, Menlo, monospace;
                                           background: #111; color: MINT; padding: .6mm 1.5mm; vertical-align: middle; }
/* licence text: small print */
section[id^="mit-license"] { font-size: 7.4pt; color: #444; break-before: page; }
""".replace("MINT", MINT)


def cover(title, date):
    return f"""<div class="cover">
  <div class="brand">KPHB // PENTAX KP</div>
  <h1>{title}<br><span>Manual</span></h1>
  <div class="sub">Film looks, 3D LUTs and the launcher menu for the Pentax KP, loaded from the SD card into RAM.
  Firmware 1.31 only. The firmware is not flashed or modified.</div>
  <div class="bar"></div>
  <div class="sub">Experimental. Read the caution section before you use it.</div>
  <div class="foot">{date} &nbsp;&middot;&nbsp; KPx v0.33</div>
</div>"""


def render(md: str, out: Path) -> None:
    lines = md.splitlines()
    title = lines[0].lstrip("# ").strip() if lines and lines[0].startswith("# ") else "Pentax KP"
    title = title.split(" (")[0]   # "(firmware 1.31 only)": the cover says so below the title
    body = "\n".join(lines[1:] if lines and lines[0].startswith("# ") else lines)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "in.md").write_text(body)
        (td / "style.css").write_text(CSS)
        (td / "cover.html").write_text(cover(title, datetime.date.today().strftime("%B %Y")))
        subprocess.run(["pandoc", "in.md", "-f", "markdown", "-t", "html5", "-s", "--toc", "--toc-depth=2",
                        "--number-sections", "--section-divs", "--css", "style.css", "-B", "cover.html",
                        "--metadata", f"pagetitle={title} manual", "-o", "manual.html"], cwd=td, check=True)
        subprocess.run([CHROME, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                        f"--print-to-pdf={out}", (td / "manual.html").as_uri()],
                       check=True, capture_output=True)
    if not out.exists() or out.stat().st_size < 10_000:
        raise SystemExit(f"Chrome wrote no PDF to {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--zip", type=Path, default=ZIP)
    ap.add_argument("--out", type=Path, help="write the PDF here instead of into the zip")
    a = ap.parse_args()
    md = zipfile.ZipFile(a.zip).read("README.txt").decode()
    pdf = (a.out or Path(tempfile.mkdtemp()) / "MANUAL.pdf").resolve()
    render(md, pdf)
    if a.out:
        print(f"wrote {pdf}")
        return
    src, buf = zipfile.ZipFile(a.zip), io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for i in src.infolist():
            if i.filename != "MANUAL.pdf":
                z.writestr(i, src.read(i))
        z.writestr("MANUAL.pdf", pdf.read_bytes())
    a.zip.write_bytes(buf.getvalue())
    print(f"MANUAL.pdf ({pdf.stat().st_size // 1024} KB) in {a.zip}")


if __name__ == "__main__":
    main()
