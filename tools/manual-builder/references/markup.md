# Building blocks and settings

- [Chapters](#chapters)
- [Links](#links)
- [Text blocks](#text-blocks)
- [Pictures](#pictures)
- [Quick start guide](#quick-start-guide)
- [manual.json](#manualjson)
- [Changing the design](#changing-the-design)

## Chapters

One file per chapter in `src/`: plain HTML without `<html>` or `<body>`, one `<h1>`, then `<h2>` sections and, rarely, `<h3>`.
It must be well-formed: close every tag (`<br/>`, `<img ... />`) and write `&` as `&amp;`. Entities such as `&nbsp;` work.

```html
<h1>Getting started</h1>
<p class="lead">One or two sentences: what this chapter gives the reader.</p>

<h2 id="charge" data-index="battery; charging">Charge the battery</h2>
```

Give a heading an `id` if anything links to it. Without one it gets an id from its text, which changes with the text.
`data-index` lists index terms, separated by `;`.

## Links

| Write | Result |
|---|---|
| `<a href="settings.html"></a>` | the chapter's title, linked |
| `<a href="settings.html#sleep"></a>` | the heading's title, linked |
| `<a href="introduction.html#fig-parts"></a>` | "Figure 1", linked |
| `<a href="#sleep">sleep time</a>` | your own words, same chapter |
| `<a href="https://example.com">example.com</a>` | an outside link; show the address, as paper cannot be clicked |

The same links work in every format. In the PDF, links to other chapters also show their page (not inside tables).
Any element can be a target, for example `<dt id="term-dial">` in the glossary or `<tr id="error-12">`.

## Text blocks

| For | Write |
|---|---|
| Steps to follow | `<ol class="steps"><li>...</li></ol>` |
| A button or key | `<kbd>Power</kbd>` |
| A menu path | `<span class="path">Settings › Display</span>` |
| Text on screen, a control's name | `<span class="ui">Save</span>` |
| Code, a file name to type | `<code>...</code>`, or `<pre>` for a block |
| Terms | `<dl><dt id="term-x">Term</dt><dd>Meaning</dd></dl>` |
| Pointers at the end | `<p class="seealso"><b>See also:</b> <a href="..."></a></p>` |
| Start on a new PDF page | `class="newpage"` on an `<h2>` |

Boxes, from friendly to serious (when to use which: `writing.md`):

```html
<aside class="tip">            <!-- tip, note, caution or warning -->
<p class="nt">Nothing on the screen?</p>
<p>Charge the battery first.</p>
</aside>
```

A table whose first row is all `<th>` repeats that row on every PDF page. `rowspan` and `colspan` work everywhere (Markdown
then keeps the table as HTML).

## Pictures

```html
<figure id="fig-parts" class="wide">
<img src="images/parts.svg" alt="The front, with screen, dial, power button and USB port numbered 1 to 4"/>
<figcaption>The parts at a glance.</figcaption>
</figure>
```

Figures with a caption are numbered by the builder: do not write the number yourself. PNG, JPEG, WebP, TIFF, GIF (first
frame) and SVG work. Originals stay untouched; the results get upright copies without metadata, at most 1500 px wide.

| Layout | Write |
|---|---|
| Full width / at most 60 mm | `<figure class="wide">` / `<figure class="small">` |
| Two side by side | `<div class="figs"><figure>..</figure><figure>..</figure></div>` |
| Picture beside steps | `<div class="beside"><figure>..</figure><ol class="steps">..</ol></div>` |
| Many small ones, three in a row | `<div class="gallery"><figure>..</figure> ...</div>` |

## Quick start guide

`src/quick-start.html` is a chapter of its own; do not list it under `chapters`. Each `<h2>` is one step and becomes a tab
of the short PDF. `data-tab="Charge"` on the `<h2>` gives a shorter label. Keep it to 2 to 4 pages: only the way to the
first result, a picture for each step, no options, and at the end a table "You want to / In the manual". Links to manual chapters
show the page in the manual, and lead to the online manual if `online_manual` is set.

## manual.json

| Setting | Standard | Meaning |
|---|---|---|
| `title`, `subtitle` | | product name; one short line about what it does |
| `document` | `User manual` | the kind of document, on the cover and in file names |
| `version`, `edition` | | version described; date of the edition, such as "May 2027" |
| `notice` | | one line on the cover, such as "For firmware 1.31" or "Unofficial guide" |
| `author`, `language` | , `en` | labels exist for `en` and `de`; other languages through `labels` |
| `formats` | `["pdf"]` | any of `pdf`, `epub`, `web`, `markdown`, `quickstart` |
| `chapters` | | in order: `{ "file": "settings.html", "tab": "Settings" }`; chapters with the same `tab` share it |
| `theme` | | `accent`, `ink` (tabs, table heads), `cover_background`: hex colours; `cover_image`; `font` |
| `tabs` | `true` | the vertical tab menu of the PDFs |
| `chapter_contents` | `true` | "In this chapter" links in chapters with three or more sections |
| `page_references` | `true` | page numbers beside links in the PDF |
| `index` | `true` | the A to Z index, if there are `data-index` terms |
| `quick_start` | `quick-start.html` | source of the quick start guide |
| `website` | | the product's site, linked from the web edition |
| `online_manual` | | address of the published web edition, for links in the quick start guide |
| `readme_footer` | | last line of the Markdown README |
| `file_name` | from the title | base name of the PDF and EPUB |
| `labels` | | own words for the builder's texts: `contents`, `in_chapter`, `figure`, `page`, `index`, `previous`, `next`, `find`, `menu`, `download`, `version`, `top`, `none`, `quick_start`, `in_manual` |

Accent and text colours are adjusted where needed so that text stays readable. Tab labels: one word, up to about 12 letters.

## Changing the design

Colours, font and cover picture belong in `theme`. For more, the styles are in the skill's `assets/`: `base.css` (all),
`print.css`, `epub.css`, `web.css`. For a one-off manual, copy the skill's `scripts/` and `assets/` into the project (keep
them side by side) and change the copy.
