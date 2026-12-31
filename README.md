# KPx: mods and film simulations for the Pentax KP

Film looks on the Pentax KP's own Custom Image presets, loaded from the SD card into the camera's memory.
The firmware is **not flashed or modified**. Firmware **1.31 only**.

See all available film looks [here](https://t6n55-bot.github.io/KPx/manual/#ch15)!

**Version history:** [what changed in each version](VERSION-HISTORY.md).

![A house behind a flowering oleander with the Fuji F125 / Kodak 2395 look](images/looks/film-04.jpg)

Fuji F125 / Kodak 2395, in the `film` set with 3D LUTs on.

**Easiest way to install: the KPx web page,** [t6n55-bot.github.io/KPx](https://t6n55-bot.github.io/KPx/). It gives you one zip
for the card. Every file you drop on it is optional and adds looks: the KP firmware 1.31 zip adds the film
and modern looks; with it, the KF firmware 1.33 zip adds the special looks and Photoshop's 3DLUTs folder adds the
3D LUTs. With no files you get the launcher and the camera's own looks. It runs in the browser; your files are not
uploaded.

Or take the card files (`web/kp-card.zip`) and [build the looks](#build-the-looks-from-your-own-files) with one
command. The download contains code only.

**Manual:** [read it online](https://t6n55-bot.github.io/KPx/manual/), or as [PDF](manual/KPx-Manual.pdf) and
[EPUB](manual/KPx-Manual.epub): install, the launcher, every look and mod.

| | |
|---|---|
| ![The looks tab, mixed theme](images/launcher-looks-mixed.png) | ![The settings tab, mixed theme](images/launcher-settings-mixed.png) |
| ![The mods tab, mixed theme](images/launcher-mods-mixed.png) | ![The end of the modern look set, midnight theme](images/launcher-looks-modern-midnight.png) |

The launcher's screens, rendered from its own code: looks, settings and mods in the mixed theme, and the end of the
modern look set in midnight.

**Try the launcher** in your browser: [t6n55-bot.github.io/KPx/launcher](https://t6n55-bot.github.io/KPx/launcher/),
the same menu program as on the camera, with every tab, entry and theme.

## Read before you use it

- **Experimental, partly tested on real KP.** Hangs that need the battery pulled have
  become very rare, if they still happen at all;
  should the camera hang, take out the battery and reinsert it. Use at your own risk; no warranty.
- **Firmware 1.31 only, and KPx checks it.** At every start the loader first reads the version the firmware
  reports ("PENTAX KP Version 1.31"). On any other version, or on another camera, it stops before it does
  anything: nothing is loaded and the camera starts stock. If the KPx menu does not open, check the version in
  the camera's set-up menu (the wrench tab).
- **What a power cycle undoes:** everything the card loads (launcher, film looks, 3D LUT code) lives in RAM.
  Switch off, take the card out, and the camera runs stock code again.
- **What it does not undo:**
  - The one-time unlock turns on the camera's script mode and debug mode. The camera **saves these two settings
    in its internal memory** until you switch them off again (see below). A red "DebugMode" label shows meanwhile.
  - With debug mode on, the menu has a factory **TEST MODE** tab. Do not open its test or adjustment screens.
  - Camera settings you change stay changed, as usual.
  - Files written to the card stay, and a look is baked into the JPEGs you take with it.
  - With **Look in EXIF** on (the start; settings tab), each JPEG also names its film, strength and set in the Artist
    field, or in Copyright if Artist holds your name. Switch it off if you do not want that in your files. With film
    grain on, the grain code follows (ws, wl, ss, sl: weak or strong, small or large); long film names are
    shortened to fit. A print paper that is not the film's default is named after the film (*Portra 400/Crystal*).
- While the card's agent runs, plugging in USB switches the camera to a mode in which the connected computer can
  read and write the camera's memory. Do not connect it to a computer you do not trust.
- Charge the battery. Any SD card will do, with about 16 MB free on cards up to 32 GB, about 40 MB on larger ones; your photos can stay on it.

## Install

`2-install/` holds film looks only if you built this zip on the KPx web page with the KP firmware zip dropped on
it. Otherwise it holds the launcher and the camera's own looks; to add film looks, see step 3.
Copy the **contents** of a folder to the root of the card.

1. **Unlock, once per camera** (`1-unlock/`). This switches on the camera's own script mode, so that it can
   start KPx from the card. Check first that the camera has firmware 1.31 (set-up menu, the wrench tab).
   1. Put a card in your computer and copy the two files inside `1-unlock/` (`00078380.581` and
      `DEVELOP.MOD`) to the top level of the card, not into a folder.
   2. With the camera switched off, take the battery out.
   3. Put the card in and leave the card door **open**.
   4. Turn the power switch to ON. Nothing happens yet: there is no battery.
   5. Put the battery in. The camera starts, reads the card and **switches itself off**.
   6. Turn the switch to OFF and close the card door. Done.

   Next time you switch on, a red **DebugMode** label on the screen shows it worked. If the camera did not switch
   itself off, check that both files are at the top level of the card and that the door was open, then try again.
   The unlock stays until you switch it off (below).
2. **Install** (`2-install/`). Put the card back in your computer and delete the two unlock files,
   `DEVELOP.MOD` and `00078380.581` (left on the card, they run the unlock again at every start). Then copy
   everything inside `2-install/` (the folders `KPHB` and `script`) to the top level of the card. Photos in `DCIM`
   can stay. In the camera's own menu keep **Shadow Correction** on (D-Range Settings): the looks only
   reach the JPEG with it.
3. **Film looks (optional).** Easiest way to install: drop the KP firmware zip on the web page and copy the `2-install/` of
   the zip it gives you. Or, with the KPx source, run in its folder
   (only Python 3 is needed):

       python3 tools/build_looks.py --kp fwdc232b.bin --sigma sigma-dp2m-cfw --out /Volumes/CARD

   - `--kp`: the KP 1.31 firmware update file, from Ricoh's download page.
   - `--sigma`: a clone of https://github.com/shaunsingh/sigma-dp2m-cfw (the film data).
   - optional `--kf fwdc245b.bin`: the Pentax KF 1.33 update file, for the special looks.
   - optional `--luts "/Applications/Adobe Photoshop 2027"`: your Photoshop folder or its `Presets/3DLUTs` folder,
     for the 3D LUTs.
   - With a C compiler (`clang` or `gcc`) installed, the Photoshop LUTs take less time per shot in the camera.
   - With Rust (1.88 or newer) installed, three more `modern` looks are built (the web page leaves them stock).
4. Insert the card, close the door, switch on as usual: the red DebugMode label shows, KPx runs in the
   background and applies the looks. Hold **AF mode + +/-** for the KPx menu; a half-press closes it. Pick a Custom
   Image preset, in the camera's menu or with OK on it in the KPx looks tab, which lists which look sits on which
   preset. RAW files stay untouched.

   **Back to stock.** KPx starts from the card at every power-on (the looks and any mods you switched on), not
   only when you press AF mode + +/-. Nothing of it is stored in the camera. For now: switch off and take the card
   out, or use another card. To keep using this card without KPx: delete its `KPHB` and `script` folders. For
   good: also switch the unlock off (below), then the red label is gone too ([Uninstall](#uninstall)).

**Switching the unlock off again:** see [Uninstall](#uninstall) below.

## Uninstall

KPx itself is never stored in the camera: it is loaded from the card at each start and is gone when the camera
is off. The one thing the camera keeps is the unlock (script mode and debug mode). To remove KPx completely:

1. **Switch the unlock off.** MENU, turn the front dial to the **TEST MODE** tab, choose **DEBUG MODE DISABLE**
   (only that line), select *Disable Debug Mode* and press OK. Or copy the contents of `uninstall/` to the top
   level of an empty card and start the camera once with it, the same way as the unlock (battery out, card in,
   door open, switch ON, battery in; the camera switches itself off).
2. **Check it.** Switch off and on: the red DebugMode label is gone, the TEST MODE tab is gone, and AF mode + +/-
   does nothing. From now on the camera ignores KPx on a card.
3. **Clean the card.** Delete the `KPHB` and `script` folders (and `DEVELOP.MOD` and `00078380.581`, if still
   there), or format the card in the camera. Your photos in `DCIM` can stay.

Nothing else needs undoing: the looks, the launcher and the mods only ever changed the camera's working memory,
which starts fresh at every power-on. Photos you took keep their look. Camera settings stay as they are, as with any
setting you change: the Custom Image you picked, and what the apps *AF point H/V* (AF point, AF area) and *User box*
(a loaded settings bank) set. *Fx while pressed* puts its setting back when you let go. Check those in the camera's
menu if you used them.

## The launcher (KPx)

The launcher is called **KPx**. Hold **AF mode + +/-** to open it; settings › hotkey can change it to GREEN with AF/AE-L, Fx1, Fx2, Fx3 (+/-) or MENU (in Hyper P and M, GREEN resets the exposure). It opens where you left it, the first time with the tab bar selected: **LEFT/RIGHT**
change the tab, DOWN goes to the entries. UP and DOWN go round: from the last entry on to the tab bar, and UP from the
tab bar to the last entry. On an entry, LEFT/RIGHT change the value; OK is for what has a check box (LEFT is off and RIGHT is on there) and for what opens or runs. The front wheel does the same
as UP/DOWN, the rear wheel the same as LEFT/RIGHT. **MENU** or a **half-press of the shutter** closes the launcher. Every change is saved on
the card at once. The bottom third of the screen explains the selected entry. The tabs:

- **looks**: look set, strength, print paper (for the colour negative of the Custom Image in use: *default* or one of seven
  other papers); below them the look of each Custom Image preset with a description. OK
  on a preset selects that Custom Image; the camera switches when the launcher closes; a * in the theme's accent colour marks a
  look that needs 3D LUTs on, a * in the colour of the name a look with an optional 3D LUT. LEFT/RIGHT on a
  preset set its film grain (off, weak or strong, small or large; JPEGs only).
- **settings**: the custom look set (below), LUT quality (*balanced* or *precise*, below), 3D LUTs and Look in EXIF; under
  *camera* mods at boot, the DebugMode label and USB; under *menu* auto launch (opens the menu by itself after power-on; off by
  default), auto close (after 10 s, 30 s, 1 min or 5 min without a button, or never; 1 min by default), the hotkey (AF mode + +/-, or GREEN with AF/AE-L, Fx1, Fx2, Fx3 or MENU) and the theme; at the end the board and a key
  tester.
- **mods**: apps and camera mods by topic (live view, focus & AF, astro, movie, image, tools). OK starts or stops an
  app; entries tagged *restart* are camera mods, applied at the next start. What drives the focus motor, the stabiliser or the movie
  encoder (Fine focus, Focus stack, Star AF, Astrotracer T3, MJPEG video, the AF speed, focus limit, bitrate and
  AstroTracer mods) is untested on a camera: a red *Untested! Proceed with caution!* box asks first (cancel / ok).

A **crash** tab shows only after an error.

Menu themes (settings tab): electric mint, baby pink, plasma blue, signal yellow, midnight and mixed (looks
blue, settings yellow, mods mint, crash pink). Each card you build gets the web page's theme, picked at random: mint,
pink, blue or mixed.

**Apps** (mods tab, from [sinu0/pentax-kp-fw](https://github.com/sinu0/pentax-kp-fw)): Histogram, Tone curve
and Subject tracker for live view; Focus stack, Fine focus and AF point H/V; Star full width half max, Star AF, Astrotracer T3 and
Astro process; MJPEG video (up to 3K, slow motion); Grad ND; Fx while pressed, User box and Doom; on the settings
tab, USB (stock or debug at the next start; OK connects now). Doom's files are not included: put your own build as `KPHB/APPS/DOOM.KPH` and the shareware
`DOOM1.WAD` as `KPHB/DOOM1.WAD` on the card (manual, *More Apps & Tools*). Apps tagged *on/off* are overlays: OK starts and stops them, one at a time, and they show in live view.
Apps tagged *run* take the screen until you leave them. Most are tested in the emulator, not all on a camera; Focus
stack, Fine focus, Star AF and Astrotracer T3 drive the focus motor or the stabiliser.

**Camera mods (tagged *restart*)** are applied by `KPHB/PATCHER.KPH` at power-on, in the camera's memory only. They
start **off** (settings, "Mods at boot"). Most are not yet tried on a camera, and several drive the AF, focus or
stabiliser motors: switch on one at a time, restart, and check. A power cycle without the card is always stock.

## Build the looks from your own files

No manufacturer's firmware is provided by this repository. One script builds every set on your computer (a few
seconds, with `--luts` up to a few minutes; only Python 3 is needed):

```
python3 tools/build_looks.py --kp fwdc232b.bin --sigma ../sigma-dp2m-cfw --out /Volumes/CARD \
    --kf fwdc245b.bin --luts "/Applications/Adobe Photoshop 2027"
```

| Option | What you supply | What it gives |
|---|---|---|
| `--kp` (needed) | Pentax KP firmware 1.31 update file, from Ricoh | the camera's own looks, the base of every set |
| `--sigma` (needed) | a clone of [shaunsingh/sigma-dp2m-cfw](https://github.com/shaunsingh/sigma-dp2m-cfw) (tested with `e15757f` and `9ae4b6e`) | `film`, `films 2`, and most of `modern` |
| `--kf` | Pentax KF firmware 1.33 update file, from Ricoh | the special looks |
| `--luts` | your Photoshop folder, or its `Presets/3DLUTs` folder | the `luts` set: ten film LUTs; and the LUTs on Natural, Vibrant and Cross Processing of `film` |
| a C compiler installed | `clang` or `gcc` | the short time per shot with the Photoshop LUTs too (LUT quality, below); without it they take longer in the camera |
| Rust 1.88+ installed | `cargo` | three more presets of `modern` (Natural, Bright, Flat); without it they stay stock |

Whether your licence allows converting Photoshop's LUTs for your own camera is for you to check.

## The film simulations

The manual shows [all looks at a glance](https://t6n55-bot.github.io/KPx/manual/#ch15).

The set `film`, in the order of the camera's Custom Image menu:

| Custom Image | Film / paper |
|---|---|
| Bright | Kodak Gold 200 / Ektacolor Edge |
| Natural | stock (with `--luts`: Kodak 5218 / 2383, LUT only) |
| Portrait | Kodak Portra 400 / Portra Endura |
| Landscape | Fuji Velvia 100 |
| Vibrant | stock (with `--luts`: Fuji F125 / Kodak 2395, LUT only) |
| Radiant | Kodak Ektar 100 / Supra Endura |
| Muted | Fuji Pro 400H / Crystal Archive |
| Flat | Fuji Provia 100F |
| Bleach Bypass | Kodak Vision3 500T / 2383 print |
| Reversal Film | Kodak Kodachrome 64 |
| Monochrome | Kodak Tri-X 400 (D-76) on grade 3 paper |
| Cross Processing | stock (with `--luts`: Fuji ETERNA 250D / Kodak 2395, LUT only, on top of the camera's cross effect) |

*LUT only*: needs 3D LUTs on. On Cross Processing the camera still does its own cross processing first, and the LUT goes on top
of that: the result is a mix of both, not the plain film look, and each shot can differ.

The others, except Monochrome, have an optional 3D LUT. The same goes for `films 2`, a set of twelve more films:

| Custom Image | Film / paper |
|---|---|
| Bright | Kodak UltraMax 400 / Ektacolor Edge |
| Natural | Kodak Vision3 250D / 2383 print |
| Portrait | Kodak Portra 160 / Portra Endura |
| Landscape | Fuji Superia X-TRA 400 / Crystal Archive |
| Vibrant | Kodak Ektachrome 100 |
| Radiant | Kodak Verita 200D / Endura Premier |
| Muted | Fuji C200 / Crystal Archive |
| Flat | Kodak Portra 800 / Portra Endura |
| Bleach Bypass | Kodak Vision3 200T / 2383 print |
| Reversal Film | Kodak Vision3 50D / 2393 print |
| Monochrome | Kodak Double-X 5222 on grade 2 paper |
| Cross Processing | Kodak Ektachrome 100, cross-processed: its colours on the camera's own cross curves, not measured from cross-processed film; each shot can differ |

Each look has two layers.

**Without 3D LUT** (settings tab, entry **3D LUTs** off): the camera's own image processing does the look, an
approximation of the film. **Shooting is as fast as with the camera's original Custom Images.** The same goes for every look that has
no 3D LUT, whatever the setting.
Only film grain, if you switch it on, takes extra time (about 1 s per shot).

**With 3D LUT** (entry **3D LUTs** on, the default): a small correction table is applied to each still before the JPEG is written, for a
closer match. It does not affect live view.

**LUT quality** (settings tab) sets how exactly the LUT's colours are kept, and how long you wait. It works from the next shot, and only with 3D LUTs on and a look that has a 3D LUT:

| Value | Extra time per shot | Colours |
|---|---|---|
| balanced (the start) | about 0.6 s, with film grain about 1.6 s | very close to the LUT: pale colours, the most common in photos, about 1 level of 255 off on average, strong colours more |
| precise | about 3 s | exact |

*balanced* lets the camera's image unit do the work; each LUT needs an `.IIP` file for that. The web page and `build_looks.py` put these files
on the card. A LUT without one (a card with looks built before 1.10, a Photoshop LUT built without a C compiler) gets the slower
colour table of 1.00: about 1.2 s, with film grain about 2.5 s. For the short times on an older card, build the looks again. The times were measured on one KP.
*precise* is exact to the card's `.LUT` file, which is itself a coarser copy of the original LUT. The `.IIP` files of Photoshop's LUTs are made from
Photoshop's own files. Two strong ones therefore look different in the two qualities, and *balanced* is closer to Photoshop: NightFromDay (clearly) and
Fuji F125 / Kodak 2393 (a little).

Monochrome is tone only and has no LUT. The camera's Filter Effect still sets which colours print dark.

### Your own `.cube` LUTs

`python3 tools/kplut.py fit your.cube P00.LUT` converts a LUT for preset 0 (Natural); put it in `KPHB/FILMS/`.
Then `python3 tools/kpunit.py card /Volumes/CARD/KPHB` (needs a C compiler) adds its `.IIP` file, for the short time with LUT quality *balanced*.
Only share LUTs whose licence allows it.

## Look sets and strength

Looks tab, entry 1 **Look set**, entry 2 **Strength** (LEFT/RIGHT). When you close the launcher, it loads the Custom Image in use again
(it switches to another preset and back, a few seconds), so the new look is there at once. Strength
blends from the camera's own look (0 %) to the full set (100 %). The camera starts with `film` at 100 %. Only the sets
you built are offered. The name in brackets is the one the launcher shows.

- **Pentax** (`pentax`): the camera's own looks.
- **Film** (`film`): the first table above.
- **Films 2** (`films 2`): the second table above, twelve more films.
- **Modern** (`modern`): punchier, less retro looks (table below). Nine of the twelve take their colours from the
  [Sigma Merrill Custom Firmware](https://github.com/shaunsingh/sigma-dp2m-cfw), marked *Sigma Merrill* in the table.
- **Special looks** (`pntx special`): the six looks of the Pentax KF (table below).
- **3D LUTs** (`luts`): ten film LUTs from Photoshop's 3DLUTs folder on a neutral base, built from your own copy. The one on
  Cross Processing (Fuji ETERNA 250D / Kodak 2395) has no neutral base: it goes on top of the camera's own cross effect.
- **Custom** (`custom`): your own choice from all of these, preset by preset (below). It starts with the looks of `film`.

| Custom Image | Modern | Special looks |
|---|---|---|
| Bright | Warm Gold (3D LUT), *Sigma Merrill* | Gold |
| Natural | Rich (3D LUT), *Sigma Merrill* | stock |
| Portrait | Soft Punch | stock |
| Landscape | Forest Green, *Sigma Merrill* | Katen, summer sky |
| Vibrant | Sunset Red, *Sigma Merrill* | stock |
| Radiant | Teal & Orange, *Sigma Merrill* | Harubeni, spring |
| Muted | Clean Punch | Fuyuno, winter |
| Flat | 709 Look, *Sigma Merrill* | Satobi |
| Bleach Bypass | Cinema, *Sigma Merrill* | stock |
| Reversal Film | FOV Classic Yellow, *Sigma Merrill* | Kyushu, autumn |
| Monochrome | black and white, grade 4 punch | stock |
| Cross Processing | Sunset Red colours, the camera's cross curves, *Sigma Merrill* | stock |

**Your own look set.** *settings › custom look set* lists the twelve Custom Image presets. LEFT/RIGHT step through the looks a preset
can have. OK sets the preset to *stock*; OK on a stock preset opens the whole list, sorted by set. A look that another preset already
has is dimmed, and its text says which one. The look set `custom` then shows your choice, with the strength, print paper and
grain of the looks tab. A colour preset can have any colour look on the card; Monochrome only the black-and-white ones, and Cross
Processing only those made for it. A look made for another preset is fitted to the new one's tone curve. The choice is kept in
`KPHB/CUSTOM.CFG`. Looks built before this was added offer
only the looks made for the same preset: build them again.

**Film grain.** On a preset's row in the looks tab, LEFT/RIGHT set its grain: off, weak or strong, small or large.
Each preset keeps its own (`KPHB/GRAIN.CFG`), on JPEGs only. Together with the camera's own sliders (INFO in the
Custom Image menu: saturation, hue, key, contrast, sharpness) this makes a recipe per preset.

**Print paper.** *looks › print paper* prints the colour negative of the Custom Image in use on another paper: Endura Premier,
Ektacolor Edge, Supra Endura, Portra Endura, Crystal Archive, Kodak 2383, Kodak 2393 or Ultra Endura. The colour negatives
are Bright, Portrait, Muted, Bleach Bypass and Radiant in `film`; in `films 2` all but Vibrant, Monochrome and Cross
Processing. *default* is the paper in the tables above. The looks change when the launcher closes. Each set and preset keeps its own (`KPHB/PAPER.CFG`, `PAPER2.CFG`). Looks built before this
was added have no papers: build them again. `launcher/paper-check.mjs` compares every choice with looks built on that
paper directly.

## Where the looks come from

- The colour films and their 3D LUTs come from the film pack of the
  [Sigma Merrill Custom Firmware](https://github.com/shaunsingh/sigma-dp2m-cfw), MIT License, Copyright (c) 2026
  Shaurya Singh. The LUT solver, lattice and file format are that project's work too. It credits [spektrafilm](https://github.com/andreavolpato/spektrafilm) for early film and
  paper profiles.
- Nine of the twelve modern looks take their colours from the Sigma Merrill Custom Firmware too: Warm Gold, Rich, Forest Green, Sunset Red (also on Cross Processing),
  Teal & Orange, 709 Look, Cinema and FOV Classic Yellow. They are fitted to the KP here, with some contrast and saturation added.
  Soft Punch and Clean Punch are simple contrast and saturation adjustments.
- The special looks are read from the KF firmware file you supply.
- The black-and-white looks are approximations calculated for this project: a simulated negative on a simulated print. Tri-X uses values from Kodak's datasheet; the Double-X curve
  is fitted to [Kodak's datasheet](https://www.kodak.com/content/products-brochures/Film/DOUBLEX-Technical-Data-EN.pdf), the grade 2 paper is not from the datasheet.
- Film, paper, camera and software names are trademarks of their owners. They only say what a look imitates or which file you supply. The looks are
  independent approximations, not products of these makers.

The launcher and the loader are from [sinu0/pentax-kp-fw](https://github.com/sinu0/pentax-kp-fw) (GPL-2.0), with
the film and menu additions.

## Still open

- A comparison of each look with its film on the same scenes.

## Tools

| Path | What it is |
|------|-----------|
| `tools/build_looks.py` | Builds every look set from your own files (above). |
| `tools/kplut.py` | `.cube` → KP 3D LUT. |
| `tools/kpunit.py` | The LUTs' files for the camera's image unit (`agent-fast/README.md`); `build_looks.py` and the web page use it. `film-units.zip` has the ready files of the film looks and papers. |
| `agent-fast/` | The faster 3D LUT and grain code of the card's `AGENT.KPH`, and its check. |
| `card-src/` | Source of the other programs on the card: loader, agent, patcher and apps (GPL-2.0). |
| `launcher/` | The launcher preview page; `launcher/build.py` copies the launcher's WebAssembly build and the card files it starts with. |
| `launcher/src/` | Source of the launcher menu (`menu.c`, GPL-2.0) and of its preview build. |
| `tools/manual-builder/` | A general skill for coding agents that writes and builds manuals: A5 PDF, EPUB, website, Markdown and quick start guide. Not needed for KPx; the KPx manual has its own `manual/build.py`. |
| other `tools/*.py` | Modules used by `build_looks.py` and the web page. |

**Menu text editor:** open `launcher/editor.html` (no server needed) to change the texts, order, sizes, italics and colour themes of the
launcher menu in fields beside a preview. It changes nothing on the camera: `change list` gives the changes for the
launcher's source, `APPS.INI` the file for the card (apps only). After a new `menu.wasm`, bring the addresses in
`launcher/editor-data.mjs` up to date and run it; `node launcher/editor-check.mjs` compares the preview with the
real launcher pixel by pixel.

Its **menu.c** button writes these changes into the launcher's own source (`launcher/src/menu.c` and `kpx_theme.h`, and
`APPS.INI` for the apps). Put the files in their places and run `python3 launcher/src/build.py` (needs LLVM's clang and
lld); copy the `MENU.KPH` it makes to `KPHB/` on the card, keeping the old one. What the button cannot write (order of
entries, film names, a few composed texts) it lists. `node launcher/editor-source-check.mjs` builds edited menus and
compares them with the preview. A launcher built this way has not been tried on a camera yet.

## Safety

- Nothing here flashes the camera; anything loaded from the SD card is gone when the card is removed.
- With debug mode on, stay out of the TEST MODE tab's test and adjustment screens.

## Not included

- Firmware images (`*.bin`, `*.frm`): download them yourself.

## Built on these projects

- [Sigma Merrill Custom Firmware](https://github.com/shaunsingh/sigma-dp2m-cfw) (shaunsingh/sigma-dp2m-cfw): the inspiration, the film data and the 3D LUT method.
- [hcarvalhoalves/pentax-rom](https://github.com/hcarvalhoalves/pentax-rom): Pentax firmware tools.
- [sinu0/pentax-kp-fw](https://github.com/sinu0/pentax-kp-fw): KP zero-flash loader, runtime patcher, notes.

## Feedback and contributing

Something off, or an idea for KPx? Please [open an issue on GitHub](https://github.com/t6n55-bot/KPx/issues). Feedback of any kind is welcome, also on what
works well. Helpful: what you did, the look set and settings in use, and `KPHB/CRASH.TXT` from the card if there is one. Issues are public.

Contributions are very welcome too: looks, mods, fixes, better texts, or tests on your KP. Send a
[pull request](https://github.com/t6n55-bot/KPx/pulls), or open an issue first to talk about an idea. Please leave out firmware files and other people's LUTs.
What you contribute is published under this project's licence (GPL-2.0, below).

KPx is provided as is, without warranty.

## Licence

KPx is free software under the [GNU General Public License, version 2](LICENSE) (GPL-2.0): you may use, change and share it. If
you pass on KPx or a changed version, keep it under GPL-2.0, keep the notices, say what you changed and give the source code too.

Parts from others keep their own notices:

- Launcher, loader, agent and apps: based on [sinu0/pentax-kp-fw](https://github.com/sinu0/pentax-kp-fw), GPL-2.0. Their source is in
  `launcher/src/`, `card-src/` and `agent-fast/`.
- 3D LUT method and code: ported from [shaunsingh/sigma-dp2m-cfw](https://github.com/shaunsingh/sigma-dp2m-cfw), MIT License,
  Copyright (c) 2026 Shaurya Singh. The licence text is in the [manual](https://t6n55-bot.github.io/KPx/manual/#ch14-mit).
- Launcher font: made from DejaVu Sans Mono Bold, Bitstream Vera licence.

Firmware, Photoshop LUTs and other files you supply are not part of KPx, and this licence does not cover them.

## Disclaimer

Independent research for interoperability and education. Not affiliated with, sponsored or endorsed by
Ricoh / Pentax, Fujifilm, Kodak, Sigma, Adobe or any other camera, film, paper or software maker. Use at your own risk.

Created and maintained with the help of agentic ai coding tools.
