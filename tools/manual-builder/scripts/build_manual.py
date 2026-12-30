#!/usr/bin/env python3
"""Build a user manual from one source as an A5 PDF, an EPUB, a website and Markdown for GitHub,
with an optional quick start guide.

    build_manual.py init DIR --title "Product"      make a new manual folder from the starter
    build_manual.py check DIR                       check the source: links, pictures, leftovers (no packages needed)
    build_manual.py build DIR [--formats pdf,epub,web,markdown,quickstart]
    build_manual.py preview DIR                     page pictures of the PDF, to look the result over

A manual folder holds manual.json (settings), src/*.html (one chapter each) and images/. Results go to DIR/build/.
"quickstart" adds the short guide in src/quick-start.html: a PDF of its own, and the first chapter of the other editions.
check needs only Python 3.9+. The rest needs:
    pip install weasyprint pillow pypdf pypdfium2
"""
import argparse
import copy
import datetime
import html
import html.entities
import json
import os
import re
import shutil
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FORMATS = ("pdf", "epub", "web", "markdown", "quickstart")
RASTER = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".tif", ".tiff"}
MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml", ".gif": "image/gif"}
PIC_PX = 1500           # longest useful width: the A5 text column at a little over 300 dpi

DEFAULTS = {
    "title": "Untitled", "subtitle": "", "document": "User manual", "version": "", "edition": "", "notice": "",
    "author": "", "language": "en", "file_name": "", "formats": ["pdf"], "tabs": True, "chapter_contents": True,
    "page_references": True, "index": True, "website": "", "online_manual": "", "readme_footer": "", "labels": {},
    "quick_start": "quick-start.html", "chapters": [],
    "theme": {"accent": "#2bb8a0", "ink": "#111111", "cover_background": "", "cover_image": "",
              "font": "'Helvetica Neue', Helvetica, Arial, 'Liberation Sans', 'DejaVu Sans', sans-serif"},
}
LABELS = {
    "en": {"contents": "Contents", "in_chapter": "In this chapter", "figure": "Figure", "page": "p.", "index": "Index",
           "previous": "Previous", "next": "Next", "find": "Find a topic", "menu": "Contents", "download": "Download",
           "version": "Version", "top": "Back to top", "none": "No topic found.",
           "quick_start": "Quick start guide", "in_manual": "manual"},
    "de": {"contents": "Inhalt", "in_chapter": "In diesem Kapitel", "figure": "Abbildung", "page": "S.",
           "index": "Stichwörter", "previous": "Zurück", "next": "Weiter", "find": "Thema suchen", "menu": "Inhalt",
           "download": "Herunterladen", "version": "Version", "top": "Nach oben", "none": "Kein Thema gefunden.",
           "quick_start": "Kurzanleitung", "in_manual": "Handbuch"},
}


class ManualError(Exception):
    pass


def esc(t):
    return html.escape(str(t), quote=True)


def slugify(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", t.replace("ß", "ss")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "section"


def text_of(el):
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


# --- colours: keep text readable whatever accent the manual uses -------------------------------------------------
def rgb(c):
    c = c.lstrip("#")
    c = "".join(x * 2 for x in c) if len(c) == 3 else c
    if not re.fullmatch(r"[0-9a-fA-F]{6}", c):
        raise ManualError(f"manual.json: '{c}' is not a hex colour such as #2bb8a0")
    return [int(c[i:i + 2], 16) for i in (0, 2, 4)]


def luminance(c):
    v = [x / 255 for x in rgb(c)]
    v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


def contrast(a, b):
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + .05) / (y + .05)


def readable(colour, on, want=4.5):
    """colour, moved towards black or white until it can be read on the background"""
    goal = 0 if luminance(on) > .18 else 255
    base = rgb(colour)
    for k in range(0, 21):
        c = "#" + "".join(f"{round(v + (goal - v) * k / 20):02x}" for v in base)
        if contrast(c, on) >= want:
            return c
    return c


# --- reading the source ------------------------------------------------------------------------------------------
class Chapter:
    def __init__(self, slug, root, tab):
        self.slug, self.root, self.tab = slug, root, tab
        h1 = root.find(".//h1")
        if h1 is None:
            raise ManualError(f"src/{slug}.html: needs one <h1>, the chapter title")
        self.title = text_of(h1)
        self.sections = []      # (id, title) of each h2
        self.names = {}         # id -> text for links that are left empty
        self.tabs = {}          # id -> tab label, for the tab menu of the quick start guide


class Manual:
    def __init__(self, folder):
        self.dir = Path(folder).resolve()
        path = self.dir / "manual.json"
        if not path.exists():
            raise ManualError(f"no manual.json in {self.dir} (start one with: build_manual.py init DIR --title ...)")
        try:
            given = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as e:
            raise ManualError(f"manual.json: {e}")
        unknown = set(given) - set(DEFAULTS)
        # a settings file from an older version may lack fields: they get the default
        self.c = {**copy.deepcopy(DEFAULTS), **given}
        self.c["theme"] = {**DEFAULTS["theme"], **given.get("theme", {})}
        lang = self.c["language"].split("-")[0]
        self.l = {**LABELS["en"], **LABELS.get(lang, {}), **self.c["labels"]}
        self.warnings, self.errors = [], []
        if unknown:
            self.warnings.append(f"manual.json: unknown settings ignored: {', '.join(sorted(unknown))}")
        self.name = self.c["file_name"] or slugify(f"{self.c['title']} {self.c['document']}")
        t = self.c["theme"]
        t["cover_background"] = t["cover_background"] or t["ink"]
        self.accent, self.ink = t["accent"], t["ink"]
        self.accent_text = readable(self.accent, "#ffffff")
        self.accent_on_ink = readable(self.accent, self.ink)
        self.images = {}        # path as written in the source -> path of the prepared file
        self.index = {}         # term -> [(chapter, id)]
        self.chapters = [self.read(x) for x in self.c["chapters"]]
        if not self.chapters:
            raise ManualError("manual.json: 'chapters' is empty")
        q = self.c["quick_start"]
        self.quick = self.read({"file": q, "tab": self.l["quick_start"]}) if q and (self.dir / "src" / q).is_file() \
            else None
        self.all = ([self.quick] if self.quick else []) + self.chapters
        self.by_slug = {c.slug: c for c in self.all}
        if len(self.by_slug) < len(self.all):
            raise ManualError("manual.json: a chapter is listed twice (the quick start is not listed in 'chapters')")
        self.number()
        self.verify()

    def read(self, entry):
        entry = {"file": entry} if isinstance(entry, str) else entry
        path = self.dir / "src" / entry["file"]
        if not path.exists():
            raise ManualError(f"src/{entry['file']} is listed in manual.json but does not exist")
        s = path.read_text(encoding="utf-8")
        xml_names = {"amp", "lt", "gt", "quot", "apos"}
        s = re.sub(r"&(\w+);", lambda m: m.group(0) if m.group(1) in xml_names
                   else html.entities.html5.get(m.group(1) + ";", m.group(0)), s)
        s = re.sub(r'\sxmlns(:\w+)?="[^"]*"', "", s).replace("xlink:href", "href")
        try:
            root = ET.fromstring(f"<div>{s}</div>")
        except ET.ParseError as e:
            line, col = e.position
            raise ManualError(f"src/{entry['file']}, line {line}, column {col}: {e.msg if hasattr(e, 'msg') else e}. "
                              "Chapters must be well-formed: close every tag, write & as &amp;")
        ch = Chapter(path.stem, root, "")
        ch.tab = entry.get("tab") or ch.title
        return ch

    def number(self):
        """ids for headings and figures, figure numbers, index entries"""
        fig = 0
        for ch in self.all:
            quick, seen = ch is self.quick, set()
            for el in ch.root.iter():
                if el.get("id"):
                    if el.get("id") in seen:
                        self.errors.append(f"src/{ch.slug}.html: id '{el.get('id')}' is used twice")
                    seen.add(el.get("id"))

            def give(el, wish):
                if not el.get("id"):
                    k, i = 2, wish
                    while i in seen:
                        i, k = f"{wish}-{k}", k + 1
                    el.set("id", i)
                    seen.add(i)
                return el.get("id")

            for el in ch.root.iter():
                if el.tag in ("h2", "h3"):
                    i = give(el, slugify(text_of(el)))
                    ch.names[i] = text_of(el)
                    ch.tabs[i] = el.attrib.pop("data-tab", None) or text_of(el)
                    if el.tag == "h2":
                        ch.sections.append((i, text_of(el)))
                elif el.tag == "figure" and el.find("figcaption") is not None and not quick:
                    fig += 1
                    cap = el.find("figcaption")
                    i = give(el, f"figure-{fig}")
                    ch.names[i] = f"{self.l['figure']} {fig}"
                    no = ET.Element("span", {"class": "fig-no"})
                    no.text, no.tail, cap.text = f"{self.l['figure']} {fig}", " " + (cap.text or "").lstrip(), None
                    cap.insert(0, no)
                terms = el.attrib.pop("data-index", None)
                if terms and not quick:
                    i = give(el, "index-" + slugify(terms)[:30])
                    for t in filter(None, (x.strip() for x in terms.split(";"))):
                        self.index.setdefault(t, []).append((ch.slug, i))
            for el in ch.root.iter():       # any other element with an id, for example a glossary term
                if el.get("id"):
                    ch.names.setdefault(el.get("id"), text_of(el)[:60])
        self.figures = fig
        if not self.c["index"]:
            self.index = {}

    def target(self, ch, href):
        """(chapter, id) of an internal link; None for an outside one"""
        if re.match(r"[a-z][a-z0-9+.-]*:", href, re.I):
            return None
        file, _, anchor = href.partition("#")
        slug = re.sub(r"\.x?html$", "", file) if file else ch.slug
        if slug not in self.by_slug:
            raise KeyError(f"there is no chapter '{file}'")
        if anchor and anchor not in self.by_slug[slug].names:
            raise KeyError(f"there is no id '{anchor}' in src/{slug}.html")
        return slug, anchor

    def verify(self):
        linked = 0
        for ch in self.all:
            where, pictures = f"src/{ch.slug}.html", 0
            for a in ch.root.iter("a"):
                href = a.get("href", "")
                try:
                    if not href:
                        raise KeyError("the link has no href")
                    linked += self.target(ch, href) is not None
                except KeyError as e:
                    self.errors.append(f"{where}: broken link '{href}': {e.args[0]}")
            for img in ch.root.iter("img"):
                pictures += 1
                src = img.get("src", "")
                if not (self.dir / src).is_file():
                    self.errors.append(f"{where}: picture not found: {src}")
                elif Path(src).suffix.lower() not in RASTER | {".svg"}:
                    self.errors.append(f"{where}: picture type not supported: {src}")
                else:
                    self.images[src] = None
                if img.get("alt") is None:
                    self.warnings.append(f"{where}: {src} has no alt text (say what the picture shows)")
            pictures += len(list(ch.root.iter("svg")))
            if not pictures:
                self.warnings.append(f"{where}: no picture in this chapter")
            words = " ".join(ch.root.itertext())
            for w in sorted(set(re.findall(r"\bTODO\b|\bTBD\b|\bFIXME\b|[Ll]orem ipsum", words))):
                self.warnings.append(f"{where}: '{w}' is still in the text")
        cover = self.c["theme"]["cover_image"]
        if cover:
            if (self.dir / cover).is_file():
                self.images[cover] = None
            else:
                self.errors.append(f"manual.json: cover_image not found: {cover}")
        for src in self.images:
            sample = ASSETS / "starter" / src
            if sample.is_file() and sample.read_bytes() == (self.dir / src).read_bytes():
                self.warnings.append(f"{src} is still the starter's example drawing")
        self.links = linked
        n = len(self.tab_names())
        if self.c["tabs"] and n > 12:
            self.warnings.append(f"{n} tabs make each one small: let related chapters share a tab (12 or fewer)")

    # --- pictures: a clean copy of each, without metadata, no larger than the page can show ---
    def prepare_images(self, work):
        out = Path(work) / "images"
        out.mkdir(parents=True, exist_ok=True)
        used = set()
        for src in self.images:
            p = self.dir / src
            stem, k = slugify(p.stem), 2
            ext = p.suffix.lower()
            keep = {".jpeg": ".jpg", ".svg": ".svg", ".jpg": ".jpg"}.get(ext, ".png")
            name = stem + keep
            while name in used:
                name, k = f"{stem}-{k}{keep}", k + 1
            used.add(name)
            if ext == ".svg":
                s = p.read_text(encoding="utf-8")
                s = re.sub(r"<!--.*?-->|<metadata\b.*?</metadata>", "", s, flags=re.S)
                (out / name).write_text(s, encoding="utf-8")
            else:
                clean_picture(p, out / name)
            self.images[src] = "images/" + name

    def tab_names(self):
        names = []
        for c in self.chapters:
            if c.tab not in names:
                names.append(c.tab)
        return [self.l["contents"]] + names + ([self.l["index"]] if self.index else [])

    # --- one chapter, ready for an edition ---
    def render(self, ch, edition, present, pages=None):
        """edition 'one': a single document (PDF, website); 'epub': a file per chapter.
        present: the chapters in this edition; pages: page numbers of the manual, for the quick start guide"""
        one = edition == "one"
        root = copy.deepcopy(ch.root)
        for el in root.iter():
            if el.tag == "a":
                t = self.target(ch, el.get("href"))
                if t and t[0] not in present:
                    self.link_away(el, *t, pages)
                elif t:
                    slug, anchor = t
                    if not text_of(el) and len(el) == 0:
                        el.text = self.by_slug[slug].names[anchor] if anchor else self.by_slug[slug].title
                    if one:
                        el.set("href", f"#{slug}--{anchor}" if anchor else f"#{slug}")
                    elif slug == ch.slug and anchor:
                        el.set("href", "#" + anchor)
                    else:
                        el.set("href", f"{slug}.xhtml" + (f"#{anchor}" if anchor else ""))
                    kind = "xref" if slug != ch.slug else "xref here"
                    el.set("class", f"{el.get('class', '')} {kind}".strip())
                else:
                    el.set("class", f"{el.get('class', '')} out".strip())
            elif el.tag == "img":
                el.set("src", self.images[el.get("src")])
            elif el.tag == "svg":
                el.set("xmlns", "http://www.w3.org/2000/svg")
            if one and el.get("id"):
                el.set("id", f"{ch.slug}--{el.get('id')}")
            if el.tag == "table" and el.find("thead") is None and el.find("tr") is not None \
                    and all(c.tag == "th" for c in el.find("tr")):
                rows = [c for c in list(el) if c.tag == "tr"]
                head, tbody = ET.Element("thead"), ET.Element("tbody")
                for r in rows:
                    el.remove(r)
                head.append(rows[0])
                tbody.extend(rows[1:])
                el.append(head)
                if len(tbody):
                    el.append(tbody)
        if self.c["chapter_contents"] and len(ch.sections) > 2:
            lead = next((c for c in root if "lead" in c.get("class", "").split()), None)
            at = list(root).index(lead if lead is not None else root.find("h1")) + 1 if lead is not None \
                or root.find("h1") in list(root) else 0
            items = "".join(f'<li><a class="mini" href="#{ch.slug + "--" if one else ""}{i}">'
                            f"{esc(t)}</a></li>" for i, t in ch.sections)
            root.insert(at, ET.fromstring(f'<div class="in-chapter"><p>{esc(self.l["in_chapter"])}</p>'
                                          f"<ul>{items}</ul></div>"))
        out = ET.tostring(root, encoding="unicode", method="html" if one else "xml")
        return re.sub(r"^<div>|</div>$", "", out.strip())

    def link_away(self, el, slug, anchor, pages):
        """a link to a chapter that is not in this edition: name it, with its page in the manual, and link to the
        online manual if there is one"""
        if not text_of(el) and len(el) == 0:
            el.text = self.by_slug[slug].names[anchor] if anchor else self.by_slug[slug].title
        n = (pages or {}).get(f"{slug}--{anchor}" if anchor else slug)
        if n:
            note = ET.SubElement(el, "span", {"class": "away"})
            note.text = f" ({self.l['in_manual']}, {self.l['page']}\u00a0{n})"
        if self.c["online_manual"]:
            el.set("href", self.c["online_manual"].split("#")[0] + "#" + slug + (f"--{anchor}" if anchor else ""))
        else:
            el.tag = "span"
            del el.attrib["href"]

    def editions(self, quick):
        """the chapters of an edition, with the quick start guide first if it is wanted"""
        return self.all if quick else self.chapters

    @staticmethod
    def around(ch, chapters):
        k = chapters.index(ch)
        return chapters[k - 1] if k else None, chapters[k + 1] if k + 1 < len(chapters) else None

    def index_html(self, link, label):
        """the A to Z index; link(slug, id) gives the href, label(slug, id) the visible text"""
        out, letter = [], None
        for term in sorted(self.index, key=lambda t: slugify(t)):
            first = slugify(term)[0].upper()
            first = first if first.isalpha() else "#"
            if first != letter:
                out.append(("</ul>" if letter else "") + f'<p class="ix-letter">{first}</p><ul class="ix">')
                letter = first
            refs = ", ".join(f'<a href="{link(s, i)}">{esc(label(s, i))}</a>' for s, i in self.index[term])
            out.append(f"<li><span>{esc(term)}</span> {refs}</li>")
        return "".join(out) + "</ul>"

    def edition_line(self):
        v = f"{self.l['version']} {self.c['version']}" if self.c["version"] else ""
        return " · ".join(x for x in (self.c["edition"], v) if x)


def clean_picture(src, dst):
    """copy a picture: upright, at most PIC_PX wide, nothing but pixels (no EXIF, GPS, comments, thumbnails)"""
    from PIL import Image, ImageOps
    with Image.open(src) as im:
        icc = im.info.get("icc_profile")
        im = ImageOps.exif_transpose(im)
        if im.mode == "P":
            im = im.convert("RGBA" if "transparency" in im.info else "RGB")
        elif im.mode not in ("RGB", "RGBA", "L", "LA"):
            im, icc = im.convert("RGB"), None
        if icc and im.mode in ("RGB", "RGBA"):
            im = to_srgb(im, icc)
        if im.width > PIC_PX:
            im = im.resize((PIC_PX, round(im.height * PIC_PX / im.width)), Image.LANCZOS)
        im.info = {}
        if dst.suffix == ".jpg":
            im.convert("RGB").save(dst, quality=88, optimize=True)
        else:
            im.save(dst, optimize=True)


def to_srgb(im, icc):
    """bake the colour profile into the pixels, so that it can be left out"""
    import io
    from PIL import ImageCms
    try:
        return ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                         ImageCms.createProfile("sRGB"), outputMode=im.mode)
    except (ImageCms.PyCMSError, OSError):
        return im


def css(name, m):
    s = (ASSETS / name).read_text(encoding="utf-8")
    t = m.c["theme"]
    values = {"accent": m.accent, "accent-text": m.accent_text, "accent-on-ink": m.accent_on_ink, "ink": m.ink,
              "on-ink": readable("#ffffff", m.ink), "on-accent": readable(m.ink, m.accent), "font": t["font"], "cover": t["cover_background"],
              "accent-on-dark": readable(m.accent, "#161616"), "page": m.l["page"]}
    return re.sub(r"\{\{([\w-]+)\}\}", lambda k: values[k.group(1)], s)


def wrapped(t, width):
    import textwrap
    return textwrap.wrap(t, max(1, int(width)))


# --- cover: one design for the PDF and the EPUB, 148 x 210 mm ----------------------------------------------------
def cover(m):
    c, bg = m.c, m.c["theme"]["cover_background"]
    fg, hi = readable("#ffffff", bg, 7), readable(m.accent, bg, 3)
    longest = max(len(w) for w in c["title"].split())
    size = min(30, 122 / (.62 * longest))
    size = min(size, 30 if len(c["title"]) <= 9 else 21 if len(c["title"]) <= 20 else 15)
    pic = m.images.get(c["theme"]["cover_image"])
    # the picture gets the room that the text leaves: estimate the text's height from its wrapped lines
    lines = lambda t, w: len(wrapped(t, w)) if t else 0
    head = (24 + lines(c["title"], 122 / (.6 * size)) * size + 5 + lines(c["subtitle"], 124 / 3.3) * 7.7 + 21
            + lines(c["notice"], 124 / 1.8) * 5)
    room = min(84, 210 - 26 - head - 8)
    pic = (f'<div class="cv-pic" style="height: {room:.0f}mm"><img src="{pic}" alt="" style="height: {room:.0f}mm"/></div>'
           if pic and room > 25 else "")
    return (f'<section class="cover{" has-pic" if pic else ""}" style="background: {bg}; color: {fg}">'
            f'<div class="cv-head"><p class="cv-title" style="font-size: {size:.1f}mm">{esc(c["title"])}</p>'
            f'<p class="cv-sub">{esc(c["subtitle"])}</p><div class="cv-rule" style="border-color: {hi}"></div>'
            f'<p class="cv-doc">{esc(c["document"])}</p><p class="cv-note">{esc(c["notice"])}</p></div>{pic}'
            f'<p class="cv-ed">{esc(m.edition_line())}</p></section>')


# --- PDF ---------------------------------------------------------------------------------------------------------
STRIP_W, STRIP_H, GAP = 8.0, 178.0, 1.4     # mm


def tab_strip(m, active, targets, work):
    """the vertical tab menu: a drawn strip with one link per tab. It is a running element, repeated on every page"""
    names = list(targets)
    h = (STRIP_H - GAP * (len(names) - 1)) / len(names)
    parts, links = [], []
    for i, name in enumerate(names):
        y, on = i * (h + GAP), name == active
        size = min(2.5, (h - 2.5) / (.68 * max(len(name), 1)))
        if size < 1.7:
            note = f"tab '{name}' is too long for its height: choose a shorter word"
            if note not in m.warnings:
                m.warnings.append(note)
            size = 1.7
        cx, cy = STRIP_W / 2, y + h / 2
        parts.append(
            f'<rect x="0" y="{y:.2f}" width="{STRIP_W}" height="{h:.2f}" rx=".9" fill="{m.ink if on else "#e8e8e8"}"/>'
            f'<text x="{cx}" y="{cy + size * .35:.2f}" transform="rotate(90 {cx} {cy:.2f})" text-anchor="middle" '
            f'font-family="Helvetica, Arial, Liberation Sans, sans-serif" font-size="{size:.2f}" letter-spacing=".06" '
            f'font-weight="{"bold" if on else "normal"}" fill="{m.accent_on_ink if on else "#555555"}">'
            f"{esc(name.upper())}</text>")
        links.append(f'<a href="#{targets[name]}" title="{esc(name)}" '
                     f'style="top: {y:.2f}mm; height: {h:.2f}mm"></a>')
    f = Path(work) / f"tab-{slugify(active)}.svg"
    f.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{STRIP_W}mm" height="{STRIP_H}mm" '
                 f'viewBox="0 0 {STRIP_W} {STRIP_H}">{"".join(parts)}</svg>', encoding="utf-8")
    return f'<div class="tabs"><img src="{f.name}" alt=""/>{"".join(links)}</div>'


def pager(m, prev, nxt):
    cell = lambda c, s: f'<a href="#{c.slug}">{s.format(esc(c.title))}</a>' if c else ""
    return (f'<div class="pager"><span>{cell(prev, "‹ {}")}</span><span class="mid"><a href="#contents">'
            f'{esc(m.l["contents"])}</a></span><span class="end">{cell(nxt, "{} ›")}</span></div>')


def build_pdf(m, out, work):
    targets = {m.l["contents"]: "contents"}
    for c in m.chapters:
        targets.setdefault(c.tab, c.slug)
    if m.index:
        targets[m.l["index"]] = "index"
    strip = (lambda t: tab_strip(m, t, targets, work)) if m.c["tabs"] else (lambda t: "")
    toc = "".join(
        f'<li><a href="#{c.slug}">{esc(c.title)}</a>'
        + (f'<ul>{"".join(f"""<li><a href="#{c.slug}--{i}">{esc(t)}</a></li>""" for i, t in c.sections)}</ul>'
           if c.sections else "") + "</li>" for c in m.chapters)
    parts = [cover(m), f'<section id="contents" class="chap toc">{strip(m.l["contents"])}'
                       f'{pager(m, None, m.chapters[0])}<h1>{esc(m.l["contents"])}</h1><ul>{toc}</ul></section>']
    for c in m.chapters:
        prev, nxt = m.around(c, m.chapters)
        parts.append(f'<section id="{c.slug}" class="chap">{strip(c.tab)}{pager(m, prev, nxt)}'
                     f'{m.render(c, "one", {x.slug for x in m.chapters})}</section>')
    if m.index:
        parts.append(f'<section id="index" class="chap index">{strip(m.l["index"])}{pager(m, m.chapters[-1], None)}'
                     f'<h1>{esc(m.l["index"])}</h1><div class="ix-cols">'
                     f'{m.index_html(lambda s, i: f"#{s}--{i}", lambda s, i: "")}</div></section>')
    write_pdf(m, out, work, "".join(parts), full_title(m))


def write_pdf(m, out, work, inner, title, kind=""):
    from weasyprint import CSS, HTML
    c = m.c
    head = " ".join(x for x in (c["title"], c["version"]) if x)
    flags = kind + ("" if c["tabs"] else " no-tabs") + (" page-refs" if c["page_references"] else "")
    doc = (f'<html lang="{esc(c["language"])}"><head><meta charset="utf-8"/><title>{esc(title)}</title>'
           f'<meta name="author" content="{esc(c["author"])}"/></head><body class="pdf{flags}">'
           f'<div class="doc-name">{esc(head)}</div>{inner}</body></html>')
    HTML(string=doc, base_url=str(work) + "/").write_pdf(
        out, stylesheets=[CSS(string=css("base.css", m)), CSS(string=css("print.css", m))], pdf_tags=True)


def sparse_pages(path):
    """pages whose text area is filled for less than a sixth"""
    import pypdfium2
    from PIL import ImageOps
    doc, out = pypdfium2.PdfDocument(str(path)), []
    for i in range(1, len(doc)):
        im = doc[i].render(scale=.5).to_pil().convert("L")
        k = im.width / 148
        used = ImageOps.invert(im.crop((int(11 * k), int(15 * k), int(134 * k), int(195 * k)))).getbbox()
        if used and used[3] < 180 * k / 6:
            out.append(i + 1)
    doc.close()
    return out


def build_quick(m, out, work, pages):
    """the quick start guide: a few A5 pages, no cover, with its steps as the tab menu"""
    q = m.quick
    targets = {q.tabs[i]: f"{q.slug}--{i}" for i, _ in q.sections}
    body = m.render(q, "one", {q.slug}, pages)
    body = re.sub(r"<h1.*?</h1>", "", body, count=1, flags=re.S)
    if m.c["tabs"]:                     # the tab menu already lists the steps
        body = re.sub(r'<div class="in-chapter">.*?</div>', "", body, count=1, flags=re.S)
    if m.c["tabs"] and targets:
        first = True
        for i, _ in q.sections:         # each step carries its own strip: a page shows that of its first step
            strip = tab_strip(m, q.tabs[i], targets, work)
            if first:
                body, first = strip + body, False
            else:
                body = re.sub(rf'<h2[^>]*id="{re.escape(q.slug)}--{re.escape(i)}"[^>]*>', lambda k: k.group(0) + strip, body)
    bg = m.c["theme"]["cover_background"]
    top = (f'<div class="quick-head" style="background: {bg}; color: {readable("#ffffff", bg, 7)}; '
           f'border-color: {readable(m.accent, bg, 3)}"><p class="q-title">{esc(m.c["title"])}</p>'
           f'<p class="q-doc">{esc(q.title)}</p></div>')
    write_pdf(m, out, work, f'<section id="{q.slug}" class="chap quick">{top}{body}</section>',
              f"{m.c['title']} – {q.title}", "quick-guide")
    return check_pdf(m, out, len(targets), 4)


def pages_of(path):
    """the page number of every chapter and heading in the manual, from its link targets"""
    from pypdf import PdfReader
    r = PdfReader(str(path))
    return {name: r.get_destination_page_number(d) + 1 for name, d in r.named_destinations.items()}


def full_title(m):
    return ": ".join(x for x in (m.c["title"], m.c["subtitle"]) if x) + f" – {m.c['document']}"


def check_pdf(m, path, tabs, most=None):
    """read the finished file back: page size, tabs that lead somewhere"""
    from pypdf import PdfReader
    r = PdfReader(str(path))
    wrong = [i for i, p in enumerate(r.pages, 1)
             if abs(float(p.mediabox.width) - 419.53) > 1 or abs(float(p.mediabox.height) - 595.28) > 1]
    if wrong:
        m.errors.append(f"PDF: pages {wrong} are not A5")
    links, bare = 0, []
    for i, p in enumerate(r.pages, 1):
        found = [a.get_object() for a in p.get("/Annots") or []]
        found = [a for a in found if a.get("/Subtype") == "/Link"]
        links += len(found)
        in_strip = [a for a in found if float(a["/Rect"][0]) > 380]
        if m.c["tabs"] and (i > 1 or most) and len(in_strip) < tabs:
            bare.append(i)
    sparse = sparse_pages(path)
    if sparse:
        m.warnings.append(f"{Path(path).name}: only a few lines on page {', '.join(map(str, sparse))} "
                          "(shorten, reorder or resize a picture)")
    if most and len(r.pages) > most:
        m.warnings.append(f"the quick start guide has {len(r.pages)} pages: {most} or fewer keep it quick")
    if bare:
        m.errors.append(f"PDF: the tab menu is incomplete on pages {bare}")
    return f"{len(r.pages)} A5 pages, {links} links" if not wrong else f"{len(r.pages)} pages, {links} links"


# --- EPUB --------------------------------------------------------------------------------------------------------
def xhtml(m, title, inner, kind=""):
    lang = esc(m.c["language"])
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" '
            f'xmlns:epub="http://www.idpf.org/2007/ops" lang="{lang}" xml:lang="{lang}"><head><meta charset="utf-8"/>'
            f'<title>{esc(title)}</title><link rel="stylesheet" type="text/css" href="style.css"/></head>'
            f'<body class="epub {kind}">{inner}</body></html>')


def draw_cover(m, work, png, width):
    """the PDF's cover as a picture"""
    import pypdfium2
    from weasyprint import CSS, HTML
    pdf = Path(work) / "cover.pdf"
    HTML(string=f"<html><body>{cover(m)}</body></html>", base_url=str(work) + "/").write_pdf(
        pdf, stylesheets=[CSS(string=css("base.css", m)), CSS(string=css("print.css", m))])
    doc = pypdfium2.PdfDocument(str(pdf))
    doc[0].render(scale=width / 419.53).to_pil().convert("RGB").save(png, optimize=True)
    doc.close()


def build_epub(m, out, work, quick):
    box = Path(work) / "epub"
    o = box / "OEBPS"
    (o / "images").mkdir(parents=True)
    (box / "META-INF").mkdir()
    (box / "META-INF/container.xml").write_text(
        '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>'
        '</container>')
    (o / "style.css").write_text(css("base.css", m) + css("epub.css", m), encoding="utf-8")
    draw_cover(m, work, o / "images/cover-page.png", 1240)
    chapters = m.editions(quick)
    present = {c.slug for c in chapters}
    used = {i.get("src") for c in chapters for i in c.root.iter("img")}
    pics = [m.images[s] for s in sorted(used)]
    for p in pics:
        shutil.copyfile(Path(work) / p, o / p)

    title = full_title(m)
    (o / "cover.xhtml").write_text(xhtml(m, title, f'<section epub:type="cover"><img class="cover-page" '
                                         f'src="images/cover-page.png" alt="{esc(title)}"/></section>', "is-cover"),
                                   encoding="utf-8")
    extra = ['<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>']
    spine = ['<itemref idref="cover"/>', '<itemref idref="nav"/>']
    toc, points = [], []
    pages = [(c.slug, c.title, c.sections) for c in chapters]
    for k, c in enumerate(chapters):
        prev, nxt = m.around(c, chapters)
        links = [f'<a href="{prev.slug}.xhtml">‹ {esc(prev.title)}</a>' if prev else "",
                 f'<a href="nav.xhtml">{esc(m.l["contents"])}</a>',
                 f'<a href="{nxt.slug}.xhtml">{esc(nxt.title)} ›</a>' if nxt else ""]
        bar = f'<p class="chapter-links">{" · ".join(x for x in links if x)}</p>'
        body = m.render(c, "epub", present)
        (o / f"{c.slug}.xhtml").write_text(xhtml(m, c.title, f"<section>{body}</section>{bar}"), encoding="utf-8")
        svg = ' properties="svg"' if "<svg" in body else ""
        extra.append(f'<item id="c{k}" href="{c.slug}.xhtml" media-type="application/xhtml+xml"{svg}/>')
        spine.append(f'<itemref idref="c{k}"/>')
    if m.index:
        name = "manual-index"
        title_of = lambda s, i: m.by_slug[s].names.get(i, "") if dict(m.by_slug[s].sections).get(i) \
            else m.by_slug[s].title
        (o / f"{name}.xhtml").write_text(xhtml(m, m.l["index"], f'<section><h1>{esc(m.l["index"])}</h1>' + m.index_html(
            lambda s, i: f"{s}.xhtml#{i}", title_of) + "</section>"), encoding="utf-8")
        extra.append(f'<item id="ix" href="{name}.xhtml" media-type="application/xhtml+xml"/>')
        spine.append('<itemref idref="ix"/>')
        pages.append((name, m.l["index"], []))
    order = 0
    for slug, t, subs in pages:
        order += 1
        at, inner = order, []
        for i, s in subs:
            order += 1
            inner.append(f'<navPoint id="n{order}" playOrder="{order}"><navLabel><text>{esc(s)}</text></navLabel>'
                         f'<content src="{slug}.xhtml#{i}"/></navPoint>')
        points.append(f'<navPoint id="n{at}" playOrder="{at}"><navLabel><text>{esc(t)}</text></navLabel>'
                      f'<content src="{slug}.xhtml"/>{"".join(inner)}</navPoint>')
        sub = "".join(f'<li><a href="{slug}.xhtml#{i}">{esc(s)}</a></li>' for i, s in subs)
        toc.append(f'<li><a href="{slug}.xhtml">{esc(t)}</a>{f"<ol>{sub}</ol>" if sub else ""}</li>')
    first = chapters[0].slug
    (o / "nav.xhtml").write_text(xhtml(
        m, m.l["contents"], f'<nav epub:type="toc" id="toc"><h1>{esc(m.l["contents"])}</h1><ol>{"".join(toc)}</ol></nav>'
        f'<nav epub:type="landmarks" hidden="hidden"><ol><li><a epub:type="toc" href="nav.xhtml">'
        f'{esc(m.l["contents"])}</a></li><li><a epub:type="bodymatter" href="{first}.xhtml">'
        f"{esc(chapters[0].title)}</a></li></ol></nav>"), encoding="utf-8")
    uid = "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"{m.name}:{m.c['language']}"))
    (o / "toc.ncx").write_text(
        '<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
        f'<head><meta name="dtb:uid" content="{uid}"/></head><docTitle><text>{esc(title)}</text></docTitle>'
        f'<navMap>{"".join(points)}</navMap></ncx>', encoding="utf-8")
    items = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
             '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
             '<item id="css" href="style.css" media-type="text/css"/>',
             '<item id="cover-img" href="images/cover-page.png" media-type="image/png" properties="cover-image"/>']
    items += extra + [f'<item id="p{k}" href="{p}" media-type="{MEDIA[Path(p).suffix]}"/>' for k, p in enumerate(pics)]
    stamp = int(os.environ.get("SOURCE_DATE_EPOCH", datetime.datetime.now().timestamp()))
    when = datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    who = f'<dc:creator>{esc(m.c["author"])}</dc:creator>' if m.c["author"] else ""
    (o / "content.opf").write_text(
        '<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
        f'unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">{uid}</dc:identifier><dc:title>{esc(title)}</dc:title>{who}'
        f'<dc:language>{esc(m.c["language"])}</dc:language><meta property="dcterms:modified">{when}</meta>'
        f'<meta name="cover" content="cover-img"/></metadata><manifest>{"".join(items)}</manifest>'
        f'<spine toc="ncx">{"".join(spine)}</spine></package>', encoding="utf-8")
    for f in list(o.glob("*.xhtml")) + [o / "toc.ncx", o / "content.opf"]:
        ET.parse(f)
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", zipfile.ZIP_STORED)
        for p in sorted(box.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(box).as_posix(), zipfile.ZIP_DEFLATED)
    return f"{len(pages)} chapters, {len(pics)} pictures"


# --- website -----------------------------------------------------------------------------------------------------
def build_web(m, out, work, downloads, quick):
    shutil.rmtree(out, ignore_errors=True)
    (out / "images").mkdir(parents=True)
    for p in m.images.values():
        shutil.copyfile(Path(work) / p, out / p)
    for f in downloads:
        shutil.copyfile(f, out / f.name)
    nav, secs, last = [], [], None
    chapters = m.editions(quick)
    for c in chapters:
        prev, nxt = m.around(c, chapters)
        if c.tab != last:
            nav.append(("</ol>" if last else "") + ("" if c.tab == c.title else f'<p class="group">{esc(c.tab)}</p>') + "<ol>")
            last = c.tab
        subs = "".join(f'<li><a href="#{c.slug}--{i}">{esc(t)}</a></li>' for i, t in c.sections)
        nav.append(f'<li><a href="#{c.slug}">{esc(c.title)}</a>{f"<ol>{subs}</ol>" if subs else ""}</li>')
        body = m.render(c, "one", {x.slug for x in chapters}).replace("<img ", '<img loading="lazy" ')
        ends = (f'<a href="#{prev.slug}"><small>{esc(m.l["previous"])}</small>{esc(prev.title)}</a>' if prev
                else "<span></span>") + \
               (f'<a class="next" href="#{nxt.slug}"><small>{esc(m.l["next"])}</small>{esc(nxt.title)}</a>' if nxt else "")
        secs.append(f'<section id="{c.slug}" class="chap">{body}<nav class="ends">{ends}</nav></section>')
    nav.append("</ol>")
    if m.index:
        nav.append(f'<ol><li><a href="#index">{esc(m.l["index"])}</a></li></ol>')
        secs.append(f'<section id="index" class="chap"><h1>{esc(m.l["index"])}</h1><div class="ix-cols">' + m.index_html(
            lambda s, i: f"#{s}--{i}", lambda s, i: dict(m.by_slug[s].sections).get(i, m.by_slug[s].title))
            + "</div></section>")
    get = "".join(f'<a href="{esc(f.name)}" download>{esc(download_name(m, f))}</a>'
                  for f in downloads)
    c = m.c
    pic = m.images.get(c["theme"]["cover_image"])
    pic = f'<img class="hero" src="{pic}" alt=""/>' if pic else ""
    home = f'<a class="site" href="{esc(c["website"])}">{esc(re.sub(r"^https?://|/$", "", c["website"]))}</a>' \
        if c["website"] else ""
    (out / "index.html").write_text(f"""<!DOCTYPE html>
<html lang="{esc(c["language"])}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(c["title"])} – {esc(c["document"])}</title>
<meta name="description" content="{esc(full_title(m))}">
<style>{css("base.css", m)}{css("web.css", m)}</style>
</head>
<body class="web">
<div class="wrap">
<nav class="side" aria-label="{esc(m.l["contents"])}">
<a class="name" href="#top">{esc(c["title"])}</a>
<p class="ver">{esc(c["document"])}{" · " + esc(c["version"]) if c["version"] else ""}</p>
<button class="menu" type="button" aria-expanded="false">{esc(m.l["menu"])}</button>
<div class="list"><input type="search" placeholder="{esc(m.l["find"])}" aria-label="{esc(m.l["find"])}">
{"".join(nav)}<p class="none" hidden>{esc(m.l["none"])}</p></div>
</nav>
<main id="top">
<header><h1>{esc(c["title"])}</h1><p class="sub">{esc(c["subtitle"])}</p>
<p class="meta">{esc(m.edition_line())}</p><p class="notice">{esc(c["notice"])}</p>
<div class="get">{get}{home}</div>{pic}</header>
{"".join(secs)}
<p class="up"><a href="#top">{esc(m.l["top"])}</a></p>
</main>
</div>
<script>{(ASSETS / "web.js").read_text(encoding="utf-8")}</script>
</body>
</html>
""", encoding="utf-8")
    return "index.html with images/"


# --- Markdown for GitHub -----------------------------------------------------------------------------------------
ALERTS = {"note": "NOTE", "tip": "TIP", "important": "IMPORTANT", "caution": "CAUTION", "warning": "WARNING"}
BLOCKS = {"p", "ul", "ol", "table", "figure", "aside", "div", "section", "pre", "dl", "h1", "h2", "h3", "h4", "hr", "svg"}


class Markdown:
    """one chapter as GitHub Markdown, with working links and pictures"""
    def __init__(self, m, ch, present, anchors, folder):
        self.m, self.ch, self.present, self.anchors, self.folder = m, ch, present, anchors, folder

    def link(self, slug, anchor):
        name = self.anchors[slug].get(anchor, anchor) if anchor else ""
        page = "" if slug == self.ch.slug and name else f"{slug}.md"
        return page + (f"#{name}" if name else "")

    def text(self, t, cell):
        t = re.sub(r"\s+", " ", t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        t = re.sub(r"([\\`*_\[\]])", r"\\\1", t)
        return t.replace("|", "\\|") if cell else t

    def inline(self, el, cell=False):
        out = [self.text(el.text, cell)]
        for c in el:
            out += [self.span(c, cell), self.text(c.tail, cell)]
        return "".join(out)

    def span(self, c, cell):
        if c.tag == "br":
            return "<br>"
        if c.tag == "img":
            return f'![{self.text(c.get("alt"), cell)}]({self.m.images[c.get("src")]})'
        if c.tag == "code":
            t = re.sub(r"\s+", " ", "".join(c.itertext()))
            t = t.replace("|", "\\|") if cell else t
            return f"`` {t} ``" if "`" in t else f"`{t}`"
        t = self.inline(c, cell)
        if c.tag == "a":
            goal = self.m.target(self.ch, c.get("href"))
            if not goal:
                return f'[{t.strip()}]({c.get("href")})'
            slug, anchor = goal
            if not t.strip():
                t = self.text(self.m.by_slug[slug].names[anchor] if anchor else self.m.by_slug[slug].title, cell)
            return f"[{t.strip()}]({self.link(slug, anchor)})" if slug in self.present else t
        mark = "**" if c.tag in ("b", "strong", "dfn") else \
            "*" if c.tag in ("i", "em", "cite") or c.get("class") in ("path", "ui", "fig-no") else ""
        if mark and t.strip():
            return t[:len(t) - len(t.lstrip())] + mark + t.strip() + mark + t[len(t.rstrip()):]
        return f"<{c.tag}>{t}</{c.tag}>" if c.tag in ("kbd", "sub", "sup") else t

    def children(self, el, skip=()):
        """the blocks inside an element; loose text becomes a paragraph"""
        out, loose = [], [self.text(el.text, False)]

        def flush():
            t = "".join(loose).strip()
            if t:
                out.append(t)
            loose.clear()
        for c in el:
            if c in skip:
                continue
            if c.tag in BLOCKS:
                flush()
                out.append(self.block(c))
            else:
                loose.append(self.span(c, False))
            loose.append(self.text(c.tail, False))
        flush()
        return [b for b in out if b.strip()]

    def block(self, el):
        cls = el.get("class", "").split()
        mark = ""
        if el.get("id") and el.tag not in ("h1", "h2", "h3", "h4"):
            mark = f'<a id="{el.get("id")}"></a>\n\n'
        if re.fullmatch(r"h[1-4]", el.tag):
            return "#" * int(el.tag[1]) + " " + self.inline(el).strip()
        if el.tag == "hr":
            return "---"
        if el.tag == "pre":
            t = "".join(el.itertext()).strip("\n")
            fence = "````" if "```" in t else "```"
            return f"{mark}{fence}text\n{t}\n{fence}"
        if el.tag in ("ul", "ol"):
            rows = []
            for k, li in enumerate((c for c in el if c.tag == "li"), int(el.get("start", 1))):
                lead = f"{k}. " if el.tag == "ol" else "- "
                body = self.children(li)
                body = ("\n" if all(re.match(r"[-\d]", b) for b in body[1:]) else "\n\n").join(body)
                anchor = f'<a id="{li.get("id")}"></a>' if li.get("id") else ""
                rows.append(lead + anchor + body.replace("\n", "\n" + " " * len(lead)))
            return mark + re.sub(r"\n +\n", "\n\n", "\n".join(rows))
        if el.tag == "table":
            return mark + self.table(el)
        if el.tag == "dl":
            rows = []
            for c in el:
                t = self.inline(c).strip()
                anchor = f'<a id="{c.get("id")}"></a>' if c.get("id") else ""
                rows.append(f"{anchor}**{t}**<br>" if c.tag == "dt" else t + "\n")
            return "\n".join(rows).strip()
        if el.tag == "svg":
            name = f"images/{self.ch.slug}-drawing-{len(list((self.folder / 'images').glob(self.ch.slug + '-drawing-*'))) + 1}.svg"
            pic = copy.deepcopy(el)
            pic.set("xmlns", "http://www.w3.org/2000/svg")
            pic.tail = None
            (self.folder / name).write_text(ET.tostring(pic, encoding="unicode"), encoding="utf-8")
            return f'![{self.text(el.get("aria-label"), False)}]({name})'
        if el.tag == "figure":
            cap = el.find("figcaption")
            body = self.children(el, skip=(cap,) if cap is not None else ())
            return mark + "\n\n".join(body + ([self.inline(cap).strip()] if cap is not None else []))
        kind = next((ALERTS[c] for c in cls if c in ALERTS), None)
        if kind:
            head = el.find("p[@class='nt']")
            body = self.children(el, skip=(head,) if head is not None else ())
            if head is not None:
                body.insert(0, f"**{self.inline(head).strip()}**")
            return mark + f"> [!{kind}]\n" + "\n".join(("> " + x).rstrip() for x in "\n\n".join(body).split("\n"))
        if el.tag == "p":
            return mark + self.inline(el).strip()
        return mark + "\n\n".join(self.children(el))

    def table(self, el):
        rows = list(el.iter("tr"))
        if any(c.get("rowspan") or c.get("colspan") for r in rows for c in r):
            return self.html_table(rows)
        cells = [[self.cell(c) for c in r] for r in rows]
        head = cells.pop(0) if all(c.tag == "th" for c in rows[0]) else [""] * len(cells[0])
        line = lambda r: "| " + " | ".join(r) + " |"
        return "\n".join([line(head), line(["---"] * len(head))] + [line(r) for r in cells])

    def cell(self, c):
        anchor = f'<a id="{c.get("id")}"></a>' if c.get("id") else ""
        parts, loose = [], self.text(c.text, True)
        for x in c:
            if x.tag in ("p", "div", "figure"):
                parts += [loose, self.inline(x, True)]
                loose = ""
            elif x.tag in ("ul", "ol"):
                parts += [loose] + ["• " + self.inline(li, True).strip() for li in x]
                loose = ""
            else:
                loose += self.span(x, True)
            loose += self.text(x.tail, True)
        return anchor + "<br>".join(p.strip() for p in parts + [loose] if p.strip())

    def html_table(self, rows):
        """joined cells do not exist in Markdown tables: keep the table as HTML, which GitHub shows too"""
        out = ["<table>"]
        for r in rows:
            r = copy.deepcopy(r)
            for x in r.iter():
                if x.tag == "a":
                    goal = self.m.target(self.ch, x.get("href"))
                    if goal:
                        slug, anchor = goal
                        if not text_of(x):
                            x.text = self.m.by_slug[slug].names[anchor] if anchor else self.m.by_slug[slug].title
                        if slug in self.present:
                            x.set("href", self.link(slug, anchor))
                        else:
                            x.tag = "span"
                            del x.attrib["href"]
                elif x.tag == "img":
                    x.set("src", self.m.images[x.get("src")])
                x.attrib.pop("class", None)
            out.append(re.sub(r"\s*\n\s*", " ", ET.tostring(r, encoding="unicode", method="html").strip()))
        return "\n".join(out + ["</table>"])


def github_anchor(t, seen):
    """the anchor GitHub gives a heading"""
    a = re.sub(r"[^\w\- ]", "", t.strip().lower()).replace(" ", "-")
    n = seen.get(a, 0)
    seen[a] = n + 1
    return f"{a}-{n}" if n else a


def build_markdown(m, out, work, quick):
    shutil.rmtree(out, ignore_errors=True)
    (out / "images").mkdir(parents=True)
    chapters = m.editions(quick)
    if any(c.slug.lower() == "readme" for c in chapters):
        raise ManualError("a chapter cannot be called readme.html: README.md is the contents page")
    draw_cover(m, work, out / "images/cover-page.png", 840)
    used = {i.get("src") for c in chapters for i in c.root.iter("img")}
    for s in used:
        shutil.copyfile(Path(work) / m.images[s], out / m.images[s])
    anchors = {}
    for c in chapters:
        seen, anchors[c.slug] = {}, {}
        for el in c.root.iter():
            if el.tag in ("h1", "h2", "h3", "h4"):
                a = github_anchor(text_of(el), seen)
                if el.get("id"):
                    anchors[c.slug][el.get("id")] = a
    present = {c.slug for c in chapters}
    toc, last = [], None
    for c in chapters:
        prev, nxt = m.around(c, chapters)
        md = Markdown(m, c, present, anchors, out)
        blocks = md.children(c.root)
        if m.c["chapter_contents"] and len(c.sections) > 2:
            at = 2 if c.root.find("p[@class='lead']") is not None else 1
            blocks.insert(at, f"**{m.l['in_chapter']}**\n\n" + "\n".join(
                f"- [{md.text(t, False)}](#{anchors[c.slug][i]})" for i, t in c.sections))
        bar = " · ".join(x for x in (
            f"[‹ {md.text(prev.title, False)}]({prev.slug}.md)" if prev else "",
            f"[{m.l['contents']}](README.md)",
            f"[{md.text(nxt.title, False)} ›]({nxt.slug}.md)" if nxt else "") if x)
        (out / f"{c.slug}.md").write_text("\n\n".join([bar] + blocks + ["---", bar]) + "\n", encoding="utf-8")
        toc.append(f"- [**{md.text(c.title, False)}**]({c.slug}.md)")
        toc += [f"  - [{md.text(t, False)}]({c.slug}.md#{anchors[c.slug][i]})" for i, t in c.sections]
    c = m.c
    top = [f"# {c['title']}: {c['document'][:1].lower() + c['document'][1:]}" if c["language"].startswith("en")
           else f"# {c['title']}: {c['document']}", c["subtitle"], m.edition_line(), c["notice"],
           f'<img src="images/cover-page.png" width="280" alt="{esc(full_title(m))}">', f"## {m.l['contents']}", "\n".join(toc), c["readme_footer"]]
    (out / "README.md").write_text("\n\n".join(x for x in top if x) + "\n", encoding="utf-8")
    return f"README.md and {len(chapters)} linked chapters"


def download_name(m, f):
    if f.suffix == ".epub":
        return "EPUB"
    return "PDF (A5)" if f.stem == m.name else f"{m.quick.title} (PDF)"


# --- commands ----------------------------------------------------------------------------------------------------
def report(m):
    for w in dict.fromkeys(m.warnings):
        print("  note:", w)
    for e in m.errors:
        print("  ERROR:", e)
    return bool(m.errors)


def cmd_init(a):
    d = Path(a.dir).resolve()
    if (d / "manual.json").exists():
        raise ManualError(f"{d} already holds a manual: nothing changed")
    shutil.copytree(ASSETS / "starter", d, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".*"))
    p = d / "manual.json"
    s = json.loads(p.read_text(encoding="utf-8"))
    s["title"], s["language"] = a.title, a.language
    s["edition"] = datetime.date.today().strftime("%B %Y") if a.language.startswith("en") else str(datetime.date.today().year)
    p.write_text(json.dumps(s, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"new manual in {d}: edit manual.json and src/*.html, then run build")


def cmd_check(a):
    m = Manual(a.dir)
    bad = report(m)
    print(f"{len(m.chapters)} chapters, {m.links} internal links, {m.figures} numbered figures, "
          f"{len(m.index)} index terms: " + ("please fix the errors above" if bad else "ok"))
    return bad


def cmd_build(a):
    m = Manual(a.dir)
    formats = [f.strip().lower() for f in a.formats.split(",")] if a.formats else m.c["formats"]
    if not formats or set(formats) - set(FORMATS):
        raise ManualError(f"formats are {', '.join(FORMATS)}; got: {', '.join(formats) or 'none'}")
    if m.errors:
        report(m)
        return True
    out = m.dir / "build"
    out.mkdir(exist_ok=True)
    quick = "quickstart" in formats
    if quick and not m.quick:
        raise ManualError(f"no quick start guide yet: write src/{m.c['quick_start'] or 'quick-start.html'}")
    done, downloads = [], []
    with tempfile.TemporaryDirectory(prefix="manual-") as work:
        m.prepare_images(work)
        if "pdf" in formats:
            f = out / f"{m.name}.pdf"
            build_pdf(m, f, Path(work))
            done.append((f, check_pdf(m, f, len(m.tab_names()))))
            downloads.append(f)
        if quick and ("pdf" in formats or formats == ["quickstart"]):
            full = f if "pdf" in formats else Path(work) / "manual.pdf"
            if "pdf" not in formats:        # only for its page numbers
                build_pdf(m, full, Path(work))
            f = out / f"{slugify(m.c['title'] + ' ' + m.quick.title)}.pdf"
            done.append((f, build_quick(m, f, Path(work), pages_of(full))))
            downloads.append(f)
        if "epub" in formats:
            f = out / f"{m.name}.epub"
            done.append((f, build_epub(m, f, work, quick)))
            downloads.append(f)
        if "web" in formats:
            done.append((out / "web", build_web(m, out / "web", work, downloads, quick)))
        if "markdown" in formats:
            done.append((out / "markdown", build_markdown(m, out / "markdown", work, quick)))
    bad = report(m)
    for f, what in done:
        size = f"{f.stat().st_size / 1e6:.1f} MB, " if f.is_file() else ""
        print(f"built {f} ({size}{what})")
    return bad


def cmd_preview(a):
    import pypdfium2
    m = Manual(a.dir)
    pdf = m.dir / "build" / f"{m.name}.pdf"
    pdfs = sorted((m.dir / "build").glob("*.pdf"), key=lambda f: f != pdf)
    if not pdfs:
        raise ManualError("build the PDF first")
    out = m.dir / "build" / "preview"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for pdf in pdfs:
        doc = pypdfium2.PdfDocument(str(pdf))
        pages = [doc[i].render(scale=a.width / 419.53).to_pil().convert("RGB") for i in range(len(doc))]
        contact_sheets(pages, out, pdf.stem)


def contact_sheets(pages, out, name):
    from PIL import Image
    w, h, gap, cols = pages[0].width, pages[0].height, 12, 4
    for k in range(0, len(pages), 8):
        part = pages[k:k + 8]
        rows = -(-len(part) // cols)
        sheet = Image.new("RGB", (cols * (w + gap) + gap, rows * (h + gap) + gap), "#777777")
        for i, p in enumerate(part):
            sheet.paste(p, (gap + i % cols * (w + gap), gap + i // cols * (h + gap)))
        f = out / f"{name}-{k + 1:03d}-{k + len(part):03d}.png"
        sheet.save(f)
        print(f)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("dir")
    p.add_argument("--title", required=True)
    p.add_argument("--language", default="en")
    p.set_defaults(run=cmd_init)
    for name, run in (("check", cmd_check), ("build", cmd_build), ("preview", cmd_preview)):
        p = sub.add_parser(name)
        p.add_argument("dir")
        p.set_defaults(run=run)
        if name == "build":
            p.add_argument("--formats", help=",".join(FORMATS) + "; without it, the formats in manual.json")
        if name == "preview":
            p.add_argument("--width", type=int, default=460, help="page width in pixels")
    a = ap.parse_args()
    try:
        sys.exit(1 if a.run(a) else 0)
    except ManualError as e:
        sys.exit(f"ERROR: {e}")
    except ImportError as e:
        sys.exit(f"ERROR: {e}. Install the packages first:\n"
                 "  python3 -m venv .venv && .venv/bin/pip install weasyprint pillow pypdf pypdfium2\n"
                 "then run this script with .venv/bin/python")
    except OSError as e:
        if "pango" in str(e).lower() or "gobject" in str(e).lower():
            sys.exit(f"ERROR: {e}\nWeasyPrint needs the Pango library: 'brew install pango' (macOS) or "
                     "'apt install libpango-1.0-0 libpangoft2-1.0-0' (Debian, Ubuntu)")
        raise


if __name__ == "__main__":
    main()
