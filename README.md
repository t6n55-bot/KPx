# KPx: film simulations and a launcher for the Pentax KP

Film looks on the Pentax KP's own Custom Image presets, loaded from the SD card into the camera's memory.
The firmware is **not flashed or modified**. Firmware **1.31 only**.

**Easiest: the KPx web page:** [t6n55-bot.github.io/KPx](https://t6n55-bot.github.io/KPx/) It gives you one zip for the card. Every
file you drop on it is optional and adds looks: the KP firmware 1.31 zip from Ricoh adds `film` and `modern`; with it,
the KF firmware 1.33 zip adds `special looks` and Photoshop's 3DLUTs folder adds `3D LUTs`. With no files you get the launcher
and the camera's own looks. It runs in the browser; your files are not uploaded.

Or take the card files (`web/kp-card.zip`)
and [build the looks](#build-the-looks-from-your-own-files) with one command. The download contains code only.

## Read before you use it

- **Experimental, partly tested on one KP. It mostly works.** It has hung the camera: once it took pulling the
  battery to restart it. Use at your own risk; no warranty.
- **Firmware 1.31 only.** The loader does not check the version. On any other version it would call wrong addresses.
  Check the version in the camera's set-up menu first.
- **What a power cycle undoes:** everything the card loads (launcher, film looks, 3D LUT code) lives in RAM.
  Switch off, take the card out, and the camera runs stock code again.
- **What it does not undo:**
  - The one-time unlock turns on the camera's script mode and debug mode. The camera **saves these two settings
    in its internal memory** until you switch them off again (below). A red "DebugMode" label shows meanwhile.
  - With debug mode on, the menu has a factory **TEST MODE** tab. Do not open its test or adjustment screens.
  - Camera settings you change stay changed, as usual.
  - Files written to the card stay, and a look is baked into the JPEGs you take with it.
- While the card's agent runs, plugging in USB switches the camera to a mode in which the connected computer can
  read and write the camera's memory. Do not connect it to a computer you do not trust.
- Charge the battery, and use a card with nothing on it that you need.

## Install

`2-setup/` holds film looks only if you built this zip on the KPx web page with the KP firmware zip from Ricoh dropped on
it. Otherwise it holds the launcher and the camera's own looks; to add film looks, see step 3.
Copy the **contents** of a folder to the root of the card.

1. **Unlock, once per camera** (`1-unlock-once/`). This switches on the camera's own script mode, so that it can
   start KPx from the card. Check first that the camera has firmware 1.31 (set-up menu, the wrench tab).
   1. Format a card in the camera (MENU, wrench tab, Format), then put it in your computer.
   2. Copy the two files inside `1-unlock-once/` (`00078380.581` and `DEVELOP.MOD`) to the top level of the card,
      not into a folder.
   3. With the camera switched off, take the battery out.
   4. Put the card in and leave the card door **open**.
   5. Turn the power switch to ON. Nothing happens yet: there is no battery.
   6. Put the battery in. The camera starts, reads the card and **switches itself off**.
   7. Turn the switch to OFF and close the card door. Done.

   Next time you switch on, a red **DebugMode** label on the screen shows it worked. If the camera did not switch
   itself off, check that both files are at the top level of the card and that the door was open, then try again.
   The unlock stays until you switch it off (below).
2. **Setup** (`2-setup/`). Put the unlock card back in your computer and delete the two unlock files,
   `DEVELOP.MOD` and `00078380.581` (left on the card, they run the unlock again at every start). Then copy
   everything inside `2-setup/` (the folders `KPHB` and `script`) to the top level of the card. Photos in `DCIM`
   can stay. In the camera's own menu keep **Shadow Correction** on (D-Range Settings): the looks only
   reach the JPEG with it.
3. **Film looks (optional).** Easiest: drop the KP firmware zip from Ricoh on the web page and copy the `2-setup/` of
   the zip it gives you. Or, with the KPx source, run in its folder
   (only Python 3 is needed):

       python3 tools/build_looks.py --kp fwdc232b.bin --sigma sigma-dp2m-cfw --out /Volumes/CARD

   - `--kp`: the KP 1.31 firmware update file, from Ricoh's download page.
   - `--sigma`: a clone of https://github.com/shaunsingh/sigma-dp2m-cfw (the film data).
   - optional `--kf fwdc245b.bin`: the Pentax KF 1.33 update file, for the `special looks`.
   - optional `--photoshop "/Applications/Adobe Photoshop 2027"`: the `3D LUTs` looks from your installation's LUTs.
   - With Rust (1.88 or newer) installed, three more `modern` looks are built (the web page leaves them stock).
4. Insert the card, close the door, switch on as usual: the red DebugMode label shows, KPx runs in the
   background and applies the looks. Hold **GREEN + AF** for the KPx menu; half-press closes it. Pick a Custom Image preset; the KPx
   info tab lists which look sits on which preset. RAW files stay untouched.

   **Back to stock.** KPx starts from the card at every power-on (the looks and any mods you switched on), not
   only when you press GREEN + AF. Nothing of it is stored in the camera. For now: switch off and take the card
   out, or use another card. To keep using this card without KPx: delete its `KPHB` and `script` folders. For
   good: also switch the unlock off (below), then the red label is gone too.

**Switching the unlock off again:** MENU, turn the front dial to the **TEST MODE** tab, choose **DEBUG MODE
DISABLE** (only that line), select *Disable Debug Mode*, OK, then switch off and on. Or boot once with the
contents of `undo-unlock/` on an empty card. The red label must be gone.

## The launcher

Hold **GREEN + AF** to open it. Up/down choose, OK runs or toggles, LEFT/RIGHT change a value. **INFO** goes to the
next tab; or press UP on the first row to reach the tab bar, where LEFT/RIGHT change the tab. **MENU** or a
**half-press of the shutter** closes the launcher. Every change is saved on the card at once. The tabs:
**tools** (apps that take the screen and come back), **live** (overlays in live view; OK starts and stops one),
**looks** (look set, strength, 3D LUTs and the menu theme; changed at once and kept on the card), **boot** (camera
mods at power-on) and **about** (the film each preset has, and a key tester). A **crash** tab shows only after an error.

Menu themes (looks tab, last row): electric mint, baby pink, plasma blue and midnight. Each card you build gets one
of the first three at random.

The camera-behaviour mods on the boot tab are not part of this download; leave "Mods at boot" off.

## Build the looks from your own files

No manufacturer's firmware is provided by this repository. One script builds every set on
your computer (a few seconds; only Python 3 is needed):

```
python3 tools/build_looks.py --kp fwdc232b.bin --sigma ../sigma-dp2m-cfw --out /Volumes/CARD \
    --kf fwdc245b.bin --photoshop "/Applications/Adobe Photoshop 2027"
```

| Option | What you supply | What it gives |
|---|---|---|
| `--kp` (needed) | Pentax KP firmware 1.31 update file, from Ricoh | the camera's tables; the preset tone curves are computed by running the firmware's own curve code |
| `--sigma` (needed) | a clone of [shaunsingh/sigma-dp2m-cfw](https://github.com/shaunsingh/sigma-dp2m-cfw) (tested with `e15757f` and `9ae4b6e`) | `film`, and the Sigma colours of `modern` |
| `--kf` | Pentax KF firmware 1.33 update file, from Ricoh | `special looks` |
| `--photoshop` | your Photoshop installation | `3D LUTs`, and the LUTs on Natural, Vibrant and Cross Processing of `film` |
| Rust 1.88+ installed | `cargo` | the three fp/BF presets of `modern` (Natural, Bright, Flat); without it they stay stock |

No Sigma camera firmware is needed: the film data is that project's own. Whether your Adobe licence allows converting
its LUTs for your own camera is for you to check.

## The film simulations

In the order of the camera's Custom Image menu:

| Custom Image | Film / paper |
|---|---|
| Bright | Kodak Gold 200 / Ektacolor Edge |
| Natural | stock (with `--photoshop`: Kodak 5218 / 2383, LUT only) |
| Portrait | Kodak Portra 400 / Portra Endura |
| Landscape | Fuji Velvia 100 |
| Vibrant | stock (with `--photoshop`: Fuji F125 / Kodak 2395, LUT only) |
| Radiant | Kodak Ektar 100 / Supra Endura |
| Muted | Fuji Pro 400H / Crystal Archive |
| Flat | Fuji Provia 100F |
| Bleach Bypass | Kodak Vision3 500T / 2383 print |
| Reversal Film | Kodak Kodachrome 64 |
| Monochrome | Kodak Tri-X 400 (D-76) on grade 3 paper |
| Cross Processing | stock (with `--photoshop`: Fuji ETERNA 250D / Kodak 2395, LUT only) |

Each look has two layers.

**Without 3D LUT** (switch off): the camera's own image processing does the look, at no extra shooting time.
It is an approximation of the film.

**With 3D LUT** (default): a small correction table is applied to each still before the JPEG is written, for a
closer match. It adds about 4.4 s per shot and does not affect live view.

Monochrome is tone only and has no LUT. The camera's Filter Effect still sets which colours print dark.

### Your own `.cube` LUTs

`python3 tools/kplut.py fit your.cube P00.LUT` converts a LUT for preset 0 (Natural); put it in `KPHB/FILMS/`.
Only share LUTs whose licence allows it.

## Look sets and strength

Looks tab, row 1 **Look set**, row 2 **Strength** (left/right),
then select the Custom Image preset again. Strength blends every stage from the camera's own look (0 %) to the full set
(100 %). The camera starts with `film` at 100 %.

- `pentax`: the camera's own looks.
- `film`: the film simulations above.
- `modern`: punchier, less retro looks (table below).
- `special looks`: the six looks of the Pentax KF, as its colour matrices on the Bright tone curve.
- `3D LUTs`: ten of Photoshop's film LUTs on a neutral base, built from your installation.

| Custom Image | `modern` | `special looks` |
|---|---|---|
| Bright | Warm Gold (Sigma fp/BF, 3D LUT) | Gold |
| Natural | Rich (Sigma fp/BF, 3D LUT) | stock |
| Portrait | Soft Punch (own recipe) | stock |
| Landscape | Forest Green (Sigma Quattro) | Katen, summer sky |
| Vibrant | Sunset Red (Sigma Quattro) | stock |
| Radiant | Teal & Orange (Sigma Quattro) | Harubeni, spring |
| Muted | Clean Punch (own recipe) | Fuyuno, winter |
| Flat | 709 Look (Sigma fp/BF) | Satobi |
| Bleach Bypass | Cinema (Sigma Quattro) | stock |
| Reversal Film | FOV Classic Yellow (Sigma Quattro) | Kyushu, autumns |
| Monochrome | black and white, grade 4 punch | stock |
| Cross Processing | Sunset Red colours, the camera's cross curves | stock |

## Where the looks come from

- The colour films and their 3D LUT residuals come from the film pack of
  [shaunsingh/sigma-dp2m-cfw](https://github.com/shaunsingh/sigma-dp2m-cfw) (film simulations for the Sigma Merrill
  cameras), MIT License, Copyright (c) 2026 Shaurya Singh. The LUT solver, lattice and file format are that
  project's work too. It credits [spektrafilm](https://github.com/andreavolpato/spektrafilm) for early film and
  paper profiles.
- The `modern` set uses the Quattro matrices of the same film pack and the fp/BF profiles of the same project. Those
  describe Sigma's colour modes.
- The `special looks` set uses six colour matrices read from the Pentax KF's firmware. They are Ricoh Imaging's.
- The Tri-X look is this project's own: a simulated negative and print from datasheet values.
- Film and paper names are trademarks of their owners and only say what a look imitates. No endorsement.

The launcher and the loader are from [sinu0/pentax-kp-fw](https://github.com/sinu0/pentax-kp-fw) (GPL-2.0), with
the film and menu additions.

## Still open
- Cause of the occasional hang.
- Faster LUT pass (about 4.4 s per still).
- A comparison of each look with its film on the same scenes.

## Tools

| Path | What it is |
|------|-----------|
| `tools/build_looks.py` | Builds every look set from your own files (above). |
| `tools/kplut.py` | `.cube` → KP 3D LUT. |
| other `tools/*.py` | Modules used by `build_looks.py` and the web page. |

## Safety

- Nothing here flashes the camera; anything loaded from the SD card is gone when the card is removed.
- With debug mode on, stay out of the TEST MODE tab's test and adjustment screens.

## Not included

- Firmware images (`*.bin`, `*.frm`): download them from Ricoh yourself.

## Built on shoulders of these projects

- [sigma-dp2m-cfw](https://github.com/shaunsingh/sigma-dp2m-cfw) the inspiration
- [hcarvalhoalves/pentax-rom](https://github.com/hcarvalhoalves/pentax-rom)
- [sinu0/pentax-kp-fw](https://github.com/sinu0/pentax-kp-fw): KP zero-flash loader, runtime patcher, notes.

## Disclaimer

Independent research for interoperability and education. Not affiliated with or endorsed by Ricoh Imaging,
Pentax, Socionext or Fujitsu. Use at your own risk.
