---
name: manual-builder
description: Write and build user manuals, handbooks, guides and quick start guides for any product, app, device, service or project. Makes a designed A5 PDF by default, with a clickable vertical tab menu, linked contents, step lists, illustrations and an index, and from the same source also an EPUB, a website, Markdown for GitHub and a short quick start guide. Use this skill whenever the user wants a manual, user guide, handbook, instruction booklet, operating instructions, quick start guide or user documentation, wants to turn a README, notes or an app into something people can read and follow, or wants to update, restyle or add a format to a manual made with it, even if they only say "write instructions for this" or "document this for users". Not for API references, code comments, reports, slides or a short how-to answered in chat.
---

# Manual builder

One source, up to five results: an A5 PDF, an EPUB, a website, Markdown for GitHub and a quick start guide. You write
short HTML chapters and prepare the pictures; `scripts/build_manual.py` does the layout, numbering, links and checks.

People open a manual to solve something, often in a hurry and on a small screen. That is why this skill cares most about
three things: finding the right page fast (links and tabs), seeing what is meant (pictures), and trusting what it says
(facts checked against the real product).

## 1. Ask before you build

Look at the project first, for a minute or two, so that the questions are informed. Then ask once, in one round, with the
question tool if there is one:

1. **Which formats?** (several can be chosen) A5 PDF (recommended) · EPUB for e-readers · Website · Markdown for GitHub
2. **Also a quick start guide?** Yes, 2 to 4 pages beside the manual · No, only the manual · Only the quick start guide
3. **Who is it for?** Offer two or three readers that fit the project, such as first-time users or administrators.
4. **Anything you could not find out**, such as the look (offer the project's own colours first), the language, or where
   pictures should come from.

Leave out what the user has already answered. If nobody can answer (an automated run), build the A5 PDF, choose sensibly
and say what you chose. An EPUB has no fixed pages: its text flows to fit the reader's screen, and its cover has A5
proportions. Mention this if the user expects A5 pages in the EPUB.

## 2. Collect the facts

Read the README, the interface texts, the settings and their default values, the release notes, any older manual. Run the
product if you can, and follow each procedure yourself. Copy names of buttons and menus exactly as the product shows them:
a reader who searches the screen for a word that is not there is lost.

Never fill a gap with a guess. A wrong battery time or a wrong menu path costs the reader's trust in the rest. Put `TODO`
in the text and list the open points for the user at the end; the builder reports every `TODO` that is left.

## 3. Plan the chapters

Settle the outline before writing. This order suits most products; drop what does not apply:

| Tab | Chapter | Answers |
|---|---|---|
| Start | Introduction | What is it, what are its parts, how is this manual read? |
| Safety | Before you start | What must I know first? Only for real risks to people, data or the device. |
| Set up | Getting started | How do I get to the first result? |
| Use | one chapter per area of use | How do I do this task? |
| Settings | Settings | What can I change, and what is the standard value? |
| Help | Troubleshooting | I see this: what now? |
| Reference | Technical data, glossary | Exact values and terms. |

Six to nine tabs read best, 12 is the limit; related chapters can share one. Name chapter files by their subject
(`getting-started.html`, not `ch03.html`): links then survive when chapters move.

Before writing, read `references/writing.md` for tone, names, titles and warnings.

## 4. Set up and write

```bash
python3 <skill>/scripts/build_manual.py init docs/manual --title "Product name" --language en
```

This makes a small working manual to write over: `manual.json` (settings), `src/` (chapters), `images/`. Put it where the
project keeps its documentation. Read `references/markup.md` for the building blocks and all settings.

**Link generously.** Readers jump, they do not read from front to back:

- Link every mention of something that is explained elsewhere, at the first mention in a section.
- An empty link writes itself: `<a href="getting-started.html#charge"></a>` becomes the heading's title, or "Figure 3" for
  a figure. The names stay right when headings change.
- End a section with "See also" or "Next" where a reader would naturally go on.
- In troubleshooting tables, link each problem to its solution.
- Add `data-index="battery; charging"` to headings, using the words readers would look up, for the index.

The builder adds the rest: the tab menu, contents, "In this chapter" lists, previous and next links, page numbers beside
links in the PDF, bookmarks, topic search on the website. It stops at any link that leads nowhere.

## 5. Illustrate

Aim for a picture in every chapter and at least one on every second or third page; the builder names chapters without
one. A picture earns its place when it shows where something is, what a screen looks like, what happens in which order or
how a result differs. Decoration does not help anyone.

Read `references/pictures.md` before making them. In short: real screenshots and photos for what exists, marked with
numbers by `scripts/annotate_image.py`; simple SVG drawings for parts, sequences and decisions (four to start from are in
`images/` of the new manual). A drawing of a real product must match it: check it against a photo. Give each picture alt
text and a caption that says what to notice. Also make a cover picture.

## 6. Build and look

Packages are needed once (the environment can live anywhere outside the published files):

```bash
python3 -m venv .venv && .venv/bin/pip install weasyprint pillow pypdf pypdfium2
.venv/bin/python <skill>/scripts/build_manual.py build docs/manual --formats pdf,quickstart
.venv/bin/python <skill>/scripts/build_manual.py preview docs/manual
```

Formats are `pdf`, `epub`, `web`, `markdown` and `quickstart`. Save the user's choice as `"formats"` in `manual.json`.
`quickstart` alone gives only the short guide; beside other formats it also becomes their first chapter. If a package or
the Pango library is missing, the script says what to install. If pip reports a certificate error inside a sandbox, add
`--use-deprecated=legacy-certs`.

`preview` draws all pages on contact sheets in `build/preview/`. Look at every sheet; the builder cannot see these:

- a heading, a table or a few lines stranded on a nearly empty page: reorder, shorten, or let a picture move
- text in pictures too small to read at A5, or a screenshot that needs cropping
- tables with squeezed columns: three columns are comfortable at A5, four are the most
- cover: title fits, picture and colours work together

For the website, open `build/web/index.html` in a browser, narrow and wide. For Markdown, read one page as GitHub shows
it. If `epubcheck` is installed, run it on the EPUB. Fix, rebuild and look again until nothing is left to improve.

## 7. Hand over

Tell the user, briefly: where the files are, how many pages, what is still open (each `TODO`, anything you could not
verify), and how to change and rebuild it. Offer the formats they did not choose in one line. Do not publish, push or upload
unless asked. When Markdown goes into a repository, follow the user's own rules for READMEs, for example with
`"readme_footer"` in `manual.json`.

## Updating a manual

Change `src/`, never the results in `build/`. Raise `version` and `edition`, look for other places that mention what
changed (search `src/` for the old name), rebuild all saved formats and look at the changed pages. Older `manual.json`
files keep working: settings they lack get their standard value.
